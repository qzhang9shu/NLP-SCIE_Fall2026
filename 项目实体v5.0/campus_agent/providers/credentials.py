"""Local settings and provider-neutral model configuration.

Secrets come from process environment, the project .env file (session-only
with the web settings UI), never from another provider's settings.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"
GO_URL = "https://opencode.ai/inference/go/v1"
GO_MODEL = "deepseek-v4.1-flash"


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    model: str
    api_key: str = field(repr=False, default="")
    provider: str = "custom"
    timeout_s: float = 60.0
    temperature: float | None = None
    max_tokens: int | None = None


def read_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    if not ENV_FILE.is_file():
        return values
    try:
        lines = ENV_FILE.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return values
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key, sep, value = stripped.partition("=")
        if not sep:
            continue
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def get_setting(name: str, default: str = "") -> str:
    env_value = os.environ.get(name)
    if env_value is not None and env_value.strip():
        return env_value.strip()
    return read_env_file().get(name, default).strip()


def load_config() -> ModelConfig:
    """Default CLI configuration: OpenCode Go from environment or .env."""
    url = get_setting("OPENCODE_GO_BASE_URL", GO_URL).rstrip("/")
    if url != GO_URL:
        raise ValueError("OpenCode Go 地址不匹配，请使用独立配置。")
    return ModelConfig(
        provider="opencode-go",
        base_url=url,
        model=get_setting("OPENCODE_GO_MODEL") or GO_MODEL,
        api_key=get_setting("OPENCODE_GO_API_KEY"),
    )
