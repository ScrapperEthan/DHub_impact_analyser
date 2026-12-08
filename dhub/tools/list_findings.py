"""Page the structured findings retained by the current investigation."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt

from .registry import ToolDefinition, define_tool
from .utils.paging import catalogue_page


def create_list_findings_tool(findings: list[dict]) -> ToolDefinition:
    def list_findings(
        finding_id: str | None = None,
        task_id: str | None = None,
        agent: Literal["main", "domain", "code"] | None = None,
        query: Annotated[str, Field(max_length=160)] = "",
        offset: Annotated[StrictInt, Field(ge=0)] = 0,
        limit: Annotated[StrictInt, Field(ge=1, le=6)] = 4,
    ) -> dict:
        """Find shared findings by ID, task, agent or keyword. Use evidence_ids with read_evidence for the source text."""
        term = query.strip().casefold()
        rows = [row for row in findings if (
            (finding_id is None or row["finding_id"] == finding_id)
            and (task_id is None or row["task_id"] == task_id)
            and (agent is None or row["agent"] == agent)
            and (not term or term in str(row).casefold())
        )]
        return catalogue_page(rows, offset, limit)

    return define_tool(list_findings, trace_fields=("finding_id", "task_id", "agent", "offset", "limit"))
