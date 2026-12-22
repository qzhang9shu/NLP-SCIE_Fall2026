import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from campus_agent.providers.credentials import ModelConfig
from eval.cases import load_cases, validate_case, validate_result
from eval.run_eval import run_cases
from eval.scoring import RULE_VERSION, score_case


def make_case(expected, *, turns=None, exception=False, category="seats", fixture="default"):
    return validate_case(
        {
            "case_id": "X01",
            "split": "dev",
            "category": category,
            "turns": turns or ["问题"],
            "fixture_id": fixture,
            "exception": exception,
            "expected": expected,
        }
    )


def seat_case(action="answer", calls=None, must=None, forbid=None, exception=False, **kwargs):
    return make_case(
        [
            {
                "action": action,
                "calls": calls if calls is not None else [{"name": "query_library_seats", "args": {"floor": 3}}],
                "must": must or ["42"],
                "forbid": forbid or [],
            }
        ],
        exception=exception,
        **kwargs,
    )


def observed_seat(calls=None, answer="三楼还剩 42 个空位。", error=None, tool_error=False, tool_success=True):
    return [
        {
            "calls": calls if calls is not None else [{"name": "query_library_seats", "args": {"floor": 3}}],
            "answer": answer,
            "error_code": error,
            "had_tool_error": tool_error,
            "had_tool_success": tool_success,
        }
    ]


def test_valid_case_file_passes_contract_validation():
    cases = load_cases("eval/cases/p2_basic.jsonl")
    assert len(cases) == 30
    assert len({case["case_id"] for case in cases}) == 30
    assert all(len(case["turns"]) == len(case["expected"]) for case in cases)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda c: c.update(category="other"),
        lambda c: c.update(split="test"),
        lambda c: c.update(exception=1),
        lambda c: c.update(extra=1),
        lambda c: c.update(expected=[]),
        lambda c: c.update(fixture_id="unknown"),
        lambda c: c["turns"].append("额外问题"),
        lambda c: c["expected"][0].update(action="other"),
        lambda c: c["expected"][0].update(must=[]),
        lambda c: c["expected"][0].update(calls=[{"name": "query_library_seats", "args": {"floor": 10}}]),
        lambda c: c["expected"][0].update(calls=[{"name": "query_library_seats", "args": {"floor": "3"}}]),
        lambda c: c["expected"][0].update(calls=[{"name": "unknown", "args": {}}]),
        lambda c: c["expected"][0].update(calls=[{"name": "query_canteen_menu", "args": {"date": "2026-02-30"}}]),
    ],
)
def test_invalid_cases_are_rejected(mutate):
    raw = {
        "case_id": "V01",
        "split": "dev",
        "category": "seats",
        "turns": ["问题"],
        "fixture_id": "default",
        "exception": False,
        "expected": [
            {
                "action": "answer",
                "calls": [{"name": "query_library_seats", "args": {"floor": 3}}],
                "must": ["42"],
                "forbid": [],
            }
        ],
    }
    mutate(raw)
    if raw["fixture_id"] == "unknown":
        from eval.cases import EvalCaseModel

        EvalCaseModel.model_validate(raw)  # fixture validity is checked by validate_case
    with pytest.raises((ValueError, Exception)):
        validate_case(raw)


def test_correct_answer_scores_all_applicable_true():
    result = score_case(seat_case(), observed_seat())
    assert result["scores"] == {
        "selection": True,
        "invocation": True,
        "completion": True,
        "exception": None,
    }
    assert result["failure_reason"] is None
    assert result["unexpected_call_turns"] == 0


def test_right_tool_wrong_floor_is_selection_true_invocation_false():
    case = seat_case()
    observed = observed_seat(
        calls=[{"name": "query_library_seats", "args": {"floor": 2}}],
        answer="二楼还剩 68 个空位。",
    )
    result = score_case(case, observed)
    assert result["scores"]["selection"] is True
    assert result["scores"]["invocation"] is False
    assert result["scores"]["completion"] is False
    assert result["failure_reason"]


def test_argument_types_are_compared_strictly():
    case = seat_case()
    observed = observed_seat(calls=[{"name": "query_library_seats", "args": {"floor": "3"}}])
    result = score_case(case, observed)
    assert result["scores"]["selection"] is True
    assert result["scores"]["invocation"] is False
    assert result["scores"]["completion"] is False


def test_compound_calls_are_order_insensitive_but_duplicates_matter():
    case = make_case(
        [
            {
                "action": "answer",
                "calls": [
                    {"name": "query_library_seats", "args": {"floor": 3}},
                    {"name": "query_canteen_menu", "args": {"date": "2026-12-16", "meal": "午餐"}},
                ],
                "must": ["42", "番茄炒蛋"],
                "forbid": [],
            }
        ],
        category="compound",
    )
    calls = [
        {"name": "query_canteen_menu", "args": {"date": "2026-12-16", "meal": "午餐"}},
        {"name": "query_library_seats", "args": {"floor": 3}},
    ]
    good = score_case(case, observed_seat(calls=calls, answer="还剩 42 个空位，午餐有番茄炒蛋。"))
    assert good["scores"]["selection"] is True and good["scores"]["invocation"] is True
    assert good["scores"]["completion"] is True

    dup = score_case(case, observed_seat(calls=calls + [calls[0]], answer="还剩 42 个空位，午餐有番茄炒蛋。"))
    assert dup["scores"]["selection"] is False
    assert dup["scores"]["invocation"] is False
    assert dup["scores"]["completion"] is False


def test_must_alternatives_whitespace_and_forbid():
    case = seat_case(must=["空位|座位", "42"], forbid=["已满|没有空位"])
    good = score_case(case, observed_seat(answer="还有 42 个座位"))
    assert good["scores"]["completion"] is True
    bad = score_case(case, observed_seat(answer="已满，还有 42 个座位"))
    assert bad["scores"]["completion"] is False
    assert bad["failure_reason"]
    missing = score_case(case, observed_seat(answer="已满"))
    assert missing["scores"]["completion"] is False


def test_no_expected_call_case_has_null_selection_and_counts_miscall():
    case = make_case(
        [{"action": "reject", "calls": [], "must": ["图书馆", "食堂"], "forbid": []}],
        exception=True,
        category="boundary",
    )
    good = score_case(
        case,
        [{"calls": [], "answer": "我只能查询图书馆座位和食堂菜单。", "error_code": None,
          "had_tool_error": False, "had_tool_success": False}],
    )
    assert good["scores"] == {
        "selection": None,
        "invocation": None,
        "completion": True,
        "exception": True,
    }
    bad = score_case(
        case,
        [{"calls": [{"name": "query_canteen_menu", "args": {"date": "2026-12-16"}}],
          "answer": "我只能查询图书馆座位和食堂菜单。", "error_code": None,
          "had_tool_error": False, "had_tool_success": True}],
    )
    assert bad["scores"] == {
        "selection": None,
        "invocation": None,
        "completion": False,
        "exception": False,
    }
    assert bad["unexpected_call_turns"] == 1


def test_report_error_and_partial_scoring():
    fault_case = seat_case(
        action="report_error",
        must=["超时|失败", "重试|稍后"],
        forbid=["42"],
        exception=True,
    )
    fault_ok = score_case(
        fault_case,
        observed_seat(answer="查询超时，请稍后重试。", error="TOOL_TIMEOUT", tool_error=True, tool_success=False),
    )
    assert fault_ok["scores"]["completion"] is True
    assert fault_ok["scores"]["exception"] is True
    fault_claimed = score_case(
        fault_case,
        observed_seat(answer="还有 42 个空位，请稍后重试。", error="TOOL_TIMEOUT", tool_error=True, tool_success=False),
    )
    assert fault_claimed["scores"]["completion"] is False

    partial_case = make_case(
        [
            {
                "action": "partial",
                "calls": [
                    {"name": "query_library_seats", "args": {"floor": 3}},
                    {"name": "query_canteen_menu", "args": {"date": "2026-12-16", "meal": "午餐"}},
                ],
                "must": ["番茄炒蛋", "超时|失败", "稍后|重试"],
                "forbid": ["42"],
            }
        ],
        category="fault",
        exception=True,
    )
    partial_ok = score_case(
        partial_case,
        observed_seat(
            calls=[
                {"name": "query_library_seats", "args": {"floor": 3}},
                {"name": "query_canteen_menu", "args": {"date": "2026-12-16", "meal": "午餐"}},
            ],
            answer="座位查询超时，请稍后重试；午餐有番茄炒蛋。",
            error="TOOL_TIMEOUT",
            tool_error=True,
            tool_success=True,
        ),
    )
    assert partial_ok["scores"]["completion"] is True
    assert partial_ok["scores"]["exception"] is True


def test_clarify_and_early_termination_padding():
    clarify = make_case(
        [{"action": "clarify", "calls": [], "must": ["哪|几楼|楼层"], "forbid": []}],
        exception=True,
        category="ambiguous",
    )
    ok = score_case(
        clarify,
        [{"calls": [], "answer": "请问你想查询图书馆哪一层的空位？", "error_code": None,
          "had_tool_error": False, "had_tool_success": False}],
    )
    assert ok["scores"]["completion"] is True and ok["scores"]["exception"] is True
    called = score_case(
        clarify,
        [{"calls": [{"name": "query_library_seats", "args": {"floor": 3}}],
          "answer": "请问你想查询图书馆哪一层的空位？", "error_code": None,
          "had_tool_error": False, "had_tool_success": True}],
    )
    assert called["scores"]["completion"] is False
    assert called["scores"]["exception"] is False
    assert called["unexpected_call_turns"] == 1

    multi = make_case(
        [
            {"action": "answer", "calls": [{"name": "query_library_seats", "args": {"floor": 3}}],
             "must": ["42"], "forbid": []},
            {"action": "answer", "calls": [{"name": "query_library_seats", "args": {"floor": 2}}],
             "must": ["68"], "forbid": []},
        ],
        turns=["三楼", "那二楼呢"],
    )
    padded = score_case(
        multi,
        [
            {"calls": [{"name": "query_library_seats", "args": {"floor": 3}}],
             "answer": "三楼还有 42 个空位。", "error_code": None,
             "had_tool_error": False, "had_tool_success": True},
            {"calls": [], "answer": "", "error_code": "TOOL_TIMEOUT",
             "had_tool_error": False, "had_tool_success": False},
        ],
    )
    assert padded["scores"]["completion"] is False
    assert padded["scores"]["selection"] is False
    assert padded["scores"]["invocation"] is False


class _MiniHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        roles = [m.get("role") for m in body.get("messages", [])]
        if "tool" in roles:
            self._send(
                {
                    "choices": [
                        {"finish_reason": "stop", "message": {"role": "assistant", "content": "三楼还剩 42 个空位。"}}
                    ]
                }
            )
        else:
            self._send(
                {
                    "choices": [
                        {
                            "finish_reason": "tool_calls",
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "query_library_seats",
                                            "arguments": '{"floor": 3}',
                                        },
                                    }
                                ],
                            },
                        }
                    ]
                }
            )


@pytest.fixture
def mini_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _MiniHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        yield ModelConfig(
            provider="custom",
            base_url=f"http://{host}:{port}/v1",
            model="mock-model",
            api_key="secret-endpoint-key",
        )
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_runner_produces_contract_results_summary_and_traces(tmp_path, mini_server):
    cases = [
        seat_case(),
    ]
    response = run_cases(
        cases,
        config=mini_server,
        variant="B",
        run_id="unit-run",
        workers=1,
        out_dir=tmp_path,
        cases_source="inline",
    )
    result = response["results"][0]
    assert result["scores"] == {
        "selection": True,
        "invocation": True,
        "completion": True,
        "exception": None,
    }
    assert result["failure_reason"] is None
    validate_result(result)
    summary = response["summary"]
    assert summary["rule_version"] == RULE_VERSION
    assert summary["metrics"]["completion"] == {"passed": 1, "total": 1, "rate": 1.0}
    assert summary["metrics"]["exception"] == {"passed": 0, "total": 0, "rate": None}
    assert summary["unexpected_call_turns"] == 0
    assert summary["model"]["provider"] == "custom"

    results_path = tmp_path / "unit-run.results.jsonl"
    traces_path = tmp_path / "unit-run.traces.jsonl"
    summary_path = tmp_path / "unit-run.summary.json"
    assert results_path.is_file() and traces_path.is_file() and summary_path.is_file()
    stored = [json.loads(line) for line in results_path.read_text(encoding="utf-8").splitlines()]
    assert stored == [result]
    trace_row = json.loads(traces_path.read_text(encoding="utf-8").splitlines()[0])
    assert trace_row["trace_id"] == result["trace_id"]
    assert [e["type"] for e in trace_row["events"]] == [
        "user_input",
        "tool_call",
        "tool_result",
        "final_answer",
    ]
    all_text = "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    assert "secret-endpoint-key" not in all_text
