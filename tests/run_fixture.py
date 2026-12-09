"""Submit Report runs through the HTTP API and check that their Trace supports the report evidence."""

import time

from dhub.reports.demo import DEMO_REQUIREMENT


class ReportRunMixin:
    """Mix into a unittest.TestCase that drives a TestClient."""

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
