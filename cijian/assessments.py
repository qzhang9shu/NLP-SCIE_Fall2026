"""Independent daily vocabulary tests and weekly past-paper practice."""
from datetime import date
import json
import re
import secrets
from pathlib import Path

from engine_book import gloss, spelling_matches


SCHEMA = """
CREATE TABLE IF NOT EXISTS assessments (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, period TEXT NOT NULL,
    paper TEXT NOT NULL, drafts TEXT NOT NULL DEFAULT '{}', result TEXT,
    UNIQUE(kind, period)
);
CREATE TABLE IF NOT EXISTS assessment_mistakes (
    run TEXT NOT NULL REFERENCES assessments(id), wid TEXT NOT NULL REFERENCES catalog(id),
    PRIMARY KEY (run, wid)
);
"""
KINDS = {"daily", "weekly"}
TYPE_NAMES = {"cloze": "选词填空", "spelling": "拼写", "distinguish": "易混词辨析"}
ENGLISH_WORD = re.compile(r"[a-z]+(?:['-][a-z]+)*")


def english(text):
    return " ".join(ENGLISH_WORD.findall(text.casefold().replace("’", "'")))


def forms(word, used_form):
    word = english(word)
    if " " in word:
        return {word}
    stem = word[:-1] if word.endswith("e") else word
    alternatives = {word, english(used_form), word + "s", word + "es", stem + "ing", stem + "ed"}
    if word.endswith("y"):
        alternatives.update({word[:-1] + "ies", word[:-1] + "ied"})
    return alternatives - {""}


def group_index(group, items):
    parts = [group["material"], *(o["label"] for o in group["shared"]), *(q["prompt"] for q in items),
             *(o["label"] for q in items for o in q["options"])]
    normalized = english(" ".join(parts))
    return set(normalized.split()), " " + normalized + " "


def contains(index, spellings):
    tokens, text = index
    return bool(spellings & tokens) or any(" " in form and f" {form} " in text for form in spellings)


class Assessments:
    def __init__(self, engine, tutor, bank_path):
        self.engine, self.tutor = engine, tutor
        path = Path(bank_path)
        self.groups = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        self.index = {g["id"]: group_index(g, g["items"]) for g in self.groups}
        self.forms = {wid: forms(entry["word"], entry["cloze"]["answer"])
                      for wid, entry in engine.book.entries.items()}
        with self.engine._connection() as c:
            c.executescript(SCHEMA)

    def _period(self, kind):
        day = self.engine._day()
        return day if kind == "daily" else self.engine._after(day, -date.fromisoformat(day).weekday())

    def status(self):
        with self.engine._tx() as c:
            status = {}
            for kind in sorted(KINDS):
                row = c.execute("SELECT id,result IS NOT NULL AS done FROM assessments WHERE kind=? AND period=?",
                                (kind, self._period(kind))).fetchone()
                status[kind] = dict(row) if row else None
            history = [dict(r) for r in c.execute(
                "SELECT id,kind,period FROM assessments WHERE result IS NOT NULL ORDER BY period DESC,rowid DESC LIMIT 20")]
        return {**status, "weekly_available": bool(self.groups), "history": history}

    def _rank(self, c):
        since = self.engine._after(self.engine._day(), -30)
        return c.execute("""
            WITH recent AS (
                SELECT wid,sum(CASE WHEN json_extract(answer,'$.correct')=0 THEN 1 ELSE 0 END) AS misses,
                       sum(coalesce(json_extract(answer,'$.hint_used'),0)) AS hints
                FROM questions WHERE day>=? AND answer IS NOT NULL GROUP BY wid
            ), test_errors AS (
                SELECT m.wid,count(*) AS misses FROM assessment_mistakes m JOIN assessments s ON s.id=m.run
                WHERE s.period>=? GROUP BY m.wid
            ), pairs AS (SELECT wid,count(*) AS n FROM personal_confusables GROUP BY wid)
            SELECT w.id,m.confused_id,w.word,
                   8*(m.weak_due IS NOT NULL)+8*(d.due IS NOT NULL)+
                   min(coalesce(r.misses,0),5)*4+min(coalesce(r.hints,0),4)*2+
                   min(coalesce(p.n,0),3)*3+min(coalesce(t.misses,0),4)*5+
                   min(max(m.wrong-m.correct,0),3) AS weakness
            FROM catalog w JOIN memory m ON m.id=w.id
            LEFT JOIN recent r ON r.wid=w.id LEFT JOIN test_errors t ON t.wid=w.id
            LEFT JOIN pairs p ON p.wid=w.id LEFT JOIN test_due d ON d.wid=w.id
            WHERE m.familiar=0
            ORDER BY weakness DESC,(m.stage='learned') DESC,w.frequency DESC,w.ordinal
        """, (since, since)).fetchall()

    def _daily(self, ranked, pairs):
        book = self.engine.book
        used, items = set(), []
        for kind, count in (("distinguish", 3), ("spelling", 3), ("cloze", 4)):
            found = []
            for row in sorted(ranked, key=lambda row: row["id"] in used):
                wid = row["id"]
                q = book.question(wid, kind, row["confused_id"], pairs.get(wid, ()))
                if q["type"] != kind:
                    continue
                q.update(word_id=wid, type_name=TYPE_NAMES[kind], source="本地词库",
                         explanation=gloss(book.entries[wid]))
                if kind in {"spelling", "distinguish"}:
                    q["definition"] = q["explanation"]
                found.append(q)
                used.add(wid)
                if len(found) == count:
                    break
            if len(found) != count:
                raise ValueError("当前词库中可用的测试词不足")
            items.extend(found)
        order = (6, 3, 0, 7, 4, 1, 8, 5, 2, 9)
        items = [items[i] for i in order]
        for index, item in enumerate(items, 1):
            item["id"] = str(index)
        inputs = {}
        for item in items:
            if item["type"] == "cloze":
                labels = {option["id"]: option["label"] for option in item["options"]}
                inputs[item["id"]] = {"answer": labels[item["correct"]], "choices": list(labels.values()),
                                       "meaning": item["explanation"]}
        ai, _ = self.tutor.test_json(
            "为每个题号原创一个英文考研风格的单句填空。返回以题号为键的对象，每题含 sentence、answer、valid_choices。"
            "sentence 中恰好一个 ____。逐个代入提供的选项，只有给定答案合适，valid_choices 是所有成立的选项数组。"
            "有歧义就省略该题。保留给定词形。", inputs)
        if isinstance(ai, dict):
            for item in items:
                number = item["id"]
                proposed = ai.get(number)
                if number not in inputs or not isinstance(proposed, dict):
                    continue
                answer = inputs[number]["answer"]
                sentence = proposed.get("sentence")
                if (isinstance(sentence, str) and 20 <= len(sentence) <= 350
                        and sentence.count("____") == 1 and not re.search(r"_{5,}", sentence)
                        and len(english(sentence).split()) >= 5
                        and proposed.get("answer") == answer and proposed.get("valid_choices") == [answer]
                        and " " + english(answer) + " " not in " " + english(sentence) + " "):
                    item.update(prompt=sentence, hint="", source="AI 原创")
        return {"items": items, "groups": [], "scope": None}

    def _weekly(self, ranked, scope, count):
        pool = [g for g in self.groups if scope == "mixed" or scope == g["scope"]
                or scope == "eng1" and g["scope"] == "unified"]
        if not pool:
            raise ValueError("当前卷别没有可用真题，请先导入本地题库")
        if len(pool) < count:
            raise ValueError("当前卷别的可用篇数不足，请选择较少篇数")
        book = self.engine.book
        focus = ranked[:110]
        weights = {r["id"]: r["weakness"] for r in focus}
        weighted = any(weights.values())
        candidates = {}
        matching = {}
        for row in focus:
            wid = row["id"]
            if not weighted or row["weakness"]:
                matching[wid] = self.forms[wid]
        for group in pool:
            hits = [wid for wid, spelling in matching.items() if contains(self.index[group["id"]], spelling)]
            candidates[group["id"]] = (group, hits)
        selected, covered = [], set()
        for _ in range(count):
            remaining = {key: pair for key, pair in candidates.items() if key not in selected}
            ordered = sorted(remaining, key=lambda key: (
                -sum(1 + weights[wid] for wid in remaining[key][1] if wid not in covered),
                -len(remaining[key][1]), -remaining[key][0]["year"], key))
            selected.append(ordered[0])
            covered.update(remaining[ordered[0]][1])
        shortlist = list(dict.fromkeys([*selected, *sorted(candidates, key=lambda key: (
            -sum(1 + weights[wid] for wid in candidates[key][1]), key))[:18]]))
        model, _ = self.tutor.test_json(
            "从候选真题中选择指定篇数，优先覆盖不同的薄弱词，再兼顾题型。返回篇章 ID 的 JSON 数组。",
            {"count": count, "groups": [{"id": key, "type": candidates[key][0]["label"],
                                         "matches": [book.entries[wid]["word"] for wid in candidates[key][1]]}
                                        for key in shortlist]})
        if (isinstance(model, list) and len(model) == count
                and all(isinstance(v, str) and v in shortlist for v in model) and len(set(model)) == count):
            model_hits = {wid for key in model for wid in candidates[key][1]}
            if sum(weights[wid] + 1 for wid in model_hits) >= sum(weights[wid] + 1 for wid in covered):
                selected = model
        groups, items = [], []
        for key in selected:
            group, hits = candidates[key]
            groups.append({k: v for k, v in group.items() if k != "items"})
            groups[-1]["matches"] = [{"id": wid, "word": book.entries[wid]["word"]} for wid in hits[:18]]
            items.extend({**q, "id": key + ":" + q["number"], "group": key} for q in group["items"])
        return {"groups": groups, "items": items, "scope": scope, "personalized": weighted}

    def start(self, kind, scope, count):
        if kind not in KINDS:
            raise ValueError("未知测试类型")
        period = self._period(kind)
        with self.engine._tx() as c:
            row = c.execute("SELECT * FROM assessments WHERE kind=? AND period=?", (kind, period)).fetchone()
            if row:
                return self._view(c, row)
            ranked = self._rank(c)
            pairs = {}
            for wid, other in c.execute("SELECT wid,other FROM personal_confusables ORDER BY rowid DESC"):
                pairs.setdefault(wid, []).append(other)
        # A long model request does not hold a SQLite write lock.
        eligible = {entry["id"] for entry in ranked}
        if kind == "daily":
            ranked += [{"id": wid, "confused_id": None} for wid in self.engine.book.ids if wid not in eligible]
        paper = self._daily(ranked, pairs) if kind == "daily" else self._weekly(ranked, scope, count)
        with self.engine._tx(True) as c:
            c.execute("INSERT OR IGNORE INTO assessments(id,kind,period,paper) VALUES (?,?,?,?)",
                      (secrets.token_urlsafe(15), kind, period, json.dumps(paper, ensure_ascii=False)))
            return self._view(c, c.execute("SELECT * FROM assessments WHERE kind=? AND period=?", (kind, period)).fetchone())

    @staticmethod
    def _row(c, ident):
        row = c.execute("SELECT * FROM assessments WHERE id=?", (ident,)).fetchone()
        if not row:
            raise KeyError(ident)
        return row

    def _view(self, c, row):
        paper = json.loads(row["paper"])
        drafts = json.loads(row["drafts"])
        result = json.loads(row["result"]) if row["result"] else None
        hidden = {"correct", "explanation", "word_id", "case_sensitive", "reference"}
        items = [{k: v for k, v in q.items() if k not in hidden and k != "options"} |
                 {"options": [{k: o[k] for k in ("id", "label")} for o in q["options"]]}
                 for q in paper["items"]]
        groups = [{k: v for k, v in group.items()
                   if result or k not in {"matches", "answer_url", "analysis_url", "analysis_label"}}
                  for group in paper["groups"]]
        if result:
            for item in paper["items"]:
                if item.get("word_id"):
                    wid = item["word_id"]
                    answer = result["items"][item["id"]]
                    other = self.engine._confusable_choice(item, wid, drafts.get(item["id"]))
                    answer.update(word_id=wid, can_collect=bool(other),
                                  confusable_collected=bool(other and self.engine._has_confusable(c, wid, other)))
            for group in groups:
                originals = [q for q in paper["items"] if q["group"] == group["id"]]
                if group["section"].startswith("text") and any(
                        result["items"][q["id"]]["correct"] is False for q in originals):
                    index = group_index(group, originals)
                    entries = self.engine.book.entries
                    related = sorted((wid for wid in self.forms if contains(index, self.forms[wid])),
                                     key=lambda wid: (entries[wid]["word"].casefold(), wid))
                    group["vocabulary"] = [{"id": wid, "word": entries[wid]["word"]} for wid in related]
        return {"id": row["id"], "period": row["period"], "kind": row["kind"],
                "scope": paper["scope"], "items": items, "groups": groups,
                "personalized": paper.get("personalized", True), "drafts": drafts,
                "result": result}

    def read(self, ident):
        with self.engine._tx() as c:
            return self._view(c, self._row(c, ident))

    def draft(self, ident, item_id, value):
        with self.engine._tx(True) as c:
            row = self._row(c, ident)
            if row["result"]:
                return self._view(c, row)
            item = next((q for q in json.loads(row["paper"])["items"] if q["id"] == item_id), None)
            if not item or (item["options"] and value not in {o["id"] for o in item["options"]}):
                raise ValueError("答案与当前试题不匹配")
            drafts = json.loads(row["drafts"])
            drafts[item_id] = value.strip()
            c.execute("UPDATE assessments SET drafts=? WHERE id=?", (json.dumps(drafts, ensure_ascii=False), ident))
            return {"saved": True}

    @staticmethod
    def _test_due(c, wid, due):
        c.execute("""
            INSERT INTO test_due(wid,due) SELECT id,? FROM memory WHERE id=? AND stage='learned' AND familiar=0
            ON CONFLICT(wid) DO UPDATE SET due=min(test_due.due,excluded.due)
        """, (due, wid))

    def submit(self, ident):
        with self.engine._tx(True) as c:
            row = self._row(c, ident)
            if row["result"]:
                return self._view(c, row)
            drafts = json.loads(row["drafts"])
            results = {}
            due = self.engine._after(self.engine._day())
            for item in json.loads(row["paper"])["items"]:
                key = item["id"]
                if not drafts.get(key):
                    raise ValueError("请完成全部题目再交卷")
                answer = drafts[key]
                if item["type"] == "translation":
                    results[key] = {"correct": None, "reference": item["reference"]}
                    continue
                correct = (spelling_matches(item["correct"], answer, item.get("case_sensitive", False))
                           if item["type"] == "spelling" else item["correct"] == answer)
                results[key] = {"correct": correct, "answer": item["correct"],
                                "explanation": item.get("explanation", "")}
                if not correct and item.get("word_id"):
                    wid = item["word_id"]
                    c.execute("INSERT OR IGNORE INTO assessment_mistakes(run,wid) VALUES (?,?)", (ident, wid))
                    self._test_due(c, wid, due)
            result = {"items": results, "correct": sum(x["correct"] is True for x in results.values()),
                      "graded": sum(x["correct"] is not None for x in results.values())}
            c.execute("UPDATE assessments SET result=? WHERE id=?", (json.dumps(result, ensure_ascii=False), ident))
            return self._view(c, self._row(c, ident))

    def mark(self, ident, item_id, wid=None, add=True):
        with self.engine._tx(True) as c:
            row = self._row(c, ident)
            if not row["result"] or json.loads(row["result"])["items"].get(item_id, {}).get("correct") is not False:
                raise ValueError("请从测试错题中标记")
            paper = json.loads(row["paper"])
            item = next(q for q in paper["items"] if q["id"] == item_id)
            if row["kind"] == "daily":
                return self.engine._collect_confusable(c, item, item["word_id"], json.loads(row["drafts"])[item_id], add)
            else:
                group = next(g for g in paper["groups"] if g["id"] == item["group"])
                originals = [q for q in paper["items"] if q["group"] == group["id"]]
                if (not group["section"].startswith("text") or wid not in self.forms
                        or not contains(group_index(group, originals), self.forms[wid])):
                    raise ValueError("请从这篇真题中选择要复习的词")
                c.execute("INSERT OR IGNORE INTO assessment_mistakes(run,wid) VALUES (?,?)", (ident, wid))
                self._test_due(c, wid, self.engine._after(self.engine._day()))
            return {"ok": True}

    def translation(self, ident, item_id, assessment=None):
        with self.engine._tx(True) as c:
            row = self._row(c, ident)
            if not row["result"]:
                raise ValueError("请先交卷")
            result = json.loads(row["result"])
            entry = result["items"].get(item_id)
            if not entry or entry["correct"] is not None:
                raise ValueError("请选择一道翻译题")
            if assessment is not None:
                entry["self_assessment"] = assessment
                c.execute("UPDATE assessments SET result=? WHERE id=?", (json.dumps(result, ensure_ascii=False), ident))
                return {"ok": True}
            paper = json.loads(row["paper"])
            item = next(q for q in paper["items"] if q["id"] == item_id)
            group = next(g for g in paper["groups"] if g["id"] == item["group"])
            prompt = group["material"] if item["prompt"] == "将上方全文译成中文" else item["prompt"]
            draft = json.loads(row["drafts"])[item_id]
        feedback, mode = self.tutor.test_json(
            "对英译汉给简短中文反馈，指出漏译、误译或表达可改进之处。以 JSON 对象 feedback 返回。"
            "不打官方分数。", {"原文": prompt, "参考译文": entry["reference"], "作答": draft})
        return {"mode": mode, "feedback": feedback.get("feedback", "") if isinstance(feedback, dict) else ""}
