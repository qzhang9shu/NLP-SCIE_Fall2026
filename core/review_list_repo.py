"""待复习单词库 CRUD（review_list 表）。

「待复习清单」独立于 words 学习库：用户在学习/对话中标记的难词先落到这里，
再由前端引导复习。数据访问只在本模块完成，web/services 层不得直接写 SQL。
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime

from core.database import get_connection


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def add(word: str, meaning: str) -> None:
    """加入待复习（幂等，重复加入覆盖释义与时间）。"""
    with closing(get_connection()) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO review_list (word, meaning, added_at) "
            "VALUES (?, ?, ?)",
            (word, meaning, _now()),
        )
        conn.commit()


def remove(word: str) -> None:
    """从待复习清单移除。"""
    with closing(get_connection()) as conn:
        conn.execute("DELETE FROM review_list WHERE word = ?", (word,))
        conn.commit()


def get(word: str) -> dict | None:
    """按词读取；不存在返回 None。"""
    with closing(get_connection()) as conn:
        row = conn.execute(
            "SELECT word, meaning, added_at FROM review_list WHERE word = ?",
            (word,),
        ).fetchone()
    return dict(row) if row else None


def list_all() -> list[dict]:
    """待复习清单（按加入时间倒序）。"""
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT word, meaning, added_at FROM review_list "
            "ORDER BY added_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def count() -> int:
    with closing(get_connection()) as conn:
        return int(
            conn.execute("SELECT COUNT(*) FROM review_list").fetchone()[0]
        )
