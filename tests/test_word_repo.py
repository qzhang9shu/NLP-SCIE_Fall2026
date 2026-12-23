"""core.word_repo CRUD 单测。"""
from __future__ import annotations

import sqlite3

import pytest

from core.models import Word
from core.word_repo import (
    count,
    create,
    create_many,
    delete,
    get_all,
    get_by_id,
    get_by_word,
    get_due,
    get_new,
    update,
)


def _word(name: str, meaning: str = "释义", **kw) -> Word:
    return Word(word=name, meaning=meaning, **kw)


def test_create_and_get(tmp_db):
    new_id = create(_word("apple", "苹果"))
    assert new_id > 0

    got = get_by_word("apple")
    assert got is not None
    assert got.id == new_id
    assert got.word == "apple"
    assert got.meaning == "苹果"


def test_create_duplicate_raises(tmp_db):
    create(_word("apple"))
    with pytest.raises(sqlite3.IntegrityError):
        create(_word("apple"))


def test_create_many_dedup(tmp_db):
    words = [_word("a", "A"), _word("b", "B"), _word("a", "A2")]
    n = create_many(words)
    assert n == 2  # 重复项被 INSERT OR IGNORE 跳过
    assert [w.word for w in get_all()] == ["a", "b"]
    assert get_by_word("a").meaning == "A"  # 首个生效，重复不覆盖


def test_create_many_empty(tmp_db):
    assert create_many([]) == 0


def test_get_by_id_and_all(tmp_db):
    a = create(_word("a", "A"))
    create(_word("b", "B"))
    assert get_by_id(a).word == "a"
    assert get_by_id(999) is None
    assert [w.word for w in get_all()] == ["a", "b"]
    assert count() == 2


def test_get_due_ordering(tmp_db):
    create(_word("fresh", next_review="2099-01-01"))
    create(_word("due1", "D1", wrong_count=5, review_count=3, next_review="2020-01-01"))
    create(_word("due2", "D2", wrong_count=1, review_count=2, next_review="2020-01-01"))
    create(_word("later", "L", review_count=1, next_review="2099-01-01"))

    due = get_due("2024-06-01")
    words = [w.word for w in due]
    # wrong_count 降序：due1(5) 先于 due2(1)
    assert "fresh" not in words
    assert "later" not in words
    assert words.index("due1") < words.index("due2")


def test_get_due_excludes_new_words(tmp_db):
    """新词的 next_review 是空串，绝不能因此被当成「到期复习」。"""
    create(_word("brand_new", review_count=0, next_review=""))
    create(_word("learned", review_count=1, next_review="2020-01-01"))

    words = [w.word for w in get_due("2024-06-01")]
    assert words == ["learned"]


def test_get_new_returns_unlearned_only(tmp_db):
    create(_word("a", review_count=0))
    create(_word("b", review_count=2))
    assert [w.word for w in get_new()] == ["a"]


def test_update_and_delete(tmp_db):
    new_id = create(_word("apple", "苹果"))
    w = get_by_id(new_id)
    w.meaning = "苹果（更新）"
    w.correct_count = 10
    update(w)

    got = get_by_id(new_id)
    assert got.meaning == "苹果（更新）"
    assert got.correct_count == 10

    delete("apple")
    assert get_by_word("apple") is None
    assert count() == 0
