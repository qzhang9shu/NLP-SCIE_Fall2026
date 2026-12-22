"""core.study_log_repo CRUD 单测。"""
from __future__ import annotations

from core.models import StudyLog
from core.study_log_repo import count, create, get_all, get_by_word


def test_create_and_query(tmp_db):
    create(
        StudyLog(
            word="apple",
            mode="en2zh",
            quality=4,
            interval_before=1,
            elapsed_days=2,
            remembered=1,
            ts="2024-06-01T10:00:00",
        )
    )
    create(StudyLog(word="apple", quality=0, remembered=0))
    create(StudyLog(word="book", quality=5, remembered=1))

    assert count() == 3
    assert len(get_all()) == 3

    logs = get_by_word("apple")
    assert len(logs) == 2
    assert logs[0].mode == "en2zh"
    assert logs[0].quality == 4
    assert logs[0].elapsed_days == 2
    assert logs[0].remembered == 1
    assert logs[0].ts == "2024-06-01T10:00:00"


def test_create_sets_default_timestamp(tmp_db):
    new_id = create(StudyLog(word="apple"))
    logs = get_by_word("apple")
    assert len(logs) == 1
    assert logs[0].ts != ""
