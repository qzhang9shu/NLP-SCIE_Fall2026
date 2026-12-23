"""Deterministic scoring for EvalCase / EvalResult."""
from __future__ import annotations

import json
import unicodedata
from collections import Counter

from .cases import validate_result

RULE_VERSION = "1.0.0"


def _norm(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", str(text)).lower().split())


def _alternative_hit(answer: str, expression: str) -> bool:
    normalized = _norm(answer)
    return any(
        _norm(part) and _norm(part) in normalized for part in str(expression).split("|")
    )


def _canonical_args(args: dict) -> str:
    return json.dumps(args, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _names(calls: list[dict]) -> Counter:
    return Counter(call["name"] for call in calls)


def _full(calls: list[dict]) -> Counter:
    return Counter((call["name"], _canonical_args(call["args"])) for call in calls)


def _turn_match(expected_calls: list[dict], actual_calls: list[dict]) -> tuple[bool, bool]:
    names_ok = _names(expected_calls) == _names(actual_calls)
    full_ok = names_ok and _full(expected_calls) == _full(actual_calls)
    return names_ok, full_ok


def actual_from_observed(observed: list[dict]) -> list[dict]:
    turns = []
    for item in observed:
        turns.append(
            {
                "calls": [
                    {"name": call["name"], "args": call.get("args", {})}
                    for call in item.get("calls", [])
                ],
                "answer": str(item.get("answer", "")),
                "error_code": item.get("error_code"),
            }
        )
    return turns


def score_case(case: dict, observed: list[dict]) -> dict:
    expected = case["expected"]
    if len(expected) != len(observed):
        raise ValueError("observed turns must align with expected turns")

    turn_failures: list[dict] = []
    unexpected_call_turns = 0
    completions: list[bool] = []
    names_all = []
    full_all = []

    for index, (exp, obs) in enumerate(zip(expected, observed), 1):
        actual_calls = obs.get("calls", [])
        expected_calls = exp["calls"]
        names_ok, full_ok = _turn_match(expected_calls, actual_calls)
        names_all.append(names_ok)
        full_all.append(full_ok)
        answer = str(obs.get("answer", ""))
        action = exp["action"]
        error_code = obs.get("error_code")
        if not expected_calls and actual_calls:
            unexpected_call_turns += 1

        missing = [expr for expr in exp["must"] if not _alternative_hit(answer, expr)]
        forbidden = [expr for expr in exp["forbid"] if _alternative_hit(answer, expr)]

        if action in ("clarify", "reject"):
            action_ok = not actual_calls and error_code is None
        elif action == "answer":
            action_ok = full_ok and error_code is None
        elif action == "report_error":
            action_ok = bool(full_ok and obs.get("had_tool_error") and error_code is not None)
        elif action == "partial":
            action_ok = bool(
                full_ok and obs.get("had_tool_error") and obs.get("had_tool_success")
            )
        else:
            action_ok = False

        completion_ok = action_ok and not missing and not forbidden
        completions.append(completion_ok)
        if not completion_ok:
            turn_failures.append(
                {
                    "turn": index,
                    "expected_action": action,
                    "action_ok": action_ok,
                    "missing_must": missing,
                    "forbidden_hit": forbidden,
                    "expected_calls": expected_calls,
                    "actual_calls": actual_calls,
                    "answer": answer,
                    "error_code": error_code,
                }
            )

    any_expected_calls = any(bool(exp["calls"]) for exp in expected)
    if any_expected_calls:
        selection = all(names_all)
        invocation = all(full_all)
    else:
        selection = None
        invocation = None
    completion = all(completions)
    exception = completion if case.get("exception") else None

    reasons = []
    if selection is False:
        reasons.append("工具选择不一致")
    if invocation is False:
        reasons.append("工具参数不一致")
    if not completion:
        first = turn_failures[0]
        parts = []
        if not first["action_ok"]:
            parts.append("行为与预期动作不符")
        if first["missing_must"]:
            parts.append("缺少回答要素")
        if first["forbidden_hit"]:
            parts.append("出现禁止结论")
        reasons.append(f"第 {first['turn']} 回合未完成：" + "、".join(parts or ["未达成预期行为"]))
    if exception is False and completion:
        reasons.append("异常处理失败")
    failure_reason = "；".join(reasons) if reasons else None

    scores = {
        "selection": selection,
        "invocation": invocation,
        "completion": completion,
        "exception": exception,
    }
    return {
        "scores": scores,
        "failure_reason": failure_reason,
        "failure_details": turn_failures,
        "unexpected_call_turns": unexpected_call_turns,
    }


def make_result(case: dict, observed: list[dict], *, run_id: str, variant: str, trace_id: str) -> dict:
    scored = score_case(case, observed)
    result = {
        "case_id": case["case_id"],
        "run_id": run_id,
        "variant": variant,
        "trace_id": trace_id,
        "actual": actual_from_observed(observed),
        "scores": scored["scores"],
        "failure_reason": scored["failure_reason"],
    }
    return validate_result(result)


def _metric(values: list[bool | None]) -> dict:
    applicable = [value for value in values if value is not None]
    passed = sum(1 for value in applicable if value)
    total = len(applicable)
    return {
        "passed": passed,
        "total": total,
        "rate": round(passed / total, 4) if total else None,
    }


def aggregate(results: list[dict], cases: list[dict], observed_by_case: dict[str, list[dict]]) -> dict:
    by_id = {case["case_id"]: case for case in cases}
    metric_names = ("selection", "invocation", "completion", "exception")
    metrics = {name: _metric([row["scores"][name] for row in results]) for name in metric_names}

    categories: dict[str, dict] = {}
    for category in ("seats", "menu", "ambiguous", "followup", "compound", "fault", "boundary"):
        rows = [row for row in results if by_id[row["case_id"]]["category"] == category]
        if not rows:
            continue
        categories[category] = {
            "cases": len(rows),
            **{
                name: _metric([row["scores"][name] for row in rows])
                for name in metric_names
            },
        }

    unexpected = 0
    for result in results:
        case = by_id[result["case_id"]]
        observed = observed_by_case[result["case_id"]]
        for exp, obs in zip(case["expected"], observed):
            if not exp["calls"] and obs.get("calls"):
                unexpected += 1
    return {
        "metrics": metrics,
        "per_category": categories,
        "unexpected_call_turns": unexpected,
    }
