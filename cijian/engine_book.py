"""Read the packaged word book and construct offline, single-answer exercises."""
from collections import defaultdict
import hashlib
import json
import random
import re
import secrets
import unicodedata
from pathlib import Path


EXAMPLE_GAP = re.compile(r"[_＿]{2,}")


def has_example_gap(example):
    return any(EXAMPLE_GAP.search(example.get(language, "")) for language in ("en", "zh"))


def _primary(entry):
    return next((sense for sense in entry["senses"] if sense.get("gloss")), {})


def gloss(entry):
    sense = _primary(entry)
    return " ".join(str(sense.get(k) or "").strip() for k in ("pos", "gloss")).strip()


def spelling_matches(answer, candidate, case_sensitive=False):
    def normalized(value):
        return " ".join(unicodedata.normalize("NFKC", value).replace("’", "'").split())

    answer, candidate = normalized(answer), normalized(candidate)
    return answer == candidate if case_sensitive else answer.casefold() == candidate.casefold()


def _meanings(entry):
    parts = set()
    for sense in entry["senses"]:
        for part in re.split(r"[；，、;,/（）()\[\]]", sense["gloss"]):
            value = re.sub(r"[\s.…]+", "", part)
            if value:
                parts.add(value)
    return parts


def _display_senses(entry, highlights):
    rows = defaultdict(list)
    for sense in entry["senses"]:
        rows[sense["pos"]].extend(part.strip() for part in sense["gloss"].split("；") if part.strip())
    marks = {}
    for level in ("key", "rare"):
        for pos, phrases in highlights.get(level, {}).items():
            senses = rows.setdefault(pos, [])
            for phrase in phrases:
                if phrase not in senses:
                    senses.append(phrase)
                marks[pos, phrase] = level
    return [{"pos": pos, "meanings": [{"text": phrase, "emphasis": marks.get((pos, phrase))}
                                      for phrase in phrases]}
            for pos, phrases in rows.items()]


class Book:
    def __init__(self, path):
        raw = Path(path).read_bytes()
        document = json.loads(raw)
        self.digest = hashlib.sha256(raw).hexdigest()
        self.meta = {key: document[key] for key in ("id", "title", "version")}
        self.meta["frequency_source"] = document.get("frequency_source", "")
        entries = document["entries"]
        self.entries = {entry["id"]: entry for entry in entries}
        if not entries or len(entries) != len(self.entries):
            raise ValueError("词包为空或含重复词条 ID")
        exam_path = Path(path).with_name("exam_references.json")
        if exam_path.is_file():
            exam_entries = json.loads(exam_path.read_text(encoding="utf-8"))
            for key, details in exam_entries.items():
                if key in self.entries:
                    self.entries[key].update(details)
                    if "exam_examples" in details:
                        self.entries[key]["exam_examples"] = [
                            ex for ex in details["exam_examples"] if not has_example_gap(ex)]
        local_examples = Path(path).with_name("exam_examples.local.json")
        if local_examples.is_file():
            for key, example in json.loads(local_examples.read_text(encoding="utf-8")).items():
                if key in self.entries and not has_example_gap(example):
                    examples = self.entries[key].setdefault("exam_examples", [])
                    if all(e["en"].strip("… .").casefold() != example["en"].strip("… .").casefold()
                           for e in examples):
                        examples.append(example)
        sense_path = Path(path).with_name("sense_highlights.json")
        if sense_path.is_file():
            highlights = json.loads(sense_path.read_text(encoding="utf-8"))
            for entry in entries:
                if entry["word"] in highlights:
                    entry["display_senses"] = _display_senses(entry, highlights[entry["word"]])
        self.ids = list(self.entries)
        self.word_ids = {e["word"]: e["id"] for e in entries}
        self.folded_ids = {}
        for word, word_id in self.word_ids.items():
            self.folded_ids.setdefault(word.casefold(), word_id)
        self.case_distinct = {word.casefold() for word in self.word_ids
                              if self.folded_ids[word.casefold()] != self.word_ids[word]}
        self.meanings = {key: _meanings(e) for key, e in self.entries.items()}
        self.by_pos = defaultdict(list)
        for key, entry in self.entries.items():
            self.by_pos[_primary(entry).get("pos", "")].append(key)
        bank_path = Path(path).with_name("confusable_options.json")
        bank = json.loads(bank_path.read_text(encoding="utf-8")) if bank_path.is_file() else {}
        self.similar_words = bank.get("groups", {})
        self.outside = {"outside:" + word: {"word": word, "senses": senses}
                        for word, senses in bank.get("outside", {}).items()}
        self.meanings.update((key, _meanings(entry)) for key, entry in self.outside.items())

    def exact_word_id(self, word):
        return self.word_ids.get(word) or self.folded_ids.get(word.casefold())

    def option_entry(self, key):
        return self.entries.get(key) or self.outside.get(key)

    def catalog_rows(self):
        for ordinal, (key, entry) in enumerate(self.entries.items()):
            definitions = " ".join(s["gloss"] for s in entry["senses"])
            yield (key, entry["word"], entry["word"].casefold(), entry["ipa"],
                   gloss(entry), definitions, entry.get("frequency"), ordinal)

    def recall_hint(self, key):
        entry = self.entries[key]
        return (entry.get("exam_examples") or entry["examples"])[0]["en"]

    def question(self, key, kind, confused=None, personal=()):
        entry = self.entries[key]
        cloze = entry["cloze"]
        word = entry["word"]
        if kind == "recall":
            return {"type": kind, "prompt": word, "hint": self.recall_hint(key), "options": [
                {"id": "known", "label": "认识", "word_id": key},
                {"id": "unknown", "label": "不认识", "word_id": key},
            ], "correct": "known"}
        if kind == "spelling":
            return {"type": kind, "prompt": "根据释义和语境拼写词头", "hint": cloze["text"],
                    "options": [], "correct": word, "case_sensitive": word.casefold() in self.case_distinct}
        rng = random.Random(secrets.randbits(64))
        correct_label = {"meaning": gloss(entry), "reverse": word, "distinguish": word, "cloze": cloze["answer"]}[kind]
        if kind == "meaning":
            prompt = f"选择 {word} 的中文释义"
        elif kind in {"reverse", "distinguish"}:
            prompt = f"选择对应的英文单词：{gloss(entry)}"
        else:
            prompt = cloze["text"]
        options = [(key, correct_label)]
        labels = {correct_label.casefold()}
        used_words = {word.casefold(), correct_label.casefold()}
        blocked_meanings = set(self.meanings[key])
        same_pos = self.by_pos[_primary(entry).get("pos", "")]

        def add_candidate(candidate):
            other = self.option_entry(candidate)
            if not other or (kind not in {"reverse", "distinguish"} and candidate not in self.entries):
                return
            other_word = other["word"].casefold()
            if kind == "meaning":
                label = gloss(other)
            elif kind == "cloze":
                label = other["cloze"]["answer"]
                if correct_label[:1].isupper() and label[:1].islower():
                    label = label[:1].upper() + label[1:]
            else:
                label = other["word"]
            if (candidate == key or other_word in used_words or label.casefold() in labels
                    or blocked_meanings.intersection(self.meanings[candidate])):
                return
            options.append((candidate, label))
            used_words.add(other_word)
            labels.add(label.casefold())
            blocked_meanings.update(self.meanings[candidate])

        def fill(candidates):
            for candidate in candidates:
                if len(options) == 4:
                    return
                add_candidate(candidate)

        similar = False
        if kind in {"reverse", "distinguish"}:
            group = [self.word_ids.get(other, "outside:" + other)
                     for other in self.similar_words.get(word, [])]
            fill(personal)
            if confused in group:
                fill([confused])
            fill(self.word_ids[other] for other in entry.get("similar_words", []) if other in self.word_ids)
            fill(group)
            if kind == "distinguish":
                if len(options) == 1:
                    return self.question(key, "meaning", confused)
                similar = True
            else:
                similar = len(options) == 4
        if kind != "distinguish":
            fill([confused])
            fill(self.word_ids[other] for other in entry.get("similar_words", []) if other in self.word_ids)
            fill(rng.sample(same_pos, min(32, len(same_pos))))
            fill(rng.sample(self.ids, min(64, len(self.ids))))
            fill(self.ids)
        if len(options) < 2:
            raise ValueError("词包中的可用干扰项不足")
        rng.shuffle(options)
        all_options = [
            {"id": chr(ord("a") + i), "label": label, "word_id": candidate}
            for i, (candidate, label) in enumerate(options)
        ]
        return {"prompt": prompt, "options": all_options, "type": kind, "similar": similar,
                "hint": cloze.get("zh", "") if kind == "cloze" else "",
                "correct": next(o["id"] for o in all_options if o["word_id"] == key)}
