"""Read a page of an existing redacted evidence window without reopening its source."""

from collections.abc import Callable
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..sources.utils import SourceError
from .registry import ToolDefinition, define_tool


MAX_EVIDENCE_READ_CHARS = 2400


class EvidenceWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(description="Evidence ID from this run's index.")
    offset: StrictInt = Field(default=0, ge=0, description="Character offset within the saved window.")
    limit: StrictInt = Field(default=MAX_EVIDENCE_READ_CHARS, ge=1, le=MAX_EVIDENCE_READ_CHARS)


def create_read_evidence_tool(evidence: dict[str, dict], locator: Callable[[dict], dict]) -> ToolDefinition:
    def read_evidence(evidence_id: str, offset: int = 0, limit: int = MAX_EVIDENCE_READ_CHARS) -> dict:
        """Read the retained text for an evidence ID in this run. Offsets are characters within the saved window.

        Use next_offset to continue the saved excerpt. For more original content use the source tool and source_continuation.
        """
        entry = evidence.get(evidence_id)
        if entry is None:
            raise SourceError("evidence_not_found", "Use an evidence ID from the current run's evidence index.")
        content = entry["excerpt"]
        if offset >= len(content):
            raise SourceError("invalid_evidence_offset", "Use an offset within the saved window or the returned next_offset.")
        end = min(offset + limit, len(content))
        remaining = end < len(content)
        continuation = {
            key: entry[key] for key in ("next_offset", "next_start_line", "next_column_offset")
            if entry.get(key) is not None
        } if entry.get("truncated") else None
        return {
            "evidence": locator(entry), "evidence_ids": [evidence_id], "original_tool_span_id": entry["tool_span_id"],
            "excerpt": content[offset:end], "offset": offset, "returned_chars": end - offset, "window_chars": len(content),
            "has_more": remaining, "next_offset": end if remaining else None, "source_continuation": continuation,
        }

    return define_tool(read_evidence, args_schema=EvidenceWindow, trace_fields=("evidence_id", "offset", "limit"))
