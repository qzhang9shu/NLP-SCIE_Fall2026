"""core.review_list_repo 单测：待复习清单 CRUD。"""
from __future__ import annotations

from core import review_list_repo


def test_add_and_list(tmp_db):
    review_list_repo.add("apple", "苹果")
    review_list_repo.add("book", "书")
    items = review_list_repo.list_all()
    assert {i["word"] for i in items} == {"apple", "book"}
    assert review_list_repo.count() == 2


def test_add_is_idempotent(tmp_db):
    review_list_repo.add("apple", "苹果")
    review_list_repo.add("apple", "苹果（更新）")
    items = review_list_repo.list_all()
    assert len(items) == 1
    assert items[0]["meaning"] == "苹果（更新）"


def test_get_and_remove(tmp_db):
    review_list_repo.add("apple", "苹果")
    assert review_list_repo.get("apple")["meaning"] == "苹果"
    assert review_list_repo.get("nope") is None

    review_list_repo.remove("apple")
    assert review_list_repo.get("apple") is None
    assert review_list_repo.count() == 0
