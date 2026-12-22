"""每日计划与到期提醒计算（FR-08/09，Web 版）。"""
from __future__ import annotations

from datetime import date

from core import study_log_repo, word_repo
from core.settings_repo import load_settings


def today_summary() -> dict:
    """今日任务汇总：待复习 / 新词目标 / 进度 / 是否达成目标（打卡）。"""
    today = date.today().isoformat()
    settings = load_settings()

    words = word_repo.get_all()
    due = [
        w
        for w in words
        if w.review_count > 0 and w.next_review and w.next_review <= today
    ]
    new_available = sum(1 for w in words if w.review_count == 0)
    new_target = min(settings.daily_goal_new, new_available)

    logs = study_log_repo.get_all()
    today_done = sum(1 for log in logs if log.ts.startswith(today))

    total_tasks = len(due) + new_target
    if total_tasks == 0:
        progress = 1.0
        done = True
    else:
        progress = min(1.0, today_done / total_tasks)
        done = progress >= 1.0

    return {
        "due": len(due),
        "new": new_target,
        "new_available": new_available,
        "total": len(words),
        "today_done": today_done,
        "progress": round(progress, 4),
        "done": done,
        "goal_new": settings.daily_goal_new,
        "goal_review": settings.daily_goal_review,
    }
