import csv
import io
from pathlib import Path

from database import (
    DATA_DIR,
    get_connection,
    init_all_databases
)


# ==========================================
# 1. 内置基础单词库
# ==========================================

DEFAULT_WORDS = [
    ("abandon", "/əˈbændən/", "v.", "放弃；抛弃"),
    ("ability", "/əˈbɪləti/", "n.", "能力；才能"),
    ("absorb", "/əbˈzɔːb/", "v.", "吸收；理解"),
    ("accept", "/əkˈsept/", "v.", "接受"),
    ("achieve", "/əˈtʃiːv/", "v.", "实现；取得"),
    ("adapt", "/əˈdæpt/", "v.", "适应；改编"),
    ("admire", "/ədˈmaɪə/", "v.", "钦佩；欣赏"),
    ("advance", "/ədˈvɑːns/", "v./n.", "前进；进步"),
    ("affect", "/əˈfekt/", "v.", "影响"),
    ("afford", "/əˈfɔːd/", "v.", "负担得起"),
    ("analyze", "/ˈænəlaɪz/", "v.", "分析"),
    ("approach", "/əˈprəʊtʃ/", "v./n.", "接近；方法"),
    ("assume", "/əˈsjuːm/", "v.", "假设；承担"),
    ("attempt", "/əˈtempt/", "v./n.", "尝试"),
    ("avoid", "/əˈvɔɪd/", "v.", "避免"),
    ("benefit", "/ˈbenɪfɪt/", "n./v.", "利益；使受益"),
    ("challenge", "/ˈtʃælɪndʒ/", "n./v.", "挑战"),
    ("combine", "/kəmˈbaɪn/", "v.", "结合；联合"),
    ("compare", "/kəmˈpeə/", "v.", "比较"),
    ("complex", "/ˈkɒmpleks/", "adj.", "复杂的"),
    ("concentrate", "/ˈkɒnsəntreɪt/", "v.", "集中注意力"),
    ("confirm", "/kənˈfɜːm/", "v.", "确认；证实"),
    ("consider", "/kənˈsɪdə/", "v.", "考虑"),
    ("consume", "/kənˈsjuːm/", "v.", "消耗；消费"),
    ("contribute", "/kənˈtrɪbjuːt/", "v.", "贡献；促成"),
    ("convince", "/kənˈvɪns/", "v.", "使信服"),
    ("create", "/kriˈeɪt/", "v.", "创造"),
    ("decline", "/dɪˈklaɪn/", "v./n.", "下降；拒绝"),
    ("define", "/dɪˈfaɪn/", "v.", "定义；界定"),
    ("demonstrate", "/ˈdemənstreɪt/", "v.", "证明；展示"),
    ("depend", "/dɪˈpend/", "v.", "依赖；取决于"),
    ("describe", "/dɪˈskraɪb/", "v.", "描述"),
    ("determine", "/dɪˈtɜːmɪn/", "v.", "决定；确定"),
    ("develop", "/dɪˈveləp/", "v.", "发展；开发"),
    ("discover", "/dɪˈskʌvə/", "v.", "发现"),
    ("efficient", "/ɪˈfɪʃənt/", "adj.", "高效的"),
    ("encourage", "/ɪnˈkʌrɪdʒ/", "v.", "鼓励"),
    ("enhance", "/ɪnˈhɑːns/", "v.", "提高；增强"),
    ("establish", "/ɪˈstæblɪʃ/", "v.", "建立；确立"),
    ("evaluate", "/ɪˈvæljueɪt/", "v.", "评估"),
    ("evidence", "/ˈevɪdəns/", "n.", "证据"),
    ("expand", "/ɪkˈspænd/", "v.", "扩大；扩展"),
    ("experience", "/ɪkˈspɪəriəns/", "n./v.", "经验；经历"),
    ("explain", "/ɪkˈspleɪn/", "v.", "解释"),
    ("explore", "/ɪkˈsplɔː/", "v.", "探索"),
    ("express", "/ɪkˈspres/", "v.", "表达"),
    ("flexible", "/ˈfleksəbəl/", "adj.", "灵活的"),
    ("focus", "/ˈfəʊkəs/", "v./n.", "集中；焦点"),
    ("frequent", "/ˈfriːkwənt/", "adj.", "频繁的"),
    ("function", "/ˈfʌŋkʃən/", "n./v.", "功能；运作"),
    ("generate", "/ˈdʒenəreɪt/", "v.", "生成；产生"),
    ("identify", "/aɪˈdentɪfaɪ/", "v.", "识别；确认"),
    ("improve", "/ɪmˈpruːv/", "v.", "改善；提高"),
    ("indicate", "/ˈɪndɪkeɪt/", "v.", "表明；指示"),
    ("influence", "/ˈɪnfluəns/", "n./v.", "影响"),
    ("inform", "/ɪnˈfɔːm/", "v.", "通知；告知"),
    ("intend", "/ɪnˈtend/", "v.", "打算；意图"),
    ("interpret", "/ɪnˈtɜːprɪt/", "v.", "解释；理解"),
    ("involve", "/ɪnˈvɒlv/", "v.", "涉及；包含"),
    ("maintain", "/meɪnˈteɪn/", "v.", "维持；保持"),
    ("manage", "/ˈmænɪdʒ/", "v.", "管理；设法完成"),
    ("measure", "/ˈmeʒə/", "v./n.", "测量；措施"),
    ("memory", "/ˈmeməri/", "n.", "记忆"),
    ("method", "/ˈmeθəd/", "n.", "方法"),
    ("modify", "/ˈmɒdɪfaɪ/", "v.", "修改"),
    ("motivate", "/ˈməʊtɪveɪt/", "v.", "激励"),
    ("observe", "/əbˈzɜːv/", "v.", "观察"),
    ("obtain", "/əbˈteɪn/", "v.", "获得"),
    ("occur", "/əˈkɜː/", "v.", "发生"),
    ("participate", "/pɑːˈtɪsɪpeɪt/", "v.", "参加"),
    ("perform", "/pəˈfɔːm/", "v.", "执行；表现"),
    ("predict", "/prɪˈdɪkt/", "v.", "预测"),
    ("prevent", "/prɪˈvent/", "v.", "阻止；预防"),
    ("process", "/ˈprəʊses/", "n./v.", "过程；处理"),
    ("produce", "/prəˈdjuːs/", "v.", "生产；产生"),
    ("promote", "/prəˈməʊt/", "v.", "促进；提升"),
    ("provide", "/prəˈvaɪd/", "v.", "提供"),
    ("recognize", "/ˈrekəɡnaɪz/", "v.", "识别；认可"),
    ("recommend", "/ˌrekəˈmend/", "v.", "推荐；建议"),
    ("reduce", "/rɪˈdjuːs/", "v.", "减少；降低"),
    ("reflect", "/rɪˈflekt/", "v.", "反映；反思"),
    ("require", "/rɪˈkwaɪə/", "v.", "要求；需要"),
    ("research", "/rɪˈsɜːtʃ/", "n./v.", "研究"),
    ("resource", "/rɪˈzɔːs/", "n.", "资源"),
    ("respond", "/rɪˈspɒnd/", "v.", "回应"),
    ("retain", "/rɪˈteɪn/", "v.", "保留；保持"),
    ("review", "/rɪˈvjuː/", "n./v.", "复习；回顾"),
    ("select", "/sɪˈlekt/", "v.", "选择"),
    ("significant", "/sɪɡˈnɪfɪkənt/", "adj.", "重要的；显著的"),
    ("simulate", "/ˈsɪmjuleɪt/", "v.", "模拟"),
    ("solution", "/səˈluːʃən/", "n.", "解决方案"),
    ("specific", "/spəˈsɪfɪk/", "adj.", "具体的；特定的"),
    ("strategy", "/ˈstrætədʒi/", "n.", "策略"),
    ("sufficient", "/səˈfɪʃənt/", "adj.", "充足的"),
    ("support", "/səˈpɔːt/", "v./n.", "支持"),
    ("target", "/ˈtɑːɡɪt/", "n./v.", "目标；针对"),
    ("transform", "/trænsˈfɔːm/", "v.", "转变；转换"),
    ("understand", "/ˌʌndəˈstænd/", "v.", "理解"),
    ("update", "/ʌpˈdeɪt/", "v./n.", "更新"),
    ("verify", "/ˈverɪfaɪ/", "v.", "验证；核实")
]


# ==========================================
# 2. 词库文件配置
# ==========================================

VOCABULARY_FILE = DATA_DIR / "words.csv"

CSV_FIELDS = [
    "word",
    "phonetic",
    "part_of_speech",
    "meaning",
    "example",
    "translation",
    "category"
]


# ==========================================
# 3. 创建默认 CSV 单词库
# ==========================================

def create_default_vocabulary():

    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # 已有词库时不覆盖
    if VOCABULARY_FILE.exists():
        return VOCABULARY_FILE

    with open(
        VOCABULARY_FILE,
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:

        writer = csv.DictWriter(
            f,
            fieldnames=CSV_FIELDS
        )

        writer.writeheader()

        for word, phonetic, pos, meaning in DEFAULT_WORDS:

            writer.writerow({
                "word": word,
                "phonetic": phonetic,
                "part_of_speech": pos,
                "meaning": meaning,
                "example": "",
                "translation": "",
                "category": "基础词汇"
            })

    return VOCABULARY_FILE


# ==========================================
# 4. 解析 CSV 单词库
# ==========================================

def parse_vocabulary_csv(content):

    if isinstance(content, bytes):

        decoded = None

        for encoding in (
            "utf-8-sig",
            "utf-8",
            "gb18030"
        ):

            try:
                decoded = content.decode(encoding)
                break

            except UnicodeDecodeError:
                continue

        if decoded is None:
            raise ValueError("无法识别词库文件编码")

        content = decoded

    reader = csv.DictReader(
        io.StringIO(content)
    )

    if not reader.fieldnames:
        raise ValueError("CSV 文件为空")

    reader.fieldnames = [
        name.strip().lower().lstrip("\ufeff")
        for name in reader.fieldnames
    ]

    required_fields = {
        "word",
        "meaning"
    }

    if not required_fields.issubset(
        set(reader.fieldnames)
    ):

        raise ValueError(
            "CSV 文件必须包含 word 和 meaning 两列"
        )

    records = []
    seen_words = set()

    skipped = 0

    for row in reader:

        word = (
            row.get("word") or ""
        ).strip().lower()

        meaning = (
            row.get("meaning") or ""
        ).strip()

        if not word or not meaning:

            skipped += 1
            continue

        if word in seen_words:

            skipped += 1
            continue

        seen_words.add(word)

        records.append({
            "word": word,

            "phonetic": (
                row.get("phonetic") or ""
            ).strip(),

            "part_of_speech": (
                row.get("part_of_speech") or ""
            ).strip(),

            "meaning": meaning,

            "example": (
                row.get("example") or ""
            ).strip(),

            "translation": (
                row.get("translation") or ""
            ).strip(),

            "category": (
                row.get("category") or "自定义词库"
            ).strip() or "自定义词库"
        })

    return records, skipped


# ==========================================
# 5. 批量写入数据库
# ==========================================

def import_words_to_database(
    records,
    simulation_mode=False
):

    inserted = 0
    existing = 0

    with get_connection(simulation_mode) as conn:

        conn.execute("BEGIN IMMEDIATE")

        for item in records:

            cursor = conn.execute("""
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
                item["word"],
                item["phonetic"],
                item["part_of_speech"],
                item["meaning"],
                item["example"],
                item["translation"],
                item["category"]
            ))

            if cursor.rowcount == 1:

                inserted += 1

            else:

                existing += 1

        # 仅为没有记忆记录的单词建立记录
        # 不覆盖已经存在的学习记忆

        conn.execute("""
            INSERT OR IGNORE INTO memory (word_id)

            SELECT id
            FROM words
        """)

    return {
        "inserted": inserted,
        "existing": existing
    }


# ==========================================
# 6. 初始化默认词库
# ==========================================

def initialize_vocabulary():

    init_all_databases()

    vocabulary_path = (
        create_default_vocabulary()
    )

    content = vocabulary_path.read_bytes()

    records, skipped = (
        parse_vocabulary_csv(content)
    )

    # 真实学习数据库
    real_result = import_words_to_database(
        records,
        simulation_mode=False
    )

    # 模拟实验数据库
    simulation_result = import_words_to_database(
        records,
        simulation_mode=True
    )

    return {
        "total": len(records),
        "skipped": skipped,
        "real": real_result,
        "simulation": simulation_result
    }


# ==========================================
# 7. 导入外部 CSV 词库
# ==========================================

def import_external_vocabulary(content):

    init_all_databases()

    records, skipped = (
        parse_vocabulary_csv(content)
    )

    if not records:

        raise ValueError(
            "文件中没有有效的单词记录"
        )

    real_result = import_words_to_database(
        records,
        simulation_mode=False
    )

    simulation_result = import_words_to_database(
        records,
        simulation_mode=True
    )

    return {
        "total": len(records),
        "skipped": skipped,
        "real": real_result,
        "simulation": simulation_result
    }


# ==========================================
# 8. 手动添加单词
# ==========================================

def add_custom_word(
    word,
    meaning,
    phonetic="",
    part_of_speech="",
    example="",
    translation="",
    category="自定义词库"
):

    word = word.strip().lower()
    meaning = meaning.strip()

    if not word or not meaning:

        raise ValueError(
            "单词和中文释义不能为空"
        )

    init_all_databases()

    records = [{
        "word": word,
        "meaning": meaning,
        "phonetic": phonetic.strip(),
        "part_of_speech": part_of_speech.strip(),
        "example": example.strip(),
        "translation": translation.strip(),
        "category": category.strip() or "自定义词库"
    }]

    real_result = import_words_to_database(
        records,
        simulation_mode=False
    )

    simulation_result = import_words_to_database(
        records,
        simulation_mode=True
    )

    return {
        "real": real_result,
        "simulation": simulation_result
    }


# ==========================================
# 9. 搜索单词
# ==========================================

def search_words(
    keyword="",
    category=None,
    simulation_mode=False
):

    keyword = keyword.strip()

    with get_connection(simulation_mode) as conn:

        sql = """
            SELECT
                w.*,
                m.status,
                m.next_review_date

            FROM words AS w

            LEFT JOIN memory AS m
                ON w.id = m.word_id

            WHERE 1 = 1
        """

        params = []

        if keyword:

            sql += """
                AND (
                    w.word LIKE ?
                    OR w.meaning LIKE ?
                )
            """

            params.extend([
                f"%{keyword}%",
                f"%{keyword}%"
            ])

        if category:

            sql += " AND w.category = ?"

            params.append(category)

        sql += " ORDER BY w.word"

        rows = conn.execute(
            sql,
            params
        ).fetchall()

        return [
            dict(row)
            for row in rows
        ]


# ==========================================
# 10. 获取词库分类
# ==========================================

def get_categories(simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        rows = conn.execute("""
            SELECT DISTINCT category

            FROM words

            ORDER BY category
        """).fetchall()

        return [
            row["category"]
            for row in rows
        ]


# ==========================================
# 11. 获取词库数量
# ==========================================

def get_vocabulary_count(simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        row = conn.execute("""
            SELECT COUNT(*) AS total

            FROM words
        """).fetchone()

        return row["total"]


# ==========================================
# 12. 导出 CSV 词库
# ==========================================

def export_vocabulary(simulation_mode=False):

    with get_connection(simulation_mode) as conn:

        rows = conn.execute("""
            SELECT
                word,
                phonetic,
                part_of_speech,
                meaning,
                example,
                translation,
                category

            FROM words

            ORDER BY word
        """).fetchall()

    output = io.StringIO()

    writer = csv.DictWriter(
        output,
        fieldnames=CSV_FIELDS
    )

    writer.writeheader()

    for row in rows:

        writer.writerow(dict(row))

    return output.getvalue().encode(
        "utf-8-sig"
    )


# ==========================================
# 13. 独立运行入口
# ==========================================

if __name__ == "__main__":

    result = initialize_vocabulary()

    print("单词库初始化成功！")

    print(
        f"默认词库数量：{result['total']}"
    )

    print(
        f"真实学习词库："
        f"{get_vocabulary_count(False)}"
    )

    print(
        f"模拟实验词库："
        f"{get_vocabulary_count(True)}"
    )

    print(
        f"词库文件位置：{VOCABULARY_FILE}"
    )