"""settings 表 CRUD（键值配置）与 Settings dataclass 组装。"""
from __future__ import annotations

from contextlib import closing

from core.database import get_connection
from core.models import Settings


def get(key: str, default: str | None = None) -> str | None:
    with closing(get_connection()) as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default


def set(key: str, value: str) -> None:
    with closing(get_connection()) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )
        conn.commit()


def get_all() -> dict[str, str]:
    with closing(get_connection()) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


def delete(key: str) -> None:
    with closing(get_connection()) as conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        conn.commit()


def _as_int(value: str | None, default: int) -> int:
    try:
        return int(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _as_float(value: str | None, default: float) -> float:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def load_settings() -> Settings:
    """从 settings 表组装 Settings（带默认值）。"""
    kv = get_all()
    order = (kv.get("order_mode") or "").strip()
    if order not in ("review_first", "new_first", "mixed"):
        order = "review_first"
    return Settings(
        daily_goal_new=_as_int(kv.get("daily_goal_new"), 20),
        daily_goal_review=_as_int(kv.get("daily_goal_review"), 50),
        daily_ratio=_as_float(kv.get("daily_ratio"), 2.5),
        order_mode=order,
        team_name=(kv.get("team_name") or "Group 5").strip() or "Group 5",
        theme=kv.get("theme") or "light",
        online_enabled=_as_bool(kv.get("online_enabled"), True),
        dict_providers=kv.get("dict_providers") or "{}",
        api_keys=kv.get("api_keys") or "{}",
        llm_base_url=(kv.get("llm_base_url") or "").strip(),
        llm_api_key=(kv.get("llm_api_key") or "").strip(),
        llm_model=(kv.get("llm_model") or "").strip(),
    )


def save_settings(s: Settings) -> None:
    """把 Settings 写入 settings 表。"""
    entries = {
        "daily_goal_new": str(s.daily_goal_new),
        "daily_goal_review": str(s.daily_goal_review),
        "daily_ratio": str(s.daily_ratio),
        "order_mode": s.order_mode,
        "team_name": s.team_name,
        "theme": s.theme,
        "online_enabled": "1" if s.online_enabled else "0",
        "dict_providers": s.dict_providers,
        "api_keys": s.api_keys,
        "llm_base_url": s.llm_base_url,
        "llm_api_key": s.llm_api_key,
        "llm_model": s.llm_model,
    }
    with closing(get_connection()) as conn:
        for key, value in entries.items():
            conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
        conn.commit()
