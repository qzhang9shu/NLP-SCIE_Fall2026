"""core.forgetting 遗忘模型单测。"""
from __future__ import annotations

import math

import pytest

from core.forgetting import retention, risk, update_stability


def test_update_stability_increases_when_q_above_3():
    assert update_stability(1.0, 5) == pytest.approx(1.2)
    assert update_stability(1.0, 4) == pytest.approx(1.1)


def test_update_stability_unchanged_when_q_3():
    assert update_stability(1.0, 3) == pytest.approx(1.0)


def test_update_stability_decreases_when_q_below_3():
    assert update_stability(1.0, 0) == pytest.approx(0.7)
    assert update_stability(1.0, 2) == pytest.approx(0.9)


def test_update_stability_floor():
    assert update_stability(0.05, 0) == pytest.approx(0.1)


def test_retention_values():
    assert retention(0, 1.0) == pytest.approx(1.0)
    assert retention(1, 1.0) == pytest.approx(math.exp(-1))
    assert retention(0, 0) == 0.0  # S<=0 无意义，返回 0


def test_risk_values():
    assert risk(0, 1.0) == pytest.approx(0.0)
    assert risk(1, 1.0) == pytest.approx(1 - math.exp(-1))
