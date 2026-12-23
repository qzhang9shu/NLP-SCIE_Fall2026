"""在线词典 Provider 与预留骨架。

在线请求一律由后端发起（前端不直连外部 API），超时 ≤3s。
"""
from __future__ import annotations

import requests

from core.models import DictEntry
from dicts.base import DictProvider

TIMEOUT_SECONDS = 3.0
FREEDICT_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"


class FreeDictionaryProvider(DictProvider):
    """免费在线词典 dictionaryapi.dev（英文释义 + 音标，无 key）。"""

    name = "free"

    def query(self, word: str) -> DictEntry | None:
        key = word.strip().lower()
        if not key:
            return None
        try:
            resp = requests.get(
                FREEDICT_URL.format(word=key), timeout=TIMEOUT_SECONDS
            )
        except requests.RequestException:
            return None
        if resp.status_code != 200:
            return None
        try:
            return self._parse(resp.json())
        except (ValueError, KeyError, TypeError):
            return None

    @staticmethod
    def _parse(data: list[dict]) -> DictEntry | None:
        if not data:
            return None
        first = data[0]
        word = first.get("word", "")
        if not word:
            return None

        definitions: list[str] = []
        examples: list[str] = []
        pos = ""
        for meaning in first.get("meanings", []):
            if not pos and meaning.get("partOfSpeech"):
                pos = meaning["partOfSpeech"]
            for d in meaning.get("definitions", []):
                if d.get("definition"):
                    definitions.append(d["definition"])
                if d.get("example"):
                    examples.append(d["example"])

        return DictEntry(
            word=word,
            phonetic=first.get("phonetic") or "",
            definitions=definitions,
            translations=[],  # dictionaryapi.dev 无中文释义
            examples=examples,
            pos=pos,
            frequency=None,
            collins_star=0,
            source="online",
        )


class YoudaoProvider(DictProvider):
    """有道词典 Provider（预留）。

    接入点：在 settings.api_keys["youdao"] 配置 appKey/secret，
    调用有道智云 API（https://openapi.youdao.com/api），
    将返回的 translation 填充到 DictEntry.translations。
    """

    name = "youdao"

    def __init__(self, key: str = "") -> None:
        self._key = key

    def query(self, word: str) -> DictEntry | None:
        raise NotImplementedError(
            "有道词典 Provider 尚未实现：需在 settings.api_keys['youdao'] "
            "配置 key 后接入有道智云 API"
        )


class KingsoftProvider(DictProvider):
    """金山词霸 Provider（预留）。

    接入点：在 settings.api_keys["kingsoft"] 配置 key 后，
    调用金山词霸开放 API，将返回的中文释义填充到 DictEntry.translations。
    """

    name = "kingsoft"

    def __init__(self, key: str = "") -> None:
        self._key = key

    def query(self, word: str) -> DictEntry | None:
        raise NotImplementedError(
            "金山词霸 Provider 尚未实现：需在 settings.api_keys['kingsoft'] "
            "配置 key 后接入金山词霸 API"
        )


class CollinsProvider(DictProvider):
    """柯林斯词典 Provider（预留）。

    接入点：柯林斯无公开免费 API，需自备合规数据源后在
    settings.api_keys["collins"] 配置访问凭证，再实现本类 query。
    """

    name = "collins"

    def __init__(self, key: str = "") -> None:
        self._key = key

    def query(self, word: str) -> DictEntry | None:
        raise NotImplementedError(
            "柯林斯词典 Provider 尚未实现：柯林斯无公开 API，需自备合规数据源"
        )
