from __future__ import annotations

import json
import re
from datetime import date as date_type
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "menu.json"
_CANTEENS = ("一食堂", "二食堂")
_MEALS = ("早餐", "午餐", "晚餐")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class _ArgsShape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    date: StrictStr
    canteen: StrictStr | None = None
    meal: StrictStr | None = None


class _MenuGroupShape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    canteen: Literal["一食堂", "二食堂"]
    meal: Literal["早餐", "午餐", "晚餐"]
    dishes: list[StrictStr] = Field(min_length=1)


class _MenuDataShape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    date: StrictStr
    menus: list[_MenuGroupShape]


class _DataError(Exception):
    """模拟数据不可用或自相矛盾。"""


def _error(code: str, message: str) -> dict:
    return {
        "ok": False,
        "data": None,
        "error": {"code": code, "message": message, "retryable": False},
    }


def _valid_date(value: str) -> bool:
    if not _DATE_RE.match(value):
        return False
    try:
        date_type.fromisoformat(value)
    except ValueError:
        return False
    return True


def _load_snapshot() -> dict[str, _MenuDataShape]:
    try:
        raw = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _DataError("食堂菜单模拟数据文件不可读") from exc
    if not isinstance(raw, list):
        raise _DataError("食堂菜单模拟数据格式错误")
    try:
        records = [_MenuDataShape.model_validate(item) for item in raw]
    except ValidationError as exc:
        raise _DataError("食堂菜单模拟数据结构非法") from exc

    snapshot: dict[str, _MenuDataShape] = {}
    for record in records:
        if not _valid_date(record.date):
            raise _DataError("食堂菜单模拟数据日期非法")
        if record.date in snapshot:
            raise _DataError("食堂菜单模拟数据日期重复")
        seen: set[tuple[str, str]] = set()
        for group in record.menus:
            key = (group.canteen, group.meal)
            if key in seen:
                raise _DataError("食堂菜单模拟数据分组重复")
            seen.add(key)
            if any(not dish.strip() for dish in group.dishes):
                raise _DataError("食堂菜单模拟数据菜品为空")
        snapshot[record.date] = record
    return snapshot


def query_canteen_menu(args: dict) -> dict:
    """查询食堂指定日期、食堂和餐次的菜单。"""
    if not isinstance(args, dict):
        return _error("INVALID_ARGS", "参数不合法：需要包含 date 的对象，date 必填且为 YYYY-MM-DD")
    try:
        parsed = _ArgsShape.model_validate(args)
        if "canteen" in parsed.model_fields_set and parsed.canteen is None:
            raise ValueError("canteen 不能为 null")
        if "meal" in parsed.model_fields_set and parsed.meal is None:
            raise ValueError("meal 不能为 null")
    except (ValidationError, ValueError):
        return _error("INVALID_ARGS", "参数不合法：需要包含 date 的对象，date 必填且为 YYYY-MM-DD")

    if not _valid_date(parsed.date):
        return _error("INVALID_ARGS", "参数不合法：date 必须是有效的 YYYY-MM-DD 日期")
    if parsed.canteen is not None and parsed.canteen not in _CANTEENS:
        return _error("OUT_OF_RANGE", "食堂超出可查询范围，可选 一食堂 或 二食堂")
    if parsed.meal is not None and parsed.meal not in _MEALS:
        return _error("OUT_OF_RANGE", "餐次超出可查询范围，可选 早餐、午餐 或 晚餐")

    try:
        snapshot = _load_snapshot()
    except _DataError:
        return _error("TOOL_FAILURE", "食堂菜单模拟数据暂不可用，无法返回菜单")
    record = snapshot.get(parsed.date)
    if record is None:
        return {"ok": True, "data": {"date": parsed.date, "menus": []}, "error": None}

    groups = [
        group
        for group in record.menus
        if (parsed.canteen is None or group.canteen == parsed.canteen)
        and (parsed.meal is None or group.meal == parsed.meal)
    ]
    data = {
        "date": parsed.date,
        "menus": [
            {"canteen": group.canteen, "meal": group.meal, "dishes": list(group.dishes)}
            for group in groups
        ],
    }
    return {"ok": True, "data": data, "error": None}
