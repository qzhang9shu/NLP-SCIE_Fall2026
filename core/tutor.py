"""「AI 讲解 / 造句练习」编排层。

记忆模型四段口径在这里串起来：
  外部记忆存储（core.memory_store）→ 记忆更新（core.memory_update）
  → Prompt 注入（services.prompt_builder）→ LLM API（core.llm_client）。

本模块只做编排：取记忆 → 拼 prompt（prompt_builder）→ 调 LLM（llm_client）
→ 兜底本地模板。不自己发 HTTP 请求，也不自己写 prompt 模板。
"""
from __future__ import annotations

from core import memory_store
from core.llm_client import LLMClient, LLMError
from services import prompt_builder


def _api_config() -> dict:
    """从设置里读 LLM 接口配置（llm_base_url / llm_api_key / llm_model），没配就返回空。

    与 core/llm_client.py 共用同一组字段，全项目只有这一处 LLM 配置口径。
    """
    from core import settings_repo

    s = settings_repo.load_settings()
    base = (s.llm_base_url or "").strip().rstrip("/")
    key = (s.llm_api_key or "").strip()
    model = (s.llm_model or "").strip()
    if not (base and key and model):
        return {}
    return {"base_url": base, "key": key, "model": model}


def _chat(prompt: str) -> tuple[str, str]:
    """调一次 LLM。成功返回 (文本, 空串)，失败返回 ("", 原因)。"""
    client = LLMClient()
    if not client.is_available():
        return "", "还没填接口信息"
    try:
        text = client.chat([{"role": "user", "content": prompt}])
    except LLMError as exc:
        return "", str(exc)
    return (text or "").strip(), ""


def call_llm(prompt: str) -> tuple[str, str]:
    """兼容旧调用：调一次接口拿讲解。"""
    return _chat(prompt)


def ping() -> dict:
    """测一下通不通，给设置页的「测一下」用。"""
    conf = _api_config()
    if not conf:
        return {"ok": False, "message": "地址、模型名、Key 三个都得填"}
    text, err = _chat("只回复两个字：通了")
    if err:
        return {"ok": False, "message": err, "model": conf["model"]}
    return {
        "ok": True,
        "message": f"{conf['model']} 应了一声：{text[:20]}",
        "model": conf["model"],
    }


def facts(word, stats: dict, last_answer: str, lookalike: list[str]) -> dict:
    """不需要模型的那部分：释义、记录、易混词。前端直接渲染，零成本零幻觉。"""
    from core import grading

    return {
        "word": word.word,
        "meaning": word.meaning or "",
        "senses": grading.split_senses(word.meaning or ""),
        "right": int(stats.get("correct_count") or 0),
        "wrong": int(stats.get("wrong_count") or 0),
        "reps": int(stats.get("repetitions") or 0),
        "interval": int(stats.get("interval_days") or 0),
        "last_review": str(stats.get("last_review") or "")[:10],
        "next_review": str(stats.get("next_review") or "")[:10],
        "last_answer": last_answer,
        "lookalike": lookalike[:3],
        "mastered": bool(getattr(word, "mastered", 0)),
    }


def explain(word, stats: dict, last_answer: str, lookalike: list[str]) -> dict:
    """给这个词生成讲解：先拼 prompt（注入记忆档案），能调就调，调不了走本地模板。"""
    from core import grading

    senses = grading.split_senses(word.meaning or "")
    memory_profile = memory_store.get_word_memory(word.word)
    prompt = prompt_builder.build_memory_explain_prompt(
        word.word,
        word.meaning or "",
        senses,
        stats,
        last_answer,
        lookalike,
        memory=memory_profile,
    )
    said = facts(word, stats, last_answer, lookalike)
    text, note = call_llm(prompt)
    if text:
        model = (_api_config() or {}).get("model", "")
        return {
            "prompt": prompt,
            "text": text,
            "facts": said,
            "source": "llm",
            "model": model,
        }
    fallback = prompt_builder.local_memory_explain(
        word.word, senses, stats, last_answer, lookalike
    )
    return {
        "prompt": prompt,
        "text": fallback,
        "facts": said,
        "source": "local",
        "model": note or "本地模板",
    }


# ---------------- 造句练习：模型出题，模型批改 ----------------

DRILL_LABELS = (
    ("sense", "义项"),
    ("tense", "时态"),
    ("plural", "冠词与单复数"),
    ("prep", "介词与搭配"),
    ("better", "更好"),
    ("encourage", "鼓励"),
)


def _extract_json(text: str):
    """模型爱在 JSON 外面套解释或代码块，这里只抠出第一个对象。"""
    import json as _json

    s = (text or "").strip()
    s = s.replace("```json", "").replace("```", "").strip()
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        obj = _json.loads(s[i : j + 1])
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def _drill_rows(data: dict) -> str:
    """把 JSON 摊成六行纯文本，前端照旧按行首标签切。"""
    rows = []
    for key, cn in DRILL_LABELS:
        val = str(data.get(key) or "").strip()
        rows.append(f"{cn}：{val or '没给出'}")
    return "\n".join(rows)


def _focus_sense(senses: list[str], wrong: int) -> str:
    """挑一个让他练的义项：错过的词挑最后一个，没过错就挑第一个。"""
    if not senses:
        return ""
    return senses[-1] if wrong >= 1 and len(senses) > 1 else senses[0]


def _brief_stats(stats: dict) -> tuple[int, int, int]:
    return (
        int(stats.get("correct_count") or 0),
        int(stats.get("wrong_count") or 0),
        max(1, int(stats.get("repetitions") or 0)),
    )


def make_drill(word, stats: dict) -> dict:
    """出一道中文翻译题。没配 Key 就退回本地模板，题还是能出。"""
    from core import grading

    senses = grading.split_senses(word.meaning or "")
    right, wrong, reps = _brief_stats(stats)
    focus = _focus_sense(senses, wrong)
    extra = f"，最容易漏「{focus}」" if focus else ""
    prompt = prompt_builder.build_drill_task_prompt(
        word.word, word.meaning or "", right, wrong, reps, extra, focus or word.word
    )
    text, note = call_llm(prompt)
    if text:
        model = (_api_config() or {}).get("model", "")
        return {"prompt": prompt, "text": text, "source": "llm", "model": model}

    # 兜底：不调模型，直接让他自己造一个句子，用上这个词的一个义项
    fallback = (
        f"任务：用 {word.word} 造一个英文句子，句子里要能听出「{focus or '它的意思'}」这层意思\n"
        f"提示：写完自己读一遍，看这个意思在中文里能不能对上"
    )
    return {
        "prompt": prompt,
        "text": fallback,
        "source": "local",
        "model": note or "本地模板",
    }


def check_drill(word, task: str, sentence: str) -> dict:
    """批改他写的句子。

    模型自由文本会串行（把单复数的问题写进介词那一栏，自己那栏只写「问题」），
    所以这里要 JSON，解析不出来就带着纠正再问一次。
    """
    prompt = prompt_builder.build_drill_check_prompt(
        word.word, word.meaning or "", task or "（没记下题目）", sentence
    )
    text, note = call_llm(prompt)
    data = _extract_json(text) if text else None
    if text and data is None:
        retry = prompt + "\n\n上一次你没有只输出 JSON。这次只输出那个 JSON 对象，键名原样。"
        text2, note2 = call_llm(retry)
        if text2 and _extract_json(text2):
            text, data = text2, _extract_json(text2)
        elif text2:
            text = text2
        elif note2:
            note = note2
    if not text:
        return {
            "prompt": prompt,
            "text": "",
            "source": "local",
            "model": note or "本地模板",
        }
    model = (_api_config() or {}).get("model", "")
    if data:
        return {"prompt": prompt, "text": _drill_rows(data), "source": "llm", "model": model}
    # 两次都没守住格式：原文照发，前端按行首标签尽力切
    return {"prompt": prompt, "text": text, "source": "llm", "model": model}
