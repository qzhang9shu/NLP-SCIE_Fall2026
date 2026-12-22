"""记忆强度与艾宾浩斯遗忘曲线。

把 SM-2 的调度参数（ef / interval_days / repetitions / last_review）
解释成一个可展示、可验证的"回忆概率"模型：

    R(t) = exp(-t / S)

  t —— 距上次复习的天数
  S —— 记忆稳定性（天数），由 SM-2 状态推导：
       S = max(1, interval) * (1 + 0.25 * repetitions) * (ef / 2.5)

S 越大，曲线下降越慢，表示记得越牢。strength = R * 100，
即"此刻还能想起这个词的概率（%）"，这是本项目 memory 系统的核心指标。

同时提供艾宾浩斯复习节点表，用于在界面上标出"你正处在第几轮"。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime

# 艾宾浩斯经典复习节点（天）：每轮在记忆即将衰退时复习一次
EBBINGHAUS_DAYS: tuple[float, ...] = (1, 2, 4, 7, 15, 30, 60)

STAGE_LABELS: tuple[tuple[int, str], ...] = (
    (0, "新词"),
    (1, "第一轮"),
    (3, "第二轮"),
    (5, "第三轮"),
    (7, "熟练"),
    (10, "长期记忆"),
)


@dataclass
class MemoryPoint:
    """遗忘曲线上的一个采样点。"""

    day: int
    retention: float

    def to_dict(self) -> dict:
        return {"day": self.day, "retention": round(self.retention, 4)}


def parse_date(value: str | None) -> date | None:
    """把库里存的各种日期字符串解析成 date，失败返回 None。"""
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[: len(fmt) + 2].strip(), fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def days_since(value: str | None, today: date | None = None) -> float | None:
    """距某个日期过了多少天（可为小数，不足一天按 0 算）。"""
    d = parse_date(value)
    if d is None:
        return None
    today = today or date.today()
    return float(max(0, (today - d).days))


def stability(word) -> float:
    """推导记忆稳定性 S（天）。"""
    explicit = getattr(word, "stability", None)
    if explicit:
        try:
            return max(0.5, float(explicit))
        except (TypeError, ValueError):
            pass
    interval = max(0, int(getattr(word, "interval_days", 0) or 0))
    reps = max(0, int(getattr(word, "repetitions", 0) or 0))
    try:
        ef = float(getattr(word, "ef", 2.5) or 2.5)
    except (TypeError, ValueError):
        ef = 2.5
    return max(1.0, float(interval)) * (1 + 0.25 * reps) * (ef / 2.5)


def retention(word, today: date | None = None) -> float:
    """此刻的回忆概率 R ∈ [0,1]；没复习过的词返回 0。"""
    t = days_since(getattr(word, "last_review", ""), today)
    if t is None:
        return 0.0
    s = stability(word)
    if s <= 0:
        return 0.0
    return max(0.0, min(1.0, math.exp(-t / s)))


def strength(word, today: date | None = None) -> int:
    """记忆强度 0~100，界面直接展示这个数。"""
    return int(round(retention(word, today) * 100))


def stage_index(word) -> int:
    reps = int(getattr(word, "repetitions", 0) or 0)
    idx = 0
    for i, (threshold, _) in enumerate(STAGE_LABELS):
        if reps >= threshold:
            idx = i
    return idx


def stage_label(word) -> str:
    return STAGE_LABELS[stage_index(word)][1]


def curve(word, days: int = 30, today: date | None = None) -> list[MemoryPoint]:
    """从"今天"往后 days 天的遗忘曲线（假设不再复习）。

    起点用当前 retention，之后按 exp(-t/S) 继续衰减，t 从上次复习算起。
    """
    s = stability(word)
    elapsed = days_since(getattr(word, "last_review", ""), today)
    points: list[MemoryPoint] = []
    for d in range(days + 1):
        base = (elapsed or 0.0) + d
        r = math.exp(-base / s) if s > 0 else 0.0
        points.append(MemoryPoint(day=d, retention=max(0.0, min(1.0, r))))
    return points


def summarize(words, today: date | None = None) -> dict:
    """整本词本的记忆概览：平均强度、分桶、下一轮节点。"""
    today = today or date.today()
    learned = [w for w in words if getattr(w, "last_review", "")]
    scores = [strength(w, today) for w in learned]
    avg = round(sum(scores) / len(scores), 1) if scores else 0.0

    buckets = {"strong": 0, "medium": 0, "weak": 0}
    for sc in scores:
        if sc >= 80:
            buckets["strong"] += 1
        elif sc >= 50:
            buckets["medium"] += 1
        else:
            buckets["weak"] += 1

    due = 0
    for w in words:
        nxt = parse_date(getattr(w, "next_review", ""))
        if nxt is not None and nxt <= today:
            due += 1

    return {
        "total": len(words),
        "learned": len(learned),
        "average_strength": avg,
        "buckets": buckets,
        "due": due,
        "states": {label: sum(1 for w in words if stage_label(w) == label)
                   for _, label in STAGE_LABELS},
    }


def next_ebbinghaus_day(repetitions: int) -> float:
    """按艾宾浩斯节点表，当前轮次下一次该复习的间隔（天）。"""
    reps = max(0, int(repetitions or 0))
    if reps >= len(EBBINGHAUS_DAYS):
        return EBBINGHAUS_DAYS[-1]
    return EBBINGHAUS_DAYS[reps]
