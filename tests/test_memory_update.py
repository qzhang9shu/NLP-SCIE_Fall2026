"""core.memory_update 单测：权重/EMA/窗口/等级映射/仅对错触发。"""
from __future__ import annotations

import pytest

from core.memory_store import get_word_memory, mastery_level
from core.memory_update import update_global_profile, update_word_memory


def test_consecutive_wrong_increases_weight_and_decreases_ema(tmp_db):
    update_word_memory("apple", False, 0)
    update_word_memory("apple", False, 0)
    p = get_word_memory("apple")
    assert p["wrong_count"] == 2
    assert p["correct_count"] == 0
    assert p["weight"] == 3.0  # 1.0 + 1.0 + 1.0
    assert p["ema_accuracy"] == 0.0  # 始终答错 → ema 保持 0


def test_correct_decreases_weight_but_not_below_min(tmp_db):
    update_word_memory("apple", True, 5)
    update_word_memory("apple", True, 5)
    update_word_memory("apple", True, 5)
    p = get_word_memory("apple")
    assert p["weight"] == 0.1  # 1.0→0.5→0.1→0.1（下限）
    assert p["correct_count"] == 3


def test_recent_window_capped_at_20(tmp_db):
    for i in range(25):
        update_word_memory("apple", i % 2 == 0, i % 6)
    p = get_word_memory("apple")
    assert len(p["recent"]) == 20
    # 保留的是最近 20 条（最后一条 quality = 24 % 6 = 0）
    assert p["recent"][-1]["q"] == 0


def test_update_word_memory_creates_profile_when_missing(tmp_db):
    assert get_word_memory("apple") is None
    p = update_word_memory("apple", True, 4)
    assert p["word"] == "apple"
    assert p["correct_count"] == 1
    assert get_word_memory("apple") == p


def test_ema_initial_value(tmp_db):
    update_word_memory("a", True, 5)
    assert get_word_memory("a")["ema_accuracy"] == pytest.approx(0.2)
    update_word_memory("b", False, 0)
    assert get_word_memory("b")["ema_accuracy"] == 0.0


def test_update_global_profile_pure(tmp_db):
    profile = {"correct_count": 0, "wrong_count": 0, "total_reviews": 0, "ema_accuracy": 0.0}
    updated = update_global_profile(profile, True)
    assert updated["correct_count"] == 1
    assert updated["wrong_count"] == 0
    assert updated["total_reviews"] == 1
    assert updated["ema_accuracy"] == pytest.approx(0.2)
    # 不修改入参
    assert profile["correct_count"] == 0


@pytest.mark.parametrize(
    "correct,wrong,weight,ema,expected",
    [
        (0, 0, 1.0, 0.0, "new"),
        (1, 5, 1.5, 0.3, "weak"),
        (5, 0, 0.5, 0.9, "mastered"),
        (2, 1, 1.0, 0.6, "learning"),
    ],
)
def test_mastery_level_mapping(correct, wrong, weight, ema, expected):
    p = {
        "correct_count": correct,
        "wrong_count": wrong,
        "weight": weight,
        "ema_accuracy": ema,
    }
    assert mastery_level(p) == expected


def test_dict_lookup_does_not_write_memory(tmp_db):
    """查词/浏览不触发记忆写入（只在对错事件触发）。"""
    from core.models import DictEntry
    from services.dict_service import DictService

    class FakeProvider:
        name = "fake"

        def query(self, word):
            return DictEntry(word=word, source="fake")

    DictService(FakeProvider()).query("apple")
    assert get_word_memory("apple") is None  # 查词未写记忆
