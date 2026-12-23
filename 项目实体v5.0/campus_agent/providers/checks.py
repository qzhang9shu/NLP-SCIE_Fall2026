"""Model configuration checks exposed by the settings page."""
from __future__ import annotations

from time import perf_counter
from uuid import uuid4

from .credentials import ModelConfig
from .protocol import ModelCallError, ModelClient, fetch_models


def _elapsed_ms(started: float) -> int:
    return max(0, int((perf_counter() - started) * 1000))


def _model_error(exc: ModelCallError, steps: list[dict]) -> dict:
    error = dict(exc.error)
    steps.append({"name": "连接与调用", "ok": False, "detail": f"{error['code']}：{error['message']}"})
    return error


def test_connection(config: ModelConfig) -> dict:
    """Minimum chat request; verifies address, key and model availability."""
    started = perf_counter()
    steps: list[dict] = []
    try:
        client = ModelClient("check-" + uuid4().hex, config)
        result = client.call_model(
            [{"role": "user", "content": "请只回复：连接正常"}], None
        )
        if result["finish_reason"] != "stop" or not (result.get("content") or "").strip():
            steps.append({"name": "模型响应", "ok": False, "detail": "返回不是有效的文本回答"})
            return {
                "ok": False,
                "latency_ms": _elapsed_ms(started),
                "steps": steps,
                "error": {
                    "code": "MODEL_PROTOCOL",
                    "message": "模型没有返回可用的文本内容。",
                    "retryable": False,
                },
            }
        steps.append({"name": "请求模型接口", "ok": True, "detail": "认证与接口地址可用"})
        steps.append({"name": "解析模型响应", "ok": True, "detail": "收到正常文本回答"})
        return {"ok": True, "latency_ms": _elapsed_ms(started), "steps": steps, "error": None}
    except ModelCallError as exc:
        error = _model_error(exc, steps)
        return {"ok": False, "latency_ms": _elapsed_ms(started), "steps": steps, "error": error}
    except Exception:
        return {
            "ok": False,
            "latency_ms": _elapsed_ms(started),
            "steps": steps,
            "error": {
                "code": "MODEL_UNAVAILABLE",
                "message": "连接检测未完成，请检查配置后重试。",
                "retryable": False,
            },
        }


def test_tool_call(config: ModelConfig, today: str = "2026-12-16") -> dict:
    """Run one real Function Calling round trip against a fixed mock query."""
    from campus_agent.agent import ConversationHistory, run_turn

    started = perf_counter()
    steps: list[dict] = []
    history = ConversationHistory()
    events: list[dict] = []
    try:
        client = ModelClient(history.trace_id, config)
        answer = run_turn(
            "请调用工具查询图书馆三楼还有多少个空位，并告诉我结果。",
            history,
            events.append,
            today,
            call_model=client.call_model,
        )
    except ModelCallError as exc:
        error = _model_error(exc, steps)
        return {"ok": False, "latency_ms": _elapsed_ms(started), "steps": steps, "error": error}
    except Exception:
        return {
            "ok": False,
            "latency_ms": _elapsed_ms(started),
            "steps": steps,
            "error": {
                "code": "AGENT_FAILURE",
                "message": "工具调用检测未完成，请检查模型配置后重试。",
                "retryable": False,
            },
        }

    calls = [event for event in events if event["type"] == "tool_call"]
    results = {
        event["call_id"]: event["payload"]
        for event in events
        if event["type"] == "tool_result"
    }
    finals = [event for event in events if event["type"] == "final_answer"]
    errors = [event for event in events if event["type"] == "error"]
    target = next(
        (
            event
            for event in calls
            if event["payload"]["name"] == "query_library_seats"
            and event["payload"]["args"].get("floor") == 3
        ),
        None,
    )
    steps.append(
        {
            "name": "选择工具",
            "ok": target is not None,
            "detail": "调用 query_library_seats" if target else "未按预期选择 query_library_seats",
        }
    )
    if target is not None:
        result = results.get(target["call_id"])
        steps.append(
            {
                "name": "生成参数",
                "ok": True,
                "detail": f"floor={target['payload']['args'].get('floor')}",
            }
        )
        result_ok = bool(
            result
            and result.get("ok")
            and result.get("data", {}).get("available") == 42
        )
        steps.append(
            {
                "name": "执行模拟工具",
                "ok": result_ok,
                "detail": "返回三楼空余 42" if result_ok else "工具结果与模拟数据不一致",
            }
        )
    else:
        steps.append({"name": "生成参数", "ok": False, "detail": "没有可核对的调用参数"})
        steps.append({"name": "执行模拟工具", "ok": False, "detail": "未执行模拟工具"})

    final_ok = bool(finals and "42" in (finals[-1]["payload"].get("text") or ""))
    steps.append(
        {
            "name": "回传结果并生成回答",
            "ok": final_ok,
            "detail": "回答使用了工具返回的空位数" if final_ok else "最终回答未体现工具返回结果",
        }
    )
    ok = target is not None and all(step["ok"] for step in steps)
    error = None
    if not ok:
        if errors:
            error = dict(errors[-1]["payload"])
        else:
            error = {
                "code": "TOOL_TEST_FAILED",
                "message": "模型未完成完整的工具调用与结果整合。",
                "retryable": False,
            }
    return {"ok": ok, "latency_ms": _elapsed_ms(started), "steps": steps, "error": error}


def list_models(config: ModelConfig) -> dict:
    """Return models advertised by the configured endpoint, or a structured error."""
    started = perf_counter()
    try:
        models = fetch_models(config, "list-" + uuid4().hex)
        return {
            "ok": True,
            "latency_ms": _elapsed_ms(started),
            "models": models,
            "error": None,
        }
    except ModelCallError as exc:
        return {
            "ok": False,
            "latency_ms": _elapsed_ms(started),
            "models": [],
            "error": dict(exc.error),
        }
    except Exception:
        return {
            "ok": False,
            "latency_ms": _elapsed_ms(started),
            "models": [],
            "error": {
                "code": "MODEL_UNAVAILABLE",
                "message": "获取模型列表失败，请手动填写模型名称。",
                "retryable": False,
            },
        }
