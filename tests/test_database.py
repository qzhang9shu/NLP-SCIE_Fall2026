"""core.database 连接管理与无损迁移单测。"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import config
from core import database
from core.database import get_connection, init_db, migrate_if_needed, migrate_legacy
from core.word_repo import get_all, get_by_word


LEGACY_DDL = """
CREATE TABLE words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word TEXT NOT NULL UNIQUE,
    meaning TEXT NOT NULL,
    example TEXT,
    correct_count INTEGER DEFAULT 0,
    wrong_count INTEGER DEFAULT 0,
    review_count INTEGER DEFAULT 0,
    last_review TEXT,
    next_review TEXT,
    mastered INTEGER DEFAULT 0,
    consecutive_correct INTEGER DEFAULT 0
)
"""


def _create_legacy_db(path: Path, rows: list[dict]) -> None:
    conn = sqlite3.connect(str(path))
    conn.execute(LEGACY_DDL)
    conn.executemany(
        """
        INSERT INTO words (word, meaning, example, correct_count,
            wrong_count, review_count, last_review, next_review,
            mastered, consecutive_correct)
        VALUES (:word, :meaning, :example, :correct_count,
            :wrong_count, :review_count, :last_review, :next_review,
            :mastered, :consecutive_correct)
        """,
        rows,
    )
    conn.commit()
    conn.close()


def _table_names(db_path: Path) -> set[str]:
    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        return {r[0] for r in rows}
    finally:
        conn.close()


def test_init_db_creates_tables(tmp_db):
    assert {"words", "study_logs", "settings"} <= _table_names(tmp_db)


def test_get_connection_uses_wal(tmp_db):
    with closing(get_connection()) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"


def test_migrate_legacy_maps_fields_losslessly(tmp_db, tmp_path):
    legacy = tmp_path / "old_words.db"
    _create_legacy_db(
        legacy,
        [
            {
                "word": "apple",
                "meaning": "苹果",
                "example": "I ate an apple.",
                "correct_count": 5,
                "wrong_count": 2,
                "review_count": 7,
                "last_review": "2024-01-01",
                "next_review": "2024-01-15",
                "mastered": 1,
                "consecutive_correct": 3,
            },
            {
                "word": "book",
                "meaning": "书",
                "example": None,
                "correct_count": 0,
                "wrong_count": 4,
                "review_count": 4,
                "last_review": None,
                "next_review": "2024-01-02",
                "mastered": 0,
                "consecutive_correct": 0,
            },
        ],
    )

    with closing(get_connection()) as conn:
        result = migrate_legacy(legacy, conn)
        conn.commit()

    assert result.migrated == 2
    assert len(get_all()) == 2

    apple = get_by_word("apple")
    assert apple is not None
    assert apple.meaning == "苹果"
    assert apple.example == "I ate an apple."
    assert apple.correct_count == 5
    assert apple.wrong_count == 2
    assert apple.review_count == 7
    assert apple.last_review == "2024-01-01"
    assert apple.next_review == "2024-01-15"
    assert apple.mastered == 1
    # consecutive_correct → repetitions
    assert apple.repetitions == 3
    # 新增列用默认值
    assert apple.ef == 2.5
    assert apple.collins_star == 0

    book = get_by_word("book")
    assert book is not None
    assert book.repetitions == 0
    assert book.wrong_count == 4


def test_migrate_legacy_preserves_id(tmp_db, tmp_path):
    legacy = tmp_path / "old_words.db"
    _create_legacy_db(
        legacy,
        [{"word": "cat", "meaning": "猫", "example": "", "correct_count": 0,
          "wrong_count": 0, "review_count": 0, "last_review": None,
          "next_review": None, "mastered": 0, "consecutive_correct": 0}],
    )
    with closing(get_connection()) as conn:
        migrate_legacy(legacy, conn)
        conn.commit()
    cat = get_by_word("cat")
    assert cat is not None
    assert cat.id == 1


def test_migrate_legacy_missing_file(tmp_db, tmp_path):
    with closing(get_connection()) as conn:
        result = migrate_legacy(tmp_path / "nope.db", conn)
    assert result.migrated == 0
    assert result.reason == "legacy_missing"


def test_migrate_if_needed_idempotent(tmp_db, tmp_path, monkeypatch):
    legacy = tmp_path / "legacy_words.db"
    monkeypatch.setattr(config, "LEGACY_DB_PATH", legacy)
    _create_legacy_db(
        legacy,
        [{"word": "dog", "meaning": "狗", "example": "", "correct_count": 1,
          "wrong_count": 0, "review_count": 1, "last_review": None,
          "next_review": None, "mastered": 0, "consecutive_correct": 1}],
    )

    first = migrate_if_needed()
    assert first.migrated == 1

    second = migrate_if_needed()
    assert second.migrated == 0
    assert second.reason == "already_migrated"
    # 不重复插入
    assert len(get_all()) == 1


def test_init_db_is_idempotent(tmp_db):
    init_db()
    init_db()
    assert {"words", "study_logs", "settings"} <= _table_names(tmp_db)
