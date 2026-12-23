import streamlit as st
import streamlit.components.v1 as components
import sqlite3
import json
import random
import importlib
from datetime import datetime, timedelta
from openai import OpenAI

#====== 配置区 ======
API_KEY = "input_your_key"
BASE_URL = "https://api.deepseek.com"
MODEL_NAME = "deepseek-flash"

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
DB_PATH = "memory.db"

WORD_BANK_MODULES = {
    "cet4": "word.cet4",
    "cet6": "word.cet6",
    "kaoyan": "word.kaoyan",
}
BANK_LABELS = {
    "cet4": "四级词汇",
    "cet6": "六级词汇",
    "kaoyan": "考研词汇",
}
BANK_OPTIONS = list(WORD_BANK_MODULES.keys())
BANK_LABEL_LIST = [BANK_LABELS[k] for k in BANK_OPTIONS]


def load_word_bank(bank_name: str):
    module_name = WORD_BANK_MODULES[bank_name]
    module = importlib.import_module(module_name)
    return module.WORD_BANK


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


#====== 数据库层 ======
def init_db(bank_name: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS memory (
            bank TEXT NOT NULL,
            word TEXT NOT NULL,
            meaning TEXT,
            error_count INTEGER DEFAULT 0,
            success_count INTEGER DEFAULT 0,
            weight INTEGER DEFAULT 1,
            last_review TEXT,
            next_review TEXT,
            PRIMARY KEY (bank, word)
        )
    """)
    c.execute("PRAGMA table_info(memory)")
    cols = [r[1] for r in c.fetchall()]
    if "next_review" not in cols:
        c.execute("ALTER TABLE memory ADD COLUMN next_review TEXT")

    c.execute("UPDATE memory SET next_review = ? WHERE next_review IS NULL", (now_str(),))

    c.execute("SELECT COUNT(*) FROM memory WHERE bank = ?", (bank_name,))
    if c.fetchone()[0] == 0:
        words = load_word_bank(bank_name)
        t = now_str()
        for w in words:
            c.execute(
                "INSERT INTO memory (bank, word, meaning, weight, next_review) VALUES (?, ?, ?, ?, ?)",
                (bank_name, w["word"], w["meaning"], 1, t)
            )
    conn.commit()
    conn.close()


def update_memory(bank_name: str, word: str, is_correct: bool):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    now_dt = datetime.now()
    now = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    if is_correct:
        c.execute("SELECT success_count FROM memory WHERE bank = ? AND word = ?", (bank_name, word))
        row = c.fetchone()
        succ = row[0] if row else 0
        intervals = [1, 3, 7, 15, 30, 60]
        days = intervals[min(succ, len(intervals) - 1)]
        next_dt = now_dt + timedelta(days=days)
        c.execute("""
            UPDATE memory
            SET success_count = success_count + 1,
                weight = MAX(weight - 1, 0),
                last_review = ?,
                next_review = ?
            WHERE bank = ? AND word = ?
        """, (now, next_dt.strftime("%Y-%m-%d %H:%M:%S"), bank_name, word))
    else:
        next_dt = now_dt + timedelta(minutes=10)
        c.execute("""
            UPDATE memory
            SET error_count = error_count + 1,
                weight = MIN(weight + 2, 10),
                last_review = ?,
                next_review = ?
            WHERE bank = ? AND word = ?
        """, (now, next_dt.strftime("%Y-%m-%d %H:%M:%S"), bank_name, word))
    conn.commit()
    conn.close()


def get_weak_words(bank_name: str, n=3, exclude_word=None, filter_mode="all"):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    now = now_str()
    exclude_clause = "AND word != ?" if exclude_word else ""
    exclude_params = [exclude_word] if exclude_word else []

    rows = []

    if filter_mode == "due":
        c.execute(f"""
            SELECT word, meaning, error_count, success_count, weight
            FROM memory
            WHERE bank = ? AND (next_review IS NULL OR next_review <= ?) {exclude_clause}
            ORDER BY weight DESC, error_count DESC, success_count ASC, RANDOM()
            LIMIT ?
        """, [bank_name, now] + exclude_params + [n])
        rows = c.fetchall()
    elif filter_mode == "wrong":
        c.execute(f"""
            SELECT word, meaning, error_count, success_count, weight
            FROM memory
            WHERE bank = ? AND error_count > 0 {exclude_clause}
            ORDER BY error_count DESC, weight DESC, success_count ASC, RANDOM()
            LIMIT ?
        """, [bank_name] + exclude_params + [n])
        rows = c.fetchall()
    else:
        c.execute(f"""
            SELECT word, meaning, error_count, success_count, weight
            FROM memory
            WHERE bank = ? AND (next_review IS NULL OR next_review <= ?) {exclude_clause}
            ORDER BY weight DESC, error_count DESC, success_count ASC, RANDOM()
            LIMIT ?
        """, [bank_name, now] + exclude_params + [n])
        rows = list(c.fetchall())

        if len(rows) < n:
            seen = {r[0] for r in rows}
            c.execute(f"""
                SELECT word, meaning, error_count, success_count, weight
                FROM memory
                WHERE bank = ? {exclude_clause}
                ORDER BY (next_review IS NULL), next_review ASC,
                         weight DESC, error_count DESC, success_count ASC, RANDOM()
                LIMIT ?
            """, [bank_name] + exclude_params + [n + len(seen) + 5])
            for r in c.fetchall():
                if r[0] in seen:
                    continue
                rows.append(r)
                seen.add(r[0])
                if len(rows) >= n:
                    break

        if len(rows) < n:
            c.execute("""
                SELECT word, meaning, error_count, success_count, weight
                FROM memory
                WHERE bank = ?
                ORDER BY RANDOM()
                LIMIT ?
            """, (bank_name, n))
            seen = {r[0] for r in rows}
            for r in c.fetchall():
                if r[0] in seen:
                    continue
                rows.append(r)
                seen.add(r[0])
                if len(rows) >= n:
                    break

    conn.close()
    return rows[:n]


def get_random_word(bank_name: str, exclude_word=None):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    if exclude_word:
        c.execute("""
            SELECT word, meaning FROM memory
            WHERE bank = ? AND word != ?
            ORDER BY RANDOM() LIMIT 1
        """, (bank_name, exclude_word))
    else:
        c.execute("""
            SELECT word, meaning FROM memory
            WHERE bank = ?
            ORDER BY RANDOM() LIMIT 1
        """, (bank_name,))
    row = c.fetchone()
    conn.close()
    return row


def get_all_memory(bank_name: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT word, meaning, error_count, success_count, weight
        FROM memory
        WHERE bank = ?
        ORDER BY weight DESC, error_count DESC, success_count ASC
    """, (bank_name,))
    rows = c.fetchall()
    conn.close()
    return rows


def count_due(bank_name: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT COUNT(*) FROM memory
        WHERE bank = ? AND (next_review IS NULL OR next_review <= ?)
    """, (bank_name, now_str()))
    n = c.fetchone()[0]
    conn.close()
    return n


def count_wrong(bank_name: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT COUNT(*) FROM memory
        WHERE bank = ? AND error_count > 0
    """, (bank_name,))
    n = c.fetchone()[0]
    conn.close()
    return n


def get_accuracy():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT COALESCE(SUM(success_count), 0), COALESCE(SUM(error_count), 0)
        FROM memory
    """)
    total_success, total_error = c.fetchone()
    conn.close()
    total = total_success + total_error
    if total == 0:
        return None, 0
    return total_success / total * 100.0, total


def reset_memory(bank_name: str):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("DELETE FROM memory WHERE bank = ?", (bank_name,))
    t = now_str()
    for w in load_word_bank(bank_name):
        c.execute(
            "INSERT INTO memory (bank, word, meaning, weight, next_review) VALUES (?, ?, ?, ?, ?)",
            (bank_name, w["word"], w["meaning"], 1, t)
        )
    conn.commit()
    conn.close()


def reset_all_stats():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    t = now_str()
    c.execute("UPDATE memory SET success_count = 0, error_count = 0, weight = 1, last_review = NULL, next_review = ?", (t,))
    conn.commit()
    conn.close()


#====== 选择题选项生成 ======
def build_choice_options(bank_name: str, correct_word: str, n_total=4):
    options = [correct_word]
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT word FROM memory
        WHERE bank = ? AND word != ?
        ORDER BY RANDOM() LIMIT ?
    """, (bank_name, correct_word, n_total - 1))
    distractors = [r[0] for r in c.fetchall()]
    conn.close()

    if len(distractors) < n_total - 1:
        bank_words = [w["word"] for w in load_word_bank(bank_name) if w["word"] != correct_word]
        random.shuffle(bank_words)
        for w in bank_words:
            if w not in distractors and w != correct_word:
                distractors.append(w)
            if len(distractors) >= n_total - 1:
                break

    options.extend(distractors[:n_total - 1])
    random.shuffle(options)
    return options


def build_choice_options_en2zh(bank_name: str, correct_word: str, correct_meaning: str, n_total=4):
    options = [correct_meaning]
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        SELECT meaning FROM memory
        WHERE bank = ? AND word != ? AND meaning IS NOT NULL AND meaning != ''
        ORDER BY RANDOM() LIMIT ?
    """, (bank_name, correct_word, n_total - 1))
    distractors = [r[0] for r in c.fetchall() if r[0] != correct_meaning]
    conn.close()

    if len(distractors) < n_total - 1:
        bank_meanings = [
            w["meaning"] for w in load_word_bank(bank_name)
            if w["word"] != correct_word and w.get("meaning") and w["meaning"] != correct_meaning
        ]
        random.shuffle(bank_meanings)
        for m in bank_meanings:
            if m not in distractors and m != correct_meaning:
                distractors.append(m)
            if len(distractors) >= n_total - 1:
                break

    options.extend(distractors[:n_total - 1])
    random.shuffle(options)
    return options


def judge_choice(selected_word: str, correct_word: str):
    if selected_word.strip().lower() == correct_word.strip().lower():
        return True, f"回答正确！**{correct_word}**"
    else:
        return False, f"选择错误，正确答案是：**{correct_word}**"


def judge_choice_en2zh(selected_meaning: str, correct_meaning: str, correct_word: str):
    if selected_meaning.strip().lower() == correct_meaning.strip().lower():
        return True, f"回答正确！**{correct_word}** 释义：**{correct_meaning}**"
    else:
        return False, f"选择错误，正确答案是：**{correct_word}**（释义：**{correct_meaning}**）"


#====== LLM调用层 ======
def call_llm(system_prompt, user_prompt):
    try:
        resp = client.chat.completions.create(
            model=MODEL_NAME,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
        )
        return resp.choices[0].message.content
    except Exception as e:
        return f"调用失败：{e}"


def build_prompt(target_meaning, memory_info, use_memory):
    if use_memory and memory_info:
        error_cnt = memory_info[2]
        memory_desc = (
            f"该词历史错误{error_cnt}次，属于薄弱词。"
            "此信息仅供你内部参考，绝对不要在出题时提及‘薄弱词’、‘重点’、‘认真作答’等字样。"
        )
    else:
        memory_desc = "无历史记忆，请随机提问。"

    system_prompt = (
        "你是一个英语背单词助手。用户需要根据中文释义默写英文单词。"
        "请只给出中文释义，绝对不要在问题中透露英文单词的拼写或任何字母提示。"
        "每次只出一道题，等待用户回答后，再判断对错并给出反馈。"
        "如果用户答对，请给简短鼓励；如果答错，请指出正确拼写并简要解释记忆方法。"
        "请保持回复简洁（不超过80字）。"
        "出题时只输出中文释义和必要的作答提示，不要额外评价该词的难易或记忆状态。"
        f"【内部参考，禁止对用户说出】{memory_desc}"
    )
    user_prompt = f"请出一道默写题，只给出中文释义：{target_meaning}。不要透露英文单词。"
    return system_prompt, user_prompt


def judge_answer(word, user_input):
    system_prompt = (
        "你是一个英语单词批改器。用户会给你正确的英文单词，以及用户的输入。"
        "请判断用户的输入是否与正确单词完全一致（忽略大小写和首尾空格）。"
        "只返回 JSON，格式为：{\"is_correct\": true/false, \"feedback\": \"简短中文反馈\"}"
        "如果 is_correct 为 false，feedback 中必须包含正确拼写，例如：'拼写错误，正确答案是：accommodation'。"
    )
    user_prompt = f"正确单词：{word}\n用户输入：{user_input}"
    text = call_llm(system_prompt, user_prompt)
    try:
        text = text.strip().strip("```json").strip("```").strip()
        data = json.loads(text)
        is_correct = data.get("is_correct", False)
        feedback = data.get("feedback", "无法判断")
        if not is_correct and word.lower() not in feedback.lower():
            feedback = f"{feedback}。正确答案是：**{word}**"
        return is_correct, feedback
    except Exception:
        correct = word.strip().lower() == user_input.strip().lower()
        if correct:
            return True, "回答正确"
        else:
            return False, f"错误，正确答案是：**{word}**"


#====== 选择题 v2 组件注册 ======
choice_component = st.components.v2.component(
    name="choice_buttons_v2",
    html="""
    <div id="grid" style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:8px;"></div>
    """,
    css="""
    .opt {
        padding:10px 12px; border-radius:10px; border:2px solid #888;
        background:#fff; color:#222; font-weight:500; text-align:center;
        cursor:pointer; user-select:none;
    }
    .opt:hover { background:#f5f5f5; }
    """,
    js="""
    export default function(component) {
        const { data, parentElement, setTriggerValue } = component;
        const grid = parentElement.querySelector('#grid');
        grid.innerHTML = '';
        (data.options || []).forEach(function(opt) {
            const d = document.createElement('div');
            d.className = 'opt';
            d.textContent = opt;
            d.onclick = function() {
                setTriggerValue('selected', opt);
            };
            grid.appendChild(d);
        });
    }
    """,
)


#====== Streamlit前端配置 ======
st.set_page_config(
    page_title="背单词记忆助手",
    page_icon="🧠",
    layout="wide",
    menu_items={"Get Help": None, "Report a bug": None, "About": None}
)

hide_menu_style = """
<style>
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}
.block-container {padding-bottom: 12rem;}

.stAppDeployButton,
.stDeployButton {
    display: none !important;
}

html, body, section.main, .main { scroll-behavior: auto !important; }

div[data-testid="stChatInput"] textarea::placeholder,
div[data-testid="stChatInput"] input::placeholder {
    user-select: none;
    -webkit-user-select: none;
    pointer-events: none;
}

div[data-testid="stChatInput"] {
    z-index: 9999 !important;
    background-color: #ffffff !important;
    border-top: 1px solid #ddd;
}

.bottom-spacer {
    height: 200px;
}

div[data-testid="stTextInput"] [data-testid="InputInstructions"],
div[data-testid="stTextInput"] small {
    display: none !important;
    visibility: hidden !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
}

section[data-testid="stSidebar"] div[data-testid="stExpander"] details {
    border-width: 2px !important;
    border-color: #888 !important;
    border-style: solid !important;
    border-radius: 12px !important;
}

section[data-testid="stSidebar"] div.stButton > button {
    border-width: 2px !important;
    border-color: #888 !important;
    border-style: solid !important;
    border-radius: 10px !important;
}

section[data-testid="stSidebar"] div[data-testid="stTextInput"] > div,
section[data-testid="stSidebar"] div[data-testid="stTextInput"] div[data-baseweb="input"] {
    border-width: 2px !important;
    border-color: #888 !important;
    border-radius: 10px !important;
}

section[data-testid="stSidebar"] div[data-testid="stToggle"] [data-baseweb="checkbox"] div:first-child {
    border-width: 2px !important;
    border-color: #888 !important;
}

section[data-testid="stSidebar"] {
    border-right: 2px solid #ddd !important;
}

section[data-testid="stSidebar"] > div > div {
    gap: 0.5rem !important;
}

section[data-testid="stSidebar"] hr {
    margin-top: 0.4rem !important;
    margin-bottom: 0.4rem !important;
}

section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    gap: 0.5rem !important;
}

section[data-testid="stSidebar"] [data-testid="stVerticalBlockBorderWrapper"] {
    margin-bottom: 0.4rem !important;
}

.word-list-scroll {
    max-height: 220px;
    overflow-y: auto;
    padding-right: 6px;
}

.word-list-scroll::-webkit-scrollbar {
    width: 6px;
}
.word-list-scroll::-webkit-scrollbar-thumb {
    background: #bbb;
    border-radius: 3px;
}
.word-list-scroll::-webkit-scrollbar-track {
    background: transparent;
}
</style>
"""
st.markdown(hide_menu_style, unsafe_allow_html=True)

# 初始化 session_state
if "messages" not in st.session_state: st.session_state.messages = []
if "current_word" not in st.session_state: st.session_state.current_word = None
if "current_meaning" not in st.session_state: st.session_state.current_meaning = None
if "current_question_text" not in st.session_state: st.session_state.current_question_text = None
if "use_memory" not in st.session_state: st.session_state.use_memory = True
if "awaiting_answer" not in st.session_state: st.session_state.awaiting_answer = False
if "last_asked_word" not in st.session_state: st.session_state.last_asked_word = None
if "show_history" not in st.session_state: st.session_state.show_history = False
if "last_feedback" not in st.session_state: st.session_state.last_feedback = None
if "last_user_input" not in st.session_state: st.session_state.last_user_input = None
if "scroll_trigger" not in st.session_state: st.session_state.scroll_trigger = False
if "prev_show_history" not in st.session_state: st.session_state.prev_show_history = False
if "current_bank" not in st.session_state: st.session_state.current_bank = "cet4"
if "base_mode" not in st.session_state: st.session_state.base_mode = "spell"
if "choice_type" not in st.session_state: st.session_state.choice_type = "zh2en"
if "study_filter" not in st.session_state: st.session_state.study_filter = "all"
if "review_count" not in st.session_state: st.session_state.review_count = 10
if "review_done" not in st.session_state: st.session_state.review_done = 0
if "review_finished_msg" not in st.session_state: st.session_state.review_finished_msg = None
if "current_options" not in st.session_state: st.session_state.current_options = []
if "current_answer" not in st.session_state: st.session_state.current_answer = None
if "choice_answered" not in st.session_state: st.session_state.choice_answered = False
if "choice_selected" not in st.session_state: st.session_state.choice_selected = None
if "streak" not in st.session_state: st.session_state.streak = 0

init_db(st.session_state.current_bank)

MODE_SPELL = "单词拼写"
MODE_ZH2EN = "中文选英文（四选一）"
MODE_EN2ZH = "英文选中文（四选一）"
MODE_DUE = "每日复习"
MODE_WRONG = "错题练习"
MODE_OPTIONS = [MODE_SPELL, MODE_ZH2EN, MODE_EN2ZH, MODE_DUE, MODE_WRONG]


def current_mode_display():
    if st.session_state.study_filter == "due":
        return MODE_DUE
    if st.session_state.study_filter == "wrong":
        return MODE_WRONG
    if st.session_state.base_mode == "spell":
        return MODE_SPELL
    return MODE_ZH2EN if st.session_state.choice_type == "zh2en" else MODE_EN2ZH


def clear_current_question():
    st.session_state.current_word = None
    st.session_state.current_meaning = None
    st.session_state.current_question_text = None
    st.session_state.current_options = []
    st.session_state.current_answer = None
    st.session_state.awaiting_answer = False
    st.session_state.last_asked_word = None
    st.session_state.last_feedback = None
    st.session_state.last_user_input = None
    st.session_state.choice_answered = False
    st.session_state.choice_selected = None


#====== 侧边栏 ======
with st.sidebar:
    st.markdown(
        f"""
        <div style="
            padding:12px 14px;
            margin-bottom:14px;
            border-radius:12px;
            background:#fff7e6;
            border:2px solid #f0b429;
            text-align:center;
            font-size:18px;
            font-weight:700;
            color:#8a5a00;
            min-height:64px;
            display:flex;
            flex-direction:column;
            justify-content:center;
        ">
            🔥 连对 {st.session_state.streak} 次
        </div>
        """,
        unsafe_allow_html=True
    )

    acc, total_ans = get_accuracy()
    acc_text = f"{acc:.1f}%" if acc is not None else "—"
    st.markdown(
        f"""
        <div style="
            padding:12px 14px;
            margin-bottom:14px;
            border-radius:12px;
            background:#eef7ee;
            border:2px solid #4caf50;
            text-align:center;
            font-size:18px;
            font-weight:700;
            color:#1b5e20;
            min-height:64px;
            display:flex;
            flex-direction:column;
            justify-content:center;
        ">
            🎯 整体正确率 {acc_text}
            <div style="font-size:12px;font-weight:400;color:#4c7a4c;">
                累计作答 {total_ans} 次
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.title("记忆看板")

    bank_display = st.selectbox(
        "选择词库",
        options=BANK_LABEL_LIST,
        index=BANK_OPTIONS.index(st.session_state.current_bank),
        key="bank_selector"
    )
    bank_key = BANK_OPTIONS[BANK_LABEL_LIST.index(bank_display)]
    if bank_key != st.session_state.current_bank:
        st.session_state.current_bank = bank_key
        init_db(bank_key)
        st.session_state.messages = []
        clear_current_question()
        st.rerun()

    cur_display = current_mode_display()
    mode_display = st.selectbox(
        "出题模式",
        options=MODE_OPTIONS,
        index=MODE_OPTIONS.index(cur_display),
        key="mode_selector"
    )

    need_rerun = False
    if mode_display == MODE_SPELL:
        if st.session_state.base_mode != "spell" or st.session_state.study_filter != "all":
            st.session_state.base_mode = "spell"
            st.session_state.study_filter = "all"
            clear_current_question()
            need_rerun = True
    elif mode_display == MODE_ZH2EN:
        if st.session_state.base_mode != "choice" or st.session_state.choice_type != "zh2en" or st.session_state.study_filter != "all":
            st.session_state.base_mode = "choice"
            st.session_state.choice_type = "zh2en"
            st.session_state.study_filter = "all"
            clear_current_question()
            need_rerun = True
    elif mode_display == MODE_EN2ZH:
        if st.session_state.base_mode != "choice" or st.session_state.choice_type != "en2zh" or st.session_state.study_filter != "all":
            st.session_state.base_mode = "choice"
            st.session_state.choice_type = "en2zh"
            st.session_state.study_filter = "all"
            clear_current_question()
            need_rerun = True
    elif mode_display == MODE_DUE:
        if st.session_state.study_filter != "due":
            due_n = count_due(st.session_state.current_bank)
            if due_n == 0:
                st.warning("当前没有到期的复习词，已切回单词拼写模式。")
                st.session_state.study_filter = "all"
                st.session_state.base_mode = "spell"
                clear_current_question()
                need_rerun = True
            else:
                st.session_state.study_filter = "due"
                st.session_state.base_mode = "spell"
                st.session_state.review_done = 0
                st.session_state.review_finished_msg = None
                clear_current_question()
                need_rerun = True
    elif mode_display == MODE_WRONG:
        if st.session_state.study_filter != "wrong":
            wrong_n = count_wrong(st.session_state.current_bank)
            if wrong_n == 0:
                st.warning("当前没有错题，已切回单词拼写模式。")
                st.session_state.study_filter = "all"
                st.session_state.base_mode = "spell"
                clear_current_question()
                need_rerun = True
            else:
                st.session_state.study_filter = "wrong"
                st.session_state.base_mode = "spell"
                clear_current_question()
                need_rerun = True

    if need_rerun:
        st.rerun()

    if st.session_state.study_filter == "due":
        st.number_input(
            "本轮复习数量",
            min_value=1, max_value=500, step=1,
            key="review_count"
        )
        if st.session_state.review_done >= st.session_state.review_count:
            st.success(f"✅ 本轮复习已完成（{st.session_state.review_count} 词）")
        else:
            st.caption(f"本轮进度：{st.session_state.review_done} / {st.session_state.review_count}")

    st.toggle("开启记忆功能", key="use_memory")

    st.toggle("显示历史聊天记录", key="show_history")
    if st.session_state.prev_show_history != st.session_state.show_history:
        st.session_state.scroll_trigger = True
        st.session_state.prev_show_history = st.session_state.show_history

    st.divider()
    due_n = count_due(st.session_state.current_bank)
    wrong_n = count_wrong(st.session_state.current_bank)
    st.markdown(
        f"""
        <div style="
            padding:10px 12px;
            margin-bottom:10px;
            border-radius:10px;
            background:#f0f6ff;
            border:2px solid #3b82f6;
            font-size:14px;
            color:#1e3a5f;
            text-align:center;
        ">
            📅 今日待复习 <b>{due_n}</b> 词 ｜ 📕 错题 <b>{wrong_n}</b> 词
        </div>
        """,
        unsafe_allow_html=True
    )

    st.divider()
    with st.expander("词汇掌握情况", expanded=False):
        search_keyword = st.text_input(
            "检索单词（中英文均可）",
            placeholder="如：apple 或 苹果",
            key="search_keyword"
        )
        rows = get_all_memory(st.session_state.current_bank)
        if search_keyword.strip():
            kw = search_keyword.strip().lower()
            filtered_rows = [r for r in rows if kw in r[0].lower() or kw in r[1].lower()]
        else:
            filtered_rows = rows

        if not filtered_rows:
            st.caption("没有匹配的词汇")
        else:
            html_items = "".join(
                f'<div style="margin:4px 0;"><b>{word}</b> ({meaning}) — 错{err} 对{succ}</div>'
                for word, meaning, err, succ, w in filtered_rows
            )
            st.markdown(
                f'<div class="word-list-scroll">{html_items}</div>',
                unsafe_allow_html=True
            )

    st.divider()
    st.caption(f"🗂️ 当前词库共 {len(get_all_memory(st.session_state.current_bank))} 个词汇")
    if st.button("🔄 重置词库记忆数据", use_container_width=True):
        reset_memory(st.session_state.current_bank)
        reset_all_stats()
        st.session_state.streak = 0
        st.session_state.messages = []
        st.session_state.study_filter = "all"
        st.session_state.base_mode = "spell"
        st.session_state.review_done = 0
        st.session_state.review_finished_msg = None
        clear_current_question()
        st.rerun()

#主聊天区基础配置
if st.session_state.study_filter == "due":
    mode_label = "到期复习"
elif st.session_state.study_filter == "wrong":
    mode_label = "错题练习"
elif st.session_state.base_mode == "spell":
    mode_label = "单词拼写"
else:
    mode_label = "中文选英文（四选一）" if st.session_state.choice_type == "zh2en" else "英文选中文（四选一）"

st.title("背单词 / 复习打卡助手")
st.caption(
    f"当前词库：{BANK_LABELS[st.session_state.current_bank]} ｜ "
    f"当前模式：{mode_label} ｜ "
    + ("支持跨会话记忆：优先复习薄弱词" if st.session_state.use_memory else "当前处于：无记忆模式（随机出题）")
)


def issue_new_question():
    bank = st.session_state.current_bank
    exclude = st.session_state.last_asked_word
    fm = st.session_state.study_filter

    word = meaning = None
    memory_info = None

    if fm == "due":
        if st.session_state.review_done >= st.session_state.review_count:
            # 达到自定义数量：切回单词拼写模式并记录提示
            st.session_state.review_finished_msg = (
                f"✅ 本轮复习已完成（{st.session_state.review_count} 词），已切回单词拼写模式。"
            )
            st.session_state.study_filter = "all"
            st.session_state.base_mode = "spell"
            fm = "all"
        else:
            weak = get_weak_words(bank, 1, exclude_word=exclude, filter_mode="due")
            if weak:
                word, meaning, err, succ, weight = weak[0]
                memory_info = weak[0]
            else:
                st.session_state.review_finished_msg = (
                    f"✅ 今日到期词已复习完（已复习 {st.session_state.review_done} 词），已切回单词拼写模式。"
                )
                st.session_state.study_filter = "all"
                st.session_state.base_mode = "spell"
                fm = "all"

    if fm == "wrong" and word is None:
        weak = get_weak_words(bank, 1, exclude_word=exclude, filter_mode="wrong")
        if weak:
            word, meaning, err, succ, weight = weak[0]
            memory_info = weak[0]
        else:
            st.session_state.study_filter = "all"
            st.session_state.base_mode = "spell"
            fm = "all"

    if word is None:
        if st.session_state.use_memory:
            weak = get_weak_words(bank, 1, exclude_word=exclude, filter_mode="all")
            if weak:
                word, meaning, err, succ, weight = weak[0]
                memory_info = weak[0]
            else:
                row = get_random_word(bank, exclude_word=exclude)
                if not row: row = get_random_word(bank)
                word, meaning = row
        else:
            row = get_random_word(bank, exclude_word=exclude)
            if not row: row = get_random_word(bank)
            word, meaning = row

    st.session_state.current_word = word
    st.session_state.current_meaning = meaning
    st.session_state.last_asked_word = word
    st.session_state.awaiting_answer = True
    st.session_state.last_feedback = None
    st.session_state.last_user_input = None
    st.session_state.current_answer = word
    st.session_state.choice_answered = False
    st.session_state.choice_selected = None

    for m in st.session_state.messages:
        m.pop("is_current", None)

    if st.session_state.base_mode == "spell":
        st.session_state.current_options = []
        sys_p, usr_p = build_prompt(meaning, memory_info, st.session_state.use_memory)
        reply = call_llm(sys_p, usr_p)
        st.session_state.current_question_text = reply
        st.session_state.messages.append({
            "role": "assistant",
            "content": reply,
            "type": "question",
            "mode": "spell",
            "is_current": True
        })
    elif st.session_state.choice_type == "zh2en":
        options = build_choice_options(bank, word, 4)
        st.session_state.current_options = options
        question_text = f"请选择「**{meaning}**」对应的英文单词："
        st.session_state.current_question_text = question_text
        st.session_state.messages.append({
            "role": "assistant",
            "content": question_text,
            "type": "question",
            "mode": "choice",
            "options": options,
            "is_current": True
        })
    else:
        options = build_choice_options_en2zh(bank, word, meaning, 4)
        st.session_state.current_options = options
        question_text = f"请选择英文单词「**{word}**」对应的中文释义："
        st.session_state.current_question_text = question_text
        st.session_state.messages.append({
            "role": "assistant",
            "content": question_text,
            "type": "question",
            "mode": "choice",
            "options": options,
            "is_current": True
        })


@st.fragment
def chat_interface():
    # 复习完成提示
    if st.session_state.review_finished_msg:
        st.success(st.session_state.review_finished_msg)
        st.session_state.review_finished_msg = None

    if not st.session_state.awaiting_answer and not st.session_state.last_feedback and not st.session_state.current_question_text:
        with st.spinner("AI 正在出题..." if st.session_state.base_mode == "spell" else "正在出题..."):
            issue_new_question()

    if st.session_state.show_history:
        msgs = st.session_state.messages
        first_round = True
        for msg in msgs:
            if st.session_state.awaiting_answer and msg.get("is_current"):
                continue
            if msg.get("type") == "question":
                if not first_round: st.markdown("---")
                first_round = False
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if msg.get("type") == "question" and msg.get("options"):
                    st.caption("选项：" + " / ".join(msg["options"]))

    if st.session_state.current_question_text and st.session_state.awaiting_answer:
        with st.chat_message("assistant"):
            st.markdown(st.session_state.current_question_text)

            if (
                st.session_state.base_mode == "choice"
                and st.session_state.current_options
                and st.session_state.awaiting_answer
            ):
                options = st.session_state.current_options

                result = choice_component(
                    data={"options": options},
                    on_selected_change=lambda: None,
                    key=f"choice_{st.session_state.choice_type}_{st.session_state.current_word}_{st.session_state.current_question_text}",
                )

                if result and result.selected and st.session_state.awaiting_answer:
                    selected = result.selected
                    word = st.session_state.current_word
                    meaning = st.session_state.current_meaning
                    if st.session_state.choice_type == "zh2en":
                        is_correct, feedback = judge_choice(selected, word)
                    else:
                        is_correct, feedback = judge_choice_en2zh(selected, meaning, word)
                    if st.session_state.use_memory:
                        update_memory(st.session_state.current_bank, word, is_correct)
                    if is_correct:
                        st.session_state.streak += 1
                    else:
                        st.session_state.streak = 0
                    if st.session_state.study_filter == "due":
                        st.session_state.review_done += 1
                    st.session_state.messages.append({"role": "user", "content": selected, "mode": "choice"})
                    st.session_state.messages.append({"role": "assistant", "content": feedback, "mode": "choice"})
                    st.session_state.last_user_input = selected
                    st.session_state.last_feedback = feedback
                    st.session_state.choice_answered = True
                    st.session_state.choice_selected = selected
                    st.session_state.awaiting_answer = False
                    st.session_state.scroll_trigger = True
                    st.rerun()

    if not st.session_state.show_history and st.session_state.last_feedback:
        if st.session_state.current_question_text:
            with st.chat_message("assistant"):
                st.markdown(st.session_state.current_question_text)
                if st.session_state.base_mode == "choice" and st.session_state.current_options:
                    st.caption("选项：" + " / ".join(st.session_state.current_options))
        if st.session_state.last_user_input:
            with st.chat_message("user"):
                st.markdown(st.session_state.last_user_input)
        with st.chat_message("assistant"):
            st.markdown(st.session_state.last_feedback)

    show_next_btn = False
    if st.session_state.base_mode == "spell" and st.session_state.last_feedback:
        show_next_btn = True
    if st.session_state.base_mode == "choice" and st.session_state.choice_answered:
        show_next_btn = True

    if show_next_btn:
        _, col_btn = st.columns([8, 2])
        with col_btn:
            if st.button("下一题", key=f"next_question_{st.session_state.base_mode}_{st.session_state.choice_type}", use_container_width=True):
                st.session_state.last_feedback = None
                st.session_state.last_user_input = None
                st.session_state.current_question_text = None
                st.session_state.current_options = []
                st.session_state.current_answer = None
                st.session_state.choice_answered = False
                st.session_state.choice_selected = None
                with st.spinner("AI 正在出题..." if st.session_state.base_mode == "spell" else "正在出题..."):
                    issue_new_question()
                st.session_state.scroll_trigger = True
                st.rerun(scope="fragment")

    if st.session_state.base_mode == "spell" and st.session_state.awaiting_answer:
        user_input = st.chat_input("请输入你的答案（英文拼写）...")
        if user_input:
            st.session_state.messages.append({"role": "user", "content": user_input, "mode": "spell"})
            word = st.session_state.current_word
            is_correct, feedback = judge_answer(word, user_input)

            if st.session_state.use_memory:
                update_memory(st.session_state.current_bank, word, is_correct)

            if is_correct:
                st.session_state.streak += 1
            else:
                st.session_state.streak = 0
            if st.session_state.study_filter == "due":
                st.session_state.review_done += 1

            st.session_state.messages.append({"role": "assistant", "content": feedback, "mode": "spell"})
            st.session_state.last_feedback = feedback
            st.session_state.last_user_input = user_input
            st.session_state.awaiting_answer = False
            st.session_state.scroll_trigger = True
            st.rerun()

    st.markdown('<div class="bottom-spacer"></div>', unsafe_allow_html=True)

    if st.session_state.scroll_trigger:
        st.session_state.scroll_trigger = False
        components.html(
            """
            <script>
            (function () {
                function scrollToSpacer() {
                    try {
                        var doc = window.parent.document;
                        var spacer = doc.querySelector('.bottom-spacer');
                        if (spacer) {
                            spacer.scrollIntoView({behavior: 'auto', block: 'end'});
                            return;
                        }
                        var scroller = doc.scrollingElement || doc.documentElement || doc.body;
                        if (scroller) scroller.scrollTop = scroller.scrollHeight;
                        var main = doc.querySelector('section.main') || doc.querySelector('.main');
                        if (main) main.scrollTop = main.scrollHeight;
                    } catch (e) {}
                }
                [50, 200, 400, 800].forEach(function (t) {
                    setTimeout(scrollToSpacer, t);
                });
            })();
            </script>
            """,
            height=1, width=0
        )

chat_interface()