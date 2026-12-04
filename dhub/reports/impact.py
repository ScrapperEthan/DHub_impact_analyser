"""Impact report schemas and evidence validation."""

from typing import Literal

from pydantic import BaseModel, Field

from .checklist import ChecklistDraft, ground_checklist, valid_ids


class CurrentSupport(BaseModel):
    status: Literal["supported", "partially_supported", "change_required", "unknown"] = "unknown"
    reason: str = ""
    evidence_ids: list[str] = Field(default_factory=list)


class Impact(BaseModel):
    id: str
    kind: Literal["process", "business_rule", "code", "configuration", "test", "downstream", "conflict"]
    target: str
    effect: Literal["direct_change", "indirect_effect", "verify"]
    status: Literal["confirmed", "potential", "unknown"]
    reason: str
    evidence_ids: list[str] = Field(default_factory=list)
    related_item_ids: list[str] = Field(default_factory=list)


class Scenario(BaseModel):
    id: str | None = None
    name: str
    given: str = ""
    when: str = ""
    before: str | None = None
    proposed: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    existing_test_ids: list[str] = Field(default_factory=list)


class Report(BaseModel):
    requirement_summary: str
    summary: str
    assumptions: list[str] = Field(default_factory=list)
    current_support: CurrentSupport = Field(default_factory=CurrentSupport)
    impact_items: list[Impact] = Field(default_factory=list)
    regression_scenarios: list[Scenario] = Field(default_factory=list)
    coverage: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    checklist_assessment: ChecklistDraft | None = Field(
        default=None, description="Requirement-specific checklist items and investigation coverage by domain.",
    )


def ground_report(
    report: Report, evidence: dict[str, dict], *, requirement: str = "",
    investigation_spans: set[str] | None = None,
) -> dict:
    for row in (report.current_support, *report.impact_items, *report.regression_scenarios):
        row.evidence_ids = valid_ids(row.evidence_ids, evidence)
    if report.current_support.status != "unknown" and not report.current_support.evidence_ids:
        report.current_support = CurrentSupport(reason="This run found no traceable document or code evidence.")
    item_ids = {item.id for item in report.impact_items}
    for item in report.impact_items:
        item.related_item_ids = [key for key in item.related_item_ids if key in item_ids and key != item.id]
        if item.status == "confirmed" and not item.evidence_ids:
            item.status = "unknown"
            item.reason = "This impact needs traceable document or code evidence."
    supplied_ids = {scenario.id for scenario in report.regression_scenarios if scenario.id}
    used_ids = set()
    next_id = 1
    test_ids = {item.id for item in report.impact_items if item.kind == "test" and item.evidence_ids}
    for scenario in report.regression_scenarios:
        if not scenario.id or scenario.id in used_ids:
            while f"S{next_id}" in supplied_ids or f"S{next_id}" in used_ids:
                next_id += 1
            scenario.id = f"S{next_id}"
        used_ids.add(scenario.id)
        scenario.existing_test_ids = valid_ids(scenario.existing_test_ids, test_ids)
        if not scenario.evidence_ids:
            scenario.before = None
    output = report.model_dump(exclude={"checklist_assessment"})
    output["checklist_assessment"] = ground_checklist(
        report.checklist_assessment or ChecklistDraft(), requirement, output["impact_items"],
        output["regression_scenarios"], report.open_questions, evidence, investigation_spans or set(),
    )
    return {**output, "evidence": list(evidence.values())}
