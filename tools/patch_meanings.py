"""按 data/overrides.txt 补释义，并同步桌面 CSV。

词典给的释义永远比真人说得少，遇到「我答的意思明明对」时，
把缺的译法补到这里重刷一次就行，不用改代码。
"""
from __future__ import annotations

import csv
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from core.database import init_db  # noqa: E402

OVERRIDES = Path(config.DATA_DIR) / "overrides.txt"
CSV_BY_BOOK = {
    "CET4-1039": Path.home() / "Desktop" / "CET4词库_1039词.csv",
}


def load_overrides() -> dict[str, str]:
    if not OVERRIDES.exists():
        return {}
    out: dict[str, str] = {}
    for line in OVERRIDES.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "|" not in line:
            continue
        word, meaning = line.split("|", 1)
        word = word.strip().lower()
        meaning = meaning.strip().replace("\\n", "\n")
        if word and meaning:
            out[word] = meaning
    return out


def main() -> None:
    dry = "--dry-run" in sys.argv
    init_db()
    data = load_overrides()
    if not data:
        print("overrides.txt 里没有可用的行")
        return

    changed: list[tuple[str, str, str, str]] = []
    with closing(sqlite3.connect(str(config.DB_PATH))) as conn:
        conn.row_factory = sqlite3.Row
        for word, meaning in data.items():
            rows = conn.execute(
                "SELECT id, book, meaning FROM words WHERE word = ?", (word,)
            ).fetchall()
            if not rows:
                print(f"跳过 {word}：库里没有这个词")
                continue
            for r in rows:
                if (r["meaning"] or "") == meaning:
                    continue
                changed.append((word, r["book"], r["meaning"] or "", meaning))
                if not dry:
                    conn.execute(
                        "UPDATE words SET meaning = ?, "
                        "updated_at = datetime('now','localtime') WHERE id = ?",
                        (meaning, r["id"]),
                    )
        if not dry:
            conn.commit()

    for word, book, old, new in changed:
        print(f"{word} [{book}]\n  旧：{old!r}\n  新：{new!r}")
    print(f"\n共{'将改' if dry else '已改'} {len(changed)} 条")
    if dry or not changed:
        return

    with closing(sqlite3.connect(str(config.DB_PATH))) as conn:
        for book, path in CSV_BY_BOOK.items():
            rows = conn.execute(
                "SELECT word, meaning, example FROM words WHERE book = ? ORDER BY id",
                (book,),
            ).fetchall()
            if not rows:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["word", "meaning", "example"])
                writer.writerows(rows)
            print(f"CSV 已更新：{path}")


if __name__ == "__main__":
    main()
