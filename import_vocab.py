
import csv
import os

from database import connect_database, init_database


def import_csv(file_path):
    """
    将 CSV 词库批量导入现有 SQLite 数据库。
    不覆盖已有单词及其学习记录。
    """

    if not os.path.exists(file_path):
        print("错误：找不到词库文件！")
        return

    init_database()

    conn = connect_database()
    cursor = conn.cursor()

    success_count = 0
    duplicate_count = 0
    invalid_count = 0

    try:
        with open(
            file_path,
            "r",
            encoding="utf-8-sig",
            newline=""
        ) as file:

            reader = csv.DictReader(file)

            # 检查 CSV 表头
            if not reader.fieldnames:
                print("错误：CSV 文件为空或没有表头！")
                return

            required = {"word", "meaning"}

            if not required.issubset(set(reader.fieldnames)):
                print(
                    "错误：CSV 必须包含 word 和 meaning 两列！"
                )
                return

            for row in reader:

                word = (row.get("word") or "").strip().lower()
                meaning = (row.get("meaning") or "").strip()
                example = (row.get("example") or "").strip()

                if not word or not meaning:
                    invalid_count += 1
                    continue

                cursor.execute("""
                    INSERT OR IGNORE INTO words
                    (word, meaning, example)
                    VALUES (?, ?, ?)
                """, (word, meaning, example))

                if cursor.rowcount == 1:
                    success_count += 1
                else:
                    duplicate_count += 1

        conn.commit()

    except Exception as error:
        conn.rollback()
        print("导入失败：", error)
        return

    finally:
        conn.close()

    print("\n========== 词库导入报告 ==========")
    print("成功导入：", success_count)
    print("重复跳过：", duplicate_count)
    print("无效数据：", invalid_count)
    print("==================================")


if __name__ == "__main__":

    print("CET-6 六级词库批量导入工具")

    file_path = input(
        "请输入 CSV 词库文件路径："
    ).strip().strip('"')

    import_csv(file_path)

    input("\n按回车键退出...")
