"""查词服务。

P2：仅离线 ECDICT；P4 接入 dicts/router.py（在线 → 缓存 → 离线回退）。
"""
from __future__ import annotations

from core.models import DictEntry
from dicts.base import DictProvider
from dicts.ecdict_provider import ECDictProvider


class DictService:
    """统一查词入口。"""

    def __init__(self, provider: DictProvider | None = None) -> None:
        self._provider: DictProvider = provider or ECDictProvider()

    def query(self, word: str) -> DictEntry | None:
        """精确查词，未命中返回 None。"""
        return self._provider.query(word)

    def search(self, prefix: str, limit: int = 20) -> list[str]:
        """前缀建议（Provider 不支持时返回空列表）。"""
        search = getattr(self._provider, "search", None)
        if callable(search):
            return search(prefix, limit)
        return []
