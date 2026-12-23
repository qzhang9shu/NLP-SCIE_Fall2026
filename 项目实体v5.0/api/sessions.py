"""Per-browser-session settings, conversations and event persistence."""
from __future__ import annotations

import json
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from campus_agent.agent import ConversationHistory
from campus_agent.providers.credentials import GO_MODEL, GO_URL, ModelConfig
from campus_agent.providers.presets import env_key_for, get_preset, normalize_base_url
from campus_agent.trace import TraceError, TraceWriter, redact_text, replay_events

ROOT = Path(__file__).resolve().parent.parent
EVENT_PATH = ROOT / "logs" / "web_events.jsonl"
EVAL_DIR = ROOT / "eval" / "results"
COOKIE_NAME = "campus_session"
DEFAULT_CONFIG_ID = "cfg-opencode-go-default"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class ApiError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _clean_key(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _validate_fields(provider, base_url, model, timeout_s, temperature, max_tokens):
    preset = get_preset(provider)
    if preset is None:
        raise ApiError(422, "未知服务商预设。")
    base = normalize_base_url(base_url or "")
    if provider == "opencode-go" and base != GO_URL:
        raise ApiError(422, "OpenCode Go 接口地址必须为 " + GO_URL)
    if not base:
        raise ApiError(422, "请填写接口地址。")
    parsed = urlsplit(base)
    allowed = parsed.scheme == "https" or (
        parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS
    )
    if (
        not allowed
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ApiError(
            422,
            "接口地址只支持 HTTPS，或本机回环地址的 HTTP 地址，且不能包含账号、查询参数或片段。",
        )
    name = (model or "").strip()
    if not name:
        raise ApiError(422, "请填写模型名称。")
    if len(name) > 200 or len(base) > 500:
        raise ApiError(422, "接口地址或模型名称过长。")
    timeout = float(timeout_s)
    if not 5 <= timeout <= 120:
        raise ApiError(422, "请求超时需在 5 到 120 秒之间。")
    temp = None if temperature is None else float(temperature)
    if temp is not None and not 0 <= temp <= 2:
        raise ApiError(422, "温度需在 0 到 2 之间。")
    max_tokens_value = None if max_tokens is None else int(max_tokens)
    if max_tokens_value is not None and not 1 <= max_tokens_value <= 100000:
        raise ApiError(422, "最大输出长度需在 1 到 100000 之间。")
    return provider, base, name, timeout, temp, max_tokens_value


@dataclass
class StoredConfig:
    id: str
    provider: str
    base_url: str
    model: str
    timeout_s: float = 60.0
    temperature: float | None = None
    max_tokens: int | None = None
    api_key: str | None = field(default=None, repr=False)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)


def _key_status(cfg: StoredConfig) -> tuple[bool, str]:
    if cfg.api_key:
        return True, "session"
    if env_key_for(cfg.provider, cfg.base_url):
        return True, "env"
    preset = get_preset(cfg.provider)
    if preset and preset["id"] == "ollama":
        return False, "not_required"
    return False, "none"


def _public_config(cfg: StoredConfig) -> dict:
    has_key, source = _key_status(cfg)
    preset = get_preset(cfg.provider) or {}
    return {
        "id": cfg.id,
        "provider": cfg.provider,
        "base_url": cfg.base_url,
        "model": cfg.model,
        "timeout_s": cfg.timeout_s,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
        "has_key": has_key,
        "key_source": source,
        "preset_name": preset.get("name", cfg.provider),
        "verified": bool(preset.get("verified")),
        "requires_key": bool(preset.get("requires_key", False)),
        "created_at": cfg.created_at,
        "updated_at": cfg.updated_at,
    }


def _model_config_from_stored(cfg: StoredConfig) -> ModelConfig:
    key = cfg.api_key or env_key_for(cfg.provider, cfg.base_url)
    return ModelConfig(
        base_url=cfg.base_url,
        model=cfg.model,
        api_key=key,
        provider=cfg.provider,
        timeout_s=cfg.timeout_s,
        temperature=cfg.temperature,
        max_tokens=cfg.max_tokens,
    )


def _model_config_from_payload(data: dict) -> ModelConfig:
    provider, base, model, timeout, temp, max_tok = _validate_fields(
        data.get("provider"),
        data.get("base_url"),
        data.get("model"),
        data.get("timeout_s", 60.0),
        data.get("temperature"),
        data.get("max_tokens"),
    )
    key = _clean_key(data.get("api_key"))
    return ModelConfig(
        base_url=base,
        model=model,
        api_key=key,
        provider=provider,
        timeout_s=timeout,
        temperature=temp,
        max_tokens=max_tok,
    )


@dataclass
class Conversation:
    id: str
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    title: str = "新对话"
    history: ConversationHistory = field(default_factory=ConversationHistory)
    turns: list[dict] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class Session:
    def __init__(self, session_id: str):
        self.id = session_id
        self.created_at = _now()
        self.updated_at = _now()
        self.lock = threading.RLock()
        self.configs: dict[str, StoredConfig] = {}
        self.conversations: dict[str, Conversation] = {}
        self.configs[DEFAULT_CONFIG_ID] = StoredConfig(
            id=DEFAULT_CONFIG_ID,
            provider="opencode-go",
            base_url=GO_URL,
            model=GO_MODEL,
        )

    def list_configs(self) -> list[dict]:
        with self.lock:
            return [_public_config(cfg) for cfg in self.configs.values()]

    def create_config(self, data: dict) -> dict:
        provider, base, model, timeout, temp, max_tok = _validate_fields(
            data.get("provider"),
            data.get("base_url"),
            data.get("model"),
            data.get("timeout_s", 60.0),
            data.get("temperature"),
            data.get("max_tokens"),
        )
        key = _clean_key(data.get("api_key"))
        with self.lock:
            cfg = StoredConfig(
                id="cfg-" + uuid.uuid4().hex[:10],
                provider=provider,
                base_url=base,
                model=model,
                timeout_s=timeout,
                temperature=temp,
                max_tokens=max_tok,
                api_key=key or None,
            )
            self.configs[cfg.id] = cfg
            self.updated_at = _now()
            return _public_config(cfg)

    def update_config(self, config_id: str, data: dict) -> dict:
        with self.lock:
            cfg = self.configs.get(config_id)
            if cfg is None:
                raise ApiError(404, "模型配置不存在。")
            provider, base, model, timeout, temp, max_tok = _validate_fields(
                data.get("provider"),
                data.get("base_url"),
                data.get("model"),
                data.get("timeout_s", 60.0),
                data.get("temperature"),
                data.get("max_tokens"),
            )
            key_input = _clean_key(data.get("api_key"))
            old_base = normalize_base_url(cfg.base_url)
            if key_input:
                key = key_input
            elif normalize_base_url(base) == old_base:
                key = cfg.api_key
            else:
                key = None
            cfg.provider = provider
            cfg.base_url = base
            cfg.model = model
            cfg.timeout_s = timeout
            cfg.temperature = temp
            cfg.max_tokens = max_tok
            cfg.api_key = key
            cfg.updated_at = _now()
            self.updated_at = _now()
            return _public_config(cfg)

    def delete_config(self, config_id: str) -> None:
        with self.lock:
            if config_id not in self.configs:
                raise ApiError(404, "模型配置不存在。")
            del self.configs[config_id]
            self.updated_at = _now()

    def test_model_config(self, data: dict) -> ModelConfig:
        existing = None
        config_id = data.get("config_id")
        if config_id:
            with self.lock:
                existing = self.configs.get(config_id)
            if existing is None:
                raise ApiError(404, "模型配置不存在。")
        candidate = _model_config_from_payload(data)
        if not candidate.api_key and existing is not None:
            if normalize_base_url(existing.base_url) == normalize_base_url(candidate.base_url):
                candidate = ModelConfig(
                    base_url=candidate.base_url,
                    model=candidate.model,
                    api_key=existing.api_key or "",
                    provider=candidate.provider,
                    timeout_s=candidate.timeout_s,
                    temperature=candidate.temperature,
                    max_tokens=candidate.max_tokens,
                )
        if not candidate.api_key:
            env_key = env_key_for(candidate.provider, candidate.base_url)
            if env_key:
                candidate = ModelConfig(
                    base_url=candidate.base_url,
                    model=candidate.model,
                    api_key=env_key,
                    provider=candidate.provider,
                    timeout_s=candidate.timeout_s,
                    temperature=candidate.temperature,
                    max_tokens=candidate.max_tokens,
                )
        return candidate

    def resolve_chat_config(self, config_id: str) -> ModelConfig:
        with self.lock:
            cfg = self.configs.get(config_id)
            if cfg is None:
                raise ApiError(404, "模型配置不存在，请重新选择。")
            model_cfg = _model_config_from_stored(cfg)
        preset = get_preset(cfg.provider)
        if preset and preset["requires_key"] and not model_cfg.api_key:
            raise ApiError(400, "当前模型配置缺少 API Key，请先到模型配置填写。")
        return model_cfg

    def list_conversations(self) -> list[dict]:
        with self.lock:
            conversations = sorted(
                self.conversations.values(), key=lambda c: c.updated_at, reverse=True
            )
            return [
                {
                    "id": conv.id,
                    "title": conv.title,
                    "created_at": conv.created_at,
                    "updated_at": conv.updated_at,
                    "turn_count": len(conv.turns),
                }
                for conv in conversations
            ]

    def create_conversation(self) -> dict:
        with self.lock:
            conv = Conversation(id="conv-" + uuid.uuid4().hex[:10])
            self.conversations[conv.id] = conv
            self.updated_at = _now()
            return self._public_conversation(conv)

    def get_conversation(self, conversation_id: str) -> Conversation:
        with self.lock:
            conv = self.conversations.get(conversation_id)
            if conv is None:
                raise ApiError(404, "对话不存在。")
            return conv

    def public_conversation(self, conversation_id: str) -> dict:
        return self._public_conversation(self.get_conversation(conversation_id))

    def _public_conversation(self, conv: Conversation) -> dict:
        return {
            "id": conv.id,
            "title": conv.title,
            "created_at": conv.created_at,
            "updated_at": conv.updated_at,
            "turns": list(conv.turns),
        }

    def delete_conversation(self, conversation_id: str) -> None:
        conv = self.get_conversation(conversation_id)
        if not conv.lock.acquire(blocking=False):
            raise ApiError(409, "当前对话正在回答，暂时不能删除。")
        try:
            with self.lock:
                self.conversations.pop(conversation_id, None)
                self.updated_at = _now()
        finally:
            conv.lock.release()

    def mark_question(self, conv: Conversation, question: str) -> None:
        with self.lock:
            if conv.title in ("", "新对话"):
                title = redact_text(question).strip()[:24]
                conv.title = title or "新对话"
            conv.updated_at = _now()

    def record_turn(
        self,
        conv: Conversation,
        question: str,
        answer: str,
        events: list[dict],
        config_id: str,
    ) -> None:
        with self.lock:
            conv.turns.append(
                {
                    "question": question,
                    "answer": answer,
                    "events": events,
                    "trace_id": conv.history.trace_id,
                    "config_id": config_id,
                }
            )
            conv.updated_at = _now()


class SessionStore:
    def __init__(self):
        self._lock = threading.RLock()
        self._sessions: dict[str, Session] = {}

    def get_or_create(self, session_id: str | None) -> tuple[Session, bool]:
        with self._lock:
            if session_id and session_id in self._sessions:
                return self._sessions[session_id], False
            new_id = session_id or uuid.uuid4().hex
            session = Session(new_id)
            self._sessions[new_id] = session
            return session, True


class WebEventStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._writer = TraceWriter(path)

    def handle(self, event: dict) -> dict:
        with self._lock:
            return self._writer.handle(event)

    def _events(self) -> list[dict]:
        with self._lock:
            if not self.path.exists():
                return []
            try:
                return replay_events(self.path)
            except TraceError as exc:
                raise ApiError(500, f"执行记录校验失败：{exc}") from exc

    def list_traces(self) -> list[dict]:
        events = self._events()
        groups: dict[str, dict] = {}
        for index, event in enumerate(events):
            trace_id = event["trace_id"]
            group = groups.get(trace_id)
            if group is None:
                group = {
                    "trace_id": trace_id,
                    "title": "",
                    "event_count": 0,
                    "last_type": "",
                    "elapsed_ms": 0,
                    "order": index,
                }
                groups[trace_id] = group
            if event["type"] == "user_input" and not group["title"]:
                group["title"] = event["payload"]["text"][:60]
            group["event_count"] += 1
            group["last_type"] = event["type"]
            group["elapsed_ms"] = event["elapsed_ms"]
            group["order"] = index
        ordered = sorted(groups.values(), key=lambda item: item["order"], reverse=True)
        for item in ordered:
            item.pop("order", None)
        return ordered

    def get_trace(self, trace_id: str) -> list[dict]:
        events = [event for event in self._events() if event["trace_id"] == trace_id]
        if not events:
            raise ApiError(404, "未找到执行记录。")
        return events


def list_evaluation_summaries() -> list[dict]:
    runs = []
    if EVAL_DIR.is_dir():
        for path in EVAL_DIR.glob("*.summary.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                runs.append(data)
    runs.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    return runs
