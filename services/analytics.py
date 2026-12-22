"""遗忘分析与统计聚合（FR-06/07/10）。

所有函数基于 core/*_repo 的数据，纯计算，不写 SQL。
"""
from __future__ import annotations

import math
from datetime import date

from core import study_log_repo, word_repo
from core.forgetting import INITIAL_STABILITY
from core.forgetting import risk as forgetting_risk


def _today() -> date:
    return date.today()


def _days_since(date_str: str, today: date) -> int:
    if not date_str:
        return 0
    try:
        return max(0, (today - date.fromisoformat(date_str)).days)
    except ValueError:
        return 0


def memory_curve() -> list[tuple[int, float]]:
    """按 elapsed_days 分桶统计实际记住率，返回 [(days, rate)]。"""
    logs = study_log_repo.get_all()
    buckets: dict[int, list[int]] = {}  # days -> [total, remembered]
    for log in logs:
        d = log.elapsed_days
        bucket = buckets.setdefault(d, [0, 0])
        bucket[0] += 1
        bucket[1] += log.remembered
    return [
        (d, remembered / total)
        for d, (total, remembered) in sorted(buckets.items())
    ]


def fit_forgetting_curve() -> float | None:
    """最小二乘拟合 R(t)=exp(-t/S)，返回全局稳定性 S；无法拟合返回 None。

    线性化：ln(R) = -t/S，对 0<R<1 的点做过原点最小二乘，斜率=-1/S。
    """
    xs: list[float] = []
    ys: list[float] = []
    for t, r in memory_curve():
        if 0.0 < r < 1.0:
            xs.append(float(t))
            ys.append(math.log(r))
    if not xs:
        return None
    slope = sum(x * y for x, y in zip(xs, ys)) / sum(x * x for x in xs)
    if slope >= 0:
        return None  # 数据不呈指数衰减
    return -1.0 / slope


def risk_ranking(limit: int = 20) -> list[dict]:
    """按遗忘风险 risk=1-exp(-Δt/S) 降序返回高风险词。"""
    today = _today()
    ranked = []
    for w in word_repo.get_all():
        if w.review_count == 0:
            continue
        S = w.stability if w.stability is not None else INITIAL_STABILITY
        elapsed = _days_since(w.last_review, today)
        ranked.append(
            {
                "word": w.word,
                "meaning": w.meaning,
                "risk": round(forgetting_risk(elapsed, S), 4),
                "stability": round(S, 4),
                "elapsed_days": elapsed,
            }
        )
    ranked.sort(key=lambda x: x["risk"], reverse=True)
    return ranked[: max(0, limit)]


def daily_trend() -> list[dict]:
    """每日新学 / 复习 / 掌握数量。"""
    logs = sorted(study_log_repo.get_all(), key=lambda l: l.ts)

    first_seen: dict[str, str] = {}
    new_count: dict[str, int] = {}
    review_count: dict[str, int] = {}
    for log in logs:
        d = log.ts[:10]
        if log.word not in first_seen:
            first_seen[log.word] = d
            new_count[d] = new_count.get(d, 0) + 1
        else:
            review_count[d] = review_count.get(d, 0) + 1

    # 掌握：从日志重建（连续 3 次 remembered=1 → 掌握）
    streak: dict[str, int] = {}
    mastered_count: dict[str, int] = {}
    mastered_seen: set[str] = set()
    for log in logs:
        d = log.ts[:10]
        if log.remembered:
            streak[log.word] = streak.get(log.word, 0) + 1
            if streak[log.word] >= 3 and log.word not in mastered_seen:
                mastered_count[d] = mastered_count.get(d, 0) + 1
                mastered_seen.add(log.word)
        else:
            streak[log.word] = 0

    dates = sorted(set(new_count) | set(review_count) | set(mastered_count))
    return [
        {
            "date": d,
            "new": new_count.get(d, 0),
            "review": review_count.get(d, 0),
            "mastered": mastered_count.get(d, 0),
        }
        for d in dates
    ]


def calendar_accuracy() -> list[dict]:
    """每日正确率（热力图数据），返回 [{date, accuracy}]。"""
    buckets: dict[str, list[int]] = {}
    for log in study_log_repo.get_all():
        d = log.ts[:10]
        bucket = buckets.setdefault(d, [0, 0])
        bucket[0] += 1
        bucket[1] += log.remembered
    return [
        {"date": d, "accuracy": round(remembered / total, 4)}
        for d, (total, remembered) in sorted(buckets.items())
    ]
