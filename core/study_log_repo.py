"""study_logs 表 CRUD（学习日志，驱动遗忘分析）。"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime

from core.database import get_connection
from core.models import StudyLog

_COLUMNS = (
    "id, word, book, mode, quality, interval_before, elapsed_days, remembered, answer_text, ts"
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _row_to_log(row: sqlite3.Row) -> StudyLog:
    return StudyLog(
        id=row["id"],
        word=row["word"],
        book=row["book"] or "",
        mode=row["mode"] or "",
        quality=row["quality"] or 0,
        interval_before=row["interval_before"] or 0,
        elapsed_days=row["elapsed_days"] or 0,
        remembered=row["remembered"] or 0,
        answer_text=row["answer_text"] or "",
        ts=row["ts"] or "",
    )


def create(log: StudyLog) -> int:
    """写入一条学习日志，返回新行 id。"""
    ts = log.ts or _now()
    with closing(get_connection()) as conn:
        cur = conn.execute(
            """
            INSERT INTO study_logs
                (word, book, mode, quality, interval_before, elapsed_days,
                 remembered, answer_text, ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                log.word,
                log.book or "",
                log.mode,
                log.quality,
                log.interval_before,
                log.elapsed_days,
                log.remembered,
                log.answer_text or "",
                ts,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_by_word(word: str, book: str | None = None) -> list[StudyLog]:
    with closing(get_connection()) as conn:
        if book:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM study_logs WHERE word = ? AND book = ? ORDER BY id",
                (word, book),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM study_logs WHERE word = ? ORDER BY id",
                (word,),
            ).fetchall()
        return [_row_to_log(r) for r in rows]


def get_all(book: str | None = None) -> list[StudyLog]:
    with closing(get_connection()) as conn:
        if book:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM study_logs WHERE book = ? ORDER BY id",
                (book,),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM study_logs ORDER BY id"
            ).fetchall()
        return [_row_to_log(r) for r in rows]


def count() -> int:
    with closing(get_connection()) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM study_logs").fetchone()[0])


def clear(words: list[str] | None = None, book: str | None = None) -> int:
    """删除学习日志，返回删掉的条数。

    book 有值时只清这个词本的日志；words 有值时只清这些单词的日志。
    两者都不给就清空全部。传 book 时不要再传 word 名去猜词本——
    同名词会出现在多个词本里，按词名删会误伤别的词本。
    """
    with closing(get_connection()) as conn:
        if book:
            cur = conn.execute("DELETE FROM study_logs WHERE book = ?", (book,))
        elif words is None:
            cur = conn.execute("DELETE FROM study_logs")
        else:
            if not words:
                return 0
            marks = ",".join("?" * len(words))
            cur = conn.execute(
                f"DELETE FROM study_logs WHERE word IN ({marks})", tuple(words)
            )
        conn.commit()
        return int(cur.rowcount)
