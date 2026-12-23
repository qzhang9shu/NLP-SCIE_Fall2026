"""LLM API 客户端（OpenAI 兼容）：超时 / 重试 / 离线兜底。

约束：不打印 key；异常信息不含 key；所有 requests 异常统一转成 LLMError。
"""
from __future__ import annotations

import requests

import config
from core.settings_repo import load_settings


class LLMError(Exception):
    """LLM 调用统一异常（消息中不含 api_key）。"""


class LLMClient:
    """OpenAI 兼容的 LLM 客户端，延迟读取 settings（支持运行时改配置/测试注入）。"""

    def __init__(self) -> None:
        self._base_url = ""
        self._api_key = ""
        self._model = config.DEFAULT_LLM_MODEL

    def _reload(self) -> None:
        settings = load_settings()
        self._base_url = (settings.llm_base_url or "").rstrip("/")
        if self._base_url.endswith("/chat/completions"):
            self._base_url = self._base_url[: -len("/chat/completions")].rstrip("/")
        self._api_key = settings.llm_api_key or ""
        self._model = settings.llm_model or config.DEFAULT_LLM_MODEL

    def is_available(self) -> bool:
        """无 base_url 或无 api_key 时不可用（调用方走本地兜底）。"""
        self._reload()
        return bool(self._base_url and self._api_key)

    def chat(self, messages: list[dict]) -> str:
        """POST {base_url}/chat/completions，返回首个 choice 的 content。"""
        self._reload()
        if not self.is_available():
            raise LLMError("LLM 未配置：缺少 base_url 或 api_key")

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {"model": self._model, "messages": messages}

        last_exc: Exception | None = None
        for _ in range(config.LLM_MAX_RETRIES + 1):
            try:
                resp = requests.post(
                    url,
                    headers=headers,
                    json=payload,
                    timeout=config.LLM_TIMEOUT_SECONDS,
                )
            except requests.RequestException as exc:
                last_exc = exc
                continue  # 网络/超时错误重试

            if resp.status_code != 200:
                raise LLMError(f"LLM API 返回状态码 {resp.status_code}")

            try:
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise LLMError(f"LLM 响应解析失败：{type(exc).__name__}")

        raise LLMError(f"LLM 调用失败：{type(last_exc).__name__ if last_exc else '未知错误'}")
