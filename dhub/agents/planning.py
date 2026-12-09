"""Main Agent investigation plan: schemas, task validation, published versions and closing gaps."""

from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..tools.utils.language import require_english_text
from .runtime import MAIN_AGENT

if TYPE_CHECKING:
    from .runtime import AgentRuntime, State


PlanText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400), AfterValidator(require_english_text),
]
TaskId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][A-Za-z0-9_-]{0,31}$")]
OPEN_TASK_STATUSES = {"pending", "in_progress"}


class PlanTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: TaskId = Field(description="Stable ID, such as T1. Retain the ID when revising the same task.")
    agent: Literal["domain", "code"]
    question: PlanText
    status: Literal["pending", "in_progress", "completed", "blocked", "skipped"]
    note: PlanText | None = Field(default=None, description="User-facing status note, required for blocked or skipped tasks.")

    @model_validator(mode="after")
    def validate_note(self):
        if self.status in {"blocked", "skipped"} and self.note is None:
            raise ValueError("Blocked and skipped tasks require a note.")
        return self


class InvestigationPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal: PlanText
    tasks: list[PlanTask] = Field(min_length=1, max_length=20)
    reason: PlanText = Field(description="Brief public explanation for creating or revising this plan.")
    scope: dict[PlanText, PlanText] | None = Field(default=None, max_length=8)
    candidate_steps: list[PlanText] | None = Field(default=None, max_length=12)

    @model_validator(mode="after")
    def validate_task_ids(self):
        if len({task.id for task in self.tasks}) != len(self.tasks):
            raise ValueError("Task IDs must be unique in the plan.")
        return self


def publish_plan(runtime: "AgentRuntime", state: "State", span: str, plan: dict) -> dict:
    """Emit the next public plan version unless nothing visible changed."""
    safe = runtime.safe_text
    public = {
        "goal": safe(plan["goal"], 400),
        "scope": {safe(key, 400): safe(value, 400) for key, value in plan["scope"].items()},
        "candidate_steps": [safe(step, 400) for step in plan["candidate_steps"]],
        "tasks": [
            {**task, "question": safe(task["question"], 400), "evidence_ids": runtime.task_evidence(task["id"]),
             **({"note": safe(task["note"], 400)} if "note" in task else {})}
            for task in plan["tasks"]
        ],
        "reason": safe(plan["reason"], 400),
    }
    previous = state["plan"]
    version = previous["version"] if previous else 0
    if previous == {**public, "version": version}:
        return previous
    snapshot = {**public, "version": version + 1}
    runtime.emit({"type": "plan.updated", "agent_id": MAIN_AGENT, "span_id": span, "plan": snapshot})
    state["plan"] = snapshot
    return snapshot


def finish_plan(runtime: "AgentRuntime", state: "State", span: str, reason: str) -> list[str]:
    """Block the tasks still open when the investigation ends and record each one as a gap."""
    plan = state["plan"]
    if plan is None:
        return []
    if any(task["status"] in OPEN_TASK_STATUSES for task in plan["tasks"]):
        tasks = [
            {**task, "status": "blocked", "note": reason} if task["status"] in OPEN_TASK_STATUSES else task
            for task in plan["tasks"]
        ]
        plan = publish_plan(runtime, state, span, {
            **plan, "tasks": tasks, "reason": "Record the gaps remaining at the end of the investigation.",
        })
    gaps = [f"{task['question']} · {task['note']}" for task in plan["tasks"] if task["status"] == "blocked"]
    for gap in gaps:
        runtime.note(gap)
    return gaps
