"""Main's English assessment: investigation handoff, report writing with repair and compact retry, Chinese presentation."""

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..llm import LLMError
from ..reports.impact import Report
from ..reports.locale import ReportLocale, chinese_limitation
from ..reports.localization import render_assessment
from ..tools.read_evidence import EvidenceWindow
from ..tools.utils.language import has_non_english_prose
from .model_io import OUTPUT_LENGTH_CODES, as_json, json_object, load_system_prompt
from .runtime import MAIN_AGENT, VERBATIM_FINDING_FIELDS, AgentRuntime, State

REPORT_SCHEMA = as_json(Report.model_json_schema())
REPAIRABLE_REPORT_ERRORS = {"invalid_json", "invalid_schema", "report_language", "illegal_tool_calls"}
VERBATIM_REPORT_FIELDS = frozenset({
    "jira_id", "title", "change_type", "assessment_date", "participants", "requirement_quote", "target", "contract", "owner",
})
COMPACT_REPORT = (
    "\n\nCompact assessment after a length stop: use one short sentence of at most 20 words per prose field "
    "where possible. Omit optional restatements and examples. Keep seven-domain coverage, each materially "
    "distinct check, evidence citations, conflicts, Not checked scopes, and unresolved gaps. "
    "Retain the same JSON schema and result statuses."
)


class InvestigationHandoff(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[dict] = Field(default_factory=list, max_length=8)
    open_questions: list[str] = Field(max_length=12)
    evidence_to_review: list[EvidenceWindow] = Field(default_factory=list, max_length=6)


def parse_investigation(content: str | None) -> InvestigationHandoff:
    payload = json_object(content)
    try:
        handoff = InvestigationHandoff.model_validate(payload)
    except ValidationError:
        raise LLMError("The model did not return the investigation handoff.", code="invalid_findings") from None
    if has_non_english_prose(payload, verbatim_fields=VERBATIM_FINDING_FIELDS):
        raise LLMError("Write the investigation handoff in English.", code="invalid_findings")
    return handoff


def parse_report(content: str | None) -> Report:
    body = json_object(content)
    try:
        report = Report.model_validate(body.get("report"))
    except ValidationError as exc:
        fields = list(dict.fromkeys(
            error["loc"][0] if error["loc"] and error["loc"][0] in Report.model_fields else "report"
            for error in exc.errors(include_input=False, include_context=False, include_url=False)
        ))
        raise LLMError(f"The report did not match the schema at {', '.join(fields[:3])}.", code="invalid_schema") from None
    if has_non_english_prose(report.model_dump(), verbatim_fields=VERBATIM_REPORT_FIELDS):
        raise LLMError("Write the canonical assessment and all generated checklist questions in English.", code="report_language")
    return report


def write_report(
    runtime: AgentRuntime, data: dict, span: str, state: State, evidence_to_review: list[EvidenceWindow],
) -> Report:
    """Reread the requested evidence windows, then write the English report with one repair and one compact retry."""
    runtime.begin_report_finalization()
    with runtime.agent_span(MAIN_AGENT, "Finalize English report", span) as report_span:
        tools = runtime.shared_lookup_tools(state)
        reviewed = []
        windows = dict.fromkeys((window.evidence_id, window.offset, window.limit) for window in evidence_to_review)
        for evidence_id, offset, limit in windows:
            if not runtime.has_model_time("report"):
                runtime.note("Time ran out before requested evidence windows could be reviewed for the report.")
                break
            result = runtime.call_tool(MAIN_AGENT, report_span, tools, "read_evidence", {
                "evidence_id": evidence_id, "offset": offset, "limit": limit,
            }, phase="report")
            if "error" not in result:
                reviewed.append(result)
            elif result["error"] == "budget_exhausted":
                break
        data = {**data, "reviewed_evidence": reviewed, "limitations": list(runtime.limits)}
        try:
            return request_report(runtime, data, report_span)
        except LLMError as exc:
            error = exc
        if error.code in REPAIRABLE_REPORT_ERRORS and runtime.has_model_time("report"):
            issue = runtime.issue("report", report_span, error, operation="first English draft")
            try:
                return request_report(runtime, data, report_span, repair=issue["error_summary"])
            except LLMError as exc:
                error = exc
        if error.code not in OUTPUT_LENGTH_CODES:
            raise error
        minimum = min(10, runtime.budget.report_reserve / 4, runtime.settings.llm.timeout / 4)
        if not runtime.has_model_time("report", minimum):
            raise LLMError(f"{error} Insufficient time for a compact English report retry.", code=error.code)
        runtime.issue("report", report_span, error, operation="retry with a compact assessment")
        return request_report(runtime, data, report_span, compact=True)


def request_report(
    runtime: AgentRuntime, data: dict, span: str, *, repair: str | None = None, compact: bool = False,
) -> Report:
    style = () if compact else ("report-style-en.md",)
    prompt = load_system_prompt(
        "boe-prod-context.md", "main-writing-common.md", "main-writing-report.md", *style, "main-report.md",
    )
    prompt += "\n\nReport JSON Schema:\n" + REPORT_SCHEMA
    operation = "finalize assessment"
    if repair is not None:
        prompt += "\n\nCorrect the previous invalid report: " + repair
        operation = "schema repair"
    if compact:
        prompt += COMPACT_REPORT
        operation = "compact assessment"
    reply = runtime.chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": as_json(data)},
    ], span=span, phase="report", operation=operation)
    if reply.get("tool_calls"):
        raise LLMError("English report finalization cannot use tools.", code="illegal_tool_calls")
    return runtime.within_phase("report", parse_report, reply.get("content"))


def present_assessment(
    runtime: AgentRuntime, canonical: dict, locale: ReportLocale, span: str, translations: dict,
) -> dict:
    """Render the frozen English assessment, translating approved explanation fields for a Chinese request."""
    if locale == "en":
        return {**render_assessment(canonical, locale), "localization_status": "not_applicable"}
    for note in runtime.limits:
        if translation := chinese_limitation(note):
            translations[note] = translation
    with runtime.agent_span(MAIN_AGENT, "Write Chinese report", span) as localization_span:
        try:
            return render_assessment(
                canonical, locale, fixed=translations,
                translate=None if runtime.offline else lambda fields: translate_explanations(runtime, fields, localization_span),
                check_deadline=None if runtime.offline else lambda: runtime.check_phase("localization"),
            )
        except (LLMError, ValueError) as exc:
            issue = runtime.issue("localization", localization_span, exc, operation="Chinese explanations")
            runtime.note("Chinese report localization failed.")
            return {**render_assessment(canonical, locale, localization_failed=True), "localization_issue": issue}


def translate_explanations(runtime: AgentRuntime, explanations: dict[str, str], span: str) -> object:
    prompt = load_system_prompt(
        "main-writing-common.md", "main-writing-report.md", "report-style-zh.md", "main-report-localize.md",
    )
    reply = runtime.chat([
        {"role": "system", "content": prompt},
        {"role": "user", "content": as_json({"explanations": explanations})},
    ], span=span, phase="localization", operation="Chinese explanations")
    if reply.get("tool_calls"):
        raise LLMError("Report localization cannot use tools.", code="illegal_tool_calls")
    result = json_object(reply.get("content"))
    return result.get("translations", result)
