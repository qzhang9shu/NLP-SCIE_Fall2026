from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

from database import get_connection


# ==========================================
# 1. 核心记忆算法参数
# ==========================================

DAILY_CORRECT_TARGET = 2
CONSECUTIVE_DAYS_TARGET = 3
LONG_REVIEW_MONTHS = 3


# ==========================================
# 2. 状态定义
# ==========================================

STATUS_NEW = "new"
STATUS_MASTERED = "mastered"
STATUS_REINFORCEMENT = "reinforcement"
STATUS_DAILY_REVIEW = "daily_review"

RESULT_CORRECT = "correct"
RESULT_WRONG = "wrong"
RESULT_UNCERTAIN = "uncertain"


STATUS_NAMES = {
    STATUS_NEW: "未学习",
    STATUS_MASTERED: "已掌握",
    STATUS_REINFORCEMENT: "当天强化复习",
    STATUS_DAILY_REVIEW: "跨天巩固复习"
}

RESULT_NAMES = {
    RESULT_CORRECT: "回答正确",
    RESULT_WRONG: "回答错误",
    RESULT_UNCERTAIN: "记忆模糊"
}


# ==========================================
# 3. 日期处理
# ==========================================

def parse_date(value):

    if isinstance(value, date):
        return value

    return date.fromisoformat(str(value))


def next_day(current_date):

    current_date = parse_date(current_date)

    return (
        current_date + timedelta(days=1)
    ).isoformat()


def three_months_later(current_date):

    current_date = parse_date(current_date)

    return (
        current_date
        + relativedelta(months=LONG_REVIEW_MONTHS)
    ).isoformat()


# ==========================================
# 4. 进入当天强化复习
# ==========================================

def enter_reinforcement(memory, current_date):

    memory["status"] = STATUS_REINFORCEMENT

    memory["daily_correct_streak"] = 0

    memory["consecutive_correct_days"] = 0

    memory["last_success_day"] = None

    memory["next_review_date"] = str(current_date)

    return memory


# ==========================================
# 5. 进入跨天巩固复习
# ==========================================

def enter_daily_review(memory, current_date):

    memory["status"] = STATUS_DAILY_REVIEW

    memory["daily_correct_streak"] = 0

    memory["next_review_date"] = next_day(
        current_date
    )

    return memory


# ==========================================
# 6. 进入长期记忆阶段
# ==========================================

def enter_mastered(memory, current_date):

    memory["status"] = STATUS_MASTERED

    memory["daily_correct_streak"] = 0

    memory["next_review_date"] = (
        three_months_later(current_date)
    )

    return memory


# ==========================================
# 7. 核心记忆状态更新算法
# ==========================================

def calculate_memory_update(
    memory,
    result,
    current_date,
    question_type="choice"
):

    current_date = parse_date(current_date)
    today = current_date.isoformat()

    memory = dict(memory)

    if result not in (
        RESULT_CORRECT,
        RESULT_WRONG,
        RESULT_UNCERTAIN
    ):
        raise ValueError("无效的答题结果")

    # 防止时间倒退
    last_review = memory.get("last_review_date")

    if last_review and today < last_review:
        raise ValueError("学习日期不能早于历史学习日期")

    # 防止尚未到期的单词被提前计入复习
    due_date = memory.get("next_review_date")

    if (
        memory["status"] != STATUS_NEW
        and due_date
        and today < due_date
    ):
        raise ValueError("该单词尚未到复习日期")

    # 判断是否为当天第一次答题
    is_first_today = (
        memory.get("daily_first_date") != today
    )

    # 新的一天
    if is_first_today:

        memory["daily_first_date"] = today

        memory["daily_first_result"] = result

        memory["daily_correct_streak"] = 0

    # 记录首次学习日期
    if not memory.get("first_study_date"):

        memory["first_study_date"] = today

    # 更新最近复习日期
    memory["last_review_date"] = today

    status = memory["status"]
    # 默认题型进度独立于额外拼写；跨日保留进度，但连续正确清零。
    index = memory.get("question_type_index", 0) % 4
    if status == STATUS_REINFORCEMENT:
        forced = memory["daily_correct_streak"] > 0 and index != 3
        if not forced:
            index = (index + 1) % 4
        memory["question_type_index"] = index
    else:
        memory["question_type_index"] = 1

    # --------------------------------------
    # 阶段一：普通学习 / 三个月长期复习
    # --------------------------------------

    if status in (
        STATUS_NEW,
        STATUS_MASTERED
    ):

        memory["consecutive_correct_days"] = 0
        memory["last_success_day"] = None

        if result == RESULT_CORRECT:

            memory["long_correct_count"] += 1

            memory = enter_mastered(
                memory,
                current_date
            )

        elif result == RESULT_WRONG:

            memory["wrong_count"] += 1

            memory = enter_reinforcement(
                memory,
                current_date
            )

        else:

            memory["uncertain_count"] += 1

            memory = enter_reinforcement(
                memory,
                current_date
            )

    # --------------------------------------
    # 阶段二：当天强化复习
    # --------------------------------------

    elif status == STATUS_REINFORCEMENT:

        if result == RESULT_CORRECT:

            memory["correct_count"] += 1

            memory["daily_correct_streak"] += 1

            # 连续两次正确，结束当天复习
            if (
                memory["daily_correct_streak"]
                >= DAILY_CORRECT_TARGET
                and question_type == "spelling"
            ):

                memory = enter_daily_review(
                    memory,
                    current_date
                )

            else:

                memory["next_review_date"] = today

        elif result == RESULT_WRONG:

            memory["wrong_count"] += 1

            memory = enter_reinforcement(
                memory,
                current_date
            )

        else:

            memory["uncertain_count"] += 1

            memory = enter_reinforcement(
                memory,
                current_date
            )

    # --------------------------------------
    # 阶段三：跨天巩固复习
    # --------------------------------------

    elif status == STATUS_DAILY_REVIEW:

        if result == RESULT_CORRECT:

            memory["correct_count"] += 1

            last_success_day = memory.get(
                "last_success_day"
            )

            yesterday = (
                current_date - timedelta(days=1)
            ).isoformat()

            # 必须是真正连续的日期
            if last_success_day == yesterday:

                memory["consecutive_correct_days"] += 1

            else:

                memory["consecutive_correct_days"] = 1

            memory["last_success_day"] = today

            # 连续三天首次答对
            if (
                memory["consecutive_correct_days"]
                >= CONSECUTIVE_DAYS_TARGET
            ):

                memory = enter_mastered(
                    memory,
                    current_date
                )

            else:

                memory = enter_daily_review(
                    memory,
                    current_date
                )

        elif result == RESULT_WRONG:

            memory["wrong_count"] += 1

            memory = enter_reinforcement(
                memory,
                current_date
            )

        else:

            memory["uncertain_count"] += 1

            memory = enter_reinforcement(
                memory,
                current_date
            )

    else:

        raise ValueError(
            f"未知记忆状态：{status}"
        )

    return memory


# ==========================================
# 8. 将更新后的记忆写入数据库
# ==========================================

def save_memory(conn, memory):

    conn.execute("""
        UPDATE memory

        SET
            long_correct_count = ?,
            correct_count = ?,
            wrong_count = ?,
            uncertain_count = ?,

            daily_correct_streak = ?,
            consecutive_correct_days = ?,

            status = ?,

            first_study_date = ?,
            last_review_date = ?,
            next_review_date = ?,

            daily_first_result = ?,
            daily_first_date = ?,
            last_success_day = ?,

            question_type_index = ?,
            updated_at = CURRENT_TIMESTAMP

        WHERE word_id = ?

    """, (
        memory["long_correct_count"],
        memory["correct_count"],
        memory["wrong_count"],
        memory["uncertain_count"],

        memory["daily_correct_streak"],
        memory["consecutive_correct_days"],

        memory["status"],

        memory["first_study_date"],
        memory["last_review_date"],
        memory["next_review_date"],

        memory["daily_first_result"],
        memory["daily_first_date"],
        memory["last_success_day"],

        memory.get("question_type_index", 0),
        memory["word_id"]
    ))


# ==========================================
# 9. 提交答案与自动保存
# ==========================================

def submit_answer(
    word_id,
    result,
    current_date,
    memory_mode=True,
    simulation_mode=False,
    question_type="choice",
    user_answer="",
    correct_answer=""
):

    current_date = parse_date(current_date)

    if result not in RESULT_NAMES:
        raise ValueError("无效的答题结果")

    with get_connection(simulation_mode) as conn:

        # 锁定写事务，避免同时更新同一条记忆
        conn.execute("BEGIN IMMEDIATE")

        row = conn.execute("""
            SELECT *
            FROM memory
            WHERE word_id = ?
        """, (word_id,)).fetchone()

        if row is None:
            raise ValueError("未找到该单词的记忆记录")

        old_memory = dict(row)

        # ----------------------------------
        # 开启记忆模式
        # ----------------------------------

        if memory_mode:

            new_memory = calculate_memory_update(
                old_memory,
                result,
                current_date,
                question_type
            )

            save_memory(conn, new_memory)

        # ----------------------------------
        # 关闭记忆模式
        # ----------------------------------

        else:

            # 不修改已有的记忆和复习计划
            new_memory = None

        # ----------------------------------
        # 保存答题历史
        # ----------------------------------

        conn.execute("""
            INSERT INTO study_history (
                word_id,
                study_date,
                question_type,
                user_answer,
                correct_answer,
                result,
                memory_mode
            )

            VALUES (?, ?, ?, ?, ?, ?, ?)

        """, (
            word_id,
            current_date.isoformat(),
            question_type,
            user_answer,
            correct_answer,
            result,
            int(memory_mode)
        ))

        return new_memory


# ==========================================
# 10. 手动纠错功能
# ==========================================

def manual_correct_memory(
    word_id,
    current_date,
    target_status,
    reason="用户手动纠正记忆状态",
    simulation_mode=False
):

    current_date = parse_date(current_date)
    today = current_date.isoformat()

    if target_status not in (
        STATUS_MASTERED,
        STATUS_REINFORCEMENT,
        STATUS_NEW
    ):

        raise ValueError("不支持的手动纠错状态")

    with get_connection(simulation_mode) as conn:

        conn.execute("BEGIN IMMEDIATE")

        row = conn.execute("""
            SELECT *
            FROM memory
            WHERE word_id = ?
        """, (word_id,)).fetchone()

        if row is None:
            raise ValueError("未找到该单词")

        memory = dict(row)

        last_review = memory.get("last_review_date")

        if last_review and today < last_review:
            raise ValueError("纠错日期不能早于历史学习日期")

        old_status = memory["status"]
        memory["question_type_index"] = 0

        memory["daily_correct_streak"] = 0

        memory["consecutive_correct_days"] = 0

        memory["last_success_day"] = None

        memory["daily_first_date"] = None

        memory["daily_first_result"] = None

        # 手动标记为已掌握
        if target_status == STATUS_MASTERED:

            if not memory["first_study_date"]:
                memory["first_study_date"] = today

            memory = enter_mastered(
                memory,
                current_date
            )

        # 手动标记为薄弱单词
        elif target_status == STATUS_REINFORCEMENT:

            if not memory["first_study_date"]:
                memory["first_study_date"] = today

            memory = enter_reinforcement(
                memory,
                current_date
            )

        # 手动重新学习
        elif target_status == STATUS_NEW:

            memory["status"] = STATUS_NEW

            memory["next_review_date"] = None

        # 保存更新后的记忆
        save_memory(conn, memory)

        # 保存纠错历史
        conn.execute("""
            INSERT INTO correction_history (
                word_id,
                correction_date,
                old_status,
                new_status,
                reason
            )

            VALUES (?, ?, ?, ?, ?)

        """, (
            word_id,
            today,
            old_status,
            memory["status"],
            reason
        ))

        return memory


# ==========================================
# 11. 生成复习状态反馈
# ==========================================

def get_memory_feedback(
    memory,
    memory_mode=True
):

    if not memory_mode:

        return (
            "当前为无记忆模式，"
            "本次答题不会修改记忆状态和复习计划。"
        )

    if memory is None:
        return "暂无记忆记录"

    status = memory["status"]

    if status == STATUS_NEW:

        return "该单词尚未开始学习。"

    elif status == STATUS_REINFORCEMENT:

        streak = memory["daily_correct_streak"]

        remaining = max(
            0,
            DAILY_CORRECT_TARGET - streak
        )

        return (
            f"当前处于当天强化复习阶段。"
            f"已连续答对 {streak} 次，"
            f"还需要至少连续答对 {remaining} 次，且最后一次为拼写正确，"
            f"才能结束当天复习。"
        )

    elif status == STATUS_DAILY_REVIEW:

        days = memory["consecutive_correct_days"]

        return (
            f"当前处于跨天巩固阶段。"
            f"已连续 {days} 天首次答题正确，"
            f"目标为 {CONSECUTIVE_DAYS_TARGET} 天。"
            f"下次复习日期："
            f"{memory['next_review_date']}。"
        )

    elif status == STATUS_MASTERED:

        return (
            f"该单词已达到系统设定的掌握标准，"
            f"进入长期记忆阶段。"
            f"下次复习日期："
            f"{memory['next_review_date']}。"
        )

    return "未知记忆状态"


# ==========================================
# 12. 计算单词历史正确率
# ==========================================

def calculate_accuracy(memory):

    total_correct = (
        memory["long_correct_count"]
        + memory["correct_count"]
    )

    total_answers = (
        total_correct
        + memory["wrong_count"]
        + memory["uncertain_count"]
    )

    if total_answers == 0:
        return 0.0

    return round(
        total_correct / total_answers * 100,
        2
    )


# ==========================================
# 13. 计算复习优先级
# ==========================================

def calculate_priority(memory, current_date):

    current_date = parse_date(current_date)

    status = memory["status"]

    priority = 0

    # 不同记忆状态的基础优先级
    if status == STATUS_REINFORCEMENT:

        priority += 1000

    elif status == STATUS_DAILY_REVIEW:

        priority += 500

    elif status == STATUS_MASTERED:

        priority += 100

    # 历史错误和模糊次数
    priority += memory["wrong_count"] * 3

    priority += memory["uncertain_count"] * 2

    # 超期复习的单词提高优先级
    next_review_date = memory.get(
        "next_review_date"
    )

    if next_review_date:

        due_date = parse_date(next_review_date)

        overdue_days = (
            current_date - due_date
        ).days

        priority += max(0, overdue_days) * 5

    return priority