"""services.study_service 单测：队列、判分、日志。"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from core import study_log_repo, word_repo
from core.models import Word
from services.study_service import StudyService


def _add(word: str, **kw) -> None:
    word_repo.create(Word(word=word, meaning=f"{word}义", **kw))


def test_grade_wrong_answer_ef_decreases_next_tomorrow(tmp_db):
    _add("apple")
    svc = StudyService()
    result = svc.grade("apple", "en2zh", 0)

    w = word_repo.get_by_word("apple")
    assert w.review_count == 1
    assert w.wrong_count == 1
    assert w.correct_count == 0
    assert w.repetitions == 0
    assert w.interval_days == 1
    assert w.ef == pytest.approx(1.7, abs=1e-9)  # 2.5 - 0.8
    assert w.next_review == (date.today() + timedelta(days=1)).isoformat()

    assert result["remembered"] == 0
    assert result["next_review"] == w.next_review


def test_grade_correct_answer_records(tmp_db):
    _add("apple")
    svc = StudyService()
    result = svc.grade("apple", "en2zh", 5)

    w = word_repo.get_by_word("apple")
    assert w.correct_count == 1
    assert w.repetitions == 1
    assert w.ef == pytest.approx(2.6, abs=1e-9)
    assert result["remembered"] == 1


def test_grade_writes_study_log(tmp_db):
    _add("apple")
    svc = StudyService()
    svc.grade("apple", "en2zh", 4)

    logs = study_log_repo.get_by_word("apple")
    assert len(logs) == 1
    assert logs[0].mode == "en2zh"
    assert logs[0].quality == 4
    assert logs[0].remembered == 1
    assert logs[0].interval_before == 0


def test_grade_unknown_word_raises(tmp_db):
    svc = StudyService()
    with pytest.raises(KeyError):
        svc.grade("nonexistent", "en2zh", 3)


def test_grade_invalid_quality_raises(tmp_db):
    _add("apple")
    svc = StudyService()
    with pytest.raises(ValueError):
        svc.grade("apple", "en2zh", 9)


def test_today_queue_prioritizes_high_risk(tmp_db):
    today = date.today()
    # 高风险：稳定性低、距上次复习久
    _add(
        "high_risk",
        review_count=1,
        next_review="2000-01-01",
        last_review=(today - timedelta(days=10)).isoformat(),
        stability=0.5,
    )
    # 低风险：稳定性高、刚复习过
    _add(
        "low_risk",
        review_count=1,
        next_review="2000-01-01",
        last_review=(today - timedelta(days=1)).isoformat(),
        stability=5.0,
    )
    # 新词
    _add("new_word")

    svc = StudyService()
    queue = svc.today_queue()
    words = [w.word for w in queue]
    assert words[0] == "high_risk"
    assert "low_risk" in words
    assert "new_word" in words
    # 高风险词在低风险词之前
    assert words.index("high_risk") < words.index("low_risk")


def test_make_options_contains_correct_meaning(tmp_db):
    _add("apple")
    _add("book")
    _add("cat")
    _add("dog")
    svc = StudyService()
    apple = word_repo.get_by_word("apple")
    options = svc.make_options(apple, count=4)
    assert "apple义" in options
    assert len(options) == 4
    assert len(set(options)) == 4  # 无重复
