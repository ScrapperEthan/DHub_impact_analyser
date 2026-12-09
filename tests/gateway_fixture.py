"""Simulated model gateway and scripted tool calls shared by the agent, report and browser tests.

ChatGateway answers Chat Completions requests for the built-in Frequency Cap example. It checks each prompt's
load order and the evidence handoff, and records the calls it served. ConversationGateway adds multi-turn chat.
"""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from dhub.agents.runtime import SHARED_LOOKUP_TOOLS
from dhub.reports.demo import DEMO_REQUIREMENT, DEMO_REQUIREMENT_ZH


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


def tool_request(name, arguments, call_id=None):
    return {"id": call_id or name, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
