"""Main agent for impact analysis and conversational answers."""

from collections.abc import Callable
from typing import TypedDict, TypeVar

from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from ..llm import LLMError
from ..reports.checklist import INVESTIGATION_GUIDELINES
from ..reports.demo import DEMO_REQUIREMENT as DEMO_REQUIREMENT, DEMO_REQUIREMENT_ZH, demo_report
from ..reports.impact import Report, ground_report
from ..reports.locale import ReportLocale, chinese_limitation
from ..reports.localization import render_assessment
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
    MAX_DELEGATIONS, MAX_RUN_TOOLS, TIME_LIMIT, TOOL_LIMIT, AgentRuntime, State, as_json, json_object,
    load_system_prompt,
)

MAIN_PROMPTS = ("boe-prod-context.md", "main-plan.md")
REPORT_SCHEMA = as_json(Report.model_json_schema())
MAX_REPLY_CHARS = 12_000
MAX_PLAN_UPDATES = 50
DELEGATION_LIMIT = f"The run reached the limit of {MAX_DELEGATIONS} investigator assignments."
LOCALIZATION_FAILURE = "Chinese report localization failed. The verified English assessment is available."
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
            return self._run_online(
                messages[-1]["content"], messages, span,
                load_system_prompt(*MAIN_PROMPTS, "main-writing-chat.md", "main-chat.md"), self._parse_reply,
            )

    def analyze(self, requirement: str, *, locale: ReportLocale = "en") -> dict:
        with self.runtime.agent_span(self.agent_id, "Analyze change request", "run") as span:
            translations: dict[str, str] = {}
            normalized = self._normalize_requirement(requirement, span)
            if normalized is None:
                draft = self._fallback()
            elif self.runtime.offline:
                draft = self._offline_analysis(normalized, span, translations)
            else:
                draft = self._assess_online(normalized, requirement, span)
            draft.open_questions = list(dict.fromkeys([*draft.open_questions, *self.runtime.limits]))
            canonical = ground_report(
                draft, self.runtime.evidence, requirement=requirement,
                investigation_spans=set(self.runtime.source_span_ids),
            )
            canonical["normalized_requirement"] = normalized

            if locale == "en":
                return render_assessment(canonical, locale)
            for note in self.runtime.limits:
                if translation := chinese_limitation(note):
                    translations[note] = translation
            with self.runtime.agent_span(self.agent_id, "Write Chinese report", span):
                try:
                    return render_assessment(
                        canonical, locale, fixed=translations,
                        translate=None if self.runtime.offline else self._translate_explanations,
                    )
                except (LLMError, ValueError):
                    self.runtime.note(LOCALIZATION_FAILURE)
                    return render_assessment(canonical, locale, localization_failed=True)

    def _normalize_requirement(self, original: str, span: str) -> str | None:
        if not has_non_latin_letters(original):
            return original.strip()
        with self.runtime.agent_span(self.agent_id, "Normalize requirement", span):
            if self.runtime.offline:
                if " ".join(original.casefold().split()).rstrip(".。") == DEMO_REQUIREMENT_ZH.casefold().rstrip(".。"):
                    return DEMO_REQUIREMENT
                self.runtime.note("The offline demo could not normalize this requirement into English.")
                return None
            try:
                prompt = load_system_prompt("boe-prod-context.md", "main-normalize-requirement.md")
                reply = self.runtime.chat([
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": as_json({"requirement": original})},
                ])
                result = json_object(reply.get("content"))
                normalized = result.get("normalized_requirement")
                if (reply.get("tool_calls") or result.keys() != {"normalized_requirement"}
                    or not isinstance(normalized, str) or not normalized.strip()
                    or not any(char.isascii() and char.isalpha() for char in normalized)
                    or has_non_latin_letters(normalized, allow_code_references=True)):
                    raise LLMError("The model did not return an English normalized requirement.")
                return normalized.strip()
            except LLMError:
                self.runtime.note("The requirement could not be normalized into English. Investigation did not start.")
                return None

    def _assess_online(self, normalized: str, original: str, span: str) -> Report:
        prompt = load_system_prompt(*MAIN_PROMPTS, "main-writing-report.md", "report-style-en.md", "main-report.md")
        data = {
            "requirement": normalized,
            "investigation_guidelines": INVESTIGATION_GUIDELINES,
            "snapshot": self.runtime.snapshot,
            "limitations": self.runtime.limits,
            "source_tool_budget": MAX_RUN_TOOLS,
        }
        if original != normalized:
            data["original_requirement"] = original
        messages = [{"role": "user", "content": as_json(data)}]
        try:
            return self._run_online(normalized, messages, span, prompt + "\n\nReport JSON Schema:\n" + REPORT_SCHEMA, self._parse_report)
        except (LLMError, ValidationError) as exc:
            cause = f"The report did not match the schema ({exc.error_count()} errors)." if isinstance(exc, ValidationError) else str(exc)
            if cause != TIME_LIMIT:
                self.runtime.failure = f"The model did not produce a valid report. {cause}"
            self.runtime.note(
                f"The model did not produce a valid report. {cause} The available evidence and coverage are included."
            )
            return self._fallback()

    def _translate_explanations(self, explanations: dict[str, str]) -> dict[str, str]:
        prompt = load_system_prompt("main-writing-report.md", "report-style-zh.md", "main-report-localize.md")
        reply = self.runtime.chat([
            {"role": "system", "content": prompt},
            {"role": "user", "content": as_json({"explanations": explanations})},
        ])
        if reply.get("tool_calls"):
            raise LLMError("Report localization cannot use tools.")
        result = json_object(reply.get("content"))
        if result.keys() != {"translations"} or not isinstance(result["translations"], dict):
            raise LLMError("Report localization must return a translations object.")
        return result["translations"]

    def _run_online(
        self, requirement: str, messages: list[dict], span: str, prompt: str, parse: Callable[[str | None], Result],
    ) -> Result:
        domain = DomainKnowledgeInvestigator(self.runtime)
        code = CodeInvestigator(self.runtime)
        findings: State = {"requirement": requirement, "plan": None, "domain": [], "code": []}
        task_agents: dict[str, str] = {}
        remaining_delegations = MAX_DELEGATIONS
        remaining_plan_updates = MAX_PLAN_UPDATES
        # A model can return unavailable tools without consuming either tool budget.
        remaining_tool_rounds = MAX_DELEGATIONS + MAX_PLAN_UPDATES

        def publish_plan(plan: dict) -> dict:
            return self._publish_plan(findings, span, plan)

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
        plan_tool = create_update_plan_tool(findings, task_agents, self.runtime.safe_text, publish_plan).tool
        plan_schema = [convert_to_openai_tool(plan_tool)]

        def can_delegate() -> bool:
            return remaining_delegations > 0 and self.runtime.has_tool_budget()

        def can_plan() -> bool:
            return remaining_plan_updates > 0 and self.runtime.remaining() > 0

        def ask_main(turn: MainTurn) -> dict:
            nonlocal remaining_tool_rounds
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
            message = self.runtime.chat(request, active_tools or None)
            if active_tools and message.get("tool_calls"):
                remaining_tool_rounds -= 1
                return {"messages": [*transcript, message]}
            try:
                output = parse(message.get("content"))
            except (LLMError, ValidationError) as exc:
                if repairing:
                    raise
                hint = str(exc) if isinstance(exc, LLMError) else "Follow the supplied schema."
                return {"repairing": True, "messages": [*transcript,
                    {"role": "assistant", "content": message.get("content") or ""},
                    {"role": "system", "content": "Return a complete final response using the evidence already collected. " + hint},
                ]}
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
        finally:
            reason = "The investigation ended before this task could be verified."
            if self.runtime.remaining() <= 0:
                reason = TIME_LIMIT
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
        evidence_by_task: dict[str, list[str]] = {}
        for evidence_id, entry in self.runtime.evidence.items():
            if "task_id" in entry:
                evidence_by_task.setdefault(entry["task_id"], []).append(evidence_id)
        public = {
            "goal": safe(plan["goal"], 400),
            "scope": {safe(key, 400): safe(value, 400) for key, value in plan["scope"].items()},
            "candidate_steps": [safe(step, 400) for step in plan["candidate_steps"]],
            "tasks": [
                {**task, "question": safe(task["question"], 400), "evidence_ids": evidence_by_task.get(task["id"], []),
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
        report = Report.model_validate(json_object(content).get("report"))
        if has_non_english_prose(report.model_dump(), verbatim_fields=VERBATIM_REPORT_FIELDS):
            raise LLMError("Write the canonical assessment and all generated checklist questions in English.")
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

    def _offline_analysis(self, requirement: str, span: str, translations: dict[str, str]) -> Report:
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
        return self._fallback()

    def _fallback(self) -> Report:
        count = len(self.runtime.evidence)
        return Report(
            requirement_summary="See the original request.",
            summary=(
                "This run gathered partial evidence. See the sources and trace for details."
                if count else "This run found no traceable document or code evidence."
            ),
            coverage=[f"Evidence records read · {count}."],
        )
