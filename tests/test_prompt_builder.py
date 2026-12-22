"""services.prompt_builder 单测：模板结构、空档案/占位符容错。"""
from __future__ import annotations

from services.prompt_builder import (
    build_chat_prompt,
    build_expanded_explain_prompt,
    build_explain_prompt,
    build_feedback_prompt,
    build_question_prompt,
)


def test_build_question_prompt_structure():
    msgs = build_question_prompt(
        {"mastery_level": "weak", "weight": 1.5, "ema_accuracy": 0.3},
        {"word": "apple", "meaning": "苹果"},
    )
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert "apple" in msgs[1]["content"]
    assert "苹果" in msgs[1]["content"]
    assert "weak" in msgs[1]["content"]


def test_build_question_prompt_empty_archives_no_exception():
    msgs = build_question_prompt({}, {})
    assert len(msgs) == 2
    assert msgs[1]["content"]


def test_build_explain_prompt_empty_no_exception():
    msgs = build_explain_prompt(None, None)
    assert len(msgs) == 2
    assert msgs[1]["content"]


def test_build_feedback_prompt_empty_no_exception():
    msgs = build_feedback_prompt({}, {})
    assert len(msgs) == 2
    assert msgs[1]["content"]


def test_build_expanded_explain_prompt():
    msgs = build_expanded_explain_prompt(
        {"mastery_level": "weak"},
        {"word": "apple", "meaning": "苹果"},
    )
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert "apple" in msgs[1]["content"]
    assert "不要复述" in msgs[0]["content"]


def test_build_chat_prompt():
    msgs = build_chat_prompt("什么是定语从句？")
    assert msgs[0]["role"] == "system"
    assert msgs[-1] == {"role": "user", "content": "什么是定语从句？"}


def test_build_question_prompt_en2zh_sentence():
    msgs = build_question_prompt(
        {"mastery_level": "new"},
        {"word": "apple", "meaning": "苹果"},
        "en2zh",
    )
    assert "[[" in msgs[0]["content"]  # 提示用 [[ ]] 下划线目标词
