from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Annotated, Any, Literal, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    TypeAdapter,
    ValidationError,
)

TOOL_ERROR_CODES = ("UNKNOWN_TOOL", "INVALID_ARGS", "OUT_OF_RANGE", "TOOL_TIMEOUT", "TOOL_FAILURE")
MODEL_ERROR_CODES = ("AUTH", "RATE_LIMIT", "MODEL_TIMEOUT", "MODEL_UNAVAILABLE", "MODEL_PROTOCOL")
TERMINAL_ERROR_CODES = ("TURN_LIMIT", "AGENT_FAILURE")
REDACTED = "[REDACTED]"

_SENSITIVE_KEY_RE = re.compile(
    r"(?i)(api[_-]?key|apikey|access[_-]?token|token|secret|password|passwd|authorization|cookie|credential)"
)
_REDACTION_PATTERNS = (
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{6,}"), r"\1" + REDACTED),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|access[_-]?token|token|secret|password)\s*[:=]\s*)[^\s,;\"']+"
        ),
        r"\1" + REDACTED,
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), REDACTED),
    (re.compile(r"\b[A-Za-z0-9_-]{40,}\b"), REDACTED),
)


class TraceError(Exception):
    """事件不满足契约、顺序不合法或记录无法读写。"""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _TextPayload(_StrictModel):
    text: StrictStr = Field(min_length=1)


class _ToolCallPayload(_StrictModel):
    name: StrictStr = Field(min_length=1)
    args: dict[str, Any]


class _Area(_StrictModel):
    area: Literal["A", "B"]
    total: StrictInt = Field(ge=0)
    occupied: StrictInt = Field(ge=0)
    available: StrictInt = Field(ge=0)


class _SeatData(_StrictModel):
    floor: StrictInt = Field(ge=1, le=5)
    total: StrictInt = Field(ge=0)
    occupied: StrictInt = Field(ge=0)
    available: StrictInt = Field(ge=0)
    areas: list[_Area] = Field(min_length=1)
    as_of: StrictStr = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")


class _MenuGroup(_StrictModel):
    canteen: Literal["一食堂", "二食堂"]
    meal: Literal["早餐", "午餐", "晚餐"]
    dishes: list[Annotated[StrictStr, Field(min_length=1)]] = Field(min_length=1)


class _MenuData(_StrictModel):
    date: StrictStr = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    menus: list[_MenuGroup]


class _ToolError(_StrictModel):
    code: Literal["UNKNOWN_TOOL", "INVALID_ARGS", "OUT_OF_RANGE", "TOOL_TIMEOUT", "TOOL_FAILURE"]
    message: StrictStr = Field(min_length=1)
    retryable: StrictBool


class _ToolSuccess(_StrictModel):
    ok: Literal[True]
    data: _SeatData | _MenuData
    error: None


class _ToolFailure(_StrictModel):
    ok: Literal[False]
    data: None
    error: _ToolError


class _ErrorPayload(_StrictModel):
    code: Literal[
        "AUTH",
        "RATE_LIMIT",
        "MODEL_TIMEOUT",
        "MODEL_UNAVAILABLE",
        "MODEL_PROTOCOL",
        "TURN_LIMIT",
        "AGENT_FAILURE",
    ]
    message: StrictStr = Field(min_length=1)
    retryable: StrictBool


class _BaseEvent(_StrictModel):
    trace_id: StrictStr = Field(min_length=1)
    seq: StrictInt = Field(ge=1)
    elapsed_ms: StrictInt = Field(ge=0)


class _UserInputEvent(_BaseEvent):
    type: Literal["user_input"]
    call_id: None
    payload: _TextPayload


class _ToolCallEvent(_BaseEvent):
    type: Literal["tool_call"]
    call_id: StrictStr = Field(min_length=1)
    payload: _ToolCallPayload


class _ToolResultEvent(_BaseEvent):
    type: Literal["tool_result"]
    call_id: StrictStr = Field(min_length=1)
    payload: _ToolSuccess | _ToolFailure


class _ErrorEvent(_BaseEvent):
    type: Literal["error"]
    call_id: None
    payload: _ErrorPayload


class _FinalAnswerEvent(_BaseEvent):
    type: Literal["final_answer"]
    call_id: None
    payload: _TextPayload


_EventUnion = Annotated[
    Union[
        _UserInputEvent,
        _ToolCallEvent,
        _ToolResultEvent,
        _ErrorEvent,
        _FinalAnswerEvent,
    ],
    Field(discriminator="type"),
]
_EVENT_ADAPTER = TypeAdapter(_EventUnion)


def _check_semantics(event: _EventUnion) -> None:
    if isinstance(event, _ToolResultEvent):
        payload = event.payload
        if isinstance(payload, _ToolFailure):
            expected = payload.error.code == "TOOL_TIMEOUT"
            if payload.error.retryable != expected:
                raise TraceError("工具错误 retryable 与错误码不一致")
    elif isinstance(event, _ErrorEvent):
        payload = event.payload
        if payload.code in ("AUTH", "MODEL_PROTOCOL", "TURN_LIMIT", "AGENT_FAILURE") and payload.retryable:
            raise TraceError("该错误码不可重试")


def validate_event(event: dict) -> dict:
    """校验单个事件结构、类型及错误码约定，返回原对象。"""
    try:
        model = _EVENT_ADAPTER.validate_python(event)
    except ValidationError as exc:
        raise TraceError(f"事件结构不合法：{exc.errors()[0].get('msg', 'validation error')}") from exc
    _check_semantics(model)
    return event


def redact_text(text: str) -> str:
    result = text
    for pattern, replacement in _REDACTION_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        cleaned: dict = {}
        for key, item in value.items():
            if isinstance(key, str) and _SENSITIVE_KEY_RE.search(key):
                cleaned[key] = REDACTED
            else:
                cleaned[key] = redact_value(item)
        return cleaned
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return copy.deepcopy(value)


def redact_event(event: dict) -> dict:
    """只脱敏事件中允许外泄的文本、错误消息与嵌套参数，不改结构标识。"""
    cleaned = copy.deepcopy(event)
    payload = cleaned.get("payload")
    if not isinstance(payload, dict):
        return cleaned
    kind = cleaned.get("type")
    if kind in ("user_input", "final_answer") and isinstance(payload.get("text"), str):
        payload["text"] = redact_text(payload["text"])
    elif kind == "tool_call" and isinstance(payload.get("args"), dict):
        payload["args"] = redact_value(payload["args"])
    elif kind == "error" and isinstance(payload.get("message"), str):
        payload["message"] = redact_text(payload["message"])
    elif kind == "tool_result":
        error = payload.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            error["message"] = redact_text(error["message"])
    return cleaned


class _TraceState:
    def __init__(self, trace_id: str):
        self.trace_id = trace_id
        self.last_seq = 0
        self.last_elapsed: int | None = None
        self.turn_open = False
        self.pending_calls: set[str] = set()
        self.turn_call_ids: set[str] = set()

    def check(self, event: dict) -> None:
        if event["seq"] != self.last_seq + 1:
            raise TraceError(
                f"trace {self.trace_id} 的 seq 应为 {self.last_seq + 1}，实际为 {event['seq']}"
            )
        if self.last_elapsed is not None and event["elapsed_ms"] < self.last_elapsed:
            raise TraceError(f"trace {self.trace_id} 的 elapsed_ms 出现倒退")
        kind = event["type"]
        if kind == "user_input":
            if self.turn_open:
                raise TraceError("上一回合尚未结束就开始了新的 user_input")
        elif kind == "tool_call":
            if not self.turn_open:
                raise TraceError("tool_call 之前没有 user_input")
            call_id = event["call_id"]
            if call_id in self.turn_call_ids:
                raise TraceError(f"同一回合内 call_id 重复：{call_id}")
        elif kind == "tool_result":
            if not self.turn_open:
                raise TraceError("tool_result 之前没有 user_input")
            call_id = event["call_id"]
            if call_id not in self.pending_calls:
                raise TraceError(f"tool_result 找不到先行且未配对的 tool_call：{call_id}")
        elif kind in ("final_answer", "error"):
            if not self.turn_open:
                raise TraceError(f"{kind} 之前没有 user_input")
            if self.pending_calls:
                raise TraceError("回合结束时仍有未配对的 tool_call")

    def accept(self, event: dict) -> None:
        self.last_seq = event["seq"]
        self.last_elapsed = event["elapsed_ms"]
        kind = event["type"]
        if kind == "user_input":
            self.turn_open = True
            self.pending_calls = set()
            self.turn_call_ids = set()
        elif kind == "tool_call":
            self.turn_call_ids.add(event["call_id"])
            self.pending_calls.add(event["call_id"])
        elif kind == "tool_result":
            self.pending_calls.discard(event["call_id"])
        elif kind in ("final_answer", "error"):
            self.turn_open = False

    def ensure_finished(self) -> None:
        if self.turn_open:
            raise TraceError(f"trace {self.trace_id} 存在未结束的回合")


class _Sequencer:
    def __init__(self):
        self.states: dict[str, _TraceState] = {}

    def _state(self, event: dict) -> _TraceState:
        trace_id = event["trace_id"]
        state = self.states.get(trace_id)
        if state is None:
            state = _TraceState(trace_id)
            self.states[trace_id] = state
        return state

    def check(self, event: dict) -> None:
        validate_event(event)
        self._state(event).check(event)

    def accept(self, event: dict) -> None:
        self._state(event).accept(event)

    def finish(self) -> None:
        for state in self.states.values():
            state.ensure_finished()


class TraceWriter:
    """事件回调的实际落盘端：校验、脱敏、按顺序追加 JSONL。"""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._sequencer = _Sequencer()

    def handle(self, event: dict) -> dict:
        self._sequencer.check(event)
        cleaned = redact_event(event)
        validate_event(cleaned)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(cleaned, ensure_ascii=False) + "\n")
        except OSError as exc:
            raise TraceError("无法写入事件记录文件") from exc
        self._sequencer.accept(cleaned)
        return cleaned

    def finish(self) -> None:
        self._sequencer.finish()


def replay_events(path: str | Path) -> list[dict]:
    """按契约校验并回放一个 JSONL 事件文件。"""
    file_path = Path(path)
    sequencer = _Sequencer()
    events: list[dict] = []
    try:
        with file_path.open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise TraceError(f"第 {line_no} 行不是合法 JSON") from exc
                if not isinstance(event, dict):
                    raise TraceError(f"第 {line_no} 行不是事件对象")
                sequencer.check(event)
                sequencer.accept(event)
                events.append(event)
    except OSError as exc:
        raise TraceError("无法读取事件记录文件") from exc
    sequencer.finish()
    return events


def validate_sequence(events: list[dict]) -> None:
    """Validate in-memory events for order, turn lifecycle and call pairing."""
    sequencer = _Sequencer()
    for event in events:
        sequencer.check(event)
        sequencer.accept(event)
    sequencer.finish()


def format_event(event: dict) -> str:
    prefix = f"[{event['seq']:>2} +{event['elapsed_ms']}ms] "
    kind = event["type"]
    payload = event["payload"]
    if kind == "user_input":
        return prefix + f"用户：{payload['text']}"
    if kind == "tool_call":
        return (
            prefix
            + f"工具调用 {payload['name']}({json.dumps(payload['args'], ensure_ascii=False)})"
        )
    if kind == "tool_result":
        call_id = event["call_id"]
        if payload["ok"]:
            return (
                prefix
                + f"工具结果[{call_id}] 成功："
                + json.dumps(payload["data"], ensure_ascii=False)
            )
        error = payload["error"]
        return prefix + f"工具结果[{call_id}] 失败：{error['code']} {error['message']}"
    if kind == "error":
        return prefix + f"错误：{payload['code']} {payload['message']}"
    return prefix + f"最终回答：{payload['text']}"
