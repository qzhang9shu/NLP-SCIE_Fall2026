"""words 表 CRUD（学习记录）。

硬性约束：UI/服务层不得直接写 SQL，数据访问只在本模块完成。

词本（book）：每个词归属一个词本。唯一约束是 (word, book)，
所以同一个单词可以出现在多个词本里，各自有独立的记忆状态，互不干扰。
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime

from core.database import get_connection
from core.models import Word

DEFAULT_BOOK = "CET4-1039"

_COLUMNS = (
    "id, word, phonetic, definition_en, meaning, example, example_trans, "
    "tags, frequency, collins_star, ef, interval_days, repetitions, "
    "stability, correct_count, wrong_count, review_count, last_review, "
    "next_review, mastered, book, created_at, updated_at"
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _row_to_word(row: sqlite3.Row) -> Word:
    return Word(
        id=row["id"],
        word=row["word"],
        phonetic=row["phonetic"] or "",
        definition_en=row["definition_en"] or "",
        meaning=row["meaning"] or "",
        example=row["example"] or "",
        example_trans=row["example_trans"] or "",
        tags=row["tags"] or "",
        frequency=row["frequency"],
        collins_star=row["collins_star"] or 0,
        ef=row["ef"] if row["ef"] is not None else 2.5,
        interval_days=row["interval_days"] or 0,
        repetitions=row["repetitions"] or 0,
        stability=row["stability"],
        correct_count=row["correct_count"] or 0,
        wrong_count=row["wrong_count"] or 0,
        review_count=row["review_count"] or 0,
        last_review=row["last_review"] or "",
        next_review=row["next_review"] or "",
        mastered=row["mastered"] or 0,
        book=row["book"] or DEFAULT_BOOK,
        created_at=row["created_at"] or "",
        updated_at=row["updated_at"] or "",
    )


def create(word: Word) -> int:
    """新增单词，返回新行 id。word 重复时抛出 sqlite3.IntegrityError。"""
    now = _now()
    with closing(get_connection()) as conn:
        cur = conn.execute(
            """
            INSERT INTO words (word, phonetic, definition_en, meaning,
                example, example_trans, tags, frequency, collins_star,
                ef, interval_days, repetitions, stability,
                correct_count, wrong_count, review_count,
                last_review, next_review, mastered, book, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                word.word,
                word.phonetic,
                word.definition_en,
                word.meaning,
                word.example,
                word.example_trans,
                word.tags,
                word.frequency,
                word.collins_star,
                word.ef,
                word.interval_days,
                word.repetitions,
                word.stability,
                word.correct_count,
                word.wrong_count,
                word.review_count,
                word.last_review,
                word.next_review,
                word.mastered,
                word.book or DEFAULT_BOOK,
                now,
                now,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def bulk_create(entries: list[tuple[str, str, str]], book: str) -> tuple[int, int]:
    """批量导入 (word, meaning, example)，返回 (新增数, 跳过数)。

    已存在的词（全库唯一）会被跳过，不算失败。
    """
    now = _now()
    inserted = 0
    skipped = 0
    with closing(get_connection()) as conn:
        for word, meaning, example in entries:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO words
                    (word, meaning, example, book, ef, interval_days,
                     repetitions, correct_count, wrong_count, review_count,
                     mastered, created_at, updated_at)
                VALUES (?, ?, ?, ?, 2.5, 0, 0, 0, 0, 0, 0, ?, ?)
                """,
                (word, meaning, example, book or DEFAULT_BOOK, now, now),
            )
            if cur.rowcount:
                inserted += 1
            else:
                skipped += 1
        conn.commit()
    return inserted, skipped


def create_many(words: list[Word]) -> int:
    """批量插入 Word 列表，重复 (word, book) 自动跳过，返回实际新增数。"""
    if not words:
        return 0
    now = _now()
    inserted = 0
    with closing(get_connection()) as conn:
        for w in words:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO words
                    (word, phonetic, definition_en, meaning, example, example_trans,
                     tags, frequency, collins_star, ef, interval_days, repetitions,
                     stability, correct_count, wrong_count, review_count,
                     last_review, next_review, mastered, book, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    w.word,
                    w.phonetic,
                    w.definition_en,
                    w.meaning,
                    w.example,
                    w.example_trans,
                    w.tags,
                    w.frequency,
                    w.collins_star,
                    w.ef,
                    w.interval_days,
                    w.repetitions,
                    w.stability,
                    w.correct_count,
                    w.wrong_count,
                    w.review_count,
                    w.last_review,
                    w.next_review,
                    w.mastered,
                    w.book or DEFAULT_BOOK,
                    now,
                    now,
                ),
            )
            if cur.rowcount:
                inserted += 1
        conn.commit()
    return inserted


def get_by_word(word: str, book: str | None = None) -> Word | None:
    """按单词取记录；给了 book 就只在该词本内找。"""
    with closing(get_connection()) as conn:
        if book:
            row = conn.execute(
                f"SELECT {_COLUMNS} FROM words WHERE word = ? AND book = ?",
                (word, book),
            ).fetchone()
        else:
            row = conn.execute(
                f"SELECT {_COLUMNS} FROM words WHERE word = ? ORDER BY id LIMIT 1",
                (word,),
            ).fetchone()
        return _row_to_word(row) if row else None


def get_by_id(word_id: int) -> Word | None:
    with closing(get_connection()) as conn:
        row = conn.execute(
            f"SELECT {_COLUMNS} FROM words WHERE id = ?", (word_id,)
        ).fetchone()
        return _row_to_word(row) if row else None


def get_all(book: str | None = None) -> list[Word]:
    with closing(get_connection()) as conn:
        if book:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM words WHERE book = ? ORDER BY id",
                (book,),
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM words ORDER BY id"
            ).fetchall()
        return [_row_to_word(r) for r in rows]


def get_due(today: str, book: str | None = None) -> list[Word]:
    """到期复习词：只算**学过**（review_count > 0）且到点的词，不含新词。

    新词的 next_review 是空字符串，绝不能靠 next_review 判断，
    否则新词会被当成"已到期"，导致待复习和新词重复计数。
    """
    sql = (
        f"SELECT {_COLUMNS} FROM words "
        "WHERE review_count > 0 "
        "AND (next_review IS NULL OR next_review = '' OR next_review <= ?)"
    )
    params: list[object] = [today]
    if book:
        sql += " AND book = ?"
        params.append(book)
    sql += " ORDER BY wrong_count DESC, next_review ASC"

    with closing(get_connection()) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_word(r) for r in rows]


def get_new(book: str | None = None, limit: int | None = None) -> list[Word]:
    """还没学过的新词（review_count = 0），按导入顺序取。"""
    sql = f"SELECT {_COLUMNS} FROM words WHERE review_count = 0"
    params: list[object] = []
    if book:
        sql += " AND book = ?"
        params.append(book)
    sql += " ORDER BY id"
    if limit:
        sql += " LIMIT ?"
        params.append(int(limit))

    with closing(get_connection()) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_word(r) for r in rows]


def get_books() -> list[dict]:
    """词本清单：每个词本的词数、已练习数、已掌握数。"""
    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT COALESCE(book, ?) AS book,
                   COUNT(*) AS total,
                   SUM(CASE WHEN review_count > 0 THEN 1 ELSE 0 END) AS learned,
                   SUM(CASE WHEN mastered = 1 THEN 1 ELSE 0 END) AS mastered
            FROM words
            GROUP BY COALESCE(book, ?)
            ORDER BY book
            """,
            (DEFAULT_BOOK, DEFAULT_BOOK),
        ).fetchall()
        return [
            {
                "book": r["book"],
                "total": r["total"],
                "learned": r["learned"] or 0,
                "mastered": r["mastered"] or 0,
            }
            for r in rows
        ]


def update(word: Word) -> None:
    """按 id 更新一条学习记录（全字段）。"""
    now = _now()
    with closing(get_connection()) as conn:
        conn.execute(
            """
            UPDATE words SET
                word = ?, phonetic = ?, definition_en = ?, meaning = ?,
                example = ?, example_trans = ?, tags = ?, frequency = ?,
                collins_star = ?, ef = ?, interval_days = ?, repetitions = ?,
                stability = ?, correct_count = ?, wrong_count = ?,
                review_count = ?, last_review = ?, next_review = ?,
                mastered = ?, book = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                word.word,
                word.phonetic,
                word.definition_en,
                word.meaning,
                word.example,
                word.example_trans,
                word.tags,
                word.frequency,
                word.collins_star,
                word.ef,
                word.interval_days,
                word.repetitions,
                word.stability,
                word.correct_count,
                word.wrong_count,
                word.review_count,
                word.last_review,
                word.next_review,
                word.mastered,
                word.book or DEFAULT_BOOK,
                now,
                word.id,
            ),
        )
        conn.commit()


def delete(word: str) -> None:
    with closing(get_connection()) as conn:
        conn.execute("DELETE FROM words WHERE word = ?", (word,))
        conn.commit()


def count(book: str | None = None) -> int:
    with closing(get_connection()) as conn:
        if book:
            return int(
                conn.execute(
                    "SELECT COUNT(*) FROM words WHERE book = ?", (book,)
                ).fetchone()[0]
            )
        return int(conn.execute("SELECT COUNT(*) FROM words").fetchone()[0])


def words_of_book(book: str) -> list[str]:
    """取某个词本里的所有单词（用于清理日志）。"""
    with closing(get_connection()) as conn:
        rows = conn.execute(
            "SELECT word FROM words WHERE book = ?", (book,)
        ).fetchall()
        return [r["word"] for r in rows]


_RESET_SQL = """
    UPDATE words
       SET ef = 2.5,
           interval_days = 0,
           repetitions = 0,
           stability = NULL,
           correct_count = 0,
           wrong_count = 0,
           review_count = 0,
           last_review = NULL,
           next_review = NULL,
           mastered = 0,
           updated_at = ?
"""


def reset_progress(book: str | None = None) -> int:
    """把学习状态清回未学过的样子，词条本身保留（释义、词本都不动）。

    返回被重置的词数。book 为 None 时重置所有词本。
    """
    with closing(get_connection()) as conn:
        if book:
            cur = conn.execute(
                _RESET_SQL + " WHERE book = ?", (_now(), book)
            )
        else:
            cur = conn.execute(_RESET_SQL, (_now(),))
        conn.commit()
        return int(cur.rowcount)
