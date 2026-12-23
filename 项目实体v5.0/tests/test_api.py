import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

SECRET = "test-secret-key-xyz-12345"


class _ModelHandler(BaseHTTPRequestHandler):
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
        self.server.auth_headers.append(self.headers.get("Authorization"))
        if "tools" not in body:
            self._send(
                {
                    "choices": [
                        {"finish_reason": "stop", "message": {"role": "assistant", "content": "连接正常"}}
                    ]
                }
            )
            return
        messages = body.get("messages", [])
        tool_messages = [m for m in messages if m.get("role") == "tool"]
        if tool_messages:
            result = json.loads(tool_messages[-1]["content"])
            available = result["data"]["available"]
            self._send(
                {
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": f"图书馆三楼还有 {available} 个空位（模拟数据）。",
                            },
                        }
                    ]
                }
            )
            return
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
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def model_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _ModelHandler)
    httpd.auth_headers = []
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    try:
        yield f"http://{host}:{port}/v1", httpd
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)


@pytest.fixture
def api_client(tmp_path, monkeypatch, model_server):
    base_url, httpd = model_server
    monkeypatch.setattr("api.app.EVENT_PATH", tmp_path / "web_events.jsonl")
    monkeypatch.setattr("campus_agent.providers.credentials.ENV_FILE", tmp_path / "missing.env")
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    from api.app import create_app

    app = create_app()
    with TestClient(app) as client:
        yield client, base_url, httpd, tmp_path


def create_custom_config(client, base_url, **overrides):
    payload = {
        "provider": "custom",
        "base_url": base_url,
        "model": "mock-model",
        "api_key": SECRET,
        "timeout_s": 30,
        "temperature": None,
        "max_tokens": None,
    }
    payload.update(overrides)
    response = client.post("/api/configs", json=payload)
    return response


def parse_sse(text: str):
    frames = []
    for frame in text.split("\n\n"):
        if not frame.strip():
            continue
        event = "message"
        data_lines = []
        for raw in frame.split("\n"):
            line = raw.rstrip("\r")
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            frames.append((event, json.loads("\n".join(data_lines))))
    return frames


def test_presets_and_default_config_and_key_is_not_echoed(api_client):
    client, base_url, httpd, _ = api_client
    presets = client.get("/api/presets").json()
    assert presets["demo_today"] == "2026-12-16"
    verified = [item for item in presets["presets"] if item["verified"]]
    assert [item["id"] for item in verified] == ["opencode-go"]
    assert len(presets["presets"]) == 10

    configs = client.get("/api/configs").json()["configs"]
    assert len(configs) == 1
    assert configs[0]["provider"] == "opencode-go"
    assert configs[0]["has_key"] is False
    assert configs[0]["key_source"] == "none"
    assert "api_key" not in json.dumps(configs)

    created = client.post(
        "/api/configs",
        json={
            "provider": "custom",
            "base_url": base_url,
            "model": "mock-model",
            "api_key": SECRET,
        },
    )
    assert created.status_code == 200
    body = created.json()
    assert body["config"]["has_key"] is True
    assert body["config"]["key_source"] == "session"
    assert SECRET not in created.text
    assert "api_key" not in body["config"]


def test_config_base_url_change_drops_old_key_and_tests(api_client):
    client, base_url, httpd, _ = api_client
    config = create_custom_config(client, base_url).json()["config"]
    config_id = config["id"]

    plain_with_key = {
        "provider": "custom",
        "base_url": base_url,
        "model": "mock-model",
        "api_key": None,
        "timeout_s": 30,
        "temperature": None,
        "max_tokens": None,
        "config_id": config_id,
    }
    conn = client.post("/api/configs/test-connection", json=plain_with_key)
    assert conn.status_code == 200
    assert conn.json()["ok"] is True
    assert httpd.auth_headers[-1] == "Bearer " + SECRET

    tools = client.post("/api/configs/test-tools", json=plain_with_key)
    assert tools.status_code == 200
    tools_body = tools.json()
    assert tools_body["ok"] is True
    assert [step["name"] for step in tools_body["steps"]] == [
        "选择工具",
        "生成参数",
        "执行模拟工具",
        "回传结果并生成回答",
    ]
    assert SECRET not in tools.text

    moved_payload = {
        "provider": "custom",
        "base_url": base_url + "/moved",
        "model": "mock-model",
        "api_key": None,
        "timeout_s": 30,
        "temperature": None,
        "max_tokens": None,
    }
    moved = client.put(f"/api/configs/{config_id}", json=moved_payload).json()["config"]
    assert moved["has_key"] is False
    assert moved["key_source"] == "none"

    retry = client.post(
        "/api/configs/test-connection",
        json={**moved_payload, "config_id": config_id},
    )
    assert retry.status_code == 200
    assert httpd.auth_headers[-1] is None
    assert SECRET not in retry.text

    restored = client.put(
        f"/api/configs/{config_id}",
        json={**moved_payload, "base_url": base_url, "api_key": "fresh-key-98765"},
    ).json()["config"]
    assert restored["has_key"] is True
    assert restored["key_source"] == "session"

    preserved = client.put(
        f"/api/configs/{config_id}",
        json={**moved_payload, "base_url": base_url, "model": "mock-model-2", "api_key": None},
    ).json()["config"]
    assert preserved["has_key"] is True
    assert preserved["key_source"] == "session"

    deleted = client.delete(f"/api/configs/{config_id}")
    assert deleted.status_code == 200
    assert all(item["id"] != config_id for item in client.get("/api/configs").json()["configs"])


def test_model_list_endpoint_uses_saved_key_without_echo(api_client):
    client, base_url, _, _ = api_client
    config = create_custom_config(client, base_url).json()["config"]
    response = client.post(
        "/api/configs/models",
        json={
            "provider": "custom",
            "base_url": base_url,
            "model": "mock-model",
            "api_key": None,
            "timeout_s": 30,
            "temperature": None,
            "max_tokens": None,
            "config_id": config["id"],
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["ok"] is True
    assert [item["id"] for item in result["models"]] == ["mock-model", "mock-model-2"]
    assert result["error"] is None
    assert SECRET not in response.text


def test_invalid_config_is_rejected_without_echoing_secret(api_client):
    client, base_url, _, _ = api_client
    bad = {"provider": "opencode-go", "base_url": "https://evil.example/v1", "model": "x", "api_key": SECRET}
    response = client.post("/api/configs", json=bad)
    assert response.status_code == 422
    assert SECRET not in response.text

    bad_http = {
        "provider": "custom",
        "base_url": "http://example.com/v1",
        "model": "x",
        "api_key": SECRET,
    }
    response = client.post("/api/configs", json=bad_http)
    assert response.status_code == 422
    assert SECRET not in response.text

    bad_type = {**bad_http, "api_key": 12345}
    response = client.post("/api/configs", json=bad_type)
    assert response.status_code == 422
    assert SECRET not in response.text


def test_chat_streams_real_events_and_persists_redacted_trace(api_client):
    client, base_url, _, tmp_path = api_client
    config = create_custom_config(client, base_url).json()["config"]
    conversation = client.post("/api/conversations").json()["conversation"]
    conversation_id = conversation["id"]

    with client.stream(
        "POST",
        f"/api/conversations/{conversation_id}/messages",
        json={"message": "图书馆三楼还有空位吗？", "config_id": config["id"]},
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        text = "".join(response.iter_text())

    frames = parse_sse(text)
    trace_events = [data for event, data in frames if event == "trace"]
    ends = [data for event, data in frames if event == "end"]
    assert [event["type"] for event in trace_events] == [
        "user_input",
        "tool_call",
        "tool_result",
        "final_answer",
    ]
    assert trace_events[1]["payload"] == {
        "name": "query_library_seats",
        "args": {"floor": 3},
    }
    assert trace_events[2]["payload"]["data"]["available"] == 42
    assert len(ends) == 1
    assert "42" in ends[0]["answer"]

    detail = client.get(f"/api/conversations/{conversation_id}").json()["conversation"]
    assert detail["title"] == "图书馆三楼还有空位吗？"
    assert len(detail["turns"]) == 1
    assert detail["turns"][0]["question"] == "图书馆三楼还有空位吗？"
    assert detail["turns"][0]["answer"] == ends[0]["answer"]
    assert len(detail["turns"][0]["events"]) == 4

    traces = client.get("/api/traces").json()["traces"]
    assert len(traces) == 1
    trace_id = traces[0]["trace_id"]
    trace_detail = client.get(f"/api/traces/{trace_id}").json()
    assert trace_detail["events"] == trace_events
    events_file = (tmp_path / "web_events.jsonl").read_text(encoding="utf-8")
    assert events_file.count("\n") == 4
    assert SECRET not in events_file
    assert "sk-" not in events_file


def test_chat_routes_block_missing_key_and_unknown_ids(api_client):
    client, _, _, _ = api_client
    configs = client.get("/api/configs").json()["configs"]
    default_id = configs[0]["id"]
    conversation = client.post("/api/conversations").json()["conversation"]
    response = client.post(
        f"/api/conversations/{conversation['id']}/messages",
        json={"message": "图书馆三楼还有空位吗？", "config_id": default_id},
    )
    assert response.status_code == 400
    assert "API Key" in response.json()["detail"]

    missing_conversation = client.post(
        "/api/conversations/not-exist/messages",
        json={"message": "你好", "config_id": default_id},
    )
    assert missing_conversation.status_code == 404

    missing_config = client.post(
        f"/api/conversations/{conversation['id']}/messages",
        json={"message": "你好", "config_id": "not-exist"},
    )
    assert missing_config.status_code == 404

    empty = client.post(
        f"/api/conversations/{conversation['id']}/messages",
        json={"message": "   ", "config_id": default_id},
    )
    assert empty.status_code == 400

    assert client.get("/api/traces/not-exist").status_code == 404
    assert client.get("/api/conversations/not-exist").status_code == 404


def test_sessions_isolate_saved_credentials(api_client):
    client, base_url, _, _ = api_client
    created = create_custom_config(client, base_url)
    assert created.status_code == 200
    assert len(client.get("/api/configs").json()["configs"]) == 2

    from fastapi.testclient import TestClient
    from api.app import create_app

    with TestClient(create_app()) as other:
        configs = other.get("/api/configs").json()["configs"]
        assert len(configs) == 1
        assert configs[0]["provider"] == "opencode-go"
    assert any(
        item["provider"] == "custom" for item in client.get("/api/configs").json()["configs"]
    )
