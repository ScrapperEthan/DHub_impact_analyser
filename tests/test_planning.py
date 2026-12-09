"""Adaptive planning in Chat and Report: an implicit investigation first, then a plan with task-bound evidence and revisions."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import ChatResult
from dhub.reports.demo import DEMO_REQUIREMENT
from tests.gateway_fixture import HANDOFF, MAIN_TOOLS, ChatGateway, tool_request


class AdaptivePlanningTest(unittest.TestCase):
    def test_both_modes_can_create_and_revise_a_plan_after_an_implicit_investigation(self):
        domain_task = {"id": "T1", "agent": "domain", "question": "Verify the current rule", "status": "completed"}
        code_task = {"id": "T2", "agent": "code", "question": "Check the shared implementation path", "status": "in_progress"}
        follow_up = {"id": "T3", "agent": "code", "question": "Verify the deployed environment", "status": "pending"}
        plan = {
            "goal": "Assess the Frequency Cap change", "scope": {"Channel": "Outbound"}, "candidate_steps": ["P5 Step 18"],
            "reason": "The rule was verified. Check the shared implementation. Test fixture secret: test-token", "tasks": [domain_task, code_task],
        }
        revised = {
            **plan, "reason": "Verify the shared path against the deployed environment.",
            "tasks": [domain_task, {**code_task, "status": "completed"}, follow_up],
        }
        checked = []

        def request_tool(name, arguments, index):
            return {"role": "assistant", "content": None, "tool_calls": [tool_request(name, arguments, str(index))]}

        def chat(messages, tools, *, timeout):
            prompt = messages[0]["content"]
            results = [json.loads(msg["content"]) for msg in messages if msg["role"] == "tool"]
            if "\nPhase: report\n" in prompt:
                self.assertIsNone(tools)
                self.assertFalse(results)
                return ChatResult(ChatGateway._json_message({"report": {
                    "requirement_summary": "Frequency Cap change", "summary": "Investigation results",
                }}), {})
            if "# Domain knowledge investigation" in prompt:
                self.assertIsNone(json.loads(messages[1]["content"])["plan"])
                if not results:
                    return ChatResult(request_tool("read_document", {
                        "page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18",
                    }, 1), {})
                return ChatResult(ChatGateway._json_message({"evidence_ids": results[-1]["evidence_ids"]}), {})
            if "# Code investigation" in prompt:
                handoff = json.loads(messages[1]["content"])
                self.assertEqual(handoff["plan"]["version"], 1)
                self.assertEqual(handoff["task"]["task_id"], "T2")
                prior, = handoff["domain_findings"]
                self.assertEqual((prior["finding_id"], prior["evidence_ids"]), ("F1", ["E1"]))
                if not results:
                    return ChatResult(request_tool("read_file", {
                        "repo_id": "fixture-decision", "path": "decision/frequency.py",
                    }, 1), {})
                return ChatResult(ChatGateway._json_message({"evidence_ids": results[-1]["evidence_ids"]}), {})

            self.assertEqual({tool["function"]["name"] for tool in tools}, MAIN_TOOLS)
            self.assertIn("Documents can be outdated", prompt)
            self.assertIn("at the pinned Git commit", prompt)
            index = len(results)
            if index == 0:
                message = request_tool("investigate_domain", {"question": "Verify the Frequency Cap rule"}, index)
            elif index == 1:
                self.assertEqual(results[-1]["findings"]["evidence_ids"], ["E1"])
                message = request_tool("update_plan", {**plan, "goal": "核对频控目标"}, index)
            elif index == 2:
                self.assertEqual(results[-1]["error"], "invalid_arguments")
                self.assertIsNone(results[-1]["plan"])
                message = request_tool("update_plan", plan, index)
            elif index == 3:
                self.assertEqual(results[-1]["plan"]["version"], 1)
                question = {"question": "Verify the shared implementation for both channels"}
                message = {"role": "assistant", "content": None, "tool_calls": [
                    tool_request("investigate_code", question, "missing-task"),
                    tool_request("investigate_code", {**question, "task_id": "T99"}, "unknown-task"),
                    tool_request("investigate_code", {**question, "task_id": "T1"}, "wrong-agent"),
                    tool_request("investigate_code", {**question, "task_id": "T2"}, "valid-task"),
                ]}
            elif index == 7:
                self.assertEqual([result["error"] for result in results[-4:-1]], [
                    "task_id_required", "unknown_task_id", "task_agent_mismatch",
                ])
                delegation = results[-1]
                self.assertEqual(delegation["findings"]["evidence_ids"], ["E2"])
                self.assertEqual(delegation["evidence_index"][0]["task_id"], "T2")
                self.assertEqual(delegation["plan"]["version"], 2)
                self.assertEqual(delegation["plan"]["tasks"][1]["status"], "in_progress")
                self.assertEqual(delegation["plan"]["tasks"][1]["evidence_ids"], ["E2"])
                message = request_tool("update_plan", {
                    **revised, "tasks": [domain_task, {**code_task, "evidence_ids": ["E99"]}],
                }, index)
            elif index == 8:
                self.assertEqual(results[-1]["error"], "invalid_arguments")
                message = request_tool("update_plan", revised, index)
            else:
                self.assertEqual(results[-1]["plan"]["version"], 3)
                if messages[-1]["role"] == "system":
                    self.assertIn("Open task IDs", messages[-1]["content"])
                    checked.append(prompt)
                message = (
                    ChatGateway._json_message(HANDOFF) if "# Impact investigation handoff" in prompt
                    else {"role": "assistant", "content": "调查结果"}
                )
            return ChatResult(message, {})

        with TemporaryDirectory() as directory:
            settings = Settings(
                db_path=Path(directory) / "runs.sqlite3", llm=LLMConfig(provider="openai_chat", api_key="test-token"),
            )
            with patch("dhub.agents.runtime.create_client", return_value=SimpleNamespace(chat=chat)):
                with TestClient(create_app(settings)) as client:
                    response = client.post("/api/chat/stream", json={"message": DEMO_REQUIREMENT})
                    self.assertEqual(response.headers["content-type"], "application/x-ndjson")
                    chat_events = [json.loads(line) for line in response.iter_lines()]
                    run_id = client.post("/api/runs", json={"requirement": DEMO_REQUIREMENT}).json()["run_id"]
                    response = client.get(f"/api/runs/{run_id}/stream")
                    run_events = [json.loads(line) for line in response.iter_lines()]
                    run = client.get(f"/api/runs/{run_id}").json()

        self.assertEqual(len(checked), 2)
        self.assertEqual(chat_events[-1]["type"], "chat.completed")
        self.assertIn(follow_up["question"], chat_events[-1]["reply"])
        self.assertEqual(run_events[-1]["status"], "partial")
        self.assertIn(follow_up["question"], " ".join(run["report"]["open_questions"]))
        implicit, bound = run["report"]["evidence"]
        self.assertNotIn("task_id", implicit)
        self.assertEqual((bound["evidence_id"], bound["task_id"]), ("E2", "T2"))
        for events in (chat_events, run_events):
            plans = [event["plan"] for event in events if event["type"] == "plan.updated"]
            self.assertEqual([plan["version"] for plan in plans], [1, 2, 3, 4])
            self.assertEqual([len(plan["tasks"]) for plan in plans], [2, 2, 3, 3])
            self.assertEqual(plans[-1]["tasks"][-1]["status"], "blocked")
            self.assertEqual([plan["tasks"][1]["evidence_ids"] for plan in plans], [[], ["E2"], ["E2"], ["E2"]])
            self.assertTrue(all(not plan["tasks"][0]["evidence_ids"] for plan in plans))
            code_spans = [
                event for event in events if event["type"].startswith("agent.") and event["agent_id"] == "code"
            ]
            self.assertEqual([event["input_summary"]["task_id"] for event in code_spans], ["T2", "T2"])
            self.assertEqual(sum(event["type"] == "tool.started" for event in events), 2)
            order = [event.get("tool_name", event["type"]) for event in events]
            self.assertLess(order.index("read_document"), order.index("plan.updated"))
            self.assertLess(order.index("plan.updated"), order.index("read_file"))
            self.assertNotIn("test-token", json.dumps(events))

if __name__ == "__main__":
    unittest.main()
