import os
import json
import uuid
import hashlib
import random

from pathlib import Path
from openai import OpenAI

from database import (
    get_ai_cache,
    set_ai_cache
)

from prompts import (
    SYSTEM_PROMPT,
    build_question_prompt,
    build_explanation_prompt,
    build_report_prompt
)

from review_engine import (
    generate_question,
    get_word_details,
    normalize_answer
)


# ==========================================
# 1. AI 服务配置
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

CONFIG_FILE = BASE_DIR / "ai_config.json"

DEFAULT_BASE_URL = "https://api.deepseek.com"

DEFAULT_MODEL = "deepseek-chat"

REQUEST_TIMEOUT = 20


# ==========================================
# 2. 读取 API 配置
# ==========================================

def load_ai_config():

    config = {
        "api_key": "",
        "base_url": DEFAULT_BASE_URL,
        "model": DEFAULT_MODEL,
        "enabled": True
    }

    if CONFIG_FILE.exists():

        try:

            with open(
                CONFIG_FILE,
                "r",
                encoding="utf-8"
            ) as f:

                saved_config = json.load(f)

            config.update(saved_config)

        except (
            OSError,
            ValueError,
            TypeError
        ):

            pass

    # 优先使用环境变量中的 API Key
    env_key = os.getenv(
        "DEEPSEEK_API_KEY", ""
    ).strip()

    if env_key:

        config["api_key"] = env_key

    return config


# ==========================================
# 3. 保存 API 配置
# ==========================================

def save_ai_config(
    api_key,
    base_url=DEFAULT_BASE_URL,
    model=DEFAULT_MODEL,
    enabled=True
):

    config = {
        "api_key": api_key.strip(),

        "base_url": (
            base_url.strip()
            or DEFAULT_BASE_URL
        ),

        "model": (
            model.strip()
            or DEFAULT_MODEL
        ),

        "enabled": bool(enabled)
    }

    with open(
        CONFIG_FILE,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            config,
            f,
            ensure_ascii=False,
            indent=4
        )

    return True


# ==========================================
# 4. 检查 AI 是否可用
# ==========================================

def is_ai_available():

    config = load_ai_config()

    return bool(
        config["enabled"]
        and config["api_key"]
    )


# ==========================================
# 5. 创建 API 客户端
# ==========================================

def create_ai_client():

    config = load_ai_config()

    if not config["enabled"]:

        raise RuntimeError(
            "AI 功能尚未开启"
        )

    if not config["api_key"]:

        raise RuntimeError(
            "尚未配置 API Key"
        )

    client = OpenAI(
        api_key=config["api_key"],

        base_url=config["base_url"],

        timeout=REQUEST_TIMEOUT,

        max_retries=0
    )

    return client, config


# ==========================================
# 6. 解析 AI 返回的 JSON
# ==========================================

def parse_json_response(content):

    if not content:

        raise ValueError(
            "AI 返回内容为空"
        )

    content = content.strip()

    # 兼容 Markdown 代码块
    if content.startswith("```"):

        lines = content.splitlines()

        if lines:
            lines = lines[1:]

        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        content = "\n".join(lines).strip()

    try:

        result = json.loads(content)

    except json.JSONDecodeError:

        start = content.find("{")
        end = content.rfind("}")

        if start == -1 or end == -1:

            raise ValueError(
                "AI 未返回有效 JSON"
            )

        result = json.loads(
            content[start:end + 1]
        )

    if not isinstance(result, dict):

        raise ValueError(
            "AI 返回结果不是 JSON 对象"
        )

    return result


# ==========================================
# 7. 生成缓存标识
# ==========================================

def build_cache_key(
    prompt,
    prefix="ai"
):

    config = load_ai_config()

    cache_content = json.dumps(
        {
            "system_prompt": SYSTEM_PROMPT,
            "prompt": prompt,
            "model": config["model"],
            "base_url": config["base_url"]
        },
        ensure_ascii=False,
        sort_keys=True
    )

    digest = hashlib.sha256(
        cache_content.encode("utf-8")
    ).hexdigest()

    return f"{prefix}_{digest}"


# ==========================================
# 8. 统一 API 调用入口
# ==========================================

def call_ai(
    prompt,
    simulation_mode=False,
    use_cache=True,
    cache_prefix="ai",
    temperature=0.5,
    max_tokens=1000
):

    if not is_ai_available():

        raise RuntimeError(
            "AI 服务尚未配置或未开启"
        )

    cache_key = build_cache_key(
        prompt,
        cache_prefix
    )

    # 优先读取本地缓存
    if use_cache:

        cached = get_ai_cache(
            cache_key,
            simulation_mode
        )

        if cached:

            try:

                return parse_json_response(
                    cached
                )

            except ValueError:

                pass

    client, config = create_ai_client()

    try:

        response = client.chat.completions.create(

            model=config["model"],

            messages=[
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],

            temperature=temperature,

            max_tokens=max_tokens,

            response_format={
                "type": "json_object"
            }
        )

        content = response.choices[
            0
        ].message.content

        result = parse_json_response(
            content
        )

    finally:

        client.close()

    if use_cache:

        set_ai_cache(
            cache_key,

            json.dumps(
                result,
                ensure_ascii=False
            ),

            simulation_mode
        )

    return result


# ==========================================
# 9. 验证 AI 生成的题目
# ==========================================

def validate_ai_question(
    result,
    word,
    expected_type
):

    required_fields = [
        "question_type",
        "title",
        "question",
        "options",
        "correct_answer",
        "explanation"
    ]

    for field in required_fields:

        if field not in result:

            raise ValueError(
                f"AI 题目缺少字段：{field}"
            )

    question_type = result[
        "question_type"
    ]

    if question_type != expected_type:

        raise ValueError(
            "AI 返回题型与要求不一致"
        )

    for field in (
        "title",
        "question",
        "correct_answer",
        "explanation"
    ):

        if not isinstance(
            result[field], str
        ):

            raise ValueError(
                f"字段格式错误：{field}"
            )

        if not result[field].strip():

            raise ValueError(
                f"字段内容为空：{field}"
            )

    correct_answer = result[
        "correct_answer"
    ].strip()

    options = result["options"]

    if not isinstance(options, list):

        raise ValueError(
            "题目选项格式错误"
        )

    # 验证拼写题
    if question_type == "spelling":

        if options:

            raise ValueError(
                "拼写题不应包含选项"
            )

    else:

        if len(options) != 4:

            raise ValueError(
                "选择题必须包含4个选项"
            )

        if not all(
            isinstance(item, str)
            and item.strip()
            for item in options
        ):

            raise ValueError(
                "选项内容无效"
            )

        normalized_options = [
            normalize_answer(item)
            for item in options
        ]

        if len(
            set(normalized_options)
        ) != 4:

            raise ValueError(
                "题目存在重复选项"
            )

        if normalize_answer(
            correct_answer
        ) not in normalized_options:

            raise ValueError(
                "正确答案不在选项中"
            )

    # 检查答案是否与目标单词一致
    if question_type in (
        "spelling",
        "reverse_choice",
        "context"
    ):

        if normalize_answer(
            correct_answer
        ) != normalize_answer(
            word["word"]
        ):

            raise ValueError(
                "AI 正确答案与目标单词不一致"
            )

    if question_type == "choice":

        if normalize_answer(
            correct_answer
        ) != normalize_answer(
            word["meaning"]
        ):

            raise ValueError(
                "AI 释义与词库标准释义不一致"
            )

    if question_type == "context":

        if "_____" not in result["question"]:

            raise ValueError(
                "语境填空题缺少空缺位置"
            )

    return True


# ==========================================
# 10. 生成 AI 复习题目
# ==========================================

def generate_ai_question(
    word_id,
    question_type="context",
    memory_mode=True,
    simulation_mode=False,
    attempt_count=0
):

    word = get_word_details(
        word_id,
        simulation_mode
    )

    prompt = build_question_prompt(
        word=word,

        question_type=question_type,

        memory_mode=memory_mode,

        attempt_count=attempt_count
    )

    result = call_ai(
        prompt=prompt,

        simulation_mode=simulation_mode,

        use_cache=False,

        cache_prefix="question",

        temperature=0.7,

        max_tokens=800
    )

    validate_ai_question(
        result,
        word,
        question_type
    )

    options = list(
        result["options"]
    )

    random.shuffle(options)

    return {
        "question_id": uuid.uuid4().hex,

        "word_id": word["id"],

        "word": word["word"],

        "question_type": result[
            "question_type"
        ],

        "title": result["title"],

        "question": result["question"],

        "phonetic": "",

        "options": options,

        "correct_answer": result[
            "correct_answer"
        ],

        "accepted_answers": [
            result["correct_answer"]
        ],

        "explanation": result[
            "explanation"
        ],

        "source": "ai"
    }


# ==========================================
# 11. 智能出题入口
# ==========================================

def generate_smart_question(word_id, memory_mode=True, simulation_mode=False,
                            attempt_count=0, ai_enabled=True, current_date=None):
    import re
    from review_engine import select_question_type
    from prompts import build_context_meaning_prompt
    from database import get_connection
    word = get_word_details(word_id, simulation_mode)
    if current_date is not None and word.get("daily_first_date") != str(current_date):
        word["daily_correct_streak"] = 0
    kind = select_question_type(word, memory_mode, attempt_count)
    if kind == "context_meaning" and ai_enabled and is_ai_available():
        try:
            # 持久化已生成的例句，防止重启后重复出题。
            key = f"context_sentences_v2_{word_id}"
            previous = json.loads(get_ai_cache(key, simulation_mode) or "[]")
            data = call_ai(build_context_meaning_prompt(word, previous[-30:], memory_mode),
                           simulation_mode, use_cache=False, temperature=0.7)
            sentence = data["sentence"].strip()
            options = data["options"]
            correct = data["correct_answer"]
            canonical = lambda x: re.sub(r"[^\w]+", "", x.casefold())
            if (not re.search(r"(?<!\w)" + re.escape(word["word"]) + r"(?!\w)", sentence, re.I)
                    or "_____" in sentence or canonical(sentence) in {canonical(x) for x in previous}
                    or not isinstance(options, list) or len(options) != 4
                    or not all(isinstance(x, str) and re.search(r"[\u4e00-\u9fff]", x) for x in options)
                    or len({normalize_answer(x) for x in options}) != 4 or correct not in options
                    or not isinstance(data["explanation"], str)):
                raise ValueError("无效或重复语境题")
            set_ai_cache(key, json.dumps(previous + [sentence], ensure_ascii=False), simulation_mode)
            random.shuffle(options)
            return dict(question_id=uuid.uuid4().hex, word_id=word_id, word=word["word"],
                        question_type=kind, title=f"请选择 {word['word']} 在句中的中文含义",
                        question=sentence, phonetic="", options=options, correct_answer=correct,
                        accepted_answers=[correct], explanation=data["explanation"], source="ai")
        except Exception:
            pass
    return generate_question(word_id, memory_mode, simulation_mode, attempt_count,
                             question_type=kind, current_date=current_date)


def generate_word_profile(word_id, simulation_mode=False, ai_enabled=True):
    from prompts import build_word_profile_prompt
    word = get_word_details(word_id, simulation_mode)
    if ai_enabled and is_ai_available():
        try:
            data = call_ai(build_word_profile_prompt(word), simulation_mode,
                           cache_prefix="word_profile_v2", max_tokens=1800)
            fields = ("parts_of_speech", "collocations", "examples")
            if not all(isinstance(data.get(k), str) and data[k].strip() for k in fields):
                raise ValueError("讲解不完整")
            return {**{k:data[k] for k in fields}, "source":"ai"}
        except Exception:
            pass
    return {"parts_of_speech": f"{word.get('part_of_speech', '')} {word['meaning']}",
            "collocations":"", "examples": " ".join([word.get("example", ""), word.get("translation", "")]), "source":"local"}


# ==========================================
# 12. 生成个性化讲解
# ==========================================

def generate_ai_explanation(
    word_id,
    question,
    user_answer,
    result,
    memory_mode=True,
    simulation_mode=False
):

    word = get_word_details(
        word_id,
        simulation_mode
    )

    prompt = build_explanation_prompt(
        word=word,

        question=question,

        user_answer=user_answer,

        result=result,

        memory_mode=memory_mode
    )

    response = call_ai(
        prompt=prompt,

        simulation_mode=simulation_mode,

        use_cache=True,

        cache_prefix="explanation",

        temperature=0.4,

        max_tokens=1000
    )

    fields = [
        "explanation",
        "error_analysis",
        "memory_tip",
        "example",
        "translation",
        "mastery_summary",
        "encouragement"
    ]

    output = {}

    for field in fields:

        value = response.get(field, "")

        output[field] = (
            value
            if isinstance(value, str)
            else ""
        )

    if not output["explanation"]:

        raise ValueError(
            "AI 未生成有效讲解"
        )

    output["source"] = "ai"

    return output


# ==========================================
# 13. 本地备用讲解
# ==========================================

def generate_fallback_explanation(
    word_id,
    question,
    result,
    memory_mode=True,
    simulation_mode=False
):

    word = get_word_details(
        word_id,
        simulation_mode
    )

    if result == "correct":

        summary = (
            "本次能够正确识别该单词。"
        )

        analysis = ""

    elif result == "wrong":

        summary = (
            "本次未能正确识别该单词，"
            "需要进一步巩固。"
        )

        analysis = (
            "本次答案与标准答案不一致。"
        )

    else:

        summary = (
            "本次对该单词的记忆不够清晰。"
        )

        analysis = (
            "学生主动选择了记忆模糊。"
        )

    if memory_mode:

        status_names = {
            "new": "未学习",
            "mastered": "已掌握",
            "reinforcement": "当天强化复习",
            "daily_review": "跨天巩固复习"
        }

        summary += (
            " 当前系统记忆状态："
            + status_names.get(
                word.get("status"),
                "未知"
            )
            + "。"
        )

    return {
        "explanation": question.get(
            "explanation", ""
        ),

        "error_analysis": analysis,

        "memory_tip": (
            f"将 {word['word']} "
            f"与其核心释义"
            f"“{word['meaning']}”"
            "建立联系，并尝试主动回忆。"
        ),

        "example": word.get(
            "example", ""
        ),

        "translation": word.get(
            "translation", ""
        ),

        "mastery_summary": summary,

        "encouragement": (
            "坚持主动回忆和规律复习，"
            "逐步巩固单词记忆。"
        ),

        "source": "local"
    }


# ==========================================
# 14. 智能讲解统一入口
# ==========================================

def generate_smart_explanation(
    word_id,
    question,
    user_answer,
    result,
    memory_mode=True,
    simulation_mode=False,
    ai_enabled=True
):

    if ai_enabled and is_ai_available():

        try:

            return generate_ai_explanation(
                word_id=word_id,

                question=question,

                user_answer=user_answer,

                result=result,

                memory_mode=memory_mode,

                simulation_mode=simulation_mode
            )

        except Exception as error:

            output = generate_fallback_explanation(
                word_id=word_id,

                question=question,

                result=result,

                memory_mode=memory_mode,

                simulation_mode=simulation_mode
            )

            output["ai_error"] = (
                type(error).__name__
            )

            return output

    return generate_fallback_explanation(
        word_id=word_id,

        question=question,

        result=result,

        memory_mode=memory_mode,

        simulation_mode=simulation_mode
    )


# ==========================================
# 15. 生成 AI 学习报告
# ==========================================

def generate_ai_report(
    statistics,
    weak_words,
    memory_mode=True,
    simulation_mode=False
):

    prompt = build_report_prompt(
        statistics=statistics,

        weak_words=weak_words,

        memory_mode=memory_mode
    )

    return call_ai(
        prompt=prompt,

        simulation_mode=simulation_mode,

        use_cache=True,

        cache_prefix="report",

        temperature=0.4,

        max_tokens=1000
    )


# ==========================================
# 16. 测试 API 连接
# ==========================================

def test_ai_connection():

    try:

        result = call_ai(
            prompt=(
                '请仅返回 JSON：'
                '{"status":"success",'
                '"message":"连接成功"}'
            ),

            use_cache=False,

            cache_prefix="test",

            temperature=0,

            max_tokens=100
        )

        if result.get("status") != "success":

            raise ValueError(
                "API 返回内容不符合预期"
            )

        return {
            "success": True,

            "message": "AI API 连接成功",

            "response": result
        }

    except Exception as error:

        return {
            "success": False,

            "message": (
                "AI API 连接失败："
                + type(error).__name__
            )
        }