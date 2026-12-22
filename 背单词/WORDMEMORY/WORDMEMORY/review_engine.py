import random
import unicodedata
import uuid

from database import (
    get_all_words,
    get_due_words,
    get_new_words
)

from memory_engine import (
    calculate_priority,
    submit_answer,
    get_memory_feedback,
    RESULT_CORRECT,
    RESULT_WRONG,
    RESULT_UNCERTAIN
)


# ==========================================
# 1. 复习系统配置
# ==========================================

# 每次普通学习默认单词数量
DEFAULT_STUDY_COUNT = 20

# 选择题选项数量
OPTION_COUNT = 4

QUESTION_TYPES = {
    "choice": "英译中选择题",
    "reverse_choice": "中译英选择题",
    "spelling": "单词拼写题",
    "context": "语境填空题",
    "comparison": "词义辨析题"
}


# ==========================================
# 2. 创建学习队列
# ==========================================

def create_study_queue(
    current_date,
    memory_mode=True,
    simulation_mode=False,
    study_count=DEFAULT_STUDY_COUNT,
    study_type="mixed",
    seed=None
):

    rng = random.Random(seed)

    study_count = max(1, int(study_count))

    # --------------------------------------
    # 无记忆模式
    # --------------------------------------

    if not memory_mode:

        words = get_all_words(simulation_mode)

        rng.shuffle(words)

        selected = words[:study_count]

        return [
            word["id"]
            for word in selected
        ]

    # --------------------------------------
    # 有记忆模式
    # --------------------------------------

    due_words = get_due_words(
        current_date,
        simulation_mode
    )

    new_words = get_new_words(
        simulation_mode
    )

    # 根据记忆算法计算优先级
    due_words.sort(
        key=lambda word: calculate_priority(
            word,
            current_date
        ),
        reverse=True
    )

    # 随机选择未学习单词
    rng.shuffle(new_words)

    if study_type == "review":

        selected = due_words[:study_count]

    elif study_type == "new":

        selected = new_words[:study_count]

    else:

        # 优先安排到期复习单词
        selected = due_words[:study_count]

        remaining = (
            study_count - len(selected)
        )

        # 剩余位置安排新单词
        if remaining > 0:

            selected.extend(
                new_words[:remaining]
            )

    return [
        word["id"]
        for word in selected
    ]


# ==========================================
# 3. 获取单词详细信息
# ==========================================

def get_word_details(
    word_id,
    simulation_mode=False
):

    words = get_all_words(
        simulation_mode
    )

    for word in words:

        if word["id"] == word_id:

            return word

    raise ValueError(
        f"未找到单词 ID：{word_id}"
    )


# ==========================================
# 4. 文本标准化
# ==========================================

def normalize_answer(value):

    if value is None:
        return ""

    value = unicodedata.normalize(
        "NFKC",
        str(value)
    )

    value = value.strip().casefold()

    value = " ".join(
        value.split()
    )

    return value


# ==========================================
# 5. 生成干扰选项
# ==========================================

def generate_distractors(
    target_word,
    all_words,
    field="meaning",
    count=3
):

    correct_value = target_word[field]

    candidates = []

    seen = {
        normalize_answer(correct_value)
    }

    for word in all_words:

        if word["id"] == target_word["id"]:
            continue

        value = word.get(field, "")

        normalized = normalize_answer(
            value
        )

        if not normalized:
            continue

        if normalized in seen:
            continue

        seen.add(normalized)

        candidates.append(value)

    # 优先随机抽取不同选项
    random.shuffle(candidates)

    return candidates[:count]


# ==========================================
# 6. 生成英译中选择题
# ==========================================

def generate_choice_question(
    word,
    all_words
):

    correct_answer = word["meaning"]

    distractors = generate_distractors(
        word,
        all_words,
        field="meaning",
        count=OPTION_COUNT - 1
    )

    # 词库过小时改为拼写题
    if len(distractors) < OPTION_COUNT - 1:

        return generate_spelling_question(
            word
        )

    options = [
        correct_answer
    ] + distractors

    random.shuffle(options)

    return {
        "question_id": uuid.uuid4().hex,

        "word_id": word["id"],

        "word": word["word"],

        "question_type": "choice",

        "title": "请选择正确的中文释义",

        "question": word["word"],

        "phonetic": word.get(
            "phonetic", ""
        ),

        "options": options,

        "correct_answer": correct_answer,

        "accepted_answers": [
            correct_answer
        ],

        "explanation": (
            f"{word['word']}："
            f"{word.get('part_of_speech', '')} "
            f"{word['meaning']}"
        ),

        "source": "local"
    }


# ==========================================
# 7. 生成中译英选择题
# ==========================================

def generate_reverse_choice_question(
    word,
    all_words
):

    correct_answer = word["word"]

    distractors = generate_distractors(
        word,
        all_words,
        field="word",
        count=OPTION_COUNT - 1
    )

    if len(distractors) < OPTION_COUNT - 1:

        return generate_spelling_question(
            word
        )

    options = [
        correct_answer
    ] + distractors

    random.shuffle(options)

    return {
        "question_id": uuid.uuid4().hex,

        "word_id": word["id"],

        "word": word["word"],

        "question_type": "reverse_choice",

        "title": "请选择对应的英文单词",

        "question": word["meaning"],

        "phonetic": "",

        "options": options,

        "correct_answer": correct_answer,

        "accepted_answers": [
            correct_answer
        ],

        "explanation": (
            f"{word['word']} "
            f"{word.get('phonetic', '')}："
            f"{word['meaning']}"
        ),

        "source": "local"
    }


# ==========================================
# 8. 生成单词拼写题
# ==========================================

def generate_spelling_question(word):

    return {
        "question_id": uuid.uuid4().hex,

        "word_id": word["id"],

        "word": word["word"],

        "question_type": "spelling",

        "title": "根据中文释义拼写英文单词",

        "question": word["meaning"],

        "phonetic": "",

        "options": [],

        "correct_answer": word["word"],

        "accepted_answers": [
            word["word"]
        ],

        "explanation": (
            f"正确拼写：{word['word']}\n\n"
            f"音标：{word.get('phonetic', '')}\n\n"
            f"释义：{word['meaning']}"
        ),

        "source": "local"
    }


# ==========================================
# 9. 自动选择题型
# ==========================================

def select_question_type(
    word,
    memory_mode=True,
    attempt_count=0
):

    # 无记忆模式采用统一基础题型
    if not memory_mode:

        return "choice"

    status = word.get(
        "status", "new"
    )

    # 首次学习使用基础选择题
    if status == "new":

        return "choice"

    # 当天强化复习交替使用不同题型
    if status == "reinforcement":

        if word.get("daily_correct_streak", 0) > 0:
            return "spelling"
        return ("choice", "context_meaning", "context_meaning", "spelling")[word.get("question_type_index", 0) % 4]

    # 跨天巩固复习
    if status == "daily_review":

        question_types = [
            "choice",
            "reverse_choice",
            "spelling"
        ]

        days = word.get(
            "consecutive_correct_days", 0
        )

        return question_types[
            days % len(question_types)
        ]

    # 三个月后的长期复习
    if status == "mastered":

        return "choice"

    return "choice"


# ==========================================
# 10. 统一题目生成入口
# ==========================================

def generate_question(
    word_id,
    memory_mode=True,
    simulation_mode=False,
    attempt_count=0,
    question_type=None,
    current_date=None
):

    word = get_word_details(
        word_id,
        simulation_mode
    )

    all_words = get_all_words(simulation_mode)
    if current_date is not None and word.get("daily_first_date") != str(current_date):
        word["daily_correct_streak"] = 0

    if question_type is None:

        question_type = select_question_type(
            word,
            memory_mode,
            attempt_count
        )

    if question_type == "choice":

        return generate_choice_question(
            word,
            all_words
        )

    elif question_type == "reverse_choice":

        return generate_reverse_choice_question(
            word,
            all_words
        )

    elif question_type == "spelling":

        return generate_spelling_question(
            word
        )

    # 没有可用例句时诚实降级为基础词义题，不编造语境。
    question = generate_choice_question(word, all_words)
    if question_type == "context_meaning":
        question["ai_error"] = "语境题不可用，已使用本地基础题"
    return question


# ==========================================
# 11. 判断答案是否正确
# ==========================================

def check_answer(
    question,
    user_answer=None,
    uncertain=False
):

    # 用户点击记忆模糊、不知道
    if uncertain:

        return RESULT_UNCERTAIN

    if user_answer is None:

        raise ValueError(
            "请先填写或选择答案"
        )

    normalized_user = normalize_answer(
        user_answer
    )

    if not normalized_user:

        raise ValueError(
            "答案不能为空"
        )

    accepted_answers = question.get(
        "accepted_answers",
        [question["correct_answer"]]
    )

    normalized_answers = [
        normalize_answer(answer)
        for answer in accepted_answers
    ]

    if normalized_user in normalized_answers:

        return RESULT_CORRECT

    return RESULT_WRONG


# ==========================================
# 12. 将单词加入下一轮强化列表
# ==========================================

def reinsert_word(queue, word_id, interval=None):
    queue = list(queue)
    if word_id not in queue:
        queue.append(word_id)
    return queue


# ==========================================
# 13. 更新当前轮队列
# ==========================================

def update_review_queue(queue, word_id, new_memory, current_date,
                        memory_mode=True):
    return [item for item in queue if item != word_id]


# ==========================================
# 14. 生成基础学习反馈
# ==========================================

def generate_local_feedback(
    question,
    result,
    memory=None,
    memory_mode=True
):

    word = question["word"]

    if result == RESULT_CORRECT:

        title = "回答正确！"

        feedback = (
            f"本次正确回答了 {word}。"
            "继续保持。"
        )

    elif result == RESULT_WRONG:

        title = "回答错误"

        feedback = (
            f"本次未能正确回答 {word}，"
            "建议结合释义和例句加强记忆。"
        )

    else:

        title = "已记录：记忆模糊"

        feedback = (
            f"你对 {word} 的记忆还不够清晰，"
            "建议重新理解并巩固该单词。"
        )

    return {
        "title": title,

        "feedback": feedback,

        "explanation": question.get(
            "explanation", ""
        ),

        "correct_answer": question[
            "correct_answer"
        ],

        "memory_feedback": get_memory_feedback(
            memory,
            memory_mode
        )
    }


# ==========================================
# 15. 完整答题处理入口
# ==========================================

def process_answer(
    question,
    queue,
    current_date,
    user_answer=None,
    uncertain=False,
    memory_mode=True,
    simulation_mode=False
):

    # 第一步：判断答案
    result = check_answer(
        question,
        user_answer,
        uncertain
    )

    # 第二步：更新记忆并写入数据库
    new_memory = submit_answer(
        word_id=question["word_id"],

        result=result,

        current_date=current_date,

        memory_mode=memory_mode,

        simulation_mode=simulation_mode,

        question_type=question[
            "question_type"
        ],

        user_answer=(
            "记忆模糊，不知道"
            if uncertain
            else str(user_answer)
        ),

        correct_answer=question[
            "correct_answer"
        ]
    )

    # 第三步：更新复习队列
    new_queue = update_review_queue(
        queue=queue,

        word_id=question["word_id"],

        new_memory=new_memory,

        current_date=current_date,

        memory_mode=memory_mode
    )

    # 第四步：生成基础反馈
    feedback = generate_local_feedback(
        question,
        result,
        new_memory,
        memory_mode
    )

    return {
        "result": result,

        "word_id": question["word_id"],

        "memory": new_memory,

        "queue": new_queue,

        "feedback": feedback
    }


# ==========================================
# 16. 创建学习会话
# ==========================================

def create_study_session(
    current_date,
    memory_mode=True,
    simulation_mode=False,
    study_count=DEFAULT_STUDY_COUNT,
    study_type="mixed",
    seed=None
):

    queue = create_study_queue(
        current_date=current_date,

        memory_mode=memory_mode,

        simulation_mode=simulation_mode,

        study_count=study_count,

        study_type=study_type,

        seed=seed
    )

    return {
        "session_id": uuid.uuid4().hex,

        "current_date": str(current_date),

        "memory_mode": memory_mode,

        "simulation_mode": simulation_mode,

        "study_type": study_type,

        "queue": queue,
        "next_round_queue": [],
        "round_number": 1,
        "round_total": len(queue),
        "round_answered": 0,

        "initial_count": len(queue),

        "answered_count": 0,

        "correct_count": 0,

        "wrong_count": 0,

        "uncertain_count": 0,

        "attempt_counts": {},

        "current_question": None,

        "last_feedback": None,

        "finished": len(queue) == 0
    }


# ==========================================
# 17. 获取下一道题
# ==========================================

def get_next_question(session):

    # 当前题目尚未提交时，不重新生成
    if session["current_question"] is not None:

        return session["current_question"]

    queue = session["queue"]

    if not queue:

        session["finished"] = True

        return None

    word_id = queue[0]

    attempt_count = session[
        "attempt_counts"
    ].get(word_id, 0)

    question = generate_question(
        word_id=word_id,

        memory_mode=session[
            "memory_mode"
        ],

        simulation_mode=session[
            "simulation_mode"
        ],

        attempt_count=attempt_count,
        current_date=session["current_date"]
    )

    session["current_question"] = question

    return question


# ==========================================
# 18. 提交当前会话答案
# ==========================================

def submit_session_answer(
    session,
    user_answer=None,
    uncertain=False
):

    question = session.get(
        "current_question"
    )

    if question is None:

        raise ValueError(
            "当前没有待提交的题目"
        )

    result_data = process_answer(
        question=question,

        queue=session["queue"],

        current_date=session[
            "current_date"
        ],

        user_answer=user_answer,

        uncertain=uncertain,

        memory_mode=session[
            "memory_mode"
        ],

        simulation_mode=session[
            "simulation_mode"
        ]
    )

    result = result_data["result"]

    word_id = question["word_id"]

    # 更新会话答题统计
    session["answered_count"] += 1
    session["round_answered"] += 1

    if result == RESULT_CORRECT:

        session["correct_count"] += 1

    elif result == RESULT_WRONG:

        session["wrong_count"] += 1

    else:

        session["uncertain_count"] += 1

    # 更新单词本次会话的答题次数
    old_count = session[
        "attempt_counts"
    ].get(word_id, 0)

    session["attempt_counts"][
        word_id
    ] = old_count + 1

    # 更新复习队列
    session["queue"] = result_data[
        "queue"
    ]

    # 只将仍需当天强化的单词放入下一轮
    memory = result_data["memory"]
    if (session["memory_mode"] and memory is not None
            and memory["status"] == "reinforcement"
            and memory.get("next_review_date")
            and memory["next_review_date"] <= session["current_date"]):
        session["next_round_queue"] = reinsert_word(
            session["next_round_queue"], word_id)

    result_data["completed_round"] = session["round_number"]
    result_data["round_transition"] = False
    session["current_question"] = None

    # 当前轮全部结束后，才允许下一轮开始
    if not session["queue"] and session["next_round_queue"]:
        session["queue"] = session["next_round_queue"][:]
        session["next_round_queue"] = []
        session["round_number"] += 1
        session["round_total"] = len(session["queue"])
        session["round_answered"] = 0
        result_data["round_transition"] = True
        result_data["next_round_number"] = session["round_number"]
        result_data["next_round_count"] = len(session["queue"])

    session["finished"] = not session["queue"]
    result_data["queue"] = list(session["queue"])
    session["last_feedback"] = result_data

    return result_data


# ==========================================
# 19. 获取本次学习统计
# ==========================================

def get_session_statistics(session):

    answered = session["answered_count"]

    correct = session["correct_count"]

    accuracy = (
        round(correct / answered * 100, 2)
        if answered > 0
        else 0.0
    )

    return {
        "initial_count": session[
            "initial_count"
        ],

        "answered_count": answered,

        "correct_count": correct,

        "wrong_count": session[
            "wrong_count"
        ],

        "uncertain_count": session[
            "uncertain_count"
        ],

        "remaining_count": len(
            session["queue"]
        ),

        "accuracy": accuracy,

        "finished": session[
            "finished"
        ]
    }