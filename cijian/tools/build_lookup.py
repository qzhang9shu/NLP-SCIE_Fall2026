"""Build the local lookup index from the same pinned ECDICT CSV as the word book."""
import argparse
import csv
from pathlib import Path
import sqlite3
import sys
import tempfile
from urllib.request import urlretrieve

from build_book import ROOT, URLS

sys.path.insert(0, str(ROOT))
from lexicon import normalize_term


def build(source, output):
    temporary = output.with_suffix(".building.sqlite3")
    if temporary.exists():
        temporary.unlink()
    c = sqlite3.connect(temporary)
    try:
        c.executescript("""
            CREATE TABLE terms(word TEXT PRIMARY KEY,folded TEXT NOT NULL,ipa TEXT NOT NULL,
                               definition TEXT NOT NULL,lemma TEXT NOT NULL);
            CREATE TABLE forms(form TEXT PRIMARY KEY,lemma TEXT NOT NULL);
        """)
        aliases = {}
        with source.open(encoding="utf-8-sig", newline="") as file, c:
            for record in csv.DictReader(file):
                word = normalize_term(record["word"])
                definition = (record["translation"] or record["definition"]).strip()
                if not word or not definition:
                    continue
                exchange = dict(chunk.split(":", 1) for chunk in record["exchange"].split("/") if ":" in chunk)
                lemma = normalize_term(exchange.get("0", ""))
                c.execute("INSERT OR IGNORE INTO terms VALUES (?,?,?,?,?)",
                          (word, word.casefold(), record["phonetic"], definition[:1900],
                           lemma if lemma.casefold() != word.casefold() else ""))
                if not lemma or lemma.casefold() == word.casefold():
                    for kind in ("p", "d", "i", "s", "3", "r", "t"):
                        form = normalize_term(exchange.get(kind,"")).casefold()
                        if form and form != word.casefold():
                            aliases.setdefault(form, word)
            c.executemany("INSERT INTO forms VALUES (?,?)", aliases.items())
            c.execute("CREATE INDEX terms_folded ON terms(folded)")
        count = c.execute("SELECT count(*) FROM terms").fetchone()[0]
    finally:
        c.close()
    if not count:
        raise ValueError("本地词典没有可用词条")
    temporary.replace(output)
    print(f"{count:,} local dictionary entries")


if __name__ == "__main__":
    cache = Path(tempfile.gettempdir()) / "gpt-vocab-corpus"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=cache / "ecdict.csv")
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download and not args.source.is_file():
        args.source.parent.mkdir(parents=True, exist_ok=True)
        urlretrieve(URLS["ecdict.csv"], args.source)
    build(args.source, ROOT / "data" / "lookup.local.sqlite3")
