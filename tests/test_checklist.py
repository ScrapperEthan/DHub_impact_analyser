import unittest

from pydantic import ValidationError

from dhub.reports.checklist import CHECKLIST_SCHEMA_VERSION
from dhub.reports.impact import Report, ground_report


def check(check_id, role, question, **values):
    return {
        "check_id": check_id, "role": role, "question": question,
        "scope": "Synthetic project scope", "conclusion": "Review the cited sources for this scope.", **values,
    }


def assess(modules, *, requirement="", evidence=(), spans=()):
    report = Report.model_validate({
        "requirement_summary": "Change request", "summary": "Grounded report",
        "checklist_assessment": {"modules": modules},
    })
    registered = {evidence_id: {"evidence_id": evidence_id} for evidence_id in evidence}
    return ground_report(report, registered, requirement=requirement, investigation_spans=set(spans))["checklist_assessment"]


class DynamicChecklistTest(unittest.TestCase):
    def test_single_check_keeps_all_domains_without_guideline_rows(self):
        configured = check(
            "M01-DEV-KEY", "Dev", "Does the changed default affect new campaigns?", status="impacted", evidence_ids=["E1"],
        )
        assessment = assess([{"module_id": "M01", "checks": [configured]}], evidence=["E1"])
        self.assertEqual((assessment["schema_version"], assessment["template_version"]), (CHECKLIST_SCHEMA_VERSION, "v1-dynamic-1"))
        self.assertEqual([row["module_id"] for row in assessment["modules"]], [f"M0{i}" for i in range(1, 8)])
        first, *omitted = assessment["modules"]
        row, = first["checks"]
        self.assertEqual((row["check_id"], row["question"], row["role"]), (configured["check_id"], configured["question"], "Dev"))
        self.assertEqual((first["check_count"], first["reviewed_count"], first["status"]), (1, 1, "impacted"))
        self.assertEqual(first["coverage"]["unreviewed_roles"], ["BA", "QA"])
        for module in omitted:
            self.assertEqual((module["status"], module["assessment_stage"], module["check_count"]), ("unknown", "unassessed", 0))
            self.assertEqual(module["checks"], [])
            self.assertEqual(module["coverage"]["unreviewed_roles"], ["BA", "Dev", "QA"])

    def test_distinct_checks_preserve_all_six_statuses_and_partial_coverage(self):
        rows = [
            check("M05-BA-OUTBOUND", "BA", "Will Outbound lose the exemption?", status="impacted", evidence_ids=["E1"]),
            check("M05-BA-INBOUND", "BA", "Is Inbound in the direct change scope?", status="not_applicable",
                  requirement_quote="Only Outbound is in scope."),
            check("M05-DEV-SHARED", "Dev", "Could the shared code path affect Inbound?", status="potential",
                  evidence_ids=["E9"], investigation_span_ids=["tool-1"]),
            check("M05-DEV-DEPLOYED", "Dev", "Which version is deployed?", investigation_span_ids=["tool-2", "missing-span"]),
            check("M05-QA-MARKETING", "QA", "Will Marketing still use the same cap?", status="not_impacted", evidence_ids=["E2"]),
            check("M05-QA-TIMEZONE", "QA", "Which local timezone controls the cap reset?", conclusion="Check the reset configuration."),
        ]
        assessment = assess([{"module_id": "M05", "checks": rows, "coverage": {"gaps": ["The deployed version is unavailable."]}}],
                            requirement="Only Outbound is in scope.", evidence=["E1", "E2"], spans=["tool-1", "tool-2"])
        module = assessment["modules"][4]
        self.assertEqual([row["check_id"] for row in module["checks"]], [row["check_id"] for row in rows])
        self.assertEqual([(row["status"], row["assessment_stage"]) for row in module["checks"]], [
            ("impacted", "reviewed"), ("not_applicable", "reviewed"), ("potential", "reviewed"),
            ("unknown", "reviewed"), ("not_impacted", "reviewed"), ("unknown", "unassessed"),
        ])
        self.assertEqual((module["status"], module["check_count"], module["reviewed_count"]), ("impacted", 6, 5))
        self.assertEqual(module["coverage"]["gaps"], ["The deployed version is unavailable."])
        self.assertEqual(module["coverage"]["evidence_ids"], ["E1", "E2"])
        self.assertEqual(module["coverage"]["investigation_span_ids"], ["tool-1", "tool-2"])
        self.assertEqual(module["checks"][-1]["conclusion"], "Check the reset configuration.")

    def test_radar_uses_grounded_coverage_when_there_are_no_checklist_items(self):
        assessment = assess([
            {"module_id": "M01", "coverage": {"status": "not_impacted", "scope": ["Synthetic configuration loader"],
                                             "evidence_ids": ["E1"], "reviewed_roles": ["Dev"]}},
            {"module_id": "M02", "coverage": {"status": "impacted", "scope": ["Unverified workflow"],
                                             "evidence_ids": ["E99"], "investigation_span_ids": ["foreign"], "reviewed_roles": ["BA"]}},
            {"module_id": "M04", "coverage": {"scope": ["Simulation rules lookup"],
                                             "gaps": ["The rules page was unavailable."], "investigation_span_ids": ["tool-4"]}},
        ], evidence=["E1"], spans=["tool-4"])
        self.assertEqual([(row["status"], row["assessment_stage"], row["reviewed_count"]) for row in assessment["radar"]], [
            ("not_impacted", "reviewed", 0), ("unknown", "unassessed", 0),
            ("unknown", "unassessed", 0), ("unknown", "reviewed", 0),
        ])
        self.assertEqual(assessment["modules"][0]["coverage"]["unreviewed_roles"], ["BA", "QA"])
        self.assertEqual(assessment["modules"][1]["coverage"]["scope"], [])
        self.assertEqual(assessment["modules"][1]["coverage"]["evidence_ids"], [])
        self.assertTrue(assessment["radar"][3]["has_coverage_gaps"])
        self.assertEqual(assessment["modules"][3]["coverage"]["gaps"], ["The rules page was unavailable."])

    def test_unsupported_potential_is_not_promoted_and_item_count_is_unbounded_by_guidelines(self):
        rows = [check(f"M01-DEV-KEY-{n}", "Dev", f"Could config key {n} affect deployment?", status="potential",
                      evidence_ids=["E99"], investigation_span_ids=["missing-span"]) for n in range(23)]
        module = assess([{"module_id": "M01", "checks": rows}])["modules"][0]
        self.assertEqual([row["check_id"] for row in module["checks"]], [row["check_id"] for row in rows])
        self.assertEqual((module["check_count"], module["reviewed_count"]), (23, 0))
        self.assertTrue(all(row["status"] == "unknown" and row["assessment_stage"] == "unassessed" for row in module["checks"]))

    def test_duplicate_check_ids_and_invalid_domain_prefixes_are_rejected(self):
        row = check("M01-DEV-KEY", "Dev", "Which override affects Outbound?")
        for module, checks in (("M01", [row, row]), ("M05", [row])):
            with self.subTest(module=module), self.assertRaisesRegex(ValidationError, "check ID must be unique"):
                assess([{"module_id": module, "checks": checks}])


if __name__ == "__main__":
    unittest.main()
