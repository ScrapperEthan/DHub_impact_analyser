"""List metadata for evidence windows captured in this run."""

from collections.abc import Callable
from typing import Annotated, Literal

from pydantic import Field, StrictInt

from .registry import ToolDefinition, define_tool
from .utils.paging import catalogue_page


def create_list_evidence_tool(
    index: Callable[[], list[dict]], task_evidence: Callable[[str], list[str]],
) -> ToolDefinition:
    def list_evidence(
        task_id: str | None = None,
        agent: Literal["main", "domain", "code"] | None = None,
        source_type: Literal["confluence", "code"] | None = None,
        query: Annotated[str, Field(max_length=160)] = "",
        offset: Annotated[StrictInt, Field(ge=0)] = 0,
        limit: Annotated[StrictInt, Field(ge=1, le=8)] = 6,
    ) -> dict:
        """Find existing evidence by task, original agent, source type or keyword in the locator. Returns metadata only."""
        term = query.strip().casefold()
        ids = set(task_evidence(task_id)) if task_id is not None else None
        rows = [row for row in index() if (
            (ids is None or row["evidence_id"] in ids)
            and (agent is None or row["agent"] == agent)
            and (source_type is None or row["source_type"] == source_type)
            and (not term or any(term in value.casefold() for value in row.values() if isinstance(value, str)))
        )]
        return catalogue_page(rows, offset, limit)

    return define_tool(list_evidence, trace_fields=("task_id", "agent", "source_type", "offset", "limit"))
