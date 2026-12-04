"""Present the same grounded assessment using English or Chinese prose."""

import re
from collections import Counter
from collections.abc import Callable
from copy import deepcopy

from .locale import ReportLocale, fixed_chinese_explanation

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


def _validate_translation(source: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Every explanation must have a non-empty translation.")
    if re.search(r"[a-z]{2,}", source) and not _HAN.search(value):
        raise ValueError("The explanations must be written in Simplified Chinese.")
    if Counter(_PROTECTED.findall(source)) != Counter(_PROTECTED.findall(value)):
        raise ValueError("Keep the original IDs, identifiers, and literal numbers in each explanation.")
    return value.strip()


def render_assessment(
    canonical: dict, locale: ReportLocale, *,
    translate: Callable[[dict[str, str]], dict[str, str]] | None = None,
    fixed: dict[str, str] | None = None,
    localization_failed: bool = False,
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
            known = fixed.get(english) or fixed_chinese_explanation(english)
            if known:
                resolved[path] = known
            else:
                pending[_path_key(path)] = english
        if pending:
            if translate is None:
                raise ValueError("Chinese explanations are unavailable for this assessment.")
            translated = translate(pending)
            if not isinstance(translated, dict) or translated.keys() != pending.keys():
                raise ValueError("Return translations for exactly the supplied explanation paths.")
            for path, english in fields.items():
                if path not in resolved:
                    resolved[path] = _validate_translation(english, translated[_path_key(path)])
        for path, text in resolved.items():
            parent = presentation
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = text
        explanation_locale = "zh-CN"

    return {
        **presentation,
        "evidence": canonical["evidence"],
        "language_policy": LANGUAGE_POLICY,
        "explanation_locale": explanation_locale,
        "localization_status": "failed" if localization_failed else "complete",
        "canonical_assessment": assessment,
    }
