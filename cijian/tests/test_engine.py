import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from engine import Engine
from engine_book import Book


WORDS = [("adapt", "适应"), ("adopt", "收养"), ("March", "三月"), ("march", "行进"),
         ("May", "五月"), ("may", "可能"), ("shelf", "架子"), ("tea", "茶"),
         ("river", "河流"), ("phone", "电话"), ("grass", "草"), ("forest", "森林")]


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 11, 30)
        with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as db:
            self.db = Path(db.name)
        self.addCleanup(self.db.unlink, missing_ok=True)
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w", encoding="utf-8") as book:
            self.path = Path(book.name)
            self.addCleanup(self.path.unlink, missing_ok=True)
            entries = []
            for i, (word, translation) in enumerate(WORDS):
                entries.append({"id": str(i), "word": word, "ipa": "/test/", "frequency": 100-i,
                                "senses": [{"pos": "n.", "gloss": translation}],
                                "examples": [{"en": f"We use {word}.", "zh": translation, "source": "test"}],
                                "cloze": {"text": "We use ____.", "answer": word},
                                "similar_words": ["adopt", "shelf", "tea"] if word == "adapt" else []})
            json.dump({"id": "netem", "title": "测试词表", "version": "1", "entries": entries}, book)
        self.restart()

    def restart(self):
        self.engine = Engine(self.db, self.path, lambda: self.day)

    def test_legacy_note_migrates_once_to_shared_links(self):
        with self.engine._tx(True) as c:
            c.execute("DELETE FROM settings WHERE key='note_links'")
            c.execute("INSERT INTO notes(id,wid,body,weak) VALUES ('old-note','0','原有笔记',1)")
        self.restart()
        old = self.engine.word("0")["notes"][0]
        self.assertEqual(old["words"],[{"id":"0","word":"adapt","weak":True,"can_flag":True}])
        self.engine.save_note("old-note",None,"已改为通用",word_ids=[])
        self.restart()
        self.assertFalse(self.engine.word("0")["notes"])
        self.assertEqual(self.engine.notes()["items"][0]["words"],[])

    def question(self, mode):
        data = self.engine.session(mode)
        return data["question"]

    def choice(self, q, correct=True):
        with closing(sqlite3.connect(self.db)) as c:
            item = json.loads(c.execute("SELECT item FROM questions WHERE token=?", (q["token"],)).fetchone()[0])
        if item["type"] == "spelling":
            return item["correct"] if correct else "misspelled"
        return next(option["id"] for option in item["options"] if (option["id"] == item["correct"]) == correct)

    def respond(self, mode, correct=True):
        q = self.question(mode)
        return self.engine.answer(q["token"], self.choice(q, correct))

    def pass_words(self, n):
        self.engine.set_goal(n)
        for _ in range(3 * n):
            self.respond("learn")

    def test_three_passes_restart_and_interleaved_reset(self):
        self.engine.set_goal(3)
        self.assertFalse(self.engine.home()["locked"])
        self.assertEqual(self.engine.word("0")["status"], "new")
        for round_number in (1, 2):
            for wid in ("0", "1", "2"):
                result = self.respond("learn")
                kind = "recall" if round_number==1 else "distinguish" if wid=="0" else "meaning"
                self.assertEqual((result["word_id"], result["type"]), (wid, kind))
        question = self.question("learn")
        self.assertEqual(question["type"], "spelling")
        self.restart()
        self.assertEqual(self.question("learn"), question)
        result = self.engine.answer(question["token"], self.choice(question, False))
        self.assertEqual(result["streak"], 0)
        self.assertEqual(self.engine.word("0")["wrong_count"], 1)
        for wid in ["1", "2"]:
            self.assertEqual(self.respond("learn")["word_id"], wid)
        self.assertEqual(self.engine.session("learn")["kind"], "question")
        self.assertEqual(self.question("learn")["round"], 1)
        self.assertEqual(self.engine.home()["learn_done"], 2)
        for _ in range(3):
            last = self.respond("learn")
        self.assertTrue(last["celebrate"])
        self.assertEqual(self.engine.word("0")["next_due"], "2026-12-01")
        self.assertEqual(self.engine.home()["learned"], 3)
        higher = self.engine.set_goal(4)
        self.assertFalse(higher["checked"])
        self.assertEqual((higher["learn_done"],higher["learn_total"]),(3,4))
        lower = self.engine.set_goal(2)
        self.assertTrue(lower["checked"])
        self.assertFalse(lower["celebrate"])
        self.assertEqual((lower["learn_done"],lower["learn_total"]),(3,3))

    def test_intervals_expand_with_enough_distinct_words(self):
        seen = []
        positions = []
        for _ in range(30):
            result = self.respond("learn")
            seen.append(result["word_id"])
            if result["word_id"] == "0":
                positions.append(len(seen)-1)
                if len(positions) == 3:
                    break
        self.assertEqual(len(positions), 3)
        first, second, third = positions
        self.assertEqual(len(set(seen[first+1:second])), 2)
        self.assertGreaterEqual(len(set(seen[second+1:third])), 5)

    def test_review_finishes_batch_before_misses_and_familiar_undo(self):
        self.pass_words(3)
        self.day += timedelta(days=1)
        self.engine.set_goal(0)
        self.assertEqual(self.respond("review", False)["word_id"], "0")
        self.assertEqual(self.respond("review", True)["word_id"], "1")
        self.assertEqual(self.respond("review", False)["word_id"], "2")
        question = self.question("review")
        self.assertEqual((question["word_id"], question["round"]), ("0", 2))
        self.restart()
        self.assertEqual(self.question("review"), question)
        self.engine.familiar("0", True)
        with self.assertRaises(ValueError):
            self.engine.answer(question["token"], "a")
        self.assertEqual(self.question("review")["word_id"], "2")
        self.assertTrue(self.respond("review", True)["celebrate"])
        self.assertEqual(self.engine.home()["marked"], 1)
        self.engine.familiar("0", False)
        self.assertFalse(self.engine.home()["checked"])
        self.assertFalse(self.respond("review", True)["celebrate"])
        self.assertTrue(self.engine.home()["checked"])
        self.assertEqual(self.engine.home()["reviewed"], 3)

    def test_mark_tenth_double_submit_and_familiar_never_returns(self):
        attempts = 0
        while self.engine.home()["learn_done"] < 9:
            result = self.respond("learn")
            attempts += 1
        final_word = self.question("learn")["word_id"]
        self.assertFalse(result["celebrate"])
        self.assertTrue(self.engine.familiar(final_word, True)["celebrate"])
        self.assertFalse(self.engine.familiar(final_word, True)["celebrate"])
        self.assertEqual(self.engine.home()["learn_done"], 10)
        self.assertEqual(self.engine.home()["learned"], 9)
        self.assertEqual(self.engine.profile()["correct_count"], attempts)
        self.assertTrue(self.engine.home()["checked"])
        self.assertFalse(self.engine.familiar("10", True)["celebrate"])
        self.assertEqual(self.engine.home()["marked"], 1)
        self.day += timedelta(days=1)
        self.restart()
        self.assertEqual(self.engine.home()["review_total"], 9)
        self.assertEqual(self.engine.home()["learn_total"], 1)
        self.assertEqual(self.engine.words(status="familiar")["total"], 2)
        self.engine.familiar(final_word, False)
        yesterday = self.engine.profile()["history"][0]
        self.assertTrue(yesterday["checked"])
        self.assertEqual(yesterday["marked"], 1)

    def test_concurrent_submission_only_awards_one_attempt(self):
        self.engine.set_goal(1)
        self.respond("learn")
        self.respond("learn")
        q = self.question("learn")
        selected = self.choice(q)
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.engine.answer(q["token"], selected), (1, 2)))
        self.assertEqual(sum(r["celebrate"] for r in responses), 1)
        self.assertEqual(self.engine.profile()["correct_count"], 3)
        self.assertEqual(self.engine.attempt(q["token"])["selected_label"], responses[0]["correct_label"])

    def test_notes_weak_priority_and_familiar_protection(self):
        self.pass_words(1)
        self.day += timedelta(days=1)
        self.engine.set_goal(0)
        self.respond("review")
        self.assertEqual(self.engine.word("0")["next_due"], "2026-12-03")
        self.engine.save_note(None, "0", "区分两个易混词", True)
        a = self.engine.save_note(None, "8", "优先学习 river", True)
        self.engine.save_note(None, "9", "先学习 phone", True)
        self.engine.save_note(a["id"], "8", "河流是 river", True)
        self.assertEqual(self.engine.profile()["weak_words"][0]["due"], "2026-12-02")
        self.day += timedelta(days=1)
        self.restart()
        self.engine.set_goal(1)
        self.assertEqual(self.engine.home()["review_total"], 1)
        self.assertEqual(self.question("learn")["word_id"], "8")
        for _ in range(3):
            self.respond("learn")
        self.assertFalse(self.engine.word("8")["weak"])
        self.engine.unflag("9")
        self.assertFalse(self.engine.word("9")["weak"])
        self.engine.familiar("0", True)
        with self.assertRaises(ValueError):
            self.engine.save_note(None, "0", "标记错因", True)
        self.engine.save_note(None, "0", "单词笔记", False)
        self.engine.delete_note(a["id"])
        self.assertEqual(self.engine.word("8")["notes"], [])

    def test_empty_plan_and_case_sensitive_identifiers(self):
        self.assertEqual(self.engine.words(q="mAy", sort="alpha")["total"], 2)
        self.assertEqual(self.engine.words(q="五月")["items"][0]["word"], "May")
        self.engine.familiar("4", True)
        self.assertEqual(self.engine.word("5")["status"], "new")
        self.assertEqual(self.engine.home()["marked"], 0)
        self.engine.set_goal(0)
        self.assertEqual(self.engine.session("learn")["kind"], "done")
        self.assertFalse(self.engine.home()["checked"])

    def test_tomorrow_reservation_and_fifo_for_weak_new_words(self):
        # Today the higher-frequency term would normally be the very first candidate.
        self.engine.save_note(None, "6", "先标记架子", True)
        self.engine.save_note(None, "0", "后标记适应", True)
        self.engine.set_goal(1)
        self.assertEqual(self.question("learn")["word_id"], "1")
        self.day += timedelta(days=1)
        self.assertEqual(self.question("learn")["word_id"], "6")
        for _ in range(3):
            self.respond("learn")
        self.day += timedelta(days=1)
        self.assertEqual(self.question("learn")["word_id"], "0")

    def test_correct_mistaken_mastery_enters_tomorrows_new_plan(self):
        self.pass_words(1)
        self.engine.relearn("0")
        self.assertEqual(self.engine.session("learn")["kind"], "done")
        self.day += timedelta(days=1)
        state = self.engine.session("learn")
        self.assertEqual((state["kind"], state["question"]["word_id"], state["streak"]), ("question", "0", 0))
        self.assertEqual(self.engine.profile()["correct_count"], 3)

    def test_review_recalls_actual_wrong_question_type_and_distractor(self):
        self.engine.set_goal(1)
        self.respond("learn")
        wrong = self.respond("learn", False)
        self.assertEqual(wrong["type"], "distinguish")
        for _ in range(3):
            self.respond("learn")
        self.day += timedelta(days=1)
        q = self.question("review")
        self.assertEqual(q["type"], "distinguish")
        self.assertIn(wrong["selected_label"], [o["label"] for o in q["options"]])

    def test_mark_familiar_restores_exact_unanswered_question_until_queue_advances(self):
        first = self.question("learn")
        wid = first["word_id"]
        marked = self.engine.familiar(wid, True)
        self.assertEqual(marked["card"]["status"], "familiar")
        with self.assertRaises(ValueError):
            self.engine.answer(first["token"], self.choice(first))
        self.assertTrue(self.engine.familiar(wid, False, first["token"])["question_restored"])
        self.assertEqual(self.question("learn"), first)
        self.assertEqual(self.engine.profile()["correct_count"], 0)

        self.engine.familiar(wid, True)
        later = self.question("learn")
        self.assertNotEqual(first["token"], later["token"])
        self.assertFalse(self.engine.familiar(wid, False, first["token"])["question_restored"])
        self.assertEqual(self.question("learn"), later)
        with self.assertRaises(ValueError):
            self.engine.answer(first["token"], self.choice(first))

    def test_review_undo_keeps_question_opened_from_another_tab(self):
        self.pass_words(2)
        self.day += timedelta(days=1)
        old = self.question("review")
        self.engine.familiar(old["word_id"], True)
        current = self.question("review")
        self.assertFalse(self.engine.familiar(old["word_id"], False, old["token"])["question_restored"])
        self.assertEqual(self.question("review"), current)

    def test_structured_feedback_and_replay(self):
        self.engine.set_goal(1)
        self.respond("learn")
        question = self.question("learn")
        miss = self.engine.answer(question["token"], self.choice(question, False))
        self.assertIn("adapt", miss["word"])
        self.assertIn("适应", miss["definition"])
        self.assertTrue(miss["example"]["en"])
        self.assertNotEqual(miss["mistake"]["word"], miss["word"])
        self.assertNotIn("card", miss)
        self.engine.collect_confusable(question["token"])
        self.engine.collect_confusable(question["token"])
        saved = self.engine.word(question["word_id"])["personal_confusables"]
        self.assertEqual([x["word"] for x in saved],[miss["mistake"]["word"]])
        self.assertTrue(self.engine.answer(question["token"], self.choice(question, False))["confusable_collected"])
        self.assertFalse(self.engine.collect_confusable(question["token"], add=False)["collected"])
        self.engine.collect_confusable(question["token"], add=False)
        self.assertEqual(self.engine.word(question["word_id"])["personal_confusables"], [])
        self.assertFalse(self.engine.answer(question["token"], self.choice(question, False))["confusable_collected"])
        question = self.question("learn")
        win = self.engine.answer(question["token"], self.choice(question))
        self.assertEqual(win["card"]["id"], question["word_id"])
        self.assertTrue(win["card"]["examples"])
        self.assertEqual(self.engine.answer(question["token"], self.choice(question))["card"], win["card"])

    def test_goal_pause_preserves_progress_and_recall_hint(self):
        self.engine.set_goal(1)
        recall = self.question("learn")
        self.assertEqual(recall["hint"], "")
        with self.engine._tx(True) as c:
            c.execute("UPDATE questions SET item=json_set(item,'$.hint',?) WHERE token=?",
                      ("Old practice example with ______.", recall["token"]))
        self.assertIn("adapt", self.engine.reveal_hint(recall["token"])["hint"])
        self.restart()
        self.assertTrue(self.question("learn")["hint"])
        answer = self.engine.answer(recall["token"], "known")
        self.assertTrue(answer["hint_used"])
        second = self.question("learn")
        self.engine.set_goal(0)
        self.assertEqual(self.engine.session("learn")["kind"], "done")
        with self.assertRaises(ValueError):
            self.engine.answer(second["token"], "a")
        self.engine.set_goal(1)
        self.assertEqual(self.question("learn")["round"], 2)

    def test_pending_question_from_previous_version_is_still_supported(self):
        self.engine.set_goal(1)
        state = self.question("learn")
        with self.engine._tx(True) as c:
            c.execute("UPDATE questions SET item=? WHERE token=?",
                      (json.dumps(self.engine.book.question("0","meaning")),state["token"]))
        self.restart()
        restored=self.question("learn")
        self.assertEqual(restored["token"],state["token"])
        self.assertEqual(restored["type"],"meaning")
        self.assertTrue(self.engine.answer(restored["token"],self.choice(restored))["correct"])


class PackAcceptance(unittest.TestCase):
    def test_all_5530_cards_and_16590_exercises(self):
        book = Book(Path(__file__).resolve().parents[1] / "data" / "book.json")
        self.assertEqual(len(book.entries), 5530)
        self.assertEqual(len({entry["word"] for entry in book.entries.values()}), 5530)
        for upper, lower in (("March", "march"), ("May", "may")):
            self.assertNotEqual(book.word_ids[upper], book.word_ids[lower])
        for key, entry in book.entries.items():
            with self.subTest(word=entry["word"]):
                self.assertTrue(entry["ipa"].strip())
                self.assertTrue(all(s["gloss"].strip() for s in entry["senses"]))
                self.assertTrue(entry["examples"])
                self.assertTrue(all(ex["en"].strip() and ex["zh"].strip() and ex["source"].strip()
                                    for ex in entry["examples"]))
                self.assertEqual(entry["cloze"]["text"].count("____"), 1)
                for kind in ("meaning", "reverse", "cloze"):
                    item = book.question(key, kind, None)
                    options = item["options"]
                    labels = {opt["label"].casefold().strip() for opt in options}
                    self.assertEqual(len(options), 4)
                    self.assertEqual(len(labels), 4)
                    self.assertNotIn("", labels)
                    self.assertEqual([o["word_id"] for o in options if o["id"] == item["correct"]], [key])


if __name__ == "__main__":
    unittest.main()
