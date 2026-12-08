"""Validate a Main assignment and return the investigator's findings."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from .language import has_non_latin_letters

if TYPE_CHECKING:
    from ...agents.code import CodeInvestigator
    from ...agents.domain import DomainKnowledgeInvestigator
    from ...agents.runtime import AgentRuntime, State


def run_investigation(
    investigator: DomainKnowledgeInvestigator | CodeInvestigator, question: str, task_id: str | None,
    *, runtime: AgentRuntime, findings: State, span: str, publish_plan: Callable[[dict], dict],
) -> dict:
    question = question.strip()
    if not question:
        raise ValueError("Investigation question is empty")
    plan = findings["plan"]
    if has_non_latin_letters(question, allow_code_references=True):
        return {
            "error": "english_required",
            "message": "Write the investigation question in English using the project glossary.",
            "plan": plan,
        }
    assignment = {"agent": investigator.agent_id, "question": question}
    if task_id is not None:
        task = next((task for task in (plan or {}).get("tasks", []) if task["id"] == task_id), None)
        if task is None:
            return {"error": "unknown_task_id", "message": "Use a task ID from the current plan.", "plan": plan}
        if task["agent"] != investigator.agent_id:
            return {"error": "task_agent_mismatch", "message": "Use the investigator assigned to this task.", "plan": plan}
        assignment["task_id"] = task_id
    elif plan is not None:
        return {"error": "task_id_required", "message": "Include the task ID from the current plan.", "plan": plan}

    source_start = len(runtime.source_span_ids)
    notes_start = len(runtime.limits)
    # Chat can keep its original transcript. A self-contained English assignment
    # supplies the investigation request when the latest message is in another language.
    investigation = (
        {**findings, "requirement": question}
        if has_non_latin_letters(findings["requirement"], allow_code_references=True) else findings
    )
    try:
        raw = investigator.run(investigation, span, assignment)
    finally:
        if plan is not None:
            plan = publish_plan(plan)
    finding = runtime.record_finding(findings, investigator.agent_id, assignment, raw, source_start=source_start)
    ids = runtime.evidence_ids_since(source_start) + finding["evidence_ids"]
    return {
        "findings": finding,
        "evidence_index": runtime.evidence_index(ids),
        "limitations": runtime.limits[notes_start:],
        "investigation_span_ids": finding["investigation_span_ids"],
        **({"task_id": task_id, "plan": plan} if plan is not None else {}),
    }
