"""Present the same grounded assessment using English or Chinese prose."""

import re
from collections import Counter
from collections.abc import Callable
from copy import deepcopy

from .impact import Report, ground_report
from .locale import ReportLocale, chinese_limitation, fixed_chinese_explanation

LANGUAGE_POLICY = "english-checklist-v1"

# A leaf authorizes an explanation. All other fields are copied from the assessment.
_EXPLANATIONS = {
    "requirement_summary": None,
    "summary": None,
    "assumptions": [None],
    "current_support": {"reason": None},
    "impact_items": [{"reason": None}],
    "regression_scenarios": [{"name": None, "given": None, "when": None, "before": None, "proposed": None}],
    "coverage": [None],
    "open_questions": [None],
    "checklist_assessment": {
        "requirement_info": {"scope": None},
        "radar": [{"reason": None}],
        "modules": [{
            "checks": [{"conclusion": None, "scope": None}],
            "coverage": {"conclusion": None, "scope": [None], "gaps": [None]},
        }],
        "scope_summary": {
            field: [{"reason": None}] for field in ("subsystems", "environments", "storage", "configuration")
        },
        "open_questions": [{"question": None, "resolution": None}],
        "dependencies": [{"question": None, "resolution": None}],
    },
}
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]")
_PROTECTED = re.compile(
    r"`[^`]+`|\"[^\"\n]+\"|“[^”\n]+”"
    r"|(?<![A-Za-z0-9_])(?:[A-Z][A-Z0-9_]*-\d+|[EPST]\d+|[A-Z][A-Z0-9_]{1,})"
    r"(?![A-Za-z0-9_])|(?<![A-Za-z0-9])\d+(?:[.:-]\d+)*(?:%|％)?(?![A-Za-z0-9])"
    r"|[A-Za-z0-9_./-]+\.(?:py|java|json|sql|ya?ml|js)(?![A-Za-z0-9_])"
)


def _fields(value, layout, path=()):
    if layout is None:
        if isinstance(value, str) and value.strip():
            yield path, value
    elif isinstance(layout, list):
        for index, item in enumerate(value):
            yield from _fields(item, layout[0], (*path, index))
    else:
        for key, child in layout.items():
            if key in value and value[key] is not None:
                yield from _fields(value[key], child, (*path, key))


def _path_key(path: tuple) -> str:
    return ".".join(map(str, path))


def _known_path(path: object, value: dict) -> bool:
    if not isinstance(path, str) or len(path) > 120:
        return False
    # Only echo paths present in the frozen assessment, never arbitrary keys from the model.
    for part in path.split("."):
        if isinstance(value, dict) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isascii() and part.isdecimal() and int(part) < len(value):
            value = value[int(part)]
        else:
            return False
    return True


class LocalizationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _validate_translation(path: str, source: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LocalizationError("invalid_schema", f"{path}: Expected a non-empty translation.")
    if re.search(r"[a-z]{2,}", source) and not _HAN.search(value):
        raise LocalizationError("localization_language", f"{path}: Expected Simplified Chinese text.")
    if Counter(_PROTECTED.findall(source)) != Counter(_PROTECTED.findall(value)):
        raise LocalizationError("localization_literals", f"{path}: Keep the original IDs, identifiers, and literal numbers.")
    return value.strip()


def render_assessment(
    canonical: dict, locale: ReportLocale, *,
    translate: Callable[[dict[str, str]], dict[str, str]] | None = None,
    fixed: dict[str, str] | None = None,
    localization_failed: bool = False,
    check_deadline: Callable[[], None] | None = None,
) -> dict:
    # Evidence is shared by both presentations and stored once for this run.
    assessment = {key: value for key, value in canonical.items() if key != "evidence"}
    presentation = deepcopy(assessment)
    explanation_locale = "en"
    if locale == "zh-CN" and not localization_failed:
        fields = dict(_fields(assessment, _EXPLANATIONS))
        fixed = fixed or {}
        resolved = {}
        pending = {}
        for path, english in fields.items():
            if check_deadline:
                check_deadline()
            known = fixed.get(english) or fixed_chinese_explanation(english)
            if known:
                resolved[path] = known
            else:
                pending[_path_key(path)] = english
        if pending:
            if translate is None:
                raise LocalizationError("localization_unavailable", "Chinese explanations are unavailable for this assessment.")
            translated = translate(pending)
            if not isinstance(translated, dict):
                raise LocalizationError("invalid_schema", "Return a translations object.")
            if translated.keys() != pending.keys():
                missing = sorted(pending.keys() - translated.keys())
                extra = translated.keys() - pending.keys()
                detail = f" Missing ({len(missing)}): {', '.join(missing[:3])}." if missing else ""
                if extra:
                    known = sorted(path for path in extra if _known_path(path, assessment))[:3]
                    detail += f" Unexpected paths: {len(extra)}." + (f" Affected fields: {', '.join(known)}." if known else "")
                raise LocalizationError("localization_paths", "Translation paths did not match." + detail)
            for path, english in fields.items():
                if path not in resolved:
                    if check_deadline:
                        check_deadline()
                    key = _path_key(path)
                    resolved[path] = _validate_translation(key, english, translated[key])
        for path, text in resolved.items():
            parent = presentation
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = text
        explanation_locale = "zh-CN"

    if check_deadline:
        check_deadline()
    return {
        **presentation,
        "evidence": canonical["evidence"],
        "language_policy": LANGUAGE_POLICY,
        "explanation_locale": explanation_locale,
        "localization_status": "failed" if localization_failed else "complete",
        "canonical_assessment": assessment,
    }


def render_unassessed(
    requirement: str, normalized: str | None, locale: ReportLocale, evidence: dict[str, dict],
    limits: list[str], *, investigation_status: str, issue: dict | None = None,
) -> dict:
    count = len(evidence)
    draft = Report(
        requirement_summary="See the original request.",
        summary=("This run gathered partial evidence. See the sources and trace for details."
                 if count else "This run found no traceable document or code evidence."),
        coverage=[f"Evidence records read · {count}."],
        open_questions=limits,
    )
    presentation = ground_report(draft, evidence, requirement=requirement)
    if locale == "zh-CN":
        for path, english in _fields(presentation, _EXPLANATIONS):
            if text := (fixed_chinese_explanation(english) or chinese_limitation(english)):
                parent = presentation
                for key in path[:-1]:
                    parent = parent[key]
                parent[path[-1]] = text
    return {
        **presentation, "normalized_requirement": normalized,
        "language_policy": LANGUAGE_POLICY, "explanation_locale": locale, "localization_status": "not_applicable",
        "investigation_status": investigation_status, "report_status": "evidence_only" if count else "failed",
        **({"report_issue": issue} if issue else {}),
    }
