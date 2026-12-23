"""Transactional, local-only vocabulary practice and learning memory."""
from contextlib import contextmanager
from translation_window import diagnosis
from datetime import date, timedelta
import json
from pathlib import Path
import secrets
import sqlite3

from engine_book import EXAMPLE_GAP, Book, gloss, spelling_matches
from lexicon import EXTRA, Lexicon, dictionary_senses, normalize_term


SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS catalog (
    id TEXT PRIMARY KEY, word TEXT NOT NULL, folded TEXT NOT NULL, ipa TEXT NOT NULL,
    gloss TEXT NOT NULL, search_text TEXT NOT NULL, frequency INTEGER, ordinal INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS catalog_alphabet ON catalog(folded, word);
CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY REFERENCES catalog(id), stage TEXT NOT NULL DEFAULT 'new',
    streak INTEGER NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0,
    familiar INTEGER NOT NULL DEFAULT 0, due TEXT, weak_due TEXT, weak_order INTEGER, not_before TEXT,
    correct INTEGER NOT NULL DEFAULT 0, wrong INTEGER NOT NULL DEFAULT 0,
    last_error_type TEXT, confused_id TEXT, interval_index INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS days (
    day TEXT PRIMARY KEY, goal INTEGER NOT NULL, checked INTEGER NOT NULL DEFAULT 0,
    celebrated INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tasks (
    day TEXT NOT NULL REFERENCES days(day), mode TEXT NOT NULL, wid TEXT NOT NULL REFERENCES catalog(id),
    batch INTEGER NOT NULL, position INTEGER NOT NULL, outcome TEXT NOT NULL DEFAULT 'pending',
    had_error INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day,mode,wid)
);
CREATE INDEX IF NOT EXISTS task_queue ON tasks(day,mode,outcome,batch,position);
CREATE TABLE IF NOT EXISTS questions (
    token TEXT PRIMARY KEY, day TEXT NOT NULL, mode TEXT NOT NULL, wid TEXT NOT NULL,
    item TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, answer TEXT, selected TEXT,
    attempted_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS active_question ON questions(day,mode) WHERE active=1;
CREATE INDEX IF NOT EXISTS question_history ON questions(wid,attempted_at);
CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY, wid TEXT REFERENCES catalog(id), body TEXT NOT NULL, weak INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS extra_words (
    id TEXT PRIMARY KEY, entry TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS note_words (
    note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    word_id TEXT NOT NULL, weak INTEGER NOT NULL DEFAULT 0, position INTEGER NOT NULL,
    PRIMARY KEY (note_id,word_id)
);
CREATE INDEX IF NOT EXISTS notes_by_word ON note_words(word_id,weak);
CREATE TABLE IF NOT EXISTS notebooks (
    id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS notebook_words (
    notebook_id TEXT NOT NULL REFERENCES notebooks(id), word_id TEXT NOT NULL,
    PRIMARY KEY (notebook_id,word_id)
);
CREATE TABLE IF NOT EXISTS personal_confusables (
    wid TEXT NOT NULL REFERENCES catalog(id), other TEXT NOT NULL,
    PRIMARY KEY (wid,other)
);
CREATE TABLE IF NOT EXISTS test_due (
    wid TEXT PRIMARY KEY REFERENCES catalog(id), due TEXT NOT NULL
);
"""
LEARN_TYPES = ("recall", "distinguish", "spelling")
LEARN_GAPS = (2, 2, 5)
INTERVALS = (1, 2, 4, 7, 15, 30, 60)
WORDS_PER_PAGE = 30


class Engine:
    def __init__(self, db_path, book_path, today=None):
        self.book = Book(book_path)
        self.lexicon = Lexicon(Path(book_path).with_name("lookup.local.sqlite3"))
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = today or date.today
        with self._connection() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA + diagnosis.SCHEMA)
            c.execute("BEGIN IMMEDIATE")
            if "weak_order" not in {r["name"] for r in c.execute("PRAGMA table_info(memory)")}:
                c.execute("ALTER TABLE memory ADD COLUMN weak_order INTEGER")
            if self._setting(c, "pack_digest", "") != self.book.digest:
                c.executemany("""
                    INSERT INTO catalog VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                    word=excluded.word,folded=excluded.folded,ipa=excluded.ipa,gloss=excluded.gloss,
                    search_text=excluded.search_text,frequency=excluded.frequency,ordinal=excluded.ordinal
                """, self.book.catalog_rows())
                c.execute("INSERT OR IGNORE INTO memory(id) SELECT id FROM catalog")
                self._set(c, "pack_digest", self.book.digest)
            if self._setting(c, "note_links", "") != "1":
                c.execute("INSERT OR IGNORE INTO note_words SELECT id,wid,weak,0 FROM notes WHERE wid IS NOT NULL")
                self._set(c, "note_links", "1")
            c.commit()

    @contextmanager
    def _connection(self):
        c = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
        finally:
            c.close()

    @contextmanager
    def _tx(self, write=False):
        with self._connection() as c:
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield c
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def _day(self):
        day = self.clock()
        return day.isoformat() if isinstance(day, date) else str(day)

    @staticmethod
    def _after(day, count=1):
        return (date.fromisoformat(day) + timedelta(days=count)).isoformat()

    @staticmethod
    def _setting(c, key, fallback):
        row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row[0] if row else fallback

    @staticmethod
    def _set(c, key, value):
        c.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, str(value)))

    def _require_word(self, wid):
        if wid not in self.book.entries:
            raise KeyError("没有找到这个词条")

    def _candidates(self, c, mode, day, goal):
        if mode == "learn":
            return c.execute("""
                SELECT m.id FROM memory m JOIN catalog w ON w.id=m.id
                WHERE m.familiar=0 AND m.stage IN ('new','learning')
                AND (m.not_before IS NULL OR m.not_before<=?)
                AND (m.weak_due IS NULL OR m.weak_due<=?)
                ORDER BY CASE WHEN m.weak_due<=? THEN 0 WHEN m.stage='learning' THEN 1 ELSE 2 END,
                CASE WHEN m.weak_due<=? THEN m.weak_due END, m.weak_order, w.frequency DESC, w.ordinal LIMIT ?
            """, (day, day, day, day, goal)).fetchall()
        return c.execute("""
            SELECT m.id FROM memory m JOIN catalog w ON m.id=w.id LEFT JOIN test_due d ON d.wid=m.id
            WHERE m.familiar=0 AND m.stage='learned' AND (m.due<=? OR m.weak_due<=? OR d.due<=?)
            ORDER BY CASE WHEN m.weak_due<=? OR d.due<=? THEN 0 ELSE 1 END, m.wrong DESC, m.due, w.ordinal
        """, (day, day, day, day, day)).fetchall()

    def _lock_day(self, c, day):
        if c.execute("SELECT 1 FROM days WHERE day=?", (day,)).fetchone():
            return
        goal = int(self._setting(c, "goal", 10))
        c.execute("INSERT INTO days(day,goal) VALUES (?,?)", (day, goal))
        for mode in ("learn", "review"):
            candidates = self._candidates(c, mode, day, goal)
            c.executemany("INSERT INTO tasks(day,mode,wid,batch,position) VALUES (?,?,?,1,?)",
                          ((day, mode, row[0], pos) for pos, row in enumerate(candidates)))
        c.execute("UPDATE questions SET active=0 WHERE active=1 AND day<>?", (day,))

    @staticmethod
    def _counts(c, day):
        result = dict(learn_done=0, learn_total=0, review_done=0, review_total=0,
                      marked=0, learned=0, reviewed=0)
        for mode, outcome, n in c.execute("""
            SELECT mode,outcome,count(*) FROM tasks WHERE day=? AND outcome NOT IN ('removed','deferred')
            GROUP BY mode,outcome
        """, (day,)):
            result[mode + "_total"] += n
            if outcome != "pending":
                result[mode + "_done"] += n
                result[outcome] += n
        done = c.execute("SELECT count(*) FROM sense_reviews WHERE done=?", (day,)).fetchone()[0]
        pending = c.execute("SELECT count(*) FROM sense_reviews WHERE done IS NULL AND due<=?", (day,)).fetchone()[0]
        result["review_total"] += done + pending
        result["review_done"] += done
        result["reviewed"] += done
        return result

    def _checkin(self, c, day):
        state = c.execute("SELECT celebrated FROM days WHERE day=?", (day,)).fetchone()
        if not state:
            return False
        counts = self._counts(c, day)
        total = counts["learn_total"] + counts["review_total"]
        complete = total > 0 and total == counts["learn_done"] + counts["review_done"]
        first = complete and not state["celebrated"]
        c.execute("UPDATE days SET checked=?,celebrated=max(celebrated,?) WHERE day=?",
                  (int(complete), int(first), day))
        return bool(first)

    def _home(self, c, day):
        state = c.execute("SELECT goal,checked FROM days WHERE day=?", (day,)).fetchone()
        counts = self._counts(c, day)
        goal = state["goal"] if state else int(self._setting(c, "goal", 10))
        if not state:
            for mode in ("learn", "review"):
                counts[mode + "_total"] += len(self._candidates(c, mode, day, goal))
        checked_days = {r[0] for r in c.execute("SELECT day FROM days WHERE checked=1 AND day<=?", (day,))}
        run_day = day if day in checked_days else self._after(day, -1)
        streak = 0
        while run_day in checked_days:
            streak += 1
            run_day = self._after(run_day, -1)
        translations = c.execute("SELECT count(*) FROM sense_reviews WHERE done IS NULL").fetchone()[0]
        daily_done = c.execute("SELECT count(*) FROM translation_days WHERE day=? AND method IS NOT NULL",
                               (day,)).fetchone()[0]
        return {**counts, "translation_done": daily_done, "translation_total": diagnosis.DAILY_COUNT,
                "translation_pending": translations, "date": day, "goal": goal, "locked": bool(state),
                "checked": bool(state and state["checked"]), "streak": streak,
                "book_id": self.book.meta["id"], "book_title": self.book.meta["title"]}

    def home(self):
        with self._tx() as c:
            return self._home(c, self._day())

    def set_goal(self, goal):
        if type(goal) is not int or not 0 <= goal <= 50:
            raise ValueError("新词目标应为 0–50 之间的整数")
        with self._tx(True) as c:
            day = self._day()
            self._set(c, "goal", goal)
            changed = c.execute("UPDATE days SET goal=? WHERE day=?", (goal, day)).rowcount
            if changed:
                self._resize_learn(c, day, goal)
            first = self._checkin(c, day) if changed else False
            return {**self._home(c, day), "celebrate": first}

    def _resize_learn(self, c, day, goal):
        counts = self._counts(c, day)
        capacity = max(0, goal - counts["learn_done"])
        pending = [row[0] for row in c.execute("""
            SELECT t.wid FROM tasks t
            WHERE t.day=? AND t.mode='learn' AND t.outcome='pending'
            ORDER BY EXISTS(SELECT 1 FROM questions q WHERE q.day=t.day AND q.mode=t.mode
                             AND q.wid=t.wid AND q.active=1) DESC,
                     EXISTS(SELECT 1 FROM questions q WHERE q.day=t.day AND q.mode=t.mode
                             AND q.wid=t.wid AND q.answer IS NOT NULL) DESC, t.position
        """, (day,))]
        for wid in pending[capacity:]:
            c.execute("UPDATE tasks SET outcome='deferred' WHERE day=? AND mode='learn' AND wid=?", (day, wid))
            c.execute("UPDATE questions SET active=0 WHERE day=? AND mode='learn' AND wid=? AND active=1", (day, wid))
        limit = capacity - len(pending)
        if limit <= 0:
            return
        existing = dict(c.execute("SELECT wid,outcome FROM tasks WHERE day=? AND mode='learn'", (day,)))
        position = c.execute("SELECT coalesce(max(position),-1)+1 FROM tasks WHERE day=? AND mode='learn'", (day,)).fetchone()[0]
        for (wid,) in self._candidates(c, "learn", day, goal + len(existing)):
            if wid in existing and existing[wid] != "deferred":
                continue
            c.execute("""
                INSERT INTO tasks(day,mode,wid,batch,position) VALUES (?,'learn',?,1,?)
                ON CONFLICT(day,mode,wid) DO UPDATE SET outcome='pending',position=excluded.position
            """, (day, wid, position))
            limit -= 1
            position += 1
            if not limit:
                break

    def books(self):
        return {"books": [{**self.book.meta, "total": len(self.book.entries), "active": True}]}

    @staticmethod
    def _vocabulary_ref(entry, source):
        ref = {key: entry.get(key, "") for key in ("id", "word", "ipa", "senses")}
        if "display_senses" in entry:
            ref["display_senses"] = entry["display_senses"]
        return {**ref, "source": source}

    def lookup_reference(self, term):
        word = normalize_term(term)
        if not word:
            raise ValueError("请输入一个英文单词或词组")
        known = self.book.exact_word_id(word)
        if known:
            return self._vocabulary_ref(self.book.entries[known], "book")
        local = self.lexicon.find(word)
        if local:
            canonical = local["word"]
            known = self.book.exact_word_id(canonical)
            if known:
                return self._vocabulary_ref(self.book.entries[known], "book")
            return {"id": EXTRA + canonical.casefold(), "word": canonical, "ipa": local["ipa"],
                    "senses": dictionary_senses(local["definition"]), "source": "dictionary"}
        outside = self.book.outside.get("outside:" + word.casefold())
        if outside:
            return self._vocabulary_ref({**outside,"id":EXTRA + word.casefold()}, "dictionary")
        with self._tx() as c:
            return self._reference(c, EXTRA + word.casefold()) | {"selected_word": word}

    def _reference(self, c, wid):
        if wid in self.book.entries:
            return self._vocabulary_ref(self.book.entries[wid], "book")
        if not wid.startswith(EXTRA) or normalize_term(wid[len(EXTRA):]).casefold() != wid[len(EXTRA):]:
            raise KeyError(wid)
        row = c.execute("SELECT entry FROM extra_words WHERE id=?", (wid,)).fetchone()
        if row:
            return json.loads(row["entry"])
        word = wid[len(EXTRA):]
        if not word:
            raise KeyError(wid)
        local = self.lexicon.find(word)
        outside = self.book.outside.get("outside:" + word)
        if local and local["word"].casefold() == word:
            return {"id": wid, "word": local["word"], "ipa": local["ipa"],
                    "senses": dictionary_senses(local["definition"]), "source": "dictionary"}
        if outside:
            return self._vocabulary_ref({**outside,"id":wid}, "dictionary")
        return {"id": wid, "word": word, "ipa": "", "senses": [], "source": "missing"}

    def cache_lookup(self, entry):
        if entry["id"] in self.book.entries:
            return
        compact = {key: entry[key] for key in ("id","word","ipa","senses","source","lemma") if key in entry}
        with self._tx(True) as c:
            c.execute("INSERT INTO extra_words VALUES (?,?) ON CONFLICT(id) DO UPDATE SET entry=excluded.entry "
                      "WHERE json_extract(extra_words.entry,'$.source')='missing' "
                      "OR json_extract(excluded.entry,'$.source')!='missing'",
                      (entry["id"], json.dumps(compact, ensure_ascii=False)))

    def reference(self, wid):
        with self._tx() as c:
            return self._reference(c, wid)

    def search_references(self, term):
        term = term.strip()
        if not term:
            return {"items": []}
        results = {}
        if normalize_term(term):
            entry = self.lookup_reference(term)
            if entry["source"] != "missing":
                results[entry["id"]] = entry
        for row in self.words(q=term, sort="alpha")["items"][:9]:
            results.setdefault(row["id"], self._vocabulary_ref(self.book.entries[row["id"]], "book"))
        with self._tx() as c:
            for (entry,) in c.execute("SELECT entry FROM extra_words WHERE instr(id,?)=3 ORDER BY id LIMIT 8",
                                      (term.casefold(),)):
                entry = json.loads(entry)
                results.setdefault(entry["id"], entry)
        return {"items": list(results.values())[:10]}

    def notebooks(self, word_id=None):
        with self._tx() as c:
            return {"items": [dict(row) for row in c.execute("""
                SELECT n.id,n.name,count(w.word_id) AS total,coalesce(max(w.word_id=?),0) AS contains_word
                FROM notebooks n LEFT JOIN notebook_words w ON n.id=w.notebook_id GROUP BY n.id ORDER BY n.rowid
            """, (word_id,))]}

    def _put_notebook_word(self, c, notebook_id, word_id):
        if not c.execute("SELECT 1 FROM notebooks WHERE id=?", (notebook_id,)).fetchone():
            raise KeyError(notebook_id)
        self._reference(c, word_id)
        c.execute("INSERT OR IGNORE INTO notebook_words VALUES (?,?)", (notebook_id, word_id))

    def create_notebook(self, name, word_id=None):
        name = " ".join(name.split())
        if not name or len(name) > 40:
            raise ValueError("单词本名称须为 1–40 字")
        with self._tx(True) as c:
            if c.execute("SELECT 1 FROM notebooks WHERE name=? COLLATE NOCASE", (name,)).fetchone():
                raise ValueError("已有同名的单词本")
            ident = secrets.token_urlsafe(12)
            c.execute("INSERT INTO notebooks VALUES (?,?)", (ident, name))
            if word_id:
                self._put_notebook_word(c, ident, word_id)
            return {"id": ident, "name": name}

    def notebook(self, notebook_id):
        with self._tx() as c:
            row = c.execute("SELECT id,name FROM notebooks WHERE id=?", (notebook_id,)).fetchone()
            if not row:
                raise KeyError(notebook_id)
            items = [self._reference(c, wid) for (wid,) in c.execute(
                "SELECT word_id FROM notebook_words WHERE notebook_id=? ORDER BY rowid DESC", (notebook_id,))]
            return {**dict(row), "items": items}

    def change_notebook(self, notebook_id, word_id, add):
        with self._tx(True) as c:
            if add:
                self._put_notebook_word(c, notebook_id, word_id)
            else:
                c.execute("DELETE FROM notebook_words WHERE notebook_id=? AND word_id=?", (notebook_id,word_id))
            total = c.execute("SELECT count(*) FROM notebook_words WHERE notebook_id=?", (notebook_id,)).fetchone()[0]
            return {"ok": True, "contains_word": add, "total": total}

    def select_book(self, book_id):
        if book_id != self.book.meta["id"]:
            raise KeyError("没有找到这本词书")
        with self._tx(True) as c:
            self._set(c, "active_book", book_id)
            return self._home(c, self._day())

    @staticmethod
    def _catalog_filter(q, status, sort):
        if status not in {"all", "new", "learning", "learned", "familiar"} or sort not in {"frequency", "alpha"}:
            raise ValueError("词表筛选或排序方式无效")
        filters = ["1=1"]
        params = []
        search = q.strip().casefold()
        if search:
            filters.append("(instr(w.folded,?)>0 OR instr(w.search_text,?)>0)")
            params += [search, search]
        if status == "familiar":
            filters.append("m.familiar=1")
        elif status != "all":
            filters.append("m.familiar=0 AND m.stage=?")
            params.append(status)
        conditions = " AND ".join(filters)
        order = "w.folded,w.word" if sort == "alpha" else "w.frequency DESC,w.ordinal"
        return conditions, params, order

    def words(self, q="", status="all", sort="frequency", page=1):
        conditions, params, order = self._catalog_filter(q, status, sort)
        where = " FROM catalog w JOIN memory m ON w.id=m.id WHERE " + conditions
        with self._tx() as c:
            total = c.execute("SELECT count(*)" + where, params).fetchone()[0]
            pages = max(1, (total + WORDS_PER_PAGE - 1) // WORDS_PER_PAGE)
            page = max(1, min(int(page), pages))
            rows = c.execute("SELECT w.id,w.word,w.ipa,w.gloss,CASE WHEN m.familiar=1 "
                             "THEN 'familiar' ELSE m.stage END AS status" + where +
                             " ORDER BY " + order + " LIMIT ? OFFSET ?",
                             [*params, WORDS_PER_PAGE, (page - 1) * WORDS_PER_PAGE])
            return {"items": [dict(row) for row in rows], "page": page, "pages": pages, "total": total}

    def _neighbors(self, c, wid, q, status, sort):
        conditions, params, order = self._catalog_filter(q, status, sort)
        # Include the open card as a pivot if its status changed while browsing.
        rows = c.execute(f"""
            WITH ranked AS (
                SELECT w.id, w.word, ({conditions}) AS matches,
                       row_number() OVER (ORDER BY {order}) AS position
                FROM catalog w JOIN memory m ON w.id=m.id
                WHERE ({conditions}) OR w.id=?
            )
            SELECT neighbor.id, neighbor.word, neighbor.position - current.position AS offset,
                   neighbor.position - (current.matches=0 AND neighbor.position>current.position) AS list_position
            FROM ranked current JOIN ranked neighbor
                 ON neighbor.position BETWEEN current.position-1 AND current.position+1
            WHERE current.id=? AND neighbor.matches=1
        """, [*params, *params, wid, wid])
        labels = {-1: "previous", 0: "current", 1: "next"}
        return {labels[row["offset"]]: {
                    "id": row["id"], "word": row["word"],
                    "page": (row["list_position"] - 1) // WORDS_PER_PAGE + 1,
                } for row in rows}

    def _notes(self, c, wid=None):
        clause = " WHERE EXISTS (SELECT 1 FROM note_words l WHERE l.note_id=n.id AND l.word_id=?)" if wid else ""
        rows = c.execute("SELECT n.id,n.body,l.word_id,l.weak FROM notes n LEFT JOIN note_words l ON l.note_id=n.id"
                         + clause + " ORDER BY n.rowid DESC,l.position", (wid,) if wid else ())
        notes = {}
        for row in rows:
            note = notes.setdefault(row["id"], {"id": row["id"], "body": row["body"], "words": []})
            if row["word_id"]:
                ref = self._reference(c, row["word_id"])
                note["words"].append({"id": ref["id"], "word": ref["word"], "weak": bool(row["weak"]),
                                      "can_flag": ref["source"] == "book"})
        for note in notes.values():
            primary = note["words"][0] if note["words"] else {}
            note.update(word_id=primary.get("id"), word=primary.get("word"),
                        weak=any(w["weak"] for w in note["words"]))
        return list(notes.values())

    def notes(self):
        with self._tx() as c:
            return {"items": self._notes(c)}

    def _word(self, c, wid):
        self._require_word(wid)
        m = c.execute("SELECT * FROM memory WHERE id=?", (wid,)).fetchone()
        errors = c.execute("SELECT day,answer FROM questions WHERE wid=? AND answer IS NOT NULL "
                           "AND json_extract(answer,'$.correct')=0 ORDER BY rowid DESC LIMIT 5", (wid,))
        mistakes = []
        for row in errors:
            a = json.loads(row["answer"])
            mistakes.append({"date": row["day"], "type": a["type"], "selected_label": a["selected_label"]})
        return {**self.book.entries[wid], "status": "familiar" if m["familiar"] else m["stage"],
                "personal_confusables": self._personal(c, wid),
                "streak": m["streak"], "weak": bool(m["weak_due"]), "notes": self._notes(c, wid),
                "wrong_count": m["wrong"], "correct_count": m["correct"], "mistakes": mistakes,
                "next_due": None if m["familiar"] else m["due"]}

    def _personal(self, c, wid):
        result = []
        for (other,) in c.execute("SELECT other FROM personal_confusables WHERE wid=? ORDER BY rowid DESC", (wid,)):
            entry = self.book.option_entry(other)
            if entry:
                result.append({"id": other, "word": entry["word"], "definition": gloss(entry)})
        return result

    def _confusable_choice(self, item, wid, choice):
        options = item["options"]
        selected = next((opt for opt in options if opt["id"] == choice and opt["id"] != item["correct"]), None)
        other = selected and selected.get("word_id")
        if len(options) != 4 or other == wid or not other or not self.book.option_entry(other):
            return None
        return other

    @staticmethod
    def _has_confusable(c, wid, other):
        return bool(c.execute("SELECT 1 FROM personal_confusables WHERE wid=? AND other=?", (wid, other)).fetchone())

    def _collect_confusable(self, c, item, wid, choice, add=True):
        other = self._confusable_choice(item, wid, choice)
        if not other:
            raise ValueError("这道题没有可收藏的误选词")
        if add:
            c.execute("INSERT OR IGNORE INTO personal_confusables(wid,other) VALUES (?,?)", (wid, other))
        else:
            c.execute("DELETE FROM personal_confusables WHERE wid=? AND other=?", (wid, other))
        return {"ok": True, "collected": add}

    def collect_confusable(self, token, add=True):
        with self._tx(True) as c:
            row = c.execute("SELECT wid,item,selected FROM questions WHERE token=? AND answer IS NOT NULL", (token,)).fetchone()
            if not row:
                raise ValueError("请先提交作答")
            return self._collect_confusable(c, json.loads(row["item"]), row["wid"], row["selected"], add)

    def remove_confusable(self, wid, other):
        with self._tx(True) as c:
            self._require_word(wid)
            c.execute("DELETE FROM personal_confusables WHERE wid=? AND other=?", (wid, other))
            return {"ok": True}

    def word(self, word_id, *, browse=False, q="", status="all", sort="frequency"):
        with self._tx() as c:
            if word_id.startswith(EXTRA):
                return {**self._reference(c,word_id), "notes": self._notes(c,word_id), "neighbors": {}}
            word = self._word(c, word_id)
            if browse:
                word["neighbors"] = self._neighbors(c, word_id, q, status, sort)
            return word

    @staticmethod
    def _head(c, day, mode):
        pending = c.execute(
            "SELECT t.*,m.streak,m.seen,m.last_error_type,m.confused_id,q.token AS active_token "
            "FROM tasks t JOIN memory m ON m.id=t.wid "
            "LEFT JOIN questions q ON q.day=t.day AND q.mode=t.mode AND q.wid=t.wid AND q.active=1 "
            "WHERE t.day=? AND t.mode=? AND t.outcome='pending' ORDER BY t.batch,t.position",
            (day, mode),
        ).fetchall()
        if not pending:
            return None
        active = next((task for task in pending if task["active_token"]), None)
        if active:
            return active
        if mode == "review":
            return pending[0]
        recent = list(c.execute(
            "SELECT wid FROM questions WHERE day=? AND mode='learn' AND answer IS NOT NULL "
            "ORDER BY rowid DESC", (day,),
        ))
        intervening = {}
        seen = set()
        for (wid,) in recent:
            if wid not in seen:
                intervening[wid] = len(seen)
                seen.add(wid)
        due = []
        unseen = []
        for task in pending:
            gap = min(LEARN_GAPS[task["streak"]], len(pending) - 1)
            overlap = intervening.get(task["wid"])
            if overlap is None:
                unseen.append(task)
            elif overlap >= gap:
                due.append((overlap - gap, task))
        if due:
            return max(due, key=lambda item: item[0])[1]
        if unseen:
            return unseen[0]
        # With a short or uneven queue, use the longest available gap.
        return max(pending, key=lambda task: intervening[task["wid"]])

    def _session(self, c, day, mode):
        head = self._head(c, day, mode)
        common = {"mode": mode, "home": self._home(c, day)}
        if not head:
            if mode == "review" and (quiz := diagnosis.next_review(c, day)):
                return {**common, "kind": "sense", "quiz": quiz}
            return {**common, "kind": "done"}
        wid = head["wid"]
        current = c.execute("SELECT token,item FROM questions WHERE day=? AND mode=? AND active=1 AND wid=?",
                            (day, mode, wid)).fetchone()
        if current:
            token, item = current["token"], json.loads(current["item"])
        else:
            c.execute("UPDATE questions SET active=0 WHERE day=? AND mode=? AND active=1", (day, mode))
            if mode == "learn":
                kind = LEARN_TYPES[head["streak"]]
                c.execute("UPDATE memory SET seen=1,stage='learning' WHERE id=? AND stage='new'", (wid,))
            else:
                kind = head["last_error_type"] or "meaning"
            if mode == "review" and kind == "recall":
                kind = "meaning"
            item = self.book.question(wid, kind, head["confused_id"], [x["id"] for x in self._personal(c, wid)])
            token = secrets.token_urlsafe(18)
            c.execute("INSERT INTO questions(token,day,mode,wid,item) VALUES (?,?,?,?,?)",
                      (token, day, mode, wid, json.dumps(item, ensure_ascii=False)))
        question = {"token": token, "word_id": wid, "type": item["type"], "prompt": item["prompt"],
                    "hint": item.get("hint", ""),
                    "options": [{"id": o["id"], "label": o["label"]} for o in item["options"]],
                    "round": head["streak"] + 1 if mode == "learn" else head["batch"]}
        if item["type"] == "recall":
            question["hint"] = item["hint"] if item.get("hint_used") else ""
            if EXAMPLE_GAP.search(question["hint"]):
                question["hint"] = self.book.recall_hint(wid)
            question["ipa"] = self.book.entries[wid]["ipa"]
        if item["type"] in {"reverse", "distinguish", "spelling"}:
            question.update(prompt="选择对应的英文单词",
                            senses=self.book.entries[wid]["senses"], similar=item.get("similar", False))
            if item["type"] == "spelling":
                question["prompt"] = item["prompt"]
        return {**common, "kind": "question", "streak": head["streak"], "question": question}

    def session(self, mode):
        if mode not in {"learn", "review"}:
            raise ValueError("未知练习模式")
        with self._tx(True) as c:
            day = self._day()
            self._lock_day(c, day)
            return self._session(c, day, mode)

    def begin(self, word_id):
        self._require_word(word_id)
        with self._tx(True) as c:
            day = self._day()
            head = self._head(c, day, "learn")
            if not head or head["wid"] != word_id:
                raise ValueError("词卡已更新，请继续当前任务")
            return self._session(c, day, "learn")

    def reveal_hint(self, token):
        with self._tx(True) as c:
            row = c.execute("SELECT item,wid FROM questions WHERE token=? AND day=? AND active=1", (token, self._day())).fetchone()
            if not row:
                raise ValueError("这道题已结束，请重新进入练习")
            item = json.loads(row["item"])
            if item["type"] != "recall":
                raise ValueError("本题没有可展开的提示")
            if EXAMPLE_GAP.search(item["hint"]):
                item["hint"] = self.book.recall_hint(row["wid"])
            item["hint_used"] = True
            c.execute("UPDATE questions SET item=? WHERE token=?", (json.dumps(item, ensure_ascii=False), token))
            return {"hint": item["hint"]}

    def _clear_due_flag(self, c, wid, day):
        changed = c.execute("UPDATE memory SET weak_due=NULL,weak_order=NULL WHERE id=? AND weak_due<=?", (wid, day))
        if changed.rowcount:
            c.execute("UPDATE note_words SET weak=0 WHERE word_id=?", (wid,))

    def _update_practice(self, c, day, task, correct):
        wid, mode = task["wid"], task["mode"]
        keys = (day, mode, wid)
        if mode == "learn":
            streak = task["streak"] + 1 if correct else 0
            c.execute("UPDATE memory SET streak=?,stage='learning' WHERE id=?", (streak, wid))
            if streak == 3:
                c.execute("UPDATE memory SET stage='learned',due=?,interval_index=0,not_before=NULL "
                          "WHERE id=?", (self._after(day), wid))
                c.execute("UPDATE tasks SET outcome='learned' WHERE day=? AND mode=? AND wid=?", keys)
                self._clear_due_flag(c, wid, day)
            else:
                position = c.execute(
                    "SELECT MAX(position)+1 FROM tasks WHERE day=? AND mode=?", (day, mode)
                ).fetchone()[0]
                c.execute("UPDATE tasks SET position=? WHERE day=? AND mode=? AND wid=?",
                          (position, *keys))
            return streak
        if not correct:
            c.execute("UPDATE tasks SET batch=batch+1,had_error=1 WHERE day=? AND mode=? AND wid=?", keys)
        else:
            index = c.execute("SELECT interval_index FROM memory WHERE id=?", (wid,)).fetchone()[0]
            index = 0 if task["had_error"] else min(index + 1, len(INTERVALS) - 1)
            c.execute("UPDATE memory SET interval_index=?,due=? WHERE id=?",
                      (index, self._after(day, INTERVALS[index]), wid))
            c.execute("UPDATE tasks SET outcome='reviewed' WHERE day=? AND mode=? AND wid=?", keys)
            self._clear_due_flag(c, wid, day)
            c.execute("DELETE FROM test_due WHERE wid=? AND due<=?", (wid, day))
        return task["streak"]

    def answer(self, token, choice):
        with self._tx(True) as c:
            day = self._day()
            row = c.execute("SELECT * FROM questions WHERE token=?", (token,)).fetchone()
            if not row:
                raise ValueError("题目不存在，请刷新练习")
            if row["answer"] is not None:
                response = json.loads(row["answer"])
                return self._answer_view(c, day, row, response, False)
            if not row["active"] or row["day"] != day:
                raise ValueError("这道题已结束，请重新进入练习")
            task = self._head(c, day, row["mode"])
            wid = row["wid"]
            if not task or task["wid"] != wid:
                raise ValueError("练习进度已更新，请继续当前题目")
            item = json.loads(row["item"])
            lookup = {opt["id"]: opt for opt in item["options"]}
            spelling = item["type"] == "spelling"
            if spelling and not choice.strip():
                raise ValueError("请输入词头拼写")
            if not spelling and choice not in lookup:
                raise ValueError("请选择本题的一个选项")
            correct = spelling_matches(item["correct"], choice, item["case_sensitive"]) if spelling else choice == item["correct"]
            selected = lookup.get(choice)
            selected_label = choice.strip() if spelling else selected["label"]
            mistake_id = selected["word_id"] if selected and selected["word_id"] != wid else None
            if correct:
                c.execute("UPDATE memory SET correct=correct+1 WHERE id=?", (wid,))
            else:
                c.execute("UPDATE memory SET wrong=wrong+1,last_error_type=?,confused_id=? WHERE id=?",
                          (item["type"], mistake_id, wid))
            streak = self._update_practice(c, day, task, correct)
            entry = self.book.entries[wid]
            right = item["correct"] if spelling else lookup[item["correct"]]["label"]
            example = (entry.get("exam_examples") or entry["examples"])[0]
            detail = f"{entry['word']} · {gloss(entry)}。{example['en']} {example['zh']}"
            if not correct:
                other = self.book.option_entry(mistake_id)
                if other:
                    detail = f"你选的 {other['word']} 表示“{gloss(other)}”。" + detail
            response = {"correct": correct, "word_id": wid, "word": entry["word"],
                        "selected_label": selected_label, "correct_label": right,
                        "type": item["type"], "streak": streak, "explanation": detail,
                        "hint_used": bool(item.get("hint_used"))}
            c.execute("UPDATE questions SET active=0,selected=?,answer=?,attempted_at=CURRENT_TIMESTAMP "
                      "WHERE token=?", (choice, json.dumps(response, ensure_ascii=False), token))
            first = self._checkin(c, day)
            return self._answer_view(c, day, row, response, first)

    def _answer_view(self, c, day, row, response, celebrate):
        wid = response["word_id"]
        result = {**response, "celebrate": celebrate, "home": self._home(c, day)}
        if response["correct"] or response["type"] == "recall":
            return {**result, "card": self._word(c, wid)}
        item = json.loads(row["item"])
        selected = next((option for option in item["options"]
                         if option["label"] == response["selected_label"]), None)
        other = self.book.option_entry(selected["word_id"]) if selected else None
        entry = self.book.entries[wid]
        result["definition"] = gloss(entry)
        result["example"] = entry["examples"][0]
        result["exam_examples"] = entry.get("exam_examples", [])[:1]
        result["exam_location"] = entry.get("exam_location")
        result["mistake"] = {"word": other["word"], "definition": gloss(other)} if other else None
        confusable = self._confusable_choice(item, wid, selected["id"]) if selected else None
        result["can_collect"] = bool(confusable)
        result["confusable_collected"] = bool(confusable and self._has_confusable(c, wid, confusable))
        return result

    def attempt(self, token):
        with self._tx() as c:
            row = c.execute("SELECT item,answer FROM questions WHERE token=? AND answer IS NOT NULL",
                            (token,)).fetchone()
            if row:
                return {**json.loads(row["answer"]), "prompt": json.loads(row["item"])["prompt"]}
            return None

    def familiar(self, word_id, value, question_token=None):
        self._require_word(word_id)
        with self._tx(True) as c:
            day = self._day()
            current = c.execute("SELECT familiar FROM memory WHERE id=?", (word_id,)).fetchone()[0]
            first = False
            if bool(current) != bool(value):
                c.execute("UPDATE memory SET familiar=? WHERE id=?", (int(bool(value)), word_id))
                before, after = ("pending", "marked") if value else ("marked", "pending")
                c.execute("UPDATE tasks SET outcome=? WHERE day=? AND wid=? AND outcome=?",
                          (after, day, word_id, before))
                c.execute("UPDATE questions SET active=0 WHERE day=? AND wid=? AND active=1", (day, word_id))
                if not value:
                    state = c.execute("SELECT goal FROM days WHERE day=?", (day,)).fetchone()
                    if state and self._counts(c, day)["learn_total"] > state["goal"]:
                        self._resize_learn(c, day, state["goal"])
                first = self._checkin(c, day)
            restored = False
            if not value and question_token:
                # The cancelled question may resume only if its queue has not moved on.
                restored = bool(c.execute("""
                    UPDATE questions AS old SET active=1
                    WHERE old.token=? AND old.day=? AND old.wid=? AND old.answer IS NULL
                      AND EXISTS (
                          SELECT 1 FROM tasks t
                          WHERE t.day=old.day AND t.mode=old.mode AND t.wid=old.wid AND t.outcome='pending'
                      )
                      AND NOT EXISTS (
                          SELECT 1 FROM questions q
                          WHERE q.day=old.day AND q.mode=old.mode AND q.token<>old.token
                            AND (q.active=1 OR q.rowid>old.rowid)
                      )
                """, (question_token, day, word_id)).rowcount)
            return {"word_id": word_id, "familiar": bool(value), "celebrate": first, "home": self._home(c, day),
                    "card": self._word(c, word_id), "question_restored": restored}

    def relearn(self, word_id):
        self._require_word(word_id)
        with self._tx(True) as c:
            day = self._day()
            locked = c.execute("SELECT 1 FROM days WHERE day=?", (day,)).fetchone()
            start = self._after(day) if locked else day
            c.execute("UPDATE memory SET familiar=0,stage='new',streak=0,seen=0,due=NULL,"
                      "weak_due=NULL,not_before=?,interval_index=0 WHERE id=?", (start, word_id))
            self._flag(c, word_id, start)
            c.execute("UPDATE questions SET active=0 WHERE day=? AND wid=? AND active=1", (day, word_id))
            c.execute("UPDATE tasks SET outcome='removed' WHERE day=? AND wid=? AND outcome IN ('pending','marked','deferred')",
                      (day, word_id))
            first = self._checkin(c, day)
            return {"ok": True, "celebrate": first, "home": self._home(c, day)}

    @staticmethod
    def _clear_unused_flag(c, wid):
        remains = c.execute("SELECT 1 FROM note_words WHERE word_id=? AND weak=1", (wid,)).fetchone()
        if not remains:
            c.execute("UPDATE memory SET weak_due=NULL,weak_order=NULL WHERE id=?", (wid,))

    def _flag(self, c, wid, due):
        order = int(self._setting(c, "weak_sequence", 0)) + 1
        added = c.execute("UPDATE memory SET weak_due=?,weak_order=? WHERE id=? AND weak_due IS NULL",
                          (due, order, wid))
        if added.rowcount:
            self._set(c, "weak_sequence", order)

    def save_note(self, note_id, word_id, body, weak=False, *, word_ids=None, weak_word_ids=None):
        body = body.strip()
        if not body or len(body) > 4000:
            raise ValueError("笔记须为 1–4000 字")
        identifiers = list(dict.fromkeys(word_ids if word_ids is not None else [word_id] if word_id else []))
        flags = set(weak_word_ids if weak_word_ids is not None else identifiers if weak else [])
        if weak and not identifiers or not flags.issubset(identifiers):
            raise ValueError("薄弱点需要关联具体单词")
        with self._tx(True) as c:
            for wid in identifiers:
                self._reference(c, wid)
            for wid in flags:
                self._require_word(wid)
                if c.execute("SELECT familiar FROM memory WHERE id=?", (wid,)).fetchone()[0]:
                    previous = c.execute("SELECT weak FROM note_words WHERE note_id=? AND word_id=?", (note_id,wid)).fetchone()
                    if not previous or not previous["weak"]:
                        raise ValueError("该词已标熟；要安排薄弱词练习，请先恢复学习")
            if note_id and not c.execute("SELECT 1 FROM notes WHERE id=?", (note_id,)).fetchone():
                raise KeyError("没有找到这条笔记")
            ident = note_id or secrets.token_urlsafe(12)
            old_flags = {r[0] for r in c.execute("SELECT word_id FROM note_words WHERE note_id=? AND weak=1", (ident,))}
            c.execute("INSERT INTO notes(id,body) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body", (ident,body))
            c.execute("DELETE FROM note_words WHERE note_id=?", (ident,))
            c.executemany("INSERT INTO note_words VALUES (?,?,?,?)",
                          ((ident,wid,int(wid in flags),i) for i,wid in enumerate(identifiers)))
            for wid in old_flags - flags:
                self._clear_unused_flag(c,wid)
            for wid in identifiers:
                if wid in flags and wid not in old_flags:
                    self._flag(c,wid,self._after(self._day()))
            return {"ok": True, "id": ident}

    def delete_note(self, note_id):
        with self._tx(True) as c:
            flags = [r[0] for r in c.execute("SELECT word_id FROM note_words WHERE note_id=? AND weak=1", (note_id,))]
            if not c.execute("DELETE FROM notes WHERE id=?", (note_id,)).rowcount:
                raise KeyError("没有找到这条笔记")
            for wid in flags:
                self._clear_unused_flag(c,wid)
            return {"ok": True}

    def unflag(self, word_id):
        self._require_word(word_id)
        with self._tx(True) as c:
            c.execute("UPDATE memory SET weak_due=NULL,weak_order=NULL WHERE id=?", (word_id,))
            c.execute("UPDATE note_words SET weak=0 WHERE word_id=?", (word_id,))
            c.execute("DELETE FROM test_due WHERE wid=?", (word_id,))
            return {"ok": True}

    def profile(self, include_notes=True):
        with self._tx() as c:
            day = self._day()
            history = []
            for r in c.execute("SELECT day,checked FROM days WHERE day<=? ORDER BY day DESC LIMIT 60", (day,)):
                history.append({**self._counts(c, r["day"]), "date": r["day"], "checked": bool(r["checked"])})
            weak = [dict(r) for r in c.execute("""
                       SELECT m.id,w.word,coalesce(min(m.weak_due,d.due),m.weak_due,d.due) AS due
                       FROM memory m JOIN catalog w ON m.id=w.id LEFT JOIN test_due d ON d.wid=m.id
                       WHERE (m.weak_due IS NOT NULL OR d.due IS NOT NULL) AND m.familiar=0
                       ORDER BY due,w.ordinal
                    """)]
            correct, wrong = c.execute("SELECT coalesce(sum(correct),0),coalesce(sum(wrong),0) FROM memory").fetchone()
            note_count = c.execute("SELECT count(*) FROM notes").fetchone()[0]
            result = {"home": self._home(c, day), "note_count": note_count, "weak_words": weak,
                      "history": history, "correct_count": correct, "wrong_count": wrong}
            if include_notes:
                result["notes"] = self._notes(c)
            return result
