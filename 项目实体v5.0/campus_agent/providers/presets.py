"""Provider presets served to the model settings UI.

Only OpenCode Go has been verified end to end in this project. Other entries
are editable templates, not compatibility guarantees.
"""
from __future__ import annotations

from .credentials import GO_MODEL, GO_URL, get_setting

PRESETS: list[dict] = [
    {
        "id": "opencode-go",
        "name": "OpenCode Go",
        "base_url": GO_URL,
        "default_model": GO_MODEL,
        "api_key_env": "OPENCODE_GO_API_KEY",
        "requires_key": True,
        "verified": True,
        "verified_at": "2026-12-16",
        "note": "已用真实 Function Calling 链路实测",
    },
    {
        "id": "deepseek",
        "name": "DeepSeek 官方",
        "base_url": "https://api.deepseek.com",
        "default_model": "deepseek-flash",
        "api_key_env": "DEEPSEEK_API_KEY",
        "requires_key": True,
        "verified": False,
        "verified_at": None,
        "note": "OpenAI 兼容模板，未实测",
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "",
        "api_key_env": "OPENAI_API_KEY",
        "requires_key": True,
        "verified": False,
        "verified_at": None,
        "note": "OpenAI 兼容模板，未实测",
    },
    {
        "id": "qwen",
        "name": "通义千问",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "api_key_env": "DASHSCOPE_API_KEY",
        "requires_key": True,
        "verified": False,
        "verified_at": None,
        "note": "OpenAI 兼容模板，未实测",
    },
    {
        "id": "siliconflow",
        "name": "硅基流动",
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "",
        "api_key_env": "SILICONFLOW_API_KEY",
        "requires_key": True,
        "verified": False,
        "verified_at": None,
        "note": "OpenAI 兼容模板，未实测",
    },
    {
        "id": "zhipu",
        "name": "智谱 GLM",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4-flash",
        "api_key_env": "ZHIPU_API_KEY",
        "requires_key": True,
        "verified": False,
        "verified_at": None,
        "note": "OpenAI 兼容模板，未实测",
    },
    {
        "id": "volcengine",
        "name": "火山引擎方舟",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "default_model": "",
        "api_key_env": "ARK_API_KEY",
        "requires_key": True,
        "verified": False,
        "verified_at": None,
        "note": "OpenAI 兼容模板，未实测；模型名按控制台接入点填写",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "",
        "api_key_env": "OPENROUTER_API_KEY",
        "requires_key": True,
        "verified": False,
        "verified_at": None,
        "note": "OpenAI 兼容模板，未实测",
    },
    {
        "id": "ollama",
        "name": "Ollama 本地",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "",
        "api_key_env": "",
        "requires_key": False,
        "verified": False,
        "verified_at": None,
        "note": "本地 OpenAI 兼容接口模板，未实测",
    },
    {
        "id": "custom",
        "name": "自定义兼容接口",
        "base_url": "",
        "default_model": "",
        "api_key_env": "",
        "requires_key": False,
        "verified": False,
        "verified_at": None,
        "note": "自定义 Base URL、模型名与密钥",
    },
]

_PRESET_BY_ID = {item["id"]: item for item in PRESETS}


def list_presets() -> list[dict]:
    return [dict(item) for item in PRESETS]


def get_preset(provider_id: str) -> dict | None:
    item = _PRESET_BY_ID.get(provider_id)
    return dict(item) if item else None


def normalize_base_url(base_url: str) -> str:
    return (base_url or "").strip().rstrip("/")


def env_key_for(provider_id: str, base_url: str) -> str:
    """Return an environment key only for that preset's canonical address."""
    preset = _PRESET_BY_ID.get(provider_id)
    if not preset or not preset.get("api_key_env"):
        return ""
    if normalize_base_url(preset["base_url"]) != normalize_base_url(base_url):
        return ""
    return get_setting(preset["api_key_env"])
