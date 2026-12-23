"""API and tutor integration using the shipped book and isolated study data."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from urllib.error import URLError

from fastapi.testclient import TestClient
from app import ROOT, create_app
from engine import Engine
from engine_book import has_example_gap
from model_settings import ModelSettings
from tutor import Tutor


class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db_dir = Path(tempfile.mkdtemp(prefix="cijian-http-"))
        cls.db = cls.db_dir / "test.sqlite3"
        cls.engine = Engine(cls.db, ROOT / "data" / "book.json", today=lambda: date(2026, 11, 30))
        cls.client = TestClient(create_app(cls.engine, Tutor(cls.engine, config={})))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)
        for file in (cls.db, cls.db.with_name(cls.db.name + "-wal"), cls.db.with_name(cls.db.name + "-shm")):
            file.unlink(missing_ok=True)
        cls.db_dir.rmdir()

    def test_book_and_distinct_case(self):
        data = self.client.get("/api/books").json()["books"][0]
        self.assertEqual(data["total"], 5530)
        results = self.client.get("/api/words", params={"q":"march", "sort":"alpha"}).json()["items"]
        hits = {r["word"]: r["id"] for r in results}
        self.assertNotEqual(hits["March"], hits["march"])

    def test_word_neighbors_follow_the_filtered_order_across_pages(self):
        query = {"sort": "alpha", "status": "new", "q": "a"}
        first = self.client.get("/api/words", params=query).json()["items"]
        second = self.client.get("/api/words", params={**query, "page": 2}).json()["items"]
        wid = first[-1]["id"]
        address = f"/api/words/{wid}"
        params = {**query, "browse": True}
        neighbors = self.client.get(address, params=params).json()["neighbors"]
        self.assertEqual(neighbors["previous"]["id"], first[-2]["id"])
        self.assertEqual(neighbors["current"]["page"], 1)
        self.assertEqual(neighbors["next"]["id"], second[0]["id"])
        self.assertEqual(neighbors["next"]["page"], 2)

        self.client.post("/api/familiar", json={"word_id": wid, "value": True}).raise_for_status()
        try:
            neighbors = self.client.get(address, params=params).json()["neighbors"]
            self.assertNotIn("current", neighbors)
            self.assertEqual(neighbors["next"]["id"], second[0]["id"])
            self.assertEqual(neighbors["next"]["page"], 1)
        finally:
            self.client.post("/api/familiar", json={"word_id": wid, "value": False}).raise_for_status()

    def test_exam_examples_and_reference_are_loaded_with_the_card(self):
        book = self.engine.book
        card = self.client.get("/api/words/" + book.exact_word_id("curb")).json()
        example = card["exam_examples"][0]
        self.assertIn("curbing", example["en"])
        self.assertTrue(example["zh"])
        self.assertEqual(example["source"], "2026 英语一 · Text 4 · 第 2 段")
        self.assertTrue(example["url"].startswith(
            "https://english.deyideyi.com/papers/2026-eng1/text4/#:~:text="))
        indexed = [word for word in book.entries.values() if word.get("exam_location")]
        self.assertEqual(len(indexed), 4194)
        self.assertTrue(any(word["exam_location"]["host"] == "真题档案" for word in indexed))

    def test_annotated_senses_and_verified_lack_option(self):
        book = self.engine.book
        issue = self.client.get("/api/words/" + book.word_ids["issue"]).json()
        meanings = {row["pos"]: {part["text"]: part["emphasis"] for part in row["meanings"]}
                    for row in issue["display_senses"]}
        self.assertEqual(meanings["n."]["问题"], "key")
        self.assertEqual(meanings["vt."]["发布"], "rare")
        self.assertIsNone(meanings["vt."]["发行"])
        subject = self.client.get("/api/words/" + book.word_ids["subject"]).json()
        adjective = next(row for row in subject["display_senses"] if row["pos"] == "adj.")
        self.assertIn({"text": "受……支配的", "emphasis": "rare"}, adjective["meanings"])
        lack = self.client.get("/api/words/" + book.word_ids["lack"]).json()
        example = lack["exam_examples"][0]
        self.assertEqual(example["en"], "lack localized alert-issuing criteria.")
        self.assertTrue(example["zh"])
        self.assertIn("第 32 题 B 选项", example["source"])
        self.assertIn("/2025-eng2/text3/", example["url"])

    def test_examples_are_readable_without_answer_blanks(self):
        book = self.engine.book
        financial = book.entries[book.word_ids["financial"]]
        completed = next(e for e in financial["exam_examples"] if "2018 英语一" in e["source"])
        self.assertTrue(completed["en"].endswith("by its rigid management."))
        self.assertIn("僵化的管理", completed["zh"])
        for word in book.entries.values():
            for example in word["examples"] + word.get("exam_examples", []):
                self.assertFalse(has_example_gap(example), (word["word"], example["source"]))

    def test_web_entry(self):
        html = self.client.get("/")
        self.assertEqual(html.status_code, 200)
        self.assertIn("词间", html.text)
        self.assertTrue(self.client.get("/static-file-that-does-not-exist").status_code == 404)
        self.assertEqual(self.client.get("/assets/study.webp").status_code, 200)

    def test_notes_and_tutor_context(self):
        target = self.client.get("/api/words?q=adapt").json()["items"]
        wid = next(x["id"] for x in target if x["word"] == "adapt")
        reply = self.client.post("/api/ai/chat", json={"question":"adapt 的意思？","word_id":wid}).json()
        self.assertEqual(reply["mode"], "offline")
        self.assertIn("adapt", reply["answer"])
        result = self.client.post("/api/ai/summarize", json={"question":"adapt 的意思？","answer":reply["answer"]}).json()
        self.assertTrue(result["summary"])
        self.assertFalse(self.client.get("/api/profile").json()["notes"])
        note = {"word_id":wid,"body":"我需要区分 adapt 和 adopt","weak":True}
        self.assertEqual(self.client.post("/api/notes", json=note).status_code, 200)
        saved = self.client.get("/api/profile").json()["notes"][0]
        changed = dict(note, note_id=saved["id"], body="adapt to 表示适应")
        self.assertEqual(self.client.post("/api/notes", json=changed).status_code, 200)
        seen = []
        def record(messages, config):
            seen.extend(messages)
            return "模型回复样本"
        online = Tutor(self.engine, config={"LLM_API_KEY":"test"}, transport=record)
        self.assertEqual(online.chat("怎么搭配", [], wid)["mode"], "online")
        self.assertIn("adapt to 表示适应", seen[0]["content"])
        def unavailable(*_):
            raise URLError("断网")
        failed = Tutor(self.engine, config={"LLM_API_KEY":"test"}, transport=unavailable)
        self.assertEqual(failed.chat("怎么搭配", [], wid)["mode"], "offline")
        self.assertEqual(self.client.post(f"/api/notes/{saved['id']}/delete").status_code, 200)
        self.assertFalse(self.client.get("/api/profile").json()["notes"])

    def test_invalid_inputs(self):
        self.assertEqual(self.client.post("/api/goal", json={"goal":51}).status_code, 422)
        self.assertEqual(self.client.post("/api/notes", json={"body":"foo","weak":True}).status_code, 400)
        self.assertEqual(self.client.get("/api/words/no-such-word").status_code, 404)

    def test_notebooks_lookup_fallback_and_shared_notes(self):
        lexical = self.client.post("/api/lookup",json={"word":"veryunlikelylookupterm"}).raise_for_status().json()
        self.assertEqual(lexical["source"],"missing")
        known = self.client.post("/api/lookup",json={"word":"effect"}).raise_for_status().json()
        self.assertEqual(known["source"],"book")
        first = self.client.post("/api/notebooks",json={"name":"测试收藏甲","word_id":lexical["id"]}).json()["id"]
        second = self.client.post("/api/notebooks",json={"name":"测试收藏乙","word_id":lexical["id"]}).json()["id"]
        for _ in range(2):
            self.client.post(f"/api/notebooks/{first}/words",json={"word_id":lexical["id"]}).raise_for_status()
        self.assertEqual(len(self.client.get(f"/api/notebooks/{first}").json()["items"]),1)
        self.client.post(f"/api/notebooks/{first}/words",json={"word_id":lexical["id"],"add":False}).raise_for_status()
        self.assertEqual(self.client.get(f"/api/notebooks/{first}").json()["items"],[])
        self.assertEqual(self.client.get(f"/api/notebooks/{second}").json()["items"][0]["id"],lexical["id"])
        refs = [lexical["id"], known["id"]]
        saved = self.client.post("/api/notes",json={"body":"共享笔记","word_ids":refs}).raise_for_status().json()
        note_id = saved["id"]
        try:
            for ref in refs:
                self.assertEqual(self.engine.word(ref)["notes"][0]["id"],note_id)
            self.client.post("/api/notes",json={"note_id":note_id,"body":"共享笔记已编辑","word_ids":refs}).raise_for_status()
            self.assertEqual(self.engine.word(known["id"])["notes"][0]["body"],"共享笔记已编辑")
            self.client.post("/api/notes",json={"note_id":note_id,"body":"通用笔记","word_ids":[]}).raise_for_status()
            self.assertEqual(self.engine.word(known["id"])["notes"],[])
        finally:
            self.engine.delete_note(note_id)

    def test_lookup_sends_only_word_and_sentence_to_model(self):
        captured = []
        def fake_model(messages, _):
            captured.extend(messages)
            return '{"gloss":"模拟释义", "pos":"n.", "lemma":"noncegloss"}'
        tutor = Tutor(self.engine,config={"LLM_API_KEY":"test"},transport=fake_model)
        term, sentence = "noncegloss", "The author used noncegloss here."
        first = tutor.lookup(term,sentence)
        self.assertEqual(first["source"],"ai")
        self.assertEqual(json.loads(captured[1]["content"]),{"word":term,"sentence":sentence})
        self.assertEqual(tutor.lookup(term)["senses"],first["senses"])
        self.assertEqual(len(captured),2)

    def test_model_settings_save_test_offline_and_provider_switch(self):
        path = self.db_dir / "model-test.json"
        self.addCleanup(path.unlink, missing_ok=True)
        defaults = {"LLM_BASE_URL": "https://example.test", "LLM_MODEL": "example", "LLM_API_KEY": ""}
        config = ModelSettings(path, defaults)
        calls = []

        def fake_model(messages, private):
            calls.append((messages, private["LLM_BASE_URL"], private["LLM_API_KEY"]))
            return "OK"

        tutor = Tutor(self.engine, config_loader=config.current, transport=fake_model)
        with TestClient(create_app(self.engine, tutor, model_settings=config)) as client:
            self.assertEqual(client.get("/api/model").json()["mode"], "offline")
            fields = {"base_url": "https://example.test/v1/chat/completions", "model": "new-model",
                      "api_key": "test-key-not-for-display"}
            self.assertTrue(client.post("/api/model/test", json=fields).json()["ok"])
            self.assertEqual(calls[-1][0][0]["content"], "Please reply with OK only.")
            self.assertFalse(path.exists())
            self.assertEqual(client.post("/api/model", json=fields).json()["mode"], "online")
            self.assertNotIn(fields["api_key"], client.get("/api/model").text)
            self.assertEqual(calls[-1][1], "https://example.test/v1")
            self.assertEqual(client.post("/api/ai/chat", json={"question": "测试"}).json()["mode"], "online")
            other = dict(fields, base_url="https://different.test", api_key="")
            self.assertEqual(client.post("/api/model/test", json=other).status_code, 400)
            self.assertEqual(client.post("/api/model", json=dict(fields, enabled=False, api_key="")).status_code, 200)
            self.assertEqual(client.post("/api/ai/chat", json={"question": "测试"}).json()["mode"], "offline")

    def test_similar_options_outside_syllabus_have_feedback(self):
        engine = self.engine
        key = engine.book.word_ids["financial"]
        item = engine.book.question(key, "reverse", None)
        self.assertTrue(item["similar"])
        outside = next(o for o in item["options"] if o["word_id"] == "outside:finical")
        self.assertEqual(outside["label"], "finical")
        self.assertIsNotNone(engine.book.option_entry(outside["word_id"]))
        self.assertNotIn("finical", engine.book.word_ids)

    def test_chat_topics_match_explicit_words_and_keep_context_separate(self):
        effort = self.engine.book.word_ids["effort"]
        fields = {"question": "请告诉我adapt和adopt的区别", "word_id": effort}
        topic = self.client.post("/api/ai/topic", json=fields).json()
        self.assertEqual(topic["terms"], ["adapt", "adopt"])
        swapped = dict(fields, question="What is the difference between adopt and adapt?")
        self.assertEqual(self.client.post("/api/ai/topic", json=swapped).json()["key"], topic["key"])
        follow = dict(fields, question="能再举个例子吗？", active_terms=topic["terms"])
        self.assertEqual(self.client.post("/api/ai/topic", json=follow).json()["key"], topic["key"])
        outside = dict(fields, question="xylonym 的意思是什么")
        self.assertEqual(self.client.post("/api/ai/topic", json=outside).json()["terms"], ["xylonym"])
        general = dict(fields, general=True)
        self.assertEqual(self.client.post("/api/ai/topic", json=general).json()["key"], "general")
        concern = self.engine.book.word_ids["concern"]
        contextual = {"question": "这个词和 effect 有什么区别？", "word_id": concern}
        pair = self.client.post("/api/ai/topic", json=contextual).json()
        self.assertEqual(pair["terms"], ["concern", "effect"])
        self.assertEqual(pair["current_word"], "concern")
        rephrased = {"question": "effect 和 concern 的区别？", "word_id": effort}
        self.assertEqual(self.client.post("/api/ai/topic", json=rephrased).json()["key"], pair["key"])

        captured = []
        def fake_model(messages, _):
            captured.extend(messages)
            return "OK"

        tutor = Tutor(self.engine, config={"LLM_API_KEY": "test"}, transport=fake_model)
        tutor.chat(**fields, history=[])
        context = captured[0]["content"]
        self.assertIn('"word": "adapt"', context)
        self.assertIn('"word": "adopt"', context)
        self.assertNotIn('"word": "effort"', context)
        captured.clear()
        tutor.chat(**contextual, history=[])
        self.assertIn("“这个词”指代", captured[0]["content"])
        self.assertIn('"word": "effect"', captured[0]["content"])
        captured.clear()
        tutor.chat(**general, history=[])
        self.assertNotIn('"词卡"', captured[0]["content"])

