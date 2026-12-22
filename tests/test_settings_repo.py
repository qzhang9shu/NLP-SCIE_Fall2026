"""core.settings_repo CRUD 单测。"""
from __future__ import annotations

from core.models import Settings
from core.settings_repo import (
    delete,
    get,
    get_all,
    load_settings,
    save_settings,
    set as set_value,
)


def test_get_set_delete(tmp_db):
    assert get("missing") is None
    assert get("missing", "fallback") == "fallback"

    set_value("theme", "dark")
    assert get("theme") == "dark"
    assert get_all() == {"theme": "dark"}

    delete("theme")
    assert get("theme") is None


def test_load_settings_defaults(tmp_db):
    s = load_settings()
    assert s.daily_goal_new == 20
    assert s.daily_goal_review == 50
    assert s.theme == "light"
    assert s.online_enabled is True


def test_save_and_load_settings_roundtrip(tmp_db):
    s = Settings(
        daily_goal_new=30,
        daily_goal_review=80,
        theme="dark",
        online_enabled=False,
    )
    save_settings(s)

    loaded = load_settings()
    assert loaded.daily_goal_new == 30
    assert loaded.daily_goal_review == 80
    assert loaded.theme == "dark"
    assert loaded.online_enabled is False


def test_load_settings_bad_number_falls_back(tmp_db):
    set_value("daily_goal_new", "not-a-number")
    s = load_settings()
    assert s.daily_goal_new == 20
