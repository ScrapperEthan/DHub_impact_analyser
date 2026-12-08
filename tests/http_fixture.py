"""Loopback HTTP harness and synthetic model used in the reliability tests."""

import json
import socket
from contextlib import contextmanager
from threading import Thread
from time import monotonic, sleep

import uvicorn

from dhub.llm import ChatResult, LLMError


@contextmanager
def live_http(app):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, lifespan="on", log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.02)
            if not server.started:
                raise RuntimeError("Reliability test server did not start")
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(10)
            if thread.is_alive():
                raise RuntimeError("Reliability test server did not stop")


class FinalReplyFailure:
    """Main publishes a plan and delegates a real fixture read before the last call fails."""

    def __init__(self):
        self.main_calls = 0

    def chat(self, messages, tools=None, *, timeout):
        names = {tool["function"]["name"] for tool in tools or []}
        if "read_document" in names and messages[-1]["role"] != "tool":
            return self.call("read_document", {"page_id": "DEMO-FD2", "version": "1", "section": "Phase 5 / Step 18"})
        if "# Conversation" not in messages[0]["content"]:
            evidence = json.loads(messages[-1]["content"])["evidence_ids"]
            content = json.dumps({"coverage": ["Read the original rule"], "evidence_ids": evidence})
            return ChatResult({"role": "assistant", "content": content}, {})
        self.main_calls += 1
        question = "Verify the Frequency Cap exemption for outbound campaigns."
        if self.main_calls == 1:
            return self.call("update_plan", {"goal": "Verify the exemption", "reason": "Read the original rule",
                "tasks": [{"id": "T1", "agent": "domain", "question": question, "status": "pending"}]})
        if self.main_calls == 2:
            return self.call("investigate_domain", {"question": question, "task_id": "T1"})
        raise LLMError("The model gateway returned HTTP 502.", code="gateway_http")

    @staticmethod
    def call(name, arguments):
        return ChatResult({"role": "assistant", "content": None, "tool_calls": [{
            "id": "fixture-" + name, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)},
        }]}, {})
