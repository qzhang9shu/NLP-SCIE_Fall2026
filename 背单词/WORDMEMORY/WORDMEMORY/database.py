import sqlite3
from pathlib import Path
from contextlib import contextmanager
from datetime import date

# ==========================================
# 1. 数据库文件路径
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

DATA_DIR.mkdir(parents=True, exist_ok=True)

REAL_DB = DATA_DIR / "learning.db"
SIM_DB = DATA_DIR / "simulation.db"


def get_db_path(simulation_mode=False):
    """根据当前模式选择数据库。"""
    return SIM_DB if simulation_mode else REAL_DB


# ==========================================
# 2. 数据库连接与事务管理
# ==========================================

@contextmanager
def get_connection(simulation_mode=False):
    conn = sqlite3.connect(
        str(get_db_path(simulation_mode)),
        timeout=30
    )

    conn.row_factory = sqlite3.Row

    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA synchronous = FULL")

        yield conn

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================
# 3. 初始化数据库
# ==========================================

def init_database(simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        # 单词库
        conn.execute("""
            CREATE TABLE IF NOT EXISTS words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT NOT NULL UNIQUE,
                phonetic TEXT DEFAULT '',
                part_of_speech TEXT DEFAULT '',
                meaning TEXT NOT NULL,
                example TEXT DEFAULT '',
                translation TEXT DEFAULT '',
                category TEXT DEFAULT '基础词汇'
            )
        """)

        # 单词记忆表
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory (
                word_id INTEGER PRIMARY KEY,

                long_correct_count INTEGER DEFAULT 0,
                correct_count INTEGER DEFAULT 0,
                wrong_count INTEGER DEFAULT 0,
                uncertain_count INTEGER DEFAULT 0,

                daily_correct_streak INTEGER DEFAULT 0,
                consecutive_correct_days INTEGER DEFAULT 0,

                status TEXT DEFAULT 'new',

                first_study_date TEXT,
                last_review_date TEXT,
                next_review_date TEXT,

                daily_first_result TEXT,
                daily_first_date TEXT,
                last_success_day TEXT,

                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (word_id)
                    REFERENCES words(id)
                    ON DELETE CASCADE
            )
        """)

        # 兼容旧数据库：只新增字段，不删除历史
        columns = {r[1] for r in conn.execute("PRAGMA table_info(memory)")}
        if "question_type_index" not in columns:
            conn.execute("ALTER TABLE memory ADD COLUMN question_type_index INTEGER NOT NULL DEFAULT 0")
            conn.execute("UPDATE memory SET question_type_index=1 WHERE status='reinforcement'")

        # 历史答题记录
        conn.execute("""
            CREATE TABLE IF NOT EXISTS study_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                word_id INTEGER NOT NULL,
                study_date TEXT NOT NULL,

                question_type TEXT,
                user_answer TEXT,
                correct_answer TEXT,

                result TEXT NOT NULL,
                memory_mode INTEGER DEFAULT 1,

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (word_id)
                    REFERENCES words(id)
                    ON DELETE CASCADE
            )
        """)

        # 手动纠错记录
        conn.execute("""
            CREATE TABLE IF NOT EXISTS correction_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                word_id INTEGER NOT NULL,
                correction_date TEXT NOT NULL,

                old_status TEXT,
                new_status TEXT,
                reason TEXT,

                created_at TEXT DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (word_id)
                    REFERENCES words(id)
                    ON DELETE CASCADE
            )
        """)

        # 系统设置
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)

        # AI 生成内容缓存
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ai_cache (
                cache_key TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # 数据库索引
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_review_date
            ON memory(next_review_date)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_memory_status
            ON memory(status)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_history_date
            ON study_history(study_date)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_history_word
            ON study_history(word_id)
        """)

        # 默认系统设置
        default_settings = {
            "memory_mode": "1",
            "simulation_date": date.today().isoformat()
        }

        for key, value in default_settings.items():
            conn.execute("""
                INSERT OR IGNORE INTO settings (key, value)
                VALUES (?, ?)
            """, (key, value))


# ==========================================
# 4. 初始化真实与模拟数据库
# ==========================================

def init_all_databases():

    init_database(False)
    init_database(True)


# ==========================================
# 5. 系统设置读写
# ==========================================

def get_setting(key, default=None, simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        row = conn.execute("""
            SELECT value
            FROM settings
            WHERE key = ?
        """, (key,)).fetchone()

        return row["value"] if row else default


def set_setting(key, value, simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        conn.execute("""
            INSERT INTO settings (key, value)
            VALUES (?, ?)

            ON CONFLICT(key)
            DO UPDATE SET value = excluded.value
        """, (key, str(value)))


# ==========================================
# 6. 添加单词
# ==========================================

def add_word(
    word,
    meaning,
    phonetic="",
    part_of_speech="",
    example="",
    translation="",
    category="基础词汇",
    simulation_mode=False
):

    word = word.strip().lower()

    if not word or not meaning.strip():
        raise ValueError("单词和释义不能为空")

    with get_connection(simulation_mode) as conn:

        conn.execute("""
            INSERT OR IGNORE INTO words (
                word,
                phonetic,
                part_of_speech,
                meaning,
                example,
                translation,
                category
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            word,
            phonetic,
            part_of_speech,
            meaning,
            example,
            translation,
            category
        ))

        row = conn.execute("""
            SELECT id
            FROM words
            WHERE word = ?
        """, (word,)).fetchone()

        word_id = row["id"]

        conn.execute("""
            INSERT OR IGNORE INTO memory (word_id)
            VALUES (?)
        """, (word_id,))

        return word_id


# ==========================================
# 7. 查询单词与记忆
# ==========================================

def get_all_words(simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        rows = conn.execute("""
            SELECT
                w.*,
                m.long_correct_count,
                m.correct_count,
                m.wrong_count,
                m.uncertain_count,
                m.daily_correct_streak,
                m.consecutive_correct_days,
                m.status,
                m.first_study_date,
                m.last_review_date,
                m.next_review_date,
                m.daily_first_result,
                m.daily_first_date,
                m.last_success_day,
                m.question_type_index

            FROM words AS w

            LEFT JOIN memory AS m
                ON w.id = m.word_id

            ORDER BY w.id
        """).fetchall()

        return [dict(row) for row in rows]


def get_word_memory(word_id, simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        row = conn.execute("""
            SELECT *
            FROM memory
            WHERE word_id = ?
        """, (word_id,)).fetchone()

        return dict(row) if row else None


# ==========================================
# 8. 查询到期复习单词
# ==========================================

def get_due_words(current_date, simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        rows = conn.execute("""
            SELECT w.*, m.*

            FROM words AS w

            INNER JOIN memory AS m
                ON w.id = m.word_id

            WHERE m.status != 'new'

            AND m.next_review_date IS NOT NULL

            AND m.next_review_date <= ?

            ORDER BY
                CASE m.status
                    WHEN 'reinforcement' THEN 1
                    WHEN 'daily_review' THEN 2
                    WHEN 'mastered' THEN 3
                    ELSE 4
                END,

                m.next_review_date ASC,

                (m.wrong_count + m.uncertain_count) DESC
        """, (str(current_date),)).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# 9. 查询未学习单词
# ==========================================

def get_new_words(simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        rows = conn.execute("""
            SELECT w.*

            FROM words AS w

            INNER JOIN memory AS m
                ON w.id = m.word_id

            WHERE m.status = 'new'

            ORDER BY w.id
        """).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# 10. 查询历史学习记录
# ==========================================

def get_study_history(
    simulation_mode=False,
    memory_mode=None
):

    with get_connection(simulation_mode) as conn:

        sql = """
            SELECT h.*, w.word, w.meaning

            FROM study_history AS h

            INNER JOIN words AS w
                ON h.word_id = w.id
        """

        params = []

        if memory_mode is not None:
            sql += " WHERE h.memory_mode = ?"
            params.append(int(memory_mode))

        sql += " ORDER BY h.study_date DESC, h.id DESC"

        rows = conn.execute(sql, params).fetchall()

        return [dict(row) for row in rows]


# ==========================================
# 11. 学习统计
# ==========================================

def get_statistics(current_date, simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        row = conn.execute("""
            SELECT
                COUNT(*) AS total_words,

                COALESCE(SUM(
                    CASE WHEN status != 'new'
                    THEN 1 ELSE 0 END
                ), 0) AS studied_words,

                COALESCE(SUM(
                    CASE WHEN status = 'mastered'
                    THEN 1 ELSE 0 END
                ), 0) AS mastered_words,

                COALESCE(SUM(
                    CASE WHEN status IN (
                        'reinforcement',
                        'daily_review'
                    )
                    THEN 1 ELSE 0 END
                ), 0) AS weak_words,

                COALESCE(SUM(
                    CASE WHEN next_review_date <= ?
                    AND status != 'new'
                    THEN 1 ELSE 0 END
                ), 0) AS due_words,

                COALESCE(SUM(long_correct_count), 0)
                    AS long_correct_count,

                COALESCE(SUM(correct_count), 0)
                    AS correct_count,

                COALESCE(SUM(wrong_count), 0)
                    AS wrong_count,

                COALESCE(SUM(uncertain_count), 0)
                    AS uncertain_count

            FROM memory
        """, (str(current_date),)).fetchone()

        stats = dict(row)

        total_correct = (
            stats["long_correct_count"]
            + stats["correct_count"]
        )

        total_answers = (
            total_correct
            + stats["wrong_count"]
            + stats["uncertain_count"]
        )

        stats["accuracy"] = (
            round(total_correct / total_answers * 100, 2)
            if total_answers > 0 else 0
        )

        return stats


# ==========================================
# 12. AI 内容缓存
# ==========================================

def get_ai_cache(cache_key, simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        row = conn.execute("""
            SELECT content
            FROM ai_cache
            WHERE cache_key = ?
        """, (cache_key,)).fetchone()

        return row["content"] if row else None


def set_ai_cache(
    cache_key,
    content,
    simulation_mode=False
):

    with get_connection(simulation_mode) as conn:

        conn.execute("""
            INSERT INTO ai_cache (cache_key, content)
            VALUES (?, ?)

            ON CONFLICT(cache_key)
            DO UPDATE SET content = excluded.content
        """, (cache_key, content))


# ==========================================
# 13. 重置模拟实验
# ==========================================

def reset_simulation():

    with get_connection(True) as conn:

        # 清除模拟学习记录
        conn.execute("DELETE FROM study_history")
        conn.execute("DELETE FROM correction_history")
        conn.execute("DELETE FROM ai_cache")

        # 清除模拟记忆
        conn.execute("DELETE FROM memory")

        # 保留原有词库，恢复未学习状态
        conn.execute("""
            INSERT INTO memory (word_id)
            SELECT id FROM words
        """)

        # 恢复模拟日期
        conn.execute("""
            INSERT INTO settings (key, value)
            VALUES ('simulation_date', ?)

            ON CONFLICT(key)
            DO UPDATE SET value = excluded.value
        """, (date.today().isoformat(),))


# ==========================================
# 14. 独立运行时初始化数据库
# ==========================================

if __name__ == "__main__":

    init_all_databases()

    print("数据库初始化成功！")
    print(f"真实学习数据库：{REAL_DB}")
    print(f"模拟实验数据库：{SIM_DB}")