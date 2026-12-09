"""Offline demo for Main: a fixed investigation of the built-in Frequency Cap example and a Frequency Cap chat answer.

Both paths call the same source tools as an online run, so evidence and Trace match the live format.
"""

from ..reports.demo import DEMO_REQUIREMENT, demo_report
from ..reports.impact import Report
from .budget import TIME_LIMIT
from .code import CodeInvestigator
from .domain import DomainKnowledgeInvestigator
from .planning import finish_plan, publish_plan
from .runtime import MAIN_AGENT, AgentRuntime, State

FREQUENCY_TERMS = ("frequency cap", "频控", "触达频次", "频次上限")


def offline_reply(runtime: AgentRuntime, messages: list[dict], span: str) -> str:
    question = messages[-1]["content"].casefold()
    has_channel = any(term in question for term in ("inbound", "outbound", "入站", "出站"))
    earlier_questions = "\n".join(
        message["content"].casefold() for message in messages[:-1] if message["role"] == "user"
    )
    has_topic = any(term in question for term in FREQUENCY_TERMS)
    has_follow_up = has_channel and any(term in earlier_questions for term in FREQUENCY_TERMS)
    if not (has_topic or has_follow_up):
        return "The offline demo answers questions about Frequency Cap. Connect a model gateway to ask about other topics."

    result = runtime.call_tool(
        MAIN_AGENT, span, runtime.sources.domain.toolset(), "read_document",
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


def offline_analysis(runtime: AgentRuntime, requirement: str, span: str, translations: dict[str, str]) -> Report | None:
    normalized = " ".join(requirement.casefold().split()).rstrip(".。")
    demo_case = normalized == DEMO_REQUIREMENT.casefold().rstrip(".")
    state: State = {"requirement": requirement, "plan": None, "demo_case": demo_case}
    domain = DomainKnowledgeInvestigator(runtime)
    code = CodeInvestigator(runtime)

    tasks = [
        {"id": "T1", "agent": "domain", "question": "Verify the Frequency Cap rule and the Mandatory Campaign exemption", "status": "pending"},
        {"id": "T2", "agent": "code", "question": "Locate the Frequency Cap implementation and both channel entry points", "status": "pending"},
    ]

    def show_plan(reason: str) -> None:
        if demo_case:
            publish_plan(runtime, state, span, {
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
    domain.run(state, span, assignment(0))
    if demo_case:
        pages = {evidence.get("page_id") for evidence in runtime.evidence.values()}
        if {"DEMO-FD2", "DEMO-SETTINGS"} <= pages:
            tasks[0]["status"] = "completed"
        tasks[1]["status"] = "in_progress"
        show_plan("The business rule checks have run. Next, check the code paths for both channels.")
    state["code"] = [code.run(state, span, assignment(1))]
    if demo_case and runtime.has_tool_budget():
        paths = {evidence.get("path") for evidence in runtime.evidence.values()}
        if {"decision/frequency.py", "decision/inbound.py", "decision/outbound.py"} <= paths:
            tasks[1]["status"] = "completed"
        tasks.extend([
            {"id": "T3", "agent": "code", "question": "Check the exemption setting and existing test assertions", "status": "in_progress"},
            {"id": "T4", "agent": "code", "question": "Check how delivery consumes the Outbound candidate list", "status": "pending"},
        ])
        show_plan("Check whether the configuration and tests cover channel isolation, and how blocking candidates affects delivery.")
        code.run(state, span, assignment(2))
        code.run(state, span, assignment(3))
        paths = {evidence.get("path") for evidence in runtime.evidence.values()}
        if {"config/global_settings.json", "tests/test_frequency.py"} <= paths:
            tasks[2]["status"] = "completed"
        if "channel/delivery.py" in paths:
            tasks[3]["status"] = "completed"
        show_plan("The configuration, regression test, and delivery source checks have run.")
    finish_plan(runtime, state, span, TIME_LIMIT if runtime.remaining() <= 0 else "The demo did not provide enough evidence to verify this task.")
    if demo_case:
        return demo_report(runtime.evidence, translations)
    runtime.note("The offline report covers the built-in example. Connect a model gateway to analyze other requests.")
    return None
