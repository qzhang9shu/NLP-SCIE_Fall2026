"""services.analytics 遗忘分析单测。"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from core.models import StudyLog, Word
from core.study_log_repo import create as log_create
from core.word_repo import create as word_create
from services.analytics import (
    calendar_accuracy,
    daily_trend,
    fit_forgetting_curve,
    memory_curve,
    risk_ranking,
)


def _log(word, remembered, elapsed_days=0, ts="2026-01-01T10:00:00"):
    log_create(StudyLog(word=word, remembered=remembered, elapsed_days=elapsed_days, ts=ts))


def test_memory_curve_buckets(tmp_db):
    _log("a", 1, elapsed_days=1)
    _log("b", 0, elapsed_days=1)
    _log("c", 1, elapsed_days=3)
    assert memory_curve() == [(1, 0.5), (3, 1.0)]


def test_fit_forgetting_curve(tmp_db):
    # t=1 rate=0.5；t=2 rate=0.25 → 拟合 S ≈ 1.4427
    _log("a1", 1, elapsed_days=1)
    _log("a2", 0, elapsed_days=1)
    _log("b1", 1, elapsed_days=2)
    _log("b2", 0, elapsed_days=2)
    _log("b3", 0, elapsed_days=2)
    _log("b4", 0, elapsed_days=2)
    S = fit_forgetting_curve()
    assert S == pytest.approx(1.4427, abs=0.01)


def test_risk_ranking_orders_by_risk(tmp_db):
    today = date.today()
    word_create(
        Word(
            word="high",
            meaning="高",
            review_count=1,
            stability=0.5,
            last_review=(today - timedelta(days=10)).isoformat(),
            next_review="2000-01-01",
        )
    )
    word_create(
        Word(
            word="low",
            meaning="低",
            review_count=1,
            stability=5.0,
            last_review=(today - timedelta(days=1)).isoformat(),
            next_review="2000-01-01",
        )
    )
    word_create(Word(word="new", meaning="新"))  # 未复习，应被排除

    ranking = risk_ranking()
    words = [r["word"] for r in ranking]
    assert "new" not in words
    assert words[0] == "high"
    assert words[1] == "low"
    assert ranking[0]["risk"] > ranking[1]["risk"]


def test_daily_trend_new_and_review(tmp_db):
    _log("a", 1, ts="2026-01-01T10:00:00")
    _log("b", 1, ts="2026-01-01T10:00:00")
    _log("a", 1, ts="2026-01-02T10:00:00")
    _log("c", 1, ts="2026-01-02T10:00:00")

    by_date = {t["date"]: t for t in daily_trend()}
    assert by_date["2026-01-01"]["new"] == 2
    assert by_date["2026-01-01"]["review"] == 0
    assert by_date["2026-01-02"]["new"] == 1
    assert by_date["2026-01-02"]["review"] == 1


def test_daily_trend_mastered_after_three_remembered(tmp_db):
    _log("a", 1, ts="2026-01-01T10:00:00")
    _log("a", 1, ts="2026-01-02T10:00:00")
    _log("a", 1, ts="2026-01-03T10:00:00")

    by_date = {t["date"]: t for t in daily_trend()}
    assert by_date["2026-01-03"]["mastered"] == 1


def test_calendar_accuracy(tmp_db):
    _log("a", 1, ts="2026-01-01T10:00:00")
    _log("b", 0, ts="2026-01-01T10:00:00")
    _log("c", 1, ts="2026-01-02T10:00:00")

    by_date = {c["date"]: c for c in calendar_accuracy()}
    assert by_date["2026-01-01"]["accuracy"] == 0.5
    assert by_date["2026-01-02"]["accuracy"] == 1.0


def test_empty_data_does_not_crash(tmp_db):
    assert memory_curve() == []
    assert fit_forgetting_curve() is None
    assert risk_ranking() == []
    assert daily_trend() == []
    assert calendar_accuracy() == []
