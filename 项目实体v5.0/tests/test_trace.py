import json

import pytest

from campus_agent import trace
from campus_agent.trace import TraceError, TraceWriter, format_event, redact_event, replay_events, validate_event

AS_OF = "2026-12-16T12:00:00+08:00"
SEAT_DATA = {
    "floor": 3,
    "total": 240,
    "occupied": 198,
    "available": 42,
    "areas": [
        {"area": "A", "total": 120, "occupied": 102, "available": 18},
        {"area": "B", "total": 120, "occupied": 96, "available": 24},
    ],
    "as_of": AS_OF,
}


def user_event(seq=1, ms=10, trace_id="t1", text="三楼还有空位吗？"):
    return {
        "trace_id": trace_id,
        "seq": seq,
        "type": "user_input",
        "call_id": None,
        "elapsed_ms": ms,
        "payload": {"text": text},
    }


def tool_call_event(seq=2, ms=20, call_id="c1", name="query_library_seats", args=None, trace_id="t1"):
    return {
        "trace_id": trace_id,
        "seq": seq,
        "type": "tool_call",
        "call_id": call_id,
        "elapsed_ms": ms,
        "payload": {"name": name, "args": {"floor": 3} if args is None else args},
    }


def tool_ok_event(seq=3, ms=30, call_id="c1", trace_id="t1"):
    return {
        "trace_id": trace_id,
        "seq": seq,
        "type": "tool_result",
        "call_id": call_id,
        "elapsed_ms": ms,
        "payload": {"ok": True, "data": SEAT_DATA, "error": None},
    }


def tool_error_event(seq=3, ms=30, call_id="c1", code="OUT_OF_RANGE", retryable=False, trace_id="t1"):
    return {
        "trace_id": trace_id,
        "seq": seq,
        "type": "tool_result",
        "call_id": call_id,
        "elapsed_ms": ms,
        "payload": {
            "ok": False,
            "data": None,
            "error": {"code": code, "message": "范围不合法", "retryable": retryable},
        },
    }


def final_event(seq=4, ms=40, trace_id="t1", text="三楼还剩 42 个空位。"):
    return {
        "trace_id": trace_id,
        "seq": seq,
        "type": "final_answer",
        "call_id": None,
        "elapsed_ms": ms,
        "payload": {"text": text},
    }


def error_event(seq=4, ms=40, trace_id="t1", code="TURN_LIMIT", retryable=False):
    return {
        "trace_id": trace_id,
        "seq": seq,
        "type": "error",
        "call_id": None,
        "elapsed_ms": ms,
        "payload": {"code": code, "message": "已达到上限", "retryable": retryable},
    }


def valid_sequence():
    return [user_event(), tool_call_event(), tool_ok_event(), final_event()]


def write_jsonl(path, events):
    path.write_text(
        "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events),
        encoding="utf-8",
    )


def test_validate_all_event_types():
    for event in [
        user_event(),
        tool_call_event(),
        tool_ok_event(),
        tool_ok_event(call_id="c2", seq=3),
        tool_error_event(),
        error_event(),
        final_event(),
    ]:
        assert validate_event(event) is event

    menu_event = {
        "trace_id": "t1",
        "seq": 1,
        "type": "tool_result",
        "call_id": "m1",
        "elapsed_ms": 5,
        "payload": {
            "ok": True,
            "data": {
                "date": "2026-12-17",
                "menus": [],
            },
            "error": None,
        },
    }
    assert validate_event(menu_event) is menu_event


@pytest.mark.parametrize(
    "mutate",
    [
        lambda e: e.pop("call_id"),
        lambda e: e.update(seq=0),
        lambda e: e.update(elapsed_ms=-1),
        lambda e: e.update(extra=1),
        lambda e: e["payload"].update(extra=1),
        lambda e: e["payload"].clear(),
    ],
)
def test_user_input_invalid_structure_is_rejected(mutate):
    event = user_event()
    mutate(event)
    with pytest.raises(TraceError):
        validate_event(event)


def test_tool_call_requires_nonempty_call_id():
    event = tool_call_event()
    event["call_id"] = None
    with pytest.raises(TraceError):
        validate_event(event)


def test_tool_result_requires_prior_shape_fields():
    event = tool_ok_event()
    del event["payload"]["error"]
    with pytest.raises(TraceError):
        validate_event(event)

    event = tool_error_event()
    event["payload"]["data"] = None
    del event["payload"]["data"]
    with pytest.raises(TraceError):
        validate_event(event)


def test_tool_result_extra_fields_are_rejected():
    skipped = final_event()
    skipped["payload"]["reasoning_content"] = "禁止显示"
    with pytest.raises(TraceError):
        validate_event(skipped)

    success = tool_ok_event()
    success["payload"]["error"] = {"code": "OUT_OF_RANGE", "message": "x", "retryable": False}
    with pytest.raises(TraceError):
        validate_event(success)

    bad = tool_error_event()
    bad["payload"]["error"]["code"] = "FAIL"
    with pytest.raises(TraceError):
        validate_event(bad)


def test_error_retryable_semantics_are_enforced():
    bad_tool = tool_error_event(code="TOOL_TIMEOUT", retryable=False)
    with pytest.raises(TraceError):
        validate_event(bad_tool)

    ok_tool = tool_error_event(code="TOOL_TIMEOUT", retryable=True)
    validate_event(ok_tool)

    bad_model = error_event(code="AUTH", retryable=True)
    with pytest.raises(TraceError):
        validate_event(bad_model)

    validate_event(error_event(code="RATE_LIMIT", retryable=True))
    validate_event(error_event(code="TURN_LIMIT", retryable=False))


def test_redact_event_scrubs_text_and_nested_args():
    event = user_event(text="我的 key 是 sk-ABCDEFGH1234567890，Authorization: Bearer abcdefghijk")
    cleaned = redact_event(event)
    serialized = json.dumps(cleaned, ensure_ascii=False)
    assert "sk-ABCDEFGH1234567890" not in serialized
    assert "abcdefghijk" not in serialized
    assert "[REDACTED]" in cleaned["payload"]["text"]
    validate_event(cleaned)

    call = tool_call_event(
        args={
            "floor": 3,
            "api_key": "supersecret",
            "note": {"token": "abc12345", "nested": ["Bearer zzzzzzzz", "normal"]},
        }
    )
    call["call_id"] = "c" * 48
    cleaned_call = redact_event(call)
    serialized_call = json.dumps(cleaned_call, ensure_ascii=False)
    assert "supersecret" not in serialized_call
    assert "abc12345" not in serialized_call
    assert "zzzzzzzz" not in serialized_call
    assert '"normal"' in serialized_call
    assert cleaned_call["payload"]["args"]["floor"] == 3
    assert cleaned_call["call_id"] == "c" * 48
    validate_event(cleaned_call)


def test_redact_event_scrubs_answer_and_error_text():
    final = final_event(text="答案是 sk-FINALKEY12345678")
    cleaned_final = redact_event(final)
    assert "sk-FINALKEY12345678" not in json.dumps(cleaned_final)
    validate_event(cleaned_final)

    error = error_event()
    error["payload"]["message"] = "Bearer secret-token-123"
    cleaned_error = redact_event(error)
    assert "secret-token-123" not in json.dumps(cleaned_error)
    validate_event(cleaned_error)


def test_writer_persists_redacted_events_in_order(tmp_path):
    path = tmp_path / "nested" / "events.jsonl"
    writer = TraceWriter(path)
    events = valid_sequence()
    events[0]["payload"]["text"] = "我的 key: sk-SECRETSECRET1234"
    output = [writer.handle(event) for event in events]
    writer.finish()

    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert lines == output
    assert "sk-SECRETSECRET1234" not in path.read_text(encoding="utf-8")
    assert lines[0]["payload"]["text"] == "我的 key: [REDACTED]"
    assert replay_events(path) == lines


def test_writer_accepts_interleaved_paired_calls_and_multiple_turns(tmp_path):
    path = tmp_path / "events.jsonl"
    writer = TraceWriter(path)
    events = [
        user_event(seq=1, ms=0),
        tool_call_event(seq=2, ms=5, call_id="c1"),
        tool_call_event(seq=3, ms=6, call_id="c2"),
        tool_ok_event(seq=4, ms=10, call_id="c2"),
        tool_ok_event(seq=5, ms=11, call_id="c1"),
        final_event(seq=6, ms=12),
        user_event(seq=7, ms=20, text="那二楼呢？"),
        tool_call_event(seq=8, ms=25, call_id="c3", args={"floor": 2}),
        tool_ok_event(seq=9, ms=30, call_id="c3"),
        final_event(seq=10, ms=35, text="二楼还剩 68 个空位。"),
    ]
    for event in events:
        writer.handle(event)
    writer.finish()
    assert len(replay_events(path)) == len(events)


@pytest.mark.parametrize(
    "events",
    [
        [final_event()],
        [user_event(), final_event(seq=3)],
        [user_event(ms=50), final_event(seq=2, ms=40)],
        [user_event(), tool_call_event(), final_event(seq=3, ms=30)],
        [user_event(), tool_call_event(), tool_ok_event(call_id="other")],
        [user_event(), tool_call_event(), tool_ok_event(), tool_ok_event(seq=4, ms=40)],
        [user_event(), user_event(seq=2, ms=20)],
        [user_event(), tool_call_event(), error_event(seq=3, ms=30)],
        [user_event(), tool_call_event(), tool_call_event(seq=3, ms=30, call_id="c1")],
        [tool_call_event()],
    ],
)
def test_writer_rejects_bad_sequences(tmp_path, events):
    path = tmp_path / "events.jsonl"
    writer = TraceWriter(path)
    with pytest.raises(TraceError):
        for event in events:
            writer.handle(event)


def test_writer_does_not_write_rejected_event(tmp_path):
    path = tmp_path / "events.jsonl"
    writer = TraceWriter(path)
    writer.handle(user_event())
    with pytest.raises(TraceError):
        writer.handle(final_event(seq=3, ms=30))
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


def test_writer_finish_rejects_unfinished_turn(tmp_path):
    writer = TraceWriter(tmp_path / "events.jsonl")
    writer.handle(user_event())
    with pytest.raises(TraceError):
        writer.finish()


def test_replay_rejects_corrupt_or_incomplete_files(tmp_path):
    good = tmp_path / "good.jsonl"
    write_jsonl(good, valid_sequence())
    assert len(replay_events(good)) == 4

    bad_json = tmp_path / "bad.jsonl"
    bad_json.write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(TraceError):
        replay_events(bad_json)

    gap = tmp_path / "gap.jsonl"
    write_jsonl(gap, [user_event(), final_event(seq=3)])
    with pytest.raises(TraceError):
        replay_events(gap)

    incomplete = tmp_path / "incomplete.jsonl"
    write_jsonl(incomplete, [user_event(), tool_call_event()])
    with pytest.raises(TraceError):
        replay_events(incomplete)

    missing = tmp_path / "missing.jsonl"
    with pytest.raises(TraceError):
        replay_events(missing)


def test_format_event_covers_all_kinds():
    assert "用户" in format_event(user_event())
    assert "query_library_seats" in format_event(tool_call_event())
    assert "成功" in format_event(tool_ok_event())
    assert "OUT_OF_RANGE" in format_event(tool_error_event())
    assert "TURN_LIMIT" in format_event(error_event())
    assert "42" in format_event(final_event())
