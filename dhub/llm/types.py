"""The common model interface and result types."""

from dataclasses import dataclass
from typing import Protocol


LIMIT_CODES = {
    "context_length_exceeded": "context_limit",
    "context_window_exceeded": "context_limit",
    "context_limit": "context_limit",
    "max_output_tokens": "output_token_limit",
    "max_tokens": "output_token_limit",
    "output_token_limit": "output_token_limit",
}


class LLMError(RuntimeError):
    def __init__(
        self, message: str, *, code: str = "model_error", usage: dict | None = None, diagnostics: dict | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.usage = usage or {}
        self.diagnostics = diagnostics or {}


@dataclass(frozen=True)
class ChatResult:
    message: dict
    usage: dict
    truncated: bool = False
    finish_reason: str | None = None
    incomplete_reason: str | None = None


class ChatClient(Protocol):
    def chat(
        self, messages: list[dict], tools: list[dict] | None = None, temperature: float = 0, *, timeout: float
    ) -> ChatResult: ...
