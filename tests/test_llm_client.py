"""core.llm_client 单测（全部 mock，不发起真实网络请求）。"""
from __future__ import annotations

import pytest
import requests

from core.llm_client import LLMClient, LLMError
from core.models import Settings
from core.settings_repo import save_settings


def _configure_llm(
    tmp_db,
    base_url: str = "https://api.example.com/v1",
    key: str = "sk-test-123",
    model: str = "test-model",
) -> None:
    s = Settings()
    s.llm_base_url = base_url
    s.llm_api_key = key
    s.llm_model = model
    save_settings(s)


class FakeResp:
    def __init__(self, status_code: int, data):
        self.status_code = status_code
        self._data = data

    def json(self):
        return self._data


def _ok(content: str) -> FakeResp:
    return FakeResp(200, {"choices": [{"message": {"content": content}}]})


def test_is_available_false_without_config(tmp_db):
    assert LLMClient().is_available() is False


def test_is_available_true_with_config(tmp_db):
    _configure_llm(tmp_db)
    assert LLMClient().is_available() is True


def test_chat_unavailable_raises_llmerror(tmp_db):
    client = LLMClient()
    assert client.is_available() is False
    with pytest.raises(LLMError):
        client.chat([{"role": "user", "content": "hi"}])


def test_chat_request_body_and_headers(tmp_db, monkeypatch):
    _configure_llm(tmp_db)
    captured = {}

    def fake_post(url, headers, json, timeout):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        captured["timeout"] = timeout
        return _ok("hi")

    monkeypatch.setattr(requests, "post", fake_post)

    result = LLMClient().chat([{"role": "user", "content": "hello"}])
    assert result == "hi"
    assert captured["url"] == "https://api.example.com/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-test-123"
    assert captured["json"]["model"] == "test-model"
    assert captured["json"]["messages"] == [{"role": "user", "content": "hello"}]
    assert captured["timeout"] == 8.0


def test_chat_normalizes_full_chat_completions_url(tmp_db, monkeypatch):
    _configure_llm(tmp_db, base_url="https://integrate.api.nvidia.com/v1/chat/completions")
    captured = {}

    def fake_post(url, headers, json, timeout):
        captured["url"] = url
        return _ok("hi")

    monkeypatch.setattr(requests, "post", fake_post)

    assert LLMClient().chat([{"role": "user", "content": "hello"}]) == "hi"
    assert captured["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"


def test_chat_returns_content(tmp_db, monkeypatch):
    _configure_llm(tmp_db)
    monkeypatch.setattr(requests, "post", lambda *a, **k: _ok("回答内容"))
    assert LLMClient().chat([{"role": "user", "content": "hi"}]) == "回答内容"


def test_chat_retries_on_timeout(tmp_db, monkeypatch):
    _configure_llm(tmp_db)
    calls = {"n": 0}

    def fake_post(url, headers, json, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            raise requests.Timeout("timed out")
        return _ok("ok")

    monkeypatch.setattr(requests, "post", fake_post)

    result = LLMClient().chat([{"role": "user", "content": "hi"}])
    assert result == "ok"
    assert calls["n"] == 2  # 首次超时 + 重试一次成功


def test_chat_non_200_raises_llmerror(tmp_db, monkeypatch):
    _configure_llm(tmp_db)
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResp(500, {"error": "x"}))
    with pytest.raises(LLMError):
        LLMClient().chat([{"role": "user", "content": "hi"}])


def test_error_message_does_not_contain_key(tmp_db, monkeypatch):
    _configure_llm(tmp_db, key="sk-secret-999")
    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResp(500, {"error": "x"}))
    with pytest.raises(LLMError) as ei:
        LLMClient().chat([{"role": "user", "content": "hi"}])
    assert "sk-secret-999" not in str(ei.value)
