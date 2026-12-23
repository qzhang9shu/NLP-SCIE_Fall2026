from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from campus_agent.agent import ConversationHistory, run_turn  # noqa: E402
from campus_agent.providers.credentials import ModelConfig, load_config  # noqa: E402
from campus_agent.providers.protocol import ModelClient  # noqa: E402
from campus_agent.trace import redact_event, validate_sequence  # noqa: E402
from eval.cases import load_cases  # noqa: E402
from eval.fixtures import FAULT_FIXTURES, TODAY, apply_fixture  # noqa: E402
from eval.scoring import RULE_VERSION, aggregate, make_result  # noqa: E402


def _extract_turn(turn_events: list[dict], returned: object) -> dict:
    calls: list[dict] = []
    error_code = None
    had_tool_error = False
    had_tool_success = False
    terminal_code = None
    for event in turn_events:
        kind = event["type"]
        if kind == "tool_call":
            calls.append(
                {"name": event["payload"]["name"], "args": event["payload"]["args"]}
            )
        elif kind == "tool_result":
            if event["payload"].get("ok"):
                had_tool_success = True
            else:
                had_tool_error = True
                if error_code is None:
                    error_code = event["payload"]["error"]["code"]
        elif kind == "error":
            terminal_code = event["payload"]["code"]
            if error_code is None:
                error_code = terminal_code
    return {
        "calls": calls,
        "answer": returned if isinstance(returned, str) else "",
        "error_code": error_code,
        "had_tool_error": had_tool_error,
        "had_tool_success": had_tool_success,
        "terminal_code": terminal_code,
    }


def evaluate_case(case: dict, *, config: ModelConfig, variant: str, run_id: str, today: str) -> dict:
    history = ConversationHistory()
    events: list[dict] = []
    client = ModelClient(history.trace_id, config)
    call_counter = {"count": 0}

    def counted_call(messages, tools):
        call_counter["count"] += 1
        return client.call_model(messages, tools)

    observed: list[dict] = []
    terminal_code = None

    with apply_fixture(case["fixture_id"]):
        for question in case["turns"]:
            if terminal_code is not None:
                observed.append(
                    {
                        "calls": [],
                        "answer": "",
                        "error_code": terminal_code,
                        "had_tool_error": False,
                        "had_tool_success": False,
                    }
                )
                continue
            before = len(events)
            try:
                returned = run_turn(
                    question,
                    history,
                    events.append,
                    today,
                    call_model=counted_call,
                    prompt_variant=variant,
                )
            except Exception:
                returned = ""
                observed.append(
                    {
                        "calls": [],
                        "answer": "",
                        "error_code": "AGENT_FAILURE",
                        "had_tool_error": False,
                        "had_tool_success": False,
                    }
                )
                terminal_code = "AGENT_FAILURE"
                continue
            turn_events = events[before:]
            turn = _extract_turn(turn_events, returned)
            terminal_code = turn.pop("terminal_code")
            observed.append(turn)

    try:
        validate_sequence(events)
    except Exception as exc:
        raise RuntimeError(f"{case['case_id']} 产生了非法事件序列：{exc}") from exc

    result = make_result(
        case,
        observed,
        run_id=run_id,
        variant=variant,
        trace_id=history.trace_id,
    )
    clean_events = [redact_event(event) for event in events]
    trace_record = {
        "trace_id": history.trace_id,
        "case_id": case["case_id"],
        "variant": variant,
        "model_calls": call_counter["count"],
        "events": clean_events,
    }
    return {
        "result": result,
        "trace": trace_record,
        "observed": observed,
        "model_calls": call_counter["count"],
    }


def run_cases(
    cases: list[dict],
    *,
    config: ModelConfig,
    variant: str,
    run_id: str,
    today: str = TODAY,
    workers: int = 1,
    out_dir: str | Path | None = None,
    cases_source: str = "",
) -> dict:
    workers = max(1, int(workers))
    outcomes: list[dict | None] = [None] * len(cases)

    def _evaluate(index: int) -> dict:
        return evaluate_case(
            cases[index],
            config=config,
            variant=variant,
            run_id=run_id,
            today=today,
        )

    non_fault = [i for i, case in enumerate(cases) if case["fixture_id"] not in FAULT_FIXTURES]
    fault = [i for i, case in enumerate(cases) if case["fixture_id"] in FAULT_FIXTURES]

    if workers > 1 and len(non_fault) > 1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_evaluate, index): index for index in non_fault}
            for future in as_completed(futures):
                outcomes[futures[future]] = future.result()
    else:
        for index in non_fault:
            outcomes[index] = _evaluate(index)
    for index in fault:
        outcomes[index] = _evaluate(index)

    outcomes = [item for item in outcomes if item is not None]
    results = [item["result"] for item in outcomes]
    traces = [item["trace"] for item in outcomes]
    observed_by_case = {
        item["result"]["case_id"]: item["observed"] for item in outcomes
    }
    summary_core = aggregate(results, cases, observed_by_case)
    failures = []
    by_id = {case["case_id"]: case for case in cases}
    for item in outcomes:
        result = item["result"]
        if result["failure_reason"]:
            failures.append(
                {
                    "case_id": result["case_id"],
                    "category": by_id[result["case_id"]]["category"],
                    "failure_reason": result["failure_reason"],
                    "scores": result["scores"],
                    "actual": result["actual"],
                }
            )
    summary = {
        "run_id": run_id,
        "variant": variant,
        "split": sorted({case["split"] for case in cases}),
        "rule_version": RULE_VERSION,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "today": today,
        "cases_source": cases_source,
        "case_count": len(cases),
        "model_calls_total": sum(item.get("model_calls", 0) for item in outcomes),
        "model": {
            "provider": config.provider,
            "base_url": config.base_url,
            "model": config.model,
        },
        "workers": workers,
        **summary_core,
        "failures": failures,
    }

    paths = None
    if out_dir is not None:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        results_path = out_path / f"{run_id}.results.jsonl"
        traces_path = out_path / f"{run_id}.traces.jsonl"
        summary_path = out_path / f"{run_id}.summary.json"
        results_path.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in results),
            encoding="utf-8",
        )
        traces_path.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in traces),
            encoding="utf-8",
        )
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        paths = {
            "results": str(results_path),
            "traces": str(traces_path),
            "summary": str(summary_path),
        }
    return {"results": results, "traces": traces, "summary": summary, "paths": paths}


def _print_summary(summary: dict, paths: dict | None) -> None:
    names = {
        "selection": "工具选择准确率",
        "invocation": "工具及参数完全正确率",
        "completion": "任务完成率",
        "exception": "异常处理成功率",
    }
    print(
        f"run_id={summary['run_id']} variant={summary['variant']} "
        f"cases={summary['case_count']} rule={summary['rule_version']} "
        f"model={summary['model']['model']} split={','.join(summary['split'])}"
    )
    for key, label in names.items():
        item = summary["metrics"][key]
        rate = "N/A" if item["rate"] is None else f"{item['rate'] * 100:.1f}%"
        print(f"{label}: {item['passed']}/{item['total']} = {rate}")
    print(f"无预期调用却误调用的回合数: {summary['unexpected_call_turns']}")
    if paths:
        print(f"results: {paths['results']}")
        print(f"summary: {paths['summary']}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="校园查询助手评测运行器")
    parser.add_argument("--cases", required=True, help="EvalCase JSONL 文件")
    parser.add_argument("--variant", choices=["A", "B"], default="B")
    parser.add_argument("--split", choices=["dev", "holdout"])
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--today", default=TODAY)
    parser.add_argument("--run-id", default="")
    parser.add_argument("--out-dir", default=str(ROOT / "eval" / "results"))
    args = parser.parse_args(argv)

    try:
        cases = load_cases(args.cases)
    except Exception as exc:
        print(f"测试用例不合法：{exc}", file=sys.stderr)
        return 2
    if args.split:
        cases = [case for case in cases if case["split"] == args.split]
    if not cases:
        print("没有可运行的用例。", file=sys.stderr)
        return 2

    try:
        config = load_config()
    except Exception as exc:
        print(f"模型配置不可用：{exc}", file=sys.stderr)
        return 2
    if not config.api_key:
        print("缺少 OPENCODE_GO_API_KEY，无法运行真实模型评测。", file=sys.stderr)
        return 2

    run_id = args.run_id or (
        Path(args.cases).stem + "-" + args.variant + "-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    try:
        response = run_cases(
            cases,
            config=config,
            variant=args.variant,
            run_id=run_id,
            today=args.today,
            workers=args.workers,
            out_dir=args.out_dir,
            cases_source=str(args.cases),
        )
    except Exception as exc:
        print(f"评测运行失败：{exc}", file=sys.stderr)
        return 2
    _print_summary(response["summary"], response["paths"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
