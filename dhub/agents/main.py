"""Main agent for impact analysis and conversational answers.

The online loop is in main_loop.py, the English assessment and Chinese presentation in assessment.py,
and the offline demo in offline.py.
"""

from ..llm import LLMError
from ..reports.checklist import INVESTIGATION_GUIDELINES
from ..reports.demo import DEMO_REQUIREMENT as DEMO_REQUIREMENT, DEMO_REQUIREMENT_ZH
from ..reports.impact import Report, ground_report
from ..reports.locale import ReportLocale
from ..reports.localization import render_unassessed
from ..tools.utils.language import has_non_latin_letters
from .assessment import InvestigationHandoff, parse_investigation, present_assessment, write_report
from .budget import TIMEOUT_CODES
from .main_loop import MAX_REPLY_CHARS, MainLoop
from .model_io import OUTPUT_LENGTH_CODES, as_json, json_object, load_system_prompt
from .offline import offline_analysis, offline_reply
from .runtime import MAIN_AGENT, AgentRuntime, State

MAIN_PROMPTS = ("boe-prod-context.md", "main-plan.md")
RECOVERABLE_INVESTIGATION_ERRORS = TIMEOUT_CODES | OUTPUT_LENGTH_CODES | {
    "investigation_cutoff", "invalid_json", "invalid_findings", "illegal_tool_calls", "context_limit",
}


class MainProcessImpactAnalyser:
    agent_id = MAIN_AGENT

    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def reply(self, messages: list[dict]) -> str:
        with self.runtime.agent_span(self.agent_id, "Chat", "chat") as span:
            if self.runtime.offline:
                return offline_reply(self.runtime, messages, span)
            try:
                prompt = load_system_prompt(*MAIN_PROMPTS, "main-writing-common.md", "main-writing-chat.md", "main-chat.md")
                return MainLoop(self.runtime, span, messages[-1]["content"], self._parse_reply).run(prompt, messages)
            except LLMError as exc:
                error = LLMError("The agent could not complete the chat reply.", code=exc.code)
                self.runtime.issue("investigation", span, error, operation="finish chat reply")
                raise

    def analyze(self, requirement: str, *, locale: ReportLocale = "en") -> dict:
        with self.runtime.agent_span(self.agent_id, "Analyze change request", "run") as span:
            translations: dict[str, str] = {}
            normalized, issue = self._normalize_requirement(requirement, span)
            draft = None
            investigation = {}
            retained_gaps = []
            investigation_status = "not_started"
            if normalized is not None:
                if self.runtime.offline:
                    draft = offline_analysis(self.runtime, normalized, span, translations)
                else:
                    state: State = {"requirement": normalized, "plan": None, "findings": []}
                    draft, issue = self._assess_online(state, requirement, span)
                    investigation = {"investigation_findings": state["findings"], "investigation_plan": state["plan"]}
                    retained_gaps = [gap for row in state["findings"] for gap in row.get("open_questions", [])]
                investigation_status = "partial" if self.runtime.limits else "complete"

            if draft is not None:
                self.runtime.begin_report_finalization()
                checklist = draft.checklist_assessment
                if not self.runtime.offline and (draft.open_questions or (checklist and any(
                    module.coverage and module.coverage.gaps for module in checklist.modules
                ))):
                    investigation_status = "partial"
                draft.open_questions = list(dict.fromkeys([*draft.open_questions, *self.runtime.limits]))
                try:
                    canonical = self.runtime.within_phase(
                        "report", ground_report, draft, dict(self.runtime.evidence), requirement=requirement,
                        investigation_spans=set(self.runtime.source_span_ids),
                    )
                except LLMError as exc:
                    issue = self.runtime.issue("report", span, exc, operation="evidence validation")
                else:
                    canonical["normalized_requirement"] = normalized
                    report = present_assessment(self.runtime, canonical, locale, span, translations)
                    return {**report, **investigation, "investigation_status": investigation_status, "report_status": "completed"}

            if issue:
                self.runtime.failure = (issue["error_summary"] if issue["error_code"] == "global_timeout" else
                                        f"The model did not produce a valid report. {issue['error_summary']}")
                self.runtime.note(self.runtime.failure)
            unassessed = render_unassessed(
                requirement, normalized, locale, dict(self.runtime.evidence),
                list(dict.fromkeys([*self.runtime.limits, *retained_gaps])),
                investigation_status=investigation_status, issue=issue,
            )
            return {**unassessed, **investigation}

    def _normalize_requirement(self, original: str, span: str) -> tuple[str | None, dict | None]:
        if not has_non_latin_letters(original):
            return original.strip(), None
        with self.runtime.agent_span(self.agent_id, "Normalize requirement", span) as normalization_span:
            if self.runtime.offline:
                if " ".join(original.casefold().split()).rstrip(".。") == DEMO_REQUIREMENT_ZH.casefold().rstrip(".。"):
                    return DEMO_REQUIREMENT, None
                self.runtime.note("The offline demo could not normalize this requirement into English.")
                return None, None
            try:
                prompt = load_system_prompt("boe-prod-context.md", "main-normalize-requirement.md")
                reply = self.runtime.chat([
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": as_json({"requirement": original})},
                ], span=normalization_span, phase="normalization", operation="Normalize requirement")
                if reply.get("tool_calls"):
                    raise LLMError("Requirement normalization cannot use tools.", code="illegal_tool_calls")
                result = json_object(reply.get("content"))
                normalized = result.get("normalized_requirement")
                if (result.keys() != {"normalized_requirement"}
                    or not isinstance(normalized, str) or not normalized.strip()
                    or not any(char.isascii() and char.isalpha() for char in normalized)
                    or has_non_latin_letters(normalized, allow_code_references=True)):
                    raise LLMError("The model did not return an English normalized requirement.", code="normalization_invalid")
                return normalized.strip(), None
            except LLMError as exc:
                self.runtime.note("The requirement could not be normalized into English. Investigation did not start.")
                return None, self.runtime.issue("normalization", normalization_span, exc)

    def _assess_online(self, state: State, original: str, span: str) -> tuple[Report | None, dict | None]:
        normalized = state["requirement"]
        data = {
            "requirement": normalized,
            "investigation_guidelines": INVESTIGATION_GUIDELINES,
            "snapshot": self.runtime.snapshot,
        }
        handoff = InvestigationHandoff(open_questions=[])
        with self.runtime.agent_span(self.agent_id, "Investigate change request", span) as investigation_span:
            try:
                prompt = load_system_prompt(*MAIN_PROMPTS, "main-investigate.md")
                handoff = MainLoop(
                    self.runtime, investigation_span, normalized, parse_investigation, investigation=state,
                ).run(prompt, [{"role": "user", "content": as_json(data)}])
                if handoff.findings or handoff.open_questions:
                    finding = self.runtime.record_finding(state, self.agent_id, {"question": "Synthesize the investigation"}, {
                        "findings": handoff.findings, "open_questions": handoff.open_questions,
                    })
                    for gap in finding.get("open_questions", []):
                        self.runtime.note(gap)
            except LLMError as exc:
                issue = self.runtime.issue("investigation", investigation_span, exc, operation="finish investigation")
                self.runtime.note(issue["error_summary"])
                if exc.code not in RECOVERABLE_INVESTIGATION_ERRORS:
                    return None, issue

        report_data = {
            **data, "plan": state["plan"],
            "domain_findings": [row for row in state["findings"] if row["agent"] == "domain"],
            "code_findings": [row for row in state["findings"] if row["agent"] == "code"],
            "main_findings": [row for row in state["findings"] if row["agent"] == "main"],
            "investigation_span_ids": list(self.runtime.source_span_ids), "evidence_index": self.runtime.evidence_index(),
        }
        if original != normalized:
            report_data["original_requirement"] = original
        try:
            return write_report(self.runtime, report_data, span, state, handoff.evidence_to_review), None
        except LLMError as exc:
            return None, self.runtime.issue("report", span, exc, operation="assessment unavailable")

    def _parse_reply(self, content: str | None) -> str:
        if not content or not content.strip():
            raise LLMError("The model returned an empty reply.")
        return self.runtime.safe_text(content.strip(), MAX_REPLY_CHARS)
