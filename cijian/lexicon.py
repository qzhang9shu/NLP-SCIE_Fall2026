"""Read-only local dictionary and stable references for words outside the syllabus."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import unicodedata


EXTRA = "x:"
TERM = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*(?: [A-Za-z]+(?:[-'][A-Za-z]+)*){0,3}")


def normalize_term(value):
    word = unicodedata.normalize("NFKC", value).translate(str.maketrans("’‘‐‑", "''--"))
    word = " ".join(word.split())
    return word if len(word) <= 80 and TERM.fullmatch(word) else ""


def dictionary_senses(value):
    lines = value.replace("\\r", "").replace("\\n", "\n").splitlines()
    result = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        prefix = re.match(r"^([a-z./]{1,14}\.)\s*(.+)", line, re.I)
        pos, meaning = prefix.groups() if prefix else ("", line)
        result.append({"pos": pos, "gloss": meaning[:480]})
        if len(result) == 8:
            break
    return result


class Lexicon:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def find(self, word):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)) as c:
            c.row_factory = sqlite3.Row
            row = self._find(c, word)
            if row:
                root = row["lemma"]
                if root:
                    row = self._find(c, root) or row
            else:
                alias = c.execute("SELECT lemma FROM forms WHERE form=?", (word.casefold(),)).fetchone()
                row = self._find(c, alias["lemma"]) if alias else None
            return dict(row) if row else None

    @staticmethod
    def _find(c, word):
        if word:
            return c.execute("SELECT word,ipa,definition,lemma FROM terms WHERE folded=? "
                             "ORDER BY word=? DESC,word LIMIT 1", (word.casefold(),word)).fetchone()
        return None
