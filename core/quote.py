"""每日一句：按日期轮换，一句一天。

想换句子就编辑 data/quotes.txt，一行一句，格式「句子|作者」，
作者可以不写。文件不存在时用内置的那一份。
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import config

BUILTIN: list[tuple[str, str]] = [
    ("Nothing in life is to be feared, it is only to be understood.", "Marie Curie"),
    ("Genius is one percent inspiration and ninety-nine percent perspiration.", "Thomas Edison"),
    ("We are what we repeatedly do. Excellence, then, is not an act, but a habit.", "Will Durant"),
    ("If I have seen further, it is by standing on the shoulders of giants.", "Isaac Newton"),
    ("The best way out is always through.", "Robert Frost"),
    ("Nothing great was ever achieved without enthusiasm.", "Ralph Waldo Emerson"),
    ("Knowledge is power.", "Francis Bacon"),
    ("To strive, to seek, to find, and not to yield.", "Alfred, Lord Tennyson"),
    ("The unexamined life is not worth living.", "Socrates"),
    ("Fortune favors the bold.", "Virgil"),
    ("A journey of a thousand miles begins with a single step.", "Lao Tzu"),
    ("What does not kill me makes me stronger.", "Friedrich Nietzsche"),
    ("Practice makes perfect.", "English proverb"),
]


def _load() -> list[tuple[str, str]]:
    path: Path = getattr(config, "QUOTES_PATH", None)
    if path and Path(path).exists():
        rows: list[tuple[str, str]] = []
        try:
            for line in Path(path).read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "|" in line:
                    text, author = line.split("|", 1)
                    rows.append((text.strip(), author.strip()))
                else:
                    rows.append((line, ""))
        except OSError:
            rows = []
        if rows:
            return rows
    return BUILTIN


def today_quote(day: str) -> dict:
    """按日期取一句，同一天始终是同一句。"""
    rows = _load()
    try:
        ordinal = date.fromisoformat(day).toordinal()
    except ValueError:
        ordinal = 0
    text, author = rows[ordinal % len(rows)]
    return {"text": text, "author": author, "total": len(rows)}
