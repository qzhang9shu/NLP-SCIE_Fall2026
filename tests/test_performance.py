"""性能测试：10 万条词典查询 < 50ms（NFR-03）。"""
from __future__ import annotations

import sqlite3
import time

from dicts.ecdict_provider import ECDictProvider


def _build_large_ecdict(path, n: int = 100_000) -> None:
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE stardict (
            word TEXT PRIMARY KEY, phonetic TEXT, definition TEXT,
            translation TEXT, pos TEXT, collins INTEGER, frq INTEGER
        )
        """
    )
    conn.executemany(
        "INSERT INTO stardict (word, translation) VALUES (?, ?)",
        ((f"word{i}", f"释义{i}") for i in range(n)),
    )
    conn.execute("CREATE INDEX idx_word ON stardict(word)")
    conn.commit()
    conn.close()


def test_lookup_under_50ms(tmp_path, monkeypatch):
    import config

    path = tmp_path / "large_ecdict.db"
    _build_large_ecdict(path)

    provider = ECDictProvider(db_path=path)

    # 预热
    provider.query("word99999")

    start = time.perf_counter()
    for _ in range(100):
        provider.query("word50000")
    elapsed = (time.perf_counter() - start) / 100 * 1000  # 单次毫秒

    assert elapsed < 50, f"单次查询耗时 {elapsed:.2f}ms，超过 50ms 上限"
