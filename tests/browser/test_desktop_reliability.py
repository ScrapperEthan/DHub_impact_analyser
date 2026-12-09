"""Desktop acceptance through Chrome, real loopback HTTP, and synthetic sources."""

import json
import os
import re
import unittest
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect, sync_playwright

from dhub.app import create_app
from dhub.config import LLMConfig, Settings
from dhub.llm import OpenAIChat
from dhub.reports.demo import DEMO_REQUIREMENT, DEMO_REQUIREMENT_ZH
from dhub.store import RunStore
from tests.http_fixture import FinalReplyFailure, live_http
from tests.gateway_fixture import ChatGateway


SESSION_KEY = "dhub.chat.sessions.v1"
LEGACY_KEY = "dhub.chat.history.v1"
ACTIVE_KEY = "dhub.chat.active.v1"
CHAT_STREAM = "**/api/chat/stream"
RUN_STREAM = re.compile(r"/api/runs/[a-f0-9]+/stream\?after_seq=\d+$")


def ndjson(events):
    return "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events)


def mock_chat(route, events):
    request_id = route.request.post_data_json["request_id"]
    route.fulfill(
        status=200, content_type="application/x-ndjson",
        headers={"X-DHub-Request-ID": request_id},
        body=ndjson([{"request_id": request_id, **event} for event in events]),
    )


def transform(route, edit):
    response = route.fetch()
    route.fulfill(response=response, body=edit(response.text()), headers={"Cache-Control": "no-store",
                 "Content-Type": response.headers["content-type"]})


class IncompleteLocalizationGateway(ChatGateway):
    def localize(self, explanations):
        result = json.loads(super().localize(explanations)["content"])
        del result["translations"]["summary"]
        result["translations"]["current_support.status"] = "supported"
        return self._json_message(result)


class LocalizationFailureGateway(ChatGateway):
    def localize(self, explanations):
        self.calls.append("localization deliberately unavailable")
        return self._json_message({"translations": {}})


class EvidenceOnlyGateway(ChatGateway):
    def analyze(self, messages, tools):
        if "\nPhase: report\n" in messages[0]["content"]:
            self.calls.append("report deliberately invalid")
            return {"role": "assistant", "content": "invalid JSON"}
        return super().analyze(messages, tools)


class DesktopReliability(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = cls.enterClassContext(sync_playwright())
        cls.browser = cls.playwright.chromium.launch(channel="chrome", headless=True)
        cls.addClassCleanup(cls.browser.close)
        print(f"Chrome {cls.browser.version} · 1440 × 900")

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.directory = Path(directory)
        self.db = self.directory / "runs.sqlite3"
        self.context = self.browser.new_context(viewport={"width": 1440, "height": 900}, locale="en-US")
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(8000)
        self.js_errors = []
        self.page.on("pageerror", lambda error: self.js_errors.append(str(error)))
        self.pending = set()
        self.page.on("request", lambda request: self.pending.add(request) if request.url.startswith("http") else None)
        self.page.on("requestfinished", lambda request: self.pending.discard(request))
        self.page.on("requestfailed", lambda request: self.pending.discard(request))

    @contextmanager
    def serve(self, **options):
        settings = Settings(db_path=self.db, **options)
        with live_http(create_app(settings)) as url:
            self.url = url
            try:
                yield
            finally:
                # Close page subscriptions before requesting Uvicorn's graceful shutdown.
                if not self.page.is_closed():
                    self.page.goto("about:blank")

    def goto(self, path="/"):
        self.page.goto(self.url + path)
        expect(self.page.locator("html")).to_have_attribute("data-dhub-ready", "true")

    def send(self, message):
        self.page.locator("#chat-input").fill(message)
        self.page.locator("#chat-send").click()
        return self.page.locator(".chat-turn").last

    def create_report(self, locale="en"):
        if locale != "en":
            self.page.locator("#ui-locale").select_option(locale)
        self.page.locator("#fill-offline-example").click()
        with self.page.expect_response(lambda res: res.url.endswith("/api/runs") and res.request.method == "POST") as received:
            self.page.locator("#submit").click()
        return received.value

    def screenshot(self, name):
        output = os.environ.get("DHUB_BROWSER_OUTPUT")
        if output:
            path = Path(output) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            self.page.screenshot(path=str(path))

    def stored(self):
        return self.page.evaluate("(key) => JSON.parse(localStorage.getItem(key))", SESSION_KEY)

    def assert_no_overflow(self):
        self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def export_report(self):
        """Download the shown report as HTML and JSON, returning names, text and HTTP requests made meanwhile."""
        # History refreshes and replay requests from opening the run must settle before recording starts.
        quiet = 0
        for _ in range(80):
            self.page.wait_for_timeout(100)
            quiet = 0 if self.pending else quiet + 1
            if quiet == 3:
                break
        self.assertEqual(quiet, 3, "page requests did not settle before export")
        requests = []

        def record(request):
            if request.url.startswith("http"):
                requests.append(request.url)

        self.page.on("request", record)
        files = {}
        for file_format in ("html", "json"):
            self.page.locator("#report-export").click()
            with self.page.expect_download() as received:
                self.page.locator(f'#report-export-menu [data-format="{file_format}"]').click()
            download = received.value
            files[file_format] = (download.suggested_filename, Path(download.path()).read_text(encoding="utf-8"))
            expect(self.page.locator("#report-export-menu")).to_be_hidden()
        self.page.remove_listener("request", record)
        return files, requests

    def open_export(self, html, name="report.html"):
        """Open an exported file from disk in a new tab and report every request and script error it causes."""
        path = self.directory / name
        path.write_text(html, encoding="utf-8")
        page = self.context.new_page()
        page.set_default_timeout(8000)
        activity = {"requests": [], "errors": [], "dialogs": []}
        page.on("request", lambda request: activity["requests"].append(request.url))
        page.on("pageerror", lambda error: activity["errors"].append(str(error)))
        page.on("console", lambda message: activity["errors"].append(message.text) if message.type == "error" else None)
        page.on("dialog", lambda dialog: (activity["dialogs"].append(dialog.message), dialog.dismiss()))
        page.goto(path.as_uri())
        self.addCleanup(page.close)
        return page, activity, path.as_uri()

    def assert_static_export(self, page, activity, uri):
        self.assertEqual(activity["requests"], [uri])
        self.assertEqual(activity["errors"], [])
        self.assertEqual(activity["dialogs"], [])
        expect(page.locator("script, button, iframe, img, link")).to_have_count(0)
        self.assertFalse(page.evaluate("""() => [...document.querySelectorAll('*')].some(node =>
            [...node.attributes].some(({ name }) => name.startsWith('on') || name.startsWith('data-')))"""))
        self.assertTrue(page.evaluate("[...document.querySelectorAll('details')].every(panel => panel.open)"))
        self.assertTrue(page.evaluate("""() => [...document.querySelectorAll('a[href]')].every(link =>
            link.getAttribute('href').startsWith('#') ? document.querySelector(link.getAttribute('href'))?.matches('.evidence-item')
              : /^https?:$/.test(new URL(link.href).protocol))"""))
        self.assertEqual(page.evaluate("getComputedStyle(document.documentElement).backgroundColor"), "rgb(242, 244, 247)")
        expect(page.locator("body")).not_to_contain_text("View Tool Call")
        expect(page.locator("body")).not_to_contain_text("查看工具调用")
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))

    def test_chat_classifies_fetch_http_invalid_ndjson_eof_and_agent_errors(self):
        with self.serve():
            self.goto("/chat")
            for mode, code, category in (
                ("fetch", "FETCH_FAILED", "Network"),
                ("http422", "VALIDATION_ERROR", "HTTP request"),
                ("http500", "HTTP_500", "HTTP request"),
                ("badline", "INVALID_EVENT_JSON", "Stream protocol"),
                ("eof", "STREAM_EOF", "Stream protocol"),
                ("agent", "gateway_http", "Agent or model"),
            ):
                with self.subTest(mode=mode):
                    def inject(route):
                        payload = route.request.post_data_json
                        if mode == "fetch":
                            route.abort("connectionfailed")
                        elif mode == "http422":
                            route.continue_(post_data={**payload, "history": [{"user": "a", "assistant": "中" * 12001}]})
                        elif mode == "http500":
                            route.fulfill(status=500, body="Proxy error")
                        elif mode == "badline":
                            route.fulfill(status=200, content_type="application/x-ndjson",
                                          headers={"X-DHub-Request-ID": payload["request_id"]}, body="{invalid}\n")
                        elif mode == "eof":
                            mock_chat(route, [{"type": "chat.status", "status": "queued"}])
                        else:
                            mock_chat(route, [{"type": "chat.error", "status": 502, "error_code": "gateway_http", "category": "agent"}])

                    self.page.route(CHAT_STREAM, inject)
                    question = "  Test " + mode + "  "
                    current = self.send(question)
                    details = current.locator(".technical-details pre")
                    expect(details).to_contain_text(category)
                    expect(details).to_contain_text(code)
                    turn = self.stored()[0]["turns"][-1]
                    self.assertEqual(turn["user"], question)
                    self.assertIn(turn["request_id"], details.text_content())
                    self.assertEqual(turn["issue"]["code"], code)
                    self.assertIn(turn["status"], {"failed", "interrupted"})
                    current.get_by_role("button", name="Reuse question").click()
                    expect(self.page.locator("#chat-input")).to_have_value(question)
                    self.page.unroute(CHAT_STREAM, inject)
            self.page.reload()
            expect(self.page.locator(".chat-turn")).to_have_count(6)
            self.assertFalse(self.js_errors)

    def test_chat_saves_success_before_markdown_failure_and_renders_again_on_reload(self):
        with self.serve():
            markdown = "**Saved Markdown answer**"
            renderer = "**/chat-render/markdown.js"
            self.page.route(renderer, lambda route: route.fulfill(
                content_type="text/javascript", body="export function renderChatReply() { throw new TypeError('fixture renderer'); }",
                headers={"Cache-Control": "no-store"},
            ))
            self.page.route(CHAT_STREAM, lambda route: mock_chat(route, [{"type": "chat.completed", "reply": markdown}]))
            self.goto("/chat")
            answer = self.send("Will the answer save?")
            expect(answer.locator(".chat-display-notice")).to_be_visible()
            expect(answer.locator(".chat-message-assistant")).to_contain_text(markdown)
            self.assertEqual(self.stored()[0]["turns"][0]["status"], "succeeded")
            self.assertEqual(self.stored()[0]["turns"][0]["assistant"], markdown)
            self.assertNotIn("issue", self.stored()[0]["turns"][0])
            self.page.unroute(renderer)
            self.page.reload()
            expect(self.page.locator(".chat-markdown strong")).to_have_text("Saved Markdown answer")
            expect(self.page.locator(".chat-display-notice")).to_be_hidden()

    def test_failed_answer_replays_plan_trace_and_evidence_and_keeps_main_diagnostic(self):
        online = LLMConfig(provider="openai_chat", model="synthetic")
        with patch("dhub.agents.runtime.create_client", return_value=FinalReplyFailure()), self.serve(llm=online):
            self.goto("/chat")
            self.page.locator("#ui-locale").select_option("zh-CN")
            current = self.send("核对 Frequency Cap 豁免。")
            expect(current.locator(".chat-turn-status")).to_contain_text("Agent 未能完成答复")
            expect(current.locator(".chat-message-assistant")).to_have_count(0)
            expect(current.locator(".chat-sources")).to_be_visible()
            self.screenshot("chat-failure-evidence.png")
            self.page.reload()
            current = self.page.locator(".chat-turn")
            expect(current.locator(".plan-progress")).to_contain_text("v3")
            expect(current.locator(".trace-error").last).to_contain_text("gateway_http")
            current.locator(".chat-sources > summary").click()
            current.locator(".chat-sources .evidence-item > summary").click()
            expect(current.locator(".chat-sources .evidence-item pre")).not_to_be_empty()
            current.locator(".chat-sources button").click()
            expect(current.locator(".trace-highlight")).to_contain_text("read_document")
            self.assert_no_overflow()
            self.assertFalse(self.js_errors)

    def test_quota_and_security_failures_preserve_old_records_and_legacy_key(self):
        with self.serve():
            for failure, text in (("QuotaExceededError", "storage is full"), ("SecurityError", "storage is blocked")):
                with self.subTest(failure=failure):
                    page = self.context.new_page()
                    page.add_init_script(f"""(() => {{
                      const localKey = {json.dumps(SESSION_KEY)}, old = "old";
                      const prior = JSON.stringify([{{id: old, title: "Old durable session", turns: [{{user:"Old", assistant:"Old reply"}}]}}]);
                      const set = Storage.prototype.setItem;
                      set.call(localStorage, localKey, prior);
                      set.call(sessionStorage, {json.dumps(LEGACY_KEY)}, JSON.stringify([{{user:"Legacy", assistant:"Legacy reply"}}]));
                      set.call(sessionStorage, {json.dumps(ACTIVE_KEY)}, old);
                      Storage.prototype.setItem = function(key, value) {{
                        if (this === localStorage && key === localKey) throw new DOMException("synthetic", "{failure}");
                        return set.call(this, key, value);
                      }};
                    }})();""")
                    page.goto(self.url + "/chat")
                    expect(page.locator("#chat-storage")).to_contain_text(text)
                    before = page.evaluate("(key) => localStorage.getItem(key)", SESSION_KEY)
                    page.locator("#new-chat").click()
                    page.locator("#chat-input").fill("A memory-only question")
                    page.locator("#chat-send").click()
                    expect(page.locator(".chat-message-assistant")).to_be_visible()
                    self.assertEqual(page.evaluate("(key) => localStorage.getItem(key)", SESSION_KEY), before)
                    self.assertIsNotNone(page.evaluate("(key) => sessionStorage.getItem(key)", LEGACY_KEY))
                    expect(page.get_by_role("button", name=re.compile("Old durable session"))).to_be_visible()
                    page.reload()
                    expect(page.locator("#chat-history")).not_to_contain_text("A memory-only question")
                    page.close()

    def test_switch_and_refresh_live_chat_preserve_question_and_exclude_unfinished_turns(self):
        release = Event()

        def held(*_args):
            release.wait(8)
            return "Late answer"

        with patch("dhub.analyzer.answer_chat", side_effect=held), self.serve(stream_heartbeat_seconds=0.08):
            try:
                self.page.add_init_script(f"""(() => {{
                  if (localStorage.getItem({json.dumps(SESSION_KEY)}) === null) {{
                    localStorage.setItem({json.dumps(SESSION_KEY)}, JSON.stringify([
                      {{id:"prior", title:"Prior session", turns:[{{user:"Prior",assistant:"Saved earlier"}}]}}
                    ]));
                    sessionStorage.setItem({json.dumps(ACTIVE_KEY)}, "prior");
                  }}
                }})();""")
                self.goto("/chat")
                live = self.send("Unfinished question")
                expect(live.locator(".chat-turn-status")).to_contain_text("agent is working")
                self.page.wait_for_function("(key) => JSON.parse(localStorage.getItem(key))[0].turns.at(-1).status === 'running'",
                                            arg=SESSION_KEY, timeout=2500)
                self.page.locator("#new-chat").click()
                expect(self.page.locator("#chat-empty")).to_be_visible()
                self.page.get_by_role("button", name=re.compile("Prior session")).click()
                expect(self.page.locator(".chat-message-assistant")).to_contain_text("Saved earlier")
                self.page.reload()
                expect(self.page.locator(".chat-turn").last.locator(".chat-turn-status")).to_contain_text("background outcome is unknown")
                self.assertIn("Unfinished question", self.page.locator(".chat-turn").last.text_content())
                submitted = []

                def next_reply(route):
                    submitted.append(route.request.post_data_json["history"])
                    mock_chat(route, [{"type": "chat.completed", "reply": "Follow-up answer"}])

                self.page.route(CHAT_STREAM, next_reply)
                expect(self.send("Follow-up").locator(".chat-message-assistant")).to_contain_text("Follow-up answer")
                self.assertEqual(submitted, [[{"user": "Prior", "assistant": "Saved earlier"}]])
            finally:
                release.set()

    def test_browser_context_limits_keep_full_history_and_allow_8000_astral_characters(self):
        with self.serve():
            self.goto("/chat")
            old = [{"user": "中" * 8000, "assistant": "🦕" * 12000},
                   {"user": "超" * 8001, "assistant": "🦕" * 12001},
                   {"user": "近" * 2000, "assistant": "🦕" * 2000}]
            self.page.evaluate("([key, active, old]) => {"
                               "localStorage.setItem(key, JSON.stringify([{id:'prior',title:'Long history',turns:old}]));"
                               "sessionStorage.setItem(active, 'prior'); }", [SESSION_KEY, ACTIVE_KEY, old])
            self.page.reload()
            proposals = []

            def respond(route):
                proposals.append(route.request.post_data_json)
                mock_chat(route, [{"type": "chat.completed", "reply": "Accepted with bounded context"}])

            self.page.route(CHAT_STREAM, respond)
            self.send("🦕" * 8001)
            expect(self.page.locator("#chat-status")).to_contain_text("8,000")
            self.assertFalse(proposals)
            current = self.send("🦕" * 8000)
            expect(current.locator(".chat-message-assistant")).to_contain_text("Accepted with bounded context")
            expect(current.locator(".chat-turn-status")).to_contain_text("omitted from the model context")
            self.assertEqual(proposals[0]["history"], [old[0], old[2]])
            self.assertEqual(len(proposals[0]["message"]), 8000)
            self.assertEqual(self.page.locator(".chat-message-assistant").nth(1).locator(".chat-markdown p").text_content(), old[1]["assistant"])
            self.assert_no_overflow()

    def test_old_optional_nodes_missing_collapse_and_asset_version_mismatch(self):
        with self.serve():
            self.page.route(self.url + "/", lambda route: transform(route, lambda html: re.sub(
                r'<button[^>]+id="fill-offline-example"[^>]*>.*?</button>', "", html)))
            self.page.route("**/investigation.js", lambda route: transform(route, lambda js: js.replace("collapse() {", "oldCollapse() {")))
            self.goto()
            expect(self.page.locator("#fill-offline-example")).to_have_count(0)
            self.page.locator("#requirement").fill(DEMO_REQUIREMENT)
            self.page.locator("#submit").click()
            expect(self.page.locator("#report .checklist-coverage").first).to_be_visible()
            self.assertFalse(self.js_errors)
            plan = {"version": 1, "goal": "Plan", "tasks": [{"id": "T1", "agent": "domain", "status": "pending", "question": "Read one rule"}]}
            self.page.route(CHAT_STREAM, lambda route: mock_chat(route, [
                {"type": "plan.updated", "plan": plan}, {"type": "chat.completed", "reply": "Saved with old Plan component"},
            ]))
            self.goto("/chat")
            expect(self.send("Try legacy Plan component").locator(".chat-message-assistant")).to_contain_text("Saved with old Plan")
            self.page.unroute(CHAT_STREAM)
            self.page.route(CHAT_STREAM, lambda route: route.continue_(
                headers={**route.request.headers, "x-dhub-asset-build": "older-deployment"}))
            current = self.send("Page stayed open across deploy")
            expect(self.page.locator("#app-init")).to_be_visible()
            expect(current.locator(".technical-details pre")).to_contain_text("ASSET_BUILD_MISMATCH")
            self.assertEqual(self.stored()[0]["turns"][-1]["status"], "failed")

    def test_missing_module_and_legacy_html_display_an_initialization_error(self):
        with self.serve():
            self.page.route("**/chat-history.js", lambda route: route.abort())
            self.page.goto(self.url + "/chat")
            expect(self.page.locator("#app-init")).to_be_visible()
            expect(self.page.locator("#chat-send")).to_be_disabled()
            self.page.unroute("**/chat-history.js")

            def old_html(html):
                html = re.sub(r'<meta name="dhub-asset-build"[^>]*>', "", html)
                html = re.sub(r'<script src="[^"]*/reliability.js" defer></script>', "", html)
                html = re.sub(r'<div class="shell notice" id="app-init".*?</div>', "", html, flags=re.S)
                html = re.sub(r"<script>.*?</script>", "", html, flags=re.S)
                return re.sub(r'/assets/[a-f0-9]+/', "/static/", html)

            self.page.route(self.url + "/", lambda route: transform(route, old_html))
            self.page.goto(self.url + "/")
            expect(self.page.locator("#notice")).to_contain_text("Analysis could not initialize")
            expect(self.page.locator("#submit")).to_be_disabled()

    def test_diagram_frame_and_lazy_vendor_use_the_page_fingerprint(self):
        with self.serve():
            loaded = []
            self.page.on("request", lambda request: loaded.append(urlparse(request.url).path))
            self.page.route(CHAT_STREAM, lambda route: mock_chat(route, [{
                "type": "chat.completed",
                "reply": "```flowchart.js\nst=>start: Start\ne=>end: End\nst->e\n```",
            }]))
            self.goto("/chat")
            build = self.page.request.get(self.url + "/api/health").json()["asset_build"]
            expect(self.send("Show the flow").locator(".chat-diagram img")).to_be_visible(timeout=15000)
            self.assertTrue(all(path.startswith(f"/assets/{build}/") for path in loaded if path.endswith((".js", ".css", ".html"))))
            for name in ("chat-history.js", "chat-render/diagrams.js", "chat-render/frame.html", "chat-render/frame.js",
                         "vendor/flowchart-1.18.1.bundle.min.js"):
                self.assertIn(f"/assets/{build}/{name}", loaded)
            self.assertFalse(self.js_errors)

    def test_report_queue_remains_single_after_chat_browser_disconnect(self):
        release = Event()

        def held(*_args):
            release.wait(8)
            return "Late answer"

        with patch("dhub.analyzer.answer_chat", side_effect=held), self.serve(stream_heartbeat_seconds=0.08, queue_wait_seconds=6):
            try:
                chat = self.context.new_page()
                chat.goto(self.url + "/chat")
                chat.locator("#chat-input").fill("Hold the shared worker")
                chat.locator("#chat-send").click()
                expect(chat.locator(".chat-turn-status")).to_contain_text("agent is working")
                self.goto()
                created = self.create_report().json()
                self.assertEqual(created["status"], "queued")
                expect(self.page.locator("#run-status")).to_have_text("Queued")
                expect(self.page.locator("#report")).to_contain_text("Waiting in the task queue")
                expect(self.page.locator("#submit")).to_be_disabled()
                expect(self.page.locator("#report-export")).to_be_disabled()
                chat.close()
                run_path = self.url + "/api/runs/" + created["run_id"]
                self.assertEqual(self.page.request.get(run_path).json()["status"], "queued")
                self.assertEqual(self.page.request.get(run_path + "/events").json()["events"], [])
                self.screenshot("report-queued.png")
                release.set()
                expect(self.page.locator("#run-status")).to_have_text("Completed")
                expect(self.page.locator("#report-export")).to_be_enabled()
                expect(self.page.locator("#run-timing")).to_contain_text("Queue wait")
                expect(self.page.locator("#report .checklist-coverage").first).to_be_visible()
                self.assertEqual(len(self.page.request.get(self.url + "/api/runs").json()["runs"]), 1)
                self.assertFalse(self.js_errors)
            finally:
                release.set()

    def test_report_rejected_budget_in_chinese_without_ghost_run(self):
        with self.serve(run_timeout=60, llm=LLMConfig(provider="openai_chat", model="synthetic")):
            self.goto()
            response = self.create_report("zh-CN")
            self.assertEqual(response.status, 422)
            expect(self.page.locator("#notice")).to_contain_text("报告时间设置不允许提交")
            expect(self.page.locator("#notice pre")).to_contain_text("报告需要预留 100 秒。总时限 60 秒")
            expect(self.page.locator("#run-status")).to_be_hidden()
            expect(self.page.locator("#submit")).to_be_enabled()
            self.assertEqual(self.page.request.get(self.url + "/api/runs").json()["runs"], [])

    def test_report_display_retry_and_replay_keep_cursor_and_no_duplicate_trace(self):
        with self.serve():
            with httpx.Client(base_url=self.url, trust_env=False, timeout=8) as client:
                run_id = client.post("/api/runs", json={"requirement": DEMO_REQUIREMENT}).json()["run_id"]
                events = [json.loads(line) for line in client.get(f"/api/runs/{run_id}/stream").iter_lines()]
            stream_requests = []
            first_plan = next(i for i, event in enumerate(events) if event["type"] == "plan.updated")
            report_script = "**/report-view.js"
            self.page.route(report_script, lambda route: transform(route, lambda js: js.replace(
                '  const content = document.createDocumentFragment();',
                '  if (!window.__allowReport) throw new Error("fixture render");\n  const content = document.createDocumentFragment();',
            )))
            self.page.route("**/investigation.js", lambda route: transform(route, lambda js: js.replace(
                "        if (!panel.parentElement) host.append(panel);",
                '        if (!window.__allowPlan) throw new Error("fixture plan");\n        if (!panel.parentElement) host.append(panel);',
            )))

            def replay(route):
                after = int(parse_qs(urlparse(route.request.url).query)["after_seq"][0])
                stream_requests.append(after)
                if len(stream_requests) == 1:
                    batches = events[:first_plan + 1]
                elif len(stream_requests) == 2:
                    # The second response repeats a committed row and ends at an idle interruption.
                    batches = events[after - 1:first_plan + 2] + [{"type": "heartbeat", "run_id": run_id}]
                else:
                    batches = events[after - 1:]
                route.fulfill(status=200, content_type="application/x-ndjson", body=ndjson(batches))

            self.page.route(RUN_STREAM, replay)
            self.goto("/?run=" + run_id)
            expect(self.page.locator("#run-status")).to_have_text("Completed")
            expect(self.page.locator("#notice")).to_contain_text("could not be displayed")
            self.assertFalse(stream_requests)
            self.page.evaluate("window.__allowReport = true")
            self.page.get_by_role("button", name="Retry loading this run").click()
            expect(self.page.locator("#report .checklist-coverage").first).to_be_visible()
            expect(self.page.locator("#notice")).to_contain_text("could not be displayed")
            self.assertEqual(stream_requests, [0])
            self.page.evaluate("window.__allowPlan = true")
            self.page.get_by_role("button", name="Retry loading this run").click()
            last_plan = [event for event in events if event["type"] == "plan.updated"][-1]
            expect(self.page.locator(".plan-progress")).to_contain_text(f'v{last_plan["plan"]["version"]}')
            expect(self.page.locator("#notice")).to_be_hidden()
            self.assertEqual(stream_requests, [0, events[first_plan - 1]["seq"], events[first_plan + 1]["seq"]])
            ids = {event["span_id"] for event in events
                   if event["type"].startswith(("agent.", "tool.")) or event["type"] in {"phase.issue", "llm.finished"}}
            expect(self.page.locator("#trace .trace-row")).to_have_count(len(ids))
            self.assertFalse(self.js_errors)

    def test_report_protocol_error_has_manual_retry_and_no_automatic_requests(self):
        with self.serve():
            attempts = []

            def invalid(route):
                attempts.append(route.request.url)
                route.fulfill(status=200, content_type="application/x-ndjson", body="invalid\n")

            self.page.route(RUN_STREAM, invalid)
            self.goto()
            created = self.create_report().json()
            expect(self.page.locator("#notice pre")).to_contain_text("INVALID_EVENT_JSON")
            self.page.wait_for_timeout(610)
            self.assertEqual(len(attempts), 1)
            self.assertTrue(all(created["run_id"] in url for url in attempts))
            self.page.unroute(RUN_STREAM, invalid)

            def dropped(route):
                attempts.append(route.request.url)
                route.abort("connectionfailed")

            self.page.route(RUN_STREAM, dropped)
            self.page.get_by_role("button", name="Retry loading this run").click()
            expect(self.page.locator("#notice pre")).to_contain_text("FETCH_FAILED")
            expect(self.page.locator("#notice")).to_contain_text("Run replay stopped", timeout=8000)
            self.assertEqual(len(attempts), 5)  # One protocol failure, then an initial fetch and three transient retries.
            self.page.unroute(RUN_STREAM, dropped)
            self.page.get_by_role("button", name="Retry loading this run").click()
            expect(self.page.locator("#report .checklist-coverage").first).to_be_visible()

    def test_offline_chinese_english_and_report_replay_on_desktop(self):
        with self.serve():
            self.goto()
            english = self.create_report().json()["run_id"]
            expect(self.page.locator("#run-status")).to_have_text("Completed")
            expect(self.page.locator(".checklist-coverage").first).to_be_visible()
            chinese = self.create_report("zh-CN").json()["run_id"]
            expect(self.page.locator("#run-status")).to_have_text("已完成")
            expect(self.page.locator("#report-language")).to_contain_text("简体中文")
            expect(self.page.locator("#report [lang=zh-CN]").first).to_be_visible()
            self.page.reload()
            expect(self.page.locator(".checklist-coverage").first).to_be_visible()
            expect(self.page.locator("#run-id")).to_contain_text(chinese)
            self.page.locator("#history > summary").click()
            self.page.locator(f'[data-run-id="{english}"]').click()
            expect(self.page.locator("#report-language")).to_contain_text("English")
            self.assert_no_overflow()
            self.assertFalse(self.js_errors)
            self.screenshot("report-offline-history.png")

    def test_report_export_follows_the_shown_run_and_opens_offline(self):
        with self.serve():
            self.goto()
            expect(self.page.locator("#report-export")).to_be_disabled()
            english = self.create_report().json()["run_id"]
            expect(self.page.locator("#run-status")).to_have_text("Completed")
            chinese = self.create_report("zh-CN").json()["run_id"]
            expect(self.page.locator("#run-status")).to_have_text("已完成")
            expect(self.page.locator("#report-export")).to_have_text("下载报告")
            reports = {run_id: self.page.request.get(self.url + "/api/runs/" + run_id).json()["report"]
                       for run_id in (english, chinese)}
            self.page.locator("#report-export").click()
            expect(self.page.locator("#report-export-menu")).to_be_visible()
            self.screenshot("report-export-menu.png")
            self.page.keyboard.press("Escape")
            expect(self.page.locator("#report-export-menu")).to_be_hidden()
            expect(self.page.locator("#report-export")).to_be_focused()

            exported, requests = {}, []
            for run_id, action in ((chinese, None), (chinese, "reload"), (english, "history")):
                if action == "reload":
                    self.page.reload()
                elif action == "history":
                    self.page.locator("#history > summary").click()
                    self.page.locator(f'[data-run-id="{run_id}"]').click()
                expect(self.page.locator("#run-id")).to_contain_text(run_id)
                expect(self.page.locator("#report-export")).to_be_enabled()
                files, made = self.export_report()
                requests += made
                self.assertEqual(files["html"][0], f"dhub-impact-{run_id}.html")
                self.assertEqual(files["json"][0], f"dhub-impact-{run_id}.json")
                self.assertEqual(json.loads(files["json"][1]), reports[run_id])
                exported[run_id] = files["html"][1], self.page.locator("#report-language").text_content()
            self.assertEqual(requests, [])
            self.assertEqual(len(self.page.request.get(self.url + "/api/runs").json()["runs"]), 2)
            self.assertFalse(self.js_errors)

        for run_id, (html, language) in exported.items():
            with self.subTest(run_id=run_id):
                report = reports[run_id]
                page, activity, uri = self.open_export(html, run_id + ".html")
                self.assert_static_export(page, activity, uri)
                expect(page.locator("h1")).to_have_text("Impact Report")
                expect(page.locator(".report-language")).to_have_text(language)
                expect(page.locator(".run-id")).to_contain_text(run_id)
                expect(page.locator(".checklist-coverage").first).to_be_visible()
                expect(page.locator(".evidence-item").first).to_be_visible()
                expect(page.locator(".lead")).to_have_text(report["summary"])
                self.assertGreater(page.locator("a.evidence-link").count(), 0)
                expect(page.locator("body")).not_to_contain_text("Investigation Trace")
                if run_id == chinese:
                    expect(page.locator("html")).to_have_attribute("lang", "zh-CN")
                    expect(page.locator(".report-language")).to_have_text("报告语言 · 简体中文")
                    expect(page.locator(".panel-body [lang=zh-CN]").first).to_be_visible()
                    self.assertRegex(page.locator(".lead").text_content(), "[一-鿿]")
                    if os.environ.get("DHUB_BROWSER_OUTPUT"):
                        page.screenshot(path=str(Path(os.environ["DHUB_BROWSER_OUTPUT"]) / "report-export-offline.png"))

    def test_report_export_escapes_markup_keeps_legacy_reports_and_requires_a_report(self):
        markup = '<script>window.__xss = 1</script><img src=x onerror="window.__xss = 2">'
        legacy = {
            "summary": "Legacy " + markup,
            "impact_items": [{"id": "I1", "target": "<b>Target</b>", "reason": markup, "evidence_ids": ["E1", "E2"]}],
            "evidence": [
                {"evidence_id": "E1", "source_type": "document", "title": "<svg onload=alert(1)>", "excerpt": "</pre>" + markup,
                 "source_url": "javascript:alert(1)", "tool_span_id": "tool-1"},
                {"evidence_id": "E2", "source_type": "document", "title": "Saved page",
                 "source_url": "https://confluence.example.invalid/page", "tool_span_id": "tool-2"},
            ],
        }
        store = RunStore(self.db)
        legacy_id = store.create_run("Old request " + markup, "demo")
        store.start_run(legacy_id)
        store.finish_run(legacy_id, "succeeded", legacy, None)
        failed_id = store.create_run("No report", "demo")
        store.start_run(failed_id)
        store.finish_run(failed_id, "failed", None, "The analysis did not produce a report.", "ANALYSIS_FAILED")
        with self.serve():
            self.goto("/?run=" + failed_id)
            expect(self.page.locator("#report")).to_contain_text("This run has no report.")
            expect(self.page.locator("#report-export")).to_be_disabled()
            self.goto("/?run=" + legacy_id)
            expect(self.page.locator("#report .lead")).to_have_text(legacy["summary"])
            files, requests = self.export_report()
            self.assertEqual(requests, [])
            self.assertEqual(json.loads(files["json"][1]), legacy)
            self.assertIsNone(self.page.evaluate("window.__xss"))
            self.assertFalse(self.js_errors)

        self.assertNotIn("<script>window", files["html"][1])
        page, activity, uri = self.open_export(files["html"][1])
        self.assert_static_export(page, activity, uri)
        self.assertIsNone(page.evaluate("window.__xss"))
        expect(page.locator("h1")).to_have_text("Impact Report")
        expect(page.locator(".lead")).to_have_text(legacy["summary"])
        expect(page.locator(".evidence-item pre")).to_have_text("</pre>" + markup)
        expect(page.locator(".evidence-item summary").first).to_contain_text("<svg onload=alert(1)>")
        expect(page.locator(".evidence-actions a")).to_have_count(1)
        expect(page.locator(".evidence-actions a")).to_have_attribute("href", "https://confluence.example.invalid/page")
        expect(page.locator("a.evidence-link")).to_have_text(["Evidence E1", "Evidence E2"])

    def test_simulated_gateway_english_chinese_fallback_and_evidence_only(self):
        for gateway_type, locale, expected in (
            (ChatGateway, "en", "completed"),
            (IncompleteLocalizationGateway, "zh-CN", "completed"),
            (LocalizationFailureGateway, "zh-CN", "completed"),
            (EvidenceOnlyGateway, "en", "evidence_only"),
            (EvidenceOnlyGateway, "zh-CN", "evidence_only"),
        ):
            with self.subTest(gateway=gateway_type.__name__, locale=locale), gateway_type() as gateway:
                cfg = LLMConfig(provider="openai_chat", base_url="http://localhost/v1",
                                model="test-model", api_key="test-token", max_tokens=1234)

                def complete(request):
                    try:
                        reply = gateway.complete(request.url.path, request.headers.get("Authorization"), json.loads(request.content))
                        return httpx.Response(200, json={"choices": [{"message": reply}], "usage": {"total_tokens": 5}})
                    except (AssertionError, KeyError, ValueError, TypeError) as error:
                        gateway.errors.append(str(error))
                        return httpx.Response(500, json={"error": "Fixture reply failed"})

                provider = OpenAIChat(cfg, transport=httpx.MockTransport(complete))
                with patch("dhub.agents.runtime.create_client", return_value=provider), self.serve(llm=cfg):
                    self.goto()
                    self.page.locator("#ui-locale").select_option(locale)
                    run_id = self.create_report(locale).json()["run_id"]
                    expect(self.page.locator("#run-status")).to_have_text("部分完成" if locale == "zh-CN" else "Partial", timeout=20000)
                    evidence = self.page.locator("#report .evidence-item").first
                    expect(evidence).to_be_visible()
                    evidence.locator("summary").click()
                    evidence.locator(".evidence-actions button").click()
                    trace_target = self.page.locator("#trace .trace-highlight")
                    expect(trace_target).to_be_visible()
                    expect(trace_target.locator(":scope > summary")).to_be_focused()
                    run = self.page.request.get(self.url + "/api/runs/" + run_id).json()
                    report = run["report"]
                    self.assertEqual(report["report_status"], expected)
                    self.page.reload()
                    expect(self.page.locator("#report .evidence-item").first).to_be_visible()
                    files, requests = self.export_report()
                    self.assertEqual(requests, [])
                    self.assertEqual(json.loads(files["json"][1]), report)
                    notices = self.page.locator("#report .notice > span").all_text_contents()
                    page, activity, uri = self.open_export(files["html"][1], f"{gateway_type.__name__}-{locale}.html")
                    self.assert_static_export(page, activity, uri)
                    expect(page.locator("h1")).to_have_text(self.page.locator("#report-title").text_content())
                    expect(page.locator(".report-language")).to_have_text(self.page.locator("#report-language").text_content())
                    self.assertEqual(page.locator(".notice > span").all_text_contents(), notices)
                    if gateway_type is LocalizationFailureGateway:
                        self.assertIn("中文报告生成失败。此处显示已校验的英文评估结果。", notices)
                    elif expected == "evidence_only":
                        self.assertTrue(any("评估未完成" in text or "did not complete" in text for text in notices))
                        expect(page.locator(".checklist-coverage")).to_have_count(0)
                    page.close()
                    if gateway_type is LocalizationFailureGateway:
                        self.assertEqual(report["localization_status"], "failed")
                        expect(self.page.locator("#report-language")).to_contain_text("English")
                        expect(self.page.locator("#report")).to_contain_text("Gateway-generated impact report")
                        self.screenshot("report-chinese-fallback.png")
                    elif expected == "evidence_only":
                        expect(self.page.locator("#report-title")).to_have_text("调查结果" if locale == "zh-CN" else "Investigation Result")
                        if locale == "zh-CN":
                            expect(self.page.locator("#report")).to_contain_text("需求与当前支持情况")
                            expect(self.page.locator("#report")).to_contain_text("调查发现")
                        expect(self.page.locator(".checklist-coverage")).to_have_count(0)
                    else:
                        canonical = report["canonical_assessment"]
                        self.assertEqual(canonical["normalized_requirement"], DEMO_REQUIREMENT)
                        self.assertEqual(canonical["requirement_summary"], "Outbound SMS frequency cap change")
                        expect(self.page.locator(".checklist-coverage").first).to_be_visible()
                        if locale == "zh-CN":
                            self.assertEqual(run["requirement"], DEMO_REQUIREMENT_ZH)
                            self.assertEqual(report["localization_status"], "complete")
                            self.assertEqual(report["requirement_summary"], "Outbound `SMS` 频控变更")
                            self.assertEqual(report["summary"], canonical["summary"])
                            self.assertEqual(report["current_support"]["status"], "change_required")
                            expect(self.page.locator("#report-language")).to_contain_text("简体中文")
                            expect(self.page.locator("#report")).to_contain_text(report["requirement_summary"])
                            expect(self.page.locator("#report")).to_contain_text(canonical["summary"])
                        else:
                            self.assertEqual(report["localization_status"], "not_applicable")
                            self.assertEqual(report["requirement_summary"], canonical["requirement_summary"])
                    self.assertEqual(gateway.errors, [])
                    self.assert_no_overflow()
        self.assertFalse(self.js_errors)

    def test_report_trace_collapses_real_subtree_and_restores_evidence_focus_after_replay(self):
        with self.serve():
            self.goto()
            run_id = self.create_report().json()["run_id"]
            expect(self.page.locator("#run-status")).to_have_text("Completed")
            domain = self.page.locator('#trace .role-domain[data-kind="agent"]').first
            tools = domain.locator(':scope > .trace-children > [data-kind="tool"]')
            expect(tools).to_have_count(4)
            self.assertFalse(domain.evaluate("el => el.open"))
            expect(tools.first).to_be_hidden()
            domain.locator(":scope > summary").click()
            for row in tools.all():
                expect(row).to_be_visible()
            domain.locator(":scope > summary").click()
            expect(tools.last).to_be_hidden()
            self.page.locator("#ui-locale").select_option("zh-CN")
            expect(domain.locator(":scope > summary")).to_contain_text("核对业务规则")
            expect(tools.first).to_be_hidden()
            self.page.reload()
            expect(self.page.locator("#run-id")).to_contain_text(run_id)
            expect(tools).to_have_count(4)
            evidence = self.page.locator("#report .evidence-item").first
            evidence.locator(":scope > summary").click()
            evidence.locator(".evidence-actions button").click()
            target = domain.locator(".trace-highlight")
            expect(target.locator(":scope > summary")).to_contain_text("read_document")
            expect(target.locator(":scope > summary")).to_be_focused()
            self.assertTrue(target.evaluate("el => { for (let n = el; n; n = n.parentElement.closest('details')) "
                                            "if (!n.open) return false; return true; }"))
            self.assert_no_overflow()
            self.assertFalse(self.js_errors)
            self.screenshot("report-trace-tree.png")

    def test_live_trace_reparents_children_and_keeps_manual_state(self):
        with self.serve():
            self.goto()
            self.page.evaluate("""() => {
              const host = document.createElement('section');
              host.id = 'trace-fixture';
              const list = document.createElement('div');
              const count = document.createElement('span');
              host.append(count, list);
              document.body.prepend(host);
              window.tree = createTraceView(list, count);
              const push = e => tree.render(e);
              push({type:'tool.finished', span_id:'grandchild', parent_span_id:'tool-parent', tool_name:'read_document',
                    agent_id:'domain', status:'succeeded', output_summary:{evidence_ids:['E1']}});
              push({type:'tool.started', span_id:'tool-parent', parent_span_id:'task', tool_name:'search_documents',
                    agent_id:'domain', status:'running'});
              push({type:'tool.finished', span_id:'missing-child', parent_span_id:'unknown', tool_name:'get_document_metadata',
                    status:'succeeded'});
              push({type:'agent.started', span_id:'task', parent_span_id:'root', stage:'Check business rules',
                    agent_id:'domain', status:'running'});
              push({type:'agent.started', span_id:'root', parent_span_id:'run', stage:'Analyze change request',
                    agent_id:'main', status:'running'});
            }""")
            host = self.page.locator("#trace-fixture")
            task = host.locator('[data-span-id="root"] > .trace-children > [data-span-id="task"]')
            grandchild = task.locator('[data-span-id="tool-parent"] > .trace-children > [data-span-id="grandchild"]')
            expect(grandchild).to_be_visible()
            expect(host.locator(':scope > div > [data-span-id="missing-child"]')).to_be_visible()
            task.locator(":scope > summary").click()
            expect(grandchild).to_be_hidden()
            self.page.evaluate("""() => {
              tree.render({type:'tool.finished', span_id:'tool-parent', parent_span_id:'task',
                           tool_name:'search_documents', agent_id:'domain', status:'failed', error_code:'fixture_failure'});
              tree.render({type:'agent.finished', span_id:'task', parent_span_id:'root', agent_id:'domain', status:'partial'});
              tree.render({type:'tool.started', span_id:'grandchild', parent_span_id:'tool-parent', tool_name:'read_document'});
            }""")
            expect(grandchild).to_have_count(1)
            expect(grandchild).to_be_hidden()
            self.page.locator("#ui-locale").select_option("zh-CN")
            self.page.evaluate("tree.localize()")
            expect(task.locator(":scope > summary")).to_contain_text("核对业务规则")
            expect(grandchild).to_be_hidden()
            self.assertTrue(self.page.evaluate("tree.focusEvidence('E1')"))
            expect(grandchild.locator(":scope > summary")).to_be_focused()
            expect(grandchild.locator(":scope > summary")).to_contain_text("已完成")
            expect(task.locator('[data-span-id="tool-parent"] > summary')).to_contain_text("fixture_failure")
            self.assertFalse(self.js_errors)

    def test_chat_model_diagnostics_are_grouped_and_survive_refresh(self):
        with self.serve():
            self.goto("/chat")
            self.page.route(CHAT_STREAM, lambda route: mock_chat(route, [
                {"type": "agent.started", "span_id": "main", "parent_span_id": "chat", "status": "running",
                 "agent_id": "main", "stage": "Chat"},
                {"type": "llm.finished", "span_id": "llm", "parent_span_id": "main", "status": "succeeded",
                 "agent_id": "main", "phase": "investigation", "elapsed_ms": 710,
                 "input_summary": {"provider": "openai_chat", "model": "fixture", "output_token_limit": 32768, "operation": "model turn"},
                 "output_summary": {"usage": {"input": 80, "output": 16, "total": 96, "reasoning": 0}, "finish_reason": "stop"}},
                {"type": "agent.finished", "span_id": "main", "parent_span_id": "chat", "status": "succeeded", "agent_id": "main"},
                {"type": "chat.completed", "reply": "The cap applies to eligible campaigns."},
            ]))
            turn = self.send("Explain the cap")
            expect(turn).to_contain_text("The cap applies to eligible campaigns.")
            self.page.reload()
            turn = self.page.locator(".chat-turn").last
            turn.locator(".chat-steps > summary").click()
            group = turn.locator('[data-span-id="main"] > .trace-children > .trace-model-group')
            expect(group.locator(":scope > summary")).to_have_text("1 model call")
            row = group.locator('[data-span-id="llm"]')
            expect(row).to_be_hidden()
            group.locator(":scope > summary").click()
            row.locator(":scope > summary").click()
            expect(row).to_contain_text("32768")
            expect(row).to_contain_text("Reasoning tokens")
            expect(row).to_contain_text("Unavailable")
            expect(row).to_contain_text("stop")
            self.page.locator("#ui-locale").select_option("zh-CN")
            expect(group.locator(":scope > summary")).to_have_text("1 次模型调用")
            expect(row.locator(".trace-model-details")).to_be_visible()
            expect(row.locator(".trace-model-details dd").first).to_have_text("调查")
            expect(row).to_contain_text("输出 Token 上限")
            expect(turn.locator('[data-span-id="main"] > .trace-detail')).to_be_hidden()
            self.assertFalse(self.js_errors)
            self.screenshot("chat-model-diagnostics.png")
