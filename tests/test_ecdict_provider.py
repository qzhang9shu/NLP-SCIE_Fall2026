"""dicts.ecdict_provider 单测：命中/未命中/大小写/连字符/前缀搜索。"""
from __future__ import annotations

from dicts.ecdict_provider import ECDictProvider


def test_query_hit(ecdict_db):
    p = ECDictProvider()
    entry = p.query("good")
    assert entry is not None
    assert entry.word == "good"
    assert entry.phonetic == "/ɡʊd/"
    assert entry.definitions == ["adj. of high quality", "n. benefit"]
    assert entry.translations == ["好的；优良的", "好处"]
    assert entry.pos == "adj."
    assert entry.collins_star == 5
    assert entry.frequency == 123
    assert entry.source == "offline"


def test_query_miss(ecdict_db):
    p = ECDictProvider()
    assert p.query("nonexistentword") is None


def test_query_case_insensitive(ecdict_db):
    p = ECDictProvider()
    assert p.query("GOOD") is not None
    assert p.query("Good") is not None
    assert p.query("  GOOD  ").word == "good"


def test_query_hyphenated(ecdict_db):
    p = ECDictProvider()
    entry = p.query("well-known")
    assert entry is not None
    assert entry.word == "well-known"
    assert entry.translations == ["著名的；众所周知的"]


def test_query_empty_returns_none(ecdict_db):
    p = ECDictProvider()
    assert p.query("") is None
    assert p.query("   ") is None


def test_search_prefix(ecdict_db):
    p = ECDictProvider()
    results = p.search("good")
    assert set(results) == {"good", "goodbye"}


def test_search_empty_prefix(ecdict_db):
    p = ECDictProvider()
    assert ECDictProvider().search("") == []


def test_ensure_index_idempotent(ecdict_db):
    p = ECDictProvider()
    p.ensure_index()
    p.ensure_index()  # 重复调用不报错
