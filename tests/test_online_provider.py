"""dicts.online_provider 单测：解析、错误兜底、预留骨架。"""
from __future__ import annotations

import pytest
import requests

from dicts.online_provider import (
    CollinsProvider,
    FreeDictionaryProvider,
    KingsoftProvider,
    YoudaoProvider,
)

SAMPLE = [
    {
        "word": "hello",
        "phonetic": "/həˈloʊ/",
        "meanings": [
            {
                "partOfSpeech": "interjection",
                "definitions": [
                    {"definition": "used as a greeting", "example": "hello, world"},
                    {"definition": "an expression of greeting", "example": ""},
                ],
            },
            {
                "partOfSpeech": "noun",
                "definitions": [{"definition": "an utterance of hello"}],
            },
        ],
    }
]


def test_parse_maps_fields():
    entry = FreeDictionaryProvider._parse(SAMPLE)
    assert entry is not None
    assert entry.word == "hello"
    assert entry.phonetic == "/həˈloʊ/"
    assert entry.definitions == [
        "used as a greeting",
        "an expression of greeting",
        "an utterance of hello",
    ]
    assert entry.examples == ["hello, world"]
    assert entry.pos == "interjection"
    assert entry.source == "online"


def test_parse_empty_returns_none():
    assert FreeDictionaryProvider._parse([]) is None


def test_query_http_404_returns_none(monkeypatch):
    class Resp:
        status_code = 404

        def json(self):
            return {"title": "No Definitions Found"}

    monkeypatch.setattr(requests, "get", lambda url, timeout: Resp())
    assert FreeDictionaryProvider().query("zzzznonexistent") is None


def test_query_network_error_returns_none(monkeypatch):
    def boom(url, timeout):
        raise requests.RequestException("connection refused")

    monkeypatch.setattr(requests, "get", boom)
    assert FreeDictionaryProvider().query("hello") is None


def test_query_uses_3s_timeout(monkeypatch):
    captured = {}

    def fake_get(url, timeout):
        captured["timeout"] = timeout
        raise requests.RequestException("stop")

    monkeypatch.setattr(requests, "get", fake_get)
    FreeDictionaryProvider().query("hello")
    assert captured["timeout"] == 3.0


def test_skeleton_providers_raise_not_implemented():
    for cls in (YoudaoProvider, KingsoftProvider, CollinsProvider):
        with pytest.raises(NotImplementedError):
            cls().query("hello")
