"""services.llm_service 单测：兜底、缓存命中不发请求、解析回退。"""
from __future__ import annotations

from core.models import Word
from core.word_repo import create as word_create
from services.llm_service import LLMService, parse_question


class FakeClient:
    def __init__(self, available: bool = True, content: str | None = None):
        self._available = available
        self._content = content
        self.calls = 0

    def is_available(self) -> bool:
        return self._available

    def chat(self, messages):
        self.calls += 1
        if self._content is None:
            raise RuntimeError("boom")
        return self._content


def test_parse_question_valid():
    parsed = parse_question(
        '{"question":"q","options":["a","b"],"answer":"a","hint":"h"}'
    )
    assert parsed["question"] == "q"
    assert parsed["options"] == ["a", "b"]
    assert parsed["answer"] == "a"
    assert parsed["hint"] == "h"


def test_parse_question_invalid_returns_none():
    assert parse_question("not json") is None
    assert parse_question('{"foo": 1}') is None  # 缺字段


def test_question_fallback_when_unavailable(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    svc = LLMService(FakeClient(available=False))
    result = svc.generate_question("apple")
    assert result["source"] == "fallback"
    assert result["question"]
    assert "苹果" in result["options"]


def test_question_llm_when_available(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    content = '{"question":"q","options":["苹果","x","y","z"],"answer":"苹果","hint":""}'
    client = FakeClient(available=True, content=content)
    result = LLMService(client).generate_question("apple")
    assert result["source"] == "llm"
    assert result["question"] == "q"
    assert client.calls == 1


def test_question_cache_hit_no_second_call(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    content = '{"question":"q","options":["苹果","x","y","z"],"answer":"苹果","hint":""}'
    client = FakeClient(available=True, content=content)
    svc = LLMService(client)
    svc.generate_question("apple")
    svc.generate_question("apple")  # 缓存命中
    assert client.calls == 1


def test_question_parse_failure_falls_back(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    client = FakeClient(available=True, content="这不是 JSON")
    result = LLMService(client).generate_question("apple")
    assert result["source"] == "fallback"


def test_explanation_fallback(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    result = LLMService(FakeClient(available=False)).generate_explanation("apple")
    assert result["source"] == "fallback"
    assert "苹果" in result["text"]


def test_feedback_fallback(tmp_db):
    result = LLMService(FakeClient(available=False)).generate_feedback(
        {"total": 10, "correct": 8}
    )
    assert result["source"] == "fallback"
    assert result["text"]


def test_explain_expanded_fallback(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    result = LLMService(FakeClient(available=False)).explain_expanded("apple")
    assert result["source"] == "fallback"
    assert result["text"]
    assert result["difficult_words"] == []


def test_explain_expanded_llm(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    content = '{"text":"拓展讲解","difficult_words":["syntax","usage"]}'
    client = FakeClient(available=True, content=content)
    result = LLMService(client).explain_expanded("apple")
    assert result["source"] == "llm"
    assert result["text"] == "拓展讲解"
    assert result["difficult_words"] == ["syntax", "usage"]


def test_chat_fallback(tmp_db):
    result = LLMService(FakeClient(available=False)).chat("什么是定语从句？")
    assert result["source"] == "fallback"
    assert result["text"]
    assert result["difficult_words"] == []


def test_chat_llm(tmp_db):
    content = '{"text":"回答","difficult_words":["clause"]}'
    client = FakeClient(available=True, content=content)
    result = LLMService(client).chat("什么是定语从句？")
    assert result["source"] == "llm"
    assert result["difficult_words"] == ["clause"]


def test_local_question_zh2en_no_llm_call(tmp_db):
    word_create(Word(word="apple", meaning="苹果"))
    word_create(Word(word="book", meaning="书"))
    word_create(Word(word="cat", meaning="猫"))
    word_create(Word(word="dog", meaning="狗"))

    client = FakeClient(available=True)
    svc = LLMService(client)
    result = svc.local_question("apple", "zh2en")
    assert client.calls == 0  # 不调用大模型
    assert result["source"] == "local"
    assert result["question"] == "选择对应的英文单词"
    assert result["answer"] == "apple"
    assert result["answer"] in result["options"]
