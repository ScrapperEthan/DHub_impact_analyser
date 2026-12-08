from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event
from time import monotonic
from typing import TYPE_CHECKING, Annotated
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import UUID4, BaseModel, Field, StringConstraints, field_validator

from .agents.dispatch import TASK_ID, QueueRejected, SerialTaskQueue
from .config.assets import AssetBuild
from .config.chat import CHAT_LIMITS
from .llm import LLMError
from .reports.locale import ReportLocale
from .store import TERMINAL_STATUSES, RunStore
from .store.events import utc_now

if TYPE_CHECKING:
    from .config import Settings


STATIC_DIR = Path(__file__).with_name("static")
LOGGER = logging.getLogger(__name__)
FAILED_MESSAGE = "The analysis did not produce a report. See the trace for the completed steps."
RUN_NOT_FOUND = "Analysis run not found."
EVENT_STREAM_HEADERS = {"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"}
EVENT_STREAM_TYPE = "application/x-ndjson"
UserText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CHAT_LIMITS["user_chars"])]
QUEUE_TIMEOUT = "The task expired in the queue before execution began."
QUEUE_REJECTIONS = {
    "QUEUE_FULL": "The task queue is full. Try again after a waiting task starts or ends.",
    "SERVICE_STOPPING": "The service is shutting down. Try again after it restarts.",
}
STORAGE_ERROR = "Analysis storage is temporarily unavailable."


class RunRequest(BaseModel):
    requirement: Annotated[str, StringConstraints(min_length=1, max_length=8000)]
    locale: ReportLocale = "en"

    @field_validator("requirement")
    @classmethod
    def preserve_nonblank_requirement(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a change request.")
        return value


class ChatTurn(BaseModel):
    user: UserText
    assistant: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=CHAT_LIMITS["assistant_chars"])]


class ChatRequest(BaseModel):
    message: UserText
    history: list[ChatTurn] = Field(default_factory=list, max_length=CHAT_LIMITS["history_turns"])
    request_id: UUID4 | None = None

    def messages(self) -> list[dict[str, str]]:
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


def _execute_run(
    settings: Settings, store: RunStore, run_id: str, requirement: str, locale: ReportLocale, queue_wait_ms: int,
) -> None:
    started = monotonic()
    status, report, error, code = "failed", None, None, None
    try:
        if not store.start_run(run_id, queue_wait_ms):
            return
        LOGGER.info("Report %s running after queue_wait_ms=%d", run_id, queue_wait_ms)
        from .agents.runtime import TIME_LIMIT
        from .analyzer import analyze

        status, report, detail = analyze(
            settings,
            requirement,
            lambda event: store.append_trace(run_id, event),
            lambda snapshot: store.set_snapshot(run_id, snapshot),
            locale=locale,
        )
        if status not in TERMINAL_STATUSES or (status != "failed" and not isinstance(report, dict)):
            raise ValueError("Invalid analyzer result")
        if status == "failed" and detail == TIME_LIMIT:
            error, code = TIME_LIMIT, "ANALYSIS_TIMEOUT"
        elif status == "failed":
            report = report if isinstance(report, dict) else None
            error, code = f"{FAILED_MESSAGE} {detail}" if detail else FAILED_MESSAGE, "ANALYSIS_FAILED"
    except Exception as exc:
        status, report = "failed", None
        error, code = (STORAGE_ERROR, "STORE_ERROR") if isinstance(exc, sqlite3.Error) else (FAILED_MESSAGE, "ANALYSIS_FAILED")
        LOGGER.warning("Report %s execution failed code=%s exception=%s", run_id, code, type(exc).__name__)
    _finish_report(store, run_id, status, report, error, code)
    LOGGER.info("Report %s terminal=%s code=%s execution_ms=%d", run_id, status, code, (monotonic() - started) * 1000)


def _finish_report(store: RunStore, run_id: str, status: str, report: dict | None, error: str | None, code: str | None) -> None:
    try:
        store.finish_run(run_id, status, report, error, code)
    except sqlite3.Error as exc:
        # Retry the same transaction and report. A failed write must not trigger another investigation.
        LOGGER.warning("Report %s terminal write retry code=STORE_ERROR exception=%s", run_id, type(exc).__name__)
        try:
            store.finish_run(run_id, status, report, error, code)
        except sqlite3.Error as final_error:
            LOGGER.error("Report %s terminal write failed code=STORE_ERROR exception=%s", run_id, type(final_error).__name__)
            raise


def _event_line(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n"


def _chat_failure(exc: Exception) -> dict:
    status, code, detail = 500, "CHAT_FAILED", "The agent could not complete the chat reply."
    if isinstance(exc, LLMError):
        reasons = {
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
        code = exc.code if exc.code in reasons else "model_error"
        status = 504 if code in {"global_timeout", "phase_timeout", "call_timeout"} else 502
        detail = reasons.get(code, detail)
        if code == "gateway_http" and (match := re.match(r"The model gateway returned HTTP ([1-5][0-9]{2})\.", str(exc))):
            detail = f"The model gateway returned HTTP {match[1]}."
    return {"type": "chat.error", "status": status, "category": "agent", "error_code": code, "detail": detail}


def _execute_chat(config: Settings, request_id: str, messages: list[dict], queue_wait_ms: int, publish=None) -> dict:
    start = monotonic()
    LOGGER.info("Chat %s running after queue_wait_ms=%d", request_id, queue_wait_ms)
    if publish:
        publish({"type": "chat.status", "status": "running", "queue_wait_ms": queue_wait_ms})
    try:
        from .analyzer import answer_chat

        reply = answer_chat(config, messages, publish)
    except Exception as exc:
        result = _chat_failure(exc)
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


def _diagnostic_headers(code: str, category: str, request_id: str | None = None) -> dict:
    headers = {"X-DHub-Error-Code": code, "X-DHub-Error-Category": category, "Cache-Control": "no-store"}
    if request_id:
        headers["X-DHub-Request-ID"] = request_id
    return headers


def _queue_rejection(exc: QueueRejected, task_id: str, *, kind: str) -> HTTPException:
    LOGGER.warning("%s %s rejected code=%s · %s", kind, task_id, exc.code, QUEUE_REJECTIONS[exc.code])
    return HTTPException(status_code=503, detail=QUEUE_REJECTIONS[exc.code],
                         headers=_diagnostic_headers(exc.code, "queue", task_id if kind == "Chat" else None))


def _validation_id(value) -> str:
    if isinstance(value, str) and len(value) <= 36:
        try:
            identifier = UUID(value)
            if identifier.version == 4:
                return str(identifier)
        except ValueError:
            pass
    return str(uuid4())


def _configure_logging() -> None:
    # uvicorn configures only its own loggers. Show DHub timing and failure logs on the server console.
    logger = logging.getLogger("dhub")
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s [%(dhub_task_id)s]: %(message)s"))

    def add_task_id(record):
        record.dhub_task_id = TASK_ID.get()
        return True

    handler.addFilter(add_task_id)
    logger.addHandler(handler)
    level = os.environ.get("DHUB_LOG_LEVEL", "INFO").strip().upper()
    logger.setLevel(level if level in logging.getLevelNamesMapping() else logging.INFO)
    logger.propagate = False


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        config = settings
        if config is None:
            from .config import Settings

            config = Settings.from_env()
            _configure_logging()
        store = RunStore(config.db_path)
        store.recover_unfinished()
        queue = SerialTaskQueue(config.queue_max_pending, config.queue_wait_seconds)
        application.state.config = config
        application.state.store = store
        application.state.queue = queue
        application.state.assets = AssetBuild(STATIC_DIR)
        try:
            yield
        finally:
            await queue.close()
            store.recover_unfinished()

    application = FastAPI(title="DHub Process Impact Analyser", lifespan=lifespan)

    def check_build(request: Request) -> None:
        client_build = request.headers.get("X-DHub-Asset-Build")
        if client_build and client_build != request.app.state.assets.id:
            raise HTTPException(409, "The page version changed. Refresh the page before submitting.",
                                headers=_diagnostic_headers("ASSET_BUILD_MISMATCH", "assets"))

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        is_chat = request.url.path in {"/api/chat", "/api/chat/stream"}
        body = exc.body if isinstance(exc.body, dict) else {}
        request_id = _validation_id(body.get("request_id")) if is_chat else None
        fields = [{key: issue[key] for key in ("loc", "type", "msg")} for issue in exc.errors()[:8]]
        LOGGER.info("%s rejected code=VALIDATION_ERROR request_id=%s fields=%s", request.url.path, request_id,
                    [field["loc"] for field in fields])
        return JSONResponse({"detail": fields}, status_code=422,
                            headers=_diagnostic_headers("VALIDATION_ERROR", "http", request_id))

    @application.exception_handler(sqlite3.Error)
    async def storage_error(request: Request, exc: sqlite3.Error) -> JSONResponse:
        LOGGER.error("Report database request failed run_id=%s code=STORE_ERROR exception=%s",
                     request.path_params.get("run_id"), type(exc).__name__)
        return JSONResponse({"detail": STORAGE_ERROR}, status_code=503, headers=_diagnostic_headers("STORE_ERROR", "storage"))

    @application.get("/", include_in_schema=False)
    def index(request: Request) -> Response:
        return request.app.state.assets.page("index.html", request)

    @application.get("/chat", include_in_schema=False)
    def chat_page(request: Request) -> Response:
        return request.app.state.assets.page("chat.html", request)

    @application.get("/assets/{build}/{name:path}", include_in_schema=False)
    def assets(request: Request, build: str, name: str) -> Response:
        return request.app.state.assets.asset(name, build=build)

    @application.get("/static/{name:path}", include_in_schema=False)
    def legacy_assets(request: Request, name: str) -> Response:
        if name in {"index.html", "chat.html"}:
            return request.app.state.assets.page(name, request)
        return request.app.state.assets.asset(name)

    @application.get("/api/health")
    def health(request: Request, response: Response) -> dict:
        config = request.app.state.config
        response.headers["Cache-Control"] = "no-store"
        return {
            "status": "ok", "data_mode": config.data_mode,
            "chat_mode": "offline" if config.llm.provider == "offline" else "online",
            "asset_build": request.app.state.assets.id, "chat_limits": CHAT_LIMITS,
        }

    async def submit_chat(payload: ChatRequest, request: Request, publish=None):
        request_id = str(payload.request_id or uuid4())
        try:
            check_build(request)
        except HTTPException as exc:
            exc.headers["X-DHub-Request-ID"] = request_id
            raise
        state = request.app.state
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
            return _execute_chat(state.config, request_id, messages, queue_wait_ms, send)

        try:
            job = await state.queue.submit(request_id, work, expire)
        except QueueRejected as exc:
            raise _queue_rejection(exc, request_id, kind="Chat") from None
        LOGGER.info("Chat %s queued", request_id)
        if publish:
            publish(request_id, {"type": "chat.status", "status": "queued"})
        return request_id, job

    @application.post("/api/chat")
    async def chat(payload: ChatRequest, request: Request, response: Response) -> dict[str, str]:
        request_id, job = await submit_chat(payload, request)
        result = await asyncio.shield(job.task)
        if result["type"] == "chat.error":
            raise HTTPException(result["status"], result["detail"],
                                headers=_diagnostic_headers(result["error_code"], result["category"], request_id))
        response.headers.update({"Cache-Control": "no-store", "X-DHub-Request-ID": request_id})
        return {"reply": result["reply"]}

    @application.post("/api/chat/stream", response_class=StreamingResponse)
    async def stream_chat(payload: ChatRequest, request: Request) -> StreamingResponse:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict] = asyncio.Queue()
        disconnected = Event()
        heartbeat_seconds = request.app.state.config.stream_heartbeat_seconds

        def enqueue(event: dict) -> None:
            if not disconnected.is_set():
                queue.put_nowait(event)

        def publish(request_id: str, event: dict) -> None:
            if not disconnected.is_set():
                loop.call_soon_threadsafe(enqueue, {**event, "request_id": request_id, "at": utc_now()})

        request_id, job = await submit_chat(payload, request, publish)

        async def events():
            terminal = False
            try:
                while True:
                    try:
                        async with asyncio.timeout(heartbeat_seconds):
                            event = await queue.get()
                    except TimeoutError:
                        event = {"type": "heartbeat", "request_id": request_id, "at": utc_now()}
                    yield _event_line(event)
                    if event["type"] in {"chat.completed", "chat.error"}:
                        terminal = True
                        return
            finally:
                disconnected.set()
                if not terminal:
                    removed = job.cancel_queued()
                    LOGGER.info("Chat %s subscriber disconnected queued_work_removed=%s", request_id, removed)

        return StreamingResponse(events(), media_type=EVENT_STREAM_TYPE,
                                 headers={**EVENT_STREAM_HEADERS, "X-DHub-Request-ID": request_id})

    @application.post("/api/runs", status_code=202)
    async def create_run(payload: RunRequest, request: Request):
        check_build(request)
        state = request.app.state
        try:
            state.config.report_reserves(payload.locale)
        except ValueError as exc:
            LOGGER.info("Report rejected code=REPORT_BUDGET_INVALID locale=%s · %s", payload.locale, exc)
            reserved = state.config.report_reserved_seconds
            if payload.locale == "zh-CN":
                reserved += state.config.localization_reserved_seconds
            return JSONResponse({"detail": str(exc), "reserved_seconds": reserved, "run_timeout_seconds": state.config.run_timeout},
                                status_code=422, headers=_diagnostic_headers("REPORT_BUDGET_INVALID", "http"))
        run_id = uuid4().hex

        async def prepare() -> None:
            await asyncio.to_thread(state.store.create_run, payload.requirement, state.config.data_mode, payload.locale, run_id=run_id)

        def work(queue_wait_ms: int) -> None:
            _execute_run(state.config, state.store, run_id, payload.requirement, payload.locale, queue_wait_ms)

        async def expire(queue_wait_ms: int) -> None:
            LOGGER.info("Report %s expired code=QUEUE_TIMEOUT queue_wait_ms=%d", run_id, queue_wait_ms)
            await asyncio.to_thread(_finish_report, state.store, run_id, "failed", None, QUEUE_TIMEOUT, "QUEUE_TIMEOUT")

        try:
            await state.queue.submit(run_id, work, expire, prepare=prepare)
        except QueueRejected as exc:
            raise _queue_rejection(exc, run_id, kind="Report") from None
        LOGGER.info("Report %s queued", run_id)
        return {"run_id": run_id, "status": "queued"}

    @application.get("/api/runs")
    def list_runs(
        request: Request, response: Response, limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict:
        response.headers["Cache-Control"] = "no-store"
        return {"runs": request.app.state.store.list_runs(limit)}

    @application.get("/api/runs/{run_id}")
    async def get_run(run_id: str, request: Request, response: Response) -> dict:
        store = request.app.state.store
        run = await asyncio.to_thread(store.get_run, run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
        if run["status"] not in TERMINAL_STATUSES and not request.app.state.queue.is_active(run_id):
            await recover_report_write(store, run_id)
            run = await asyncio.to_thread(store.get_run, run_id)
        response.headers["Cache-Control"] = "no-store"
        return run

    async def recover_report_write(store: RunStore, run_id: str) -> None:
        # A durable row without a worker can remain after a write failure. Its existing Trace stays in SQLite.
        await asyncio.to_thread(
            store.finish_run, run_id, "failed", None, "The analysis ended without a saved result. See the stored trace.", "STORE_ERROR",
        )

    @application.get("/api/runs/{run_id}/events")
    def get_events(
        run_id: str,
        request: Request,
        response: Response,
        after_seq: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    ) -> dict:
        events = request.app.state.store.get_events(run_id, after_seq)
        if events is None:
            raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
        response.headers["Cache-Control"] = "no-store"
        return {"events": events, "next_after_seq": events[-1]["seq"] if events else after_seq}

    @application.get("/api/runs/{run_id}/stream", response_class=StreamingResponse)
    async def stream_run(
        run_id: str,
        request: Request,
        after_seq: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0,
    ) -> StreamingResponse:
        store = request.app.state.store
        heartbeat_seconds = request.app.state.config.stream_heartbeat_seconds
        initial = await asyncio.to_thread(store.get_event_batch, run_id, after_seq)
        if initial is None:
            raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)

        async def events():
            cursor = after_seq
            batch = initial
            next_heartbeat = monotonic() + heartbeat_seconds
            try:
                while batch is not None:
                    status, rows = batch
                    for event in rows:
                        cursor = event["seq"]
                        yield _event_line(event)
                        next_heartbeat = monotonic() + heartbeat_seconds
                        if event["type"] == "run.finished":
                            return
                    if not rows:
                        if status in TERMINAL_STATUSES:
                            return
                        if not request.app.state.queue.is_active(run_id):
                            await recover_report_write(store, run_id)
                        else:
                            remaining = next_heartbeat - monotonic()
                            if remaining <= 0:
                                yield _event_line({"type": "heartbeat", "run_id": run_id, "at": utc_now()})
                                next_heartbeat = monotonic() + heartbeat_seconds
                            else:
                                await asyncio.sleep(min(0.25, remaining))
                    batch = await asyncio.to_thread(store.get_event_batch, run_id, cursor)
            except sqlite3.Error as exc:
                LOGGER.error("Report %s replay failed code=STORE_ERROR exception=%s", run_id, type(exc).__name__)
                yield _event_line({"type": "stream.error", "run_id": run_id, "at": utc_now(), "status": 503,
                                   "category": "storage", "error_code": "STORE_ERROR"})

        return StreamingResponse(events(), media_type=EVENT_STREAM_TYPE, headers=EVENT_STREAM_HEADERS)

    return application


app = create_app()
