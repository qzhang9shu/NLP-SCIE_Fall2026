import json

import pytest

from campus_agent.agent import ConversationHistory, run_turn
from campus_agent.trace import TraceWriter, replay_events


def final_result(content):
    return {
        "content": content,
        "tool_calls": [],
        "finish_reason": "stop",
        "assistant_message": {"role": "assistant", "content": content},
    }


def tool_call_result(calls):
    """calls: [(id, name, args), ...]"""
    raw_calls = []
    normalized = []
    for call_id, name, args in calls:
        raw_calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }
        )
        normalized.append({"id": call_id, "name": name, "args": args})
    return {
        "content": None,
        "tool_calls": normalized,
        "finish_reason": "tool_calls",
        "assistant_message": {
            "role": "assistant",
            "content": None,
            "tool_calls": raw_calls,
        },
    }


def make_emitter(tmp_path, name="events.jsonl"):
    writer = TraceWriter(tmp_path / name)
    events = []

    def emit(event):
        events.append(writer.handle(event))

    return writer, emit, events


def test_unknown_tool_is_recorded_as_structured_error(tmp_path):
    responses = iter(
        [
            tool_call_result([("call-1", "not_a_registered_tool", {})]),
            final_result("该查询暂不支持，可以问我图书馆空位或食堂菜单。"),
        ]
    )

    def fake(messages, tools):
        return next(responses)

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    answer = run_turn("帮我查天气", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    assert answer == "该查询暂不支持，可以问我图书馆空位或食堂菜单。"
    assert [event["type"] for event in events] == [
        "user_input",
        "tool_call",
        "tool_result",
        "final_answer",
    ]
    result = events[2]["payload"]
    assert result["ok"] is False
    assert result["data"] is None
    assert result["error"]["code"] == "UNKNOWN_TOOL"
    assert result["error"]["retryable"] is False
    assert events[1]["call_id"] == events[2]["call_id"] == "call-1"
    assert replay_events(tmp_path / "events.jsonl") == events
    assert history


def test_tool_timeout_is_retryable_and_paired(tmp_path, monkeypatch):
    from campus_agent.tools import seats

    def timed_out(args):
        raise TimeoutError("simulated timeout")

    monkeypatch.setattr(seats, "query_library_seats", timed_out)
    responses = iter(
        [
            tool_call_result([("call-timeout", "query_library_seats", {"floor": 3})]),
            final_result("查询服务暂时不可用，请稍后重试。"),
        ]
    )

    def fake(messages, tools):
        return next(responses)

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    answer = run_turn("三楼还有空位吗", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    assert answer == "查询服务暂时不可用，请稍后重试。"
    tool_result = [event for event in events if event["type"] == "tool_result"][0]
    assert tool_result["payload"]["ok"] is False
    assert tool_result["payload"]["error"]["code"] == "TOOL_TIMEOUT"
    assert tool_result["payload"]["error"]["retryable"] is True
    assert tool_result["call_id"] == "call-timeout"
    assert replay_events(tmp_path / "events.jsonl") == events


def test_invalid_tool_args_are_recorded_as_invalid_args(tmp_path):
    responses = iter(
        [
            tool_call_result([("call-bad", "query_library_seats", {"floor": "3"})]),
            final_result("楼层参数不合法，请告诉我 1 到 5 楼的数字。"),
        ]
    )

    def fake(messages, tools):
        return next(responses)

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    answer = run_turn("三楼还有空位吗", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    assert "楼层参数" in answer
    tool_call = [event for event in events if event["type"] == "tool_call"][0]
    assert tool_call["payload"] == {"name": "query_library_seats", "args": {"floor": "3"}}
    tool_result = [event for event in events if event["type"] == "tool_result"][0]
    assert tool_result["payload"]["error"]["code"] == "INVALID_ARGS"
    assert tool_result["payload"]["error"]["retryable"] is False
    assert replay_events(tmp_path / "events.jsonl") == events


def test_duplicate_tool_call_ids_terminate_without_executing(tmp_path):
    def fake(messages, tools):
        return tool_call_result(
            [
                ("dup-id", "query_library_seats", {"floor": 3}),
                ("dup-id", "query_library_seats", {"floor": 2}),
            ]
        )

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    answer = run_turn("三楼和二楼还有空位吗", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    assert [event["type"] for event in events] == ["user_input", "error"]
    assert events[1]["payload"]["code"] == "MODEL_PROTOCOL"
    assert events[1]["payload"]["retryable"] is False
    assert answer == events[1]["payload"]["message"]
    assert len(history) == 0
    assert replay_events(tmp_path / "events.jsonl") == events


def test_turn_limit_after_five_model_requests(tmp_path):
    calls = []

    def fake(messages, tools):
        calls.append(messages)
        index = len(calls)
        return tool_call_result(
            [(f"call-{index}", "query_library_seats", {"floor": 3})]
        )

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    answer = run_turn("三楼还有空位吗", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    assert len(calls) == 5
    types = [event["type"] for event in events]
    assert types == ["user_input"] + ["tool_call", "tool_result"] * 5 + ["error"]
    assert [event for event in events if event["type"] == "error"][0]["payload"]["code"] == "TURN_LIMIT"
    assert all(event["payload"].get("code") != "TURN_LIMIT" for event in events if event["type"] != "error")
    assert "final_answer" not in types
    assert len(history) == 0
    assert answer == [event for event in events if event["type"] == "error"][0]["payload"]["message"]
    assert replay_events(tmp_path / "events.jsonl") == events


def test_multiple_calls_in_one_turn_pair_by_call_id(tmp_path):
    responses = iter(
        [
            tool_call_result(
                [
                    ("seat-1", "query_library_seats", {"floor": 3}),
                    (
                        "menu-1",
                        "query_canteen_menu",
                        {"date": "2026-12-16", "canteen": "一食堂", "meal": "午餐"},
                    ),
                ]
            ),
            final_result("图书馆三楼剩 42 个空位；一食堂午餐有番茄炒蛋、青菜。"),
        ]
    )

    def fake(messages, tools):
        return next(responses)

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    answer = run_turn("三楼还有空位吗？午餐吃什么？", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    assert "42" in answer and "番茄炒蛋" in answer
    calls = [event for event in events if event["type"] == "tool_call"]
    results = [event for event in events if event["type"] == "tool_result"]
    assert [event["call_id"] for event in calls] == ["seat-1", "menu-1"]
    assert [event["call_id"] for event in results] == ["seat-1", "menu-1"]
    assert results[0]["payload"]["data"]["available"] == 42
    assert results[1]["payload"]["data"]["menus"][0]["dishes"] == ["番茄炒蛋", "青菜"]
    assert replay_events(tmp_path / "events.jsonl") == events


def test_multiturn_reuses_trace_id_and_sequence(tmp_path):
    responses = iter(
        [
            tool_call_result([("t1-c1", "query_library_seats", {"floor": 3})]),
            final_result("图书馆三楼还有 42 个空位。"),
            tool_call_result([("t2-c2", "query_library_seats", {"floor": 2})]),
            final_result("图书馆二楼还有 68 个空位。"),
        ]
    )
    seen = []

    def fake(messages, tools):
        seen.append(messages)
        return next(responses)

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    first = run_turn("图书馆三楼还有空位吗", history, emit, "2026-12-16", call_model=fake)
    second = run_turn("那二楼呢", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    assert first == "图书馆三楼还有 42 个空位。"
    assert second == "图书馆二楼还有 68 个空位。"
    assert {event["trace_id"] for event in events} == {history.trace_id}
    assert [event["seq"] for event in events] == list(range(1, len(events) + 1))
    assert [event["elapsed_ms"] for event in events] == sorted(event["elapsed_ms"] for event in events)
    assert [event["type"] for event in events] == [
        "user_input",
        "tool_call",
        "tool_result",
        "final_answer",
        "user_input",
        "tool_call",
        "tool_result",
        "final_answer",
    ]
    second_request_messages = seen[2]
    assert any(
        message.get("role") == "assistant" and "42" in (message.get("content") or "")
        for message in second_request_messages
    )
    assert any(message.get("role") == "user" and message.get("content") == "图书馆三楼还有空位吗" for message in second_request_messages)
    assert replay_events(tmp_path / "events.jsonl") == events


def test_secrets_never_reach_the_trace_file(tmp_path):
    secret = "sk-INTEGRATION-SECRET-123456"
    responses = iter(
        [
            tool_call_result(
                [
                    (
                        "call-secret",
                        "query_library_seats",
                        {"floor": 3, "api_key": secret},
                    )
                ]
            ),
            final_result(f"回答里不应出现 {secret}"),
        ]
    )

    def fake(messages, tools):
        return next(responses)

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    run_turn(f"我的密钥是 {secret}，帮我查三楼", history, emit, "2026-12-16", call_model=fake)
    writer.finish()

    log_text = (tmp_path / "events.jsonl").read_text(encoding="utf-8")
    assert secret not in log_text
    assert "[REDACTED]" in log_text
    user_event = events[0]
    assert secret not in user_event["payload"]["text"]
    tool_call = [event for event in events if event["type"] == "tool_call"][0]
    assert tool_call["payload"]["args"]["api_key"] == "[REDACTED]"
    assert replay_events(tmp_path / "events.jsonl") == events


def test_partial_failure_keeps_successful_result_and_commits_turn(tmp_path, monkeypatch):
    from campus_agent.tools import seats

    def timed_out(args):
        raise TimeoutError("simulated timeout")

    monkeypatch.setattr(seats, "query_library_seats", timed_out)
    responses = iter(
        [
            tool_call_result(
                [
                    ("seat-part", "query_library_seats", {"floor": 3}),
                    (
                        "menu-part",
                        "query_canteen_menu",
                        {"date": "2026-12-16", "canteen": "一食堂", "meal": "午餐"},
                    ),
                ]
            ),
            final_result(
                "图书馆座位查询暂时超时，请稍后重试；一食堂午餐有番茄炒蛋、青菜。"
            ),
        ]
    )

    def fake(messages, tools):
        return next(responses)

    writer, emit, events = make_emitter(tmp_path)
    history = ConversationHistory()
    answer = run_turn(
        "图书馆三楼还有空位吗？一食堂午餐有什么？",
        history,
        emit,
        "2026-12-16",
        call_model=fake,
    )
    writer.finish()

    results = {
        event["call_id"]: event["payload"]
        for event in events
        if event["type"] == "tool_result"
    }
    assert results["seat-part"]["ok"] is False
    assert results["seat-part"]["error"]["code"] == "TOOL_TIMEOUT"
    assert results["seat-part"]["error"]["retryable"] is True
    assert results["menu-part"]["ok"] is True
    assert results["menu-part"]["data"]["menus"][0]["dishes"] == ["番茄炒蛋", "青菜"]
    assert "超时" in answer and "番茄炒蛋" in answer
    assert events[-1]["type"] == "final_answer"
    assert history
    assert replay_events(tmp_path / "events.jsonl") == events


def test_prompt_variants_reach_the_model_messages(tmp_path):
    seen = []

    def fake(messages, tools):
        seen.append(messages[0]["content"])
        return final_result("好的")

    writer, emit, events = make_emitter(tmp_path, "a.jsonl")
    run_turn(
        "三楼还有空位吗",
        ConversationHistory(),
        emit,
        "2026-12-16",
        call_model=fake,
        prompt_variant="A",
    )
    writer.finish()
    writer_b, emit_b, events_b = make_emitter(tmp_path, "b.jsonl")
    run_turn(
        "三楼还有空位吗",
        ConversationHistory(),
        emit_b,
        "2026-12-16",
        call_model=fake,
        prompt_variant="B",
    )
    writer_b.finish()

    assert seen[0] != seen[1]
    assert "2026-12-16" in seen[0] and "2026-12-16" in seen[1]
    assert len(seen[1]) > len(seen[0])
    assert events[-1]["type"] == "final_answer"
    assert events_b[-1]["type"] == "final_answer"

    with pytest.raises(ValueError):
        run_turn(
            "三楼还有空位吗",
            ConversationHistory(),
            lambda event: None,
            "2026-12-16",
            call_model=fake,
            prompt_variant="C",
        )
