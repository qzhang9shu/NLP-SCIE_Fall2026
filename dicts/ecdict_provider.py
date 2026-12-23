"""ECDICT 离线词典 Provider（读 data/ecdict.db）。

ECDICT 数据源：https://github.com/skywind3000/ECDICT （MIT License）
表名固定为 ``stardict``，关键列：word/phonetic/definition/translation/pos/
collins/oxford/tag/bnc/frq/exchange/detail/audio。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import config
from core.models import DictEntry
from dicts.base import DictProvider

TABLE = "stardict"

_SELECT = f"""
SELECT word, phonetic, definition, translation, pos, collins, frq
FROM {TABLE} WHERE word = ?
"""


def _split_lines(text: str | None) -> list[str]:
    if not text:
        return []
    return [line.strip() for line in text.split("\n") if line.strip()]


class ECDictProvider(DictProvider):
    """读取 ECDICT SQLite 词库，精确 / 前缀模糊查询。"""

    name = "ecdict"

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = str(db_path or config.ECDICT_DB_PATH)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def ensure_index(self) -> None:
        """在 word 列建索引（幂等；只读库时静默忽略）。"""
        try:
            with self._connect() as conn:
                conn.execute(
                    f"CREATE INDEX IF NOT EXISTS idx_word ON {TABLE}(word)"
                )
                conn.commit()
        except sqlite3.Error:
            # 词典可能位于只读目录（打包后），索引缺失不影响查询正确性
            pass

    def query(self, word: str) -> DictEntry | None:
        key = word.strip().lower()
        if not key:
            return None
        with self._connect() as conn:
            row = conn.execute(_SELECT, (key,)).fetchone()
            if row is None:
                return None
            return self._to_entry(row)

    def search(self, prefix: str, limit: int = 20) -> list[str]:
        """前缀模糊搜索，返回单词列表（用于输入建议）。"""
        key = prefix.strip().lower()
        if not key:
            return []
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT word FROM {TABLE} WHERE word LIKE ? LIMIT ?",
                (key + "%", max(1, limit)),
            ).fetchall()
            return [r["word"] for r in rows]

    @staticmethod
    def _to_entry(row: sqlite3.Row) -> DictEntry:
        collins = row["collins"]
        frq = row["frq"]
        return DictEntry(
            word=row["word"],
            phonetic=row["phonetic"] or "",
            definitions=_split_lines(row["definition"]),
            translations=_split_lines(row["translation"]),
            examples=[],  # ECDICT 无独立例句列，例句由在线源（P4）补充
            pos=row["pos"] or "",
            frequency=int(frq) if frq else None,
            collins_star=int(collins) if collins else 0,
            source="offline",
        )
