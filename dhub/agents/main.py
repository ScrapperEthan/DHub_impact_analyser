"""Main agent for impact analysis and conversational answers."""

from collections.abc import Callable
from typing import TypedDict, TypeVar

from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from ..config.chat import CHAT_LIMITS
from ..llm import LLMError
from ..reports.checklist import INVESTIGATION_GUIDELINES
from ..reports.demo import DEMO_REQUIREMENT as DEMO_REQUIREMENT, DEMO_REQUIREMENT_ZH, demo_report
from ..reports.impact import Report, ground_report
from ..reports.locale import ReportLocale, chinese_limitation
from ..reports.localization import render_assessment, render_unassessed
from ..tools.investigate_code import create_investigate_code_tool
from ..tools.investigate_domain import create_investigate_domain_tool
from ..tools.registry import build_toolset
from ..tools.update_plan import create_update_plan_tool
from ..tools.utils.delegation import run_investigation
from ..tools.utils.language import has_non_english_prose, has_non_latin_letters
from .code import CodeInvestigator
from .domain import DomainKnowledgeInvestigator
from .planning import OPEN_TASK_STATUSES
from .runtime import (
    BUDGET_MESSAGE, INVESTIGATION_CUTOFF, MAX_DELEGATIONS, MAX_RUN_TOOLS, TIME_LIMIT, TIMEOUT_CODES, TOOL_LIMIT,
    AgentRuntime, State, as_json, json_object, load_system_prompt,
)

MAIN_PROMPTS = ("boe-prod-context.md", "main-plan.md")
REPORT_SCHEMA = as_json(Report.model_json_schema())
MAX_REPLY_CHARS = CHAT_LIMITS["assistant_chars"]
MAX_PLAN_UPDATES = 50
DELEGATION_LIMIT = f"The run reached the limit of {MAX_DELEGATIONS} investigator assignments."
REPAIRABLE_REPORT_ERRORS = {"invalid_json", "invalid_schema", "report_language", "illegal_tool_calls", "token_limit"}
VERBATIM_REPORT_FIELDS = frozenset({
    "jira_id", "title", "change_type", "assessment_date", "participants", "requirement_quote", "target", "contract", "owner",
})
FREQUENCY_TERMS = ("frequency cap", "频控", "触达频次", "频次上限")
Result = TypeVar("Result", str, Report)


class MainTurn(TypedDict, total=False):
    messages: list[dict]
    output: str | Report
    repairing: bool
    reviewing_plan: bool


class MainProcessImpactAnalyser:
    agent_id = "main"

    def __init__(self, runtime: AgentRuntime):
        self.runtime = runtime

    def reply(self, messages: list[dict]) -> str:
        with self.runtime.agent_span(self.agent_id, "Chat", "chat") as span:
            if self.runtime.offline:
                return self._offline_reply(messages, span)
            try:
                return self._run_online(
                    messages[-1]["content"], messages, span,
                    load_system_prompt(*MAIN_PROMPTS, "main-writing-common.md", "main-writing-chat.md", "main-chat.md"), self._parse_reply,
                )
            except LLMError as exc:
                error = LLMError("The agent could not complete the chat reply.", code=exc.code)
                self.runtime.issue("investigation", span, error, operation="finish chat reply")
                raise

    def analyze(self, requirement: str, *, locale: ReportLocale = "en") -> dict:
        with self.runtime.agent_span(self.agent_id, "Analyze change request", "run") as span:
            translations: dict[str, str] = {}
            normalized, issue = self._normalize_requirement(requirement, span)
            draft = None
            investigation_status = "not_started"
            if normalized is not None:
                try:
                    draft = (self._offline_analysis(normalized, span, translations) if self.runtime.offline
                             else self._assess_online(normalized, requirement, span))
                except LLMError as exc:
                    issue = self.runtime.issue("report", span, exc, operation="assessment unavailable")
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
                    report = self._present_assessment(canonical, locale, span, translations)
                    return {**report, "investigation_status": investigation_status, "report_status": "completed"}

            if issue:
                self.runtime.failure = (issue["error_summary"] if issue["error_code"] == "global_timeout" else
                                        f"The model did not produce a valid report. {issue['error_summary']}")
                self.runtime.note(self.runtime.failure)
            return render_unassessed(
                requirement, normalized, locale, dict(self.runtime.evidence), self.runtime.limits,
                investigation_status=investigation_status, issue=issue,
            )

    def _present_assessment(self, canonical: dict, locale: ReportLocale, span: str, translations: dict) -> dict:
        if locale == "en":
            return {**render_assessment(canonical, locale), "localization_status": "not_applicable"}
        for note in self.runtime.limits:
            if translation := chinese_limitation(note):
                translations[note] = translation
        with self.runtime.agent_span(self.agent_id, "Write Chinese report", span) as localization_span:
            try:
                return render_assessment(
                    canonical, locale, fixed=translations,
                    translate=None if self.runtime.offline else lambda fields: self._translate_explanations(fields, localization_span),
                    check_deadline=None if self.runtime.offline else lambda: self.runtime.check_phase("localization"),
                )
            except (LLMError, ValueError) as exc:
                issue = self.runtime.issue("localization", localization_span, exc, operation="Chinese explanations")
                self.runtime.note("Chinese report localization failed.")
                return {**render_assessment(canonical, locale, localization_failed=True), "localization_issue": issue}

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
                ], span=normalization_span, phase="normalization")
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

    def _assess_online(self, normalized: str, original: str, span: str) -> Report:
        prompt = load_system_prompt(
            *MAIN_PROMPTS, "main-writing-common.md", "main-writing-report.md", "report-style-en.md", "main-report.md",
        )
        prompt += "\n\nReport JSON Schema:\n" + REPORT_SCHEMA
        data = {
            "requirement": normalized,
            "investigation_guidelines": INVESTIGATION_GUIDELINES,
            "snapshot": self.runtime.snapshot,
            "limitations": self.runtime.limits,
        }
        if original != normalized:
            data["original_requirement"] = original
        messages = [{"role": "user", "content": as_json(data)}]
        findings: State = {"requirement": normalized, "plan": None, "domain": [], "code": []}
        repair = None
        try:
            return self._run_online(normalized, messages, span, prompt, self._parse_report, assessment=findings)
        except LLMError as exc:
            issue = self.runtime.issue("investigation", span, exc)
            if exc.code in REPAIRABLE_REPORT_ERRORS:
                repair = issue["error_summary"]
            else:
                self.runtime.note(issue["error_summary"])
                if exc.code not in TIMEOUT_CODES | {"investigation_cutoff"}:
                    raise

        report_data = {
            **data, "plan": findings["plan"], "domain_findings": findings["domain"], "code_findings": findings["code"],
            "limitations": list(self.runtime.limits), "investigation_span_ids": list(self.runtime.source_span_ids),
            "evidence": [
                {**entry, "excerpt": entry["excerpt"][:1800],
                 **({"excerpt_truncated": True} if len(entry["excerpt"]) > 1800 else {})}
                for entry in self.runtime.evidence.values()
            ],
        }
        return self._write_report(report_data, span, prompt, repair)

    def _write_report(self, data: dict, span: str, prompt: str, repair: str | None) -> Report:
        self.runtime.begin_report_finalization()
        with self.runtime.agent_span(self.agent_id, "Finalize English report", span) as report_span:
            try:
                return self._request_report(data, report_span, prompt, repair)
            except LLMError as exc:
                if repair is not None or exc.code not in REPAIRABLE_REPORT_ERRORS:
                    raise
                issue = self.runtime.issue("report", report_span, exc, operation="first English draft")
                return self._request_report(data, report_span, prompt, issue["error_summary"])

    def _request_report(self, data: dict, span: str, prompt: str, repair: str | None) -> Report:
        instructions = (
            "Finalization: the investigation is closed. Use only the supplied findings and evidence. "
            "Report the recorded coverage gaps and leave uninvestigated topics Not checked. "
            "Do not request tools, delegate, or update the plan. Return the Report JSON object."
        )
        if repair is not None:
            instructions += " Correct the previous invalid report: " + repair
        reply = self.runtime.chat([
            {"role": "system", "content": prompt + "\n\n" + instructions},
            {"role": "user", "content": as_json(data)},
        ], span=span, phase="report", operation="schema repair" if repair is not None else "finalize assessment")
        if reply.get("tool_calls"):
            raise LLMError("English report finalization cannot use tools.", code="illegal_tool_calls")
        return self.runtime.within_phase("report", self._parse_report, reply.get("content"))

    def _translate_explanations(self, explanations: dict[str, str], span: str) -> dict[str, str]:
        prompt = load_system_prompt(
            "main-writing-common.md", "main-writing-report.md", "report-style-zh.md", "main-report-localize.md",
        )
        reply = self.runtime.chat([
            {"role": "system", "content": prompt},
            {"role": "user", "content": as_json({"explanations": explanations})},
        ], span=span, phase="localization")
        if reply.get("tool_calls"):
            raise LLMError("Report localization cannot use tools.", code="illegal_tool_calls")
        result = json_object(reply.get("content"))
        if result.keys() != {"translations"} or not isinstance(result["translations"], dict):
            raise LLMError("Report localization must return a translations object.", code="invalid_schema")
        return result["translations"]

    def _run_online(
        self, requirement: str, messages: list[dict], span: str, prompt: str, parse: Callable[[str | None], Result],
        *, assessment: State | None = None,
    ) -> Result:
        domain = DomainKnowledgeInvestigator(self.runtime)
        code = CodeInvestigator(self.runtime)
        findings: State = assessment if assessment is not None else {"requirement": requirement, "plan": None, "domain": [], "code": []}
        task_agents: dict[str, str] = {}
        remaining_delegations = MAX_DELEGATIONS
        remaining_plan_updates = MAX_PLAN_UPDATES
        # A model can return unavailable tools without consuming either tool budget.
        remaining_tool_rounds = MAX_DELEGATIONS + MAX_PLAN_UPDATES
        candidate: Result | None = None

        def publish_plan(plan: dict) -> dict:
            return self._publish_plan(findings, span, plan)

        def publish_model_plan(plan: dict) -> dict:
            self.runtime.check_phase("investigation")
            if not self.runtime.can_investigate():
                raise LLMError(INVESTIGATION_CUTOFF, code="investigation_cutoff")
            return publish_plan(plan)

        def investigate(
            investigator: DomainKnowledgeInvestigator | CodeInvestigator, question: str, task_id: str | None,
        ) -> dict:
            return run_investigation(
                investigator, question, task_id, runtime=self.runtime, findings=findings, span=span,
                publish_plan=publish_plan,
            )

        investigators = build_toolset(
            create_investigate_domain_tool(lambda question, task_id: investigate(domain, question, task_id)),
            create_investigate_code_tool(lambda question, task_id: investigate(code, question, task_id)),
        )
        investigation_schema = [convert_to_openai_tool(definition.tool) for definition in investigators.values()]
        plan_tool = create_update_plan_tool(findings, task_agents, self.runtime.safe_text, publish_model_plan).tool
        plan_schema = [convert_to_openai_tool(plan_tool)]

        def can_delegate() -> bool:
            return remaining_delegations > 0 and self.runtime.has_tool_budget() and self.runtime.can_investigate()

        def can_plan() -> bool:
            return remaining_plan_updates > 0 and self.runtime.can_investigate()

        def ask_main(turn: MainTurn) -> dict:
            nonlocal remaining_tool_rounds, candidate
            self.runtime.check_phase("investigation")
            if assessment is not None and not self.runtime.can_investigate():
                raise LLMError(INVESTIGATION_CUTOFF, code="investigation_cutoff")
            transcript = turn["messages"]
            repairing = turn.get("repairing", False)
            active_tools = []
            if not repairing and remaining_tool_rounds > 0:
                if can_delegate():
                    active_tools.extend(investigation_schema)
                if can_plan():
                    active_tools.extend(plan_schema)
            request = transcript
            if not repairing and (not can_delegate() or not active_tools):
                request = [*transcript, {
                    "role": "system",
                    "content": "Investigation budget has been reached. Finish from existing evidence and state open gaps. "
                    "If update_plan is available, record any remaining blockers before the final response.",
                }]
            operation = "plan review" if turn.get("reviewing_plan") else "response repair" if repairing else "model turn"
            message = self.runtime.chat(
                request, active_tools or None, span=span, operation=operation,
                counts={"delegations": remaining_delegations, "plan updates": remaining_plan_updates},
            )
            if active_tools and message.get("tool_calls"):
                remaining_tool_rounds -= 1
                return {"messages": [*transcript, message]}
            try:
                if message.get("tool_calls"):
                    raise LLMError("The model returned tool calls during a response without tools.", code="illegal_tool_calls")
                output = (parse(message.get("content")) if assessment is None else
                          self.runtime.within_phase("investigation", parse, message.get("content")))
            except LLMError as exc:
                if assessment is not None or repairing:
                    raise
                return {"repairing": True, "messages": [*transcript,
                    {"role": "assistant", "content": message.get("content") or ""},
                    {"role": "system", "content": "Return a complete final response using the evidence already collected. " + str(exc)},
                ]}
            candidate = output
            open_tasks = [
                task["id"] for task in (findings["plan"] or {}).get("tasks", [])
                if task["status"] in OPEN_TASK_STATUSES
            ]
            if open_tasks and active_tools and can_plan() and not turn.get("reviewing_plan"):
                return {"reviewing_plan": True, "messages": [*transcript, {
                    "role": "system",
                    "content": "Before the final response, resolve the open plan tasks from evidence or mark the "
                    "remaining tasks as blocked or skipped in update_plan with a public reason. Open task IDs: "
                    + as_json(open_tasks),
                }]}
            return {"output": output}

        def delegate(turn: MainTurn) -> dict:
            nonlocal remaining_delegations, remaining_plan_updates
            transcript = turn["messages"]
            results = []

            def invoke_investigator(name: str, arguments: dict) -> dict:
                return self.runtime.call_tool(self.agent_id, span, investigators, name, arguments, delegation=True)

            def invoke_plan(_name: str, arguments: dict) -> dict:
                try:
                    return plan_tool.invoke(arguments)
                except LLMError as exc:
                    self.runtime.note(str(exc))
                    return {"error": "budget_exhausted", "message": BUDGET_MESSAGE}
                except ValidationError as exc:
                    issues = [
                        {"field": ".".join(map(str, error["loc"])), "message": error["msg"]}
                        for error in exc.errors(include_input=False, include_context=False, include_url=False)[:5]
                    ]
                    return {"error": "invalid_arguments", "issues": issues, "plan": findings["plan"]}

            for call in transcript[-1]["tool_calls"]:
                if call["function"]["name"] == "update_plan":
                    if can_plan():
                        remaining_plan_updates -= 1
                        results.append(self.runtime.tool_message(call, invoke_plan, note_invalid=False))
                    else:
                        results.append(self.runtime.tool_message(call))
                elif can_delegate():
                    remaining_delegations -= 1
                    results.append(self.runtime.tool_message(call, invoke_investigator))
                    if remaining_delegations == 0:
                        self.runtime.note(DELEGATION_LIMIT)
                else:
                    results.append(self.runtime.tool_message(call))
            return {"messages": [*transcript, *results]}

        def next_step(turn: MainTurn) -> str:
            if "output" in turn:
                return END
            return "delegate" if turn["messages"][-1].get("tool_calls") else "main"

        graph = StateGraph(MainTurn)
        graph.add_node("main", ask_main)
        graph.add_node("delegate", delegate)
        graph.add_edge(START, "main")
        graph.add_conditional_edges("main", next_step, {"delegate": "delegate", "main": "main", END: END})
        graph.add_edge("delegate", "main")
        try:
            output = graph.compile().invoke(
                {"messages": [{"role": "system", "content": prompt}, *messages]},
                {"recursion_limit": 2 * (MAX_DELEGATIONS + MAX_PLAN_UPDATES) + 6},
            )["output"]
        except LLMError as exc:
            if candidate is None:
                raise
            issue = self.runtime.issue("investigation", span, exc, operation="complete the plan")
            self.runtime.note(issue["error_summary"])
            output = candidate
        finally:
            reason = "The investigation ended before this task could be verified."
            if self.runtime.remaining() <= 0:
                reason = str(self.runtime.budget.timeout("investigation"))
            elif not self.runtime.can_investigate():
                reason = INVESTIGATION_CUTOFF
            elif self.runtime.tool_count >= MAX_RUN_TOOLS:
                reason = TOOL_LIMIT
            elif remaining_delegations <= 0:
                reason = DELEGATION_LIMIT
            gaps = self._finish_plan(findings, span, reason)
        if isinstance(output, str):
            missing = [gap for gap in gaps if gap not in output]
            if missing:
                suffix = "\n\nOpen Questions\n" + "\n".join(f"- {gap}" for gap in missing)
                return output[:max(0, MAX_REPLY_CHARS - len(suffix))].rstrip() + suffix[:MAX_REPLY_CHARS]
        return output

    def _publish_plan(self, state: State, span: str, plan: dict) -> dict:
        safe = self.runtime.safe_text
        public = {
            "goal": safe(plan["goal"], 400),
            "scope": {safe(key, 400): safe(value, 400) for key, value in plan["scope"].items()},
            "candidate_steps": [safe(step, 400) for step in plan["candidate_steps"]],
            "tasks": [
                {**task, "question": safe(task["question"], 400), "evidence_ids": self.runtime.task_evidence(task["id"]),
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
        self.runtime.emit({"type": "plan.updated", "agent_id": self.agent_id, "span_id": span, "plan": snapshot})
        state["plan"] = snapshot
        return snapshot

    def _finish_plan(self, state: State, span: str, reason: str) -> list[str]:
        plan = state["plan"]
        if plan is None:
            return []
        if any(task["status"] in OPEN_TASK_STATUSES for task in plan["tasks"]):
            tasks = [
                {**task, "status": "blocked", "note": reason} if task["status"] in OPEN_TASK_STATUSES else task
                for task in plan["tasks"]
            ]
            plan = self._publish_plan(state, span, {**plan, "tasks": tasks, "reason": "Record the gaps remaining at the end of the investigation."})
        gaps = [f"{task['question']} · {task['note']}" for task in plan["tasks"] if task["status"] == "blocked"]
        for gap in gaps:
            self.runtime.note(gap)
        return gaps

    def _parse_reply(self, content: str | None) -> str:
        if not content or not content.strip():
            raise LLMError("The model returned an empty reply.")
        return self.runtime.safe_text(content.strip(), MAX_REPLY_CHARS)

    @staticmethod
    def _parse_report(content: str | None) -> Report:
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

    def _offline_reply(self, messages: list[dict], span: str) -> str:
        question = messages[-1]["content"].casefold()
        has_channel = any(term in question for term in ("inbound", "outbound", "入站", "出站"))
        earlier_questions = "\n".join(
            message["content"].casefold() for message in messages[:-1] if message["role"] == "user"
        )
        has_topic = any(term in question for term in FREQUENCY_TERMS)
        has_follow_up = has_channel and any(term in earlier_questions for term in FREQUENCY_TERMS)
        if not (has_topic or has_follow_up):
            return "The offline demo answers questions about Frequency Cap. Connect a model gateway to ask about other topics."

        result = self.runtime.call_tool(
            self.agent_id, span, self.runtime.sources.domain.toolset(), "read_document",
            {"page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18"},
        )
        if "error" in result:
            return "The Frequency Cap demo document is unavailable."
        content = result["content"].partition("\n")[2].strip()
        if has_channel:
            content = next(
                (paragraph for paragraph in content.split("\n\n") if "Inbound" in paragraph and "Outbound" in paragraph),
                content,
            )
        evidence = "".join(f" [{evidence_id}]" for evidence_id in result.get("evidence_ids", []))
        return f"{content}\n\nSee P5 Step 18 in the demo document DEMO-FD2 v1{evidence}."

    def _offline_analysis(self, requirement: str, span: str, translations: dict[str, str]) -> Report | None:
        normalized = " ".join(requirement.casefold().split()).rstrip(".。")
        demo_case = normalized == DEMO_REQUIREMENT.casefold().rstrip(".")
        state: State = {"requirement": requirement, "plan": None, "demo_case": demo_case}
        domain = DomainKnowledgeInvestigator(self.runtime)
        code = CodeInvestigator(self.runtime)

        tasks = [
            {"id": "T1", "agent": "domain", "question": "Verify the Frequency Cap rule and the Mandatory Campaign exemption", "status": "pending"},
            {"id": "T2", "agent": "code", "question": "Locate the Frequency Cap implementation and both channel entry points", "status": "pending"},
        ]

        def show_plan(reason: str) -> None:
            if demo_case:
                self._publish_plan(state, span, {
                    "goal": "Assess the impact of removing the Frequency Cap exemption for Outbound Mandatory Campaigns",
                    "scope": {"Affected channel": "Outbound", "Regression scope": "Existing Inbound behavior", "Campaign": "Mandatory"},
                    "candidate_steps": ["P5 Step 18 · Frequency Cap"], "tasks": tasks, "reason": reason,
                })

        def assignment(index: int) -> dict | None:
            if not demo_case:
                return None
            task = tasks[index]
            return {"task_id": task["id"], "agent": task["agent"], "question": task["question"]}

        show_plan("Start by checking the exemption rule and the code entry points.")
        state["domain"] = [domain.run(state, span, assignment(0))]
        if demo_case:
            pages = {evidence.get("page_id") for evidence in self.runtime.evidence.values()}
            if {"DEMO-FD2", "DEMO-SETTINGS"} <= pages:
                tasks[0]["status"] = "completed"
            tasks[1]["status"] = "in_progress"
            show_plan("The business rule checks have run. Next, check the code paths for both channels.")
        state["code"] = [code.run(state, span, assignment(1))]
        if demo_case and self.runtime.has_tool_budget():
            paths = {evidence.get("path") for evidence in self.runtime.evidence.values()}
            if {"decision/frequency.py", "decision/inbound.py", "decision/outbound.py"} <= paths:
                tasks[1]["status"] = "completed"
            tasks.extend([
                {"id": "T3", "agent": "code", "question": "Check the exemption setting and existing test assertions", "status": "in_progress"},
                {"id": "T4", "agent": "code", "question": "Check how delivery consumes the Outbound candidate list", "status": "pending"},
            ])
            show_plan("Check whether the configuration and tests cover channel isolation, and how blocking candidates affects delivery.")
            code.run(state, span, assignment(2))
            code.run(state, span, assignment(3))
            paths = {evidence.get("path") for evidence in self.runtime.evidence.values()}
            if {"config/global_settings.json", "tests/test_frequency.py"} <= paths:
                tasks[2]["status"] = "completed"
            if "channel/delivery.py" in paths:
                tasks[3]["status"] = "completed"
            show_plan("The configuration, regression test, and delivery source checks have run.")
        self._finish_plan(state, span, TIME_LIMIT if self.runtime.remaining() <= 0 else "The demo did not provide enough evidence to verify this task.")
        if demo_case:
            return demo_report(self.runtime.evidence, translations)
        self.runtime.note("The offline report covers the built-in example. Connect a model gateway to analyze other requests.")
        return None
