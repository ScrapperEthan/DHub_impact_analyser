"""Validate checklist drafts and build a versioned review view from the run's evidence."""

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .locale import ReportLocale, report_text

Role = Literal["BA", "Dev", "QA"]
Verdict = Literal["impacted", "potential", "not_impacted", "not_applicable", "unknown"]
Effect = Literal["direct_change", "indirect_effect", "verify"]
ROLES = ("BA", "Dev", "QA")
TEMPLATE = json.loads(Path(__file__).with_name("checklist_template.json").read_text(encoding="utf-8"))
JIRA_KEY = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")


class RequirementInfo(BaseModel):
    jira_id: str | None = None
    title: str | None = None
    change_type: str | None = None
    participants: dict[Role, str] = Field(default_factory=dict)
    assessment_date: str | None = None
    scope: str = ""


class Check(BaseModel):
    check_id: str
    role: Role
    question: str = ""
    conclusion: str = ""
    scope: str = ""
    status: Verdict = "unknown"
    requirement_quote: str = ""
    impact_item_ids: list[str] = Field(default_factory=list)
    regression_scenario_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    investigation_span_ids: list[str] = Field(default_factory=list)


class ModuleDraft(BaseModel):
    module_id: str
    checks: list[Check] = Field(default_factory=list)


class ScopeImpact(BaseModel):
    target: str
    effect: Effect = "verify"
    reason: str = ""
    impact_item_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)


class ScopeSummary(BaseModel):
    subsystems: list[ScopeImpact] = Field(default_factory=list)
    environments: list[ScopeImpact] = Field(default_factory=list)
    storage: list[ScopeImpact] = Field(default_factory=list)
    configuration: list[ScopeImpact] = Field(default_factory=list)


class FollowUp(BaseModel):
    question: str
    module_ids: list[str] = Field(default_factory=list)
    contract: str = ""
    owner: str | None = None
    follow_up_role: Role | None = None
    status: Literal["open", "closed"] = "open"
    resolution: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class ChecklistDraft(BaseModel):
    requirement_info: RequirementInfo = Field(default_factory=RequirementInfo)
    modules: list[ModuleDraft] = Field(default_factory=list)
    scope_summary: ScopeSummary = Field(default_factory=ScopeSummary)
    open_questions: list[FollowUp] = Field(default_factory=list)
    dependencies: list[FollowUp] = Field(default_factory=list)


def checklist_modules(locale: ReportLocale) -> list[dict]:
    return [
        {
            "module_id": module["module_id"],
            "title": module["title"][locale],
            "checks": [
                {
                    "check_id": f"{module['module_id']}-{role.upper()}",
                    "role": role,
                    "question": text[locale],
                }
                for role, text in module["questions"].items()
            ],
        }
        for module in TEMPLATE["modules"]
    ]


def valid_ids(ids: list[str], available) -> list[str]:
    return list(dict.fromkeys(key for key in ids if key in available))


def _user_value(value: str | None, requirement: str) -> str | None:
    value = (value or "").strip()
    return value if value and value in requirement else None


def _ground_check(
    check: Check, requirement: str, impacts: dict, scenarios: dict, evidence: dict,
    investigation_spans: set[str], locale: ReportLocale,
) -> dict:
    impact_ids = valid_ids(check.impact_item_ids, impacts)
    scenario_ids = valid_ids(check.regression_scenario_ids, scenarios)
    evidence_ids = valid_ids(check.evidence_ids, evidence)
    span_ids = valid_ids(check.investigation_span_ids, investigation_spans)
    scope_basis = _user_value(check.requirement_quote, requirement) if check.status == "not_applicable" else None
    reviewed = bool(evidence_ids or span_ids or scope_basis)
    status = check.status
    needs_evidence = status in {"impacted", "not_impacted", "not_applicable"}
    conclusion = check.conclusion
    if needs_evidence and not (evidence_ids or scope_basis):
        status = "unknown"
        conclusion = report_text(locale, "This conclusion needs traceable evidence.", "此结论仍需可追溯的证据。")
    elif not reviewed:
        status = "unknown"
        conclusion = ""
    if not conclusion:
        conclusion = report_text(
            locale, "The available investigation did not resolve this check.", "现有调查未能核实此项。",
        ) if reviewed else report_text(
            locale, "This run did not establish coverage for this check.", "本次运行尚未核查此项。",
        )
    return {
        **check.model_dump(exclude={"requirement_quote"}),
        "status": status,
        "conclusion": conclusion,
        "assessment_stage": "reviewed" if reviewed else "unassessed",
        "requirement_quote": scope_basis,
        "evidence_ids": evidence_ids,
        "investigation_span_ids": span_ids,
        "impact_item_ids": impact_ids,
        "regression_scenario_ids": scenario_ids,
    }


def _module_status(checks: list[dict]) -> str:
    verdicts = {check["status"] for check in checks}
    for status in ("impacted", "potential", "unknown", "not_impacted", "not_applicable"):
        if status in verdicts:
            return status
    return "unknown"


def _follow_up(row: FollowUp, module_ids: set[str], evidence: dict, requirement: str) -> dict:
    refs = valid_ids(row.evidence_ids, evidence)
    closed = row.status == "closed" and row.resolution and (refs or _user_value(row.resolution, requirement))
    return {
        **row.model_dump(),
        "module_ids": valid_ids(row.module_ids, module_ids),
        "owner": _user_value(row.owner, requirement),
        "evidence_ids": refs,
        "status": "closed" if closed else "open",
        "resolution": row.resolution if closed else None,
    }


def ground_checklist(
    draft: ChecklistDraft, requirement: str, impact_items: list[dict], regression_scenarios: list[dict],
    questions: list[str], evidence: dict, investigation_spans: set[str], locale: ReportLocale,
) -> dict:
    impacts = {item["id"]: item for item in impact_items}
    scenarios = {row["id"]: row for row in regression_scenarios}
    proposed = {}
    for group in draft.modules:
        proposed.setdefault(group.module_id, []).extend(group.checks)
    modules = []
    for module in checklist_modules(locale):
        templates = {row["check_id"]: row for row in module["checks"]}
        checks = {key: Check(**row) for key, row in templates.items()}
        seen = set()
        for check in proposed.get(module["module_id"], []):
            if check.check_id in seen:
                continue
            template = templates.get(check.check_id)
            if template:
                check = check.model_copy(update={"question": template["question"], "role": template["role"]})
            elif not check.check_id.startswith(module["module_id"] + "-") or not check.question.strip():
                continue
            seen.add(check.check_id)
            checks[check.check_id] = check
        grounded = [
            _ground_check(check, requirement, impacts, scenarios, evidence, investigation_spans, locale)
            for check in checks.values()
        ]
        modules.append({
            **module, "checks": grounded, "status": _module_status(grounded),
            "reviewed_count": sum(check["assessment_stage"] == "reviewed" for check in grounded),
        })

    info = draft.requirement_info.model_dump()
    for key in ("jira_id", "title", "change_type", "assessment_date"):
        info[key] = _user_value(info[key], requirement)
    if info["jira_id"] is None and (match := JIRA_KEY.search(requirement)):
        info["jira_id"] = match.group()
    info["participants"] = {
        role: name for role, value in info["participants"].items() if (name := _user_value(value, requirement))
    }

    module_ids = {module["module_id"] for module in modules}
    open_questions = {row.question: row for row in draft.open_questions if row.question.strip()}
    for question in questions:
        open_questions.setdefault(question, FollowUp(question=question))

    scope_summary = ScopeSummary()
    for field in ScopeSummary.model_fields:
        for impact in getattr(draft.scope_summary, field):
            refs = valid_ids(impact.evidence_ids, evidence)
            related = valid_ids(impact.impact_item_ids, impacts)
            confirmed = any(impacts[key]["status"] == "confirmed" for key in related)
            row = impact.model_copy(update={
                "effect": impact.effect if refs or confirmed else "verify",
                "evidence_ids": refs,
                "impact_item_ids": related,
            })
            getattr(scope_summary, field).append(row)
    if not scope_summary.subsystems:
        scope_summary.subsystems = [
            ScopeImpact(
                target=item["target"],
                effect=item["effect"] if item["status"] == "confirmed" else "verify",
                reason=item["reason"], evidence_ids=item["evidence_ids"], impact_item_ids=[item["id"]],
            )
            for item in impact_items if item["kind"] in {"process", "code", "downstream"}
        ]

    return {
        "schema_version": 1,
        "template_version": TEMPLATE["template_version"],
        "requirement_info": info,
        "radar": [
            {
                "radar_id": f"R{index:02d}", "title": module["title"], "module_ids": [module["module_id"]],
                "status": module["status"], "reviewed_count": module["reviewed_count"],
                "check_count": len(module["checks"]),
                "reason": next(
                    (check["conclusion"] for check in module["checks"]
                     if check["status"] == module["status"] and check["assessment_stage"] == "reviewed"),
                    report_text(locale, "Review the outstanding checks.", "请查看尚待核查的项目。"),
                ),
            }
            for index, module in enumerate(modules[:4], 1)
        ],
        "modules": modules,
        "scope_summary": scope_summary.model_dump(),
        "open_questions": [_follow_up(row, module_ids, evidence, requirement) for row in open_questions.values()],
        "dependencies": [
            _follow_up(row, module_ids, evidence, requirement) for row in draft.dependencies if row.question.strip()
        ],
        "sign_off": {role: "pending_review" for role in ROLES},
    }
