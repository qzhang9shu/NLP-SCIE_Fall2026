"""core.scheduler SM-2 参数化单测（断言精确数值）。"""
from __future__ import annotations

from datetime import date

import pytest

from core.scheduler import sm2_next_review

D = date(2026, 1, 1)


def test_wrong_answer_resets_to_tomorrow():
    ef, interval, reps, next_date = sm2_next_review(2.5, 10, 3, 0, today=D)
    assert interval == 1
    assert reps == 0
    assert next_date == date(2026, 1, 2)


def test_first_correct_answer_interval_one_day():
    ef, interval, reps, next_date = sm2_next_review(2.5, 0, 0, 5, today=D)
    assert interval == 1
    assert reps == 1
    assert next_date == date(2026, 1, 2)


def test_second_correct_answer_interval_six_days():
    ef, interval, reps, next_date = sm2_next_review(2.5, 1, 1, 5, today=D)
    assert interval == 6
    assert reps == 2
    assert next_date == date(2026, 1, 7)


def test_third_correct_answer_interval_grows_by_ef():
    # rep=2, interval=6, ef=2.6 -> interval=round(6*2.6)=16
    ef, interval, reps, next_date = sm2_next_review(2.6, 6, 2, 5, today=D)
    assert interval == 16
    assert reps == 3
    assert next_date == date(2026, 1, 17)


@pytest.mark.parametrize(
    "q,expected_ef",
    [
        (5, 2.6),   # +0.1
        (4, 2.5),   # +0.0
        (3, 2.36),  # -0.14
        (2, 2.18),  # -0.32
        (1, 1.96),  # -0.54
        (0, 1.7),   # -0.8
    ],
)
def test_ef_update_values(q, expected_ef):
    ef, _, _, _ = sm2_next_review(2.5, 0, 0, q, today=D)
    assert ef == pytest.approx(expected_ef, abs=1e-9)


def test_ef_never_below_floor():
    ef, _, _, _ = sm2_next_review(1.3, 0, 0, 0, today=D)
    assert ef == 1.3


def test_invalid_quality_raises():
    with pytest.raises(ValueError):
        sm2_next_review(2.5, 0, 0, 6)
    with pytest.raises(ValueError):
        sm2_next_review(2.5, 0, 0, -1)
