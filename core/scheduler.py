"""SM-2 复习调度（规格 P3）。

纯函数：不改数据库，只根据一次答题质量推进记忆状态。
quality 取 0-5：>= 3 视为记住，< 3 视为遗忘（上层把"答对/答错"映射过来）。

间隔规则（标准 SM-2）：
  第 1 次记住 → 1 天
  第 2 次记住 → 6 天
  之后每次 → 上一个间隔 × EF
  遗忘        → 重置 repetitions，明天再来
EF 递推：EF' = EF + (0.1 - (5-q) × (0.08 + (5-q) × 0.02))，下限 1.3。
"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta

from core.models import Word

MIN_EF = 1.3
DEFAULT_EF = 2.5
QUALITY_CORRECT = 5
QUALITY_WRONG = 2


def _clamp_quality(quality: int) -> int:
    try:
        q = int(quality)
    except (TypeError, ValueError):
        q = 0
    return max(0, min(5, q))


def next_ef(ef: float | None, quality: int) -> float:
    """按 SM-2 公式推进难度因子。"""
    q = _clamp_quality(quality)
    base = DEFAULT_EF if ef is None else float(ef)
    delta = 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)
    return max(MIN_EF, round(base + delta, 2))


def next_state(
    repetitions: int | None,
    interval_days: int | None,
    ef: float,
    quality: int,
) -> tuple[int, int]:
    """返回 (新的重复次数, 新的间隔天数)。"""
    q = _clamp_quality(quality)
    if q < 3:
        return 0, 1
    reps = (repetitions or 0) + 1
    if reps == 1:
        return reps, 1
    if reps == 2:
        return reps, 6
    return reps, max(1, round(max(interval_days or 1, 1) * ef))


def sm2_next_review(
    ef: float,
    interval_days: int,
    repetitions: int,
    quality: int,
    today: date | None = None,
) -> tuple[float, int, int, date]:
    """按一次答题结果推进 SM-2，返回 (新 ef, 新间隔, 新重复次数, 下次复习日)。

    纯函数：不改数据库。供 services/study_service.py 与测试直接使用。
    """
    try:
        q = int(quality)
    except (TypeError, ValueError):
        raise ValueError(f"quality 必须是 0~5 的整数，实际 {quality!r}")
    if not 0 <= q <= 5:
        raise ValueError(f"quality 必须是 0~5 的整数，实际 {quality}")
    new_ef = next_ef(ef, q)
    reps, interval = next_state(repetitions, interval_days, new_ef, q)
    day = today or date.today()
    return new_ef, interval, reps, day + timedelta(days=interval)


def review(
    word: Word,
    quality: int,
    today: date | None = None,
    ahead: bool = False,
) -> Word:
    """按一次答题结果推进记忆状态，返回新的 Word（不写库）。

    ahead=True 表示这词还没到期就被抽来复习了（词不够时提前过一遍）。
    这种情况下答对了也不把间隔往前推，只把计时器从今天重新起算，
    否则天天提前练会把间隔撑得虚高。
    """
    q = _clamp_quality(quality)
    day = today or date.today()
    ef = next_ef(word.ef, q)
    reps, interval = next_state(word.repetitions, word.interval_days, ef, q)
    correct = q >= 3
    if ahead and correct and (word.interval_days or 0) > 1:
        interval = max(1, int(word.interval_days or 1))
        reps = max(1, int(word.repetitions or 0))
    now = datetime.now().isoformat(timespec="seconds")

    return replace(
        word,
        ef=ef,
        repetitions=reps,
        interval_days=interval,
        correct_count=(word.correct_count or 0) + (1 if correct else 0),
        wrong_count=(word.wrong_count or 0) + (0 if correct else 1),
        review_count=(word.review_count or 0) + 1,
        last_review=now,
        next_review=(day + timedelta(days=interval)).isoformat(),
        mastered=1 if (correct and reps >= 3 and interval >= 7) else (word.mastered or 0),
        updated_at=now,
    )
