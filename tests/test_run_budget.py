import json
import time
import unittest
from dataclasses import replace
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from dhub.agents.runtime import INVESTIGATION_CUTOFF, SHARED_LOOKUP_TOOLS, TOOL_LIMIT, AgentRuntime, RunBudget
from dhub.analyzer import analyze
from dhub.config import LLMConfig, Settings
from dhub.llm import LLMError
from dhub.llm.local_responses import LocalResponses
from dhub.llm.openai_chat import OpenAIChat
from dhub.llm.types import ChatResult
from dhub.reports.demo import DEMO_REQUIREMENT
from dhub.sources.manager import Sources
from tests.gateway_fixture import HANDOFF, ChatGateway, tool_request


ONLINE = LLMConfig(provider="openai_chat")
REQUIREMENT = "Change the Frequency Cap from 3 to 2."
REPORT = {"report": {"requirement_summary": REQUIREMENT, "summary": "Review the Frequency Cap change."}}


def text_result(data, usage=None):
    return ChatResult({"role": "assistant", "content": json.dumps(data, ensure_ascii=False)}, usage or {})


def request_tool(call_id, name, **arguments):
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}


def use_tools(*calls):
    return ChatResult({"role": "assistant", "content": None, "tool_calls": list(calls)}, {})


def translations(fields):
    return {"translations": dict.fromkeys(fields, "核对说明")}


class Clock:
    def __init__(self):
        self.start = time.monotonic()
        self.elapsed = 0

    def __call__(self):
        return self.start + self.elapsed


class RunBudgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = Sources()
        cls.snapshot = cls.sources.snapshot()

    def run_with_clock(self, handler, *, locale="en", prepare_seconds=0, on_event=None, llm=ONLINE):
        clock = Clock()
        calls, events, snapshots = [], [], []
        settings = Settings(run_timeout=120, report_reserved_seconds=20, localization_reserved_seconds=15, llm=llm)

        def prepare(settings, deadline):
            self.assertAlmostEqual(deadline - clock.start, 85 if locale == "zh-CN" else 100)
            clock.elapsed += prepare_seconds
            return self.sources, self.snapshot

        def chat(messages, tools, *, timeout):
            marker = "[Runtime Budget"
            self.assertEqual(sum(message.get("content", "").count(marker) for message in messages if message.get("content")), 1)
            budget = messages[0]["content"].split(marker)[-1].splitlines()
            phase = next(line.split(": ")[1] for line in budget if line.startswith("Phase: "))
            calls.append((phase, clock.elapsed, timeout, budget, messages, tools))
            return handler(phase, clock, messages, tools)

        def emit(event):
            events.append(event)
            if on_event:
                on_event(event, clock)

        with patch("dhub.agents.budget.monotonic", clock), patch("dhub.analyzer._prepare_sources", prepare), \
                patch("dhub.agents.runtime.create_client", return_value=SimpleNamespace(chat=chat)):
            original = "把频控限制从 3 改为 2。" if locale == "zh-CN" else REQUIREMENT
            result = analyze(settings, original, emit, snapshots.append, locale=locale)
        return result, calls, events, snapshots

    def test_configured_reserves_and_precedence(self):
        with TemporaryDirectory() as directory:
            config_path = Path(directory) / "site.yaml"
            config_path.write_text(
                "run_timeout: 900\nreport_reserved_seconds: 55\nlocalization_reserved_seconds: 30\nllm:\n  timeout: 47\n",
                encoding="utf-8",
            )
            env = {"DHUB_CONFIG_FILE": str(config_path)}
            with patch("dhub.config.settings.os", SimpleNamespace(environ=env)), patch("dhub.config.settings.load_dotenv"):
                self.assertEqual(Settings.from_env().run_timeout, 900)
                self.assertEqual(Settings.from_env().llm.timeout, 47)
                env.update(DHUB_RUN_TIMEOUT="600", DHUB_REPORT_RESERVED_SECONDS="65",
                           DHUB_LOCALIZATION_RESERVED_SECONDS="45", LLM_TIMEOUT="52", DHUB_LLM_TIMEOUT="59")
                settings = Settings.from_env()
                self.assertEqual((settings.run_timeout, settings.report_reserved_seconds,
                                  settings.localization_reserved_seconds, settings.llm.timeout), (600, 65, 45, 59))
                for name, value in [("DHUB_RUN_TIMEOUT", "-1"), ("DHUB_RUN_TIMEOUT", "3601"),
                                    ("DHUB_REPORT_RESERVED_SECONDS", "nan"), ("DHUB_LOCALIZATION_RESERVED_SECONDS", "inf"),
                                    ("DHUB_LLM_TIMEOUT", "0")]:
                    with self.subTest(name=name, value=value), patch.dict(env, {name: value}), \
                            self.assertRaisesRegex(ValueError, name.removeprefix("DHUB_") if "LLM" in name else name):
                        Settings.from_env()
        with patch("dhub.agents.budget.monotonic", return_value=100):
            settings = Settings(llm=ONLINE)
            chinese = RunBudget.start(settings, "zh-CN")
            english = RunBudget.start(settings, "en")
            self.assertEqual([chinese.phase_deadline(phase) for phase in
                              ("preparation", "normalization", "investigation", "report", "localization")],
                             [600, 600, 600, 660, 700])
            self.assertEqual((english.phase_deadline("investigation"), english.phase_deadline("report")), (640, 700))
        short = Settings(run_timeout=75, llm=ONLINE)
        self.assertEqual(short.report_reserves("en"), (60, 0))
        self.assertEqual(short.report_reserves(None), (0, 0))
        self.assertEqual(Settings(run_timeout=1).report_reserves("zh-CN"), (0, 0))
        with self.assertRaisesRegex(ValueError, "must total less than DHUB_RUN_TIMEOUT"):
            short.report_reserves("zh-CN")

    def test_fast_bilingual_assessment_separates_investigation_and_report(self):
        def model(phase, clock, messages, tools):
            if phase == "normalization":
                clock.elapsed += 7
                self.assertIsNone(tools)
                return text_result({"normalized_requirement": REQUIREMENT})
            if phase == "localization":
                self.assertIsNone(tools)
                return text_result({"translations": {"requirement_summary": "核对说明"}, "note": "ignored"})
            clock.elapsed += 3
            if phase == "investigation":
                self.assertIn("# Impact investigation handoff", messages[0]["content"])
                self.assertNotIn("Report JSON Schema", messages[0]["content"])
                self.assertNotIn("canonical English report", messages[0]["content"])
                return text_result({"open_questions": []}, {"prompt_tokens": 10, "completion_tokens": 5})
            self.assertEqual(phase, "report")
            self.assertEqual(len(messages), 2)
            self.assertIsNone(tools)
            self.assertIn("Report JSON Schema", messages[0]["content"])
            return text_result(REPORT, {"prompt_tokens": 10, "completion_tokens": 5})

        (en_status, english, _), en_calls, _, _ = self.run_with_clock(model, prepare_seconds=13)
        (zh_status, chinese, _), zh_calls, trace, _ = self.run_with_clock(model, prepare_seconds=13, locale="zh-CN")
        self.assertEqual([call[:2] for call in en_calls], [("investigation", 13), ("report", 16)])
        self.assertEqual([call[:2] for call in zh_calls], [
            ("normalization", 13), ("investigation", 20), ("report", 23), ("localization", 26),
        ])
        self.assertIn("Remaining phase time: 72.000s", zh_calls[0][3])
        self.assertIn("Remaining phase time: 65.000s", zh_calls[1][3])
        self.assertIn("Reserved Chinese localization time: 0s", en_calls[0][3])
        self.assertEqual((en_status, zh_status, chinese["report_status"]), ("succeeded", "succeeded", "completed"))
        self.assertEqual((english["localization_status"], chinese["localization_status"]), ("not_applicable", "complete"))
        self.assertEqual(chinese["requirement_summary"], "核对说明")
        self.assertEqual(chinese["summary"], english["summary"])
        self.assertEqual((chinese["impact_items"], chinese["evidence"]), ([], []))
        self.assertEqual(chinese["canonical_assessment"], english["canonical_assessment"])
        model_events = [event for event in trace if event["type"] == "llm.finished"]
        self.assertIsNone(model_events[0]["output_summary"]["usage"])
        self.assertEqual(model_events[1]["output_summary"]["usage"], {"input": 10, "output": 5})
        self.assertEqual(model_events[1]["elapsed_ms"], 3000)

    def test_soft_cutoff_stops_remaining_batch_and_hands_over_plan_and_evidence(self):
        tasks = [dict(id=f"T{i}", agent=agent, question="Check the Frequency Cap rule", status="pending")
                 for i, agent in enumerate(("domain", "code", "code"), 1)]
        plan = {"goal": "Review the shared cap", "reason": "Check the original rule and callers", "tasks": tasks}

        def model(phase, clock, messages, tools):
            prompt = messages[0]["content"]
            if phase == "normalization":
                clock.elapsed += 3
                return text_result({"normalized_requirement": REQUIREMENT})
            if phase == "report":
                data = json.loads(messages[1]["content"])
                self.assertIsNone(tools)
                self.assertEqual([row["evidence_id"] for row in data["evidence_index"]], ["E1", "E2"])
                self.assertEqual([(row["finding_id"], row["evidence_ids"]) for row in data["domain_findings"]], [("F1", ["E1"])])
                self.assertEqual([(row["finding_id"], row["evidence_ids"]) for row in data["code_findings"]], [("F2", ["E2"])])
                self.assertTrue(all("excerpt" not in row for row in data["evidence_index"]))
                self.assertTrue(all(task["status"] == "blocked" for task in data["plan"]["tasks"]))
                self.assertIn(INVESTIGATION_CUTOFF, data["limitations"])
                return text_result({"report": {
                    **REPORT["report"], "current_support": {"status": "change_required", "evidence_ids": ["E1", "E2", "E99"]},
                }})
            if phase == "localization":
                return text_result(translations(json.loads(messages[1]["content"])["explanations"]))
            if "# Domain knowledge investigation" in prompt:
                clock.elapsed += 10
                if messages[-1]["role"] != "tool":
                    return use_tools(request_tool("d", "read_document", page_id="DEMO-FD2", version=1))
                return text_result({"evidence_ids": ["E1"]})
            if "# Code investigation" in prompt:
                if messages[-1]["role"] != "tool":
                    clock.elapsed += 10
                    return use_tools(request_tool("c", "read_file", repo_id="fixture-decision", path="decision/frequency.py"))
                clock.elapsed = 77
                return text_result({"evidence_ids": ["E2"]})
            return use_tools(
                request_tool("plan", "update_plan", **plan),
                *[request_tool(task["id"], "investigate_" + task["agent"], question=task["question"], task_id=task["id"])
                  for task in tasks],
                request_tool("late-plan", "update_plan", **{**plan, "goal": "This goal must not appear"}),
            )

        (status, report, _), calls, events, _ = self.run_with_clock(model, locale="zh-CN", prepare_seconds=7)
        self.assertEqual([call[0] for call in calls], ["normalization", *["investigation"] * 5, "report", "localization"])
        self.assertEqual((status, report["investigation_status"], report["report_status"], report["localization_status"]),
                         ("partial", "partial", "completed", "complete"))
        self.assertEqual(report["current_support"]["evidence_ids"], ["E1", "E2"])
        self.assertIn("Remaining delegations: 50", calls[1][3])
        self.assertIn("Remaining investigator source tool calls: 7", calls[3][3])
        self.assertIn("Remaining global source tool calls: 48", calls[5][3])
        self.assertNotIn("This goal must not appear", json.dumps(events))
        agent_calls = [event for event in events if event["type"] == "llm.finished" and event.get("task_id")]
        self.assertEqual([event["task_id"] for event in agent_calls], ["T1", "T1", "T2", "T2"])

    def test_slow_investigator_tool_cannot_add_late_evidence_or_trace(self):
        sources = Sources()
        started, release, finished = Event(), Event(), Event()
        read_file = sources.code.read_file

        @wraps(read_file)
        def slow_read(**arguments):
            if arguments["path"] == "decision/inbound.py":
                started.set()
                release.wait(5)
                try:
                    return read_file(**arguments)
                finally:
                    finished.set()
            return read_file(**arguments)

        def chat(messages, tools, *, timeout):
            prompt = messages[0]["content"]
            if "\nPhase: report\n" in prompt:
                self.assertIsNone(tools)
                data = json.loads(messages[1]["content"])
                self.assertEqual([entry["path"] for entry in data["evidence_index"]], ["decision/frequency.py"])
                self.assertEqual(data["code_findings"][0]["tool_errors"][0]["error"], "phase_timeout")
                return text_result(REPORT)
            if "# Code investigation" in prompt:
                return use_tools(*[request_tool(path, "read_file", repo_id="fixture-decision", path=path) for path in
                                   ("decision/frequency.py", "decision/inbound.py")])
            return use_tools(request_tool("code", "investigate_code", question="Find the shared Frequency Cap logic"))

        settings = Settings(run_timeout=2, report_reserved_seconds=0.65, llm=ONLINE)
        events = []
        try:
            with patch.object(sources.code, "read_file", slow_read), \
                    patch("dhub.analyzer._prepare_sources", return_value=(sources, sources.snapshot())), \
                    patch("dhub.agents.runtime.create_client", return_value=SimpleNamespace(chat=chat)):
                status, report, _ = analyze(settings, REQUIREMENT, events.append, lambda _: None)
                self.assertEqual((status, report["report_status"]), ("partial", "completed"))
                self.assertTrue(started.is_set())
                before = json.dumps([report, events])
                release.set()
                self.assertTrue(finished.wait(2))
                self.assertEqual(json.dumps([report, events]), before)
                self.assertEqual([entry["evidence_id"] for entry in report["evidence"]], ["E1"])
        finally:
            release.set()

    def test_english_repair_uses_only_english_time(self):
        def model(phase, clock, messages, tools):
            if phase == "normalization":
                clock.elapsed += 10
                return text_result({"normalized_requirement": REQUIREMENT})
            self.assertEqual(phase, "report")
            self.assertIsNone(tools)
            if clock.elapsed == 80:
                clock.elapsed = 101
                return text_result({"report": {"summary": "Missing the requirement summary"}})
            self.assertIn("Correct the previous invalid report", messages[0]["content"])
            clock.elapsed = 106
            return text_result(REPORT)

        (status, report, _), calls, events, _ = self.run_with_clock(model, locale="zh-CN", prepare_seconds=70)
        self.assertEqual([call[0] for call in calls], ["normalization", "report", "report"])
        self.assertAlmostEqual(calls[-1][2], 3)
        self.assertEqual((status, report["report_status"], report["localization_status"]), ("failed", "failed", "not_applicable"))
        self.assertNotIn("canonical_assessment", report)
        self.assertEqual(report["report_issue"]["error_code"], "phase_timeout")
        self.assertTrue(any(event.get("error_code") == "invalid_schema" for event in events))

    def test_repair_failure_returns_evidence_only_with_no_localization_call(self):
        def model(phase, clock, messages, tools):
            prompt = messages[0]["content"]
            if phase == "normalization":
                return text_result({"normalized_requirement": REQUIREMENT})
            if "# Domain knowledge investigation" in prompt:
                if messages[-1]["role"] != "tool":
                    return use_tools(request_tool("original", "read_document", page_id="DEMO-FD2", version=1))
                return text_result({"evidence_ids": ["E1"]})
            if phase == "investigation" and messages[-1]["role"] != "tool":
                return use_tools(request_tool("domain", "investigate_domain", question="Find the Frequency Cap rule"))
            return ChatResult({"role": "assistant", "content": "malformed"}, {})

        (status, report, _), calls, _, _ = self.run_with_clock(model, locale="zh-CN")
        self.assertEqual((status, report["report_status"], report["localization_status"]),
                         ("partial", "evidence_only", "not_applicable"))
        self.assertEqual([entry["evidence_id"] for entry in report["evidence"]], ["E1"])
        self.assertNotIn("canonical_assessment", report)
        self.assertEqual([call[0] for call in calls].count("report"), 2)
        self.assertEqual(report["investigation_findings"][0]["evidence_ids"], ["E1"])
        self.assertNotIn("localization", [call[0] for call in calls])

    def test_report_length_stop_after_schema_repair_uses_one_compact_retry(self):
        def model(phase, clock, messages, tools):
            prompt = messages[0]["content"]
            if phase == "normalization":
                clock.elapsed += 10
                return text_result({"normalized_requirement": REQUIREMENT})
            if phase == "localization":
                self.assertIsNone(tools)
                return text_result(translations(json.loads(messages[1]["content"])["explanations"]))
            self.assertEqual(phase, "report")
            self.assertIsNone(tools)
            if "Compact assessment after a length stop" in prompt:
                self.assertIn("seven-domain coverage", prompt)
                self.assertIn("conflicts, Not checked scopes, and unresolved gaps", prompt)
                self.assertNotIn("partial invalid text", str(messages))
                clock.elapsed += 8
                return text_result(REPORT)
            if "Correct the previous invalid report" in prompt:
                clock.elapsed += 6
                return ChatResult({"role": "assistant", "content": "partial invalid text"},
                                  {"completion_tokens": 6000}, truncated=True, finish_reason="length")
            clock.elapsed += 3
            return text_result({"report": {"summary": "Missing the requirement summary"}})

        (_, report, _), calls, events, _ = self.run_with_clock(
            model, locale="zh-CN", prepare_seconds=70, llm=replace(ONLINE, max_tokens=6000),
        )
        self.assertEqual([row[0] for row in calls], ["normalization", "report", "report", "report", "localization"])
        report_calls = [row for row in calls if row[0] == "report"]
        self.assertLess(len(report_calls[-1][4][0]["content"]), len(report_calls[0][4][0]["content"]))
        self.assertTrue(all(row[1] + row[2] <= 105 for row in report_calls))
        self.assertEqual((calls[-1][1], report["localization_status"]), (97, "complete"))
        report_events = [event for event in events if event["type"] == "llm.finished" and event["phase"] == "report"]
        self.assertEqual([event["input_summary"]["operation"] for event in report_events],
                         ["finalize assessment", "schema repair", "compact assessment"])
        self.assertEqual([event["elapsed_ms"] for event in report_events], [3000, 6000, 8000])
        self.assertEqual(report_events[1]["error_code"], "output_token_limit")
        self.assertNotIn("partial invalid text", json.dumps([events, report]))

    def test_investigation_and_report_length_stops_preserve_plan_findings_and_evidence(self):
        for low_time in (False, True):
            with self.subTest(low_time=low_time):
                task = {"id": "T1", "agent": "domain", "question": "Find the current cap", "status": "in_progress"}
                plan = {"goal": "Find the cap", "reason": "Check the current rule.", "tasks": [task]}

                def model(phase, clock, messages, tools):
                    prompt = messages[0]["content"]
                    if phase == "normalization":
                        return text_result({"normalized_requirement": REQUIREMENT})
                    if phase == "report" or (phase == "investigation" and messages[-1]["role"] == "tool"
                                              and "# Impact investigation handoff" in prompt):
                        if phase == "report" and low_time:
                            clock.elapsed = 101
                        return ChatResult({"role": "assistant", "content": "partial model text"},
                                          {"output_tokens": 6000}, truncated=True, incomplete_reason="max_output_tokens")
                    if "# Domain knowledge investigation" in prompt:
                        if messages[-1]["role"] != "tool":
                            if low_time:
                                clock.elapsed = 40
                            return use_tools(request_tool("source", "read_document", page_id="DEMO-FD2", version=1))
                        if low_time:
                            clock.elapsed = 68
                        return text_result({"rules": [{"conclusion": "A cap applies to eligible campaigns.", "evidence_ids": ["E1"]}]})
                    return use_tools(request_tool("plan", "update_plan", **plan), request_tool(
                        "delegate", "investigate_domain", task_id="T1", question=task["question"],
                    ))

                (status, report, _), calls, events, _ = self.run_with_clock(
                    model, locale="zh-CN", llm=replace(ONLINE, max_tokens=6000),
                )
                self.assertEqual((status, report["report_status"], report["localization_status"]),
                                 ("partial", "evidence_only", "not_applicable"))
                self.assertEqual(report["report_issue"]["error_code"], "output_token_limit")
                self.assertEqual(report["investigation_plan"]["tasks"][0]["status"], "blocked")
                finding, = report["investigation_findings"]
                self.assertEqual((finding["finding_id"], finding["task_id"], finding["evidence_ids"]), ("F1", "T1", ["E1"]))
                self.assertTrue(report["evidence"][0]["excerpt"])
                self.assertEqual([row[0] for row in calls].count("report"), 1 if low_time else 2)
                self.assertNotIn("localization", [row[0] for row in calls])
                self.assertTrue(any(event.get("phase") == "investigation" and event.get("error_code") == "output_token_limit"
                                    for event in events))
                self.assertNotIn("partial model text", json.dumps([events, report]))

    def test_report_context_error_is_not_retried_as_an_output_failure(self):
        def model(phase, _clock, _messages, _tools):
            if phase == "investigation":
                return text_result({"open_questions": []})
            raise LLMError("The request exceeded the model context window.", code="context_limit")

        (_, report, _), calls, _, _ = self.run_with_clock(model)
        self.assertEqual([row[0] for row in calls], ["investigation", "report"])
        self.assertEqual(report["report_issue"]["error_code"], "context_limit")

    def test_localization_errors_keep_the_english_assessment(self):
        for code in ("call_timeout", "invalid_json", "localization_unavailable", "invalid_schema",
                     "illegal_tool_calls", "token_limit", "global_timeout"):
            with self.subTest(code=code):
                def model(phase, clock, messages, tools):
                    if phase == "normalization":
                        return text_result({"normalized_requirement": REQUIREMENT})
                    if phase == "investigation":
                        return text_result({"open_questions": []})
                    if phase == "report":
                        return text_result(REPORT)
                    self.assertIsNone(tools)
                    fields = json.loads(messages[1]["content"])["explanations"]
                    if code == "call_timeout":
                        raise LLMError("The model request timed out.", code=code)
                    if code == "invalid_json":
                        return ChatResult({"role": "assistant", "content": "invalid JSON raw-private-body"}, {})
                    if code == "illegal_tool_calls":
                        return use_tools(request_tool("never", "read_document", page_id="private"))
                    if code == "token_limit":
                        return ChatResult({"role": "assistant", "content": None}, {"output_tokens": 4}, truncated=True)
                    if code == "localization_unavailable":
                        return text_result({"translations": {"summary": "  ", "raw-private-path": "不要记录"}})
                    if code == "invalid_schema":
                        return text_result({"translations": ["Expected field mapping"]})
                    return text_result(translations(fields))

                def expire_before_localization(event, clock):
                    if code == "global_timeout" and event["type"] == "agent.started" and event["stage"] == "Write Chinese report":
                        clock.elapsed = 121

                (status, report, _), calls, events, _ = self.run_with_clock(
                    model, locale="zh-CN", on_event=expire_before_localization,
                )
                self.assertEqual((status, report["report_status"], report["localization_status"], report["explanation_locale"]),
                                 ("partial", "completed", "failed", "en"))
                self.assertEqual(report["canonical_assessment"]["summary"], REPORT["report"]["summary"])
                self.assertEqual(report["localization_issue"]["error_code"], code)
                self.assertNotIn("raw-private-", json.dumps(events))
                if code == "global_timeout":
                    self.assertNotIn("localization", [call[0] for call in calls])

    def test_preparation_cannot_publish_a_late_snapshot_or_call_models(self):
        for seconds, code in [(86, "phase_timeout"), (121, "global_timeout")]:
            with self.subTest(seconds=seconds):
                (status, report, _), calls, events, snapshots = self.run_with_clock(
                    lambda *_: self.fail("Late preparation started a model"), locale="zh-CN", prepare_seconds=seconds,
                )
                self.assertEqual((status, report["investigation_status"], report["report_status"]), ("failed", "not_started", "failed"))
                self.assertEqual((calls, snapshots, report["evidence"]), ([], [], []))
                issue, = events
                self.assertEqual((issue["phase"], issue["error_code"]), ("preparation", code))

    def test_reused_windows_keep_the_original_evidence_and_link_each_task(self):
        settings = Settings(code_read_max_chars=90)
        events = []
        sources = Sources(code_read_max_chars=90)
        runtime = AgentRuntime(settings, sources, sources.snapshot(), events.append, budget=RunBudget.start(settings))
        doc_tools, code_tools = sources.domain.toolset(), sources.code.toolset()
        document = {"page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18", "limit": 40}
        code = {"repo_id": "fixture-decision", "path": "decision/frequency.py"}
        with runtime.agent_span("domain", "Read rule", "main", {"task_id": "T1"}) as span:
            first = runtime.call_tool("domain", span, doc_tools, "read_document", document)
        with runtime.agent_span("domain", "Check same rule", "main", {"task_id": "T2"}) as span:
            before = len(runtime.source_span_ids)
            again = runtime.call_tool("domain", span, doc_tools, "read_document", {
                **document, "section": None, "section_id": first["section_id"], "version": 1,
            })
            later = runtime.call_tool("domain", span, doc_tools, "read_document", {**document, "offset": first["next_offset"]})
            self.assertEqual(runtime.evidence_ids_since(before), ["E1", "E2"])
        self.assertEqual((runtime.task_evidence("T1"), runtime.task_evidence("T2")), (["E1"], ["E1", "E2"]))
        self.assertEqual((again["evidence_ids"], later["evidence_ids"], runtime.evidence["E1"]["task_id"]), (["E1"], ["E2"], "T1"))
        self.assertIn("continuation offsets", again["hint"])
        self.assertEqual(runtime.call_tool("code", "main", code_tools, "read_file", {**code, "max_chars": 91})["error"], "invalid_read_size")
        original = runtime.call_tool("code", "main", code_tools, "read_file", code)
        reused = runtime.call_tool("code", "main", code_tools, "read_file", {**code, "max_chars": 90})
        self.assertEqual(original["evidence_ids"], reused["evidence_ids"])
        self.assertEqual(runtime.tool_count, 4)
        cache_hits = [event for event in events if event.get("output_summary", {}).get("cache_hit")]
        self.assertEqual([event["tool_name"] for event in cache_hits], ["read_document", "read_file"])
        self.assertEqual(len(runtime.evidence), 3)

    def test_provider_token_truncation_and_gateway_diagnostics(self):
        messages = [{"role": "system", "content": "private prompt"}, {"role": "user", "content": "private source text"}]
        chat = OpenAIChat(LLMConfig(base_url="http://localhost/v1", api_key="test-secret"), transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"choices": [{"finish_reason": "length"}], "usage": {"completion_tokens": 12}}),
        ))
        responses = LocalResponses(LLMConfig(), transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                                                "usage": {"output_tokens": 12}}),
        ))
        for provider in (chat, responses):
            result = provider.chat(messages, timeout=1)
            self.assertTrue(result.truncated)
            self.assertEqual(list(result.usage.values()), [12])
        rejected = OpenAIChat(chat.config, transport=httpx.MockTransport(
            lambda _: httpx.Response(429, json={"error": {"message": "private prompt · private source text · test-secret"}}),
        ))
        with self.assertRaisesRegex(LLMError, "HTTP 429") as error:
            rejected.chat(messages, timeout=1)
        self.assertEqual(error.exception.code, "gateway_http")
        for private in ("private prompt", "private source text", "test-secret"):
            self.assertNotIn(private, str(error.exception))


class AgentBudgetTest(unittest.TestCase):
    def test_deadline_defaults_to_ten_minutes_and_accepts_the_configured_limit(self):
        with patch("dhub.agents.budget.monotonic", return_value=10):
            self.assertEqual(RunBudget.start(Settings()).deadline, 610)
            self.assertEqual(RunBudget.start(Settings(run_timeout=3600)).deadline, 3610)
            self.assertEqual(RunBudget.start(Settings(run_timeout=70)).deadline, 80)

    def test_fifty_source_tools_across_thirteen_delegations(self):
        delegations = 0
        refused = 0

        def chat(messages, tools, *, timeout):
            nonlocal delegations, refused
            prompt = messages[0]["content"]
            if "\nPhase: report\n" in prompt:
                return ChatResult(ChatGateway._json_message({"report": {
                    "requirement_summary": DEMO_REQUIREMENT, "summary": "Summarized evidence collected within budget.",
                }}), {})
            if "# Impact investigation handoff" in prompt:
                if not any(tool["function"]["name"] == "investigate_domain" for tool in tools or []):
                    self.assertEqual(refused, 2)
                    self.assertEqual({tool["function"]["name"] for tool in tools}, {"update_plan"} | SHARED_LOOKUP_TOOLS)
                    return ChatResult(ChatGateway._json_message(HANDOFF), {})
                delegations += 1
                calls = [tool_request("investigate_domain", {"question": "Check the document catalog"}, f"delegate-{delegations}")]
            elif messages[-1]["role"] == "tool":
                refused += sum(json.loads(message["content"]).get("error") == "budget_exhausted" for message in messages[3:])
                return ChatResult(ChatGateway._json_message({"coverage": ["Checked the catalog"]}), {})
            else:
                calls = [tool_request("list_documents", {"limit": 1}, f"read-{index}") for index in range(4)]
            return ChatResult({"role": "assistant", "content": None, "tool_calls": calls}, {})

        events = []
        settings = Settings(llm=LLMConfig(provider="openai_chat"))
        with patch("dhub.agents.runtime.create_client", return_value=SimpleNamespace(chat=chat)):
            status, report, _ = analyze(settings, DEMO_REQUIREMENT, events.append, lambda snapshot: None)
        self.assertEqual(status, "partial")
        self.assertEqual(delegations, 13)
        self.assertEqual(len([event for event in events if event["type"] == "tool.started"]), 50)
        self.assertIn(TOOL_LIMIT, report["open_questions"])

    def test_run_timeout_preserves_evidence_during_a_blocked_model_call(self):
        script = iter([
            {"role": "assistant", "content": None, "tool_calls": [
                tool_request("investigate_code", {"question": "Locate the Frequency Cap implementation"}),
            ]},
            {"role": "assistant", "content": None, "tool_calls": [
                tool_request("read_file", {"repo_id": "fixture-decision", "path": "decision/frequency.py"}),
            ]},
            ChatGateway._json_message({"coverage": ["Checked the code"], "evidence_ids": ["E1"]}),
        ])
        blocked, release = Event(), Event()

        def chat(messages, tools, *, timeout):
            if "\nPhase: report\n" in messages[0]["content"]:
                self.assertIsNone(tools)
                data = json.loads(messages[1]["content"])
                self.assertEqual([entry["evidence_id"] for entry in data["evidence_index"]], ["E1"])
                return ChatResult(ChatGateway._json_message({"report": {
                    "requirement_summary": "Change Frequency Cap",
                    "summary": "The shared code was located before the investigation timed out.",
                    "current_support": {"status": "change_required", "evidence_ids": ["E1"]},
                }}), {})
            response = next(script, None)
            if response is None:
                blocked.set()
                self.assertTrue(release.wait(5), "Analysis waited for a stalled gateway")
                response = {"role": "assistant", "content": "late response"}
            return ChatResult(response, {})

        settings = Settings(run_timeout=3, report_reserved_seconds=0.8, llm=LLMConfig(provider="openai_chat"))
        events = []
        try:
            with patch("dhub.agents.runtime.create_client", return_value=SimpleNamespace(chat=chat)):
                start = time.monotonic()
                status, report, _ = analyze(settings, DEMO_REQUIREMENT, events.append, lambda snapshot: None)
                self.assertLess(time.monotonic() - start, 5)
            self.assertTrue(blocked.is_set())
            self.assertEqual(status, "partial")
            self.assertEqual(report["report_status"], "completed")
            self.assertIn("The investigation reached its time limit.", report["open_questions"])
            evidence, = report["evidence"]
            self.assertEqual(evidence["path"], "decision/frequency.py")
            self.assertEqual(events[-1]["type"], "agent.finished")
        finally:
            release.set()
