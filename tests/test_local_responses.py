"""Model settings from site YAML and environment, the local Responses endpoint, and a Responses tool-call round trip."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import LLMError, LocalResponses
from tests.gateway_fixture import MAIN_TOOLS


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

if __name__ == "__main__":
    unittest.main()
