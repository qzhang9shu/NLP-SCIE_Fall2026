"""Synchronous OpenAI-compatible client. Never log request bodies or headers."""
from __future__ import annotations

import json
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit

from .credentials import GO_URL, ModelConfig, load_config
from .presets import get_preset, normalize_base_url

_ERRORS = {
    "AUTH": "请检查项目的模型密钥配置。",
    "MODEL_TIMEOUT": "模型请求超时，请稍后重试。",
    "RATE_LIMIT": "模型服务请求频率受限，请稍后重试。",
    "MODEL_UNAVAILABLE": "暂时无法连接模型服务，请稍后重试。",
    "MODEL_PROTOCOL": "模型返回的内容或工具参数格式异常，请重新提问。",
}
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ModelCallError(Exception):
    def __init__(self, code, message=None):
        if isinstance(code, dict):
            code = code["code"]
        self.code = code
        self.error = {
            "code": code,
            "message": message or _ERRORS[code],
            "retryable": code in {"MODEL_TIMEOUT", "RATE_LIMIT", "MODEL_UNAVAILABLE"},
        }
        super().__init__(self.error["message"])


def _required(value):
    if not isinstance(value, str) or not value.strip():
        raise ModelCallError("MODEL_PROTOCOL")
    return value


def _reject_constant(value):
    raise ValueError("Non-finite number")


def request_headers(config: ModelConfig, session_id: str, is_opencode: bool) -> dict:
    headers = {"Content-Type": "application/json"}
    if config.api_key:
        headers["Authorization"] = "Bearer " + config.api_key
    if is_opencode:
        headers["x-opencode-session"] = session_id
    return headers


def fetch_models(config: ModelConfig, session_id: str = "model-list") -> list[dict]:
    """Fetch the OpenAI-compatible /models list; the caller may fall back to manual input."""
    cfg = config
    target = urlsplit((cfg.base_url or "").strip())
    host = target.hostname
    allowed_scheme = target.scheme == "https" or (
        target.scheme == "http" and host in _LOOPBACK_HOSTS
    )
    if (
        not allowed_scheme
        or not host
        or target.username is not None
        or target.password is not None
        or target.query
        or target.fragment
    ):
        raise ModelCallError("MODEL_PROTOCOL", "请检查模型服务地址。")
    is_opencode = normalize_base_url(cfg.base_url) == GO_URL
    headers = request_headers(cfg, session_id, is_opencode)
    path = target.path.rstrip("/") + "/models"
    timeout = float(cfg.timeout_s)
    conn = None
    try:
        if target.scheme == "https":
            conn = HTTPSConnection(host, target.port, timeout=timeout)
        else:
            conn = HTTPConnection(host, target.port, timeout=timeout)
        conn.request("GET", path, None, headers)
        response = conn.getresponse()
        status = response.status
        if status in (401, 403):
            raise ModelCallError("AUTH")
        if status == 429:
            raise ModelCallError("RATE_LIMIT")
        if status in (408, 504):
            raise ModelCallError("MODEL_TIMEOUT")
        if status >= 500:
            raise ModelCallError("MODEL_UNAVAILABLE")
        if status != 200:
            raise ModelCallError("MODEL_PROTOCOL", "该接口不支持获取模型列表，请手动填写模型名称。")
        data = json.loads(response.read())
    except ModelCallError:
        raise
    except TimeoutError:
        raise ModelCallError("MODEL_TIMEOUT") from None
    except (HTTPException, OSError):
        raise ModelCallError("MODEL_UNAVAILABLE") from None
    except (ValueError, RecursionError):
        raise ModelCallError("MODEL_PROTOCOL") from None
    finally:
        if conn is not None:
            conn.close()
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise ModelCallError("MODEL_PROTOCOL", "模型列表响应格式异常，请手动填写模型名称。")
    models: list[dict] = []
    seen: set[str] = set()
    for item in data["data"]:
        if not isinstance(item, dict):
            continue
        ident = item.get("id")
        if not isinstance(ident, str) or not ident.strip():
            continue
        ident = ident.strip()
        if ident in seen:
            continue
        seen.add(ident)
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            name = ident
        models.append({"id": ident, "name": name.strip()})
    return models


def parse_response(data: dict, *, opencode: bool = False) -> dict:
    """Validate a chat completion and normalize tool calls for the Agent."""
    try:
        choice = data["choices"][0]
        reason = choice["finish_reason"]
        message = dict(choice["message"])
        if message.get("role") != "assistant":
            raise ModelCallError("MODEL_PROTOCOL")
        content = message.get("content")
        raw_calls = message.get("tool_calls")
        if raw_calls is None:
            raw_calls = []
        if not isinstance(raw_calls, list) or (content is not None and not isinstance(content, str)):
            raise ModelCallError("MODEL_PROTOCOL")
        if reason == "stop" and not raw_calls:
            _required(content)
        elif reason == "tool_calls" and raw_calls:
            pass
        else:
            raise ModelCallError("MODEL_PROTOCOL")

        calls, ids = [], set()
        for item in raw_calls:
            ident = _required(item["id"])
            if ident in ids or item["type"] != "function":
                raise ModelCallError("MODEL_PROTOCOL")
            ids.add(ident)
            fn = item["function"]
            args = json.loads(_required(fn["arguments"]), parse_constant=_reject_constant)
            if not isinstance(args, dict):
                raise ModelCallError("MODEL_PROTOCOL")
            calls.append({"id": ident, "name": _required(fn["name"]), "args": args})

        assistant_message = {"role": "assistant", "content": content}
        if raw_calls:
            assistant_message["tool_calls"] = raw_calls
        if opencode:
            reasoning = message.get("reasoning_content")
            if reasoning is None:
                reasoning = message.get("reasoning") or ""
            assistant_message["reasoning_content"] = reasoning
        elif message.get("reasoning_content") is not None:
            assistant_message["reasoning_content"] = message["reasoning_content"]
        return {
            "content": content,
            "tool_calls": calls,
            "finish_reason": reason,
            "assistant_message": assistant_message,
        }
    except ModelCallError:
        raise
    except (KeyError, ValueError, TypeError, IndexError, RecursionError):
        raise ModelCallError("MODEL_PROTOCOL") from None


class ModelClient:
    """A configured endpoint. Credentials stay inside the config object."""

    def __init__(self, session_id: str, config: ModelConfig | None = None):
        try:
            self.config = config if config is not None else load_config()
        except (ValueError, OSError):
            raise ModelCallError("AUTH", "请检查模型配置文件和服务地址。") from None
        self.session_id = session_id
        cfg = self.config
        preset = get_preset(cfg.provider)
        requires_key = preset["requires_key"] if preset else False
        if requires_key and not cfg.api_key:
            raise ModelCallError("AUTH")
        if cfg.provider == "opencode-go" and normalize_base_url(cfg.base_url) != GO_URL:
            raise ModelCallError("MODEL_PROTOCOL", "OpenCode Go 接口地址不匹配。")

    def call_model(self, messages, tools):
        cfg = self.config
        target = urlsplit((cfg.base_url or "").strip())
        host = target.hostname
        allowed_scheme = target.scheme == "https" or (
            target.scheme == "http" and host in _LOOPBACK_HOSTS
        )
        if (
            not allowed_scheme
            or not host
            or target.username is not None
            or target.password is not None
            or target.query
            or target.fragment
        ):
            raise ModelCallError("MODEL_PROTOCOL", "请检查模型服务地址。")
        if not isinstance(cfg.model, str) or not cfg.model.strip():
            raise ModelCallError("MODEL_PROTOCOL", "请填写模型名称。")

        is_opencode = normalize_base_url(cfg.base_url) == GO_URL
        headers = request_headers(cfg, self.session_id, is_opencode)
        payload = {"model": cfg.model, "messages": messages}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if cfg.temperature is not None:
            payload["temperature"] = cfg.temperature
        if cfg.max_tokens is not None:
            payload["max_tokens"] = cfg.max_tokens
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (ValueError, TypeError, RecursionError):
            raise ModelCallError("MODEL_PROTOCOL") from None

        path = target.path.rstrip("/") + "/chat/completions"
        timeout = float(cfg.timeout_s)
        conn = None
        try:
            if target.scheme == "https":
                conn = HTTPSConnection(host, target.port, timeout=timeout)
            else:
                conn = HTTPConnection(host, target.port, timeout=timeout)
            conn.request("POST", path, body, headers)
            response = conn.getresponse()
            status = response.status
            if status in (401, 403):
                raise ModelCallError("AUTH")
            if status == 429:
                raise ModelCallError("RATE_LIMIT")
            if status in (408, 504):
                raise ModelCallError("MODEL_TIMEOUT")
            if status >= 500:
                raise ModelCallError("MODEL_UNAVAILABLE")
            if status != 200:
                raise ModelCallError("MODEL_PROTOCOL")
            return parse_response(json.loads(response.read()), opencode=is_opencode)
        except ModelCallError:
            raise
        except TimeoutError:
            raise ModelCallError("MODEL_TIMEOUT") from None
        except (HTTPException, OSError):
            raise ModelCallError("MODEL_UNAVAILABLE") from None
        except (ValueError, RecursionError):
            raise ModelCallError("MODEL_PROTOCOL") from None
        finally:
            if conn is not None:
                conn.close()
