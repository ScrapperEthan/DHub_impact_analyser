"""Validate generated investigation text and search queries."""

import re
from unicodedata import name

from ...sources.utils import SourceError

_CODE_REFERENCE = re.compile(r"`[^\s`]+`")


def has_non_latin_letters(text: str, *, allow_code_references: bool = False) -> bool:
    if allow_code_references:
        text = _CODE_REFERENCE.sub("", text)
    return not text.isascii() and any(
        char.isalpha() and "LATIN" not in name(char, "") for char in text
    )


def require_english_text(text: str) -> str:
    if has_non_latin_letters(text, allow_code_references=True):
        raise ValueError("Write investigation text in English. Mark exact code identifiers with backticks.")
    return text


def require_english_query(query: str, *, code: bool = False, identifier: bool = False) -> None:
    if identifier and query.isidentifier():
        return
    if has_non_latin_letters(query, allow_code_references=code):
        message = "Use English search terms or an exact source identifier." if code else (
            "Use English Confluence keywords. Translate the business concept before searching."
        )
        raise SourceError("english_query_required", message)


def has_non_english_prose(value, *, verbatim_fields: frozenset[str]) -> bool:
    """Skip explicitly verbatim metadata while checking generated strings in JSON."""
    if isinstance(value, str):
        return has_non_latin_letters(value, allow_code_references=True)
    if isinstance(value, list):
        return any(has_non_english_prose(item, verbatim_fields=verbatim_fields) for item in value)
    if isinstance(value, dict):
        return any(
            has_non_latin_letters(key) or has_non_english_prose(item, verbatim_fields=verbatim_fields)
            for key, item in value.items() if key not in verbatim_fields
        )
    return False
