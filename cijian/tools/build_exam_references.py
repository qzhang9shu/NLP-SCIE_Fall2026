"""Build word-to-paper links from the pinned NETEM vocabulary source and local excerpts."""
import argparse
import csv
import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

from build_book import all_forms, dictionary


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine_book import EXAMPLE_GAP, has_example_gap

DEYIDEYI = "https://english.deyideyi.com"
ARCHIVE = ("https://github.com/LIziak112/structured-kaoyan-english/blob/"
           "ce0e9ac7c48e74738ffaeb04ff7033e69ea314c9/data")
SOURCE_PATTERN = re.compile(r"真题 (\d{4})(英语[一二]?|英[一二])?·([^·]+)(?:·(.+))?")
READING = {f"Text {n}": f"text{n}" for n in range(1, 5)}
PART_B = {"ordering", "matching", "heading_matching", "gap_fill",
          "How Colleges Weigh Applicants’ Extracurricular Activities"}
TRANSLATION = {"translation", "translation_sentences", "translation_full"}
SECTION_LABELS = {
    **{path: name for name, path in READING.items()},
    "cloze": "完形填空", "partb": "新题型", "translation": "翻译", "writing": "写作",
}


def section_link(section, location, year):
    if section in READING:
        return READING[section], section
    if section in PART_B and year >= 2010:
        return "partb", "新题型"
    if section in TRANSLATION:
        return "translation", "翻译"
    if section in {"cloze", "Part I Cloze Test"}:
        return "cloze", "完形填空"
    if section == "reading":
        question = re.search(r"第(\d+)题", location)
        if question and 21 <= int(question[1]) <= 40:
            number = (int(question[1]) - 21) // 5 + 1
            return f"text{number}", f"Text {number}"
        return None, "阅读"
    if section == "gap_fill":
        return None, "阅读填空"
    return None, SECTION_LABELS.get(section, section)


def paper_reference(label):
    match = SOURCE_PATTERN.fullmatch(label)
    if not match:
        return None
    year, exam, section, location = match.groups()
    exam = {"英一": "英语一", "英二": "英语二"}.get(exam, exam or "英语")
    if re.fullmatch(r"T[1-4]", section):
        section = f"Text {section[1]}"
    path, section_name = section_link(section, location or "", int(year))
    if int(year) >= 2011 and path:
        volume = "1" if exam == "英语一" else "2"
        url = f"{DEYIDEYI}/papers/{year}-eng{volume}/{path}/"
        host = "得意英语"
    else:
        code = {"英语一": f"{year}-1", "英语二": f"{year}-2"}.get(exam, year)
        url = f"{ARCHIVE}/{code}/{code}.md"
        host = "真题档案"
    source = " · ".join([f"{year} {exam}", section_name, *(location or "").split("·")]).rstrip(" ·")
    return {"source": source,
            "url": url, "host": host}


def load_excerpts(ids):
    excerpts = {}
    with (ROOT / "tools/exam_examples.tsv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            year, exam, section = row["paper"].split("/")
            title = f"{year} {'英语一' if exam == 'eng1' else '英语二'}"
            source = f"{title} · {SECTION_LABELS[section]} · {row['position']}"
            excerpt = quote(row["en"].strip("…"), safe="").replace("-", "%2D")
            url = f"{DEYIDEYI}/papers/{year}-{exam}/{section}/"
            if "题干＋正确选项" not in row["position"]:
                url += f"#:~:text={excerpt}"
            examples = excerpts.setdefault(ids[row["word"]], [])
            examples.append({"en": row["en"], "zh": row["zh"], "sense": row["sense"],
                             "source": source, "url": url})
    return excerpts


def english(text):
    letters = re.findall(r"[a-z0-9]+", text.casefold())
    return " ".join(letters)


def original_text(group, location):
    question = re.search(r"第\s*(\d+)\s*题", location)
    option = re.search(r"\b([A-G])\s*选项", location)
    if question:
        item = next((q for q in group["items"] if str(q["number"]) == question[1]), None)
        if not item:
            return ""
        if option:
            options = item["options"] or group["shared"]
            return next((o["label"] for o in options if o["id"].upper() == option[1]), "")
        return item["prompt"]
    if option:
        return next((o["label"] for o in group["shared"] if o["id"].upper() == option[1]), "")
    return group["material"]


def fill_verified_example(example, group, location, option_translations):
    question = re.search(r"第\s*(\d+)\s*题", location)
    if not group or not question or len(EXAMPLE_GAP.findall(example["en"])) != 1 or len(EXAMPLE_GAP.findall(example["zh"])) != 1:
        return None
    item = next((q for q in group["items"] if str(q["number"]) == question[1]), None)
    if not item:
        return None
    correct = next((o for o in item["options"] if o["id"] == item.get("correct")), None)
    if not correct:
        return None
    translations = option_translations[group["id"], question[1], correct["id"], english(correct["label"])]
    if len(translations) != 1:
        return None
    # Keep the original inflection and use the bilingual translation of this exact option.
    left, right = EXAMPLE_GAP.split(example["en"], maxsplit=1)
    choice = correct["label"].strip()
    if right.strip():
        choice = choice.rstrip(".!?")
    zh_choice = next(iter(translations)).strip().rstrip("。！？")
    zh_left, zh_right = EXAMPLE_GAP.split(example["zh"], maxsplit=1)
    if zh_left.endswith("的") and zh_choice.startswith("对") and "的" in zh_choice:
        zh_left = zh_left[:-1]
    if zh_left.endswith("为了"):
        zh_right = zh_right.removeprefix("的缘故")
    zh = (zh_left.rstrip() + zh_choice + zh_right.lstrip()).strip()
    if not zh.endswith(("。", "！", "？", "”", "」")):
        zh += "。"
    return {"en": left + choice + right, "zh": zh,
            "source": f"{example['source']}＋正确选项 {correct['id']}", "url": example["url"].split("#", 1)[0]}


def gap_free_examples(examples, gaps, option_translations):
    by_token = defaultdict(list)
    for example in examples.values():
        if " · 题干" in example["source"] or "选项" in example["source"]:
            continue
        sentence = example["en"]
        text = english(sentence)
        if len(text.split()) < 4 or re.search(r"…|\.{3}", sentence) or not re.search(r'[.!?][”’")]?$', sentence):
            continue
        for token in set(text.split()):
            by_token[token].append((text, example))
    filled = replaced = 0
    for wid, example, group, location, forms in gaps:
        completed = fill_verified_example(example, group, location, option_translations)
        if completed:
            examples[wid] = completed
            filled += 1
            continue
        candidates = [candidate for form in forms if form
                      for text, candidate in by_token[form.split()[0]] if f" {form} " in f" {text} "]
        if candidates:
            paper = example["source"].split(" · ", 2)[:2]
            examples[wid] = min(candidates, key=lambda e: (e["source"].split(" · ", 2)[:2] != paper,
                                                         abs(len(e["en"]) - 110), e["source"], e["en"]))
            replaced += 1
    print(f"{filled} 条空题干补全，{replaced} 条改用完整真题例句，{len(gaps) - filled - replaced} 条仅保留出处")


def local_examples(rows, book, sources):
    weekly_path = ROOT / "data/weekly_exams.local.json"
    papers = defaultdict(list)
    if weekly_path.is_file():
        for group in json.loads(weekly_path.read_text(encoding="utf-8")):
            papers[group["year"], group["scope"]].append(group)
    lex = dictionary(sources / "ecdict.csv", book, {}, {})
    examples = {}
    gaps = []
    option_translations = defaultdict(set)
    checked = conflicts = 0
    for row in rows:
        word = row["单词"]
        ref = paper_reference(row.get("例句来源", ""))
        en, zh = row.get("例句", "").strip(), row.get("例句翻译", "").strip()
        text = english(en)
        if not ref or not zh or len(text.split()) < 2:
            continue
        entry = book[word]
        forms = sorted({english(form) for form in all_forms(entry, lex.get(word, {}))} - {""})
        if not any(f" {form} " in f" {text} " for form in forms):
            continue
        year, exam, section, location = SOURCE_PATTERN.fullmatch(row["例句来源"]).groups()
        scope = {"英语一":"eng1", "英一":"eng1", "英语二":"eng2", "英二":"eng2"}.get(exam, "unified")
        if re.fullmatch(r"T[1-4]", section):
            section = f"Text {section[1]}"
        section_id, label = section_link(section, location or "", int(year))
        candidates = [g for g in papers[int(year), scope] if g["section"] == section_id
                      or (section_id is None and label == "阅读" and g["section"].startswith("text"))]
        matching = None
        if candidates:
            matching = next((g for g in candidates
                             if f" {text} " in f" {english(original_text(g, location or ''))} "), None)
            if not matching:
                conflicts += 1
                continue
            checked += 1
        url = ref["url"]
        if ref["host"] == "得意英语":
            excerpt = quote(en.strip("… ").strip(), safe="").replace("-", "%2D")
            url += f"#:~:text={excerpt}"
        example = {"en": en, "zh": zh, "source": ref["source"], "url": url}
        if has_example_gap(example):
            gaps.append((entry["id"], example, matching, location or "", forms))
        else:
            examples[entry["id"]] = example
            option = re.search(r"第\s*(\d+)\s*题.*?\b([A-G])\s*选项", location or "")
            if matching and option and english(original_text(matching, location)) == text:
                option_translations[matching["id"], *option.groups(), text].add(zh)
    gap_free_examples(examples, gaps, option_translations)
    print(f"{len(examples)} 双语真题例句，原始候选中 {checked} 条已对照本地题组，{conflicts} 条定位不符已跳过")
    return examples


def write_index(path, entries):
    lines = [f"  {json.dumps(wid)}: {json.dumps(entry, ensure_ascii=False)}"
             for wid, entry in sorted(entries.items())]
    with path.open("w", encoding="utf-8", newline="\n") as file:
        file.write("{\n" + ",\n".join(lines) + "\n}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path,
                        default=Path(tempfile.gettempdir()) / "gpt-vocab-corpus")
    parser.add_argument("--local-examples", action="store_true", help="生成附加的本地双语真题例句")
    args = parser.parse_args()
    book = json.loads((ROOT / "data/book.json").read_text(encoding="utf-8"))
    ids = {row["word"]: row["id"] for row in book["entries"]}
    source = json.loads((args.sources / "netem.json").read_text(encoding="utf-8"))
    rows = next(iter(source.values()))
    if args.local_examples:
        by_word = {row["word"]: row for row in book["entries"]}
        extras = local_examples(rows, by_word, args.sources)
        write_index(ROOT / "data/exam_examples.local.json", extras)
        return
    entries = {}
    for row in rows:
        wid = ids[row["单词"]]
        reference = paper_reference(row.get("例句来源", ""))
        if reference:
            entries[wid] = {"exam_location": reference}
    for wid, excerpts in load_excerpts(ids).items():
        entries.setdefault(wid, {})["exam_examples"] = excerpts
    # One word per line keeps the generated index readable in version control.
    write_index(ROOT / "data/exam_references.json", entries)
    print(f"{len(entries)} 考研真题词条")


if __name__ == "__main__":
    main()
