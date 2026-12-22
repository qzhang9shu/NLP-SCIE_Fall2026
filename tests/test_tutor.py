"""AI 讲解：验证「记忆怎么进 prompt」这一层。"""
from __future__ import annotations

import pytest


@pytest.fixture
def client(tmp_db):
    from web.app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_explain_prompt_carries_memory_not_full_history(client):
    """prompt 只带这个词的记忆：对错次数、上次写的什么、义项。"""
    from core.models import Word
    from core.word_repo import create

    word_id = create(
        Word(
            word="adapt",
            meaning="vt. 使适应；改编",
            wrong_count=2,
            correct_count=3,
            repetitions=2,
            interval_days=3,
            review_count=5,
        )
    )
    client.post("/api/answer", json={"id": word_id, "answer": "适合的", "force": True})

    resp = client.post("/api/explain", json={"id": word_id})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["source"] in ("local", "llm")
    assert "adapt" in data["prompt"]
    assert "适合的" in data["prompt"]  # 上次答的什么，进 prompt
    assert "改编" in data["prompt"]  # 义项列出来，方便指出漏掉的那个
    assert data["text"].strip()


def test_explain_without_api_key_falls_back_to_local(client):
    """没配 key 也得出讲解，格式和模型一致，说准不了的项写跳过。"""
    from core.models import Word
    from core.word_repo import create

    word_id = create(Word(word="fragile", meaning="adj. 易碎的；脆弱的"))
    data = client.post("/api/explain", json={"id": word_id}).get_json()
    assert data["source"] == "local"
    assert data["model"]
    assert "容易漏" in data["text"]
    assert data["facts"]["word"] == "fragile"
    assert data["facts"]["senses"]


def test_explain_rejects_unknown_word(client):
    resp = client.post("/api/explain", json={"id": 999999})
    assert resp.status_code == 404


def test_drill_without_api_key_still_gives_a_task(client):
    """没配 key 也得能练：本地兜底给一道造句任务，不卡住。"""
    from core.models import Word
    from core.word_repo import create

    word_id = create(Word(word="fragile", meaning="adj. 易碎的；脆弱的"))
    data = client.post("/api/drill", json={"id": word_id}).get_json()
    assert data["source"] == "local"
    assert "任务" in data["text"]
    assert "fragile" in data["text"]


def test_drill_prompt_aims_at_the_sense_he_got_wrong(client):
    """错过的词出题要盯着最后一个义项，别每次都考最熟的那个。"""
    from core.models import Word
    from core.word_repo import create

    word_id = create(
        Word(word="adapt", meaning="vt. 使适应；改编", wrong_count=2, correct_count=1)
    )
    data = client.post("/api/drill", json={"id": word_id}).get_json()
    assert "adapt" in data["prompt"]
    assert "改编" in data["prompt"]


def test_drill_check_refuses_empty_sentence(client):
    from core.models import Word
    from core.word_repo import create

    word_id = create(Word(word="fragile", meaning="adj. 易碎的"))
    resp = client.post("/api/drill/check", json={"id": word_id, "sentence": "   "})
    assert resp.status_code == 400
