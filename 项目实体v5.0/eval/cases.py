"""EvalCase / EvalResult validation against collaboration contract 1.0.0."""
from __future__ import annotations

import json
import re
from datetime import date as date_type
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, model_validator

NonEmptyStr = Annotated[StrictStr, Field(min_length=1)]
_TOOL_NAMES = ("query_library_seats", "query_canteen_menu")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def valid_expected_call(name: str, args: dict) -> bool:
    if name not in _TOOL_NAMES or not isinstance(args, dict):
        return False
    keys = set(args)
    if name == "query_library_seats":
        if "floor" not in args or not keys <= {"floor", "area"}:
            return False
        floor = args["floor"]
        if not isinstance(floor, int) or isinstance(floor, bool) or not 1 <= floor <= 5:
            return False
        if "area" in args and args["area"] not in ("A", "B"):
            return False
        return True
    if "date" not in args or not keys <= {"date", "canteen", "meal"}:
        return False
    value = args["date"]
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date_type.fromisoformat(value)
    except ValueError:
        return False
    if "canteen" in args and args["canteen"] not in ("一食堂", "二食堂"):
        return False
    if "meal" in args and args["meal"] not in ("早餐", "午餐", "晚餐"):
        return False
    return True


class ToolCallModel(_Model):
    name: StrictStr
    args: dict

    @model_validator(mode="after")
    def _check(self):
        if not valid_expected_call(self.name, self.args):
            raise ValueError("expected call must be a valid registered tool call")
        return self


class ExpectedModel(_Model):
    action: Literal["answer", "clarify", "reject", "report_error", "partial"]
    calls: list[ToolCallModel]
    must: list[NonEmptyStr] = Field(min_length=1)
    forbid: list[NonEmptyStr]


class EvalCaseModel(_Model):
    case_id: NonEmptyStr
    split: Literal["dev", "holdout"]
    category: Literal["seats", "menu", "ambiguous", "followup", "compound", "fault", "boundary"]
    turns: list[NonEmptyStr] = Field(min_length=1)
    fixture_id: NonEmptyStr
    exception: StrictBool
    expected: list[ExpectedModel] = Field(min_length=1)

    @model_validator(mode="after")
    def _lengths(self):
        if len(self.expected) != len(self.turns):
            raise ValueError("expected must align with turns")
        return self


class ActualCallModel(_Model):
    name: StrictStr
    args: dict


class ActualTurnModel(_Model):
    calls: list[ActualCallModel]
    answer: StrictStr
    error_code: NonEmptyStr | None


class ScoresModel(_Model):
    selection: StrictBool | None
    invocation: StrictBool | None
    completion: StrictBool
    exception: StrictBool | None


class EvalResultModel(_Model):
    case_id: NonEmptyStr
    run_id: NonEmptyStr
    variant: Literal["A", "B"]
    trace_id: NonEmptyStr
    actual: list[ActualTurnModel] = Field(min_length=1)
    scores: ScoresModel
    failure_reason: NonEmptyStr | None


def validate_case(case: dict) -> dict:
    from .fixtures import FIXTURES

    model = EvalCaseModel.model_validate(case)
    data = model.model_dump()
    if data["fixture_id"] not in FIXTURES:
        raise ValueError(f"未知 fixture_id：{data['fixture_id']}")
    return data


def load_cases(path: str | Path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8")
    if text.lstrip().startswith("["):
        raw_cases = json.loads(text)
    else:
        raw_cases = [json.loads(line) for line in text.splitlines() if line.strip()]
    cases = [validate_case(raw) for raw in raw_cases]
    ids = [case["case_id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("case_id 重复")
    return cases


def validate_result(result: dict) -> dict:
    model = EvalResultModel.model_validate(result)
    return model.model_dump()
