import json
import os
import sqlite3
import subprocess
import time
import unittest
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from dhub.agents.runtime import SHARED_LOOKUP_TOOLS, TOOL_LIMIT, RunBudget
from dhub.analyzer import DEMO_REQUIREMENT, analyze
from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import ChatResult, LLMError, LocalResponses, OpenAIChat
from dhub.reports.checklist import CHECKLIST_SCHEMA_VERSION
from dhub.reports.demo import DEMO_REQUIREMENT_ZH
from dhub.reports.localization import LANGUAGE_POLICY, render_assessment
from dhub.sources.manager import Sources
from dhub.store import RunStore


PROMPT_DIR = Path(__file__).resolve().parent.parent / "dhub" / "prompts"
MAIN_TOOLS = {"investigate_code", "investigate_domain", "update_plan"} | SHARED_LOOKUP_TOOLS
HANDOFF = {"open_questions": []}
ANALYSIS_TASKS = [
    ("investigate_code", "Confirm the exemption branch in the shared Frequency Cap function."),
    ("investigate_domain", "Verify the exemption rule and channels for P5 Step 18."),
    ("investigate_code", "Check the Inbound caller of the shared function."),
    ("investigate_domain", "Verify the configuration scope of the exemption."),
]


class ChatGateway(HTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), ChatHandler)
        self.calls = []
        self.errors = []
        self.evidence_ids = {}
        self.assessment_inputs = []
        self.investigation_inputs = []

    def complete(self, path, authorization, payload):
        assert path == "/v1/chat/completions"
        assert authorization == "Bearer test-token"
        assert payload["model"] == "test-model"
        assert payload["stream"] is False
        assert payload["max_tokens"] == 1234

        messages = payload["messages"]
        user_data = json.loads(messages[1]["content"])
        tools = {tool["function"]["name"]: tool["function"] for tool in payload.get("tools", [])}
        prompt = messages[0]["content"]
        if "# Requirement normalization" in prompt:
            self.assert_system_prompt(messages, "main-normalize-requirement.md")
            assert user_data == {"requirement": DEMO_REQUIREMENT_ZH} and not tools
            self.calls.append("normalize")
            return self._json_message({"normalized_requirement": DEMO_REQUIREMENT})
        if "# Report presentation — frozen canonical assessment" in prompt:
            self.assert_system_prompt(messages, "main-report-localize.md")
            assert user_data.keys() == {"explanations"} and not tools
            return self.localize(user_data["explanations"])
        assert user_data["requirement"] == DEMO_REQUIREMENT or "task" in user_data
        if "# Impact assessment — canonical English report" in prompt:
            self.assert_system_prompt(messages, "main-report.md")
            assert user_data["snapshot"]["knowledge"]["status"] == "available"
            assert "\nPhase: report\n" in prompt and len(messages) == 2
            return self.analyze(messages, tools)
        if "# Impact investigation handoff" in prompt:
            self.assert_system_prompt(messages, "main-investigate.md")
            assert "\nPhase: investigation\n" in prompt and "Report JSON Schema" not in prompt
            assert "# Impact assessment — canonical English report" not in prompt
            if len(messages) == 2:
                assert "Remaining global source tool calls: 50" in prompt
                self.investigation_inputs.append(user_data)
            return self.analyze(messages, tools)
        if tools:
            assert payload["tool_choice"] == "auto"
            if "read_document" in tools:
                self.assert_system_prompt(messages, "domain.md")
                assert set(tools) == {"search_documents", "list_documents", "read_document", "get_document_metadata"} | SHARED_LOOKUP_TOOLS
                name = "read_document"
                arguments = (
                    {"page_id": "DEMO-SETTINGS", "version": "1", "section": "Frequency Cap"}
                    if user_data["task"]["question"] == ANALYSIS_TASKS[3][1] else
                    {"page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18"}
                )
            else:
                self.assert_system_prompt(messages, "code.md")
                assert set(tools) == {
                    "get_repository_metadata", "search_code", "list_files", "read_file",
                    "codegraph_explore", "codegraph_read_result",
                } | SHARED_LOOKUP_TOOLS
                name = "read_file"
                file_path = "decision/inbound.py" if user_data["task"]["question"] == ANALYSIS_TASKS[2][1] else "decision/frequency.py"
                arguments = {"repo_id": "fixture-decision", "path": file_path}
            prior_ids = {item for finding in user_data["domain_findings"] + user_data["code_findings"]
                         for item in finding["evidence_ids"]}
            assert prior_ids <= set(self.evidence_ids.values()) - {
                self.evidence_ids.get(arguments.get("page_id") or arguments.get("path")),
            }
            assert {row["evidence_id"] for row in user_data["evidence_index"]} == prior_ids
            assert all("excerpt" not in row for row in user_data["evidence_index"])
            assert user_data["task"]["question"]
            assert arguments.keys() <= tools[name]["parameters"]["properties"].keys()
            call_id = f"call-{name}"
            if messages[-1]["role"] != "tool":
                self.calls.append(f"request:{name}")
                return {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(arguments)},
                    }],
                }

            assistant_call = messages[-2]["tool_calls"][0]
            assert assistant_call["id"] == messages[-1]["tool_call_id"] == call_id
            assert json.loads(assistant_call["function"]["arguments"]) == arguments
            result = json.loads(messages[-1]["content"])
            assert not result.get("error"), result
            evidence_id, = result["evidence_ids"]
            self.evidence_ids[arguments.get("page_id") or arguments.get("path")] = evidence_id
            self.calls.append(f"result:{name}")
            return self._json_message({"coverage": ["Read the original source"], "evidence_ids": [evidence_id]})

        raise AssertionError("Unexpected investigator toolset")

    def analyze(self, messages, tools):
        reason = "Verified the current exemption"
        results = [json.loads(message["content"]) for message in messages if message["role"] == "tool"]
        prompt = messages[0]["content"]
        finalizing = "\nPhase: report\n" in prompt
        if finalizing:
            assert not tools and "checklist questions" in prompt
            data = json.loads(messages[1]["content"])
            assert not data["reviewed_evidence"] and all("excerpt" not in row for row in data["evidence_index"])
            available_ids = [row["evidence_id"] for row in data["evidence_index"]]
            first_span = data["investigation_span_ids"][0]
        else:
            available_ids = [row["evidence_id"] for result in results for row in result["evidence_index"]]
        assert available_ids == list(self.evidence_ids.values())
        if not finalizing and len(results) < len(ANALYSIS_TASKS):
            assert set(tools) == MAIN_TOOLS
            name, question = ANALYSIS_TASKS[len(results)]
            self.calls.append(name)
            return {
                "role": "assistant", "content": None, "tool_calls": [{
                    "id": f"dispatch-{len(results)}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps({"question": question})},
                }],
            }
        if not finalizing:
            self.calls.append("handoff")
            return self._json_message(HANDOFF)
        if "Correct the previous invalid report" not in prompt:
            self.assessment_inputs.append(data)
            self.calls.append("report:invalid")
            return self._json_message({"report": {
                "requirement_summary": "Frequency Cap change", "summary": "Investigation summary",
                "checklist_assessment": {"modules": [{"module_id": "M05", "checks": [{
                    "check_id": "M05-DEV-OUTBOUND", "role": "Dev", "question": "出站调用共享频控方法吗？",
                    "scope": "Outbound eligibility", "conclusion": reason,
                }]}]},
            }})

        self.calls.append("report")
        return self._json_message({
            "report": {
                "requirement_summary": "Outbound SMS frequency cap change",
                "summary": "Gateway-generated impact report",
                "current_support": {
                    "status": "change_required",
                    "evidence_ids": available_ids + ["E999"],
                },
                "impact_items": [{
                    "id": "process-1",
                    "kind": "process",
                    "target": "Frequency Cap",
                    "effect": "direct_change",
                    "status": "confirmed",
                    "reason": reason,
                    "evidence_ids": available_ids,
                }],
                "checklist_assessment": {
                    "modules": [
                        {"module_id": "M05", "coverage": {
                            "scope": ["Outbound eligibility"], "conclusion": "Read the exemption and its callers.",
                            "gaps": ["The deployed configuration is unavailable."],
                            "evidence_ids": [available_ids[0], "E999"],
                        }, "checks": [{
                            "check_id": "M05-BA-EXEMPTION", "role": "BA", "status": "impacted",
                            "question": "Does the cap affect Outbound Mandatory Campaigns when the override is on?",
                            "scope": "Outbound eligibility",
                            "conclusion": reason, "evidence_ids": available_ids + ["E999"],
                            "impact_item_ids": ["process-1", "missing"],
                        }, {
                            "check_id": "M05-DEV-DEPLOYMENT", "role": "Dev", "status": "unknown",
                            "question": "Which deployed override value applies to Outbound?", "scope": "Deployment settings",
                            "conclusion": "The deployment value remains unverified.",
                            "investigation_span_ids": [first_span, "not-a-span"],
                        }, {
                            "check_id": "M05-DEV-OUTBOUND", "role": "Dev", "status": "potential",
                            "question": "Does Outbound call the shared Frequency Cap function?",
                            "scope": "Outbound eligibility", "conclusion": reason, "evidence_ids": available_ids,
                        }]},
                        {"module_id": "M04", "checks": [{
                            "check_id": "M04-BA-ELIGIBILITY", "role": "BA", "status": "not_impacted",
                            "question": "Does the exemption apply to BOE simulation eligibility?", "scope": "BOE simulation",
                            "conclusion": "Unsupported exclusion", "evidence_ids": ["E999"],
                        }]},
                    ],
                },
            },
        })

    def localize(self, explanations):
        self.calls.append("localize")
        translations = {
            "Outbound SMS frequency cap change": "Outbound `SMS` 频控变更",
            "Gateway-generated impact report": "网关生成的影响报告",
            "Verified the current exemption": "核对了当前豁免规则",
            "Outbound eligibility": "出站资格判断",
            "Deployment settings": "部署环境设置",
            "The deployment value remains unverified.": "部署环境的实际取值仍未核实。",
            "Read the exemption and its callers.": "已核对豁免规则及其调用方。",
            "The deployed configuration is unavailable.": "未取得实际部署配置。",
            "BOE simulation": "BOE 模拟",
        }
        assert "summary" in explanations and "requirement_summary" in explanations
        assert "checklist_assessment.modules.4.coverage.gaps.0" in explanations
        assert not any(path.endswith((".question", ".status", ".check_id", ".role")) for path in explanations)
        return self._json_message({"translations": {key: translations[value] for key, value in explanations.items()}})

    @staticmethod
    def assert_system_prompt(messages, name):
        assert messages[0]["role"] == "system"
        files = ("common.md", "glossary.md")
        if name == "main-chat.md":
            files += ("boe-prod-context.md", "main-plan.md", "main-writing-common.md", "main-writing-chat.md")
        elif name == "main-investigate.md":
            files += ("boe-prod-context.md", "main-plan.md")
        elif name == "main-report.md":
            files += ("boe-prod-context.md", "main-writing-common.md", "main-writing-report.md", "report-style-en.md")
        elif name == "main-normalize-requirement.md":
            files += ("boe-prod-context.md",)
        elif name == "main-report-localize.md":
            files += ("main-writing-common.md", "main-writing-report.md", "report-style-zh.md")
        expected = "\n\n".join(
            (PROMPT_DIR / filename).read_text(encoding="utf-8").strip()
            for filename in (*files, name)
        )
        actual, budget_marker, budget = messages[0]["content"].partition("\n\n[Runtime Budget")
        assert budget_marker and "Remaining phase time" in budget and "[Runtime Budget" not in budget
        if name == "main-report.md":
            actual = actual.partition("\n\nCorrect the previous invalid report:")[0]
            prompt, separator, schema = actual.partition("\n\nReport JSON Schema:\n")
            assert prompt == expected and separator
            parsed = json.loads(schema)
            assert {"impact_items", "checklist_assessment"} <= parsed["properties"].keys()
            assert "coverage" in parsed["$defs"]["ModuleDraft"]["properties"]
            assert {"check_id", "question", "scope", "conclusion"} <= set(parsed["$defs"]["Check"]["required"])
            user_data = json.loads(messages[1]["content"])
            assert not {"report_locale", "checklist_template"} & user_data.keys()
            guidelines = user_data["investigation_guidelines"]
            assert len(guidelines) == 7 and sum(len(domain["guidelines"]) for domain in guidelines) == 21
            assert guidelines[4]["title"] == "Decision Kernel"
            assert all("checks" not in domain for domain in guidelines)
        else:
            assert actual == expected, name

    @staticmethod
    def _json_message(content):
        return {"role": "assistant", "content": json.dumps(content, ensure_ascii=False)}


class ChatHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            message = self.server.complete(self.path, self.headers.get("Authorization"), payload)
            body = {"choices": [{"message": message}], "usage": {"total_tokens": 5}}
            status = 200
        except (AssertionError, KeyError, ValueError, TypeError) as exc:
            self.server.errors.append(str(exc))
            body = {"error": "Invalid test request"}
            status = 500
        encoded = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        pass


class ConversationGateway(ChatGateway):
    def complete(self, path, authorization, payload):
        messages = payload["messages"]
        if "# Conversation" not in messages[0]["content"]:
            return super().complete(path, authorization, payload)

        self.assert_system_prompt(messages, "main-chat.md")
        assert path == "/v1/chat/completions" and authorization == "Bearer test-token"
        assert {tool["function"]["name"] for tool in payload["tools"]} == MAIN_TOOLS
        last = messages[-1]
        if last["content"] == "我给项目取名叫 Cedar。":
            self.calls.append("chat")
            return {"role": "assistant", "content": "记住了，项目名是 Cedar。"}
        if last["content"] == "刚才取的名字是什么？":
            assert messages[1:3] == [
                {"role": "user", "content": "我给项目取名叫 Cedar。"},
                {"role": "assistant", "content": "记住了，项目名是 Cedar。"},
            ]
            self.calls.append("chat:follow-up")
            return {"role": "assistant", "content": "刚才取的名字是 Cedar。"}

        if last["role"] == "user":
            assert last["content"] == DEMO_REQUIREMENT_ZH
            name = "investigate_domain"
            question = "Verify the Frequency Cap exemption rule for Outbound Mandatory Campaigns."
        else:
            assert last["role"] == "tool"
            result = json.loads(last["content"])
            source, = result["evidence_index"]
            assert "excerpt" not in source
            if last["tool_call_id"] == "investigate_domain":
                assert source["page_id"] == "DEMO-FD2" and source["version"] == "1"
                name = "investigate_code"
                question = "Verify the code branch for the Outbound Mandatory Campaign exemption."
            else:
                assert last["tool_call_id"] == "investigate_code"
                assert source["path"] == "decision/frequency.py"
                assert source["commit_sha"] and source["start_line"] == 1
                self.calls.append("chat:grounded")
                return {"role": "assistant", "content": "演示规则见 DEMO-FD2 的 P5 Step 18，实现见 decision/frequency.py。"}

        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": name,
            "type": "function",
            "function": {"name": name, "arguments": json.dumps({"question": question}, ensure_ascii=False)},
        }]}


class ChatTest(unittest.TestCase):
    def test_offline_chat_page_and_context(self):
        with TemporaryDirectory() as directory, TestClient(create_app(Settings(db_path=Path(directory) / "runs.sqlite3"))) as client:
            self.assertIn('href="/chat"', client.get("/").text)
            page = client.get("/chat").text
            self.assertIn('lang="en"', page)
            self.assertIn('id="chat-form"', page)
            self.assertIn("What is Frequency Cap?", page)
            self.assertEqual(client.get("/api/health").json()["chat_mode"], "offline")
            self.assertEqual(client.post("/api/chat", json={"message": "  "}).status_code, 422)
            first = {"user": "What is Frequency Cap?"}
            response = client.post("/api/chat", json={"message": first["user"]})
            self.assertEqual(response.status_code, 200, response.text)
            first["assistant"] = response.json()["reply"]
            self.assertIn("DEMO-FD2", first["assistant"])

            follow_up = {"message": "What about Inbound?"}
            self.assertIn("The offline demo", client.post("/api/chat", json=follow_up).json()["reply"])
            response = client.post("/api/chat", json={**follow_up, "history": [first]})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(set(response.json()), {"reply"})
            self.assertIn("both Inbound and Outbound", response.json()["reply"])
            response = client.post("/api/chat/stream", json={"message": "你好"})
            events = [json.loads(line) for line in response.iter_lines()]
            self.assertEqual(
                [event["type"] for event in events if event["type"] not in {"chat.status", "heartbeat"}],
                ["agent.started", "agent.finished", "chat.completed"],
            )
            self.assertEqual([event["status"] for event in events if event["type"] == "chat.status"], ["queued", "running"])
            self.assertEqual({event["request_id"] for event in events}, {response.headers["X-DHub-Request-ID"]})
            streamed = [json.loads(line) for line in client.post(
                "/api/chat/stream", json={"message": "What is Frequency Cap?"},
            ).iter_lines()]
            self.assertEqual([event["type"] for event in streamed[-2:]], ["chat.evidence", "chat.completed"])
            evidence, = streamed[-2]["evidence"]
            self.assertEqual((evidence["evidence_id"], evidence["page_id"]), ("E1", "DEMO-FD2"))
            self.assertIn("[E1]", streamed[-1]["reply"])

    def test_model_chat_continues_history_and_uses_original_investigators(self):
        with TemporaryDirectory() as directory, ConversationGateway() as gateway:
            thread = Thread(target=gateway.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                settings = Settings(
                    db_path=Path(directory) / "runs.sqlite3",
                    llm=LLMConfig(
                        provider="openai_chat", base_url=f"http://127.0.0.1:{gateway.server_port}/v1",
                        model="test-model", api_key="test-token", max_tokens=1234,
                    ),
                )
                with patch.dict(os.environ, {"NO_PROXY": "127.0.0.1,localhost"}), TestClient(create_app(settings)) as client:
                    first = client.post("/api/chat", json={"message": "我给项目取名叫 Cedar。"})
                    self.assertEqual(first.json(), {"reply": "记住了，项目名是 Cedar。"})
                    response = client.post("/api/chat", json={
                        "message": "刚才取的名字是什么？",
                        "history": [{"user": "我给项目取名叫 Cedar。", "assistant": first.json()["reply"]}],
                    })
                    self.assertEqual(response.json(), {"reply": "刚才取的名字是 Cedar。"})
                    response = client.post("/api/chat", json={"message": DEMO_REQUIREMENT_ZH})
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertIn("decision/frequency.py", response.json()["reply"])
                self.assertEqual(gateway.errors, [])
                self.assertEqual(gateway.calls, [
                    "chat", "chat:follow-up", "request:read_document", "result:read_document",
                    "request:read_file", "result:read_file", "chat:grounded",
                ])
            finally:
                gateway.shutdown()
                thread.join()

    def test_chat_retries_rejected_chinese_delegation_and_confluence_query_in_english(self):
        def request(name, **arguments):
            return {"role": "assistant", "content": None, "tool_calls": [tool_request(name, arguments)]}

        def chat(messages, tools, *, timeout):
            outputs = [json.loads(msg["content"]) for msg in messages if msg["role"] == "tool"]
            if "# Conversation" in messages[0]["content"]:
                if not outputs:
                    message = request("investigate_domain", question="请核对频控豁免")
                elif len(outputs) == 1:
                    self.assertEqual(outputs[-1]["error"], "english_required")
                    message = request("investigate_domain", question="Find the Frequency Cap exemption rule")
                else:
                    self.assertEqual(outputs[-1]["findings"]["coverage"], ["Found the Frequency Cap rule"])
                    message = {"role": "assistant", "content": "找到了频控规则。"}
            else:
                handoff = json.loads(messages[1]["content"])
                self.assertEqual(handoff["requirement"], "Find the Frequency Cap exemption rule")
                if not outputs:
                    message = request("search_documents", query="Frequency Cap 频控")
                elif len(outputs) == 1:
                    self.assertEqual(outputs[-1]["error"], "english_query_required")
                    self.assertIn("English glossary terms", outputs[-1]["hint"])
                    message = request("search_documents", query="quasarspecnotfound85291")
                elif len(outputs) == 2:
                    self.assertEqual(outputs[-1]["returned"], 0)
                    message = request("search_documents", query="Mandatory Campaign Frequency Cap")
                else:
                    self.assertGreater(outputs[-1]["returned"], 0)
                    if tools:
                        message = ChatGateway._json_message({"coverage": ["找到了频控规则"]})
                    else:
                        self.assertIn("in English", messages[-1]["content"])
                        message = ChatGateway._json_message({"coverage": ["Found the Frequency Cap rule"]})
            return ChatResult(message, {})

        with TemporaryDirectory() as directory:
            settings = Settings(db_path=Path(directory) / "runs.sqlite3", llm=LLMConfig(provider="openai_chat"))
            with patch("dhub.agents.runtime.create_client", return_value=SimpleNamespace(chat=chat)), \
                    TestClient(create_app(settings)) as client:
                response = client.post("/api/chat/stream", json={"message": "频控豁免怎么实现？"})
        events = [json.loads(line) for line in response.iter_lines()]
        searches = [event for event in events if event["type"] == "tool.finished"]
        self.assertEqual([event["status"] for event in searches], ["failed", "succeeded", "succeeded"])
        self.assertEqual(searches[0]["error_code"], "english_query_required")
        self.assertEqual(searches[2]["input_summary"]["query"], "Mandatory Campaign Frequency Cap")
        self.assertEqual(events[-1]["reply"], "找到了频控规则。")


class ModelFailureTest(unittest.TestCase):
    def gateway(self, handler):
        config = LLMConfig(provider="openai_chat", base_url="http://gateway.test/v1", model="m", api_key="sk-secret-key")
        client = OpenAIChat(config, transport=httpx.MockTransport(handler))
        return config, patch("dhub.agents.runtime.create_client", return_value=client)

    def test_gateway_error_fails_the_run_with_a_masked_cause(self):
        def rejected(request):
            return httpx.Response(401, json={"error": {"message": "Invalid API key sk-secret-key"}})

        config, gateway = self.gateway(rejected)
        with TemporaryDirectory() as directory, gateway:
            settings = Settings(db_path=Path(directory) / "runs.sqlite3", llm=config)
            status, report, detail = analyze(settings, DEMO_REQUIREMENT, lambda _: None, lambda _: None)
            self.assertEqual(status, "failed")
            self.assertIn("HTTP 401. Invalid API key [redacted]", detail)
            self.assertEqual(report["evidence"], [])
            with TestClient(create_app(settings)) as client:
                snapshot, _ = PoCTest.run_case(self, client)
                chat = client.post("/api/chat", json={"message": "What is Frequency Cap?"})
                listed, = client.get("/api/runs").json()["runs"]
        self.assertEqual(snapshot["status"], "failed")
        self.assertIn("HTTP 401", snapshot["error"])
        self.assertEqual(listed["status"], "failed")
        self.assertEqual(chat.status_code, 502)
        self.assertIn("HTTP 401", chat.json()["detail"])
        self.assertNotIn("sk-secret-key", json.dumps([snapshot, chat.json()]))

    def test_connection_error_and_invalid_report_are_failed_not_partial(self):
        def refused(request):
            raise httpx.ConnectError("connection refused", request=request)

        config, gateway = self.gateway(refused)
        with gateway:
            status, _, detail = analyze(Settings(llm=config), DEMO_REQUIREMENT, lambda _: None, lambda _: None)
        self.assertEqual(status, "failed")
        self.assertIn("Unable to connect to the model gateway (ConnectError: connection refused)", detail)

        model = SimpleNamespace(chat=lambda *_args, **_kwargs: ChatResult({"role": "assistant", "content": "not json"}, {}))
        with patch("dhub.agents.runtime.create_client", return_value=model):
            status, report, detail = analyze(Settings(llm=config), DEMO_REQUIREMENT, lambda _: None, lambda _: None)
            zh_status, zh_report, zh_detail = analyze(
                Settings(llm=config), DEMO_REQUIREMENT, lambda _: None, lambda _: None, locale="zh-CN",
            )
        self.assertEqual(status, "failed")
        self.assertIn("valid JSON object", detail)
        self.assertTrue(any("valid JSON object" in gap for gap in report["open_questions"]))
        self.assertEqual((zh_status, zh_detail), (status, detail))
        self.assertIn("未找到可追溯", zh_report["summary"])
        self.assertIn("模型未生成有效报告", " ".join(zh_report["open_questions"]))

    def test_token_usage_is_summed_across_model_calls(self):
        usage = {"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
        response = {"report": {"requirement_summary": "r", "summary": "s"}}
        def chat(messages, *_args, **_kwargs):
            result = HANDOFF if "\nPhase: investigation\n" in messages[0]["content"] else response
            return ChatResult(ChatGateway._json_message(result), usage)

        model = SimpleNamespace(chat=chat)
        with patch("dhub.agents.runtime.create_client", return_value=model), \
                self.assertLogs("dhub.analyzer", level="INFO") as logs:
            status, _, _ = analyze(Settings(llm=LLMConfig(provider="openai_chat")), "r", lambda _: None, lambda _: None)
        self.assertEqual(status, "succeeded")
        self.assertIn("tokens input=20, output=8, total=28", logs.output[-1])

    def test_chinese_localization_has_no_tools_and_cannot_change_status(self):
        def chat(messages, tools, *, timeout):
            prompt = messages[0]["content"]
            outputs = [json.loads(msg["content"]) for msg in messages if msg["role"] == "tool"]
            if "# Report presentation — frozen canonical assessment" in prompt:
                self.assertIsNone(tools)
                paths = json.loads(messages[1]["content"])["explanations"]
                self.assertIn("requirement_summary", paths)
                self.assertNotIn("current_support.status", paths)
                message = ChatGateway._json_message({
                    "requirement_summary": "已核对",
                    "current_support.status": "supported",
                    "evidence.0.evidence_id": "E999",
                })
            elif "# Domain knowledge investigation" in prompt:
                message = (ChatGateway._json_message({"evidence_ids": ["E1"]}) if outputs else
                           {"role": "assistant", "tool_calls": [tool_request(
                               "read_document", {"page_id": "DEMO-FD2", "version": "1"},
                           )]})
            elif "\nPhase: report\n" in prompt:
                data = json.loads(messages[1]["content"])
                self.assertEqual(data["evidence_index"][0]["evidence_id"], "E1")
                message = ChatGateway._json_message({"report": {
                    "requirement_summary": "Change the Frequency Cap rule", "summary": "The current rule requires a change.",
                    "current_support": {"status": "change_required", "evidence_ids": ["E1"]},
                }})
            elif not outputs:
                message = {"role": "assistant", "tool_calls": [tool_request(
                    "investigate_domain", {"question": "Check the current Frequency Cap rule"},
                )]}
            else:
                self.assertEqual(outputs[-1]["evidence_index"][0]["evidence_id"], "E1")
                message = ChatGateway._json_message(HANDOFF)
            return ChatResult(message, {})

        events = []
        with patch("dhub.agents.runtime.create_client", return_value=SimpleNamespace(chat=chat)):
            status, report, detail = analyze(
                Settings(llm=LLMConfig(provider="openai_chat")), DEMO_REQUIREMENT, events.append, lambda _: None, locale="zh-CN",
            )
        self.assertEqual((status, detail, report["localization_status"], report["explanation_locale"]),
                         ("succeeded", None, "complete", "zh-CN"))
        self.assertEqual(report["requirement_summary"], "已核对")
        self.assertEqual(report["current_support"], {"status": "change_required", "evidence_ids": ["E1"], "reason": ""})
        self.assertEqual(report["canonical_assessment"]["summary"], report["summary"])
        self.assertNotIn("localization_issue", report)
        evidence, = report["evidence"]
        self.assertEqual(evidence["evidence_id"], "E1")
        self.assertEqual([event["tool_name"] for event in events if event["type"] == "tool.started"], ["read_document"])

    def test_localization_accepts_prose_variations_and_preserves_report_structure(self):
        scenario = {
            "id": "S1", "given": "Count is 2 in `apply_cap`.", "when": "Apply the outbound rule.",
            "before": "Allow the message.", "proposed": "Block under `FD2`.", "evidence_ids": ["E1"],
        }
        canonical = {
            "requirement_summary": "Check the SMS channel.",
            "regression_scenarios": [scenario],
            "evidence": [{"evidence_id": "E1"}],
        }
        translations = {
            "requirement_summary": "核对短信渠道。",
            "regression_scenarios.0.given": "在 `apply_cap` 中计数为二。",
            "regression_scenarios.0.when": ["不可用的译文"],
            "regression_scenarios.0.before": " \t ",
            "regression_scenarios.0.proposed": "Block under FD2.",
        }
        english = render_assessment(canonical, "en")
        chinese = render_assessment(canonical, "zh-CN", translate=lambda _: translations)
        self.assertEqual(chinese["localization_status"], "complete")
        self.assertEqual(chinese["requirement_summary"], translations["requirement_summary"])
        self.assertEqual(english["requirement_summary"], "Check the SMS channel.")
        self.assertEqual(chinese["canonical_assessment"], english["canonical_assessment"])
        self.assertEqual(english["regression_scenarios"], [scenario])
        self.assertEqual(chinese["regression_scenarios"], [{
            **scenario, "given": translations["regression_scenarios.0.given"], "proposed": translations["regression_scenarios.0.proposed"],
        }])
        self.assertEqual(chinese["evidence"], english["evidence"])


def tool_request(name, arguments, call_id=None):
    return {"id": call_id or name, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}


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


class LocalResponsesTest(unittest.TestCase):
    def test_project_yaml_with_model_environment_overrides(self):
        with TemporaryDirectory() as directory:
            settings_file = Path(directory) / "settings.yaml"
            settings_file.write_text(
                "data_mode: project\n"
                "confluence_manifest: data/confluence/manifest\n"
                "run_timeout: 90\n"
                "code_read_max_chars: 777\n"
                "llm:\n"
                "  provider: local_responses\n"
                "  model: yaml-model\n"
                "  timeout: 27\n",
                encoding="utf-8",
            )
            environment = {"DHUB_CONFIG_FILE": str(settings_file)}
            with patch("dhub.config.settings.os", SimpleNamespace(environ=environment)), patch("dhub.config.settings.load_dotenv"):
                settings = Settings.from_env()
                self.assertEqual(settings.data_mode, "project")
                self.assertEqual(settings.manifest_path.parts[-3:], ("data", "confluence", "manifest"))
                self.assertEqual((settings.run_timeout, settings.llm.timeout), (90, 27))
                self.assertEqual(settings.code_read_max_chars, 777)
                self.assertEqual((settings.llm.provider, settings.llm.model), ("local_responses", "yaml-model"))
                environment["LLM_MODEL"] = "shared-model"
                self.assertEqual(Settings.from_env().llm.model, "shared-model")
                environment.update(
                    DHUB_LLM_MODEL="dhub-model", DHUB_RUN_TIMEOUT="60", DHUB_CODE_READ_MAX_CHARS="888",
                )
                overridden = Settings.from_env()
                self.assertEqual((overridden.llm.model, overridden.run_timeout), ("dhub-model", 60))
                self.assertEqual(overridden.code_read_max_chars, 888)

    def test_dhub_model_override_and_endpoint_configuration(self):
        environment = {
            "LLM_PROVIDER": "local_responses", "LLM_MODEL": "shared-model", "DHUB_LLM_MODEL": "dhub-model",
            "LLM_MAX_TOKENS": "400", "DHUB_LLM_MAX_TOKENS": "500", "LLM_REASONING_EFFORT": "low",
        }
        with patch("dhub.config.settings.os", SimpleNamespace(environ=environment)), patch("dhub.config.settings.load_dotenv"):
            config = Settings.from_env().llm
        self.assertEqual((config.model, config.max_tokens, config.reasoning_effort), ("dhub-model", 500, "low"))
        self.assertEqual(str(LocalResponses(config).endpoint), "http://127.0.0.1:4141/v1/responses")
        for url, key, opt_in in (
            ("https://example.test/v1", "token", False),
            ("http://example.test/v1", "token", True),
            ("https://example.test/v1/responses", "", True),
        ):
            with self.subTest(url=url, has_key=bool(key), opt_in=opt_in), self.assertRaises(LLMError):
                LocalResponses(LLMConfig(base_url=url, api_key=key, allow_nonloopback=opt_in))

    def test_responses_round_trips_planned_delegation_and_read_evidence(self):
        reasoning = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "synthetic"}
        task = {"id": "T1", "agent": "domain", "question": "Verify the exemption", "status": "in_progress"}
        plan = {"goal": "Verify the Frequency Cap rule", "tasks": [task], "reason": "Check the source."}

        def call(name, call_id, arguments):
            return {"type": "function_call", "call_id": call_id, "name": name, "arguments": json.dumps(arguments)}

        def output(*items):
            return httpx.Response(200, json={"status": "completed", "output": items})

        def reply(text):
            return output({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]})

        def complete(request):
            self.assertEqual(str(request.url), "http://127.0.0.1:4141/v1/responses")
            payload = json.loads(request.content)
            self.assertEqual(payload["reasoning"], {"effort": "low"})
            self.assertEqual(payload["max_output_tokens"], 1000)
            self.assertFalse(payload["store"])
            self.assertNotIn("temperature", payload)
            self.assertEqual(payload["include"], ["reasoning.encrypted_content"])
            items = payload["input"]
            results = [item for item in items if item.get("type") == "function_call_output"]
            if "# Domain knowledge investigation" in items[0]["content"]:
                self.assertEqual(json.loads(items[1]["content"])["task"]["task_id"], "T1")
                if not results:
                    return output(reasoning, call("read_document", "read-1", {
                        "page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18",
                    }))
                self.assertIn(reasoning, items)
                self.assertEqual(results[-1]["call_id"], "read-1")
                self.assertEqual(json.loads(results[-1]["output"])["evidence_ids"], ["E1"])
                return reply(json.dumps({"evidence_ids": ["E1"]}))
            if not results:
                schemas = {tool["name"]: tool for tool in payload["tools"]}
                self.assertEqual(set(schemas), MAIN_TOOLS)
                schema = schemas["investigate_domain"]
                self.assertFalse(schema["strict"])
                self.assertIn("task_id", schema["parameters"]["properties"])
                self.assertEqual(schema["parameters"]["required"], ["question"])
                return output(
                    reasoning, call("update_plan", "plan-1", plan),
                    call("investigate_domain", "domain-1", {"task_id": "T1", "question": task["question"]}),
                )
            self.assertIn(reasoning, items)
            self.assertEqual([item["call_id"] for item in results[:2]], ["plan-1", "domain-1"])
            self.assertEqual(json.loads(results[1]["output"])["plan"]["tasks"][0]["evidence_ids"], ["E1"])
            if len(results) == 2:
                return output(call("update_plan", "plan-2", {**plan, "tasks": [{**task, "status": "completed"}]}))
            if len(results) == 3:
                index = json.loads(results[1]["output"])["evidence_index"]
                self.assertNotIn("excerpt", index[0])
                return output(call("read_evidence", "lookup-1", {"evidence_id": "E1", "limit": 80}))
            self.assertEqual(results[-1]["call_id"], "lookup-1")
            stored = json.loads(results[-1]["output"])
            self.assertEqual(stored["evidence_ids"], ["E1"])
            self.assertEqual(stored["original_tool_span_id"], json.loads(results[1]["output"])["evidence_index"][0]["tool_span_id"])
            return reply("See E1 for the rule.")

        config = LLMConfig(provider="local_responses", model="test-model", reasoning_effort="low", max_tokens=1000)
        model = LocalResponses(config, transport=httpx.MockTransport(complete))
        with TemporaryDirectory() as directory:
            settings = Settings(db_path=Path(directory) / "runs.sqlite3", llm=config)
            with patch("dhub.agents.runtime.create_client", return_value=model), TestClient(create_app(settings)) as client:
                response = client.post("/api/chat/stream", json={"message": "What is Frequency Cap?"})
        events = [json.loads(line) for line in response.iter_lines()]
        self.assertEqual(events[-1]["type"], "chat.completed")
        self.assertEqual(events[-1]["reply"], "See E1 for the rule.")
        latest = [event["plan"] for event in events if event["type"] == "plan.updated"][-1]
        self.assertEqual(latest["tasks"][0], {**task, "status": "completed", "evidence_ids": ["E1"]})


class ProjectRepositoryTest(unittest.TestCase):
    @unittest.skipUnless(which("git"), "Git is required for the project repository test.")
    def test_single_dev_repository_pins_script_reads_and_covers_the_run(self):
        repo_id = "decision-engine-instant-decision-svc"
        with TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args):
                return subprocess.check_output([
                    "git", "-C", directory, "-c", "user.name=DHub Test", "-c", "user.email=dhub@example.invalid",
                    "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={repo / 'no-hooks'}", *args,
                ], env=os.environ.copy(), text=True).strip()

            git("init", "-q", "-b", "main")
            scripts = {"run.sh": "# example_decision shell\n", "Deploy.PS1": "# example_decision powershell\n"}
            for name, text in scripts.items():
                (repo / name).write_text(text, encoding="utf-8")
            git("add", "--", *scripts)
            git("commit", "-qm", "dev script fixtures")
            dev_revision = git("rev-parse", "HEAD")
            git("branch", "dev")
            git("update-ref", "refs/remotes/origin/dev", dev_revision)
            (repo / "Deploy.PS1").write_text("# working branch\n", encoding="utf-8")
            git("commit", "-qam", "update main")

            manifest = PROMPT_DIR.parents[1] / "demo" / "manifest.json"
            repos = [{"repo_id": repo_id, "path": directory, "ref": "dev"}]
            codegraph = SimpleNamespace(indexed_commit=lambda _repo_id: dev_revision)
            sources = Sources(data_mode="project", manifest_path=manifest, repositories=repos, codegraph=codegraph)
            repo_snapshot, = sources.snapshot()["repositories"]
            self.assertEqual((repo_snapshot["branch"], repo_snapshot["commit_sha"]), ("dev", dev_revision))
            tracked, = Sources(
                data_mode="project", manifest_path=manifest, repositories=[{**repos[0], "ref": "origin/dev"}],
            ).snapshot()["repositories"]
            self.assertEqual((tracked["branch"], tracked["commit_sha"]), ("origin/dev", dev_revision))
            self.assertEqual(git("branch", "--show-current"), "main")
            matches = sources.search_code("example_decision", extensions=["sh", "ps1"])["results"]
            self.assertEqual({match["path"] for match in matches}, set(scripts))
            for name, text in scripts.items():
                source = sources.read_file(repo_id, name)
                self.assertEqual(source["lines"], [{"line": 1, "text": text.rstrip()}])
                self.assertEqual(source["commit_sha"], dev_revision)

            config = Settings(
                data_mode="project", manifest_path=manifest, repositories=repos,
                llm=LLMConfig(provider="openai_chat"),
            )
            response = {"report": {"requirement_summary": "Verify the scripts", "summary": "Fixture report"}}
            def chat(messages, *_args, **_kwargs):
                result = HANDOFF if "\nPhase: investigation\n" in messages[0]["content"] else response
                return ChatResult(ChatGateway._json_message(result), {})

            model = SimpleNamespace(chat=chat)
            with patch("dhub.agents.runtime.create_client", return_value=model):
                with patch("dhub.analyzer.load_codegraph", return_value=codegraph):
                    status, report, detail = analyze(config, "Verify the scripts", lambda _: None, lambda _: None)
                    self.assertEqual((status, report["open_questions"], detail), ("succeeded", [], None))
                status, report, _ = analyze(config, "Verify the scripts", lambda _: None, lambda _: None)
                self.assertEqual(status, "partial")
                self.assertTrue(any("CodeGraph index" in gap for gap in report["open_questions"]))


class AgentBudgetTest(unittest.TestCase):
    def test_deadline_defaults_to_ten_minutes_and_accepts_the_configured_limit(self):
        with patch("dhub.agents.runtime.monotonic", return_value=10):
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


class PoCTest(unittest.TestCase):
    def run_case(self, client, **fields):
        response = client.post("/api/runs", json={"requirement": DEMO_REQUIREMENT, **fields})
        self.assertEqual(response.status_code, 202, response.text)
        run_id = response.json()["run_id"]
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            snapshot = client.get(f"/api/runs/{run_id}").json()
            if snapshot["status"] in {"succeeded", "partial", "failed"}:
                events = client.get(f"/api/runs/{run_id}/events").json()["events"]
                return snapshot, events
            time.sleep(0.05)
        self.fail(f"Run did not reach terminal status: {run_id}")

    def assert_grounded_trace(self, report, events):
        self.assertEqual([event["seq"] for event in events], list(range(1, len(events) + 1)))
        self.assertEqual(events[0]["type"], "run.started")
        self.assertEqual(events[-1]["type"], "run.finished")
        starts = {event["span_id"]: event for event in events if event["type"].endswith(".started")}
        finishes = {event["span_id"]: event for event in events if event["type"] in {
            "run.finished", "agent.finished", "tool.finished",
        }}
        self.assertEqual(starts.keys(), finishes.keys())
        self.assertEqual({event["agent_id"] for event in events if event["type"] == "agent.started"},
                         {"main", "domain", "code"})
        for identifier, event in finishes.items():
            self.assertLess(starts[identifier]["seq"], event["seq"])
            if event["parent_span_id"]:
                self.assertIn(event["parent_span_id"], starts)
        for evidence in report["evidence"]:
            event = finishes[evidence["tool_span_id"]]
            self.assertEqual(event["type"], "tool.finished")
            self.assertEqual(event["status"], "succeeded")
            self.assertIn(evidence["evidence_id"], event["output_summary"]["evidence_ids"])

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

    def test_chinese_report_locale_validation_and_replay(self):
        with TemporaryDirectory() as directory:
            settings = Settings(db_path=Path(directory) / "runs.sqlite3")
            with TestClient(create_app(settings)) as client:
                for invalid in ("fr", None):
                    response = client.post("/api/runs", json={"requirement": DEMO_REQUIREMENT, "locale": invalid})
                    self.assertEqual(response.status_code, 422)
                snapshot, events = self.run_case(client, requirement=DEMO_REQUIREMENT_ZH, locale="zh-CN")
                report = snapshot["report"]
                assessment = report["checklist_assessment"]
                self.assertEqual(snapshot["status"], "succeeded")
                self.assertEqual(snapshot["locale"], "zh-CN")
                self.assertEqual(snapshot["requirement"], DEMO_REQUIREMENT_ZH)
                self.assertEqual(report["normalized_requirement"], DEMO_REQUIREMENT)
                self.assertEqual(report["language_policy"], LANGUAGE_POLICY)
                self.assertEqual(report["explanation_locale"], "zh-CN")
                self.assertIn("频控", report["requirement_summary"])
                self.assertIn("出站", report["regression_scenarios"][0]["when"])
                canonical = report["canonical_assessment"]
                for en_module, zh_module in zip(canonical["checklist_assessment"]["modules"], assessment["modules"], strict=True):
                    for field in ("module_id", "title", "status", "check_count", "reviewed_count", "assessment_stage"):
                        self.assertEqual(en_module[field], zh_module[field])
                    for en_check, zh_check in zip(en_module["checks"], zh_module["checks"], strict=True):
                        self.assertEqual({**zh_check, "conclusion": en_check["conclusion"], "scope": en_check["scope"]}, en_check)
                    en_coverage, zh_coverage = en_module["coverage"], zh_module["coverage"]
                    for field in ("scope", "gaps"):
                        self.assertEqual(len(zh_coverage[field]), len(en_coverage[field]))
                    self.assertEqual({**zh_coverage, **{field: en_coverage[field] for field in ("scope", "gaps", "conclusion")}}, en_coverage)
                for en_scenario, zh_scenario in zip(canonical["regression_scenarios"], report["regression_scenarios"], strict=True):
                    for field in ("id", "evidence_ids", "existing_test_ids"):
                        self.assertEqual(en_scenario[field], zh_scenario[field])
                self.assertEqual(assessment["schema_version"], CHECKLIST_SCHEMA_VERSION)
                self.assertEqual(len(assessment["radar"]), 4)
                self.assertEqual(len(assessment["modules"]), 7)
                self.assertEqual(set(assessment["sign_off"].values()), {"pending_review"})
                modules = {row["module_id"]: row for row in assessment["modules"]}
                self.assertEqual(modules["M04"]["reviewed_count"], 0)
                self.assertEqual(modules["M04"]["checks"], [])
                self.assertIn("没有此领域的调查记录", modules["M04"]["coverage"]["conclusion"])
                self.assertIn("核对频控", modules["M04"]["coverage"]["gaps"][0])
                self.assertEqual(modules["M05"]["title"], "Decision Kernel")
                checks = modules["M05"]["checks"]
                self.assertEqual([check["role"] for check in checks], ["BA", "BA", "Dev", "Dev", "QA", "QA"])
                self.assertNotRegex(checks[0]["question"], "[\u3400-\u9fff]")
                self.assertEqual(checks[-2]["regression_scenario_ids"], ["S1", "S2", "S3", "S4"])
                self.assertEqual(checks[-1]["regression_scenario_ids"], ["S5"])
                self.assert_grounded_trace(report, events)
                partial, _ = self.run_case(client, requirement="Change an unsupported offline example", locale="zh-CN")
                self.assertEqual(partial["status"], "partial")
                self.assertIn("离线报告", " ".join(partial["report"]["open_questions"]))
                original = "  修改批量同步逻辑\n"
                unsupported, unsupported_events = self.run_case(client, requirement=original, locale="zh-CN")
                self.assertEqual(unsupported["status"], "partial")
                self.assertEqual(unsupported["requirement"], original)
                self.assertIsNone(unsupported["report"]["normalized_requirement"])
                self.assertIn("标准化为英文", " ".join(unsupported["report"]["open_questions"]))
                self.assertEqual(unsupported["report"]["evidence"], [])
                self.assertTrue(all(not module["checks"] for module in unsupported["report"]["checklist_assessment"]["modules"]))
                self.assertFalse(any("tool_name" in event for event in unsupported_events))
            with TestClient(create_app(settings)) as client:
                self.assertEqual(client.get(f"/api/runs/{snapshot['run_id']}").json(), snapshot)
                self.assertEqual({row["locale"] for row in client.get("/api/runs").json()["runs"]}, {"zh-CN"})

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
