import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from dhub.agents.runtime import MAX_SHARED_LOOKUPS, AgentRuntime, RunBudget, as_json
from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import OpenAIChat
from dhub.sources.manager import Sources
from dhub.store import RunStore
from tests.gateway_fixture import ChatGateway, tool_request


DOC_TEXT = "Frequency Cap checks how many contacts there would be after the proposed contact."
CODE_TEXT = "return contact_count <= settings.maximum_contacts"
CONFLICT = "The deployed override value is unavailable for comparison."


class FindingsHandoffTests(unittest.TestCase):
    def make_runtime(self):
        settings = Settings()
        sources = Sources()
        events = []
        runtime = AgentRuntime(settings, sources, sources.snapshot(), events.append, budget=RunBudget.start(settings))
        return runtime, events

    def test_lookup_pagination_keeps_source_coordinates_and_does_not_cross_runs(self):
        runtime, events = self.make_runtime()
        source_tools = runtime.sources.domain.toolset()
        with runtime.agent_span("domain", "Read rule", "main", {"task_id": "T1", "question": "Find the cap"}) as span:
            runtime.call_tool("domain", span, source_tools, "read_document", {
                "page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18", "limit": 120,
            })
            runtime.call_tool("domain", span, source_tools, "read_document", {
                "page_id": "DEMO-SETTINGS", "version": "1", "section": "Frequency Cap", "limit": 120,
            })
        original = deepcopy(runtime.evidence)
        state = {"findings": []}
        lookup = runtime.shared_lookup_tools(state)
        with runtime.agent_span("code", "Check scope", "main", {"task_id": "T2", "question": "Check the cap"}) as span:
            def call(name, **args):
                return runtime.call_tool("code", span, lookup, name, args)

            first = call("list_evidence", task_id="T1", agent="domain", source_type="confluence", limit=1)
            second = call("list_evidence", task_id="T1", agent="domain", offset=first["next_offset"])
            self.assertEqual((first["total"], first["has_more"], second["has_more"]), (2, True, False))
            self.assertEqual([item["evidence_id"] for item in first["results"] + second["results"]], ["E1", "E2"])
            self.assertNotIn("excerpt", first["results"][0])
            page = call("read_evidence", evidence_id="E1", limit=49)
            tail = call("read_evidence", evidence_id="E1", offset=page["next_offset"])
            self.assertEqual(page["excerpt"] + tail["excerpt"], original["E1"]["excerpt"])
            self.assertEqual((page["has_more"], tail["has_more"], page["source_continuation"]), (True, False, {"next_offset": 120}))
            self.assertEqual(page["evidence"]["section_id"], original["E1"]["section_id"])
            self.assertEqual(page["evidence"]["version"], original["E1"]["version"])
            self.assertEqual(call("read_evidence", evidence_id="E1", offset=120)["error"], "invalid_evidence_offset")
            self.assertEqual(call("read_evidence", evidence_id="E1", limit=9999)["error"], "invalid_arguments")
            self.assertEqual(call("read_evidence", evidence_id="E9")["error"], "evidence_not_found")
            for _ in range(MAX_SHARED_LOOKUPS - runtime.shared_lookup_count):
                self.assertNotIn("error", call("list_evidence", query="FD2"))
            self.assertEqual(call("list_evidence")["error"], "budget_exhausted")
        self.assertEqual((runtime.tool_count, runtime.shared_lookup_count), (2, MAX_SHARED_LOOKUPS))
        self.assertEqual(runtime.task_evidence("T2"), ["E1"])
        self.assertEqual(runtime.evidence, original)
        reads = [event for event in events if event["type"] == "tool.finished" and event["tool_name"] == "read_evidence"
                 and event["status"] == "succeeded"]
        self.assertTrue(all(row["output_summary"]["original_tool_span_id"] == original["E1"]["tool_span_id"] for row in reads))
        self.assertTrue(all(row["span_id"] != original["E1"]["tool_span_id"] for row in reads))
        self.assertNotIn(original["E1"]["excerpt"], as_json(events))

        other, _ = self.make_runtime()
        own_lookup = other.shared_lookup_tools({"findings": []})
        self.assertEqual(other.call_tool("main", "chat", own_lookup, "read_evidence", {"evidence_id": "E1"})["error"],
                         "evidence_not_found")
        self.assertEqual(other.call_tool("main", "chat", own_lookup, "list_evidence", {})["total"], 0)
        with patch("dhub.agents.budget.monotonic", return_value=other.budget.deadline):
            self.assertEqual(other.call_tool("main", "chat", own_lookup, "list_evidence", {})["error"], "budget_exhausted")

    def test_default_handoff_prioritizes_task_and_other_findings_remain_discoverable(self):
        runtime, _ = self.make_runtime()
        state = {"requirement": "Review the cap", "plan": None, "findings": []}
        task = {"task_id": "T1", "question": "Review an eligibility exception"}
        first = runtime.record_finding(state, "domain", task, {"rules": [{"conclusion": "An exception applies."}]})
        for index in range(8):
            runtime.record_finding(state, "code", {"task_id": "T2", "question": "Review logging"},
                                   {"coverage": [f"Inspected log output {index}."]})
        context = runtime.assignment_context(state, {"task_id": "T1", "question": "Follow up on the rule"})
        self.assertEqual(context["domain_findings"], [first])
        self.assertEqual(context["code_findings"], [])
        self.assertEqual(context["findings_available"], 9)
        tools = runtime.shared_lookup_tools(state)
        page = runtime.call_tool("domain", "main", tools, "list_findings", {"task_id": "T2", "offset": 6})
        self.assertEqual([row["finding_id"] for row in page["results"]], ["F8", "F9"])

    def test_real_gateway_payload_handoff_selected_evidence_and_sqlite_replay(self):
        config = LLMConfig(provider="openai_chat", base_url="http://127.0.0.1/v1", model="handoff-fixture")
        tasks = [
            {"id": "T1", "agent": "domain", "question": "Check the Frequency Cap rule", "status": "in_progress"},
            {"id": "T2", "agent": "code", "question": "Check the Frequency Cap implementation", "status": "pending"},
            {"id": "T3", "agent": "domain", "question": "Compare the Frequency Cap implementation and rule", "status": "pending"},
        ]
        plan = {"goal": "Compare the current rule and implementation", "reason": "Check cross-channel behavior.", "tasks": tasks}
        originals = {}
        measurements = []

        def complete(request):
            payload = json.loads(request.content)
            message = model(payload["messages"], payload.get("tools", []))
            return httpx.Response(200, json={"choices": [{"message": message,
                                  "finish_reason": "tool_calls" if message.get("tool_calls") else "stop"}]})

        def dispatch(*calls):
            return {"role": "assistant", "content": None, "tool_calls": list(calls)}

        def model(messages, tools):
            prompt = messages[0]["content"]
            data = json.loads(messages[1]["content"])
            results = {message["tool_call_id"]: json.loads(message["content"]) for message in messages if message["role"] == "tool"}
            names = {tool["function"]["name"] for tool in tools}
            if "\nPhase: report\n" in prompt:
                self.assertEqual(len(messages), 2)
                self.assertFalse(tools)
                self.assertNotIn(DOC_TEXT, messages[1]["content"])
                self.assertEqual([row["evidence_id"] for row in data["evidence_index"]], ["E1", "E2"])
                chosen, = data["reviewed_evidence"]
                self.assertEqual(chosen["evidence_ids"], ["E2"])
                self.assertIn(CODE_TEXT, chosen["excerpt"])
                self.assertEqual(data["code_findings"][0]["finding_id"], "F2")
                self.assertEqual(data["domain_findings"][-1]["open_questions"], [CONFLICT])
                baseline = {**data, "evidence_index": [
                    {**row, "excerpt": originals[row["evidence_id"]][:1800]} for row in data["evidence_index"]
                ], "reviewed_evidence": []}
                measurements.append((len(messages[1]["content"]), len(as_json(baseline))))
                return ChatGateway._json_message({"report": {
                    "requirement_summary": "Verify the Frequency Cap rule", "summary": "The rule and code conditional were reviewed.",
                    "current_support": {"status": "change_required", "evidence_ids": ["E1", "E2", "E404"]},
                    "open_questions": [CONFLICT],
                }})
            if task := data.get("task"):
                self.assertTrue({"list_evidence", "list_findings", "read_evidence"} <= names)
                self.assertNotIn(DOC_TEXT, messages[1]["content"])
                self.assertNotIn(CODE_TEXT, messages[1]["content"])
                self.assertTrue(all("excerpt" not in row for row in data["evidence_index"]))
                if task["task_id"] == "T1":
                    if not results:
                        return dispatch(tool_request("read_document", {
                            "page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18",
                        }, "document"))
                    originals["E1"] = results["document"]["content"]
                    self.assertIn(DOC_TEXT, originals["E1"])
                    return ChatGateway._json_message({
                        "rules": [{"conclusion": "The demo cap applies to campaigns on both channels.", "evidence_ids": ["E1"]},
                                  {"conclusion": DOC_TEXT}], "excerpt": originals["E1"],
                    })
                if task["task_id"] == "T2":
                    if not results:
                        self.assertEqual(data["domain_findings"][0]["finding_id"], "F1")
                        return dispatch(tool_request("list_findings", {"finding_id": "F1"}, "find"),
                                        tool_request("read_evidence", {"evidence_id": "E1", "limit": 180}, "rule"))
                    if "file" not in results:
                        self.assertIn(DOC_TEXT, results["rule"]["excerpt"])
                        self.assertEqual(results["find"]["results"][0]["evidence_ids"], ["E1"])
                        return dispatch(tool_request("read_file", {"repo_id": "fixture-decision", "path": "decision/frequency.py"}, "file"))
                    originals["E2"] = "\n".join(f"{line['line']}  {line['text']}" for line in results["file"]["lines"])
                    return ChatGateway._json_message({
                        "implementations": [{"conclusion": "Eligibility uses a count that includes the proposed contact.",
                                             "evidence_ids": ["E2"], "symbol": "should_allow_campaign"}],
                    })
                self.assertEqual(task["task_id"], "T3")
                if not results:
                    return dispatch(tool_request("list_evidence", {"agent": "code", "task_id": "T2"}, "locate"),
                                    tool_request("read_evidence", {"evidence_id": "E2"}, "verify"))
                listed, = results["locate"]["results"]
                self.assertIn(CODE_TEXT, results["verify"]["excerpt"])
                self.assertEqual(listed["commit_sha"], results["verify"]["evidence"]["commit_sha"])
                self.assertEqual(listed["tool_span_id"], results["verify"]["original_tool_span_id"])
                return ChatGateway._json_message({"conflicts": [{"conclusion": CONFLICT, "evidence_ids": ["E2"]}],
                                                  "open_questions": [CONFLICT]})

            self.assertIn("# Impact investigation handoff", prompt)
            self.assertNotIn("Report JSON Schema", prompt)
            if not results:
                return dispatch(tool_request("update_plan", plan, "plan"), *[
                    tool_request("investigate_" + task["agent"], {"question": task["question"], "task_id": task["id"]}, task["id"])
                    for task in tasks
                ])
            if "main-read" not in results:
                self.assertNotIn(DOC_TEXT, as_json(results))
                self.assertNotIn(CODE_TEXT, as_json(results))
                return dispatch(tool_request("read_evidence", {"evidence_id": "E1", "limit": 180}, "main-read"),
                                tool_request("update_plan", {**plan, "tasks": [{**task, "status": "completed"} for task in tasks]}, "done"))
            self.assertIn(DOC_TEXT, results["main-read"]["excerpt"])
            return ChatGateway._json_message({"open_questions": [CONFLICT], "evidence_to_review": [
                {"evidence_id": "E2", "offset": originals["E2"].index(CODE_TEXT), "limit": 80},
            ]})

        with TemporaryDirectory() as directory:
            settings = Settings(db_path=Path(directory) / "runs.sqlite3", llm=config)
            adapter = OpenAIChat(config, transport=httpx.MockTransport(complete))
            with patch("dhub.agents.runtime.create_client", return_value=adapter), TestClient(create_app(settings)) as client:
                run_id = client.post("/api/runs", json={"requirement": "Verify the Frequency Cap rule"}).json()["run_id"]
                stream = client.get(f"/api/runs/{run_id}/stream")
                events = [json.loads(line) for line in stream.iter_lines()]
                response = client.get(f"/api/runs/{run_id}")
                path = Path(directory) / "assessment.json"
                path.write_bytes(response.content)
            report = json.loads(path.read_text(encoding="utf-8"))["report"]
            self.assertEqual(RunStore(settings.db_path).get_run(run_id)["report"], report)
        self.assertEqual((report["report_status"], report["investigation_status"]), ("completed", "partial"))
        self.assertEqual(report["current_support"]["evidence_ids"], ["E1", "E2"])
        self.assertEqual([row["finding_id"] for row in report["investigation_findings"]], ["F1", "F2", "F3", "F4"])
        self.assertNotIn(DOC_TEXT, as_json(report["investigation_findings"]))
        self.assertIn(CONFLICT, report["open_questions"])
        self.assertEqual(len(report["checklist_assessment"]["modules"]), 7)
        self.assertTrue(all(row["status"] == "unknown" for row in report["checklist_assessment"]["modules"]))
        self.assertEqual({row["evidence_id"]: row["excerpt"] for row in report["evidence"]}, originals)
        reads = [row for row in events if row["type"] == "tool.finished" and row["tool_name"] == "read_evidence"]
        self.assertEqual([(row["agent_id"], row["phase"]) for row in reads],
                         [("code", "investigation"), ("domain", "investigation"), ("main", "investigation"), ("main", "report")])
        origins = {row["evidence_id"]: row["tool_span_id"] for row in report["evidence"]}
        for read in reads:
            evidence_id, = read["output_summary"]["evidence_ids"]
            self.assertEqual(read["output_summary"]["original_tool_span_id"], origins[evidence_id])
        current, projected = measurements[0]
        self.assertLess(current, projected)
        print(f"DHUB-005 synthetic report input: {current} chars vs {projected} with default evidence excerpts")
