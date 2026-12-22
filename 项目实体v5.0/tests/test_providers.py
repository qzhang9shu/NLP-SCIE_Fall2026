import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from campus_agent.agent import ConversationHistory, run_turn
from campus_agent.providers import checks
from campus_agent.providers.credentials import GO_MODEL, GO_URL, ModelConfig
from campus_agent.providers.presets import env_key_for
from campus_agent.providers.protocol import (
    ModelCallError,
    ModelClient,
    fetch_models,
    parse_response,
    request_headers,
)

API_KEY = "local-test-key"


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, status, payload=None, raw=None):
        body = raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length)
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except ValueError:
            body = None
        state = self.server.state
        with state["lock"]:
            state["received"].append(
                {
                    "path": self.path,
                    "headers": {key.lower(): value for key, value in self.headers.items()},
                    "body": body,
                }
            )
        mode = state["mode"]
        if mode == "slow":
            time.sleep(0.8)
        if mode == "auth":
            return self._send(401, {"error": {"message": "bad token"}})
        if mode == "rate":
            return self._send(429, {"error": {"message": "slow down"}})
        if mode == "server_error":
            return self._send(500, {"error": {"message": "boom"}})
        if mode == "bad_json":
            return self._send(200, raw=b"{not-json")
        if mode == "plain_ok":
            return self._send(
                200,
                {
                    "choices": [
                        {"finish_reason": "stop", "message": {"role": "assistant", "content": "连接正常"}}
                    ]
                },
            )
        if mode == "no_tool":
            return self._send(
                200,
                {
                    "choices": [
                        {"finish_reason": "stop", "message": {"role": "assistant", "content": "不调用工具。"}}
                    ]
                },
            )
        if mode == "tool_flow":
            messages = (body or {}).get("messages", [])
            tool_messages = [m for m in messages if m.get("role") == "tool"]
            if tool_messages:
                result = json.loads(tool_messages[-1]["content"])
                available = result["data"]["available"]
                return self._send(
                    200,
                    {
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {
                                    "role": "assistant",
                                    "content": f"模拟数据显示三楼还有 {available} 个空位。",
                                },
                            }
                        ]
                    },
                )
            return self._send(
                200,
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
                },
            )
        return self._send(404, {"error": {"message": "unknown mode"}})

    def do_GET(self):
        body = json.dumps(
            {
                "object": "list",
                "data": [
                    {"id": "mock-model", "name": "Mock Model", "type": "chat"},
                    {"id": "mock-model-2", "name": "Mock Two", "type": "chat"},
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


@pytest.fixture
def mock_server():
    state = {"mode": "tool_flow", "received": [], "lock": threading.Lock()}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.state = state
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    server = SimpleNamespace(
        state=state,
        base_url=f"http://{host}:{port}/v1",
        config=ModelConfig(
            provider="custom",
            base_url=f"http://{host}:{port}/v1",
            model="mock-model",
            api_key=API_KEY,
        ),
    )
    try:
        yield server
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


def test_custom_endpoint_runs_full_function_call(mock_server):
    server = mock_server
    server.state["mode"] = "tool_flow"
    history = ConversationHistory()
    events = []
    client = ModelClient(history.trace_id, server.config)
    answer = run_turn(
        "图书馆三楼还有空位吗？",
        history,
        events.append,
        "2026-12-16",
        call_model=client.call_model,
    )

    assert "42" in answer
    assert [event["type"] for event in events] == [
        "user_input",
        "tool_call",
        "tool_result",
        "final_answer",
    ]
    assert events[1]["payload"] == {"name": "query_library_seats", "args": {"floor": 3}}
    assert events[1]["call_id"] == events[2]["call_id"] == "call_1"
    assert events[2]["payload"]["ok"] is True
    assert events[2]["payload"]["data"]["available"] == 42

    assert len(server.state["received"]) == 2
    first, second = server.state["received"]
    assert first["path"] == "/v1/chat/completions"
    assert first["headers"]["authorization"] == "Bearer " + API_KEY
    assert "x-opencode-session" not in first["headers"]
    assert first["body"]["model"] == "mock-model"
    assert {tool["function"]["name"] for tool in first["body"]["tools"]} == {
        "query_library_seats",
        "query_canteen_menu",
    }
    assert [m["role"] for m in second["body"]["messages"]][-2:] == ["assistant", "tool"]
    tool_message = second["body"]["messages"][-1]
    assert tool_message["tool_call_id"] == "call_1"
    assert json.loads(tool_message["content"])["data"]["available"] == 42


def test_test_connection_success_and_failure_classification(mock_server):
    server = mock_server
    server.state["mode"] = "plain_ok"
    ok = checks.test_connection(server.config)
    assert ok["ok"] is True
    assert ok["error"] is None
    assert ok["latency_ms"] >= 0
    assert ok["steps"] and all(step["ok"] for step in ok["steps"])
    assert "tools" not in server.state["received"][0]["body"]

    for mode, code, retryable in [
        ("auth", "AUTH", False),
        ("rate", "RATE_LIMIT", True),
        ("server_error", "MODEL_UNAVAILABLE", True),
        ("bad_json", "MODEL_PROTOCOL", False),
    ]:
        server.state["mode"] = mode
        result = checks.test_connection(server.config)
        assert result["ok"] is False
        assert result["error"]["code"] == code
        assert result["error"]["retryable"] is retryable
        assert API_KEY not in json.dumps(result, ensure_ascii=False)


def test_test_connection_timeout(mock_server):
    server = mock_server
    server.state["mode"] = "slow"
    config = ModelConfig(
        provider="custom",
        base_url=server.base_url,
        model="mock-model",
        api_key=API_KEY,
        timeout_s=0.2,
    )
    started = time.perf_counter()
    result = checks.test_connection(config)
    elapsed = time.perf_counter() - started
    assert result["ok"] is False
    assert result["error"]["code"] == "MODEL_TIMEOUT"
    assert result["error"]["retryable"] is True
    assert elapsed < 0.7


def test_tool_call_detection_success_and_missing_call(mock_server):
    server = mock_server
    server.state["mode"] = "tool_flow"
    result = checks.test_tool_call(server.config)
    assert result["ok"] is True
    assert result["error"] is None
    assert [step["name"] for step in result["steps"]] == [
        "选择工具",
        "生成参数",
        "执行模拟工具",
        "回传结果并生成回答",
    ]
    assert all(step["ok"] for step in result["steps"])

    server.state["mode"] = "no_tool"
    failed = checks.test_tool_call(server.config)
    assert failed["ok"] is False
    assert failed["error"]["code"] == "TOOL_TEST_FAILED"
    assert failed["steps"][0]["ok"] is False
    assert API_KEY not in json.dumps(failed, ensure_ascii=False)


def test_parse_response_handles_opencode_reasoning_and_protocol_errors():
    tool_data = {
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "reasoning": "先查座位",
                    "tool_calls": [
                        {
                            "id": "c1",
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
    parsed = parse_response(tool_data, opencode=True)
    assert parsed["tool_calls"] == [
        {"id": "c1", "name": "query_library_seats", "args": {"floor": 3}}
    ]
    assert parsed["assistant_message"]["reasoning_content"] == "先查座位"

    generic = parse_response(tool_data, opencode=False)
    assert "reasoning_content" not in generic["assistant_message"]

    bad_cases = [
        {},
        {"choices": []},
        {
            "choices": [
                {"finish_reason": "stop", "message": {"role": "assistant", "content": ""}}
            ]
        },
        {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "c1",
                                "type": "function",
                                "function": {
                                    "name": "query_library_seats",
                                    "arguments": "not-json",
                                },
                            }
                        ],
                    },
                }
            ]
        },
        {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "dup",
                                "type": "function",
                                "function": {"name": "a", "arguments": "{}"},
                            },
                            {
                                "id": "dup",
                                "type": "function",
                                "function": {"name": "b", "arguments": "{}"},
                            },
                        ],
                    },
                }
            ]
        },
    ]
    for data in bad_cases:
        with pytest.raises(ModelCallError) as caught:
            parse_response(data)
        assert caught.value.code == "MODEL_PROTOCOL"


def test_request_headers_and_address_validation(mock_server, monkeypatch):
    go = ModelConfig(
        provider="opencode-go",
        base_url=GO_URL,
        model=GO_MODEL,
        api_key="go-key",
    )
    headers = request_headers(go, "session-1", True)
    assert headers["x-opencode-session"] == "session-1"
    assert headers["Authorization"] == "Bearer go-key"

    plain = ModelConfig(provider="ollama", base_url="http://127.0.0.1:11434/v1", model="m")
    headers = request_headers(plain, "session-1", False)
    assert "Authorization" not in headers
    assert "x-opencode-session" not in headers

    with pytest.raises(ModelCallError) as caught:
        ModelClient("s", ModelConfig(provider="opencode-go", base_url=GO_URL, model=GO_MODEL))
    assert caught.value.code == "AUTH"

    for base_url in (
        "ftp://example.com/v1",
        "http://example.com/v1",
        "https://user:pass@example.com/v1",
        "https://example.com/v1?x=1",
    ):
        client = ModelClient(
            "s", ModelConfig(provider="custom", base_url=base_url, model="m", api_key="k")
        )
        with pytest.raises(ModelCallError) as caught:
            client.call_model([], [])
        assert caught.value.code == "MODEL_PROTOCOL"


def test_environment_key_is_bound_to_preset_address(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "env-key-123")
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "go-key-456")
    assert env_key_for("deepseek", "https://api.deepseek.com/") == "env-key-123"
    assert env_key_for("deepseek", "https://api.deepseek.com") == "env-key-123"
    assert env_key_for("deepseek", "https://other.example/v1") == ""
    assert env_key_for("custom", "https://api.deepseek.com") == ""
    assert env_key_for("opencode-go", GO_URL) == "go-key-456"
    assert env_key_for("opencode-go", "https://opencode.ai/inference/go/openai/v1") == ""


def test_fetch_models_returns_ids_and_names(mock_server):
    models = fetch_models(mock_server.config)
    assert models == [
        {"id": "mock-model", "name": "Mock Model"},
        {"id": "mock-model-2", "name": "Mock Two"},
    ]
    result = checks.list_models(mock_server.config)
    assert result["ok"] is True
    assert result["error"] is None
    assert result["models"] == models
    assert API_KEY not in json.dumps(result, ensure_ascii=False)
