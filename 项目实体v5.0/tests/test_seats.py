import json

import pytest

from campus_agent.tools import seats

AS_OF = "2026-12-16T12:00:00+08:00"
AREA_A = {"area": "A", "total": 120, "occupied": 102, "available": 18}
AREA_B = {"area": "B", "total": 120, "occupied": 96, "available": 24}


def test_floor3_returns_full_summary():
    result = seats.query_library_seats({"floor": 3})

    assert isinstance(result, dict)
    assert result["ok"] is True
    assert result["error"] is None
    assert result["data"] == {
        "floor": 3,
        "total": 240,
        "occupied": 198,
        "available": 42,
        "areas": [AREA_A, AREA_B],
        "as_of": AS_OF,
    }


def test_floor3_area_a_returns_only_area_a():
    result = seats.query_library_seats({"floor": 3, "area": "A"})

    assert result["ok"] is True
    assert result["data"] == {
        "floor": 3,
        "total": 120,
        "occupied": 102,
        "available": 18,
        "areas": [AREA_A],
        "as_of": AS_OF,
    }


def test_floor3_area_b_returns_only_area_b():
    result = seats.query_library_seats({"floor": 3, "area": "B"})

    assert result["ok"] is True
    assert result["data"] == {
        "floor": 3,
        "total": 120,
        "occupied": 96,
        "available": 24,
        "areas": [AREA_B],
        "as_of": AS_OF,
    }


def test_all_floors_are_present_and_self_consistent():
    for floor in range(1, 6):
        result = seats.query_library_seats({"floor": floor})
        assert result["ok"] is True, result
        data = result["data"]
        assert data["floor"] == floor
        assert data["as_of"].endswith("+08:00")
        assert data["occupied"] + data["available"] == data["total"]
        assert data["total"] == sum(area["total"] for area in data["areas"])
        assert data["occupied"] == sum(area["occupied"] for area in data["areas"])
        assert data["available"] == sum(area["available"] for area in data["areas"])
        assert [area["area"] for area in data["areas"]] == ["A", "B"]
        for area in data["areas"]:
            assert area["occupied"] + area["available"] == area["total"]
            assert area["total"] >= 0 and area["occupied"] >= 0 and area["available"] >= 0

    floor2 = seats.query_library_seats({"floor": 2})["data"]
    assert floor2["available"] == 68


@pytest.mark.parametrize("floor", [0, 6, 10, -1])
def test_out_of_range_floor(floor):
    result = seats.query_library_seats({"floor": floor})

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "OUT_OF_RANGE"
    assert result["error"]["retryable"] is False
    assert "1" in result["error"]["message"] and "5" in result["error"]["message"]


@pytest.mark.parametrize("area", ["C", "c", "AB", ""])
def test_out_of_range_area(area):
    result = seats.query_library_seats({"floor": 3, "area": area})

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "OUT_OF_RANGE"
    assert "A" in result["error"]["message"] and "B" in result["error"]["message"]


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"floor": "3"},
        {"floor": True},
        {"floor": 3.0},
        {"floor": None},
        {"floor": 3, "area": None},
        {"floor": 3, "area": 1},
        {"floor": 3, "zone": "A"},
        [],
        None,
        "floor=3",
    ],
)
def test_invalid_args(args):
    result = seats.query_library_seats(args)

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "INVALID_ARGS"
    assert result["error"]["retryable"] is False
    assert result["error"]["message"]


def test_missing_data_file_is_tool_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(seats, "_DATA_PATH", tmp_path / "missing.json")

    result = seats.query_library_seats({"floor": 3})

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "TOOL_FAILURE"
    assert result["error"]["retryable"] is False
    assert result["error"]["message"]


def test_corrupt_data_file_is_tool_failure(monkeypatch, tmp_path):
    path = tmp_path / "seats.json"
    path.write_text("{not valid json", encoding="utf-8")
    monkeypatch.setattr(seats, "_DATA_PATH", path)

    result = seats.query_library_seats({"floor": 3})

    assert result["error"]["code"] == "TOOL_FAILURE"


def test_inconsistent_area_counts_are_tool_failure(monkeypatch, tmp_path):
    original = json.loads(seats._DATA_PATH.read_text(encoding="utf-8"))
    original[2]["areas"][0]["available"] = 17
    path = tmp_path / "seats.json"
    path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(seats, "_DATA_PATH", path)

    result = seats.query_library_seats({"floor": 3})

    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "TOOL_FAILURE"


def test_summary_mismatch_is_tool_failure(monkeypatch, tmp_path):
    original = json.loads(seats._DATA_PATH.read_text(encoding="utf-8"))
    original[0]["total"] = 241
    path = tmp_path / "seats.json"
    path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(seats, "_DATA_PATH", path)

    result = seats.query_library_seats({"floor": 1})

    assert result["error"]["code"] == "TOOL_FAILURE"


def test_missing_floor_record_is_tool_failure(monkeypatch, tmp_path):
    original = json.loads(seats._DATA_PATH.read_text(encoding="utf-8"))
    original = [row for row in original if row["floor"] != 5]
    path = tmp_path / "seats.json"
    path.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(seats, "_DATA_PATH", path)

    result = seats.query_library_seats({"floor": 5})

    assert result["error"]["code"] == "TOOL_FAILURE"


def test_argument_errors_do_not_touch_data(monkeypatch):
    def boom():
        raise AssertionError("data must not be read for invalid arguments")

    monkeypatch.setattr(seats, "_load_snapshot", boom)

    assert seats.query_library_seats({"floor": 10})["error"]["code"] == "OUT_OF_RANGE"
    assert seats.query_library_seats({"floor": "3"})["error"]["code"] == "INVALID_ARGS"
