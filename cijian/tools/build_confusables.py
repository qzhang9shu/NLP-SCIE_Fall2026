"""Build a compact spelling distractor index from the project's ECDICT source cache."""
from collections import defaultdict
import argparse
import csv
import json
from pathlib import Path
import re
import tempfile

from build_book import POS, TAG

ROOT = Path(__file__).resolve().parents[1]
PLAIN = re.compile(r"[a-z]{4,19}\Z")
HAN = re.compile(r"[\u3400-\u9fff]")
CURATED = {
    "financial": ("financier", "finical", "finial"),
    "adapt": ("adopt", "adept", "apart"),
    "adopt": ("adapt", "adept", "adore"),
    "affect": ("effect", "afflict", "defect"),
    "effect": ("affect", "defect", "infect"),
    "stationary": ("stationery", "statuary", "statutory"),
    "precede": ("proceed", "recede", "precedent"),
    "discrete": ("discreet", "discredit", "decree"),
    "complement": ("compliment", "supplement", "implement"),
    "compliment": ("complement", "complimentary", "compliant"),
    "eminent": ("imminent", "immanent", "emittance"),
    "conscious": ("conscience", "conscientious", "consensus"),
}
def signatures(word):
    first = {word[:i] + word[i+1:] for i in range(len(word))}
    return {word} | first | {s[:i] + s[i+1:] for s in first for i in range(len(s))}


def distance(a, b):
    """Optimal string alignment distance, allowing adjacent transpositions."""
    rows = [list(range(len(b)+1))]
    for i, x in enumerate(a, 1):
        previous = rows[-1]
        row = [i]
        for j, y in enumerate(b, 1):
            value = min(row[-1]+1, previous[j]+1, previous[j-1]+(x != y))
            if i > 1 and j > 1 and x == b[j-2] and a[i-2] == y:
                value = min(value, rows[-2][j-2]+1)
            row.append(value)
        rows.append(row)
    return rows[-1][-1]


def close_score(word, other):
    if word[0] != other[0] and word[-3:] != other[-3:]:
        return None
    size = max(len(word), len(other))
    delta = distance(word, other)
    if delta == 1 or (delta == 2 and size >= 7 and
                      (word[:2] == other[:2] or word[-4:] == other[-4:])):
        return delta / size
    return None


def lexicon(path, in_book):
    curated = {w for group in CURATED.values() for w in group}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            word = row["word"]
            if not PLAIN.fullmatch(word):
                continue
            if (word not in in_book and word not in curated and not
                    any(0 < int(row[key] or 0) <= 30000 for key in ("bnc", "frq"))):
                continue
            if word not in in_book and any(part.startswith("0:") for part in row["exchange"].split("/")):
                continue
            senses = []
            for line in row["translation"].split("\\n"):
                match = POS.match(line.strip())
                if match and HAN.search(match[2]) and not match[2].startswith("["):
                    tag = match[1]
                    senses.append({"pos": TAG.get(tag, tag+"."), "gloss": match[2].replace(", ", "；")})
            if senses:
                yield word, senses[:3], int(row["frq"] or 0) or 99999


def build(path):
    book = json.loads((ROOT / "data" / "book.json").read_text(encoding="utf-8"))
    in_book = {e["word"]: e for e in book["entries"] if PLAIN.fullmatch(e["word"])}
    index = defaultdict(set)
    for word in in_book:
        for signature in signatures(word):
            index[signature].add(word)

    ranked = defaultdict(list)
    outside = {}
    for other, senses, frequency in lexicon(path, in_book):
        if other not in in_book:
            outside[other] = senses
        matches = set().union(*(index.get(sig, ()) for sig in signatures(other)))
        for word in matches:
            if word == other:
                continue
            score = close_score(word, other)
            if score is not None:
                ranked[word].append((score, frequency, other))

    groups = {}
    for word in in_book:
        curated = CURATED.get(word, ())
        candidates = [term for _, _, term in sorted(ranked[word])[:14]]
        combined = list(dict.fromkeys(curated + tuple(candidates)))
        available = [term for term in combined if term in in_book or term in outside]
        if len(available) >= 3:
            groups[word] = available
    used = {term for group in groups.values() for term in group}
    document = {"groups": groups, "outside": {term: outside[term] for term in sorted(used & outside.keys())}}
    destination = ROOT / "data" / "confusable_options.json"
    destination.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(groups)} groups, {len(document['outside'])} outside headwords")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dictionary", type=Path,
                        default=Path(tempfile.gettempdir()) / "gpt-vocab-corpus" / "ecdict.csv")
    build(parser.parse_args().dictionary)

