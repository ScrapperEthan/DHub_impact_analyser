"""Load project settings from YAML, .env and process variables."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

from .model import DEFAULT_OUTPUT_TOKEN_LIMIT, LLMConfig

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = Path(__file__).with_name("settings.yaml")
MAX_RUN_TIMEOUT = 3600
DEFAULT_RUN_TIMEOUT = 600
DEFAULT_REPORT_RESERVE = 60
DEFAULT_LOCALIZATION_RESERVE = 40
DEFAULT_CODE_READ_MAX_CHARS = 10_000
DEFAULT_QUEUE_MAX_PENDING = 8
DEFAULT_QUEUE_WAIT_SECONDS = 120
DEFAULT_STREAM_HEARTBEAT_SECONDS = 12


def _read_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ValueError(f"Cannot read YAML settings from {path}.") from None
    if data is None:
        return {}
    if not isinstance(data, dict) or (data.get("llm") is not None and not isinstance(data["llm"], dict)):
        raise ValueError("YAML settings and the llm section must be mappings.")
    return data


def _settings_data(custom_path: str) -> dict:
    defaults = _read_yaml(DEFAULT_CONFIG)
    if not custom_path:
        return defaults
    overrides = _read_yaml(ROOT / custom_path)
    return {
        **defaults, **overrides, "llm": {**(defaults.get("llm") or {}), **(overrides.get("llm") or {})},
    }


def _text(value, default: str = "") -> str:
    return default if value is None else str(value).strip()


@dataclass(frozen=True)
class Settings:
    data_mode: str = "demo"
    db_path: Path = ROOT / ".local" / "runs.sqlite3"
    manifest_path: Path | None = None
    repositories: list[dict] = field(default_factory=list)
    codegraph_adapter: str = ""
    run_timeout: float = DEFAULT_RUN_TIMEOUT
    llm: LLMConfig = field(default_factory=LLMConfig)
    code_read_max_chars: int = DEFAULT_CODE_READ_MAX_CHARS
    report_reserved_seconds: float = DEFAULT_REPORT_RESERVE
    localization_reserved_seconds: float = DEFAULT_LOCALIZATION_RESERVE
    queue_max_pending: int = DEFAULT_QUEUE_MAX_PENDING
    queue_wait_seconds: float = DEFAULT_QUEUE_WAIT_SECONDS
    stream_heartbeat_seconds: float = DEFAULT_STREAM_HEARTBEAT_SECONDS

    def __post_init__(self) -> None:
        if type(self.code_read_max_chars) is not int or self.code_read_max_chars < 1:
            raise ValueError("DHUB_CODE_READ_MAX_CHARS must be a positive integer")
        if not 0 < self.run_timeout <= MAX_RUN_TIMEOUT:
            raise ValueError(f"DHUB_RUN_TIMEOUT must be greater than 0 and at most {MAX_RUN_TIMEOUT} seconds")
        if type(self.queue_max_pending) is not int or self.queue_max_pending < 1:
            raise ValueError("DHUB_QUEUE_MAX_PENDING must be a positive integer")
        for name, value in (
            ("DHUB_REPORT_RESERVED_SECONDS", self.report_reserved_seconds),
            ("DHUB_LOCALIZATION_RESERVED_SECONDS", self.localization_reserved_seconds),
            ("DHUB_QUEUE_WAIT_SECONDS", self.queue_wait_seconds),
            ("DHUB_STREAM_HEARTBEAT_SECONDS", self.stream_heartbeat_seconds),
        ):
            if not 0 < value < float("inf"):
                raise ValueError(f"{name} must be a finite positive number of seconds")

    def report_reserves(self, locale: str | None) -> tuple[float, float]:
        if locale is None or self.llm.provider == "offline":
            return 0.0, 0.0
        localization = self.localization_reserved_seconds if locale == "zh-CN" else 0.0
        if self.report_reserved_seconds + localization >= self.run_timeout:
            raise ValueError(
                f"The report reserves for {locale} must total less than DHUB_RUN_TIMEOUT "
                f"({self.report_reserved_seconds + localization:g}s reserved, {self.run_timeout:g}s total)."
            )
        return self.report_reserved_seconds, localization

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(ROOT / ".env", interpolate=False)
        env = os.environ
        config = _settings_data(env.get("DHUB_CONFIG_FILE", "").strip())
        llm_config = config.get("llm") or {}

        def setting(name: str, field_name: str, default: str = "") -> str:
            return _text(env.get(name, config.get(field_name)), default)

        def llm_value(name: str, default: str = "") -> str:
            return _text(env.get(f"DHUB_LLM_{name}", env.get(f"LLM_{name}", llm_config.get(name.lower()))), default)

        mode = setting("DHUB_DATA_MODE", "data_mode", "demo").lower()
        if mode not in {"demo", "project"}:
            raise ValueError("DHUB_DATA_MODE must be demo or project")
        provider = llm_value("PROVIDER", "offline" if mode == "demo" else "openai_chat").lower()
        if mode == "project" and provider == "offline":
            raise ValueError("Project mode requires a configured LLM provider")
        base_url = llm_value("BASE_URL")
        model = llm_value("MODEL")
        if provider == "openai_chat" and not (base_url and model):
            raise ValueError("Set LLM_BASE_URL and LLM_MODEL for openai_chat")
        if provider == "local_responses" and not model:
            raise ValueError("Set DHUB_LLM_MODEL or LLM_MODEL for local_responses")
        manifest = setting("DHUB_CONFLUENCE_MANIFEST", "confluence_manifest")
        repo_config = setting("DHUB_REPOS_FILE", "repositories_file")
        repositories = []
        if mode == "project" and repo_config:
            config_path = ROOT / repo_config
            repositories = json.loads(config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(repositories, list):
                raise ValueError("DHUB_REPOS_FILE must contain a JSON array")
            ids = set()
            for entry in repositories:
                if not isinstance(entry, dict) or not all(
                    isinstance(entry.get(key), str) and entry[key].strip() for key in ("repo_id", "path")
                ):
                    raise ValueError("Every repository requires a repo_id and path")
                if entry["repo_id"] in ids or not isinstance(entry.get("ref", "HEAD"), str):
                    raise ValueError("Use unique repo_id values and string refs")
                ids.add(entry["repo_id"])
                entry["path"] = str((config_path.parent / entry["path"]).resolve())
        try:
            code_read_max_chars = int(setting(
                "DHUB_CODE_READ_MAX_CHARS", "code_read_max_chars", str(DEFAULT_CODE_READ_MAX_CHARS),
            ))
        except ValueError:
            raise ValueError("DHUB_CODE_READ_MAX_CHARS must be a positive integer") from None
        try:
            queue_max_pending = int(setting("DHUB_QUEUE_MAX_PENDING", "queue_max_pending", str(DEFAULT_QUEUE_MAX_PENDING)))
        except ValueError:
            raise ValueError("DHUB_QUEUE_MAX_PENDING must be a positive integer") from None
        max_tokens = DEFAULT_OUTPUT_TOKEN_LIMIT
        for name, value in (
            ("DHUB_LLM_MAX_TOKENS", env.get("DHUB_LLM_MAX_TOKENS")),
            ("LLM_MAX_TOKENS", env.get("LLM_MAX_TOKENS")),
            ("llm.max_tokens", llm_config.get("max_tokens")),
        ):
            value = _text(value)
            if not value:
                continue
            try:
                max_tokens = int(value)
                if max_tokens < 1:
                    raise ValueError
            except ValueError:
                raise ValueError(f"{name} must be a positive integer") from None
            break

        def seconds(name: str, value: str) -> float:
            try:
                return float(value)
            except ValueError:
                raise ValueError(f"{name} must be a number of seconds") from None

        return cls(
            data_mode=mode,
            db_path=ROOT / str(env.get("DHUB_DB_PATH", config.get("db_path") or ".local/runs.sqlite3")),
            manifest_path=ROOT / manifest if manifest else None,
            repositories=repositories,
            codegraph_adapter=setting("DHUB_CODEGRAPH_ADAPTER", "codegraph_adapter"),
            run_timeout=seconds("DHUB_RUN_TIMEOUT", setting("DHUB_RUN_TIMEOUT", "run_timeout", str(DEFAULT_RUN_TIMEOUT))),
            report_reserved_seconds=seconds("DHUB_REPORT_RESERVED_SECONDS", setting(
                "DHUB_REPORT_RESERVED_SECONDS", "report_reserved_seconds", str(DEFAULT_REPORT_RESERVE),
            )),
            localization_reserved_seconds=seconds("DHUB_LOCALIZATION_RESERVED_SECONDS", setting(
                "DHUB_LOCALIZATION_RESERVED_SECONDS", "localization_reserved_seconds", str(DEFAULT_LOCALIZATION_RESERVE),
            )),
            code_read_max_chars=code_read_max_chars,
            queue_max_pending=queue_max_pending,
            queue_wait_seconds=seconds("DHUB_QUEUE_WAIT_SECONDS", setting(
                "DHUB_QUEUE_WAIT_SECONDS", "queue_wait_seconds", str(DEFAULT_QUEUE_WAIT_SECONDS),
            )),
            stream_heartbeat_seconds=seconds("DHUB_STREAM_HEARTBEAT_SECONDS", setting(
                "DHUB_STREAM_HEARTBEAT_SECONDS", "stream_heartbeat_seconds", str(DEFAULT_STREAM_HEARTBEAT_SECONDS),
            )),
            llm=LLMConfig(
                provider=provider, base_url=base_url, api_key=llm_value("API_KEY"), model=model,
                max_tokens=max_tokens, timeout=seconds("LLM_TIMEOUT", llm_value("TIMEOUT", "60")),
                reasoning_effort=llm_value("REASONING_EFFORT"),
                allow_nonloopback=llm_value("ALLOW_NONLOOPBACK").lower() in {"1", "true", "yes", "on"},
            ),
        )
