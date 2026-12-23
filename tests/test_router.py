"""dicts.router 多源路由单测：缓存/在线/离线/回填/异常隔离。"""
from __future__ import annotations

from dataclasses import replace

from core.models import DictEntry
from dicts.router import DictRouter


class FakeOnline:
    name = "fake_online"

    def __init__(self, result: DictEntry | None = None) -> None:
        self._result = result
        self.calls = 0

    def query(self, word: str) -> DictEntry | None:
        self.calls += 1
        if self._result is None:
            return None
        return replace(self._result, word=word)


class FakeOffline:
    name = "fake_offline"

    def query(self, word: str) -> DictEntry | None:
        return DictEntry(word=word, translations=["离线释义"], source="offline")

    def search(self, prefix: str, limit: int = 20) -> list[str]:
        return []


class BoomProvider:
    name = "boom"

    def query(self, word: str) -> DictEntry | None:
        raise RuntimeError("boom")


def _online_entry(**kw) -> DictEntry:
    return DictEntry(word="hello", source="online", **kw)


def test_online_hit_source_online(tmp_db):
    online = FakeOnline(_online_entry())
    router = DictRouter(online_providers=[online], offline_provider=FakeOffline())
    entry = router.query("hello")
    assert entry is not None
    assert entry.source == "online"


def test_cache_hit_no_network_request(tmp_db):
    online = FakeOnline(_online_entry())
    router = DictRouter(online_providers=[online], offline_provider=FakeOffline())
    router.query("hello")  # 在线命中，发一次请求
    entry = router.query("hello")  # 缓存命中，不再请求
    assert entry is not None
    assert entry.source == "cache"
    assert online.calls == 1


def test_offline_fallback_when_online_misses(tmp_db):
    online = FakeOnline(result=None)
    router = DictRouter(online_providers=[online], offline_provider=FakeOffline())
    entry = router.query("hello")
    assert entry is not None
    assert entry.source == "offline"


def test_single_provider_failure_is_isolated(tmp_db):
    ok = FakeOnline(_online_entry())
    router = DictRouter(
        online_providers=[BoomProvider(), ok], offline_provider=FakeOffline()
    )
    entry = router.query("hello")
    assert entry is not None
    assert entry.source == "online"


def test_online_disabled_skips_online(tmp_db, offline_mode):
    online = FakeOnline(_online_entry())
    router = DictRouter(online_providers=[online], offline_provider=FakeOffline())
    entry = router.query("hello")
    assert entry.source == "offline"
    assert online.calls == 0


def test_all_empty_returns_none(tmp_db, offline_mode):
    router = DictRouter(online_providers=[], offline_provider=FakeOffline())
    # 覆盖 FakeOffline 为永不命中
    class Empty:
        def query(self, word):
            return None

        def search(self, prefix, limit=20):
            return []

    router = DictRouter(online_providers=[], offline_provider=Empty())
    assert router.query("hello") is None


def test_backfill_fills_empty_local_fields(tmp_db):
    from core.models import Word
    from core.word_repo import create, get_by_word

    create(Word(word="hello", meaning=""))
    online = FakeOnline(
        _online_entry(translations=["你好"], phonetic="/həˈloʊ/", definitions=["greeting"])
    )
    router = DictRouter(online_providers=[online], offline_provider=FakeOffline())
    router.query("hello")

    w = get_by_word("hello")
    assert w.meaning == "你好"
    assert w.phonetic == "/həˈloʊ/"
    assert w.definition_en == "greeting"
