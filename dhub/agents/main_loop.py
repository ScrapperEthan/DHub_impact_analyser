"""Main's online loop: LangGraph alternates Main model turns and tool rounds until Main returns its output."""

from collections.abc import Callable
from typing import Any, Generic, TypedDict, TypeVar

from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from ..config.chat import CHAT_LIMITS
from ..llm import LLMError
from ..tools.investigate_code import create_investigate_code_tool
from ..tools.investigate_domain import create_investigate_domain_tool
from ..tools.registry import build_toolset
from ..tools.update_plan import create_update_plan_tool
from ..tools.utils.delegation import run_investigation
from .code import CodeInvestigator
from .domain import DomainKnowledgeInvestigator
from .model_io import as_json
from .planning import OPEN_TASK_STATUSES, finish_plan, publish_plan
from .runtime import (
    BUDGET_MESSAGE, INVESTIGATION_CUTOFF, MAIN_AGENT, MAX_DELEGATIONS, MAX_RUN_TOOLS, MAX_SHARED_LOOKUPS,
    SHARED_LOOKUP_TOOLS, TOOL_LIMIT, AgentRuntime, State,
)

Result = TypeVar("Result")
MAX_REPLY_CHARS = CHAT_LIMITS["assistant_chars"]
MAX_PLAN_UPDATES = 50
# A model can return unavailable tools without consuming either tool budget.
TOOL_ROUND_LIMIT = MAX_DELEGATIONS + MAX_PLAN_UPDATES + MAX_SHARED_LOOKUPS
DELEGATION_LIMIT = f"The run reached the limit of {MAX_DELEGATIONS} investigator assignments."
BUDGET_REACHED = (
    "Investigation budget has been reached. Finish from existing evidence and state open gaps. "
    "If update_plan is available, record any remaining blockers before the final response."
)
PLAN_REVIEW = (
    "Before the final response, resolve the open plan tasks from evidence or mark the "
    "remaining tasks as blocked or skipped in update_plan with a public reason. Open task IDs: "
)


class MainTurn(TypedDict, total=False):
    messages: list[dict]
    output: Any
    repairing: bool
    reviewing_plan: bool


class MainLoop(Generic[Result]):
    """One online Main run. Report passes its investigation State. Chat starts an empty one."""

    def __init__(
        self, runtime: AgentRuntime, span: str, requirement: str, parse: Callable[[str | None], Result],
        *, investigation: State | None = None,
    ):
        self.runtime = runtime
        self.span = span
        self.parse = parse
        # Report runs stop at the investigation cutoff and hand a failed final turn to the report phase.
        self.investigation = investigation
        domain = DomainKnowledgeInvestigator(runtime)
        code = CodeInvestigator(runtime)
        self.findings: State = investigation if investigation is not None else {
            "requirement": requirement, "plan": None, "findings": [],
        }
        self.task_agents: dict[str, str] = {}
        self.remaining_delegations = MAX_DELEGATIONS
        self.remaining_plan_updates = MAX_PLAN_UPDATES
        self.remaining_tool_rounds = TOOL_ROUND_LIMIT
        self.candidate: Result | None = None
        self.investigators = build_toolset(
            create_investigate_domain_tool(lambda question, task_id: self._investigate(domain, question, task_id)),
            create_investigate_code_tool(lambda question, task_id: self._investigate(code, question, task_id)),
        )
        self.investigation_schema = [convert_to_openai_tool(definition.tool) for definition in self.investigators.values()]
        self.shared_tools = runtime.shared_lookup_tools(self.findings)
        self.shared_schema = [convert_to_openai_tool(definition.tool) for definition in self.shared_tools.values()]
        self.plan_tool = create_update_plan_tool(
            self.findings, self.task_agents, runtime.safe_text, self._publish_model_plan,
        ).tool
        self.plan_schema = [convert_to_openai_tool(self.plan_tool)]

    def run(self, prompt: str, messages: list[dict]) -> Result:
        graph = StateGraph(MainTurn)
        graph.add_node("main", self.ask_main)
        graph.add_node("delegate", self.delegate)
        graph.add_edge(START, "main")
        graph.add_conditional_edges("main", self.next_step, {"delegate": "delegate", "main": "main", END: END})
        graph.add_edge("delegate", "main")
        try:
            output = graph.compile().invoke(
                {"messages": [{"role": "system", "content": prompt}, *messages]},
                {"recursion_limit": 2 * TOOL_ROUND_LIMIT + 6},
            )["output"]
        except LLMError as exc:
            if self.candidate is None:
                raise
            issue = self.runtime.issue("investigation", self.span, exc, operation="complete the plan")
            self.runtime.note(issue["error_summary"])
            output = self.candidate
        finally:
            gaps = finish_plan(self.runtime, self.findings, self.span, self._closing_reason())
        if isinstance(output, str):
            return with_open_questions(output, gaps)
        return output

    def can_delegate(self) -> bool:
        return self.remaining_delegations > 0 and self.runtime.has_tool_budget() and self.runtime.can_investigate()

    def can_plan(self) -> bool:
        return self.remaining_plan_updates > 0 and self.runtime.can_investigate()

    def can_lookup(self) -> bool:
        return self.runtime.can_investigate() and self.runtime.has_shared_lookup_budget()

    def ask_main(self, turn: MainTurn) -> dict:
        self.runtime.check_phase("investigation")
        if self.investigation is not None and not self.runtime.can_investigate():
            raise LLMError(INVESTIGATION_CUTOFF, code="investigation_cutoff")
        transcript = turn["messages"]
        repairing = turn.get("repairing", False)
        active_tools = []
        if not repairing and self.remaining_tool_rounds > 0:
            if self.can_delegate():
                active_tools.extend(self.investigation_schema)
            if self.can_plan():
                active_tools.extend(self.plan_schema)
            if self.can_lookup():
                active_tools.extend(self.shared_schema)
        request = transcript
        if not repairing and (not self.runtime.can_investigate() or not active_tools):
            request = [*transcript, {"role": "system", "content": BUDGET_REACHED}]
        operation = "plan review" if turn.get("reviewing_plan") else "response repair" if repairing else "model turn"
        message = self.runtime.chat(
            request, active_tools or None, span=self.span, operation=operation,
            counts={"delegations": self.remaining_delegations, "plan updates": self.remaining_plan_updates},
        )
        if active_tools and message.get("tool_calls"):
            self.remaining_tool_rounds -= 1
            return {"messages": [*transcript, message]}
        try:
            if message.get("tool_calls"):
                raise LLMError("The model returned tool calls during a response without tools.", code="illegal_tool_calls")
            output = (self.parse(message.get("content")) if self.investigation is None else
                      self.runtime.within_phase("investigation", self.parse, message.get("content")))
        except LLMError as exc:
            if self.investigation is not None or repairing:
                raise
            return {"repairing": True, "messages": [*transcript,
                {"role": "assistant", "content": message.get("content") or ""},
                {"role": "system", "content": "Return a complete final response using the evidence already collected. " + str(exc)},
            ]}
        self.candidate = output
        open_tasks = [
            task["id"] for task in (self.findings["plan"] or {}).get("tasks", [])
            if task["status"] in OPEN_TASK_STATUSES
        ]
        if open_tasks and active_tools and self.can_plan() and not turn.get("reviewing_plan"):
            return {"reviewing_plan": True, "messages": [*transcript, {
                "role": "system", "content": PLAN_REVIEW + as_json(open_tasks),
            }]}
        return {"output": output}

    def delegate(self, turn: MainTurn) -> dict:
        transcript = turn["messages"]
        results = []
        for call in transcript[-1]["tool_calls"]:
            name = call["function"]["name"]
            if name == "update_plan":
                if self.can_plan():
                    self.remaining_plan_updates -= 1
                    results.append(self.runtime.tool_message(call, self._invoke_plan, note_invalid=False))
                else:
                    results.append(self.runtime.tool_message(call))
            elif name in SHARED_LOOKUP_TOOLS:
                results.append(self.runtime.tool_message(call, self._invoke_lookup if self.can_lookup() else None))
            elif self.can_delegate():
                self.remaining_delegations -= 1
                results.append(self.runtime.tool_message(call, self._invoke_investigator))
                if self.remaining_delegations == 0:
                    self.runtime.note(DELEGATION_LIMIT)
            else:
                results.append(self.runtime.tool_message(call))
        return {"messages": [*transcript, *results]}

    @staticmethod
    def next_step(turn: MainTurn) -> str:
        if "output" in turn:
            return END
        return "delegate" if turn["messages"][-1].get("tool_calls") else "main"

    def _publish_plan(self, plan: dict) -> dict:
        return publish_plan(self.runtime, self.findings, self.span, plan)

    def _publish_model_plan(self, plan: dict) -> dict:
        self.runtime.check_phase("investigation")
        if not self.runtime.can_investigate():
            raise LLMError(INVESTIGATION_CUTOFF, code="investigation_cutoff")
        return self._publish_plan(plan)

    def _investigate(
        self, investigator: DomainKnowledgeInvestigator | CodeInvestigator, question: str, task_id: str | None,
    ) -> dict:
        return run_investigation(
            investigator, question, task_id, runtime=self.runtime, findings=self.findings, span=self.span,
            publish_plan=self._publish_plan,
        )

    def _invoke_investigator(self, name: str, arguments: dict) -> dict:
        return self.runtime.call_tool(MAIN_AGENT, self.span, self.investigators, name, arguments, delegation=True)

    def _invoke_lookup(self, name: str, arguments: dict) -> dict:
        return self.runtime.call_tool(MAIN_AGENT, self.span, self.shared_tools, name, arguments)

    def _invoke_plan(self, _name: str, arguments: dict) -> dict:
        try:
            return self.plan_tool.invoke(arguments)
        except LLMError as exc:
            self.runtime.note(str(exc))
            return {"error": "budget_exhausted", "message": BUDGET_MESSAGE}
        except ValidationError as exc:
            issues = [
                {"field": ".".join(map(str, error["loc"])), "message": error["msg"]}
                for error in exc.errors(include_input=False, include_context=False, include_url=False)[:5]
            ]
            return {"error": "invalid_arguments", "issues": issues, "plan": self.findings["plan"]}

    def _closing_reason(self) -> str:
        if self.runtime.remaining() <= 0:
            return str(self.runtime.budget.timeout("investigation"))
        if not self.runtime.can_investigate():
            return INVESTIGATION_CUTOFF
        if self.runtime.tool_count >= MAX_RUN_TOOLS:
            return TOOL_LIMIT
        if self.remaining_delegations <= 0:
            return DELEGATION_LIMIT
        return "The investigation ended before this task could be verified."


def with_open_questions(reply: str, gaps: list[str]) -> str:
    """Append the plan gaps that a chat reply does not already mention, within the reply length limit."""
    missing = [gap for gap in gaps if gap not in reply]
    if not missing:
        return reply
    suffix = "\n\nOpen Questions\n" + "\n".join(f"- {gap}" for gap in missing)
    return reply[:max(0, MAX_REPLY_CHARS - len(suffix))].rstrip() + suffix[:MAX_REPLY_CHARS]
