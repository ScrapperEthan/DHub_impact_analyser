"""Chinese reports: locale validation, normalization, a structure equal to the English assessment, and replay.

Localization only translates approved explanation fields. It cannot call tools or change statuses and evidence.
"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from dhub.analyzer import analyze
from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import ChatResult
from dhub.reports.checklist import CHECKLIST_SCHEMA_VERSION
from dhub.reports.demo import DEMO_REQUIREMENT, DEMO_REQUIREMENT_ZH
from dhub.reports.localization import LANGUAGE_POLICY, render_assessment
from tests.gateway_fixture import HANDOFF, ChatGateway, tool_request
from tests.run_fixture import ReportRunMixin


class LocalizationTest(ReportRunMixin, unittest.TestCase):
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

if __name__ == "__main__":
    unittest.main()
