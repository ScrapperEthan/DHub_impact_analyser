"""Chat API: request schema, the queued agent reply, and JSON and NDJSON delivery.

execute_chat() runs on the queue worker and does not touch the HTTP request.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from threading import Event
from time import monotonic
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import UUID4, BaseModel, Field, StringConstraints

from ..agents.budget import TIMEOUT_CODES
from ..agents.dispatch import Job, QueueRejected, SerialTaskQueue
from ..config import Settings
from ..config.chat import CHAT_LIMITS
from ..llm import LLMError
from ..store.events import utc_now
from .deps import ConfigDep, QueueDep, check_build
from .errors import QUEUE_TIMEOUT, diagnostic_headers, queue_rejection
from .streaming import event_line, event_stream

LOGGER = logging.getLogger(__name__)
CHAT_FAILED = "The agent could not complete the chat reply."
CHAT_ERRORS = {
    "global_timeout": "The run reached its time limit.", "phase_timeout": "The agent reached its stage time limit.",
    "call_timeout": "The model request timed out.", "gateway_http": "The model gateway rejected the request.",
    "gateway_connection": "Unable to connect to the model gateway.",
    "gateway_protocol": "The model gateway returned an invalid response.",
    "token_limit": "The model adapter reported a truncated response.",
    "output_token_limit": "The model response reached its output token limit.",
    "ambiguous_token_limit": "The model stopped at a length limit. The gateway did not identify the cause.",
    "context_limit": "The request exceeded the model context window.",
    "output_limit_rejected": "The gateway rejected the output token limit. Set LLM_MAX_TOKENS to a supported value.",
    "illegal_tool_calls": "The model returned tools during reply generation.",
}
TERMINAL_EVENTS = {"chat.completed", "chat.error"}
UserText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CHAT_LIMITS["user_chars"])]
Publish = Callable[[str, dict], None]

router = APIRouter()


class ChatTurn(BaseModel):
    user: UserText
    assistant: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CHAT_LIMITS["assistant_chars"])]


class ChatRequest(BaseModel):
    message: UserText
    history: list[ChatTurn] = Field(default_factory=list, max_length=CHAT_LIMITS["history_turns"])
    request_id: UUID4 | None = None

    def messages(self) -> list[dict[str, str]]:
        """Return the newest turns that fit the context limit, oldest first, ending with the new message."""
        messages = [{"role": "user", "content": self.message}]
        chars = len(self.message)
        for turn in reversed(self.history):
            chars += len(turn.user) + len(turn.assistant)
            if chars > CHAT_LIMITS["context_chars"]:
                break
            messages.extend((
                {"role": "assistant", "content": turn.assistant},
                {"role": "user", "content": turn.user},
            ))
        return messages[::-1]


def chat_failure(exc: Exception) -> dict:
    """Map an agent failure to the public chat.error event without exposing gateway details."""
    status, code, detail = 500, "CHAT_FAILED", CHAT_FAILED
    if isinstance(exc, LLMError):
        code = exc.code if exc.code in CHAT_ERRORS else "model_error"
        status = 504 if code in TIMEOUT_CODES else 502
        detail = CHAT_ERRORS.get(code, detail)
        if code == "gateway_http" and (match := re.match(r"The model gateway returned HTTP ([1-5][0-9]{2})\.", str(exc))):
            detail = f"The model gateway returned HTTP {match[1]}."
    return {"type": "chat.error", "status": status, "category": "agent", "error_code": code, "detail": detail}


def execute_chat(
    config: Settings, request_id: str, messages: list[dict], queue_wait_ms: int,
    publish: Callable[[dict], None] | None = None,
) -> dict:
    start = monotonic()
    LOGGER.info("Chat %s running after queue_wait_ms=%d", request_id, queue_wait_ms)
    if publish:
        publish({"type": "chat.status", "status": "running", "queue_wait_ms": queue_wait_ms})
    try:
        # Resolved per call: the server starts without the agent stack, and tests can patch the analyzer.
        from ..analyzer import answer_chat

        reply = answer_chat(config, messages, publish)
    except Exception as exc:
        result = chat_failure(exc)
        LOGGER.warning("Chat %s execution failed code=%s exception=%s · %s",
                       request_id, result["error_code"], type(exc).__name__, result["detail"])
    else:
        result = {"type": "chat.completed", "status": "succeeded", "reply": reply}
    result.update(queue_wait_ms=queue_wait_ms, elapsed_ms=round((monotonic() - start) * 1000))
    LOGGER.info("Chat %s terminal=%s code=%s execution_ms=%d",
                request_id, result["type"], result.get("error_code"), result["elapsed_ms"])
    if publish:
        publish(result)
    return result


async def submit_chat(
    payload: ChatRequest, request: Request, config: Settings, queue: SerialTaskQueue, publish: Publish | None = None,
) -> tuple[str, Job]:
    request_id = str(payload.request_id or uuid4())
    try:
        check_build(request)
    except HTTPException as exc:
        exc.headers["X-DHub-Request-ID"] = request_id
        raise
    messages = payload.messages()

    async def expire(queue_wait_ms: int) -> dict:
        event = {"type": "chat.error", "status": 503, "category": "queue", "error_code": "QUEUE_TIMEOUT",
                 "detail": QUEUE_TIMEOUT, "queue_wait_ms": queue_wait_ms}
        LOGGER.info("Chat %s expired code=QUEUE_TIMEOUT queue_wait_ms=%d", request_id, queue_wait_ms)
        if publish:
            publish(request_id, event)
        return event

    def work(queue_wait_ms: int) -> dict:
        send = (lambda event: publish(request_id, event)) if publish else None
        return execute_chat(config, request_id, messages, queue_wait_ms, send)

    try:
        job = await queue.submit(request_id, work, expire)
    except QueueRejected as exc:
        raise queue_rejection(exc, request_id, kind="Chat") from None
    LOGGER.info("Chat %s queued", request_id)
    if publish:
        publish(request_id, {"type": "chat.status", "status": "queued"})
    return request_id, job


@router.post("/api/chat")
async def chat(
    payload: ChatRequest, request: Request, response: Response, config: ConfigDep, queue: QueueDep,
) -> dict[str, str]:
    request_id, job = await submit_chat(payload, request, config, queue)
    result = await asyncio.shield(job.task)
    if result["type"] == "chat.error":
        raise HTTPException(result["status"], result["detail"],
                            headers=diagnostic_headers(result["error_code"], result["category"], request_id))
    response.headers.update({"Cache-Control": "no-store", "X-DHub-Request-ID": request_id})
    return {"reply": result["reply"]}


@router.post("/api/chat/stream", response_class=StreamingResponse)
async def stream_chat(payload: ChatRequest, request: Request, config: ConfigDep, queue: QueueDep) -> StreamingResponse:
    loop = asyncio.get_running_loop()
    events: asyncio.Queue[dict] = asyncio.Queue()
    disconnected = Event()
    heartbeat_seconds = config.stream_heartbeat_seconds

    def enqueue(event: dict) -> None:
        if not disconnected.is_set():
            events.put_nowait(event)

    def publish(request_id: str, event: dict) -> None:
        # Called from the worker thread. The event loop owns the subscriber queue.
        if not disconnected.is_set():
            loop.call_soon_threadsafe(enqueue, {**event, "request_id": request_id, "at": utc_now()})

    request_id, job = await submit_chat(payload, request, config, queue, publish)

    async def lines():
        terminal = False
        try:
            while True:
                try:
                    async with asyncio.timeout(heartbeat_seconds):
                        event = await events.get()
                except TimeoutError:
                    event = {"type": "heartbeat", "request_id": request_id, "at": utc_now()}
                yield event_line(event)
                if event["type"] in TERMINAL_EVENTS:
                    terminal = True
                    return
        finally:
            disconnected.set()
            if not terminal:
                removed = job.cancel_queued()
                LOGGER.info("Chat %s subscriber disconnected queued_work_removed=%s", request_id, removed)

    return event_stream(lines(), {"X-DHub-Request-ID": request_id})
