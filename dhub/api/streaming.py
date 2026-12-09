"""NDJSON event streams shared by Chat delivery and Report replay. Each line is one JSON event."""

import json
from collections.abc import AsyncIterator

from fastapi.responses import StreamingResponse

EVENT_STREAM_HEADERS = {"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"}
EVENT_STREAM_TYPE = "application/x-ndjson"


def event_line(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n"


def event_stream(lines: AsyncIterator[str], headers: dict[str, str] | None = None) -> StreamingResponse:
    return StreamingResponse(lines, media_type=EVENT_STREAM_TYPE, headers={**EVENT_STREAM_HEADERS, **(headers or {})})
