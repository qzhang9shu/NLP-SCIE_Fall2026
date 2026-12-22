"""services.reminder 每日计划单测。"""
from __future__ import annotations

from datetime import datetime

from core.models import StudyLog, Word
from core.study_log_repo import create as log_create
from core.word_repo import create as word_create
from services.reminder import today_summary


def test_empty_no_tasks_is_done(tmp_db):
    s = today_summary()
    assert s["due"] == 0
    assert s["new"] == 0
    assert s["total"] == 0
    assert s["done"] is True
    assert s["progress"] == 1.0


def test_due_and_new_counts(tmp_db):
    word_create(Word(word="due1", meaning="到期", review_count=1, next_review="2000-01-01"))
    word_create(Word(word="new1", meaning="新词"))
    word_create(Word(word="new2", meaning="新词"))

    s = today_summary()
    assert s["due"] == 1
    assert s["new"] == 2
    assert s["new_available"] == 2
    assert s["total"] == 3


def test_new_target_capped_by_available(tmp_db):
    # 仅 2 个新词，daily_goal_new 默认 20 → 目标被可用数封顶为 2
    word_create(Word(word="a", meaning="A"))
    word_create(Word(word="b", meaning="B"))

    s = today_summary()
    assert s["goal_new"] == 20
    assert s["new"] == 2


def test_progress_and_done(tmp_db):
    word_create(Word(word="due1", meaning="到期", review_count=1, next_review="2000-01-01"))
    word_create(Word(word="new1", meaning="新词"))
    now = datetime.now().isoformat(timespec="seconds")
    log_create(StudyLog(word="due1", remembered=1, ts=now))

    s = today_summary()
    assert s["today_done"] == 1
    assert s["progress"] == 0.5
    assert s["done"] is False


def test_goal_achieved_when_all_done(tmp_db):
    word_create(Word(word="due1", meaning="到期", review_count=1, next_review="2000-01-01"))
    now = datetime.now().isoformat(timespec="seconds")
    log_create(StudyLog(word="due1", remembered=1, ts=now))

    s = today_summary()
    assert s["due"] == 1
    assert s["today_done"] == 1
    assert s["progress"] == 1.0
    assert s["done"] is True
