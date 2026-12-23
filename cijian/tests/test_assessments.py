import json
import tempfile
import unittest
from collections import Counter
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app import ROOT, create_app
from engine import Engine
from tutor import Tutor


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cijian-assessments-"))
        self.db = self.dir / "test.sqlite3"
        self.bank = self.dir / "papers.json"
        self.day = date(2026, 12, 3)
        groups = [{
            "id": f"2025-eng1-text{n}", "year": 2025, "scope":"eng1", "section": f"text{n}",
            "material": "An editorial about financial concern and public spending.",
            "shared": [], "label": f"Text {n}", "analysis_url":"https://example.test/analysis",
            "items":[{"number":"21","type":"choice","prompt":"What does the author discuss?",
                      "options":[{"id":"A","label":"A budget"},{"id":"B","label":"Literature"}],
                      "correct":"A"}],
        } for n in range(1,6)]
        self.bank.write_text(json.dumps(groups),encoding="utf-8")
        self.engine = Engine(self.db,ROOT / "data/book.json",today=lambda:self.day)
        self.client = TestClient(create_app(self.engine,Tutor(self.engine,config={}),exam_bank=self.bank))
        self.client.__enter__()
        self.addCleanup(self.clean_files)

    def clean_files(self):
        self.client.__exit__(None,None,None)
        for path in (self.bank,self.db,self.dir / "test.sqlite3-wal",self.dir / "test.sqlite3-shm"):
            path.unlink(missing_ok=True)
        self.dir.rmdir()

    def test_daily_mixed_questions_and_independent_miss_schedule(self):
        wid = self.engine.book.exact_word_id("financial")
        with self.engine._tx(True) as c:
            c.execute("UPDATE memory SET stage='learned',due='2026-12-10',wrong=30 WHERE id=?",(wid,))
        self.engine.save_note(None,wid,"考前复习",True)
        before = self.engine.home()
        run = self.client.post("/api/tests/daily",json={}).raise_for_status().json()
        self.assertEqual(Counter(q["type"] for q in run["items"]),{"cloze":4,"spelling":3,"distinguish":3})
        self.assertTrue(all("correct" not in q and "word_id" not in q for q in run["items"]))
        self.assertEqual(self.engine.home(),before)
        self.assertEqual(self.client.post("/api/tests/daily",json={}).json()["id"],run["id"])
        endpoint = "/api/tests/runs/" + run["id"]
        self.assertEqual(self.client.post(endpoint+"/submit").status_code,400)
        with self.engine._tx() as c:
            paper = json.loads(c.execute("SELECT paper FROM assessments WHERE id=?",(run["id"],)).fetchone()[0])
        for q in paper["items"]:
            value = q["correct"]
            if q["word_id"]==wid:
                value = next((o["id"] for o in q["options"] if o["id"] != value),"wrong")
            self.client.post(endpoint+"/draft",json={"item_id":q["id"],"value":value}).raise_for_status()
        self.assertEqual(len(self.client.get(endpoint).json()["drafts"]),10)
        result = self.client.post(endpoint+"/submit").raise_for_status().json()
        self.assertEqual(result["result"]["correct"],9)
        self.assertEqual(self.client.post(endpoint+"/submit").json(),result)
        with self.engine._tx() as c:
            self.assertEqual(c.execute("SELECT due FROM test_due WHERE wid=?",(wid,)).fetchone()[0],"2026-12-04")
        self.engine.delete_note(next(n["id"] for n in self.engine.word(wid)["notes"]))
        self.assertEqual(self.engine.home()["review_total"],0)
        self.day = date(2026,12,4)
        self.assertEqual(self.engine.home()["review_total"],1)

    def test_weekly_unique_run_and_hidden_analysis_until_submission(self):
        run = self.client.post("/api/tests/weekly",json={"scope":"eng1","count":5}).raise_for_status().json()
        self.assertEqual(run["period"],"2026-11-30")
        self.assertEqual(len(run["groups"]),5)
        self.assertTrue(all("matches" not in g and "analysis_url" not in g for g in run["groups"]))
        self.assertEqual(self.client.post("/api/tests/weekly",json={"scope":"mixed","count":1}).json()["id"],run["id"])
        path="/api/tests/runs/"+run["id"]
        for idx,q in enumerate(run["items"]):
            self.client.post(path+"/draft",json={"item_id":q["id"],"value":"B" if idx==0 else "A"}).raise_for_status()
        done = self.client.post(path+"/submit").raise_for_status().json()
        self.assertEqual(done["result"]["correct"],4)
        self.assertTrue(all(g["analysis_url"] for g in done["groups"]))
        financial = self.engine.book.exact_word_id("financial")
        self.assertIn(financial,{w["id"] for w in done["groups"][0]["vocabulary"]})
        self.client.post(path+"/mark",json={"item_id":run["items"][0]["id"],"word_id":financial}).raise_for_status()
        self.assertEqual(self.client.post(path+"/mark",json={
            "item_id":run["items"][0]["id"],"word_id":self.engine.book.exact_word_id("zebra")}).status_code,400)
        self.assertFalse(self.engine.home()["locked"])
