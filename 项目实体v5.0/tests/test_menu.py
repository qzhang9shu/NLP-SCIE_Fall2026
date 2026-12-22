import json

import pytest

from campus_agent.tools import menu

CANTEENS = ("一食堂", "二食堂")
MEALS = ("早餐", "午餐", "晚餐")


def test_specific_filter_returns_exact_group():
    result = menu.query_canteen_menu({"date": "2026-12-16", "canteen": "一食堂", "meal": "午餐"})

    assert isinstance(result, dict)
    assert result == {
        "ok": True,
        "data": {
            "date": "2026-12-16",
            "menus": [{"canteen": "一食堂", "meal": "午餐", "dishes": ["番茄炒蛋", "青菜"]}],
        },
        "error": None,
    }


def test_date_only_returns_all_six_groups_without_duplicates():
    result = menu.query_canteen_menu({"date": "2026-12-16"})

    assert result["ok"] is True
    assert result["error"] is None
    data = result["data"]
    assert data["date"] == "2026-12-16"
    assert len(data["menus"]) == 6
    pairs = [(group["canteen"], group["meal"]) for group in data["menus"]]
    assert len(pairs) == len(set(pairs))
    assert set(pairs) == {(canteen, meal) for canteen in CANTEENS for meal in MEALS}
    for group in data["menus"]:
        assert group["dishes"]
        assert all(isinstance(dish, str) and dish for dish in group["dishes"])


def test_empty_sample_date_returns_empty_menus():
    result = menu.query_canteen_menu({"date": "2026-12-17"})

    assert result == {"ok": True, "data": {"date": "2026-12-17", "menus": []}, "error": None}


def test_valid_date_missing_from_snapshot_returns_empty_menus():
    result = menu.query_canteen_menu({"date": "2030-01-01"})

    assert result == {"ok": True, "data": {"date": "2030-01-01", "menus": []}, "error": None}


def test_filters_can_be_used_independently():
    by_canteen = menu.query_canteen_menu({"date": "2026-12-16", "canteen": "二食堂"})
    assert by_canteen["ok"] is True
    assert len(by_canteen["data"]["menus"]) == 3
    assert {group["canteen"] for group in by_canteen["data"]["menus"]} == {"二食堂"}
    assert {group["meal"] for group in by_canteen["data"]["menus"]} == set(MEALS)

    by_meal = menu.query_canteen_menu({"date": "2026-12-16", "meal": "午餐"})
    assert by_meal["ok"] is True
    assert len(by_meal["data"]["menus"]) == 2
    assert {group["meal"] for group in by_meal["data"]["menus"]} == {"午餐"}
    assert {group["canteen"] for group in by_meal["data"]["menus"]} == set(CANTEENS)


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"date": None},
        {"date": 20261216},
        {"date": "2026-2-3"},
        {"date": "2026-13-01"},
        {"date": "2026-02-30"},
        {"date": "2026-12-16", "extra": "x"},
        {"date": "2026-12-16", "canteen": None},
        {"date": "2026-12-16", "meal": None},
        {"date": "2026-12-16", "canteen": 1},
        {"date": "2026-12-16", "meal": ["午餐"]},
        [],
        None,
        "date=2026-12-16",
    ],
)
def test_invalid_args(args):
    result = menu.query_canteen_menu(args)

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "INVALID_ARGS"
    assert result["error"]["retryable"] is False
    assert result["error"]["message"]


@pytest.mark.parametrize(
    ("args", "expected_words"),
    [
        ({"date": "2026-12-16", "canteen": "三食堂"}, ("一食堂", "二食堂")),
        ({"date": "2026-12-16", "meal": "夜宵"}, ("早餐", "午餐", "晚餐")),
    ],
)
def test_out_of_range_filters(args, expected_words):
    result = menu.query_canteen_menu(args)

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "OUT_OF_RANGE"
    assert result["error"]["retryable"] is False
    assert all(word in result["error"]["message"] for word in expected_words)


def test_missing_data_file_is_tool_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(menu, "_DATA_PATH", tmp_path / "missing.json")

    result = menu.query_canteen_menu({"date": "2026-12-16"})

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "TOOL_FAILURE"
    assert result["error"]["retryable"] is False
    assert result["error"]["message"]


def test_corrupt_data_file_is_tool_failure(monkeypatch, tmp_path):
    path = tmp_path / "menu.json"
    path.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(menu, "_DATA_PATH", path)

    result = menu.query_canteen_menu({"date": "2026-12-16"})

    assert result["error"]["code"] == "TOOL_FAILURE"


def test_empty_dishes_in_snapshot_is_tool_failure(monkeypatch, tmp_path):
    original = json.loads(menu._DATA_PATH.read_text(encoding="utf-8"))
    original[0]["menus"][0]["dishes"] = []
    path = tmp_path / "menu.json"
    path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(menu, "_DATA_PATH", path)

    result = menu.query_canteen_menu({"date": "2026-12-16"})

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "TOOL_FAILURE"


def test_duplicate_group_in_snapshot_is_tool_failure(monkeypatch, tmp_path):
    original = json.loads(menu._DATA_PATH.read_text(encoding="utf-8"))
    original[0]["menus"].append(dict(original[0]["menus"][0]))
    path = tmp_path / "menu.json"
    path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(menu, "_DATA_PATH", path)

    result = menu.query_canteen_menu({"date": "2026-12-16"})

    assert result["error"]["code"] == "TOOL_FAILURE"


def test_argument_errors_do_not_touch_data(monkeypatch):
    def boom():
        raise AssertionError("data must not be read for invalid arguments")

    monkeypatch.setattr(menu, "_load_snapshot", boom)

    assert menu.query_canteen_menu({"date": "2026-12-16", "canteen": "三食堂"})["error"]["code"] == "OUT_OF_RANGE"
    assert menu.query_canteen_menu({"date": "2026-02-30"})["error"]["code"] == "INVALID_ARGS"
