"""词典 Provider 抽象（Provider 模式，见规格 8.2）。"""
from __future__ import annotations

from typing import Protocol

from core.models import DictEntry


class DictProvider(Protocol):
    """词典 Provider 协议。

    每个词典源（离线 ECDICT / 在线 dictionaryapi / 有道 / 金山……）实现本协议，
    由 services/dict_service.py（或 dicts/router.py）统一调度。
    """

    name: str

    def query(self, word: str) -> DictEntry | None:
        """精确查询一个词，未命中返回 None。"""
        ...
