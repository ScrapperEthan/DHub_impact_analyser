"""Model message helpers: prompt loading, JSON encoding and parsing, token usage and length-stop errors."""

import json
from pathlib import Path

from ..llm import LLMError
from ..llm.types import LIMIT_CODES, ChatResult

PROMPT_DIR = Path(__file__).parent.parent / "prompts"
OUTPUT_LENGTH_CODES = {"output_token_limit", "ambiguous_token_limit", "token_limit"}


def load_system_prompt(*names: str) -> str:
    return "\n\n".join(
        (PROMPT_DIR / filename).read_text(encoding="utf-8").strip()
        for filename in ("common.md", "glossary.md", *names)
    )


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def json_object(content: str | None) -> dict:
    text = (content or "").strip()
    if text.startswith("```") and text.endswith("```") and "\n" in text:
        text = text.split("\n", 1)[1][:-3].strip()
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        raise LLMError("The model did not return a valid JSON object.", code="invalid_json") from None
    if not isinstance(value, dict):
        raise LLMError("The model response must be a JSON object.", code="invalid_json")
    return value


def token_usage(usage: dict) -> dict[str, int]:
    """Normalise Chat Completions and Responses usage fields when the gateway reports them."""
    if not isinstance(usage, dict):
        return {}
    details = [usage[key] for key in ("completion_tokens_details", "output_tokens_details")
               if isinstance(usage.get(key), dict)]
    fields = {
        "input": (usage.get("prompt_tokens"), usage.get("input_tokens")),
        "output": (usage.get("completion_tokens"), usage.get("output_tokens")),
        "total": (usage.get("total_tokens"),),
        "reasoning": (usage.get("reasoning_tokens"), *(item.get("reasoning_tokens") for item in details)),
    }
    counts = {}
    for name, candidates in fields.items():
        value = next((item for item in candidates if type(item) is int and item >= 0), None)
        if value is not None:
            counts[name] = value
    return counts


def response_limit_error(result: ChatResult, usage: dict[str, int], limit: int) -> LLMError:
    reason = result.incomplete_reason or result.finish_reason
    code = LIMIT_CODES.get(reason) if isinstance(reason, str) else None
    if code is None:
        if reason is None:
            code = "token_limit"  # Older adapters only report the truncation flag.
        elif reason == "length" and usage.get("output", 0) >= limit:
            code = "output_token_limit"
        else:
            code = "ambiguous_token_limit"
    return LLMError({
        "context_limit": "The request exceeded the model context window.",
        "output_token_limit": "The model response reached its output token limit.",
        "ambiguous_token_limit": "The gateway stopped at a length limit without identifying output or context as the cause.",
        "token_limit": "The model adapter reported a truncated response.",
    }[code], code=code)
