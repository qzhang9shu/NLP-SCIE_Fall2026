"""Local configuration for a Chat Completions-compatible tutor."""
from contextlib import suppress
import ipaddress
import json
import os
from pathlib import Path
import tempfile
from threading import RLock
from urllib.parse import urlsplit


def _loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def can_connect(config):
    parsed = urlsplit(config.get("LLM_BASE_URL", ""))
    return bool(config.get("LLM_API_KEY") or _loopback(parsed.hostname))


class ModelSettings:
    def __init__(self, path, defaults):
        self.path = Path(path)
        self.defaults = defaults.copy()
        self.lock = RLock()

    def current(self):
        with self.lock:
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                stored = {}
            config = {**self.defaults, **stored}
            return {"enabled": config.get("enabled", can_connect(config)), **config}

    @staticmethod
    def public(config):
        return {"enabled": config["enabled"], "base_url": config["LLM_BASE_URL"],
                "model": config["LLM_MODEL"], "has_key": bool(config["LLM_API_KEY"]),
                "mode": "online" if config["enabled"] and can_connect(config) else "offline"}

    def draft(self, enabled, base_url, model, api_key, clear_key=False):
        base_url = base_url.strip().rstrip("/").removesuffix("/chat/completions")
        model = model.strip()
        parsed = urlsplit(base_url)
        if (parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or
                parsed.password or parsed.query or parsed.fragment or any(c.isspace() for c in base_url) or
                (parsed.scheme == "http" and not _loopback(parsed.hostname))):
            raise ValueError("请输入 HTTPS API 地址。HTTP 仅用于本机模型服务。")
        if not model or any(c in model for c in "\r\n"):
            raise ValueError("请输入服务商提供的模型 ID。")
        previous = self.current()
        old_url = urlsplit(previous["LLM_BASE_URL"])
        old_key = previous["LLM_API_KEY"] if (parsed.scheme, parsed.netloc) == (old_url.scheme, old_url.netloc) else ""
        key = "" if clear_key else api_key.strip() or old_key
        if key and (not key.isascii() or any(c.isspace() for c in key)):
            raise ValueError("API 密钥须为不含空格的完整字符串。")
        config = {"enabled": enabled, "LLM_BASE_URL": base_url, "LLM_MODEL": model, "LLM_API_KEY": key}
        if enabled and not can_connect(config):
            raise ValueError("启用在线模式前，请填写服务商 API 密钥。")
        return config

    def save(self, **fields):
        with self.lock:
            config = self.draft(**fields)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix=".model-", suffix=".tmp", delete=False) as handle:
                temporary = Path(handle.name)
                json.dump(config, handle, ensure_ascii=False)
            try:
                os.replace(temporary, self.path)
            finally:
                with suppress(FileNotFoundError):
                    temporary.unlink()
        return self.public(config)

