"""core.models 数据模型单测。"""
from __future__ import annotations

from core.models import DictEntry, Settings, StudyLog, Word


def test_word_defaults():
    w = Word(word="apple", meaning="苹果")
    assert w.word == "apple"
    assert w.meaning == "苹果"
    assert w.id is None
    assert w.ef == 2.5
    assert w.interval_days == 0
    assert w.repetitions == 0
    assert w.correct_count == 0


def test_word_field_access_by_name():
    # 硬性约束：用字段名访问，而非元组下标
    w = Word(word="apple", meaning="苹果", correct_count=3, wrong_count=1)
    assert w.correct_count == 3
    assert w.wrong_count == 1


def test_study_log_defaults():
    log = StudyLog(word="apple")
    assert log.word == "apple"
    assert log.quality == 0
    assert log.remembered == 0


def test_settings_defaults():
    s = Settings()
    assert s.daily_goal_new == 20
    assert s.daily_goal_review == 50
    assert s.theme == "light"
    assert s.online_enabled is True


def test_dict_entry_defaults():
    d = DictEntry(word="apple")
    assert d.word == "apple"
    assert d.definitions == []
    assert d.translations == []
    assert d.source == "offline"
