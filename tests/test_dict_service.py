"""services.dict_service 单测。"""
from __future__ import annotations

from core.models import DictEntry
from dicts.ecdict_provider import ECDictProvider
from services.dict_service import DictService


def test_query_hit(ecdict_db):
    svc = DictService(ECDictProvider())
    entry = svc.query("good")
    assert entry is not None
    assert entry.word == "good"


def test_query_miss(ecdict_db):
    svc = DictService(ECDictProvider())
    assert svc.query("zzzz") is None


def test_search(ecdict_db):
    svc = DictService(ECDictProvider())
    assert set(svc.search("good")) == {"good", "goodbye"}


def test_query_with_custom_provider(ecdict_db):
    class FakeProvider:
        name = "fake"

        def query(self, word: str) -> DictEntry | None:
            return DictEntry(word=word, source="fake")

    svc = DictService(FakeProvider())
    assert svc.query("abc").source == "fake"
    # 不支持 search 的 Provider 优雅降级为空列表
    assert svc.search("a") == []
