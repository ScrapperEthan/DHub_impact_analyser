import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from dhub.agents.runtime import AgentRuntime, RunBudget
from dhub.config import LLMConfig, Settings
from dhub.llm import LLMError, LocalResponses, OpenAIChat


class OutputLimitTests(unittest.TestCase):
    def settings(self, env):
        with patch.dict(os.environ, env, clear=True), patch("dhub.config.settings.load_dotenv"):
            return Settings.from_env().llm

    def test_default_blank_and_override_precedence(self):
        self.assertEqual(LLMConfig().max_tokens, 32768)
        self.assertEqual(self.settings({}).max_tokens, 32768)
        self.assertEqual(self.settings({"LLM_MAX_TOKENS": "  "}).max_tokens, 32768)
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory) / "site.yaml"
            site.write_text("llm:\n  max_tokens: 2048\n", encoding="utf-8")
            env = {"DHUB_CONFIG_FILE": str(site)}
            self.assertEqual(self.settings(env).max_tokens, 2048)
            env["LLM_MAX_TOKENS"] = "6000"
            env["DHUB_LLM_MAX_TOKENS"] = " "
            self.assertEqual(self.settings(env).max_tokens, 6000)
            env["DHUB_LLM_MAX_TOKENS"] = "8000"
            self.assertEqual(self.settings(env).max_tokens, 8000)
            site.write_text("llm:\n  max_tokens: true\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"llm\.max_tokens must be a positive integer"):
                self.settings({"DHUB_CONFIG_FILE": str(site)})

    def test_invalid_values_identify_the_effective_setting(self):
        for val in ("0", "-1", "1.5", "true", "garbage"):
            with self.subTest(val=val), self.assertRaisesRegex(ValueError, "DHUB_LLM_MAX_TOKENS must be a positive integer"):
                self.settings({"DHUB_LLM_MAX_TOKENS": val, "LLM_MAX_TOKENS": "6000"})
        with self.assertRaisesRegex(ValueError, "LLM_MAX_TOKENS must be a positive integer"):
            LLMConfig(max_tokens=True)

    def round_trip(self, provider, body, *, cap=None, status=200):
        options = {"max_tokens": cap} if cap is not None else {}
        config = LLMConfig(provider=provider, base_url="http://127.0.0.1/v1", model="fixture-model",
                           api_key="fixture-private-key", **options)
        field = "max_tokens" if provider == "openai_chat" else "max_output_tokens"
        adapter = OpenAIChat if provider == "openai_chat" else LocalResponses

        def handler(request):
            payload = json.loads(request.content)
            self.assertEqual(payload[field], cap or 32768)
            self.assertNotIn("max_tokens" if field == "max_output_tokens" else "max_output_tokens", payload)
            return httpx.Response(status, json=body)

        settings = Settings(llm=config)
        events = []
        with patch("dhub.agents.runtime.create_client", return_value=adapter(config, httpx.MockTransport(handler))):
            runtime = AgentRuntime(settings, None, {}, events.append, budget=RunBudget.start(settings))
        try:
            runtime.chat([{"role": "system", "content": "private prompt and source"}], span="report-1", agent="main",
                         phase="report", operation="finalize assessment")
        except LLMError as exc:
            error_code = exc.code
        else:
            error_code = None
        event, = events
        self.assertEqual(event["type"], "llm.finished")
        self.assertEqual((event["agent_id"], event["phase"], event["parent_span_id"]), ("main", "report", "report-1"))
        self.assertEqual({key: event["input_summary"][key] for key in ("operation", "provider", "model", "output_token_limit")},
                         {"operation": "finalize assessment", "provider": provider, "model": "fixture-model",
                          "output_token_limit": cap or 32768})
        self.assertGreater(event["output_summary"]["remaining_phase_ms"], 0)
        self.assertGreater(event["output_summary"]["remaining_total_ms"], 0)
        serialized = json.dumps(event)
        for private in ("private prompt and source", "fixture-private-key", "private gateway snippet"):
            self.assertNotIn(private, serialized)
        self.assertEqual(event.get("error_code"), error_code)
        return event

    def test_default_requests(self):
        chat = self.round_trip("openai_chat", {"choices": [{"finish_reason": "stop", "message": {"content": "OK"}}]})
        responses = self.round_trip("local_responses", {"status": "completed", "output": []})
        self.assertIsNone(chat["output_summary"]["usage"])
        self.assertEqual(chat["output_summary"]["finish_reason"], "stop")
        self.assertIsNone(responses["output_summary"]["incomplete_reason"])

    def test_length_diagnostics_and_reasoning_counts(self):
        choice = {"finish_reason": "length", "message": {"content": "private gateway snippet"}}
        for usage, code in (
            (None, "ambiguous_token_limit"),
            ({"completion_tokens": 17}, "ambiguous_token_limit"),
            ({"prompt_tokens": 88, "completion_tokens": 6000, "total_tokens": 6088,
              "completion_tokens_details": {"reasoning_tokens": 5}}, "output_token_limit"),
        ):
            with self.subTest(usage=usage):
                event = self.round_trip("openai_chat", {"choices": [choice], "usage": usage}, cap=6000)
                self.assertEqual((event["error_code"], event["output_summary"]["finish_reason"]), (code, "length"))
        self.assertEqual(event["output_summary"]["usage"], {"input": 88, "output": 6000, "total": 6088, "reasoning": 5})
        event = self.round_trip("local_responses", {
            "status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "output": [],
            "usage": {"output_tokens": 6000, "output_tokens_details": {"reasoning_tokens": 900}},
        }, cap=6000)
        self.assertEqual((event["error_code"], event["output_summary"]["incomplete_reason"]),
                         ("output_token_limit", "max_output_tokens"))
        self.assertEqual(event["output_summary"]["usage"], {"output": 6000, "reasoning": 900})

    def test_gateway_context_error_and_output_cap_rejection(self):
        event = self.round_trip("openai_chat", {"error": {"code": "context_length_exceeded",
                                                         "message": "private prompt and source, fixture-private-key"}}, status=400)
        self.assertEqual(event["error_code"], "context_limit")
        self.assertEqual((event["output_summary"]["http_status"], event["output_summary"]["gateway_code"]),
                         (400, "context_length_exceeded"))
        event = self.round_trip("local_responses", {"error": {"param": "max_output_tokens",
                                                             "message": "private gateway snippet"}}, status=422)
        self.assertEqual(event["error_code"], "output_limit_rejected")
        self.assertEqual(event["output_summary"]["gateway_parameter"], "max_output_tokens")

    def test_free_form_end_reason_not_copied(self):
        event = self.round_trip("local_responses", {
            "status": "incomplete", "incomplete_details": {"reason": "private gateway snippet, fixture-private-key"},
        })
        self.assertEqual(event["error_code"], "gateway_protocol")
        self.assertIsNone(event["output_summary"]["incomplete_reason"])
