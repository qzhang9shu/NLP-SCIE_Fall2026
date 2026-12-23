"""Local model configuration and a read-only Function Calling probe."""

import ctypes
import json
import re
import sys
from ctypes import wintypes

from agent import (
    DEFAULT_BASE_URL, STRING, ChatCompletions, ModelError, cleaned_calls, function, normalize_base_url,
)
from library import LibraryError


ON_WINDOWS = sys.platform == "win32"


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def protect_with_windows(value, encrypt):
    buffer = ctypes.create_string_buffer(value)
    source = DataBlob(len(value), ctypes.addressof(buffer))
    result = DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    local_free = ctypes.WinDLL("kernel32").LocalFree
    local_free.argtypes = [ctypes.c_void_p]
    local_free.restype = ctypes.c_void_p
    transform = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    transform.argtypes = [ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                          ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob)]
    transform.restype = wintypes.BOOL
    try:
        # CRYPTPROTECT_UI_FORBIDDEN, using the current Windows user scope.
        if not transform(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.memset(ctypes.addressof(buffer), 0, ctypes.sizeof(buffer))
        if result.data:
            ctypes.memset(result.data, 0, result.size)
            local_free(result.data)


class ModelSettings:
    def __init__(self, default):
        self.default = default
        self.session = None

    def active(self, db):
        if self.session is not None:
            return self.session, "session"
        row = db.execute("SELECT base_url, model, protected_key FROM model_settings WHERE id = 1").fetchone()
        if not row:
            return self.default, "environment" if self.default.ready else "unset"
        key = ""
        if ON_WINDOWS:
            try:
                key = protect_with_windows(row["protected_key"], encrypt=False).decode("ascii")
            except (OSError, UnicodeError):
                return ChatCompletions(row["base_url"], row["model"], ""), "key_unavailable"
        return ChatCompletions(row["base_url"], row["model"], key), "saved" if key else "key_unavailable"

    def status(self, db):
        model, source = self.active(db)
        try:
            base_url = normalize_base_url(model.base_url)
        except ValueError:
            base_url = DEFAULT_BASE_URL
        return {"base_url": base_url, "model": model.model, "has_key": bool(model.key),
                "configured": model.ready, "source": source, "persistent_keys": ON_WINDOWS}

    def candidate(self, db, params):
        base, model, key = params.get("base_url"), params.get("model"), params.get("api_key", "")
        if not isinstance(base, str) or not 1 <= len(base) <= 500:
            raise LibraryError("invalid_provider", "请填写模型服务的接口地址。")
        try:
            base = normalize_base_url(base)
        except ValueError:
            raise LibraryError("invalid_provider", "请填写有效的 HTTPS 地址，或本机 HTTP 地址。") from None
        if not isinstance(model, str) or not 1 <= len(model.strip()) <= 160 or not re.fullmatch(r"[!-~]+", model.strip()):
            raise LibraryError("invalid_model", "请填写服务商提供的模型标识。")
        if not isinstance(key, str):
            raise LibraryError("invalid_key", "请填写有效的 API 密钥。")
        key = key.strip()
        if key and (len(key) > 1024 or not re.fullmatch(r"[!-~]+", key)):
            raise LibraryError("invalid_key", "请填写有效的 API 密钥。")
        if not key:
            old, _ = self.active(db)
            try:
                same_service = normalize_base_url(old.base_url) == base
            except ValueError:
                same_service = False
            if same_service:
                key = old.key
            if not key:
                raise LibraryError("key_required", "请填写这个服务地址对应的 API 密钥。")
        return ChatCompletions(base, model.strip(), key)

    def save(self, db, model):
        if not ON_WINDOWS:
            self.session = model
            return
        try:
            key = protect_with_windows(model.key.encode("ascii"), encrypt=True)
        except (OSError, UnicodeError):
            raise LibraryError("key_storage_failed", "Windows 无法加密保存密钥。请检查当前用户的系统凭据环境。") from None
        db.execute("""INSERT INTO model_settings VALUES (1, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET base_url=excluded.base_url,
                model=excluded.model, protected_key=excluded.protected_key""",
                   (model.base_url, model.model, key))
        db.commit()


PROBE = [
    function("check_connection", "测试工具调用连通性。请将用户指定的 value 原样传入。",
             {"value": STRING}, ("value",))
]


def check_connection(model):
    model.timeout = 12
    messages = [
        {"role": "system", "content": "这是连接测试。请调用 check_connection，把用户提供的 value 原样传入。收到工具结果后用一句话确认完成。"},
        {"role": "user", "content": "请测试工具调用，value 为 library-seat-test。"},
    ]
    calls = cleaned_calls(model(messages, tools=PROBE))
    if len(calls) != 1 or calls[0]["function"]["name"] != "check_connection":
        raise ModelError("模型可以响应，但没有按要求调用测试工具。请检查该模型的 Function Calling 支持。")
    call = calls[0]
    try:
        args = json.loads(call["function"]["arguments"])
    except json.JSONDecodeError:
        args = None
    if args != {"value": "library-seat-test"}:
        raise ModelError("模型返回的测试工具参数有误，请检查模型的结构化工具调用支持。")
    messages.extend([
        {"role": "assistant", "content": None, "tool_calls": calls},
        {"role": "tool", "tool_call_id": call["id"], "content": '{"ok": true}'},
    ])
    final = model(messages, tools=PROBE)
    if cleaned_calls(final) or not isinstance(final.get("content"), str) or not final["content"].strip():
        raise ModelError("模型调用了测试工具，但未能读取工具返回并生成回答。")
