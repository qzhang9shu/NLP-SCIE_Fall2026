"""pytest 公共 fixture：把运行时路径重定向到临时目录，隔离测试。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from core.database import init_db  # noqa: E402


@pytest.fixture
def tmp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """重定向 config 路径到临时目录并建表。"""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "words.db")
    monkeypatch.setattr(config, "LEGACY_DB_PATH", tmp_path / "legacy_words.db")
    init_db()
    return tmp_path / "words.db"


@pytest.fixture
def ecdict_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """造一个 ECDICT 词库并把 config.ECDICT_DB_PATH 指过去。"""
    import sqlite3

    path = tmp_path / "ecdict.db"
    conn = sqlite3.connect(str(path))
    conn.execute(
        """
        CREATE TABLE stardict (
            word TEXT PRIMARY KEY, phonetic TEXT, definition TEXT,
            translation TEXT, pos TEXT, collins INTEGER, frq INTEGER
        )
        """
    )
    conn.execute(
        "INSERT INTO stardict (word, phonetic, definition, translation, pos, collins, frq) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "good",
            "/ɡʊd/",
            "adj. of high quality\nn. benefit",
            "好的；优良的\n好处",
            "adj.",
            5,
            123,
        ),
    )
    conn.execute(
        "INSERT INTO stardict (word, translation) VALUES ('goodbye', '再见')"
    )
    conn.execute(
        "INSERT INTO stardict (word, translation) VALUES ('well-known', '著名的；众所周知的')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(config, "ECDICT_DB_PATH", path)
    return path


@pytest.fixture
def offline_mode(tmp_db) -> None:
    """关闭联网，让在线词典 Provider 走离线回退。"""
    from core.models import Settings
    from core.settings_repo import save_settings

    s = Settings()
    s.online_enabled = False
    save_settings(s)
