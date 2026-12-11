"""Settings from defaults, an optional YAML file, and RUNWAY_* environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any, Mapping

import yaml

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8787
    # Budget-aware parts: the whole answer must fit in max_tokens.
    finish: bool = True
    # Share of max_tokens for the first part; later parts get what is left.
    first_share_percent: int = 50
    # Maximum number of answer parts per request (the plan call is extra).
    max_steps: int = 4
    # Plan the answer first: one short call that lists the points with a word budget each.
    plan: bool = True
    # Share of max_tokens for the plan (5-40).
    plan_percent: int = 15
    anthropic_url: str = "https://api.anthropic.com"
    openai_url: str = "https://api.openai.com/v1"
    log_file: str | None = "runway.log.jsonl"

    def validate(self) -> None:
        if not 10 <= self.first_share_percent <= 90:
            raise ValueError("first_share_percent must be between 10 and 90")
        if not 2 <= self.max_steps <= 10:
            raise ValueError("max_steps must be between 2 and 10")
        if not 5 <= self.plan_percent <= 40:
            raise ValueError("plan_percent must be between 5 and 40")
        if not 1 <= self.port <= 65535:
            raise ValueError("port must be between 1 and 65535")


_ENV_KEYS = {
    "RUNWAY_HOST": "host",
    "RUNWAY_PORT": "port",
    "RUNWAY_FINISH": "finish",
    "RUNWAY_FIRST_SHARE_PERCENT": "first_share_percent",
    "RUNWAY_MAX_STEPS": "max_steps",
    "RUNWAY_PLAN": "plan",
    "RUNWAY_PLAN_PERCENT": "plan_percent",
    "RUNWAY_ANTHROPIC_URL": "anthropic_url",
    "RUNWAY_OPENAI_URL": "openai_url",
    "RUNWAY_LOG_FILE": "log_file",
}


def _coerce(name: str, value: Any) -> Any:
    default = getattr(Settings(), name)
    if name == "log_file":
        return None if value in (None, "", False) else str(value)
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise ValueError(f"{name}: expected a boolean, got {value!r}")
    if isinstance(default, int):
        return int(value)
    return str(value)


def load_dotenv_file(path: str | Path = ".env") -> None:
    """Read KEY=VALUE lines into os.environ. Existing variables are never overridden."""
    file = Path(path)
    if not file.is_file():
        return
    for raw in file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def load_settings(path: str | None = None, env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env
    known = {f.name for f in fields(Settings)}

    config_path = path or env.get("RUNWAY_CONFIG")
    if config_path is None and Path("runway.yaml").exists():
        config_path = "runway.yaml"

    values: dict[str, Any] = {}
    if config_path:
        with open(config_path, encoding="utf-8") as fh:
            loaded = yaml.safe_load(fh) or {}
        for key, value in loaded.items():
            if key not in known:
                raise ValueError(f"unknown setting in {config_path}: {key}")
            values[key] = value

    for env_key, name in _ENV_KEYS.items():
        if env_key in env:
            values[name] = env[env_key]

    settings = Settings()
    for name, value in values.items():
        setattr(settings, name, _coerce(name, value))
    settings.validate()
    return settings
