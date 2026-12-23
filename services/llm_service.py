"""LLM 编排：取记忆 → 组装 → 调用 → 解析 → 缓存 → 兜底。"""
from __future__ import annotations

import json
import random
from collections import OrderedDict

from core import memory_store, word_repo
from core.llm_client import LLMClient, LLMError
from services import prompt_builder

CACHE_CAPACITY = 200

FALLBACK_ENCOURAGEMENT = "继续保持，坚持每天复习，记忆会更牢固！"


def parse_question(content: str) -> dict | None:
    """解析 LLM 返回的题目 JSON；解析失败返回 None。"""
    text = content.strip()
    # 去掉 ```json ... ``` 围栏
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]) if len(lines) >= 3 else text
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    question = data.get("question")
    options = data.get("options")
    answer = data.get("answer")
    if not question or not isinstance(options, list) or not answer:
        return None
    return {
        "question": str(question),
        "options": [str(o) for o in options],
        "answer": str(answer),
        "hint": str(data.get("hint", "")),
    }


def parse_expanded(content: str) -> dict | None:
    """解析拓展讲解/对话 JSON：{text, difficult_words}；失败返回 None。"""
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        text = "\n".join(lines[1:-1]) if len(lines) >= 3 else text
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    reply = data.get("text")
    if not reply:
        return None
    words = data.get("difficult_words") or []
    if not isinstance(words, list):
        words = []
    return {
        "text": str(reply),
        "difficult_words": [str(w) for w in words if w],
    }


class LLMService:
    """LLM 出题/讲解/反馈编排。"""

    def __init__(
        self,
        client: LLMClient | None = None,
        capacity: int = CACHE_CAPACITY,
    ) -> None:
        self._client = client or LLMClient()
        self._cache: OrderedDict[str, dict] = OrderedDict()
        self._capacity = capacity

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------
    def generate_question(self, word: str, mode: str = "en2zh") -> dict:
        """按模式生成一道选择题，返回 {question, options, answer, hint, source}。

        mode ∈ {"en2zh", "zh2en", "cloze"}；"audio" 由调用方映射为 en2zh。
        """
        word = word.strip()
        mode = mode if mode in ("en2zh", "zh2en", "cloze") else "en2zh"
        word_memory = memory_store.get_word_memory(word) or {}
        word_meta = self._word_meta(word)
        key = f"{word}:{mode}:{word_memory.get('mastery_level', 'new')}"

        cached = self._cache_get(key)
        if cached is not None:
            return cached

        result = self._try_llm_question(word_memory, word_meta, mode)
        if result is None:
            result = self._fallback_question(word, word_meta, mode)
        self._cache_put(key, result)
        return result

    def is_available(self) -> bool:
        """LLM 是否已配置且可用。"""
        return self._client.is_available()


    def generate_explanation(self, word: str) -> dict:
        """讲解单词，返回 {text, source}。"""
        word = word.strip()
        word_memory = memory_store.get_word_memory(word) or {}
        word_meta = self._word_meta(word)

        if self._client.is_available():
            try:
                messages = prompt_builder.build_explain_prompt(word_memory, word_meta)
                text = self._client.chat(messages)
                return {"text": text, "source": "llm"}
            except LLMError:
                pass
        return {"text": self._fallback_explanation(word_meta), "source": "fallback"}

    def generate_feedback(self, session_stats: dict) -> dict:
        """生成会话反馈，返回 {text, source}。"""
        global_profile = memory_store.get_global_profile() or {}

        if self._client.is_available():
            try:
                messages = prompt_builder.build_feedback_prompt(
                    session_stats, global_profile
                )
                text = self._client.chat(messages)
                return {"text": text, "source": "llm"}
            except LLMError:
                pass
        return {"text": FALLBACK_ENCOURAGEMENT, "source": "fallback"}

    def explain_expanded(self, word: str) -> dict:
        """拓展式讲解：识别语法难点/难词，返回 {text, difficult_words, source}。"""
        word = word.strip()
        word_memory = memory_store.get_word_memory(word) or {}
        word_meta = self._word_meta(word)

        if self._client.is_available():
            try:
                messages = prompt_builder.build_expanded_explain_prompt(
                    word_memory, word_meta
                )
                content = self._client.chat(messages)
                parsed = parse_expanded(content)
                if parsed is not None:
                    parsed["source"] = "llm"
                    return parsed
            except LLMError:
                pass
        return {
            "text": self._fallback_expanded(word_meta),
            "difficult_words": [],
            "source": "fallback",
        }

    def chat(
        self, message: str, history: list[dict] | None = None
    ) -> dict:
        """学习助教对话，返回 {text, difficult_words, source}。"""
        message = (message or "").strip()
        if not message:
            return {"text": "", "difficult_words": [], "source": "fallback"}

        if self._client.is_available():
            try:
                messages = prompt_builder.build_chat_prompt(message, history)
                content = self._client.chat(messages)
                parsed = parse_expanded(content)
                if parsed is not None:
                    parsed["source"] = "llm"
                    return parsed
            except LLMError:
                pass
        return {
            "text": "尚未配置大模型 Key，无法对话。请在「设置」里填写 LLM 接口地址和 Key。",
            "difficult_words": [],
            "source": "fallback",
        }

    def _fallback_expanded(self, word_meta: dict) -> str:
        word = word_meta.get("word", "")
        meaning = word_meta.get("meaning", "")
        phonetic = word_meta.get("phonetic", "")
        if meaning:
            return (
                f"{word} {phonetic}：{meaning}（本地释义）。"
                "配置大模型 Key 后可获得语法难点与难词的拓展讲解。"
            ).strip()
        return f"暂未收录「{word}」的释义，可联网后重试。"

    # ------------------------------------------------------------------
    # 内部
    # ------------------------------------------------------------------
    def _try_llm_question(
        self, word_memory: dict, word_meta: dict, mode: str
    ) -> dict | None:
        if not self._client.is_available():
            return None
        try:
            messages = prompt_builder.build_question_prompt(
                word_memory, word_meta, mode
            )
            content = self._client.chat(messages)
        except LLMError:
            return None
        parsed = parse_question(content)
        if parsed is None:
            return None
        if parsed["answer"] not in parsed["options"]:
            return None  # 答案不在选项中，视为失败走兜底
        parsed["source"] = "llm"
        return parsed

    def _fallback_question(
        self,
        word: str,
        word_meta: dict,
        mode: str = "en2zh",
        source: str = "fallback",
    ) -> dict:
        meaning = word_meta.get("meaning", "")
        if mode == "zh2en":
            pool = [
                w.word
                for w in word_repo.get_all()
                if w.word != word and w.word
            ]
            distractors = random.sample(pool, min(3, len(pool)))
            options = [word] + list(distractors)
            random.shuffle(options)
            return {
                "question": "选择对应的英文单词",
                "options": options,
                "answer": word,
                "hint": self._zh2en_hint(word_meta),
                "source": source,
            }
        if mode == "cloze":
            # 无 LLM → 退化为中译英选择题
            return self._fallback_question(word, word_meta, "zh2en", source)
        pool = [
            w.meaning
            for w in word_repo.get_all()
            if w.word != word and w.meaning and w.meaning != meaning
        ]
        distractors = random.sample(pool, min(3, len(pool)))
        options = [meaning] + list(distractors)
        random.shuffle(options)
        return {
            "question": f"选择「{word}」的正确释义",
            "options": options,
            "answer": meaning,
            "hint": "",
            "source": source,
        }

    def local_question(self, word: str, mode: str = "en2zh") -> dict:
        """纯本地出题（不调用大模型），用于中译英等词典题型。"""
        word = word.strip()
        word_meta = self._word_meta(word)
        return self._fallback_question(word, word_meta, mode, source="local")

    def _zh2en_hint(self, word_meta: dict) -> str:
        """中译英的额外信息提示（答后展示，含英文释义/例句）。"""
        parts = []
        definition_en = word_meta.get("definition_en", "")
        example = word_meta.get("example", "")
        example_trans = word_meta.get("example_trans", "")
        if definition_en:
            parts.append(f"英文释义：{definition_en}")
        if example:
            line = f"例句：{example}"
            if example_trans:
                line += f"（{example_trans}）"
            parts.append(line)
        return "；".join(parts)

    def _fallback_explanation(self, word_meta: dict) -> str:
        word = word_meta.get("word", "")
        meaning = word_meta.get("meaning", "")
        phonetic = word_meta.get("phonetic", "")
        if meaning:
            return f"{word} {phonetic}：{meaning}（本地词典）".strip()
        return f"暂未收录「{word}」的释义，可联网后重试。"

    def _word_meta(self, word: str) -> dict:
        w = word_repo.get_by_word(word)
        if w:
            return {
                "word": w.word,
                "meaning": w.meaning,
                "phonetic": w.phonetic,
                "definition_en": w.definition_en,
                "example": w.example,
                "example_trans": w.example_trans,
            }
        return {
            "word": word,
            "meaning": "",
            "phonetic": "",
            "definition_en": "",
            "example": "",
            "example_trans": "",
        }

    # ---- LRU 缓存 ----
    def _cache_get(self, key: str) -> dict | None:
        if key not in self._cache:
            return None
        self._cache.move_to_end(key)
        return self._cache[key]

    def _cache_put(self, key: str, value: dict) -> None:
        self._cache[key] = value
        self._cache.move_to_end(key)
        while len(self._cache) > self._capacity:
            self._cache.popitem(last=False)
