import json
import os
import re
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from dhub.api.chat import ChatRequest
from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.config.assets import AssetBuild
from dhub.reports.demo import DEMO_REQUIREMENT
from tests.http_fixture import FinalReplyFailure, live_http


def records(response):
    return (json.loads(line) for line in response.iter_lines() if line)


class FailureDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db = Path(directory) / "runs.sqlite3"

    def test_queue_and_heartbeat_config_load_and_validate(self):
        defaults = Settings()
        self.assertEqual((defaults.queue_max_pending, defaults.queue_wait_seconds, defaults.stream_heartbeat_seconds), (8, 120, 12))
        with patch("dhub.config.settings.load_dotenv"), patch.dict(os.environ, {
            "DHUB_QUEUE_MAX_PENDING": "3", "DHUB_QUEUE_WAIT_SECONDS": "19", "DHUB_STREAM_HEARTBEAT_SECONDS": "2.5",
        }, clear=True):
            config = Settings.from_env()
        self.assertEqual((config.queue_max_pending, config.queue_wait_seconds, config.stream_heartbeat_seconds), (3, 19, 2.5))
        for fields in ({"queue_max_pending": 0}, {"queue_wait_seconds": float("inf")}, {"stream_heartbeat_seconds": 0}):
            with self.assertRaises(ValueError):
                Settings(**fields)

    def test_chat_limits_and_validation_use_code_points_without_echoing_input(self):
        request_id = str(uuid4())
        with TestClient(create_app(Settings(db_path=self.db))) as client, patch("dhub.analyzer.answer_chat", return_value="Reply") as reply:
            limits = client.get("/api/health").json()["chat_limits"]
            self.assertEqual(limits, {"user_chars": 8000, "assistant_chars": 12000, "history_turns": 12, "context_chars": 32000})
            pair = {"user": "中" * 8000, "assistant": "😀" * 12000}
            response = client.post("/api/chat", json={"message": "\u0085" + "😀" * 8000 + "\u3000", "history": [pair, pair],
                                                      "request_id": request_id})
            self.assertEqual(response.json(), {"reply": "Reply"})
            self.assertEqual(response.headers["X-DHub-Request-ID"], request_id)
            self.assertEqual([len(item["content"]) for item in reply.call_args.args[1]], [8000, 12000, 8000])
            cases = [
                {"message": "机" * 8001}, {"history": [{**pair, "assistant": "😀" * 12001}]},
                {"history": [{**pair, "user": "😀" * 8001}]}, {"history": [pair] * 13},
                {"history": [{"user": "secret from the request", "assistant": None}]},
                {"request_id": "secret from the request"},
            ]
            for fields in cases:
                bad = client.post("/api/chat/stream", json={"message": "Question", "request_id": request_id, **fields})
                self.assertEqual((bad.status_code, bad.headers["X-DHub-Error-Code"]), (422, "VALIDATION_ERROR"))
                self.assertNotIn("secret from the request", bad.text)
                self.assertTrue(all("input" not in issue for issue in bad.json()["detail"]))
                if "request_id" not in fields:
                    self.assertEqual(bad.headers["X-DHub-Request-ID"], request_id)
            self.assertEqual(reply.call_count, 1)
        allowed = ChatRequest(message="a" * 8000, history=[{"user": "中" * 8000, "assistant": "😀" * 12000},
                                                           {"user": "中" * 2000, "assistant": "😀" * 2000}]).messages()
        self.assertEqual(sum(len(item["content"]) for item in allowed), 32000)

    def test_failed_final_reply_delivers_evidence_and_main_diagnostic_before_terminal(self):
        request_id = str(uuid4())
        config = Settings(db_path=self.db, llm=LLMConfig(provider="openai_chat", model="synthetic"))
        with patch("dhub.agents.runtime.create_client", return_value=FinalReplyFailure()), \
                TestClient(create_app(config)) as client:
            with self.assertLogs("dhub.api", level="INFO") as logs:
                response = client.post("/api/chat/stream", json={"message": "Explain Frequency Cap.", "request_id": request_id})
            events = list(records(response))
            self.assertEqual(client.get("/api/runs").json()["runs"], [])
        self.assertEqual({event["request_id"] for event in events}, {request_id})
        self.assertEqual([event["status"] for event in events if event["type"] == "chat.status"], ["queued", "running"])
        plans = [event["plan"] for event in events if event["type"] == "plan.updated"]
        self.assertEqual(plans[-1]["tasks"][0]["status"], "blocked")
        self.assertEqual(plans[-1]["tasks"][0]["evidence_ids"], ["E1"])
        self.assertTrue(any(event["type"] == "phase.issue" and event["agent_id"] == "main"
                            and event["error_code"] == "gateway_http" for event in events[:-1]))
        evidence_event, = [event for event in events if event["type"] == "chat.evidence"]
        self.assertIs(evidence_event, events[-2])
        evidence, = evidence_event["evidence"]
        self.assertTrue(evidence["excerpt"])
        self.assertTrue(any(event["type"] == "tool.finished" and event["span_id"] == evidence["tool_span_id"] for event in events))
        terminal = events[-1]
        self.assertEqual((terminal["type"], terminal["category"], terminal["error_code"]), ("chat.error", "agent", "gateway_http"))
        self.assertNotIn("reply", terminal)
        self.assertTrue(all(request_id in line for line in logs.output))
        self.assertNotIn("Explain Frequency Cap", "\n".join(logs.output))

    def test_budget_conflict_rejects_without_a_run_and_valid_locales_are_accepted(self):
        online = LLMConfig(provider="openai_chat", model="synthetic")
        with TestClient(create_app(Settings(db_path=self.db, llm=online, run_timeout=60))) as client:
            for locale, reserved in (("en", 60), ("zh-CN", 100)):
                rejected = client.post("/api/runs", json={"requirement": "Question", "locale": locale})
                self.assertEqual((rejected.status_code, rejected.headers["X-DHub-Error-Code"]), (422, "REPORT_BUDGET_INVALID"))
                self.assertEqual((rejected.json()["reserved_seconds"], rejected.json()["run_timeout_seconds"]), (reserved, 60))
            self.assertEqual(client.get("/api/runs").json()["runs"], [])
        config = Settings(db_path=self.db, llm=online, run_timeout=60, report_reserved_seconds=20, localization_reserved_seconds=15)
        with TestClient(create_app(config)) as client, patch("dhub.analyzer.analyze", return_value=("succeeded", {"summary": "valid"}, None)):
            for locale in ("en", "zh-CN"):
                created = client.post("/api/runs", json={"requirement": "Question", "locale": locale})
                self.assertEqual(created.status_code, 202)
                run_id = created.json()["run_id"]
                self.assertEqual(list(records(client.get(f"/api/runs/{run_id}/stream")))[-1]["status"], "succeeded")

    def test_failed_start_is_terminal_and_a_transient_final_write_preserves_the_report(self):
        with TestClient(create_app(Settings(db_path=self.db))) as client:
            store = client.app.state.store
            with patch.object(store, "start_run", side_effect=sqlite3.OperationalError("private SQLite detail")):
                failed = client.post("/api/runs", json={"requirement": "Question"}).json()["run_id"]
                event, = list(records(client.get(f"/api/runs/{failed}/stream")))
                self.assertEqual((event["type"], event["error_code"]), ("run.finished", "STORE_ERROR"))
                self.assertNotIn("private SQLite", json.dumps(event))
            finish = store.finish_run
            outcome = ("succeeded", {"summary": "Verified result"}, None)
            with patch.object(store, "finish_run") as writer, \
                    patch("dhub.analyzer.analyze", return_value=outcome) as analyze:
                def first_write(*args, **kwargs):
                    if writer.call_count == 1:
                        raise sqlite3.OperationalError("busy")
                    return finish(*args, **kwargs)

                writer.side_effect = first_write
                run = client.post("/api/runs", json={"requirement": "Question"}).json()["run_id"]
                events = list(records(client.get(f"/api/runs/{run}/stream")))
                self.assertEqual([event["type"] for event in events], ["run.started", "run.finished"])
                self.assertEqual(client.get(f"/api/runs/{run}").json()["report"], outcome[1])
                self.assertEqual(writer.call_args_list[0], writer.call_args_list[1])
                self.assertEqual(analyze.call_count, 1)

    def test_asset_build_covers_modules_and_refuses_other_builds(self):
        with TestClient(create_app(Settings(db_path=self.db))) as client:
            build = client.get("/api/health").json()["asset_build"]
            self.assertRegex(build, r"^[a-f0-9]{24}$")
            for path in ("/", "/chat"):
                page = client.get(path)
                self.assertIn("no-cache", page.headers["Cache-Control"])
                assets = re.findall(r'(?:href|src)="(/assets/[^"]+)"', page.text)
                self.assertGreaterEqual(len(assets), 5)
                self.assertTrue(all(asset.startswith(f"/assets/{build}/") for asset in assets))
                self.assertEqual(client.get(path, headers={"If-None-Match": page.headers["ETag"]}).status_code, 304)
            for name in ("chat.js", "chat-history.js", "chat-render/markdown.js", "chat-render/diagrams.js",
                         "chat-render/frame.html", "chat-render/frame.js", "vendor/markdown-it-15.0.3.min.js"):
                asset = client.get(f"/assets/{build}/{name}")
                self.assertEqual(asset.status_code, 200)
                self.assertIn("immutable", asset.headers["Cache-Control"])
            self.assertEqual(client.get(f"/assets/{'0' * 24}/chat.js").status_code, 410)
            for path, payload in (("/api/runs", {"requirement": "test"}), ("/api/chat/stream", {"message": "test"})):
                rejected = client.post(path, headers={"X-DHub-Asset-Build": "old"}, json=payload)
                self.assertEqual(rejected.status_code, 409)
                self.assertEqual(rejected.headers["X-DHub-Error-Code"], "ASSET_BUILD_MISMATCH")
            self.assertFalse(client.get("/api/runs").json()["runs"])
        with TemporaryDirectory() as directory:
            js = Path(directory) / "a.js"
            js.write_text("const version = 1;", encoding="utf-8")
            first = AssetBuild(js.parent)
            js.write_text("const version = 2;", encoding="utf-8")
            second = AssetBuild(js.parent)
            self.assertNotEqual(first.id, second.id)
            self.assertEqual(first.asset("a.js", build=first.id).body, b"const version = 1;")

    def test_persistent_terminal_write_failure_stops_the_stream_and_reconciles_when_writable(self):
        with TestClient(create_app(Settings(db_path=self.db))) as client:
            store = client.app.state.store
            with patch.object(store, "finish_run", side_effect=sqlite3.OperationalError("private store detail")), \
                    patch("dhub.analyzer.analyze", return_value=("succeeded", {"summary": "Unsaved report"}, None)):
                run_id = client.post("/api/runs", json={"requirement": "Fixture"}).json()["run_id"]
                path = f"/api/runs/{run_id}"
                events = list(records(client.get(path + "/stream")))
                self.assertEqual([item["type"] for item in events], ["run.started", "stream.error"])
                self.assertEqual(events[-1]["error_code"], "STORE_ERROR")
                self.assertNotIn("seq", events[-1])
                self.assertNotIn("private store detail", json.dumps(events))
                rejected = client.get(path)
                self.assertEqual(rejected.status_code, 503)
                self.assertEqual(rejected.headers["X-DHub-Error-Category"], "storage")
            terminal, = list(records(client.get(path + "/stream?after_seq=1")))
            self.assertEqual((terminal["type"], terminal["status"], terminal["error_code"]), ("run.finished", "failed", "STORE_ERROR"))
            self.assertEqual(client.get(path).json()["status"], "failed")

    def test_both_streams_send_bytes_during_idle_and_report_reuses_id_after_disconnect(self):
        release = Event()

        def held_chat(*args):
            release.wait(8)
            return "Finished after disconnect"

        settings = Settings(db_path=self.db, stream_heartbeat_seconds=0.07, queue_wait_seconds=5)
        with patch("dhub.analyzer.answer_chat", side_effect=held_chat), live_http(create_app(settings)) as url, \
                httpx.Client(base_url=url, trust_env=False, timeout=httpx.Timeout(8, read=0.6)) as client:
            try:
                with client.stream("POST", "/api/chat/stream", json={"message": "Hold worker"}) as chat:
                    events = records(chat)
                    self.assertEqual(next(events)["status"], "queued")
                    self.assertEqual(next(events)["status"], "running")
                    first, second = next(events), next(events)
                    self.assertEqual([first["type"], second["type"]], ["heartbeat", "heartbeat"])
                    self.assertNotEqual(first["at"], second["at"])
                    self.assertEqual(first["request_id"], chat.headers["X-DHub-Request-ID"])
                    self.assertEqual(chat.headers["X-Accel-Buffering"], "no")
                    self.assertIn("no-transform", chat.headers["Cache-Control"])
                accepted = client.post("/api/runs", json={"requirement": DEMO_REQUIREMENT}).json()
                run_id = accepted["run_id"]
                path = f"/api/runs/{run_id}"
                self.assertEqual(client.get(path).json()["status"], "queued")
                with client.stream("GET", path + "/stream") as stream:
                    events = records(stream)
                    first, second = next(events), next(events)
                    self.assertEqual([first["type"], second["type"]], ["heartbeat", "heartbeat"])
                    self.assertNotEqual(first["at"], second["at"])
                    self.assertEqual(first["run_id"], run_id)
                    self.assertNotIn("seq", first)
                    self.assertEqual(client.get(path + "/events").json(), {"events": [], "next_after_seq": 0})
                    release.set()
                    begin = next(event for event in events if event["type"] != "heartbeat")
                self.assertEqual((begin["seq"], begin["type"]), (1, "run.started"))
                self.assertGreater(begin["queue_wait_ms"], 0)
                remaining = list(records(client.get(path + "/stream?after_seq=1", timeout=8)))
                business = [event for event in remaining if event["type"] != "heartbeat"]
                self.assertEqual([event["seq"] for event in business], list(range(2, business[-1]["seq"] + 1)))
                self.assertEqual(business[-1]["type"], "run.finished")
                self.assertTrue(any(event["type"] == "run.finalizing" for event in business))
                self.assertEqual(client.get(path).json()["status"], "succeeded")
                self.assertEqual(len(client.get("/api/runs").json()["runs"]), 1)
            finally:
                release.set()

    def test_queue_rejects_overflow_expires_waiters_and_cancels_only_disconnected_queued_chat(self):
        release = Event()
        started = Event()

        def held_chat(_settings, messages, _emit):
            started.set()
            release.wait(8)
            return f"Finished {messages[-1]['content']}"

        config = Settings(db_path=self.db, queue_max_pending=2, queue_wait_seconds=0.8, stream_heartbeat_seconds=0.1)
        with patch("dhub.analyzer.answer_chat", side_effect=held_chat) as answer, \
                live_http(create_app(config)) as url, ThreadPoolExecutor() as clients, \
                httpx.Client(base_url=url, trust_env=False, timeout=8) as client:
            try:
                working = clients.submit(client.post, "/api/chat", json={"message": "Current"})
                self.assertTrue(started.wait(5))
                with client.stream("POST", "/api/chat/stream", json={"message": "Abandoned before running"}) as closed:
                    self.assertEqual(next(records(closed))["status"], "queued")
                report = client.post("/api/runs", json={"requirement": DEMO_REQUIREMENT})
                self.assertEqual(report.status_code, 202)
                with client.stream("POST", "/api/chat/stream", json={"message": "Expires before running"}) as chat:
                    queued = records(chat)
                    self.assertEqual(next(queued)["status"], "queued")
                    overflow = client.post("/api/runs", json={"requirement": "This must not create a run"})
                    self.assertEqual((overflow.status_code, overflow.headers["X-DHub-Error-Code"]), (503, "QUEUE_FULL"))
                    result = next(event for event in queued if event["type"] == "chat.error")
                    self.assertEqual((result["error_code"], result["category"]), ("QUEUE_TIMEOUT", "queue"))
                    self.assertNotIn("elapsed_ms", result)
                run_id = report.json()["run_id"]
                events = list(records(client.get(f"/api/runs/{run_id}/stream")))
                terminal, = [event for event in events if event["type"] != "heartbeat"]
                self.assertEqual((terminal["type"], terminal["error_code"], terminal["elapsed_ms"]), ("run.finished", "QUEUE_TIMEOUT", 0))
                snapshot = client.get(f"/api/runs/{run_id}").json()
                self.assertEqual(snapshot["status"], "failed")
                self.assertIsNone(snapshot["started_at"])
                self.assertGreaterEqual(snapshot["queue_wait_ms"], 600)
                self.assertEqual(len(client.get("/api/runs").json()["runs"]), 1)
            finally:
                release.set()
            self.assertEqual(working.result(4).json()["reply"], "Finished Current")
        self.assertEqual(answer.call_count, 1)

    def test_client_idle_cut_can_resume_from_the_same_run(self):
        gate = Event()
        entered = Event()

        def quiet_report(_settings, requirement, emit, _snapshot, *, locale):
            entered.set()
            gate.wait(5)
            return "succeeded", {"summary": "Resumed result"}, None

        cfg = Settings(db_path=self.db, stream_heartbeat_seconds=1)
        with patch("dhub.analyzer.analyze", side_effect=quiet_report), live_http(create_app(cfg)) as url, \
                httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
            try:
                run_id = client.post("/api/runs", json={"requirement": "Silent model"}).json()["run_id"]
                self.assertTrue(entered.wait(3))
                path = f"/api/runs/{run_id}/stream"
                with client.stream("GET", path, timeout=httpx.Timeout(5, read=0.25)) as stream:
                    before_cut = records(stream)
                    started = next(before_cut)
                    self.assertEqual(started["type"], "run.started")
                    with self.assertRaises(httpx.ReadTimeout):
                        next(before_cut)
                gate.set()
                events = list(records(client.get(path, params={"after_seq": started["seq"]})))
                self.assertEqual([(event["type"], event["seq"]) for event in events], [("run.finished", 2)])
                self.assertEqual(client.get(f"/api/runs/{run_id}").json()["report"]["summary"], "Resumed result")
            finally:
                gate.set()
