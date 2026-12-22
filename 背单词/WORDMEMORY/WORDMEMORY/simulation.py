from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

from database import (
    init_all_databases,
    get_connection,
    get_setting,
    set_setting,
    get_due_words,
    get_statistics,
    reset_simulation
)


# ==========================================
# 1. 日期格式转换
# ==========================================

def parse_date(value):

    if isinstance(value, date):
        return value

    return date.fromisoformat(str(value))


# ==========================================
# 2. 初始化模拟时间系统
# ==========================================

def initialize_simulation():

    init_all_databases()

    default_settings = {
        "simulation_mode": "0",
        "memory_mode": "1"
    }

    with get_connection(False) as conn:

        for key, value in default_settings.items():

            conn.execute("""
                INSERT OR IGNORE INTO settings (
                    key,
                    value
                )

                VALUES (?, ?)

            """, (key, value))

    with get_connection(True) as conn:

        conn.execute("""
            INSERT OR IGNORE INTO settings (
                key,
                value
            )

            VALUES ('simulation_date', ?)

        """, (date.today().isoformat(),))


# ==========================================
# 3. 获取记忆模式状态
# ==========================================

def get_memory_mode():

    value = get_setting(
        "memory_mode",
        default="1",
        simulation_mode=False
    )

    return value == "1"


# ==========================================
# 4. 保存记忆模式状态
# ==========================================

def set_memory_mode(enabled):

    set_setting(
        key="memory_mode",

        value="1" if enabled else "0",

        simulation_mode=False
    )

    return bool(enabled)


# ==========================================
# 5. 获取模拟模式状态
# ==========================================

def get_simulation_mode():

    value = get_setting(
        "simulation_mode",
        default="0",
        simulation_mode=False
    )

    return value == "1"


# ==========================================
# 6. 保存模拟模式状态
# ==========================================

def set_simulation_mode(enabled):

    set_setting(
        key="simulation_mode",

        value="1" if enabled else "0",

        simulation_mode=False
    )

    return bool(enabled)


# ==========================================
# 7. 获取已保存的模拟日期
# ==========================================

def get_simulation_date():

    saved_date = get_setting(
        key="simulation_date",

        default=date.today().isoformat(),

        simulation_mode=True
    )

    return parse_date(saved_date)


# ==========================================
# 8. 获取最近一次模拟操作日期
# ==========================================

def get_latest_simulation_activity():

    with get_connection(True) as conn:

        row = conn.execute("""
            SELECT MAX(activity_date)
                AS latest_date

            FROM (

                SELECT study_date
                    AS activity_date

                FROM study_history

                UNION ALL

                SELECT correction_date
                    AS activity_date

                FROM correction_history

                UNION ALL

                SELECT last_review_date
                    AS activity_date

                FROM memory

            )

        """).fetchone()

        if row and row["latest_date"]:

            return parse_date(
                row["latest_date"]
            )

        return None


# ==========================================
# 9. 检查模拟实验是否已经开始
# ==========================================

def has_simulation_activity():

    return (
        get_latest_simulation_activity()
        is not None
    )


# ==========================================
# 10. 设置模拟日期
# ==========================================

def set_simulation_date(new_date):

    new_date = parse_date(new_date)

    with get_connection(True) as conn:

        conn.execute("BEGIN IMMEDIATE")

        saved = conn.execute("""
            SELECT value
            FROM settings
            WHERE key = 'simulation_date'
        """).fetchone()

        old_date = (
            parse_date(saved["value"])
            if saved
            else date.today()
        )

        activity = conn.execute("""
            SELECT MAX(activity_date)
                AS latest_date

            FROM (

                SELECT study_date
                    AS activity_date
                FROM study_history

                UNION ALL

                SELECT correction_date
                    AS activity_date
                FROM correction_history

                UNION ALL

                SELECT last_review_date
                    AS activity_date
                FROM memory

            )

        """).fetchone()

        latest_date = (
            parse_date(activity["latest_date"])
            if activity and activity["latest_date"]
            else None
        )

        # 实验开始后，不允许时间倒退
        if latest_date is not None:

            minimum_date = max(
                old_date,
                latest_date
            )

            if new_date < minimum_date:

                raise ValueError(
                    "模拟实验已经开始，"
                    "日期只能向后推进。"
                    "如需重新选择过去的日期，"
                    "请先重置模拟实验。"
                )

        # 保存模拟日期
        conn.execute("""
            INSERT INTO settings (
                key,
                value
            )

            VALUES ('simulation_date', ?)

            ON CONFLICT(key)

            DO UPDATE SET
                value = excluded.value

        """, (new_date.isoformat(),))

    return new_date


# ==========================================
# 11. 获取系统当前学习日期
# ==========================================

def get_current_date(simulation_mode=None):

    if simulation_mode is None:

        simulation_mode = (
            get_simulation_mode()
        )

    # 模拟模式使用人为设定的日期
    if simulation_mode:

        return get_simulation_date()

    # 正常模式使用电脑真实日期
    return date.today()


# ==========================================
# 12. 模拟日期向后推进指定天数
# ==========================================

def advance_days(days=1):

    days = int(days)

    if days < 0:

        raise ValueError(
            "推进天数不能为负数"
        )

    current_date = get_simulation_date()

    new_date = (
        current_date
        + timedelta(days=days)
    )

    return set_simulation_date(
        new_date
    )


# ==========================================
# 13. 模拟日期向后推进指定月份
# ==========================================

def advance_months(months=3):

    months = int(months)

    if months < 0:

        raise ValueError(
            "推进月份不能为负数"
        )

    current_date = get_simulation_date()

    new_date = (
        current_date
        + relativedelta(months=months)
    )

    return set_simulation_date(
        new_date
    )


# ==========================================
# 14. 获取下一次复习日期
# ==========================================

def get_next_scheduled_review(
    current_date=None,
    simulation_mode=True
):

    if current_date is None:

        current_date = get_current_date(
            simulation_mode
        )

    current_date = parse_date(
        current_date
    )

    with get_connection(
        simulation_mode
    ) as conn:

        row = conn.execute("""
            SELECT MIN(next_review_date)
                AS next_date

            FROM memory

            WHERE status != 'new'

            AND next_review_date IS NOT NULL

            AND next_review_date > ?

        """, (
            current_date.isoformat(),
        )).fetchone()

        if row and row["next_date"]:

            return parse_date(
                row["next_date"]
            )

        return None


# ==========================================
# 15. 自动跳转到下一次复习日期
# ==========================================

def jump_to_next_review():

    current_date = get_simulation_date()

    # 当前仍有到期单词时，不自动跳过
    due_words = get_due_words(
        current_date,
        simulation_mode=True
    )

    if due_words:

        raise ValueError(
            "当前仍有待复习单词，"
            "请先完成今日复习，"
            "再跳转至下一次复习日期。"
        )

    next_date = get_next_scheduled_review(
        current_date=current_date,
        simulation_mode=True
    )

    if next_date is None:

        raise ValueError(
            "当前没有已安排的未来复习任务"
        )

    return set_simulation_date(
        next_date
    )


# ==========================================
# 16. 获取指定日期的复习计划
# ==========================================

def get_review_schedule(
    start_date=None,
    end_date=None,
    simulation_mode=False
):

    with get_connection(
        simulation_mode
    ) as conn:

        sql = """
            SELECT
                w.id AS word_id,
                w.word,
                w.meaning,

                m.status,
                m.next_review_date,

                m.long_correct_count,
                m.correct_count,
                m.wrong_count,
                m.uncertain_count,

                m.daily_correct_streak,
                m.consecutive_correct_days

            FROM words AS w

            INNER JOIN memory AS m
                ON w.id = m.word_id

            WHERE m.next_review_date
                IS NOT NULL

            AND m.status != 'new'
        """

        params = []

        if start_date is not None:

            sql += """
                AND m.next_review_date >= ?
            """

            params.append(
                parse_date(
                    start_date
                ).isoformat()
            )

        if end_date is not None:

            sql += """
                AND m.next_review_date <= ?
            """

            params.append(
                parse_date(
                    end_date
                ).isoformat()
            )

        sql += """
            ORDER BY
                m.next_review_date ASC,
                w.word ASC
        """

        rows = conn.execute(
            sql,
            params
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]


# ==========================================
# 17. 获取复习日历统计
# ==========================================

def get_review_calendar(
    start_date=None,
    end_date=None,
    simulation_mode=False
):

    schedule = get_review_schedule(
        start_date=start_date,

        end_date=end_date,

        simulation_mode=simulation_mode
    )

    calendar = {}

    for item in schedule:

        review_date = item[
            "next_review_date"
        ]

        if review_date not in calendar:

            calendar[review_date] = {
                "date": review_date,

                "total": 0,

                "reinforcement": 0,

                "daily_review": 0,

                "mastered": 0,

                "words": []
            }

        calendar[review_date]["total"] += 1

        status = item["status"]

        if status in (
            "reinforcement",
            "daily_review",
            "mastered"
        ):

            calendar[
                review_date
            ][status] += 1

        calendar[review_date]["words"].append(
            item["word"]
        )

    return [
        calendar[key]
        for key in sorted(calendar)
    ]


# ==========================================
# 18. 获取模拟实验概况
# ==========================================

def get_simulation_summary():

    current_date = get_simulation_date()

    statistics = get_statistics(
        current_date=current_date,

        simulation_mode=True
    )

    with get_connection(True) as conn:

        row = conn.execute("""
            SELECT
                MIN(study_date)
                    AS first_date,

                MAX(study_date)
                    AS last_date,

                COUNT(*)
                    AS total_answers,

                COUNT(DISTINCT study_date)
                    AS study_days

            FROM study_history

        """).fetchone()

        history = dict(row)

    first_date = history["first_date"]

    elapsed_days = 0

    if first_date:

        elapsed_days = max(
            0,

            (
                current_date
                - parse_date(first_date)
            ).days
        )

    next_review = (
        get_next_scheduled_review(
            current_date=current_date,

            simulation_mode=True
        )
    )

    return {
        "simulation_mode": (
            get_simulation_mode()
        ),

        "current_date": (
            current_date.isoformat()
        ),

        "first_study_date": first_date,

        "last_study_date": (
            history["last_date"]
        ),

        "elapsed_days": elapsed_days,

        "study_days": (
            history["study_days"]
        ),

        "total_answers": (
            history["total_answers"]
        ),

        "next_review_date": (
            next_review.isoformat()
            if next_review
            else None
        ),

        "statistics": statistics
    }


# ==========================================
# 19. 重置模拟实验
# ==========================================

def reset_simulation_experiment(
    confirmed=False,
    start_date=None
):

    # 防止误操作
    if not confirmed:

        raise ValueError(
            "请确认是否重置模拟实验"
        )

    if start_date is None:

        start_date = date.today()

    start_date = parse_date(
        start_date
    )

    # 仅清除模拟数据库中的学习记录
    reset_simulation()

    # 设置新的模拟实验起始日期
    set_simulation_date(
        start_date
    )

    return {
        "success": True,

        "message": (
            "模拟实验已重置，"
            "真实学习记录未受到影响。"
        ),

        "current_date": (
            start_date.isoformat()
        )
    }


# ==========================================
# 20. 获取系统运行环境
# ==========================================

def get_runtime_context():

    simulation_mode = (
        get_simulation_mode()
    )

    memory_mode = (
        get_memory_mode()
    )

    current_date = get_current_date(
        simulation_mode
    )

    return {
        "simulation_mode": simulation_mode,

        "memory_mode": memory_mode,

        "current_date": current_date,

        "current_date_str": (
            current_date.isoformat()
        ),

        "real_date": date.today(),

        "database_name": (
            "simulation.db"
            if simulation_mode
            else "learning.db"
        ),

        "mode_name": (
            "模拟学习"
            if simulation_mode
            else "真实学习"
        )
    }


# ==========================================
# 21. 独立运行入口
# ==========================================

if __name__ == "__main__":

    initialize_simulation()

    context = get_runtime_context()

    print("模拟时间系统初始化成功！")

    print(
        "记忆模式：",
        context["memory_mode"]
    )

    print(
        "模拟模式：",
        context["simulation_mode"]
    )

    print(
        "当前学习日期：",
        context["current_date"]
    )

    print(
        "当前数据库：",
        context["database_name"]
    )

    print(
        "已保存的模拟日期：",
        get_simulation_date()
    )