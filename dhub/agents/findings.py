"""Compact the investigators' structured findings for assignment and report handoff."""

import re
from collections.abc import Callable


FINDING_SECTIONS = frozenset({
    "rules", "conflicts", "code_hints", "implementations", "dependencies", "configurations", "existing_tests",
    "coverage", "open_questions", "evidence_ids", "findings",
})
FINDING_FIELDS = FINDING_SECTIONS | {
    "conclusion", "summary", "description", "rule", "scope", "status", "conditions", "exceptions", "identifiers", "gaps",
    "business_terms", "possible_identifiers", "config_keys", "suspected_modules", "path", "symbol", "test_name",
    "page_id", "section_id", "repo_id", "commit_sha", "version", "start_line", "end_line",
}
MAX_FINDING_ITEMS = 12
MAX_FINDING_TEXT = 360
DEFAULT_PRIOR_FINDINGS = 4
EVIDENCE_LOCATOR_FIELDS = (
    "evidence_id", "source_type", "agent", "task_id", "tool_span_id", "title", "page_id", "version", "feature_drop",
    "section", "section_id", "repo_id", "branch", "commit_sha", "path", "start_line", "end_line", "offset", "end_offset",
    "column_offset", "end_column_offset", "line_truncated", "truncated", "redacted",
)


def evidence_locator(entry: dict, safe_text: Callable[[str, int], str]) -> dict:
    return {
        key: safe_text(entry[key], 500) if isinstance(entry[key], str) else entry[key]
        for key in EVIDENCE_LOCATOR_FIELDS if entry.get(key) is not None
    }


def compact_finding(
    raw: dict, evidence: dict[str, dict], safe_text: Callable[[str, int], str],
) -> dict:
    source = [" ".join(entry["excerpt"].split()) for entry in evidence.values()]
    evidence_ids: dict[str, None] = {}
    omitted_detail = False

    def clean(key: str, value, depth: int = 0):
        nonlocal omitted_detail
        if key == "evidence_ids":
            if not isinstance(value, list):
                return None
            ids = list(dict.fromkeys(item for item in value if isinstance(item, str) and item in evidence))
            evidence_ids.update(dict.fromkeys(ids))
            return ids
        if isinstance(value, str):
            value = value.strip()
            if not value:
                return None
            single_line = " ".join(value.split())
            source_copy = len(single_line) >= 64 and any(single_line in excerpt for excerpt in source)
            if source_copy or len(value) > MAX_FINDING_TEXT or len(value.splitlines()) > 1 or "```" in value:
                omitted_detail = True
                return None
            return safe_text(value, MAX_FINDING_TEXT)
        if type(value) is int and key in {"version", "start_line", "end_line"}:
            return value
        if depth < 3 and isinstance(value, list):
            omitted_detail |= len(value) > MAX_FINDING_ITEMS
            return [item for child in value[:MAX_FINDING_ITEMS] if (item := clean(key, child, depth + 1)) is not None and item != {}]
        if depth < 3 and isinstance(value, dict):
            return {name: item for name, child in value.items()
                    if name in FINDING_FIELDS and (item := clean(name, child, depth + 1)) is not None}
        return None

    body = {key: item for key, value in raw.items() if key in FINDING_SECTIONS and (item := clean(key, value)) is not None}
    if "open_questions" in body or omitted_detail:
        gaps = body.get("open_questions", [])
        body["open_questions"] = [gap for gap in (gaps if isinstance(gaps, list) else [gaps]) if isinstance(gap, str)]
        if omitted_detail:
            body["open_questions"].append("Some details exceeded the findings format. Review the cited evidence for the omitted detail.")
    # These summaries come from runtime tool execution, after model-supplied copies are removed.
    body.update({key: raw[key] for key in ("retrieval_coverage", "tool_errors") if key in raw})
    return {**body, "evidence_ids": list(evidence_ids)}


def relevant_findings(findings: list[dict], task: dict) -> list[dict]:
    words = set(re.findall(r"[a-z0-9_]{3,}", task["question"].casefold())) - {
        "and", "the", "for", "what", "how", "with", "find", "verify", "check", "locate", "from", "which",
    }
    task_id = task.get("task_id")

    def score(finding: dict) -> tuple[bool, int]:
        terms = set(re.findall(r"[a-z0-9_]{3,}", str(finding).casefold()))
        return task_id is not None and finding["task_id"] == task_id, len(terms & words)

    ranked = sorted(((score(row), row) for row in reversed(findings)), key=lambda pair: pair[0], reverse=True)
    related = [row for relevance, row in ranked if any(relevance)]
    return related[:DEFAULT_PRIOR_FINDINGS] if related else [row for _, row in ranked[:1]]
