"""Validate checklist drafts and build a versioned review view from the run's evidence."""

import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Role = Literal["BA", "Dev", "QA"]
Verdict = Literal["impacted", "potential", "not_impacted", "not_applicable", "unknown"]
Effect = Literal["direct_change", "indirect_effect", "verify"]
ROLES = ("BA", "Dev", "QA")
TEMPLATE = json.loads(Path(__file__).with_name("checklist_template.json").read_text(encoding="utf-8"))
INVESTIGATION_GUIDELINES = TEMPLATE["modules"]
DOMAIN_IDS = {module["module_id"] for module in INVESTIGATION_GUIDELINES}
CHECKLIST_SCHEMA_VERSION = 2
STATUS_ORDER = ("impacted", "potential", "unknown", "not_impacted", "not_applicable")
JIRA_KEY = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")
NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RequirementInfo(BaseModel):
    jira_id: str | None = None
    title: str | None = None
    change_type: str | None = None
    participants: dict[Role, str] = Field(default_factory=dict)
    assessment_date: str | None = None
    scope: str = ""


class ReviewDraft(BaseModel):
    conclusion: str = ""
    status: Verdict = Field(
        default="unknown", description="Use unknown for unresolved or unchecked work. Supply real evidence or spans for work attempted.",
    )
    requirement_quote: str = ""
    evidence_ids: list[str] = Field(default_factory=list)
    investigation_span_ids: list[str] = Field(default_factory=list)


class Check(ReviewDraft):
    check_id: NonBlankText = Field(description="Unique in this assessment, prefixed with the module ID and a hyphen.")
    role: Role
    question: NonBlankText = Field(description="A specific English question that can be reviewed independently.")
    conclusion: NonBlankText = Field()
    scope: NonBlankText
    impact_item_ids: list[str] = Field(default_factory=list)
    regression_scenario_ids: list[str] = Field(default_factory=list)


class DomainCoverage(ReviewDraft):
    scope: list[NonBlankText] = Field(default_factory=list, description="Actual investigated paths or conditions.")
    gaps: list[NonBlankText] = Field(default_factory=list, description="Uncovered scope, missing evidence, or next checks.")
    reviewed_roles: list[Role] = Field(default_factory=list, description="Roles with investigation recorded in this coverage.")


class ModuleDraft(BaseModel):
    module_id: str = Field(description="One of the seven module IDs supplied in the investigation guidelines.")
    checks: list[Check] = Field(default_factory=list)
    coverage: DomainCoverage | None = Field(default=None, description="Investigation coverage even if this domain has no checklist items.")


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
    modules: list[ModuleDraft] = Field(default_factory=list, description="One entry per investigated domain. Include only specific checklist items.")
    scope_summary: ScopeSummary = Field(default_factory=ScopeSummary)
    open_questions: list[FollowUp] = Field(default_factory=list)
    dependencies: list[FollowUp] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_checklist_ids(self):
        module_ids: set[str] = set()
        check_ids: set[str] = set()
        for module in self.modules:
            if module.module_id not in DOMAIN_IDS or module.module_id in module_ids:
                raise ValueError("Use one entry per domain with a module ID from the investigation guidelines.")
            module_ids.add(module.module_id)
            prefix = f"{module.module_id}-"
            for check in module.checks:
                if not check.check_id.startswith(prefix) or check.check_id == prefix or check.check_id in check_ids:
                    raise ValueError("Each check ID must be unique and start with its module ID and a hyphen.")
                check_ids.add(check.check_id)
        return self


def valid_ids(ids: list[str], available) -> list[str]:
    return list(dict.fromkeys(key for key in ids if key in available))


def _user_value(value: str | None, requirement: str) -> str | None:
    value = (value or "").strip()
    return value if value and value in requirement else None


def _ground_review(
    draft: ReviewDraft, requirement: str, evidence: dict, investigation_spans: set[str],
) -> dict:
    evidence_ids = valid_ids(draft.evidence_ids, evidence)
    span_ids = valid_ids(draft.investigation_span_ids, investigation_spans)
    scope_basis = _user_value(draft.requirement_quote, requirement) if draft.status == "not_applicable" else None
    reviewed = bool(evidence_ids or span_ids or scope_basis)
    status = draft.status
    conclusion = draft.conclusion.strip()
    if status in {"impacted", "not_impacted", "not_applicable"} and not (evidence_ids or scope_basis):
        status = "unknown"
        conclusion = "This conclusion needs traceable evidence."
    elif status == "potential" and not reviewed:
        status = "unknown"
        conclusion = "This potential impact needs evidence or a traceable investigation lead."
    return {
        "status": status,
        "conclusion": conclusion,
        "assessment_stage": "reviewed" if reviewed else "unassessed",
        "requirement_quote": scope_basis,
        "evidence_ids": evidence_ids,
        "investigation_span_ids": span_ids,
    }


def _ground_check(
    check: Check, requirement: str, impacts: dict, scenarios: dict, evidence: dict,
    investigation_spans: set[str],
) -> dict:
    return {
        **check.model_dump(),
        **_ground_review(check, requirement, evidence, investigation_spans),
        "impact_item_ids": valid_ids(check.impact_item_ids, impacts),
        "regression_scenario_ids": valid_ids(check.regression_scenario_ids, scenarios),
    }


def _leading_review(rows: list[dict]) -> dict | None:
    reviewed = (row for row in rows if row["assessment_stage"] == "reviewed")
    return min(reviewed, key=lambda row: STATUS_ORDER.index(row["status"]), default=None)


def _domain_coverage(
    draft: DomainCoverage, checks: list[dict], requirement: str, evidence: dict, investigation_spans: set[str],
) -> dict:
    coverage = _ground_review(draft, requirement, evidence, investigation_spans)
    reviewed_checks = [check for check in checks if check["assessment_stage"] == "reviewed"]
    has_coverage_basis = coverage["assessment_stage"] == "reviewed"
    scopes = list(draft.scope) if has_coverage_basis else []
    roles = set(draft.reviewed_roles) if has_coverage_basis else set()
    if not has_coverage_basis:
        if leading := _leading_review(reviewed_checks):
            coverage.update(
                status=leading["status"], assessment_stage="reviewed",
                conclusion="The investigation covered the scope of the reviewed checklist items.",
            )
        else:
            coverage["conclusion"] = "No investigation was recorded for this domain."
    elif not coverage["conclusion"]:
        coverage["conclusion"] = "See the investigated scope and its evidence."

    for check in reviewed_checks:
        scopes.append(check["scope"])
        roles.add(check["role"])
    for field in ("evidence_ids", "investigation_span_ids"):
        references = coverage[field] + [reference for check in reviewed_checks for reference in check[field]]
        coverage[field] = list(dict.fromkeys(references))
    return {
        **coverage,
        "scope": list(dict.fromkeys(scopes)),
        "gaps": list(dict.fromkeys(draft.gaps)),
        "unreviewed_roles": [role for role in ROLES if role not in roles],
    }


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
    questions: list[str], evidence: dict, investigation_spans: set[str],
) -> dict:
    impacts = {item["id"]: item for item in impact_items}
    scenarios = {row["id"]: row for row in regression_scenarios}
    proposed = {group.module_id: group for group in draft.modules}
    modules = []
    radar = []
    for module in INVESTIGATION_GUIDELINES:
        module_id = module["module_id"]
        group = proposed.get(module_id)
        checks = [
            _ground_check(check, requirement, impacts, scenarios, evidence, investigation_spans)
            for check in (group.checks if group else [])
        ]
        coverage = _domain_coverage(
            (group.coverage if group else None) or DomainCoverage(), checks, requirement, evidence, investigation_spans,
        )
        leading = _leading_review([*checks, coverage]) or coverage
        counts = {
            "check_count": len(checks),
            "reviewed_count": sum(check["assessment_stage"] == "reviewed" for check in checks),
        }
        state = {"status": leading["status"], "assessment_stage": leading["assessment_stage"]}
        modules.append({
            "module_id": module_id, "title": module["title"], "checks": checks, "coverage": coverage, **state, **counts,
        })
        if len(radar) < 4:
            radar.append({
                "radar_id": f"R{len(radar) + 1:02d}", "title": module["title"], "module_ids": [module_id],
                **state, **counts, "reason": leading["conclusion"],
                "has_coverage_gaps": bool(
                    coverage["gaps"] or coverage["unreviewed_roles"] or coverage["status"] == "unknown"
                    or any(check["status"] == "unknown" for check in checks)
                ),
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
        "schema_version": CHECKLIST_SCHEMA_VERSION,
        "template_version": TEMPLATE["template_version"],
        "requirement_info": info,
        "radar": radar,
        "modules": modules,
        "scope_summary": scope_summary.model_dump(),
        "open_questions": [_follow_up(row, module_ids, evidence, requirement) for row in open_questions.values()],
        "dependencies": [
            _follow_up(row, module_ids, evidence, requirement) for row in draft.dependencies if row.question.strip()
        ],
        "sign_off": {role: "pending_review" for role in ROLES},
    }
