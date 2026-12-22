"""重刷词本释义：保留一词多义、一词多性。

规则：
- 每个词性一行（n. / vt. / vi. / adj. / adv. …）全部保留，用换行分隔；
- 丢掉 [计] [医] [法] 这类领域标注行（和专业英语无关，容易污染判分）；
- 丢掉整行没有词性的内容：那是词形说明（find的过去式）、DOS 命令帮助、
  或缩略语解释（BASIC语言），不是这个词的词义；
- 行内逗号换成分号，判分模块会把每个义项拆开；
- 只更新 meaning / phonetic / definition_en，不碰 SM-2 学习状态。

用法：
    python tools/refresh_meanings.py            # 写库
    python tools/refresh_meanings.py --dry-run  # 只打印会变的词，不写库
"""
import csv
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.database import get_connection  # noqa: E402

ECDICT = ROOT / "data" / "ecdict.db"
CSV_CET4 = Path.home() / "Desktop" / "CET4词库_1039词.csv"

_DOMAIN = re.compile(r"^\[([^\]]{1,8})\]\s*")
# 这些是专业领域标记：[口] [俚] 属于语体，留着；[计] [医] 这类直接丢
_DOMAIN_TAGS = {
    "计", "医", "电", "化", "法", "商", "机", "数", "物", "生", "农", "经",
    "军", "体", "棒球", "篮球", "足球", "网球", "牌", "海", "航", "冶", "建",
    "纺", "印", "摄", "心", "哲", "逻", "语", "电子", "通信", "计算机", "网络",
    "石油", "地质", "机", "械", "met", "药",
}
_POS_HEAD = re.compile(r"^([a-zA-Z]{1,6})\.\s*")
_POS_ALIAS = {
    "a": "adj.", "adj": "adj.", "ad": "adv.", "adv": "adv.",
    "n": "n.", "v": "v.", "vt": "vt.", "vi": "vi.",
    "prep": "prep.", "conj": "conj.", "pron": "pron.",
    "num": "num.", "art": "art.", "int": "int.",
}
MAX_SENSE_LEN = 60


def fix_pos(line: str) -> str:
    m = _POS_HEAD.match(line)
    if not m:
        return line
    tag = _POS_ALIAS.get(m.group(1).lower(), m.group(1).lower() + ".")
    return tag + line[m.end():]


def clean_multi(raw: str) -> str:
    """把整条 translation 清洗成「每个词性一行」的释义，保留多义多性。"""
    raw_lines = [ln.strip() for ln in (raw or "").split("\n") if ln.strip()]
    rows: list[list] = []  # [[词性, [义项, ...]], ...]

    for ln in raw_lines:
        # 整行是领域说明
        if ln.startswith("["):
            continue
        # 整行没有词性：词形说明 / 命令帮助 / 缩略语，一律不算词义
        if not _POS_HEAD.match(ln):
            continue
        for seg in re.split(r"[；;，,]", ln):
            seg = seg.strip()
            if not seg:
                continue
            # 行内夹带的 [棒球] 断球 之类
            dm = _DOMAIN.match(seg)
            if dm and dm.group(1) in _DOMAIN_TAGS:
                continue
            m = _POS_HEAD.match(seg)
            if m:
                pos = _POS_ALIAS.get(m.group(1).lower(), m.group(1).lower() + ".")
                rest = seg[m.end():].strip()
                tag = _DOMAIN.match(rest)
                if tag and tag.group(1) in _DOMAIN_TAGS:
                    continue          # n. [计] 句柄 这种整条都是专业义
                body = _DOMAIN.sub("", rest).strip()
                rows.append([pos, []])
                if body:
                    rows[-1][1].append(body)
            elif rows:
                used = sum(len(s) for s in rows[-1][1])
                if used + len(seg) > MAX_SENSE_LEN:
                    continue
                rows[-1][1].append(seg)

    out: list[str] = []
    for pos, senses in rows:
        uniq: list[str] = []
        for s in senses:
            s = s.strip(" 。.;；")
            if s and s not in uniq:
                uniq.append(s)
        if uniq:
            out.append(pos + " " + "；".join(uniq))

    if not out:
        # 兜底：整个词条没有一行带词性，取第一行去掉领域标记
        fallback = raw_lines[0] if raw_lines else ""
        fallback = _DOMAIN.sub("", fallback).strip()
        fallback = fix_pos(fallback)
        if fallback:
            out.append(re.sub(r"\s*,\s*", "；", fallback)[:MAX_SENSE_LEN])

    return "\n".join(out)


def refresh_book(conn, book: str, words: list[str], rows: dict, dry: bool = False) -> tuple[int, list]:
    updated = 0
    csv_rows = []
    for w in words:
        raw_t, phon, defi = rows.get(w, ("", "", ""))
        meaning = clean_multi(raw_t)
        if not meaning:
            continue
        if dry:
            cur = conn.execute(
                "SELECT meaning FROM words WHERE word = ? AND book = ?", (w, book)
            ).fetchone()
            old = (cur["meaning"] if cur else "") or ""
            if old != meaning:
                print(f"\n--- {w}")
                print("  旧：" + old.replace("\n", " ⏎ "))
                print("  新：" + meaning.replace("\n", " ⏎ "))
            continue
        cur = conn.execute(
            "UPDATE words SET meaning = ?, phonetic = ?, definition_en = ? "
            "WHERE word = ? AND book = ?",
            (meaning, phon, defi, w, book),
        )
        updated += cur.rowcount
        csv_rows.append([w, meaning, ""])
    if not dry:
        conn.commit()
    return updated, csv_rows


def main() -> None:
    dry = "--dry-run" in sys.argv
    ec = sqlite3.connect(str(ECDICT))
    books = {
        "CET4-1039": ROOT / "assets" / "wordlists" / "cet4.txt",
        "CET6-900": ROOT / "assets" / "wordlists" / "cet6.txt",
    }

    with closing(get_connection()) as conn:
        conn.row_factory = sqlite3.Row
        for book, wl in books.items():
            words = [
                ln.strip().lower()
                for ln in wl.read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            marks = ",".join("?" * len(words))
            rows = {
                w: (t or "", p or "", d or "")
                for w, t, p, d in ec.execute(
                    "SELECT word, translation, phonetic, definition "
                    f"FROM stardict WHERE word IN ({marks})",
                    words,
                ).fetchall()
            }
            updated, csv_rows = refresh_book(conn, book, words, rows, dry=dry)
            if dry:
                print(f"\n{book}: 预览完成（未写库）")
                continue
            print(f"{book}: 重刷 {updated} 条")

            if book == "CET4-1039":
                CSV_CET4.parent.mkdir(parents=True, exist_ok=True)
                with open(CSV_CET4, "w", encoding="utf-8-sig", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(["word", "meaning", "example"])
                    writer.writerows(csv_rows)
                print(f"  CSV 已更新：{CSV_CET4}")

        if dry:
            ec.close()
            return

        print("\n抽查（多义多性）：")
        for w in ("access", "abstract", "abandon", "accompany", "adopt", "aim", "steal"):
            r = conn.execute(
                "SELECT meaning FROM words WHERE word=? AND book='CET4-1039'", (w,)
            ).fetchone()
            if r:
                print(f"  {w}:")
                for line in r["meaning"].split("\n"):
                    print(f"      {line}")

    ec.close()


if __name__ == "__main__":
    main()
