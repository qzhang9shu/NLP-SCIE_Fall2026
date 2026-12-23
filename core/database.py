"""SQLite 连接管理、建表与旧数据无损迁移。

连接参数集中在 config.py；所有数据访问通过 get_connection() 获取连接，
并默认启用 WAL 与外键约束。
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import config

# ---------------------------------------------------------------------------
# Schema（规格第 6 节）
# ---------------------------------------------------------------------------
WORDS_DDL = """
CREATE TABLE IF NOT EXISTS words (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    word             TEXT NOT NULL,
    phonetic         TEXT,
    definition_en    TEXT,
    meaning          TEXT NOT NULL,
    example          TEXT,
    example_trans    TEXT,
    tags             TEXT,
    frequency        INTEGER,
    collins_star     INTEGER DEFAULT 0,
    ef               REAL DEFAULT 2.5,
    interval_days    INTEGER DEFAULT 0,
    repetitions      INTEGER DEFAULT 0,
    stability        REAL,
    correct_count    INTEGER DEFAULT 0,
    wrong_count      INTEGER DEFAULT 0,
    review_count     INTEGER DEFAULT 0,
    last_review      TEXT,
    next_review      TEXT,
    mastered         INTEGER DEFAULT 0,
    book             TEXT DEFAULT 'CET4-1039',
    created_at       TEXT,
    updated_at       TEXT,
    UNIQUE (word, book)
)
"""

STUDY_LOGS_DDL = """
CREATE TABLE IF NOT EXISTS study_logs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    word           TEXT NOT NULL,
    book           TEXT DEFAULT '',
    mode           TEXT,
    quality        INTEGER,
    interval_before INTEGER,
    elapsed_days   INTEGER,
    remembered     INTEGER,
    answer_text    TEXT DEFAULT '',
    ts             TEXT
)
"""

SETTINGS_DDL = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
)
"""

MEMORY_STATE_DDL = """
CREATE TABLE IF NOT EXISTS memory_state (
    scope      TEXT NOT NULL,
    key        TEXT NOT NULL,
    payload    TEXT NOT NULL,
    updated_at TEXT,
    PRIMARY KEY (scope, key)
)
"""

REVIEW_LIST_DDL = """
CREATE TABLE IF NOT EXISTS review_list (
    word     TEXT PRIMARY KEY,
    meaning  TEXT,
    added_at TEXT
)
"""

# 旧表 → 新表迁移标记
_MIGRATION_FLAG_KEY = "schema_migrated"


@dataclass
class MigrationResult:
    """迁移结果。"""

    migrated: int
    reason: str = ""


def get_connection() -> sqlite3.Connection:
    """创建 SQLite 连接，启用 WAL 与外键。"""
    config.ensure_directories()
    conn = sqlite3.connect(
        str(config.DB_PATH),
        timeout=config.DB_TIMEOUT_SECONDS,
        isolation_level=config.DB_ISOLATION_LEVEL,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """事务上下文：异常回滚，正常提交，最后关闭连接。"""
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """建表（幂等），并按需补齐新增列与唯一约束。"""
    config.ensure_directories()
    with transaction() as conn:
        conn.execute(WORDS_DDL)
        conn.execute(STUDY_LOGS_DDL)
        conn.execute(SETTINGS_DDL)
        conn.execute(MEMORY_STATE_DDL)
        conn.execute(REVIEW_LIST_DDL)
        _ensure_columns(conn)
        _ensure_book_scope(conn)


def _ensure_columns(conn: sqlite3.Connection) -> None:
    """给老库补上后加的列（幂等）。"""
    cols = {row[1] for row in conn.execute("PRAGMA table_info(words)").fetchall()}
    if "book" not in cols:
        conn.execute(
            "ALTER TABLE words ADD COLUMN book TEXT DEFAULT 'CET4-1039'"
        )

    log_cols = {row[1] for row in conn.execute("PRAGMA table_info(study_logs)").fetchall()}
    if log_cols and "book" not in log_cols:
        conn.execute("ALTER TABLE study_logs ADD COLUMN book TEXT DEFAULT ''")
        # 老日志没有词本信息，按词名回填（同名词优先取主词本）
        conn.execute(
            """
            UPDATE study_logs
               SET book = COALESCE(
                   (SELECT w.book FROM words w
                     WHERE w.word = study_logs.word
                     ORDER BY (w.book = 'CET4-1039') DESC, w.id
                     LIMIT 1),
                   ''
               )
             WHERE book IS NULL OR book = ''
            """
        )

    if log_cols and "answer_text" not in log_cols:
        conn.execute("ALTER TABLE study_logs ADD COLUMN answer_text TEXT DEFAULT ''")


_WORD_COLUMNS = (
    "id, word, phonetic, definition_en, meaning, example, example_trans, "
    "tags, frequency, collins_star, ef, interval_days, repetitions, "
    "stability, correct_count, wrong_count, review_count, last_review, "
    "next_review, mastered, book, created_at, updated_at"
)


def _has_book_scope_unique(conn: sqlite3.Connection) -> bool:
    """检查唯一约束是否已经是 (word, book) 这一级。"""
    for idx in conn.execute("PRAGMA index_list(words)").fetchall():
        if not idx["unique"]:
            continue
        name = idx["name"].replace('"', '""')
        cols = [
            r["name"] for r in conn.execute(f'PRAGMA index_info("{name}")')
        ]
        if cols == ["word", "book"]:
            return True
    return False


def _ensure_book_scope(conn: sqlite3.Connection) -> None:
    """把「单词全局唯一」改成「词本内唯一」。

    这样同一个单词可以同时出现在多个词本里，各有一套独立的 SM-2 记忆状态，
    切换词本时进度互不影响。已有数据（含 id）原样保留。
    """
    if _has_book_scope_unique(conn):
        return

    conn.execute("ALTER TABLE words RENAME TO words_bookscope_bak")
    conn.execute(WORDS_DDL)
    conn.execute(
        f"INSERT INTO words ({_WORD_COLUMNS}) "
        f"SELECT {_WORD_COLUMNS} FROM words_bookscope_bak"
    )
    conn.execute("DROP TABLE words_bookscope_bak")


# ---------------------------------------------------------------------------
# 迁移
# ---------------------------------------------------------------------------
def migrate_legacy(
    legacy_path: Path,
    target_conn: sqlite3.Connection,
) -> MigrationResult:
    """把旧版 words 表无损映射到新 words 表（不删除旧文件）。

    字段映射（规格 P1）：
      meaning/example/correct_count/wrong_count/review_count/
      last_review/next_review/mastered 一一对应；
      consecutive_correct → repetitions；
      新增列（phonetic/definition_en/ef/stability 等）用默认值；
      id 保留，确保无损。
    """
    if not legacy_path.exists():
        return MigrationResult(0, "legacy_missing")

    legacy_conn = sqlite3.connect(str(legacy_path))
    legacy_conn.row_factory = sqlite3.Row
    try:
        has = legacy_conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name='words'"
        ).fetchone()
        if has is None:
            return MigrationResult(0, "legacy_no_words_table")

        rows = legacy_conn.execute(
            "SELECT * FROM words ORDER BY id"
        ).fetchall()

        for row in rows:
            target_conn.execute(
                """
                INSERT OR IGNORE INTO words (
                    id, word, meaning, example,
                    correct_count, wrong_count, review_count,
                    last_review, next_review, mastered, repetitions
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row["word"],
                    row["meaning"],
                    row["example"],
                    row["correct_count"] or 0,
                    row["wrong_count"] or 0,
                    row["review_count"] or 0,
                    row["last_review"],
                    row["next_review"],
                    row["mastered"] or 0,
                    row["consecutive_correct"] or 0,
                ),
            )
        return MigrationResult(len(rows))
    finally:
        legacy_conn.close()


def migrate_if_needed() -> MigrationResult:
    """启动时调用：若存在旧 words.db 且尚未迁移，则执行无损迁移。"""
    init_db()
    if not config.LEGACY_DB_PATH.exists():
        return MigrationResult(0, "legacy_missing")

    with transaction() as conn:
        flag = conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            (_MIGRATION_FLAG_KEY,),
        ).fetchone()
        if flag is not None:
            return MigrationResult(0, "already_migrated")

        result = migrate_legacy(config.LEGACY_DB_PATH, conn)
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, '1')",
            (_MIGRATION_FLAG_KEY,),
        )
        return result
