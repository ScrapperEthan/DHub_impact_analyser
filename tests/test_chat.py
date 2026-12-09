"""Chat over HTTP: the offline demo, multi-turn history with a simulated gateway, and English query retries."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import ChatResult
from dhub.reports.demo import DEMO_REQUIREMENT_ZH
from tests.gateway_fixture import ChatGateway, ConversationGateway, tool_request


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

if __name__ == "__main__":
    unittest.main()
