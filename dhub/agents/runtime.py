"""Shared tool execution, prompt loading and evidence tracking for the three agents."""

import json
import logging
import re
from collections import defaultdict, deque
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import contextmanager
from contextvars import copy_context
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from threading import Thread
from time import monotonic
from typing import TYPE_CHECKING, Literal, TypedDict, TypeVar
from uuid import uuid4

from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import ValidationError

from ..config import Settings
from ..llm import LLMError, create_client
from ..sources.utils import SourceError, relative_path
from ..tools.read_document import MAX_DOCUMENT_READ_CHARS
from ..tools.registry import ToolDefinition
from ..tools.utils.language import has_non_english_prose
from ..tools.utils.paging import bounded_size

if TYPE_CHECKING:
    from ..sources.manager import Sources

log = logging.getLogger(__name__)
PROMPT_DIR = Path(__file__).parent.parent / "prompts"
MAX_RUN_TOOLS = 50
MAX_INVESTIGATOR_TOOLS = 8
MAX_DELEGATIONS = 50
SEARCH_TOOLS = {"search_code", "search_documents"}
GRAPH_TOOLS = {"codegraph_explore", "codegraph_read_result"}
MAX_SEARCH_HISTORY = 8
TIME_LIMIT = "The run reached its time limit."
INVESTIGATION_CUTOFF = "The investigation stopped near its time limit."
TOOL_LIMIT = f"The run reached the limit of {MAX_RUN_TOOLS} source tool calls."
BUDGET_MESSAGE = "No call budget or time remains for this request. Finish from existing evidence and state the gap."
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
}
VERBATIM_FINDING_FIELDS = frozenset({
    "excerpt", "quote", "source_quote", "path", "symbol", "page_id", "section_id", "repo_id",
    "possible_identifiers", "config_keys",
})
T = TypeVar("T")
Phase = Literal["preparation", "normalization", "investigation", "report", "localization"]
TIMEOUT_CODES = {"global_timeout", "phase_timeout", "call_timeout"}


def token_usage(usage: dict) -> dict[str, int]:
    """Normalise Chat Completions and Responses usage fields when the gateway reports them."""
    fields = {
        "input": ("prompt_tokens", "input_tokens"),
        "output": ("completion_tokens", "output_tokens"),
        "total": ("total_tokens",),
    }
    counts = {}
    for name, keys in fields.items():
        value = next((usage[key] for key in keys if isinstance(usage.get(key), int)), None)
        if value is not None:
            counts[name] = value
    return counts


class RunDeadlineExceeded(TimeoutError):
    pass


def load_system_prompt(*names: str) -> str:
    return "\n\n".join(
        (PROMPT_DIR / filename).read_text(encoding="utf-8").strip()
        for filename in ("common.md", "glossary.md", *names)
    )


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def json_object(content: str | None) -> dict:
    text = (content or "").strip()
    if text.startswith("```") and text.endswith("```") and "\n" in text:
        text = text.split("\n", 1)[1][:-3].strip()
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        raise LLMError("The model did not return a valid JSON object.", code="invalid_json") from None
    if not isinstance(value, dict):
        raise LLMError("The model response must be a JSON object.", code="invalid_json")
    return value


@dataclass(frozen=True)
class RunBudget:
    started_at: float
    deadline: float
    report_reserve: float
    localization_reserve: float

    @classmethod
    def start(cls, settings: Settings, locale: str | None = None) -> "RunBudget":
        report, localization = settings.report_reserves(locale)
        start = monotonic()
        return cls(start, start + settings.run_timeout, report, localization)

    def phase_deadline(self, phase: Phase) -> float:
        if phase == "localization":
            return self.deadline
        english_deadline = self.deadline - self.localization_reserve
        if phase == "report":
            return english_deadline
        return english_deadline - self.report_reserve

    def model_deadline(self, phase: Phase) -> float:
        reserve = {"report": self.report_reserve, "localization": self.localization_reserve}.get(phase, 0)
        # Leave time inside each reserved phase for validation and terminal writes.
        return self.phase_deadline(phase) - min(1.0, reserve / 10)

    def remaining(self, phase: Phase, now: float) -> float:
        return max(0.0, self.phase_deadline(phase) - now)

    def timeout(self, phase: Phase, now: float | None = None) -> LLMError:
        now = monotonic() if now is None else now
        if now >= self.deadline:
            return LLMError(TIME_LIMIT, code="global_timeout")
        label = {
            "preparation": "Source preparation", "normalization": "Requirement normalization",
            "investigation": "The investigation", "report": "The English report", "localization": "Chinese localization",
        }[phase]
        return LLMError(f"{label} reached its time limit.", code="phase_timeout")

    def timing(self, phase: Phase, now: float) -> dict[str, int]:
        return {
            "remaining_total_ms": round(max(0, self.deadline - now) * 1000),
            "remaining_phase_ms": round(self.remaining(phase, now) * 1000),
        }


def phase_issue(
    emit: Callable[[dict], None], budget: RunBudget, phase: Phase, span: str, error: Exception,
    *, parent: str, reason: str, agent: str = "main", operation: str | None = None, task_id: str | None = None,
) -> dict:
    code = getattr(error, "code", "invalid_schema")
    issue = {"phase": phase, "error_code": code, "error_summary": reason}
    details = {"exception_type": type(error).__name__, **budget.timing(phase, monotonic())}
    if operation:
        details["operation"] = operation
    emit({
        **issue, "type": "phase.issue", "agent_id": agent, "span_id": span, "parent_span_id": parent,
        "status": "timeout" if code in TIMEOUT_CODES else "partial" if code == "investigation_cutoff" else "failed",
        "output_summary": details,
        **({"task_id": task_id} if task_id else {}),
    })
    log.warning("%s%s (%s) · %s · %s", phase, f"/{operation}" if operation else "", code, reason, details)
    return issue


def run_before_deadline(deadline: float, operation: Callable[..., T], /, *args, **kwargs) -> T:
    if monotonic() >= deadline:
        raise RunDeadlineExceeded(TIME_LIMIT)
    result: Future[T] = Future()

    def invoke() -> None:
        try:
            if monotonic() >= deadline:
                raise RunDeadlineExceeded(TIME_LIMIT)
            result.set_result(operation(*args, **kwargs))
        except BaseException as exc:
            result.set_exception(exc)

    # External reads can block inside an adapter. The caller owns all evidence and Trace writes.
    Thread(target=copy_context().run, args=(invoke,), daemon=True).start()
    try:
        value = result.result(timeout=max(0, deadline - monotonic()))
    except TimeoutError:
        if result.done() and monotonic() < deadline:
            raise
        raise RunDeadlineExceeded(TIME_LIMIT) from None
    except Exception:
        if monotonic() >= deadline:
            raise RunDeadlineExceeded(TIME_LIMIT) from None
        raise
    if monotonic() >= deadline:
        raise RunDeadlineExceeded(TIME_LIMIT)
    return value


class State(TypedDict, total=False):
    requirement: str
    plan: dict | None
    demo_case: bool
    domain: list[dict]
    code: list[dict]


class AgentRuntime:
    def __init__(
        self, settings: Settings, sources: "Sources", snapshot: dict, emit: Callable[[dict], None], *, budget: RunBudget,
    ):
        self.sources = sources
        self.snapshot = snapshot
        self.emit = emit
        self.settings = settings
        self.offline = settings.llm.provider == "offline"
        self.client = None if self.offline else create_client(settings.llm)
        self.budget = budget
        self.evidence: dict[str, dict] = {}
        self.limits: list[str] = []
        # Set when the model could not deliver the run's final output, as opposed to a bounded gap.
        self.failure: str | None = None
        self._report_finalizing = False
        self._limitation_count = 0
        self._search_history: dict[str, deque[dict]] = defaultdict(lambda: deque(maxlen=MAX_SEARCH_HISTORY))
        self._retrieval_coverage: dict[str, list[dict]] = defaultdict(list)
        self._tool_errors: dict[str, list[dict]] = defaultdict(list)
        self.source_span_ids: list[str] = []
        self._read_cache: dict[tuple, dict] = {}
        self._evidence_by_tool: dict[str, str] = {}
        self._evidence_by_task: dict[str, dict[str, None]] = defaultdict(dict)
        self.tool_count = 0
        self.span_count = 0
        self._span_tasks: dict[str, str] = {}
        self.llm_calls = 0
        self.llm_seconds = 0.0
        self.token_usage: dict[str, int] = {}

    def usage_summary(self) -> str:
        tokens = ", ".join(f"{key}={value}" for key, value in self.token_usage.items()) or "not reported"
        return (
            f"LLM calls={self.llm_calls} ({self.llm_seconds:.2f} s), source tools={self.tool_count}, "
            f"evidence={len(self.evidence)}, tokens {tokens}"
        )

    def begin_report_finalization(self) -> None:
        if not self._report_finalizing:
            self._report_finalizing = True
            self.emit({"type": "run.finalizing", "span_id": "run", "status": "running"})

    def has_tool_budget(self) -> bool:
        return self.tool_count < MAX_RUN_TOOLS and self.remaining() > 0

    def note(self, text: str):
        self._limitation_count += 1
        if text not in self.limits:
            self.limits.append(text)

    def remaining(self) -> float:
        return self.budget.remaining("investigation", monotonic())

    def can_investigate(self) -> bool:
        window = self.budget.phase_deadline("investigation") - self.budget.started_at
        return self.remaining() > min(12, window / 10)

    def check_phase(self, phase: Phase) -> None:
        now = monotonic()
        if now >= self.budget.phase_deadline(phase):
            raise self.budget.timeout(phase, now)

    def within_phase(self, phase: Phase, operation: Callable[..., T], /, *args, **kwargs) -> T:
        try:
            return run_before_deadline(self.budget.phase_deadline(phase), operation, *args, **kwargs)
        except RunDeadlineExceeded:
            raise self.budget.timeout(phase) from None

    def issue(self, phase: Phase, parent: str, error: Exception, *, agent: str = "main", operation: str | None = None) -> dict:
        return phase_issue(
            self.emit, self.budget, phase, self.new_span("issue"), error, parent=parent,
            reason=self.safe_text(" ".join(str(error).split()), 240), agent=agent, operation=operation,
            task_id=self._span_tasks.get(parent),
        )

    def new_span(self, prefix: str) -> str:
        self.span_count += 1
        return f"{prefix}-{self.span_count}-{uuid4().hex[:6]}"

    def redact_text(self, value: str, *, preserve_length: bool = False) -> str:
        def mask(secret: str) -> str:
            return "*" * len(secret) if preserve_length else "[redacted]"

        key = self.settings.llm.api_key
        if key:
            value = value.replace(key, mask(key))
        value = re.sub(
            r"(?i)\b(bearer\s+)([A-Za-z0-9._~+/=-]+)", lambda match: match[1] + mask(match[2]), value,
        )
        value = re.sub(
            r"(?i)\b((?:api[_-]?key|access[_-]?token|password|secret)\s*[=:]\s*)([^\s,;]+)",
            lambda match: match[1] + mask(match[2]), value,
        )
        return value

    def safe_text(self, value: str, limit: int) -> str:
        return self.redact_text(value)[:limit]

    def source_window_for_model(self, result: dict) -> dict:
        # Apply the same redactions to the returned and recorded source window.
        if "content" in result:
            original = result["content"]
            visible = self.redact_text(original, preserve_length=True)
            return {**result, "content": visible, "redacted": True} if visible != original else result
        if "lines" in result:
            original = result["lines"]
            visible = [{**line, "text": self.redact_text(line["text"], preserve_length=True)} for line in original]
            return {**result, "lines": visible, "redacted": True} if visible != original else result
        return result

    def trace_input(self, arguments: dict, fields: tuple[str, ...], *, list_limit: int = 8) -> dict:
        summary = {}
        for key in fields:
            value = arguments.get(key)
            if isinstance(value, str):
                summary[key] = self.safe_text(value, 180)
            elif isinstance(value, int):
                summary[key] = value
            elif isinstance(value, list):
                summary[key] = [self.safe_text(item, 80) for item in value[:list_limit] if isinstance(item, str)]
        return summary

    @contextmanager
    def agent_span(self, agent: str, stage: str, parent: str, task: dict | None = None):
        span = self.new_span(agent)
        start = monotonic()
        meta = {"agent_id": agent, "stage": stage, "span_id": span, "parent_span_id": parent}
        if task:
            meta["input_summary"] = self.trace_input(task, ("question", "task_id"))
        previous_limits = self._limitation_count
        self.emit({**meta, "type": "agent.started", "status": "running"})
        if task and task.get("task_id"):
            self._span_tasks[span] = task["task_id"]
        status = "succeeded"
        try:
            yield span
        except Exception:
            status = "failed"
            raise
        finally:
            self._span_tasks.pop(span, None)
            self._retrieval_coverage.pop(span, None)
            self._tool_errors.pop(span, None)
            if status == "succeeded" and self._limitation_count > previous_limits:
                status = "partial"
            self.emit({**meta, "type": "agent.finished", "status": status, "elapsed_ms": int((monotonic() - start) * 1000)})

    def _link_evidence(self, evidence_id: str, span: str, agent_span: str) -> None:
        self._evidence_by_tool[span] = evidence_id
        if task_id := self._span_tasks.get(agent_span):
            self._evidence_by_task[task_id][evidence_id] = None

    def task_evidence(self, task_id: str) -> list[str]:
        return list(self._evidence_by_task.get(task_id, {}))

    def evidence_since(self, source_start: int) -> list[dict]:
        ids = dict.fromkeys(self._evidence_by_tool[span] for span in self.source_span_ids[source_start:]
                            if span in self._evidence_by_tool)
        return [self.evidence[evidence_id] for evidence_id in ids]

    def record_evidence(self, evidence: dict, span: str, agent_span: str) -> str:
        evidence_id = f"E{len(self.evidence) + 1}"
        task_id = self._span_tasks.get(agent_span)
        self.evidence[evidence_id] = {
            **evidence,
            "evidence_id": evidence_id,
            "tool_span_id": span,
            **({"task_id": task_id} if task_id is not None else {}),
        }
        self._link_evidence(evidence_id, span, agent_span)
        return evidence_id

    def _read_key(self, name: str, definition: ToolDefinition, arguments: dict) -> tuple | None:
        if name not in {"read_document", "read_file"}:
            return None
        try:
            args = definition.tool.args_schema.model_validate(arguments).model_dump()
            if name == "read_document":
                doc = self.sources.knowledge.document(args["page_id"], args["version"])
                section = doc.section(args["section"], args["section_id"])
                return (name, doc.metadata["page_id"], doc.metadata["version"], section.section_id if section else None,
                        max(0, args["offset"]), bounded_size(args["limit"], MAX_DOCUMENT_READ_CHARS))
            repo = self.sources.repositories[args["repo_id"]]
            return (name, repo.repo_id, repo.commit_sha, relative_path(args["path"]), args["start_line"],
                    args["end_line"], args["column_offset"], args["max_chars"])
        except (KeyError, SourceError, ValidationError):
            # The actual tool reports validation and source errors in its normal Trace.
            return None

    def call_tool(
        self, agent: str, parent: str, tools: dict[str, ToolDefinition], name: str, arguments: dict, *, delegation: bool = False,
    ) -> dict:
        if not self.has_tool_budget():
            self.note(str(self.budget.timeout("investigation")) if self.remaining() <= 0 else TOOL_LIMIT)
            return {"error": "budget_exhausted", "message": BUDGET_MESSAGE}
        definition = tools.get(name)
        if definition is None:
            self.note("The model requested a tool outside this investigator's toolset.")
            return {"error": "unknown_tool", "message": "Use one of the tools offered in this request.", "available_tools": sorted(tools)}
        if delegation:
            if not self.can_investigate():
                self.note(INVESTIGATION_CUTOFF)
                return {"error": "budget_exhausted", "message": BUDGET_MESSAGE}
            try:
                return definition.tool.invoke(arguments)
            except (TypeError, ValueError, ValidationError):
                self.note("The investigation assignment had invalid arguments.")
                return {
                    "error": "invalid_arguments",
                    "message": "Send a non-empty question and, when a plan exists, a task_id from that plan.",
                }
        read_key = self._read_key(name, definition, arguments)
        if self.remaining() <= 0:
            self.note(str(self.budget.timeout("investigation")))
            return {"error": "budget_exhausted", "message": BUDGET_MESSAGE}
        cached = self._read_cache.get(read_key) if read_key is not None else None
        if cached is None:
            self.tool_count += 1
            if self.tool_count == MAX_RUN_TOOLS:
                self.note(TOOL_LIMIT)
        span = self.new_span("tool")
        self.source_span_ids.append(span)
        start = monotonic()
        meta = {
            "agent_id": agent, "tool_name": name, "span_id": span, "parent_span_id": parent,
            "input_summary": self.trace_input(arguments, definition.trace_fields),
        }
        self.emit({**meta, "type": "tool.started", "status": "running"})
        output = {}
        error_code = None
        error_summary = None
        status = "succeeded"
        graph_call = name in GRAPH_TOOLS
        try:
            deadline = self.budget.phase_deadline("investigation")
            if monotonic() >= deadline:
                raise RunDeadlineExceeded(TIME_LIMIT)
            if cached is not None:
                evidence_id, = cached["evidence_ids"]
                self._link_evidence(evidence_id, span, parent)
                result = {**cached, "cache_hit": True, "original_tool_span_id": self.evidence[evidence_id]["tool_span_id"]}
            else:
                result = run_before_deadline(deadline, definition.tool.invoke, arguments)
                if definition.evidence_factory:
                    result = self.source_window_for_model(result)
                    evidence = definition.evidence_factory(result)
                    if monotonic() >= deadline:
                        raise RunDeadlineExceeded(TIME_LIMIT)
                    if evidence:
                        if result.get("redacted"):
                            evidence["redacted"] = True
                        evidence_id = self.record_evidence(evidence, span, parent)
                        result = {**result, "evidence_ids": [evidence_id]}
                        if read_key is not None:
                            self._read_cache[read_key] = result
            if result.get("evidence_ids"):
                output["evidence_ids"] = result["evidence_ids"]
            if result.get("cache_hit"):
                output.update(cache_hit=True, original_tool_span_id=result["original_tool_span_id"])
            if read_key is not None and result.get("truncated"):
                result = {**result, "hint": "Continue from the returned continuation offsets or read a narrower window."}
            for key in ("results", "lines"):
                if isinstance(result.get(key), list):
                    output["count"] = len(result[key])
            for key in (
                "section_id", "status", "total", "returned", "has_more", "truncated", "line_truncated",
                "start_line", "end_line", "next_offset", "next_start_line", "next_column_offset", "redacted",
            ):
                if key in result:
                    value = result[key]
                    output[key] = self.safe_text(value, 180) if isinstance(value, str) else value
            if graph_call:
                for key in ("captured_count", "result_format", "repo_id", "provider"):
                    if key in result:
                        value = result[key]
                        output[key] = self.safe_text(value, 180) if isinstance(value, str) else value
                if result_id := result.get("result_id"):
                    output["result_ref"] = sha256(result_id.encode("ascii")).hexdigest()[:16]
            if "effective_scope" in result:
                output["effective_scope"] = self.trace_input(
                    result["effective_scope"], definition.trace_fields, list_limit=16,
                )
            if result.get("unavailable"):
                output["unavailable_count"] = len(result["unavailable"])
            if warnings := result.get("warnings"):
                if graph_call:
                    output["warning_count"] = len(warnings)
                else:
                    output["warnings"] = [self.safe_text(warning, 240) for warning in warnings[:3]]
            if result.get("status") in {"partial", "unavailable"}:
                status = "partial" if result["status"] == "partial" else "failed"
                detail = (
                    f"CodeGraph coverage is {result['status']}."
                    if graph_call else " ".join(output.get("warnings", [])) or "Some requested sources are unavailable."
                )
                self.note(f"{name} · {detail}")
            return result
        except SourceError as exc:
            error_code = self.safe_text(str(exc.code), 80)
            error_summary = self.safe_text(str(exc), 240)
            status = "timeout" if "timeout" in error_code.lower() else "failed"
        except TimeoutError as exc:
            if isinstance(exc, RunDeadlineExceeded):
                error = self.budget.timeout("investigation")
                error_code, error_summary = error.code, str(error)
            else:
                error_code, error_summary = "timeout", "The tool call timed out."
            status = "timeout"
        except ValidationError as exc:
            problems = exc.errors(include_input=False, include_context=False, include_url=False)
            if name == "read_file" and problems and all(problem["loc"] == ("max_chars",) for problem in problems):
                maximum = definition.tool.args["max_chars"]["maximum"]
                error_code = "invalid_read_size"
                error_summary = f"Use max_chars between 1 and {maximum}."
            else:
                details = ". ".join(
                    f"{'.'.join(map(str, problem['loc']))}: {problem['msg']}"
                    for problem in problems[:3]
                )
                error_code, error_summary = "invalid_arguments", self.safe_text(details, 240)
            status = "failed"
        except (TypeError, ValueError):
            error_code, error_summary, status = "invalid_arguments", "The tool received invalid arguments.", "failed"
        except Exception as exc:
            log.warning("Tool %s failed (%s)", name, type(exc).__name__, exc_info=True)
            error_code, error_summary, status = "tool_failed", f"The tool call failed ({type(exc).__name__}).", "failed"
        finally:
            if name in SEARCH_TOOLS:
                scope = output.get("effective_scope", meta["input_summary"])
                self._search_history[agent].append({
                    "tool": name, "query": meta["input_summary"].get("query"),
                    "scope": {key: value for key, value in scope.items() if key != "query"},
                    "returned": output.get("returned", 0), "status": output.get("status", status),
                    "has_more": output.get("has_more"),
                })
            if graph_call or name in SEARCH_TOOLS:
                coverage = {
                    key: output[key] for key in (
                        "repo_id", "effective_scope", "returned", "captured_count", "has_more",
                        "truncated", "result_format", "provider", "warning_count", "unavailable_count",
                    ) if key in output
                }
                if graph_call and "repo_id" in meta["input_summary"]:
                    coverage["repo_id"] = meta["input_summary"]["repo_id"]
                self._retrieval_coverage[parent].append({
                    **coverage, "tool": name, "status": output.get("status", status),
                    **({"error": error_code} if error_code else {}),
                })
            self.emit({
                **meta, "type": "tool.finished", "status": status,
                "elapsed_ms": int((monotonic() - start) * 1000), "output_summary": output,
                **({"error_code": error_code, "error_summary": error_summary} if error_code else {}),
            })
        self.note(f"{name} · {error_summary}")
        failure = {
            "error": error_code, "message": error_summary, "tool": name, "status": status,
            "input": meta["input_summary"], "hint": RECOVERY_HINTS.get(error_code, DEFAULT_HINT),
        }
        self._tool_errors[parent].append({key: failure[key] for key in ("tool", "error", "message", "status", "input")})
        return failure

    def chat(
        self, messages: list[dict], tools: list[dict] | None = None, *, span: str, agent: str = "main",
        phase: Phase = "investigation", operation: str = "model turn", counts: dict[str, int] | None = None,
    ) -> dict:
        start = monotonic()
        phase_deadline = self.budget.model_deadline(phase)
        deadline = min(phase_deadline, start + self.settings.llm.timeout)
        timeout = deadline - start
        if timeout <= 0:
            raise self.budget.timeout(phase, start)
        before = self.budget.timing(phase, start)
        remaining_calls = MAX_RUN_TOOLS - self.tool_count
        block = [
            "[Runtime Budget — authoritative, refreshed for this model call]",
            f"Phase: {phase}",
            f"Remaining total time: {before['remaining_total_ms'] / 1000:.3f}s",
            f"Remaining phase time: {before['remaining_phase_ms'] / 1000:.3f}s",
            f"Reserved English report time: {self.budget.report_reserve:g}s",
            f"Reserved Chinese localization time: {self.budget.localization_reserve:g}s",
        ]
        if phase == "investigation":
            block.append(f"Remaining global source tool calls: {remaining_calls}")
            block.extend(f"Remaining {name}: {value}" for name, value in (counts or {}).items())
            block.append("Prioritize unresolved high-impact questions. Avoid duplicate reads. "
                         "When time is low, finish with the findings and gaps already identified.")
        system_prompt = {**messages[0], "content": messages[0]["content"] + "\n\n" + "\n".join(block)}
        request = [system_prompt, *messages[1:]]
        self.llm_calls += 1
        call = self.llm_calls
        usage = {}
        tool_calls = None
        error = None
        try:
            result = run_before_deadline(deadline, self.client.chat, request, tools, timeout=timeout)
            usage = token_usage(result.usage)
            tool_calls = len(result.message.get("tool_calls") or [])
            if result.truncated:
                raise LLMError("The model response reached its output token limit.", code="token_limit")
            return result.message
        except RunDeadlineExceeded:
            error = (self.budget.timeout(phase) if deadline == phase_deadline else
                     LLMError("The model request reached its time limit.", code="call_timeout"))
            raise error from None
        except LLMError as exc:
            error = exc
            raise
        except TimeoutError:
            error = LLMError("The model request timed out.", code="call_timeout")
            raise error from None
        except Exception as exc:
            error = LLMError(f"The model adapter failed ({type(exc).__name__}).", code="gateway_protocol")
            raise error from None
        finally:
            end = monotonic()
            self.llm_seconds += end - start
            for key, value in usage.items():
                self.token_usage[key] = self.token_usage.get(key, 0) + value
            status = "succeeded" if error is None else "timeout" if error.code in TIMEOUT_CODES else "failed"
            event = {
                "type": "llm.finished", "span_id": self.new_span("llm"), "parent_span_id": span,
                "agent_id": agent, "phase": phase, "status": status, "elapsed_ms": round((end - start) * 1000),
                "input_summary": {
                    **before, "call": call, "operation": operation, "timeout_ms": round(timeout * 1000),
                    "offered_tools": len(tools or []),
                    "remaining_source_calls": remaining_calls if phase == "investigation" else None,
                    **{f"remaining_{key.replace(' ', '_')}": value for key, value in (counts or {}).items()},
                },
                "output_summary": {
                    **self.budget.timing(phase, end), "tool_calls": tool_calls, "usage": usage or None,
                    "remaining_source_calls": MAX_RUN_TOOLS - self.tool_count if phase == "investigation" else None,
                },
            }
            if task_id := self._span_tasks.get(span):
                event["task_id"] = task_id
            if error:
                event.update(error_code=error.code, error_summary=self.safe_text(" ".join(str(error).split()), 240))
            self.emit(event)
            log.info("LLM round-trip %d (%s/%s) %.2f s · %s · tokens %s", call, agent, phase,
                     end - start, error.code if error else status, usage or "not reported")

    def tool_message(
        self, call: dict, invoke: Callable[[str, dict], dict] | None = None, *, note_invalid: bool = True,
    ) -> dict:
        if invoke is None:
            result = {"error": "budget_exhausted", "message": BUDGET_MESSAGE}
        else:
            try:
                arguments = json_object(call["function"]["arguments"])
            except LLMError:
                if note_invalid:
                    self.note("The model returned tool arguments that could not be parsed.")
                result = {"error": "invalid_arguments", "message": "Send the tool arguments as one JSON object."}
            else:
                result = invoke(call["function"]["name"], arguments)
        return {"role": "tool", "tool_call_id": call["id"], "content": as_json(result)}

    def chat_with_tools(
        self,
        agent: str,
        span: str,
        messages: list[dict],
        tools: dict[str, ToolDefinition],
    ) -> str | None:
        tool_schema = [convert_to_openai_tool(definition.tool) for definition in tools.values()]
        count = 0

        def invoke(name: str, arguments: dict) -> dict:
            return self.call_tool(agent, span, tools, name, arguments)

        for _ in range(MAX_INVESTIGATOR_TOOLS + 1):
            active_tools = tool_schema if count < MAX_INVESTIGATOR_TOOLS and self.has_tool_budget() and self.can_investigate() else None
            message = self.chat(messages, active_tools, agent=agent, span=span,
                                counts={"investigator source tool calls": MAX_INVESTIGATOR_TOOLS - count})
            calls = message.get("tool_calls", [])
            if not calls:
                return message.get("content")
            if not active_tools:
                raise LLMError("The investigator returned tool calls during its findings turn.", code="illegal_tool_calls")
            messages.append(message)
            for call in calls:
                if count < MAX_INVESTIGATOR_TOOLS and self.has_tool_budget() and self.can_investigate():
                    count += 1
                    messages.append(self.tool_message(call, invoke))
                else:
                    self.note(INVESTIGATION_CUTOFF if not self.can_investigate() else "The investigator reached its tool call limit.")
                    messages.append(self.tool_message(call))
        raise LLMError("The investigator reached its model turn limit.")

    def investigate(
        self,
        agent: str,
        span: str,
        stage: str,
        system_prompt: str,
        tools: dict[str, ToolDefinition],
        data: dict,
    ) -> dict:
        if history := self._search_history.get(agent):
            data = {**data, "search_history": list(history)}
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": as_json(data)},
        ]
        try:
            content = self.chat_with_tools(agent, span, messages, tools)
            findings = json_object(content)
            if has_non_english_prose(findings, verbatim_fields=VERBATIM_FINDING_FIELDS):
                repaired = self.chat([
                    *messages,
                    {"role": "assistant", "content": content},
                    {"role": "system", "content": (
                        "Return the same findings as one JSON object in English. "
                        "Keep exact identifiers, quotations, facts, and evidence IDs."
                    )},
                ], agent=agent, span=span, operation="findings language repair")
                if repaired.get("tool_calls"):
                    raise LLMError("Findings repair cannot use tools.", code="illegal_tool_calls")
                findings = json_object(repaired.get("content"))
                if has_non_english_prose(findings, verbatim_fields=VERBATIM_FINDING_FIELDS):
                    raise LLMError("The investigator did not return findings in English.", code="findings_language")
        except LLMError as exc:
            issue = self.issue("investigation", span, exc, agent=agent, operation="investigator findings")
            self.note(f"{stage} · {issue['error_summary']}")
            findings = {"open_questions": [f"Investigation incomplete. See the trace for {stage.lower()}."]}
        findings.pop("retrieval_coverage", None)
        findings.pop("tool_errors", None)
        if coverage := self._retrieval_coverage.pop(span, []):
            findings["retrieval_coverage"] = coverage
        if errors := self._tool_errors.pop(span, []):
            # Main sees which source reads failed and why, so it can retry, redirect or record the gap.
            findings["tool_errors"] = errors
        return findings
