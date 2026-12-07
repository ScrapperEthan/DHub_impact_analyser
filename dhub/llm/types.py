"""The common model interface and result types."""

from dataclasses import dataclass
from typing import Protocol


class LLMError(RuntimeError):
    def __init__(self, message: str, *, code: str = "model_error"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ChatResult:
    message: dict
    usage: dict
    truncated: bool = False


class ChatClient(Protocol):
    def chat(
        self, messages: list[dict], tools: list[dict] | None = None, temperature: float = 0, *, timeout: float
    ) -> ChatResult: ...
