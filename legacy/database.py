
import sqlite3
from datetime import date

from memory import calculate_next_review, get_review_priority


DB_NAME = "words.db"


# 连接数据库
def connect_database():
    return sqlite3.connect(DB_NAME)


# 初始化数据库
def init_database():
    conn = connect_database()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word TEXT NOT NULL UNIQUE,
            meaning TEXT NOT NULL,
            example TEXT,
            correct_count INTEGER DEFAULT 0,
            wrong_count INTEGER DEFAULT 0,
            review_count INTEGER DEFAULT 0,
            last_review TEXT,
            next_review TEXT,
            mastered INTEGER DEFAULT 0,
            consecutive_correct INTEGER DEFAULT 0
        )
    """)

    # 兼容之前创建的数据库
    cursor.execute("PRAGMA table_info(words)")
    columns = [item[1] for item in cursor.fetchall()]

    if "consecutive_correct" not in columns:
        cursor.execute("""
            ALTER TABLE words
            ADD COLUMN consecutive_correct INTEGER DEFAULT 0
        """)

    conn.commit()
    conn.close()

    print("数据库初始化成功！")


# 添加单词
def add_word(word, meaning, example=""):
    conn = connect_database()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO words (word, meaning, example)
            VALUES (?, ?, ?)
        """, (word, meaning, example))

        conn.commit()
        print(f"单词 {word} 添加成功！")

    except sqlite3.IntegrityError:
        print(f"单词 {word} 已经存在！")

    finally:
        conn.close()


# 查询所有单词
def get_all_words():
    conn = connect_database()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM words ORDER BY id")
    words = cursor.fetchall()

    conn.close()
    return words


# 更新学习记录和记忆
def update_word(word, is_correct):

    conn = connect_database()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT correct_count, wrong_count, consecutive_correct
        FROM words
        WHERE word = ?
    """, (word,))

    result = cursor.fetchone()

    if result is None:
        conn.close()
        return

    correct_count, wrong_count, consecutive_correct = result

    if is_correct:
        correct_count += 1
        consecutive_correct += 1
    else:
        wrong_count += 1
        consecutive_correct = 0

    # 计算下次复习日期
    next_review = calculate_next_review(
        is_correct,
        consecutive_correct
    )

    today = date.today().isoformat()

    # 连续答对三次，标记为已掌握
    mastered = 1 if consecutive_correct >= 3 else 0

    cursor.execute("""
        UPDATE words
        SET correct_count = ?,
            wrong_count = ?,
            review_count = review_count + 1,
            consecutive_correct = ?,
            last_review = ?,
            next_review = ?,
            mastered = ?
        WHERE word = ?
    """, (
        correct_count,
        wrong_count,
        consecutive_correct,
        today,
        next_review.isoformat(),
        mastered,
        word
    ))

    conn.commit()
    conn.close()

    print(
        f"{word} 的学习记录已更新，"
        f"下次复习日期：{next_review}"
    )


# 查询需要复习的单词
def get_due_words():

    conn = connect_database()
    cursor = conn.cursor()

    today = date.today().isoformat()

    cursor.execute("""
        SELECT *
        FROM words
        WHERE next_review IS NULL
           OR next_review <= ?
        ORDER BY wrong_count DESC,
                 consecutive_correct ASC
    """, (today,))

    words = cursor.fetchall()

    conn.close()
    return words


# 查询薄弱单词
def get_weak_words():

    conn = connect_database()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT word, meaning, correct_count,
               wrong_count, consecutive_correct
        FROM words
        WHERE wrong_count > 0
        ORDER BY wrong_count DESC,
                 correct_count ASC
    """)

    words = cursor.fetchall()
    conn.close()

    return words


# 查询学习统计
def get_learning_statistics():

    conn = connect_database()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            COUNT(*),
            SUM(correct_count),
            SUM(wrong_count),
            SUM(mastered)
        FROM words
    """)

    result = cursor.fetchone()
    conn.close()

    total = result[0] or 0
    correct = result[1] or 0
    wrong = result[2] or 0
    mastered = result[3] or 0

    return total, correct, wrong, mastered


# 手动纠正记忆
def reset_word_memory(word):

    conn = connect_database()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE words
        SET consecutive_correct = 0,
            mastered = 0,
            next_review = ?
        WHERE word = ?
    """, (date.today().isoformat(), word))

    conn.commit()
    conn.close()

    print(f"{word} 已重新安排复习！")


if __name__ == "__main__":

    init_database()

    print("\n当前单词数量：", len(get_all_words()))

    print("\n需要复习的单词：")

    for word in get_due_words():
        print(word[1], "-", word[2])
