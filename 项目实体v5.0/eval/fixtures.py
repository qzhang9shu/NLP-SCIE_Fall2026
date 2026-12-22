"""Fixed simulation fixtures for offline and model-backed evaluation."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

TODAY = "2026-12-16"

FIXTURES: dict[str, dict] = {
    "default": {"description": "默认模拟快照（2026-12-16）", "fault": None},
    "seat-timeout": {
        "description": "查询图书馆座位时模拟 TOOL_TIMEOUT",
        "fault": "TOOL_TIMEOUT",
    },
    "seat-data-failure": {
        "description": "图书馆座位模拟数据缺失，模拟 TOOL_FAILURE",
        "fault": "TOOL_FAILURE",
    },
    "menu-timeout": {
        "description": "查询食堂菜单时模拟 TOOL_TIMEOUT",
        "fault": "TOOL_TIMEOUT",
    },
    "menu-data-failure": {
        "description": "食堂菜单模拟数据缺失，模拟 TOOL_FAILURE",
        "fault": "TOOL_FAILURE",
    },
}
FAULT_FIXTURES = frozenset(k for k, v in FIXTURES.items() if v["fault"])


def _raise_timeout(args):
    raise TimeoutError("simulated tool timeout")


@contextmanager
def apply_fixture(fixture_id: str):
    if fixture_id not in FIXTURES:
        raise ValueError(f"未知 fixture：{fixture_id}")
    if fixture_id == "default":
        yield
        return
    from campus_agent.tools import menu, seats

    if fixture_id == "seat-timeout":
        with patch.object(seats, "query_library_seats", _raise_timeout):
            yield
    elif fixture_id == "seat-data-failure":
        missing = Path(__file__).resolve().parent / "__missing_seats__.json"
        with patch.object(seats, "_DATA_PATH", missing):
            yield
    elif fixture_id == "menu-timeout":
        with patch.object(menu, "query_canteen_menu", _raise_timeout):
            yield
    elif fixture_id == "menu-data-failure":
        missing = Path(__file__).resolve().parent / "__missing_menu__.json"
        with patch.object(menu, "_DATA_PATH", missing):
            yield
