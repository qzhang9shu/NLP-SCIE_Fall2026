"""Translation exercises integrated with the active study session."""
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
import json
import re
import random

from .diagnosis import DAILY_COUNT, Translations, sentence_key, usable_quiz

translation_api = APIRouter(prefix="/api/translations")
SAMPLE = "Not all measures are effective."
REFERENCE = "并非所有措施都有效。"


def questions(book, groups):
    cards = {"intro": dict(en=SAMPLE, zh=REFERENCE, label="measure", exam=False)}
    for item in book.entries.values():
        for ex in item.get("exam_examples", []) + item["examples"]:
            en = ex["en"].strip()
            if (ex.get("zh") and re.search(r"[.!?][’”')\"]?$", en)
                    and 3 <= len(en.split()) <= 65 and not re.search(r"_{2,}", en)):
                cards.setdefault(sentence_key(en, ex["zh"]), dict(
                    en=en, zh=ex["zh"], label=item["word"], exam=False, source=ex.get("source","")))
    if groups:
        for group in reversed(groups):
            for q in group["items"]:
                if q["type"] != "translation":
                    continue
                full = group["scope"] == "eng2"
                paper = {"eng1":"英语一","eng2":"英语二"}.get(group["scope"],"英语")
                key = group["id"] + ":" + q["number"]
                cards[key] = dict(en=group["material"] if full else q["prompt"], zh=q["reference"],
                    context="" if full else group["material"], maximum=15 if full else 2, exam=True,
                    label=f'{group["year"]} {paper} · 第 {q["number"]} 题')
    return cards


class DailyAnswer(BaseModel):
    day: str
    key: str
    draft: str = Field(min_length=1, max_length=4000)


class Trial(BaseModel):
    day: str | None = None
    key: str = ""
    draft: str | None = Field(default=None, max_length=4000)
    parent: str | None = None
    en: str = Field(default="",max_length=600)


class Action(BaseModel):
    revision: str
    index: int = Field(ge=0)
    choice: str = Field(default="",max_length=900)


class Review(BaseModel):
    token: str
    choice: str = Field(max_length=900)


class TranslationPractice(Translations):
    def __init__(self, engine, tutor, groups):
        super().__init__(engine, tutor)
        self.cards = questions(engine.book, groups)
        self.exams = [dict(key=k, label=v["label"]) for k,v in self.cards.items() if v["exam"]]
        self.singles = [k for k,v in self.cards.items() if not v["exam"]]


    def _pick(self, c, day):
        engine = self.engine
        if c.execute("SELECT 1 FROM days WHERE day=?", (day,)).fetchone():
            words = [r[0] for r in c.execute(
                "SELECT wid FROM tasks WHERE day=? AND outcome NOT IN ('removed','deferred') "
                "ORDER BY mode, position", (day,))]
        else:
            goal = int(engine._setting(c, "goal", 10))
            words = [r[0] for mode in ("learn", "review") for r in engine._candidates(c, mode, day, goal)]
        focus = {engine.book.entries[wid]["word"].casefold() for wid in words if wid in engine.book.entries}
        focus.update(row[0] for row in c.execute("SELECT lemma FROM sense_reviews WHERE done IS NULL"))
        recent = {self.cards[row[0]]["en"] for row in c.execute(
            "SELECT source FROM translation_days WHERE day>=?", (engine._after(day,-14),)) if row[0] in self.cards}
        # Elliptical paper excerpts can be useful for lookup but lack context for translation.
        pool = [key for key in self.singles
                if 5 <= len((en := self.cards[key]["en"]).split()) <= 35
                and re.match(r"""^["'“‘(]?[A-Z]""", en)
                and not re.search(r"…|\.{2,}|^(?:\(?[A-D][.)\]]\s)", en)]
        random.Random(day).shuffle(pool)
        def priority(key):
            card = self.cards[key]
            return (card["en"] in recent, card["label"].casefold() not in focus,
                    not 6 <= len(card["en"].split()) <= 24)
        chosen, seen, labels = [], set(), set()
        ordered = sorted(pool, key=priority)
        for distinct in (True, False):
            for key in ordered:
                card = self.cards[key]
                if card["en"] in seen or (distinct and card["label"] in labels):
                    continue
                chosen.append(key)
                seen.add(card["en"])
                labels.add(card["label"])
                if len(chosen) == DAILY_COUNT:
                    return chosen
        raise ValueError("没有足够的完整双语例句，请检查词库。")

    def daily(self):
        with self.engine._tx(True) as c:
            day = self.engine._day()
            if not c.execute("SELECT 1 FROM translation_days WHERE day=?", (day,)).fetchone():
                c.executemany("INSERT INTO translation_days(day,position,source) VALUES(?,?,?)",
                              [(day, i, key) for i, key in enumerate(self._pick(c,day))])
            items = [dict(self.cards[r["source"]], key=r["source"], day=day, draft=r["draft"], method=r["method"])
                     for r in c.execute("SELECT * FROM translation_days WHERE day=? ORDER BY position", (day,))]
            return dict(day=day, items=items)


@translation_api.get("/daily")
def daily(request: Request):
    return request.app.state.translation.daily()


@translation_api.post("/daily/self")
def self_assess(body: DailyAnswer, request: Request):
    service = request.app.state.translation
    with service.engine._tx(True) as c:
        service.complete(c, body.day, body.key, body.draft, "self")
    return {"ok":True}


@translation_api.get("/menu")
def menu(request: Request):
    state = request.app.state
    config = state.model_settings
    return dict(exams=state.translation.exams, model=config.public(config.current()))


@translation_api.get("/sentence")
def sentence(request: Request, key: str = "", word: str = "", offset: int = 0):
    service = request.app.state.translation
    cards = service.cards
    if key:
        if key not in cards:
            raise ValueError("未找到这道题。")
        return dict(key=key, **cards[key])
    word = word.strip().casefold()
    matches = [k for k in service.singles if cards[k]["label"].casefold()==word] if word else service.singles
    if not matches:
        raise ValueError("没有找到该词的完整例句，请尝试英文原形。")
    key = matches[offset % len(matches)]
    return dict(key=key, count=len(matches), **cards[key])


@translation_api.post("/trial")
def trial(body: Trial, request: Request):
    service = request.app.state.translation
    if body.parent:
        return service.extra(body.parent, body.en, body.draft)
    if body.key not in service.cards:
        raise ValueError("请选择有效题目。")
    item = service.cards[body.key]
    if body.draft is None:
        feedback = service.latest(body.key)
        if body.day and feedback and feedback.get("day") != body.day:
            return None
        return feedback
    if body.day:
        with service.engine._tx() as c:
            if body.day != service.engine._day() or not c.execute(
                    "SELECT 1 FROM translation_days WHERE day=? AND source=?", (body.day,body.key)).fetchone():
                raise ValueError("今日题目已变更，请重新进入每日翻译练习。")
    return service.grade(body.key, item["en"], item["zh"], body.draft,
                         item.get("context",""), item.get("maximum",0), day=body.day)


@translation_api.post("/quiz")
def generate_quiz(body: Action, request: Request):
    return request.app.state.translation.generate_quiz(body.revision, body.index)


@translation_api.post("/verify")
def verify(body: Action, request: Request):
    return request.app.state.translation.verify(body.revision, body.index, body.choice)


@translation_api.post("/retry")
def retry(body: Action, request: Request):
    return request.app.state.translation.retry(body.revision, body.index)


@translation_api.get("/records")
def records(request: Request):
    service = request.app.state.translation
    engine = service.engine
    with engine._tx() as c:
        words = [dict(r, word_id=engine.book.exact_word_id(r["lemma"]))
                 for r in c.execute("SELECT lemma,sense,due,done FROM sense_reviews "
                                    "ORDER BY done IS NOT NULL, due DESC, rowid DESC")]
        items = []
        for key, raw in c.execute("SELECT source,body FROM translation_latest ORDER BY rowid DESC"):
            if key not in service.cards:
                continue
            data = json.loads(raw)
            card = service.cards[key]
            pending = [e["span"] for e in data["errors"] if usable_quiz(e.get("quiz")) and not e["quiz"].get("status")]
            items.append(dict(key=key, label=card["label"], exam=card["exam"], en=data["en"][:120],
                              summary=data["summary"], pending=pending))
    return dict(today=engine._day(), words=words, items=items)


@translation_api.post("/review")
def review(body: Review, request: Request):
    return request.app.state.translation.review(body.token,body.choice)
