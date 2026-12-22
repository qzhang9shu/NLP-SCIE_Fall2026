"""记忆更新逻辑：对错统计、权重调整、EMA、有界窗口（规格 7.3）。

只对「首次学习」「复习答对/答错」触发更新；查词/浏览不写记忆。
"""
from __future__ import annotations

from datetime import datetime

from core import memory_store
from core.memory_store import (
    RECENT_MAX,
    WEIGHT_CORRECT,
    WEIGHT_INITIAL,
    WEIGHT_MIN,
    WEIGHT_WRONG,
    mastery_level,
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _apply_result(profile: dict, result: bool, quality: int) -> dict:
    """对档案应用一次对错结果（纯更新，返回新档案）。"""
    profile["correct_count"] = profile.get("correct_count", 0)
    profile["wrong_count"] = profile.get("wrong_count", 0)
    profile["ema_accuracy"] = profile.get("ema_accuracy", 0.0)
    profile["weight"] = profile.get("weight", WEIGHT_INITIAL)
    profile["recent"] = list(profile.get("recent", []))

    if result:
        profile["correct_count"] += 1
        profile["weight"] = max(WEIGHT_MIN, profile["weight"] - WEIGHT_CORRECT)
    else:
        profile["wrong_count"] += 1
        profile["weight"] += WEIGHT_WRONG

    profile["ema_accuracy"] = round(
        0.2 * (1 if result else 0) + 0.8 * profile["ema_accuracy"], 4
    )
    profile["last_quality"] = quality
    profile["recent"].append({"q": quality, "ts": _now()})
    profile["recent"] = profile["recent"][-RECENT_MAX:]
    profile["mastery_level"] = mastery_level(profile)
    return profile


def update_word_memory(word: str, result: bool, quality: int) -> dict:
    """更新单词档案：读取→更新→落库→返回。"""
    profile = memory_store.get_word_memory(word) or memory_store.default_word_profile(
        word
    )
    profile = _apply_result(profile, result, quality)
    memory_store.upsert(memory_store.WORD_SCOPE, word, profile)
    return profile


def update_global_profile(profile: dict, result: bool) -> dict:
    """更新全局档案（纯函数，返回更新后的 dict，由调用方落库）。"""
    updated = dict(profile)
    updated["correct_count"] = updated.get("correct_count", 0)
    updated["wrong_count"] = updated.get("wrong_count", 0)
    updated["total_reviews"] = updated.get("total_reviews", 0)
    updated["ema_accuracy"] = updated.get("ema_accuracy", 0.0)

    if result:
        updated["correct_count"] += 1
    else:
        updated["wrong_count"] += 1
    updated["total_reviews"] += 1
    updated["ema_accuracy"] = round(
        0.2 * (1 if result else 0) + 0.8 * updated["ema_accuracy"], 4
    )
    return updated
