"""Report runs API: submission, the queued analysis, history, snapshots and event replay from SQLite.

execute_run() runs on the queue worker and does not touch the HTTP request.
"""

import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator
from time import monotonic
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, StringConstraints, field_validator

from ..agents.budget import TIME_LIMIT
from ..agents.dispatch import QueueRejected, SerialTaskQueue
from ..config import Settings
from ..reports.locale import ReportLocale
from ..store import TERMINAL_STATUSES, RunStore
from ..store.events import utc_now
from .deps import ConfigDep, QueueDep, StoreDep, check_build
from .errors import QUEUE_TIMEOUT, STORAGE_ERROR, diagnostic_headers, queue_rejection
from .streaming import event_line, event_stream

LOGGER = logging.getLogger(__name__)
FAILED_MESSAGE = "The analysis did not produce a report. See the trace for the completed steps."
RUN_NOT_FOUND = "Analysis run not found."
RESULT_NOT_SAVED = "The analysis ended without a saved result. See the stored trace."
EventCursor = Annotated[int, Query(ge=0, le=2**63 - 1)]

router = APIRouter()


class RunRequest(BaseModel):
    requirement: Annotated[str, StringConstraints(min_length=1, max_length=8000)]
    locale: ReportLocale = "en"

    @field_validator("requirement")
    @classmethod
    def preserve_nonblank_requirement(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a change request.")
        return value


def execute_run(
    settings: Settings, store: RunStore, run_id: str, requirement: str, locale: ReportLocale, queue_wait_ms: int,
) -> None:
    started = monotonic()
    status, report, error, code = "failed", None, None, None
    try:
        if not store.start_run(run_id, queue_wait_ms):
            return
        LOGGER.info("Report %s running after queue_wait_ms=%d", run_id, queue_wait_ms)
        # Resolved per call: the server starts without the agent stack, and tests can patch the analyzer.
        from ..analyzer import analyze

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
    finish_report(store, run_id, status, report, error, code)
    LOGGER.info("Report %s terminal=%s code=%s execution_ms=%d", run_id, status, code, (monotonic() - started) * 1000)


def finish_report(store: RunStore, run_id: str, status: str, report: dict | None, error: str | None, code: str | None) -> None:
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


async def recover_report_write(store: RunStore, run_id: str) -> None:
    # A durable row without a worker can remain after a write failure. Its existing Trace stays in SQLite.
    await asyncio.to_thread(store.finish_run, run_id, "failed", None, RESULT_NOT_SAVED, "STORE_ERROR")


async def replay_events(
    store: RunStore, queue: SerialTaskQueue, run_id: str, after_seq: int, initial: tuple, heartbeat_seconds: float,
) -> AsyncIterator[str]:
    """Yield stored events after the cursor, then poll until run.finished, with heartbeats while the run is active."""
    cursor = after_seq
    batch = initial
    next_heartbeat = monotonic() + heartbeat_seconds
    try:
        while batch is not None:
            status, rows = batch
            for event in rows:
                cursor = event["seq"]
                yield event_line(event)
                next_heartbeat = monotonic() + heartbeat_seconds
                if event["type"] == "run.finished":
                    return
            if not rows:
                if status in TERMINAL_STATUSES:
                    return
                if not queue.is_active(run_id):
                    await recover_report_write(store, run_id)
                else:
                    remaining = next_heartbeat - monotonic()
                    if remaining <= 0:
                        yield event_line({"type": "heartbeat", "run_id": run_id, "at": utc_now()})
                        next_heartbeat = monotonic() + heartbeat_seconds
                    else:
                        await asyncio.sleep(min(0.25, remaining))
            batch = await asyncio.to_thread(store.get_event_batch, run_id, cursor)
    except sqlite3.Error as exc:
        LOGGER.error("Report %s replay failed code=STORE_ERROR exception=%s", run_id, type(exc).__name__)
        yield event_line({"type": "stream.error", "run_id": run_id, "at": utc_now(), "status": 503,
                          "category": "storage", "error_code": "STORE_ERROR"})


@router.post("/api/runs", status_code=202)
async def create_run(payload: RunRequest, request: Request, config: ConfigDep, store: StoreDep, queue: QueueDep):
    check_build(request)
    try:
        config.report_reserves(payload.locale)
    except ValueError as exc:
        LOGGER.info("Report rejected code=REPORT_BUDGET_INVALID locale=%s · %s", payload.locale, exc)
        reserved = config.report_reserved_seconds
        if payload.locale == "zh-CN":
            reserved += config.localization_reserved_seconds
        return JSONResponse({"detail": str(exc), "reserved_seconds": reserved, "run_timeout_seconds": config.run_timeout},
                            status_code=422, headers=diagnostic_headers("REPORT_BUDGET_INVALID", "http"))
    run_id = uuid4().hex

    async def prepare() -> None:
        await asyncio.to_thread(store.create_run, payload.requirement, config.data_mode, payload.locale, run_id=run_id)

    def work(queue_wait_ms: int) -> None:
        execute_run(config, store, run_id, payload.requirement, payload.locale, queue_wait_ms)

    async def expire(queue_wait_ms: int) -> None:
        LOGGER.info("Report %s expired code=QUEUE_TIMEOUT queue_wait_ms=%d", run_id, queue_wait_ms)
        await asyncio.to_thread(finish_report, store, run_id, "failed", None, QUEUE_TIMEOUT, "QUEUE_TIMEOUT")

    try:
        await queue.submit(run_id, work, expire, prepare=prepare)
    except QueueRejected as exc:
        raise queue_rejection(exc, run_id, kind="Report") from None
    LOGGER.info("Report %s queued", run_id)
    return {"run_id": run_id, "status": "queued"}


@router.get("/api/runs")
def list_runs(response: Response, store: StoreDep, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return {"runs": store.list_runs(limit)}


@router.get("/api/runs/{run_id}")
async def get_run(run_id: str, response: Response, store: StoreDep, queue: QueueDep) -> dict:
    run = await asyncio.to_thread(store.get_run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
    if run["status"] not in TERMINAL_STATUSES and not queue.is_active(run_id):
        await recover_report_write(store, run_id)
        run = await asyncio.to_thread(store.get_run, run_id)
    response.headers["Cache-Control"] = "no-store"
    return run


@router.get("/api/runs/{run_id}/events")
def get_events(run_id: str, response: Response, store: StoreDep, after_seq: EventCursor = 0) -> dict:
    events = store.get_events(run_id, after_seq)
    if events is None:
        raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
    response.headers["Cache-Control"] = "no-store"
    return {"events": events, "next_after_seq": events[-1]["seq"] if events else after_seq}


@router.get("/api/runs/{run_id}/stream", response_class=StreamingResponse)
async def stream_run(
    run_id: str, config: ConfigDep, store: StoreDep, queue: QueueDep, after_seq: EventCursor = 0,
) -> StreamingResponse:
    initial = await asyncio.to_thread(store.get_event_batch, run_id, after_seq)
    if initial is None:
        raise HTTPException(status_code=404, detail=RUN_NOT_FOUND)
    return event_stream(replay_events(store, queue, run_id, after_seq, initial, config.stream_heartbeat_seconds))
