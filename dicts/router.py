"""多源词典路由：LRU 缓存 → 在线 Provider → 离线回退（规格 8.3）。"""
from __future__ import annotations

import json
from collections import OrderedDict
from dataclasses import replace

from core import word_repo
from core.settings_repo import load_settings
from dicts.base import DictProvider
from dicts.ecdict_provider import ECDictProvider
from dicts.online_provider import (
    CollinsProvider,
    FreeDictionaryProvider,
    KingsoftProvider,
    YoudaoProvider,
)

DEFAULT_CACHE_CAPACITY = 500


def build_providers_from_settings() -> list[DictProvider]:
    """按 settings 启停状态构建在线 Provider 列表。"""
    settings = load_settings()
    try:
        config = json.loads(settings.dict_providers or "{}")
    except ValueError:
        config = {}
    try:
        keys = json.loads(settings.api_keys or "{}")
    except ValueError:
        keys = {}

    providers: list[DictProvider] = []
    if config.get("free", True):
        providers.append(FreeDictionaryProvider())
    if config.get("youdao"):
        providers.append(YoudaoProvider(keys.get("youdao", "")))
    if config.get("kingsoft"):
        providers.append(KingsoftProvider(keys.get("kingsoft", "")))
    if config.get("collins"):
        providers.append(CollinsProvider(keys.get("collins", "")))
    return providers


class DictRouter:
    """词典多源路由：缓存 → 在线 → 离线。"""

    def __init__(
        self,
        online_providers: list[DictProvider] | None = None,
        offline_provider: DictProvider | None = None,
        capacity: int = DEFAULT_CACHE_CAPACITY,
    ) -> None:
        # 测试可注入；None 表示按 settings 动态构建
        self._online_providers = online_providers
        self._offline_provider = offline_provider
        self._capacity = capacity
        self._cache: OrderedDict[str, object] = OrderedDict()

    def query(self, word: str):
        key = word.strip().lower()
        if not key:
            return None

        # 1. 缓存命中
        if key in self._cache:
            entry = self._cache[key]
            self._cache.move_to_end(key)
            return replace(entry, source="cache")

        # 2. 在线（联网且启用时依次尝试）
        if load_settings().online_enabled:
            for provider in self._online():
                try:
                    entry = provider.query(key)
                except Exception:
                    # 单个 Provider 超时/异常/未实现均不影响整体
                    continue
                if entry is not None:
                    entry.source = "online"
                    self._cache[key] = entry
                    self._trim()
                    self._backfill(key, entry)
                    return entry

        # 3. 离线回退
        return self._offline().query(key)

    def search(self, prefix: str, limit: int = 20) -> list[str]:
        return self._offline().search(prefix, limit)

    def _online(self) -> list[DictProvider]:
        if self._online_providers is not None:
            return self._online_providers
        return build_providers_from_settings()

    def _offline(self) -> DictProvider:
        if self._offline_provider is not None:
            return self._offline_provider
        return ECDictProvider()

    def _trim(self) -> None:
        while len(self._cache) > self._capacity:
            self._cache.popitem(last=False)

    @staticmethod
    def _backfill(word: str, entry) -> None:
        """在线命中后回填本地 words 的空字段（不覆盖已有内容）。"""
        w = word_repo.get_by_word(word)
        if w is None:
            return
        changed = False
        if not w.meaning and entry.translations:
            w.meaning = entry.translations[0]
            changed = True
        if not w.phonetic and entry.phonetic:
            w.phonetic = entry.phonetic
            changed = True
        if not w.definition_en and entry.definitions:
            w.definition_en = entry.definitions[0]
            changed = True
        if changed:
            word_repo.update(w)
