"""Run deadlines shared by the agents: phase limits, deadline-bounded calls and stage diagnostics.

Agent code reads the time through now(), so a test can drive the whole run with one clock.
"""

import logging
from collections.abc import Callable
from concurrent.futures import Future
from contextvars import copy_context
from dataclasses import dataclass
from threading import Thread
from time import monotonic
from typing import Literal, TypeVar

from ..config import Settings
from ..llm import LLMError

log = logging.getLogger(__name__)
T = TypeVar("T")
Phase = Literal["preparation", "normalization", "investigation", "report", "localization"]
TIME_LIMIT = "The run reached its time limit."
TIMEOUT_CODES = {"global_timeout", "phase_timeout", "call_timeout"}


def now() -> float:
    return monotonic()


class RunDeadlineExceeded(TimeoutError):
    pass


@dataclass(frozen=True)
class RunBudget:
    started_at: float
    deadline: float
    report_reserve: float
    localization_reserve: float

    @classmethod
    def start(cls, settings: Settings, locale: str | None = None) -> "RunBudget":
        report, localization = settings.report_reserves(locale)
        start = now()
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

    def remaining(self, phase: Phase, at: float) -> float:
        return max(0.0, self.phase_deadline(phase) - at)

    def timeout(self, phase: Phase, at: float | None = None) -> LLMError:
        at = now() if at is None else at
        if at >= self.deadline:
            return LLMError(TIME_LIMIT, code="global_timeout")
        label = {
            "preparation": "Source preparation", "normalization": "Requirement normalization",
            "investigation": "The investigation", "report": "The English report", "localization": "Chinese localization",
        }[phase]
        return LLMError(f"{label} reached its time limit.", code="phase_timeout")

    def timing(self, phase: Phase, at: float) -> dict[str, int]:
        return {
            "remaining_total_ms": round(max(0, self.deadline - at) * 1000),
            "remaining_phase_ms": round(self.remaining(phase, at) * 1000),
        }


def phase_issue(
    emit: Callable[[dict], None], budget: RunBudget, phase: Phase, span: str, error: Exception,
    *, parent: str, reason: str, agent: str = "main", operation: str | None = None, task_id: str | None = None,
) -> dict:
    code = getattr(error, "code", "invalid_schema")
    issue = {"phase": phase, "error_code": code, "error_summary": reason}
    details = {"exception_type": type(error).__name__, **budget.timing(phase, now())}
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
    if now() >= deadline:
        raise RunDeadlineExceeded(TIME_LIMIT)
    result: Future[T] = Future()

    def invoke() -> None:
        try:
            if now() >= deadline:
                raise RunDeadlineExceeded(TIME_LIMIT)
            result.set_result(operation(*args, **kwargs))
        except BaseException as exc:
            result.set_exception(exc)

    # External reads can block inside an adapter. The caller owns all evidence and Trace writes.
    Thread(target=copy_context().run, args=(invoke,), daemon=True).start()
    try:
        value = result.result(timeout=max(0, deadline - now()))
    except TimeoutError:
        if result.done() and now() < deadline:
            raise
        raise RunDeadlineExceeded(TIME_LIMIT) from None
    except Exception:
        if now() >= deadline:
            raise RunDeadlineExceeded(TIME_LIMIT) from None
        raise
    if now() >= deadline:
        raise RunDeadlineExceeded(TIME_LIMIT)
    return value
