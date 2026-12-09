"""Diagnostic error responses shared by the routes: error codes in headers, queue rejections and app-wide handlers."""

import logging
import sqlite3
from collections.abc import Collection
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..agents.dispatch import QueueRejected

LOGGER = logging.getLogger(__name__)
STORAGE_ERROR = "Analysis storage is temporarily unavailable."
QUEUE_TIMEOUT = "The task expired in the queue before execution began."
QUEUE_REJECTIONS = {
    "QUEUE_FULL": "The task queue is full. Try again after a waiting task starts or ends.",
    "SERVICE_STOPPING": "The service is shutting down. Try again after it restarts.",
}


def diagnostic_headers(code: str, category: str, request_id: str | None = None) -> dict:
    headers = {"X-DHub-Error-Code": code, "X-DHub-Error-Category": category, "Cache-Control": "no-store"}
    if request_id:
        headers["X-DHub-Request-ID"] = request_id
    return headers


def queue_rejection(exc: QueueRejected, task_id: str, *, kind: str) -> HTTPException:
    LOGGER.warning("%s %s rejected code=%s · %s", kind, task_id, exc.code, QUEUE_REJECTIONS[exc.code])
    return HTTPException(status_code=503, detail=QUEUE_REJECTIONS[exc.code],
                         headers=diagnostic_headers(exc.code, "queue", task_id if kind == "Chat" else None))


def validation_id(value) -> str:
    """Echo a client UUID4 so the page can match the rejection. Otherwise issue a new ID for the logs."""
    if isinstance(value, str) and len(value) <= 36:
        try:
            identifier = UUID(value)
            if identifier.version == 4:
                return str(identifier)
        except ValueError:
            pass
    return str(uuid4())


def install_error_handlers(application: FastAPI, *, request_id_paths: Collection[str]) -> None:
    """Add diagnostic headers to validation and storage errors. Routes in request_id_paths echo the body's request_id."""

    @application.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        body = exc.body if isinstance(exc.body, dict) else {}
        request_id = validation_id(body.get("request_id")) if request.url.path in request_id_paths else None
        fields = [{key: issue[key] for key in ("loc", "type", "msg")} for issue in exc.errors()[:8]]
        LOGGER.info("%s rejected code=VALIDATION_ERROR request_id=%s fields=%s", request.url.path, request_id,
                    [field["loc"] for field in fields])
        return JSONResponse({"detail": fields}, status_code=422,
                            headers=diagnostic_headers("VALIDATION_ERROR", "http", request_id))

    @application.exception_handler(sqlite3.Error)
    async def storage_error(request: Request, exc: sqlite3.Error) -> JSONResponse:
        LOGGER.error("Report database request failed run_id=%s code=STORE_ERROR exception=%s",
                     request.path_params.get("run_id"), type(exc).__name__)
        return JSONResponse({"detail": STORAGE_ERROR}, status_code=503, headers=diagnostic_headers("STORE_ERROR", "storage"))
