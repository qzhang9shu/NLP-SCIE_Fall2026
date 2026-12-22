from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ConfigPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=60)
    base_url: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=200)
    api_key: str | None = Field(default=None, max_length=500)
    timeout_s: float = Field(default=60.0, ge=5, le=120)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, ge=1, le=100000)


class TestConfigPayload(ConfigPayload):
    config_id: str | None = None


class MessagePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(max_length=2000)
    config_id: str
