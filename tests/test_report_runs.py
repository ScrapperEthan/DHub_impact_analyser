"""Report runs end to end: the offline example, a simulated Chat Completions gateway, and replay of older SQLite records."""

import json
import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import OpenAIChat
from dhub.reports.demo import DEMO_REQUIREMENT, DEMO_REQUIREMENT_ZH
from dhub.reports.localization import LANGUAGE_POLICY
from dhub.store import RunStore
from tests.gateway_fixture import ANALYSIS_TASKS, ChatGateway
from tests.run_fixture import ReportRunMixin


class ReportRunTest(ReportRunMixin, unittest.TestCase):
    def test_offline_run_and_replay(self):
        with TemporaryDirectory() as directory:
            settings = Settings(db_path=Path(directory) / "runs.sqlite3")
            with TestClient(create_app(settings)) as client:
                page = client.get("/")
                self.assertEqual(page.status_code, 200)
                self.assertIn('lang="en"', page.text)
                self.assertIn("Run Analysis", page.text)
                self.assertEqual(client.get("/static/app.js").status_code, 200)
                snapshot, events = self.run_case(client)
            self.assertEqual(snapshot["status"], "succeeded", snapshot)
            self.assertEqual(snapshot["data_mode"], "demo")
            self.assertEqual(snapshot["locale"], "en")
            self.assertEqual(snapshot["source_snapshot"]["knowledge"]["document_count"], 2)
            self.assertEqual({repo["repo_id"] for repo in snapshot["source_snapshot"]["repositories"]},
                             {"fixture-decision", "fixture-channel"})
            report = snapshot["report"]
            self.assertEqual(report["current_support"]["status"], "change_required")
            self.assertTrue(any("P5 Step 18" in item["target"] for item in report["impact_items"]))
            self.assertEqual({entry["source_type"] for entry in report["evidence"]}, {"confluence", "code"})
            self.assertTrue(any(entry.get("page_id") == "DEMO-FD2" for entry in report["evidence"]))
            self.assertTrue(any(entry.get("path") == "decision/inbound.py" for entry in report["evidence"]))
            self.assert_grounded_trace(report, events)
            plans = [event["plan"] for event in events if event["type"] == "plan.updated"]
            self.assertEqual([plan["version"] for plan in plans], [1, 2, 3, 4])
            self.assertEqual([len(plan["tasks"]) for plan in plans], [2, 2, 4, 4])
            self.assertTrue(all(task["status"] == "completed" for task in plans[-1]["tasks"]))
            self.assertEqual([task["evidence_ids"] for task in plans[-1]["tasks"]], [
                ["E1", "E2"], ["E3", "E4", "E5"], ["E6", "E7"], ["E8"],
            ])
            trace = {event["span_id"]: event for event in events if event["type"].endswith(".finished")}
            evidence_by_id = {entry["evidence_id"]: entry for entry in report["evidence"]}
            for task in plans[-1]["tasks"]:
                for evidence_id in task["evidence_ids"]:
                    entry = evidence_by_id[evidence_id]
                    self.assertEqual(entry["task_id"], task["id"])
                    span = trace[entry["tool_span_id"]]["parent_span_id"]
                    self.assertEqual(trace[span]["input_summary"]["task_id"], task["id"])
            self.assertNotRegex(json.dumps([report, events], ensure_ascii=False), r"[\u3400-\u9fff]")
            tools = {event["tool_name"]: event for event in events if event["type"] == "tool.finished"}
            self.assertEqual(tools["codegraph_explore"]["output_summary"]["result_ref"],
                             tools["codegraph_read_result"]["output_summary"]["result_ref"])

            with TestClient(create_app(settings)) as client:
                base_url = f"/api/runs/{snapshot['run_id']}"
                self.assertEqual(client.get(base_url).json(), snapshot)
                listed, = client.get("/api/runs").json()["runs"]
                self.assertEqual(
                    (listed["run_id"], listed["status"], listed["requirement"]),
                    (snapshot["run_id"], "succeeded", DEMO_REQUIREMENT),
                )
                self.assertNotIn("report", listed)
                replay = client.get(f"{base_url}/events", params={"after_seq": 5}).json()
                self.assertEqual(replay, {"events": events[5:], "next_after_seq": events[-1]["seq"]})
                streamed = client.get(f"{base_url}/stream", params={"after_seq": 5})
                self.assertEqual([json.loads(line) for line in streamed.iter_lines()], events[5:])
                drained = client.get(f"{base_url}/stream", params={"after_seq": events[-1]["seq"]})
                self.assertEqual(drained.content, b"")

    def test_legacy_sqlite_report_keeps_original_format(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "runs.sqlite3"
            legacy_report = {"summary": "Legacy report", "impact_items": [], "evidence": []}
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("""
                    CREATE TABLE runs (
                        run_id TEXT PRIMARY KEY, requirement TEXT, data_mode TEXT, status TEXT, created_at TEXT,
                        started_at TEXT, finished_at TEXT, source_snapshot TEXT, report TEXT, error TEXT
                    )
                """)
                db.execute(
                    "INSERT INTO runs VALUES ('legacy', 'Old request', 'demo', 'succeeded', '2026-11-25', "
                    "NULL, '2026-11-25', NULL, ?, NULL)",
                    (json.dumps(legacy_report),),
                )
            with TestClient(create_app(Settings(db_path=path))) as client:
                snapshot = client.get("/api/runs/legacy").json()
                self.assertEqual(snapshot["report"], legacy_report)
                self.assertNotIn("locale", snapshot)
                listed, = client.get("/api/runs").json()["runs"]
                self.assertNotIn("locale", listed)

    def test_openai_chat_native_tool_calls_and_report(self):
        with TemporaryDirectory() as directory, ChatGateway() as gateway:
            thread = Thread(target=gateway.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                settings = Settings(
                    db_path=Path(directory) / "runs.sqlite3",
                    llm=LLMConfig(
                        provider="openai_chat",
                        base_url=f"http://127.0.0.1:{gateway.server_port}/v1",
                        api_key="test-token",
                        model="test-model",
                        max_tokens=1234,
                    ),
                )
                with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1,localhost"}), TestClient(create_app(settings)) as client:
                    snapshot, events = self.run_case(client, requirement=DEMO_REQUIREMENT_ZH, locale="zh-CN")
                    chinese_calls = gateway.calls.copy()
                    gateway.calls.clear()
                    gateway.evidence_ids.clear()

                    def complete_in_memory(request):
                        message = gateway.complete(request.url.path, request.headers.get("Authorization"), json.loads(request.content))
                        return httpx.Response(200, json={"choices": [{"message": message}]})

                    model = OpenAIChat(settings.llm, transport=httpx.MockTransport(complete_in_memory))
                    with patch("dhub.agents.runtime.create_client", return_value=model):
                        english_snapshot, _ = self.run_case(client, requirement=DEMO_REQUIREMENT_ZH, locale="en")
                self.assertEqual(gateway.errors, [])
                self.assertEqual(chinese_calls, [
                    "normalize",
                    "investigate_code", "request:read_file", "result:read_file",
                    "investigate_domain", "request:read_document", "result:read_document",
                    "investigate_code", "request:read_file", "result:read_file",
                    "investigate_domain", "request:read_document", "result:read_document",
                    "handoff", "report:invalid", "report", "localize",
                ])
                self.assertEqual(gateway.calls, chinese_calls[:-1])
                self.assertEqual(*gateway.investigation_inputs)
                self.assertNotIn("original_requirement", gateway.investigation_inputs[0])
                zh_input, en_input = gateway.assessment_inputs
                self.assertEqual(zh_input["investigation_guidelines"], en_input["investigation_guidelines"])
                self.assertEqual(zh_input["original_requirement"], DEMO_REQUIREMENT_ZH)
                self.assertEqual(en_input["original_requirement"], DEMO_REQUIREMENT_ZH)
                self.assertEqual(english_snapshot["report"]["explanation_locale"], "en")
            finally:
                gateway.shutdown()
                thread.join()

        self.assertEqual(snapshot["status"], "partial", snapshot)
        report = snapshot["report"]
        self.assertEqual(report["report_status"], "completed")
        self.assertEqual(report["summary"], "网关生成的影响报告")
        self.assertEqual(report["canonical_assessment"]["summary"], "Gateway-generated impact report")
        modules = {row["module_id"]: row for row in report["checklist_assessment"]["modules"]}
        confirmed, attempted, dynamic = modules["M05"]["checks"]
        self.assertEqual(dynamic["question"], "Does Outbound call the shared Frequency Cap function?")
        self.assertEqual(dynamic["conclusion"], "核对了当前豁免规则")
        self.assertEqual(confirmed["impact_item_ids"], ["process-1"])
        self.assertEqual(confirmed["evidence_ids"], list(gateway.evidence_ids.values()))
        self.assertEqual(attempted["assessment_stage"], "reviewed")
        self.assertEqual(attempted["status"], "unknown")
        self.assertEqual(dynamic["status"], "potential")
        self.assertEqual(len(attempted["investigation_span_ids"]), 1)
        self.assertTrue(any(event["span_id"] == attempted["investigation_span_ids"][0] for event in events))
        self.assertEqual(modules["M04"]["checks"][0]["status"], "unknown")
        self.assertEqual(modules["M04"]["checks"][0]["assessment_stage"], "unassessed")
        self.assertEqual(modules["M05"]["status"], "impacted")
        self.assertEqual(modules["M05"]["coverage"]["gaps"], ["未取得实际部署配置。"])
        self.assertIn("QA", modules["M05"]["coverage"]["unreviewed_roles"])
        self.assertEqual(report["current_support"]["evidence_ids"], list(gateway.evidence_ids.values()))
        self.assertEqual({entry["source_type"] for entry in report["evidence"]}, {"confluence", "code"})
        self.assert_grounded_trace(report, events)
        delegates = [event for event in events if event["type"] == "agent.started" and event["agent_id"] != "main"]
        self.assertEqual([event["agent_id"] for event in delegates], ["code", "domain", "code", "domain"])
        self.assertEqual([event["input_summary"]["question"] for event in delegates], [question for _, question in ANALYSIS_TASKS])
        self.assertEqual([event["tool_name"] for event in events if event["type"] == "tool.finished"], [
            "read_file", "read_document", "read_file", "read_document",
        ])
        self.assertNotIn("test-token", json.dumps(events))
        model_events = [event for event in events if event["type"] == "llm.finished"]
        self.assertEqual([event["input_summary"]["call"] for event in model_events], list(range(1, len(model_events) + 1)))
        self.assertEqual({event["run_id"] for event in model_events}, {snapshot["run_id"]})
        self.assertEqual({event["phase"] for event in model_events}, {"normalization", "investigation", "report", "localization"})
        self.assertEqual(events[-1]["output_summary"], {
            "investigation_status": "partial", "report_status": "completed", "localization_status": "complete",
        })

    def test_legacy_fixed_checklists_replay_from_sqlite(self):
        with TemporaryDirectory() as directory:
            settings = Settings(db_path=Path(directory) / "runs.sqlite3")
            store = RunStore(settings.db_path)
            expected = {}
            for policy, summary, question in (
                ({}, "旧报告", "原有固定问题"),
                ({"language_policy": LANGUAGE_POLICY, "explanation_locale": "zh-CN"}, "英文结构的旧报告", "Saved fixed question"),
            ):
                report = {**policy, "summary": summary, "evidence": [], "checklist_assessment": {
                    "schema_version": 1, "template_version": "v1-en-1" if policy else "v1-1", "modules": [{
                        "module_id": "M05", "title": "Decision Kernel", "checks": [{
                            "check_id": "M05-DEV", "role": "Dev", "question": question, "status": "unknown",
                        }],
                    }],
                }}
                run_id = store.create_run("Saved request", "demo", "zh-CN")
                store.start_run(run_id)
                store.finish_run(run_id, "succeeded", report, None)
                expected[run_id] = report
            with TestClient(create_app(settings)) as client:
                for run_id, report in expected.items():
                    self.assertEqual(client.get(f"/api/runs/{run_id}").json()["report"], report)
                    events = client.get(f"/api/runs/{run_id}/events").json()["events"]
                    self.assertEqual([event["type"] for event in events], ["run.started", "run.finished"])

if __name__ == "__main__":
    unittest.main()
