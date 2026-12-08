"""Model gateway settings shared by the LLM providers."""

from dataclasses import dataclass, field


LOCAL_RESPONSES_BASE_URL = "http://127.0.0.1:4141/v1"
DEFAULT_OUTPUT_TOKEN_LIMIT = 32_768


@dataclass(frozen=True)
class LLMConfig:
    provider: str = "offline"
    base_url: str = ""
    api_key: str = field(default="", repr=False)
    model: str = ""
    max_tokens: int = DEFAULT_OUTPUT_TOKEN_LIMIT
    timeout: float = 60
    reasoning_effort: str = ""
    allow_nonloopback: bool = False

    def __post_init__(self) -> None:
        if not 0 < self.timeout <= 600:
            raise ValueError("LLM_TIMEOUT must be greater than 0 and at most 600 seconds")
        if type(self.max_tokens) is not int or self.max_tokens < 1:
            raise ValueError("LLM_MAX_TOKENS must be a positive integer")
