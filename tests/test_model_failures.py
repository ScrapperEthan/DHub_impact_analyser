"""Gateway rejections, connection errors and invalid replies fail the run with masked causes. Token usage is summed."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from dhub.analyzer import analyze
from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import ChatResult, OpenAIChat
from dhub.reports.demo import DEMO_REQUIREMENT
from tests.gateway_fixture import HANDOFF, ChatGateway
from tests.run_fixture import ReportRunMixin


class ModelFailureTest(ReportRunMixin, unittest.TestCase):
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
                snapshot, _ = self.run_case(client)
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

if __name__ == "__main__":
    unittest.main()
