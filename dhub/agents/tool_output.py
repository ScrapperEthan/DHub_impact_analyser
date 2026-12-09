"""Trace summaries, failure classification and recovery hints for source tool calls made by AgentRuntime."""

import logging
from collections.abc import Callable
from hashlib import sha256

from pydantic import ValidationError

from ..sources.utils import SourceError
from ..tools.registry import ToolDefinition
from .budget import Phase, RunBudget, RunDeadlineExceeded

log = logging.getLogger(__name__)
SEARCH_TOOLS = {"search_code", "search_documents"}
GRAPH_TOOLS = {"codegraph_explore", "codegraph_read_result"}
DEFAULT_HINT = "Adjust the arguments or use another source tool, or record the gap."
RECOVERY_HINTS = {
    "english_query_required": "Rephrase the query using English glossary terms and retry. Keep exact code identifiers.",
    "invalid_arguments": "Correct the arguments against the tool schema and retry once.",
    "invalid_read_size": "Use the max_chars range in the error message or omit max_chars. Read a narrower line range and use the returned continuation offsets for larger files.",
    "invalid_path": "Use a repository-relative path from search_code or list_files.",
    "file_not_found": "Find the path with list_files or search_code before reading.",
    "document_not_found": "Use page_id and version from list_documents or search_documents.",
    "section_not_found": "Search the page for a section_id or read the whole page.",
    "ambiguous_section": "Search the page and read by section_id.",
    "source_too_large": "Read a narrower line range or search for the relevant lines.",
    "unsupported_encoding": "The source is not UTF-8 text. Use another source and record the gap.",
    "timeout": "Narrow the query or path scope before retrying.",
    "source_timeout": "Narrow the query or path scope before retrying.",
    "repository_unavailable": "This repository cannot be read in this run. Use other sources and record the gap.",
    "repository_not_found": "Use a repo_id from the snapshot.",
    "git_read_failed": "Check the path and revision from the snapshot, then use other sources if it persists.",
    "knowledge_unavailable": "The Confluence snapshot is unavailable. Record the gap.",
    "graph_result_not_found": "Use a result_id returned by codegraph_explore in this run.",
    "evidence_not_found": "Use list_evidence to find an evidence ID in this run.",
    "invalid_evidence_offset": "Use next_offset to page the saved window or the source continuation to read beyond it.",
}
SUMMARY_FIELDS = (
    "section_id", "status", "total", "returned", "has_more", "truncated", "line_truncated",
    "start_line", "end_line", "next_offset", "next_start_line", "next_column_offset", "redacted",
)
GRAPH_SUMMARY_FIELDS = ("captured_count", "result_format", "repo_id", "provider")
COVERAGE_FIELDS = (
    "repo_id", "effective_scope", "returned", "captured_count", "has_more",
    "truncated", "result_format", "provider", "warning_count", "unavailable_count",
)
TOOL_ERROR_FIELDS = ("tool", "error", "message", "status", "input")


def summarize_result(
    output: dict, name: str, result: dict, trace_fields: tuple[str, ...], safe_text: Callable[[str, int], str],
    trace_input: Callable[..., dict],
) -> None:
    """Add the Trace summary of a returned tool result to output, keeping free text redacted and short."""
    graph_call = name in GRAPH_TOOLS
    if result.get("evidence_ids"):
        output["evidence_ids"] = result["evidence_ids"]
    if result.get("cache_hit"):
        output.update(cache_hit=True, original_tool_span_id=result["original_tool_span_id"])
    if name == "read_evidence":
        output.update(original_tool_span_id=result["original_tool_span_id"], returned_chars=result["returned_chars"],
                      source_truncated=bool(result["source_continuation"]))
    for key in ("results", "lines"):
        if isinstance(result.get(key), list):
            output["count"] = len(result[key])
    for key in SUMMARY_FIELDS + (GRAPH_SUMMARY_FIELDS if graph_call else ()):
        if key in result:
            value = result[key]
            output[key] = safe_text(value, 180) if isinstance(value, str) else value
    if graph_call and (result_id := result.get("result_id")):
        output["result_ref"] = sha256(result_id.encode("ascii")).hexdigest()[:16]
    if "effective_scope" in result:
        output["effective_scope"] = trace_input(result["effective_scope"], trace_fields, list_limit=16)
    if result.get("unavailable"):
        output["unavailable_count"] = len(result["unavailable"])
    if warnings := result.get("warnings"):
        if graph_call:
            output["warning_count"] = len(warnings)
        else:
            output["warnings"] = [safe_text(warning, 240) for warning in warnings[:3]]


def incomplete_source(name: str, result: dict, output: dict) -> tuple[str, str] | None:
    """Return the span status and limitation note when a tool answered with partial or unavailable sources."""
    if result.get("status") not in {"partial", "unavailable"}:
        return None
    detail = (
        f"CodeGraph coverage is {result['status']}."
        if name in GRAPH_TOOLS else " ".join(output.get("warnings", [])) or "Some requested sources are unavailable."
    )
    return "partial" if result["status"] == "partial" else "failed", f"{name} · {detail}"


def classify_failure(
    exc: Exception, name: str, definition: ToolDefinition, budget: RunBudget, phase: Phase,
    safe_text: Callable[[str, int], str],
) -> tuple[str, str, str]:
    """Map a tool exception to its error code, public summary and span status."""
    if isinstance(exc, SourceError):
        code = safe_text(str(exc.code), 80)
        return code, safe_text(str(exc), 240), "timeout" if "timeout" in code.lower() else "failed"
    if isinstance(exc, TimeoutError):
        if isinstance(exc, RunDeadlineExceeded):
            error = budget.timeout(phase)
            return error.code, str(error), "timeout"
        return "timeout", "The tool call timed out.", "timeout"
    if isinstance(exc, ValidationError):
        problems = exc.errors(include_input=False, include_context=False, include_url=False)
        if name == "read_file" and problems and all(problem["loc"] == ("max_chars",) for problem in problems):
            maximum = definition.tool.args["max_chars"]["maximum"]
            return "invalid_read_size", f"Use max_chars between 1 and {maximum}.", "failed"
        details = ". ".join(f"{'.'.join(map(str, problem['loc']))}: {problem['msg']}" for problem in problems[:3])
        return "invalid_arguments", safe_text(details, 240), "failed"
    if isinstance(exc, (TypeError, ValueError)):
        return "invalid_arguments", "The tool received invalid arguments.", "failed"
    log.warning("Tool %s failed (%s)", name, type(exc).__name__, exc_info=exc)
    return "tool_failed", f"The tool call failed ({type(exc).__name__}).", "failed"


def search_entry(name: str, input_summary: dict, output: dict, status: str) -> dict:
    """One search in the agent's recent history, which later assignments receive to avoid repeating it."""
    scope = output.get("effective_scope", input_summary)
    return {
        "tool": name, "query": input_summary.get("query"),
        "scope": {key: value for key, value in scope.items() if key != "query"},
        "returned": output.get("returned", 0), "status": output.get("status", status),
        "has_more": output.get("has_more"),
    }


def coverage_entry(name: str, input_summary: dict, output: dict, status: str, error_code: str | None) -> dict:
    """One search or graph call in the retrieval coverage that an investigator hands back to Main."""
    coverage = {key: output[key] for key in COVERAGE_FIELDS if key in output}
    if name in GRAPH_TOOLS and "repo_id" in input_summary:
        coverage["repo_id"] = input_summary["repo_id"]
    return {**coverage, "tool": name, "status": output.get("status", status), **({"error": error_code} if error_code else {})}


def failure_result(name: str, error_code: str, error_summary: str, status: str, input_summary: dict) -> dict:
    return {
        "error": error_code, "message": error_summary, "tool": name, "status": status,
        "input": input_summary, "hint": RECOVERY_HINTS.get(error_code, DEFAULT_HINT),
    }
