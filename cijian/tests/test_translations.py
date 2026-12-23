"""No external calls: deterministic tutor responses and an isolated study database."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app import create_app, ROOT
from engine import Engine
from model_settings import ModelSettings
from tutor import Tutor

EN = "Not all measures are effective."
ZH = "并非所有措施都有效。"
DRAFT = "所有测量都无效。"


def feedback():
    return dict(summary="检查词义与否定范围", detail="not all 表示部分否定", score=1,
                errors=[dict(kind="词义", span="measures", actual="测量", expected="措施", reason="这里指行动",
                             quiz=dict(lemma="measure", sentence="They took measures to save water.",
                                       answer="措施", others=["测量", "尺寸", "程度"],
                                       explanation="took measures 指采取行动。")),
                        dict(kind="否定", span="Not all", actual="所有", expected="并非所有", reason="部分否定")])


class TranslationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        self.day = date(2026, 12, 1)
        self.card = {"key":"intro"}
        self.calls = []
        self.result = feedback()
        self.engine = Engine(path/"test.db", ROOT/"data/book.json", today=lambda:self.day)
        config = ModelSettings(path/"model.json", {"LLM_BASE_URL":"http://localhost","LLM_API_KEY":"","LLM_MODEL":"test"})
        tutor = Tutor(self.engine,config={},transport=self.transport,config_loader=config.current)
        bank = ROOT / "data" / "weekly_exams.sample.json"
        self.client = TestClient(create_app(self.engine, tutor, config, exam_bank=bank))
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        self.settings = dict(enabled=True,base_url="http://localhost",model="test")
        self.client.post("/api/model",json=self.settings).raise_for_status()

    def transport(self, messages, config):
        self.calls.append(json.loads(messages[1]["content"]))
        return json.dumps(self.result)

    def post(self, path, **body):
        return self.client.post("/api/translations/"+path, json=body).raise_for_status().json()

    def grade(self):
        return self.post("trial", **self.card, draft=DRAFT)

    def reviews(self):
        return self.client.get("/api/translations/records").raise_for_status().json()

    def test_wrong_twice_schedules_only_one_sense(self):
        wid=self.engine.book.exact_word_id("measure")
        self.engine.familiar(wid,True)
        self.engine.set_goal(0)
        for attempt in range(2):
            data = self.grade()
            if attempt == 0:
                self.assertNotIn("answer", data["errors"][0]["quiz"])
                self.assertNotIn("explanation", data["errors"][0]["quiz"])
                self.assertEqual(self.reviews()["items"][0]["pending"],["measures"])
            args = dict(revision=data["revision"], index=0, choice="尺寸")
            checked = self.post("verify", **args)
            self.assertEqual(self.post("verify", **args),checked)
            quiz = checked["errors"][0]["quiz"]
            self.assertEqual(quiz["status"], "due")
            self.assertEqual(quiz["selected"], "尺寸")
            self.assertEqual(quiz["answer"], "措施")
            self.assertEqual(quiz["explanation"], "took measures 指采取行动。")
            self.assertEqual(self.post("trial", **self.card)["errors"][0]["quiz"],quiz)
        self.assertEqual(self.engine.home()["review_total"],0)
        self.assertEqual(self.engine.home()["translation_pending"],1)
        self.assertEqual(self.reviews()["words"][0]["word_id"],wid)
        self.day += timedelta(days=1)
        self.assertEqual(self.engine.home()["review_total"],1)
        task = self.engine.session("review")
        self.assertEqual(task["kind"],"sense")
        token = task["quiz"]["token"]
        self.assertFalse(self.post("review", token=token, choice="测量")["correct"])
        self.assertTrue(self.post("review", token=token, choice="措施")["correct"])
        self.assertEqual(self.engine.session("review")["kind"],"done")
        self.assertEqual(self.engine.home()["translation_pending"],0)
        self.assertTrue(self.engine.home()["checked"])
        self.assertEqual(self.engine.word(wid)["status"],"familiar")
        self.assertEqual(len(self.calls),2)

    def test_correct_skip_cache_stale_and_offline(self):
        for choice in ["措施",""]:
            data=self.grade()
            verified=self.post("verify",revision=data["revision"], index=0, choice=choice)
            self.assertEqual(self.post("trial",**self.card),verified)
        self.result={"summary":"意思准确","errors":[]}
        latest=self.post("trial",**self.card,draft=ZH)
        self.assertEqual(len(self.calls),3)
        url="/api/translations/"
        self.assertEqual(self.client.post(url+"verify",json=dict(revision=data["revision"],index=0,choice="尺寸")).status_code,400)
        for malformed in [None, {"summary":"bad"}]:
            self.result=malformed
            self.assertEqual(self.client.post(url+"trial",json=dict(self.card,draft=DRAFT)).status_code,400)
        self.client.post("/api/model",json=dict(self.settings,enabled=False)).raise_for_status()
        self.assertEqual(self.client.post(url+"trial",json=dict(self.card,draft=DRAFT)).status_code,400)
        self.assertEqual(self.post("trial",**self.card),latest)
        self.day+=timedelta(days=1)
        self.assertFalse(self.reviews()["words"])

    def test_long_translation_keeps_valid_feedback_when_quiz_and_score_are_incomplete(self):
        service = self.client.app.state.translation
        en = EN + "\n\nWe prefer more understated styles. These choices affect our self-esteem."
        draft = DRAFT + "我们偏爱更夸张的风格。这些选择会影响我们的自律。"
        response = feedback()
        response["score"] = "无法评分"
        response["errors"] += [
            dict(kind="词义", span="understated", actual="夸张", expected="低调",
                 reason="这里说的是不张扬的风格。", quiz={"answer":"低调"}),
            dict(kind="词义", span="self-esteem", actual="自律", expected="自尊",
                 reason="指对自己的评价。", quiz=None),
            dict(kind="句法", span="not in the source", expected="示例", reason="无出处。"),
        ]
        self.result = response
        data = service.grade("test-long", en, ZH, draft, maximum=15)
        self.assertIsNone(data["score"])
        self.assertTrue(data["partial"])
        self.assertEqual([e["span"] for e in data["errors"]],
                         ["measures", "Not all", "understated", "self-esteem"])
        self.assertIsNotNone(data["errors"][0]["quiz"])
        self.assertIsNone(data["errors"][2]["quiz"])
        self.assertIsNone(data["errors"][3]["quiz"])
        self.assertEqual(service.latest("test-long"), data)

        response["errors"][0]["quiz"]["others"] = ["措施"] * 3
        second = service.grade("test-long", en, ZH, draft, maximum=15)
        self.assertEqual(second["errors"][0]["quiz"], data["errors"][0]["quiz"])
        self.assertEqual(len(second["errors"]), len(data["errors"]))

    def test_missing_quiz_can_be_generated_for_single_sense_and_reviewed(self):
        service = self.client.app.state.translation
        en = "People feel connected. Such feelings of connection markedly dip when entering a long gap."
        self.result = {"summary":"词义误译", "errors":[dict(
            kind="词义", span="dip", actual="增强", expected="下降", reason="此处说的是亲近感降低。")]}
        key = "test-dip"
        result = service.grade(key,en,"亲近感下降。","亲近感增强。")
        self.assertIsNone(result["errors"][0]["quiz"])
        quiz = dict(lemma="dip",sentence="Sales often dip after the holiday season.",answer="下降",
                    others=["保持稳定","迅速增长","停止"],explanation="节后销量有所下降。")
        malformed = dict(quiz, others=["上升"]*3)
        attempts = iter([malformed,quiz])
        service.tutor.transport = lambda *_: json.dumps(next(attempts))
        args = dict(revision=result["revision"],index=0)
        generated = self.post("quiz",**args)
        question = generated["errors"][0]["quiz"]
        self.assertEqual(question["sentence"],quiz["sentence"])
        self.assertEqual(set(question["options"]),{quiz["answer"],*quiz["others"]})
        self.assertNotIn("answer",question)
        self.assertEqual(self.post("quiz",**args),generated)
        self.assertEqual(self.engine.home()["translation_pending"],0)
        checked = self.post("verify", **args, choice="迅速增长")
        self.assertEqual(checked["errors"][0]["quiz"]["answer"],"下降")
        self.day += timedelta(days=1)
        review = self.engine.session("review")["quiz"]
        self.assertEqual(len(review["options"]),4)
        self.assertTrue(self.post("review",token=review["token"],choice="下降")["correct"])

    def test_phrase_mislabeled_as_word_can_generate_followup_including_saved_records(self):
        service = self.client.app.state.translation
        self.result = {"summary":"短语误译", "errors":[dict(
            kind="词义", span="meanings attributed to them", actual="愿意付多少钱",
            expected="赋予它们的含义", reason="attribute a meaning to something 指赋予某物含义。")]}
        path = "test-phrase"
        data = service.grade(path, "Consider the meanings attributed to them.", "想想赋予它们的含义。",
                             "想想人们愿意付多少钱。")
        self.assertEqual(data["errors"][0]["kind"], "搭配")
        self.assertIsNone(data["errors"][0]["quiz"])

        # Emulate a stored diagnosis from before the classification fix.
        with self.engine._tx(True) as c:
            raw = json.loads(c.execute("SELECT body FROM translation_latest WHERE source=?", (path,)).fetchone()[0])
            raw["errors"][0]["kind"] = "词义"
            c.execute("UPDATE translation_latest SET body=? WHERE source=?", (json.dumps(raw), path))
        self.assertEqual(service.latest(path)["errors"][0]["kind"], "搭配")
        self.result = {"en":"We attribute different meanings to the same gesture.",
                       "zh":"我们赋予同一个手势不同的含义。"}
        extra = self.post("retry", revision=data["revision"], index=0)
        self.assertEqual(extra, self.result)
        self.assertEqual(self.calls[-1]["考点"], "搭配")
        self.assertEqual(self.calls[-1]["目标表达"], "meanings attributed to them")
        self.assertEqual(self.engine.home()["translation_pending"], 0)

    def test_corrected_translation_retains_pending_and_scheduled_sense(self):
        original = self.grade()
        args = dict(revision=original["revision"], index=0, choice="尺寸")
        self.result = {"summary":"意思准确", "errors":[]}
        corrected = self.post("trial", **self.card, draft=ZH)
        self.assertEqual(corrected["summary"], "意思准确")
        self.assertEqual(corrected["draft"], ZH)
        self.assertTrue(corrected["errors"][0]["previous"])
        self.assertEqual(corrected["errors"][0]["quiz"], original["errors"][0]["quiz"])
        self.assertEqual(self.reviews()["items"][0]["pending"], ["measures"])
        self.assertEqual(self.client.post("/api/translations/verify",json=args).status_code,400)
        verified = self.post("verify", **dict(args, revision=corrected["revision"]))
        scheduled = verified["errors"][0]["quiz"]
        self.assertEqual(scheduled["status"], "due")
        self.assertEqual(scheduled["selected"], "尺寸")

        corrected_again = self.post("trial", **self.card, draft=ZH)
        self.assertEqual(corrected_again["errors"][0]["quiz"], scheduled)
        self.result = feedback()
        same_error = self.grade()
        self.assertEqual(len(same_error["errors"]), len(original["errors"]))
        self.assertEqual(same_error["errors"][0]["quiz"], scheduled)
        self.assertEqual(self.reviews()["words"][0]["due"], scheduled["due"])
        self.day += timedelta(days=1)
        self.assertEqual(self.engine.session("review")["kind"], "sense")

    def test_new_sentence_and_regrade(self):
        data=self.grade()
        self.result={"en":"Not all birds can fly.","zh":"并非所有鸟都会飞。"}
        extra=self.post("retry",revision=data["revision"],index=1)
        self.assertEqual(self.calls[-1]["考点"],"否定")
        self.result={"summary":"意思正确","errors":[]}
        args=dict(parent=data["revision"],en=extra["en"])
        child=self.post("trial",**args,draft=extra["zh"])
        self.assertEqual(self.post("trial",**args),child)
        self.assertEqual(self.post("trial",**self.card)["extra"],extra)
        self.assertEqual(len(self.calls),3)

    def test_sentence_and_isolated_settings(self):
        self.assertEqual(self.client.get("/api/translations/sentence?word=address").status_code,200)
        self.assertEqual(self.client.get("/api/home").status_code,200)
        self.assertEqual(self.client.get("/local/model.json").status_code,404)
        self.assertEqual(self.client.get("/api/translations/menu").json()["model"]["model"],"test")

    def test_both_exam_formats(self):
        exams=self.client.get("/api/translations/menu").json()["exams"]
        for scope,maximum in [("英语一",2),("英语二",15)]:
            key=next(e["key"] for e in exams if scope in e["label"])
            item=self.client.get("/api/translations/sentence",params={"key":key}).json()
            self.result={"summary":"意思准确","errors":[],"score":maximum}
            data=self.post("trial",key=key,draft=item["zh"])
            self.assertEqual(data["maximum"],maximum)
            self.assertEqual(bool(self.calls[-1]["篇章上下文"]),maximum==2)
            self.assertEqual(self.post("trial",key=key),data)

    def test_daily_five_refresh_self_assessment_and_rollover(self):
        endpoint = "/api/translations/daily"
        before = self.engine.home()
        plan = self.client.get(endpoint).raise_for_status().json()
        self.assertEqual(len({q["en"] for q in plan["items"]}),5)
        for q in plan["items"]:
            self.assertNotRegex(q["en"], r"…|\.{2,}")
        self.assertEqual(plan,self.client.get(endpoint).json())
        self.assertEqual(before,self.engine.home())
        for n,item in enumerate(plan["items"],1):
            args = dict(day=plan["day"],key=item["key"],draft="自己翻译的句子")
            self.post("daily/self",**args)
            self.post("daily/self",**args)
            self.assertEqual(self.engine.home()["translation_done"], n)
        self.assertFalse(self.calls)
        self.assertFalse(self.engine.home()["checked"])
        self.assertTrue(all(i["method"]=="self" for i in self.client.get(endpoint).json()["items"]))
        self.day += timedelta(days=1)
        tomorrow = self.client.get(endpoint).json()
        self.assertEqual(self.engine.home()["translation_done"],0)
        self.assertFalse({i["en"] for i in plan["items"]} & {i["en"] for i in tomorrow["items"]})
        self.assertEqual(self.client.post(endpoint+"/self", json=args).status_code,400)
        self.assertEqual(self.client.post("/api/translations/trial",json=args).status_code,400)
        self.assertFalse(self.calls)

    def test_daily_success_failure_and_sense_review(self):
        plan = self.client.get("/api/translations/daily").raise_for_status().json()
        card = plan["items"][0]
        args = dict(day=plan["day"], key=card["key"],draft=DRAFT)
        self.result = {}
        self.assertEqual(self.client.post("/api/translations/trial",json=args).status_code,400)
        self.assertEqual(self.engine.home()["translation_done"],0)
        self.result = dict(summary="翻译准确",errors=[])
        self.post("trial",**args)
        latest = self.post("trial",**args)
        self.assertEqual(self.engine.home()["translation_done"],1)
        self.assertEqual(self.post("trial",key=card["key"],day=plan["day"]),latest)
        self.post("trial",key=plan["items"][1]["key"],draft=ZH)
        self.assertEqual(self.engine.home()["translation_done"],1)
        self.assertIsNone(self.post("trial",key=plan["items"][1]["key"],day=plan["day"]))
