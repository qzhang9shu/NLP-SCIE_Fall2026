from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError

_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "seats.json"
_FLOORS = range(1, 6)
_AREAS = ("A", "B")
_AS_OF_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")


class _ArgsShape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    floor: StrictInt
    area: StrictStr | None = None


class _AreaShape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    area: Literal["A", "B"]
    total: StrictInt = Field(ge=0)
    occupied: StrictInt = Field(ge=0)
    available: StrictInt = Field(ge=0)


class _SeatDataShape(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    floor: StrictInt = Field(ge=1, le=5)
    total: StrictInt = Field(ge=0)
    occupied: StrictInt = Field(ge=0)
    available: StrictInt = Field(ge=0)
    areas: list[_AreaShape]
    as_of: StrictStr


class _DataError(Exception):
    """模拟数据不可用或自相矛盾。"""


def _error(code: str, message: str) -> dict:
    return {
        "ok": False,
        "data": None,
        "error": {"code": code, "message": message, "retryable": False},
    }


def _as_of_valid(value: str) -> bool:
    if not _AS_OF_RE.match(value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _load_snapshot() -> dict[int, _SeatDataShape]:
    try:
        raw = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise _DataError("座位模拟数据文件不可读") from exc
    if not isinstance(raw, list):
        raise _DataError("座位模拟数据格式错误")
    try:
        records = [_SeatDataShape.model_validate(item) for item in raw]
    except ValidationError as exc:
        raise _DataError("座位模拟数据结构非法") from exc
    if sorted(record.floor for record in records) != [1, 2, 3, 4, 5]:
        raise _DataError("座位模拟数据楼层缺失或重复")
    for record in records:
        if not _as_of_valid(record.as_of):
            raise _DataError("座位模拟数据时间非法")
        if len(record.areas) != 2 or {item.area for item in record.areas} != set(_AREAS):
            raise _DataError("座位模拟数据区域缺失或重复")
        if record.total != sum(item.total for item in record.areas):
            raise _DataError("座位模拟数据总数与区域不一致")
        if record.occupied != sum(item.occupied for item in record.areas):
            raise _DataError("座位模拟数据占用与区域不一致")
        if record.available != sum(item.available for item in record.areas):
            raise _DataError("座位模拟数据空余与区域不一致")
        if record.occupied + record.available != record.total:
            raise _DataError("座位模拟数据占用与空余之和不一致")
        for item in record.areas:
            if item.occupied + item.available != item.total:
                raise _DataError("区域座位数据不一致")
    return {record.floor: record for record in records}


def query_library_seats(args: dict) -> dict:
    """查询图书馆指定楼层和区域的座位快照。"""
    if not isinstance(args, dict):
        return _error("INVALID_ARGS", "参数不合法：需要包含 floor 的对象，floor 必填且为整数")
    try:
        parsed = _ArgsShape.model_validate(args)
        if "area" in parsed.model_fields_set and parsed.area is None:
            raise ValueError("area 不能为 null")
    except (ValidationError, ValueError):
        return _error("INVALID_ARGS", "参数不合法：需要包含 floor 的对象，floor 必填且为整数")

    floor = parsed.floor
    area = parsed.area
    if floor not in _FLOORS:
        return _error("OUT_OF_RANGE", "楼层超出可查询范围，可选 1 至 5 楼")
    if area is not None and area not in _AREAS:
        return _error("OUT_OF_RANGE", "区域超出可查询范围，可选 A 或 B")

    try:
        snapshot = _load_snapshot()
    except _DataError:
        return _error("TOOL_FAILURE", "图书馆座位模拟数据暂不可用，无法返回余位")
    record = snapshot.get(floor)
    if record is None:
        return _error("TOOL_FAILURE", "图书馆座位模拟数据暂不可用，无法返回余位")

    areas = [item for item in record.areas if area is None or item.area == area]
    areas.sort(key=lambda item: item.area)
    if not areas:
        return _error("TOOL_FAILURE", "图书馆座位模拟数据暂不可用，无法返回余位")

    data = {
        "floor": floor,
        "total": sum(item.total for item in areas),
        "occupied": sum(item.occupied for item in areas),
        "available": sum(item.available for item in areas),
        "areas": [
            {
                "area": item.area,
                "total": item.total,
                "occupied": item.occupied,
                "available": item.available,
            }
            for item in areas
        ],
        "as_of": record.as_of,
    }
    return {"ok": True, "data": data, "error": None}
