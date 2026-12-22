import streamlit as st
import pandas as pd

from datetime import date

from database import (
    get_all_words,
    get_statistics,
    get_study_history,
    get_due_words
)

from vocabulary import (
    initialize_vocabulary,
    import_external_vocabulary,
    add_custom_word,
    export_vocabulary
)

from memory_engine import (
    STATUS_NAMES,
    manual_correct_memory
)

from review_engine import (
    create_study_session,
    submit_session_answer,
    get_session_statistics
)

from simulation import (
    initialize_simulation,
    get_memory_mode,
    set_memory_mode,
    get_simulation_mode,
    set_simulation_mode,
    get_simulation_date,
    set_simulation_date,
    get_current_date,
    advance_days,
    advance_months,
    jump_to_next_review,
    get_review_schedule,
    get_review_calendar,
    reset_simulation_experiment,
    has_simulation_activity
)

from ai_service import (
    load_ai_config,
    save_ai_config,
    is_ai_available,
    generate_smart_question,
    generate_word_profile,
    generate_fallback_explanation,
    generate_smart_explanation,
    generate_ai_report,
    test_ai_connection
)


# ==========================================
# 1. 网页基础设置
# ==========================================

st.set_page_config(
    page_title="WordMemory",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="expanded"
)


# ==========================================
# 2. 网页样式
# ==========================================

st.markdown("""
<style>

.block-container {
    padding-top: 2rem;
    padding-bottom: 3rem;
    max-width: 1400px;
}

[data-testid="stMetric"] {
    background-color: rgba(128,128,128,0.06);
    border: 1px solid rgba(128,128,128,0.18);
    border-radius: 12px;
    padding: 18px;
}

.stButton > button {
    border-radius: 8px;
    min-height: 42px;
}

.stTabs [data-baseweb="tab-list"] {
    gap: 20px;
}

.stTabs [data-baseweb="tab"] {
    font-size: 16px;
    font-weight: 600;
}

</style>
""", unsafe_allow_html=True)


# ==========================================
# 3. 初始化系统
# ==========================================

if "system_initialized" not in st.session_state:

    initialize_vocabulary()

    initialize_simulation()

    st.session_state.system_initialized = True


DEFAULT_STATE = {
    "study_session": None,
    "review_session": None,

    "study_feedback": None,
    "review_feedback": None,

    "study_ai_feedback": None,
    "review_ai_feedback": None,

    "memory_toggle": get_memory_mode(),
    "simulation_toggle": get_simulation_mode(),

    "ai_toggle": load_ai_config()["enabled"],

    "ai_report": None
}

for key, value in DEFAULT_STATE.items():

    if key not in st.session_state:

        st.session_state[key] = value


# ==========================================
# 4. 清除当前学习会话
# ==========================================

def clear_sessions():

    for prefix in ("study", "review"):

        st.session_state[
            f"{prefix}_session"
        ] = None

        st.session_state[
            f"{prefix}_feedback"
        ] = None

        st.session_state[
            f"{prefix}_ai_feedback"
        ] = None

    st.session_state.ai_report = None


# ==========================================
# 5. 模式切换
# ==========================================

def change_memory_mode():

    set_memory_mode(
        st.session_state.memory_toggle
    )

    clear_sessions()


def change_simulation_mode():

    set_simulation_mode(
        st.session_state.simulation_toggle
    )

    clear_sessions()


# ==========================================
# 6. 模拟日期操作
# ==========================================

def execute_date_action(action):

    try:

        action()

        clear_sessions()

        st.session_state.pop(
            "simulation_date_input",
            None
        )

        st.session_state["date_message"] = (
            "模拟日期更新成功"
        )

    except Exception as error:

        st.session_state["date_error"] = str(
            error
        )


# ==========================================
# 7. 左侧系统设置栏
# ==========================================

with st.sidebar:

    st.title("📚 WordMemory")

    st.caption("AI 智能英语学习助手")

    st.divider()

    st.header("系统设置")

    st.toggle(
        "记忆模式",
        key="memory_toggle",
        on_change=change_memory_mode,

        help=(
            "开启后根据学习历史安排复习；"
            "关闭后不使用或修改记忆状态。"
        )
    )

    st.toggle(
        "模拟模式",
        key="simulation_toggle",
        on_change=change_simulation_mode,

        help="使用独立数据库和模拟日期。"
    )

    st.toggle(
        "启用 AI 功能",
        key="ai_toggle"
    )

    memory_mode = (
        st.session_state.memory_toggle
    )

    simulation_mode = (
        st.session_state.simulation_toggle
    )

    ai_enabled = (
        st.session_state.ai_toggle
    )

    current_date = get_current_date(
        simulation_mode
    )

    st.divider()

    st.subheader("当前学习日期")

    st.info(
        current_date.strftime("%Y-%m-%d")
    )

    if simulation_mode:

        st.caption(
            "当前使用 simulation.db"
        )

        if "simulation_date_input" not in (
            st.session_state
        ):

            st.session_state[
                "simulation_date_input"
            ] = get_simulation_date()

        selected_date = st.date_input(
            "选择模拟日期",

            min_value=(
                get_simulation_date()
                if has_simulation_activity()
                else date(2000, 1, 1)
            ),

            max_value=date(2100, 12, 31),

            key="simulation_date_input"
        )

        if st.button(
            "应用模拟日期",
            use_container_width=True
        ):

            try:

                set_simulation_date(
                    selected_date
                )

                clear_sessions()

                st.rerun()

            except Exception as error:

                st.error(str(error))

        c1, c2 = st.columns(2)

        c1.button(
            "下一天",
            use_container_width=True,

            on_click=execute_date_action,

            args=(lambda: advance_days(1),)
        )

        c2.button(
            "下一周",
            use_container_width=True,

            on_click=execute_date_action,

            args=(lambda: advance_days(7),)
        )

        c3, c4 = st.columns(2)

        c3.button(
            "推进30天",
            use_container_width=True,

            on_click=execute_date_action,

            args=(lambda: advance_days(30),)
        )

        c4.button(
            "三个月后",
            use_container_width=True,

            on_click=execute_date_action,

            args=(lambda: advance_months(3),)
        )

        st.button(
            "跳转到下一次复习日",
            use_container_width=True,

            on_click=execute_date_action,

            args=(jump_to_next_review,)
        )

        if "date_message" in st.session_state:

            st.success(
                st.session_state.pop(
                    "date_message"
                )
            )

        if "date_error" in st.session_state:

            st.warning(
                st.session_state.pop(
                    "date_error"
                )
            )

        with st.expander("重置模拟实验"):

            confirmed = st.checkbox(
                "确认清除全部模拟学习记录"
            )

            st.button(
                "确认重置",

                disabled=not confirmed,

                use_container_width=True,

                on_click=execute_date_action,

                args=(
                    lambda:
                    reset_simulation_experiment(
                        confirmed=True
                    ),
                )
            )

    else:

        st.caption(
            "当前使用 learning.db"
        )

    st.divider()

    # --------------------------------------
    # AI API 设置
    # --------------------------------------

    with st.expander("🤖 AI 服务设置"):

        config = load_ai_config()

        api_key = st.text_input(
            "API Key",

            type="password",

            placeholder="输入 DeepSeek API Key"
        )

        base_url = st.text_input(
            "API 服务地址",

            value=config["base_url"]
        )

        model_name = st.text_input(
            "模型名称",

            value=config["model"]
        )

        if st.button(
            "保存 AI 配置",
            use_container_width=True
        ):

            save_ai_config(
                api_key=(
                    api_key
                    or config["api_key"]
                ),

                base_url=base_url,

                model=model_name,

                enabled=ai_enabled
            )

            st.success("AI 配置已保存")

        if st.button(
            "测试 API 连接",
            use_container_width=True
        ):

            with st.spinner(
                "正在连接 AI 服务..."
            ):

                result = test_ai_connection()

            if result["success"]:

                st.success(
                    result["message"]
                )

            else:

                st.error(
                    result["message"]
                )

        if ai_enabled and is_ai_available():

            st.success("AI 已配置")

        else:

            st.caption(
                "当前可以使用本地出题功能"
            )

        st.caption(
            "API 调用会发送当前单词、答案及"
            "启用记忆模式时的相关学习记录。"
        )

    st.divider()

    st.caption("WordMemory v1.0")

    st.caption("SQLite · Streamlit · LLM")


# ==========================================
# 8. 获取系统统计信息
# ==========================================

statistics = get_statistics(
    current_date,
    simulation_mode
)


# ==========================================
# 9. 网页顶部
# ==========================================

st.title("📚 WordMemory")

st.caption(
    "基于持久化记忆与大语言模型的"
    "智能英语学习助手"
)

mode_text = (
    "模拟学习"
    if simulation_mode
    else "真实学习"
)

memory_text = (
    "智能记忆模式"
    if memory_mode
    else "无记忆对照模式"
)

st.caption(
    f"{mode_text} ｜ "
    f"{memory_text} ｜ "
    f"{current_date}"
)

if not memory_mode:

    st.warning(
        "当前为无记忆模式："
        "系统不会根据历史记忆安排题目，"
        "也不会修改已有的单词记忆状态。"
    )

col1, col2, col3, col4 = st.columns(4)

col1.metric(
    "累计学习单词",

    statistics["studied_words"]
    if memory_mode else "—"
)

col2.metric(
    "已掌握单词",

    statistics["mastered_words"]
    if memory_mode else "—"
)

col3.metric(
    "薄弱单词",

    statistics["weak_words"]
    if memory_mode else "—"
)

col4.metric(
    "今日待复习",

    statistics["due_words"]
    if memory_mode else "—"
)

st.divider()


# ==========================================
# 10. 学习会话统计展示
# ==========================================

def render_session_statistics(session):
    stats = get_session_statistics(session)
    round_number = session["round_number"]
    total = session["round_total"]
    answered = session["round_answered"]
    pending = len(session["next_round_queue"])

    if session["finished"]:
        st.success("全部学习轮次已完成")
    elif round_number == 1:
        label = "生词初次学习" if session["study_type"] == "new" else "到期单词复习"
        st.info(f"第1轮：{label}｜先完成本轮全部单词")
    else:
        st.info(f"第{round_number}轮：强化循环复习")

    st.progress(answered / total if total else 0.0,
                text=f"第{round_number}轮进度：{answered}/{total}")
    a, b, c, d = st.columns(4)
    a.metric("当前学习轮次", round_number)
    b.metric("本轮剩余单词", len(session["queue"]))
    c.metric("下一轮强化单词", pending)
    d.metric("累计答题正确率", f"{stats['accuracy']}%")
    a, b, c, d = st.columns(4)
    a.metric("累计答题", stats["answered_count"])
    b.metric("累计正确", stats["correct_count"])
    c.metric("累计错误", stats["wrong_count"])
    d.metric("累计模糊", stats["uncertain_count"])
    if pending:
        st.caption(f"已有 {pending} 个单词加入下一轮强化列表，本轮结束后统一复习。")


# ==========================================
# 11. 获取当前题目
# ==========================================

def get_current_question(session):

    if session["current_question"]:

        return session[
            "current_question"
        ]

    if not session["queue"]:

        session["finished"] = True

        return None

    word_id = session["queue"][0]

    attempt_count = session[
        "attempt_counts"
    ].get(word_id, 0)

    with st.spinner("正在准备题目..."):

        question = generate_smart_question(
            word_id=word_id,

            memory_mode=session[
                "memory_mode"
            ],

            simulation_mode=session[
                "simulation_mode"
            ],

            attempt_count=attempt_count,
            current_date=session["current_date"],

            ai_enabled=session[
                "ai_enabled"
            ]
        )

    session["current_question"] = (
        question
    )

    return question


# ==========================================
# 12. 提交答案
# ==========================================

def handle_answer(
    prefix,
    session,
    question,
    user_answer=None,
    uncertain=False
):

    try:

        result = submit_session_answer(
            session=session,

            user_answer=user_answer,

            uncertain=uncertain
        )

        result["question"] = question

        result["user_answer"] = (
            "记忆模糊，不知道"
            if uncertain
            else user_answer
        )

        st.session_state[
            f"{prefix}_feedback"
        ] = result

        st.session_state[
            f"{prefix}_ai_feedback"
        ] = None

        st.rerun()

    except Exception as error:

        st.error(str(error))


# ==========================================
# 13. 展示答题反馈
# ==========================================

def render_feedback(
    prefix,
    session,
    result
):

    feedback = result["feedback"]

    if result["result"] == "correct":

        st.success(
            feedback["title"]
        )

    elif result["result"] == "wrong":

        st.error(
            feedback["title"]
        )

    else:

        st.warning(
            feedback["title"]
        )

    st.write(
        feedback["feedback"]
    )

    st.markdown(
        "**你的答案：**"
    )

    st.text(
        str(result["user_answer"])
    )

    st.markdown(
        "**正确答案：**"
    )

    st.text(
        feedback["correct_answer"]
    )

    st.info(feedback["memory_feedback"])

    # 词义与个性化反馈统一显示在同一个讲解区域。
    ai_feedback_key = f"{prefix}_ai_feedback"
    profile_key = f"{prefix}_profile_{result['question']['question_id']}"
    first_round = result.get("completed_round") == 1
    use_ai = bool(ai_enabled and is_ai_available())
    profile = None

    if first_round:
        if profile_key not in st.session_state:
            with st.spinner("正在准备词义、搭配及例句..."):
                st.session_state[profile_key] = generate_word_profile(
                    result["word_id"], session["simulation_mode"], use_ai)
        profile = st.session_state[profile_key]

    # 首轮自动讲解；后续轮次默认本地反馈，可按需获取 AI 讲解。
    if first_round and st.session_state.get(ai_feedback_key) is None:
        with st.spinner("正在准备学习讲解..."):
            st.session_state[ai_feedback_key] = generate_smart_explanation(
                word_id=result["word_id"], question=result["question"],
                user_answer=result["user_answer"], result=result["result"],
                memory_mode=session["memory_mode"],
                simulation_mode=session["simulation_mode"], ai_enabled=use_ai)
    elif not first_round and use_ai and st.session_state.get(ai_feedback_key) is None:
        if st.button("✨ 获取详细个性化讲解", key=f"{prefix}_explain",
                     use_container_width=True):
            with st.spinner("正在生成学习讲解..."):
                st.session_state[ai_feedback_key] = generate_smart_explanation(
                    word_id=result["word_id"], question=result["question"],
                    user_answer=result["user_answer"], result=result["result"],
                    memory_mode=session["memory_mode"],
                    simulation_mode=session["simulation_mode"], ai_enabled=True)

    explanation = st.session_state.get(ai_feedback_key)
    if explanation is None:
        explanation = generate_fallback_explanation(
            result["word_id"], result["question"], result["result"],
            session["memory_mode"], session["simulation_mode"])

    with st.container(border=True):
        sources = [explanation.get("source")]
        if profile:
            sources.append(profile.get("source"))
        if all(source == "ai" for source in sources):
            st.subheader("✨ AI 个性化学习讲解")
        elif "ai" in sources:
            st.subheader("📖 单词学习讲解（AI 与本地）")
        else:
            st.subheader("📖 本地学习讲解")
        st.markdown(f"**{result['question']['word']}**")
        if profile:
            for field, label in [("parts_of_speech", "词性及常见释义"),
                                 ("collocations", "常见固定搭配"),
                                 ("examples", "例句及翻译")]:
                value = str(profile.get(field) or "").strip()
                if value:
                    st.markdown(f"**{label}**")
                    st.write(value)
        fields = [("explanation", "答案解析"), ("error_analysis", "错误分析"),
                  ("memory_tip", "记忆技巧"), ("mastery_summary", "掌握情况"),
                  ("encouragement", "学习建议")]
        # 已有词义例句时，不再重复显示独立的例句栏目。
        if not profile or not str(profile.get("examples") or "").strip():
            fields[3:3] = [("example", "英文例句"), ("translation", "中文翻译")]
        for field, label in fields:
            value = str(explanation.get(field) or "").strip()
            if value:
                st.markdown(f"**{label}**")
                st.write(value)
        if explanation.get("ai_error") or (use_ai and profile and profile.get("source") != "ai"):
            st.caption("部分 AI 请求未成功，已使用本地讲解。")
        elif not use_ai:
            st.caption("AI 未启用或未配置，当前使用本地词库。")

    st.divider()

    if session["finished"]:
        button_text = "查看最终学习结果"
    elif result.get("round_transition"):
        st.success(f"第{result['completed_round']}轮学习已全部完成！")
        st.info(f"共有 {result['next_round_count']} 个单词需要继续强化复习。")
        button_text = f"开始第{result['next_round_number']}轮强化复习 →"
    else:
        button_text = "下一题 →"

    if st.button(
        button_text,

        key=f"{prefix}_next",

        type="primary",

        use_container_width=True
    ):

        st.session_state[
            f"{prefix}_feedback"
        ] = None

        st.session_state[
            ai_feedback_key
        ] = None
        st.session_state.pop(f"{prefix}_profile_{result['question']['question_id']}", None)

        st.rerun()


# ==========================================
# 14. 学习与复习页面通用函数
# ==========================================

def render_learning_page(
    prefix,
    study_type
):

    session_key = f"{prefix}_session"

    feedback_key = f"{prefix}_feedback"

    session = st.session_state.get(
        session_key
    )

    # 防止继续使用过期日期的会话
    if session:

        if (
            "round_number" not in session
            or
            session["current_date"]
            != str(current_date)

            or session["memory_mode"]
            != memory_mode

            or session["simulation_mode"]
            != simulation_mode
        ):

            st.session_state[
                session_key
            ] = None

            st.session_state[
                feedback_key
            ] = None

            session = None

    # --------------------------------------
    # 尚未开始学习
    # --------------------------------------

    if session is None:

        count = st.number_input(
            "本轮初始单词数量",

            min_value=1,

            max_value=500,

            value=20,

            step=1,

            key=f"{prefix}_count"
        )

        if study_type == "review":

            if memory_mode:

                st.info(
                    f"当前有 "
                    f"{statistics['due_words']} "
                    "个到期单词需要复习。"
                )

            else:

                st.info(
                    "无记忆模式将随机选择单词。"
                )

        if st.button(
            "开始学习"
            if study_type == "new"
            else "开始复习",

            key=f"{prefix}_start",

            type="primary",

            use_container_width=True
        ):

            new_session = create_study_session(

                current_date=current_date,

                memory_mode=memory_mode,

                simulation_mode=simulation_mode,

                study_count=count,

                study_type=study_type
            )

            new_session["ai_enabled"] = (
                ai_enabled
            )

            if not new_session["queue"]:

                st.info(
                    "当前没有符合条件的单词。"
                )

            else:

                # 避免两个学习页面同时
                # 持有相互冲突的复习队列
                clear_sessions()

                st.session_state[
                    session_key
                ] = new_session

                st.rerun()

        return

    # --------------------------------------
    # 正在学习
    # --------------------------------------

    render_session_statistics(
        session
    )

    if st.button(
        "结束本次学习",

        key=f"{prefix}_stop"
    ):

        st.session_state[
            session_key
        ] = None

        st.session_state[
            feedback_key
        ] = None

        st.session_state[
            f"{prefix}_ai_feedback"
        ] = None

        st.rerun()

    st.divider()

    # 优先显示上一题反馈
    result = st.session_state.get(
        feedback_key
    )

    if result:

        render_feedback(
            prefix,
            session,
            result
        )

        return

    # --------------------------------------
    # 学习完成
    # --------------------------------------

    if session["finished"]:

        st.success(
            "🎉 本次全部学习轮次已完成！"
        )

        st.write(
            "所有已提交的学习记录"
            "均已保存到本地数据库。"
        )

        if st.button(
            "开始新一轮学习",

            key=f"{prefix}_restart",

            type="primary"
        ):

            st.session_state[
                session_key
            ] = None

            st.rerun()

        return

    # --------------------------------------
    # 展示当前题目
    # --------------------------------------

    question = get_current_question(
        session
    )

    if question is None:

        return

    question_id = question[
        "question_id"
    ]

    with st.container(border=True):

        c1, c2 = st.columns([3, 1])

        c1.caption(
            f"第 "
            f"{session['answered_count'] + 1} "
            "题"
        )

        c2.caption(
            "✨ AI 生成"
            if question["source"] == "ai"
            else "本地题目"
        )

        st.subheader(
            question["title"]
        )

        st.markdown(
            "### "
            + question["question"]
        )

        if question.get("phonetic"):

            st.caption(
                question["phonetic"]
            )

        if question.get("ai_error"):

            st.caption(
                "AI 出题失败，"
                "已切换为本地题目。"
            )

        if question["options"]:

            user_answer = st.radio(

                "请选择答案",

                options=question[
                    "options"
                ],

                index=None,

                key=f"answer_{question_id}"
            )

        else:

            user_answer = st.text_input(

                "请输入英文单词",

                key=f"answer_{question_id}"
            )

        b1, b2 = st.columns(2)

        if b1.button(
            "提交答案",

            key=f"submit_{question_id}",

            type="primary",

            use_container_width=True
        ):

            handle_answer(
                prefix=prefix,

                session=session,

                question=question,

                user_answer=user_answer
            )

        if b2.button(
            "记忆模糊，不知道",

            key=f"uncertain_{question_id}",

            use_container_width=True
        ):

            handle_answer(
                prefix=prefix,

                session=session,

                question=question,

                uncertain=True
            )


# ==========================================
# 15. 创建四个主要功能页面
# ==========================================

tab1, tab2, tab3, tab4 = st.tabs([

    "📖 单词学习",

    "🧠 智能复习",

    "🗂️ 记忆管理",

    "📊 学习统计"
])


# ==========================================
# 16. 单词学习页面
# ==========================================

with tab1:

    st.header("单词学习")

    st.caption(
        "学习新单词，建立初始记忆记录。"
    )

    render_learning_page(
        prefix="study",

        study_type="new"
    )


# ==========================================
# 17. 智能复习页面
# ==========================================

with tab2:

    st.header("智能复习")

    st.caption(
        "根据学习历史、掌握状态和"
        "复习日期安排针对性复习。"
    )

    render_learning_page(
        prefix="review",

        study_type="review"
    )


# ==========================================
# 18. 记忆管理页面
# ==========================================

with tab3:

    st.header("记忆管理")

    words = get_all_words(
        simulation_mode
    )

    st.caption(
        f"当前词库共有 {len(words)} 个单词"
    )

    # --------------------------------------
    # 搜索和筛选
    # --------------------------------------

    search_col, filter_col = st.columns(2)

    keyword = search_col.text_input(
        "搜索单词或中文释义"
    )

    status_options = (
        ["全部"]
        + list(STATUS_NAMES.values())
        if memory_mode
        else ["全部"]
    )

    status_filter = filter_col.selectbox(
        "记忆状态筛选",

        status_options
    )

    filtered_words = []

    for word in words:

        if keyword:

            if (
                keyword.lower()
                not in word["word"].lower()

                and keyword
                not in word["meaning"]
            ):

                continue

        if status_filter != "全部":

            if STATUS_NAMES.get(
                word["status"]
            ) != status_filter:

                continue

        filtered_words.append(word)

    # --------------------------------------
    # 记忆数据库表格
    # --------------------------------------

    table_data = []

    for word in filtered_words:

        row = {
            "单词": word["word"],

            "音标": word["phonetic"],

            "词性": word["part_of_speech"],

            "中文释义": word["meaning"]
        }

        if memory_mode:

            row.update({

                "记忆状态": STATUS_NAMES.get(
                    word["status"],
                    "未知"
                ),

                "长期正确": word[
                    "long_correct_count"
                ],

                "强化正确": word[
                    "correct_count"
                ],

                "错误次数": word[
                    "wrong_count"
                ],

                "模糊次数": word[
                    "uncertain_count"
                ],

                "当天连续正确": word[
                    "daily_correct_streak"
                ],

                "跨天连续正确": word[
                    "consecutive_correct_days"
                ],

                "最近复习": word[
                    "last_review_date"
                ],

                "下次复习": word[
                    "next_review_date"
                ]
            })

        table_data.append(row)

    st.dataframe(
        pd.DataFrame(table_data),

        use_container_width=True,

        hide_index=True,

        height=420
    )

    st.divider()

    # --------------------------------------
    # 手动纠错
    # --------------------------------------

    if memory_mode:

        with st.expander(
            "✏️ 手动纠正单词记忆状态"
        ):

            if words:

                word_map = {
                    word["word"]: word
                    for word in words
                }

                selected_word = st.selectbox(
                    "选择需要纠正的单词",

                    options=list(
                        word_map.keys()
                    )
                )

                selected_data = word_map[
                    selected_word
                ]

                st.write(
                    "当前状态："
                    + STATUS_NAMES.get(
                        selected_data["status"],
                        "未知"
                    )
                )

                target_status = st.selectbox(

                    "纠正后的状态",

                    [
                        "薄弱单词，需要强化复习",
                        "已掌握",
                        "未学习，重新开始"
                    ]
                )

                target_map = {
                    "薄弱单词，需要强化复习":
                        "reinforcement",

                    "已掌握":
                        "mastered",

                    "未学习，重新开始":
                        "new"
                }

                reason = st.text_input(
                    "纠正原因",

                    value="用户手动纠正记忆状态"
                )

                if st.button(
                    "保存记忆纠正"
                ):

                    try:

                        manual_correct_memory(

                            word_id=selected_data[
                                "id"
                            ],

                            current_date=current_date,

                            target_status=target_map[
                                target_status
                            ],

                            reason=reason,

                            simulation_mode=(
                                simulation_mode
                            )
                        )

                        clear_sessions()

                        st.rerun()

                    except Exception as error:

                        st.error(str(error))

    # --------------------------------------
    # 添加自定义单词
    # --------------------------------------

    with st.expander(
        "➕ 添加自定义单词"
    ):

        with st.form("add_word_form"):

            word_input = st.text_input(
                "英文单词"
            )

            meaning_input = st.text_input(
                "中文释义"
            )

            phonetic_input = st.text_input(
                "音标"
            )

            pos_input = st.text_input(
                "词性"
            )

            example_input = st.text_area(
                "英文例句"
            )

            translation_input = st.text_area(
                "例句翻译"
            )

            category_input = st.text_input(
                "词库分类",

                value="自定义词库"
            )

            if st.form_submit_button(
                "添加单词"
            ):

                try:

                    add_custom_word(

                        word=word_input,

                        meaning=meaning_input,

                        phonetic=phonetic_input,

                        part_of_speech=pos_input,

                        example=example_input,

                        translation=translation_input,

                        category=category_input
                    )

                    clear_sessions()

                    st.rerun()

                except Exception as error:

                    st.error(str(error))

    # --------------------------------------
    # 导入外部词库
    # --------------------------------------

    with st.expander(
        "📂 导入与导出词库"
    ):

        st.caption(
            "CSV 文件必须包含 word "
            "和 meaning 两列。"
        )

        uploaded_file = st.file_uploader(
            "上传 CSV 单词库",

            type=["csv"]
        )

        if st.button(
            "导入词库",

            disabled=uploaded_file is None
        ):

            try:

                result = (
                    import_external_vocabulary(
                        uploaded_file.getvalue()
                    )
                )

                clear_sessions()

                st.success(
                    f"成功导入 "
                    f"{result['real']['inserted']} "
                    "个新单词。"
                )

            except Exception as error:

                st.error(str(error))

        st.download_button(

            "导出当前词库",

            data=export_vocabulary(
                simulation_mode
            ),

            file_name="wordmemory_words.csv",

            mime="text/csv"
        )


# ==========================================
# 19. 学习统计页面
# ==========================================

with tab4:

    st.header("学习统计")

    history = get_study_history(
        simulation_mode=simulation_mode,

        memory_mode=memory_mode
    )

    history_df = pd.DataFrame(history)

    total_answers = len(history)

    total_correct = sum(
        item["result"] == "correct"
        for item in history
    )

    total_wrong = sum(
        item["result"] == "wrong"
        for item in history
    )

    total_uncertain = sum(
        item["result"] == "uncertain"
        for item in history
    )

    accuracy = (
        total_correct / total_answers * 100
        if total_answers
        else 0
    )

    a, b, c, d = st.columns(4)

    a.metric(
        "累计答题次数",
        total_answers
    )

    b.metric(
        "累计正确次数",
        total_correct
    )

    c.metric(
        "累计错误次数",
        total_wrong
    )

    d.metric(
        "累计正确率",
        f"{accuracy:.2f}%"
    )

    st.divider()

    # --------------------------------------
    # 答题结果分布
    # --------------------------------------

    left, right = st.columns(2)

    with left:

        st.subheader("答题结果分布")

        result_df = pd.DataFrame({

            "结果": [
                "正确",
                "错误",
                "记忆模糊"
            ],

            "次数": [
                total_correct,
                total_wrong,
                total_uncertain
            ]

        }).set_index("结果")

        st.bar_chart(result_df)

    with right:

        if memory_mode:

            st.subheader("单词记忆状态")

            status_df = pd.DataFrame({

                "状态": [
                    "未学习",
                    "已掌握",
                    "薄弱单词"
                ],

                "数量": [

                    statistics["total_words"]
                    - statistics["studied_words"],

                    statistics["mastered_words"],

                    statistics["weak_words"]
                ]

            }).set_index("状态")

            st.bar_chart(status_df)

        else:

            st.info(
                "无记忆模式不展示"
                "历史记忆状态。"
            )

    # --------------------------------------
    # 每日学习趋势
    # --------------------------------------

    st.subheader("每日学习趋势")

    if not history_df.empty:

        daily = history_df.copy()

        daily["correct"] = (
            daily["result"] == "correct"
        ).astype(int)

        daily["wrong"] = (
            daily["result"] == "wrong"
        ).astype(int)

        daily["uncertain"] = (
            daily["result"] == "uncertain"
        ).astype(int)

        daily = daily.groupby(
            "study_date"
        )[
            [
                "correct",
                "wrong",
                "uncertain"
            ]
        ].sum()

        daily.columns = [
            "正确",
            "错误",
            "记忆模糊"
        ]

        st.line_chart(daily)

    else:

        st.info("暂无学习记录")

    st.divider()

    # --------------------------------------
    # 未来复习日历
    # --------------------------------------

    if memory_mode:

        st.subheader("复习计划")

        schedule = get_review_schedule(
            simulation_mode=simulation_mode
        )

        if schedule:

            schedule_df = pd.DataFrame(
                schedule
            )

            schedule_df["status"] = (
                schedule_df["status"]
                .map(STATUS_NAMES)
            )

            schedule_df = schedule_df[[
                "word",
                "meaning",
                "status",
                "next_review_date"
            ]]

            schedule_df.columns = [
                "单词",
                "释义",
                "记忆状态",
                "计划复习日期"
            ]

            st.dataframe(

                schedule_df,

                use_container_width=True,

                hide_index=True
            )

            calendar = get_review_calendar(
                simulation_mode=simulation_mode
            )

            if calendar:

                calendar_df = pd.DataFrame(
                    calendar
                )

                calendar_df = (
                    calendar_df.set_index("date")
                )

                calendar_df = calendar_df[[
                    "reinforcement",
                    "daily_review",
                    "mastered"
                ]]

                calendar_df.columns = [
                    "当天强化",
                    "跨天巩固",
                    "长期复习"
                ]

                st.bar_chart(calendar_df)

        else:

            st.info("暂无复习计划")

    st.divider()

    # --------------------------------------
    # AI 学习报告
    # --------------------------------------

    st.subheader("✨ AI 学习总结")

    if st.button(
        "生成个性化学习报告",

        disabled=(
            not ai_enabled
            or not is_ai_available()
        )
    ):

        try:

            weak_words = []

            if memory_mode:

                for word in get_all_words(
                    simulation_mode
                ):

                    if word["status"] in (
                        "reinforcement",
                        "daily_review"
                    ):

                        weak_words.append({

                            "word": word["word"],

                            "wrong_count": word[
                                "wrong_count"
                            ],

                            "uncertain_count": word[
                                "uncertain_count"
                            ]
                        })

                weak_words.sort(

                    key=lambda item: (
                        item["wrong_count"]
                        + item["uncertain_count"]
                    ),

                    reverse=True
                )

            report_statistics = {

                "total_answers": total_answers,

                "correct_count": total_correct,

                "wrong_count": total_wrong,

                "uncertain_count": total_uncertain,

                "accuracy": round(
                    accuracy, 2
                )
            }

            if memory_mode:

                report_statistics.update(
                    statistics
                )

            with st.spinner(
                "正在生成学习报告..."
            ):

                st.session_state.ai_report = (
                    generate_ai_report(

                        statistics=report_statistics,

                        weak_words=weak_words[:20],

                        memory_mode=memory_mode,

                        simulation_mode=simulation_mode
                    )
                )

        except Exception as error:

            st.error(
                "AI 报告生成失败："
                + type(error).__name__
            )

    if st.session_state.ai_report:

        report = st.session_state.ai_report

        report_fields = {

            "summary": "学习情况总结",

            "weakness": "薄弱方面分析",

            "suggestion": "学习建议",

            "encouragement": "鼓励性反馈"
        }

        for key, label in report_fields.items():

            if report.get(key):

                st.markdown(
                    f"**{label}**"
                )

                st.write(
                    report[key]
                )

    st.divider()

    # --------------------------------------
    # 历史答题记录
    # --------------------------------------

    with st.expander("查看历史答题记录"):

        if not history_df.empty:

            display_df = history_df[[
                "study_date",
                "word",
                "question_type",
                "user_answer",
                "correct_answer",
                "result"
            ]].copy()

            display_df["result"] = (
                display_df["result"].map({

                    "correct": "正确",

                    "wrong": "错误",

                    "uncertain": "记忆模糊"
                })
            )

            display_df.columns = [

                "学习日期",

                "单词",

                "题型",

                "用户答案",

                "正确答案",

                "答题结果"
            ]

            st.dataframe(

                display_df,

                use_container_width=True,

                hide_index=True
            )

            st.download_button(

                "导出历史学习记录",

                data=display_df.to_csv(
                    index=False
                ).encode("utf-8-sig"),

                file_name="study_history.csv",

                mime="text/csv"
            )

        else:

            st.info("暂无历史答题记录")

    # --------------------------------------
    # 有无记忆对照实验
    # --------------------------------------

    st.divider()

    st.subheader("有记忆与无记忆对照实验")

    comparison_data = []

    for enabled in (True, False):

        records = get_study_history(

            simulation_mode=simulation_mode,

            memory_mode=enabled
        )

        total = len(records)

        correct = sum(
            item["result"] == "correct"
            for item in records
        )

        wrong = sum(
            item["result"] == "wrong"
            for item in records
        )

        uncertain = sum(
            item["result"] == "uncertain"
            for item in records
        )

        comparison_data.append({

            "实验模式": (
                "有记忆模式"
                if enabled
                else "无记忆模式"
            ),

            "答题总次数": total,

            "正确次数": correct,

            "错误次数": wrong,

            "模糊次数": uncertain,

            "涉及单词数": len({

                item["word_id"]
                for item in records
            }),

            "正确率(%)": round(

                correct / total * 100,

                2

            ) if total else 0
        })

    comparison_df = pd.DataFrame(
        comparison_data
    )

    st.dataframe(

        comparison_df,

        use_container_width=True,

        hide_index=True
    )

    st.bar_chart(

        comparison_df.set_index(
            "实验模式"
        )[["正确率(%)"]]
    )

    st.caption(
        "正式对照实验应使用相同词汇范围、"
        "题型难度和评价条件。"
        "当前累计正确率仅用于描述性比较，"
        "不能单独证明记忆机制提高了学习效率。"
    )


# ==========================================
# 20. 网页底部
# ==========================================

st.divider()

st.caption(
    "WordMemory v1.0 | "
    "AI 智能英语学习与记忆助手 | "
    "学习记录自动保存"
)
