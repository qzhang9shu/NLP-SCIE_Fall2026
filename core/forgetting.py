"""遗忘曲线模型（规格 7.2）。"""
from __future__ import annotations

import math

MIN_STABILITY = 0.1
DEFAULT_GAIN = 0.1
INITIAL_STABILITY = 1.0  # 新词（无历史）的初始稳定性（天）


def update_stability(S: float, q: int, a: float = DEFAULT_GAIN) -> float:
    """复习后更新稳定性：S' = S * (1 + a * (q - 3))，下限 0.1。"""
    new_s = S * (1 + a * (q - 3))
    return max(new_s, MIN_STABILITY)


def retention(t: float, S: float) -> float:
    """记忆保留率 R(t) = exp(-t / S)。"""
    if S <= 0:
        return 0.0
    return math.exp(-t / S)


def risk(elapsed_days: float, S: float) -> float:
    """遗忘风险 risk = 1 - exp(-Δt / S)。"""
    return 1.0 - retention(elapsed_days, S)
