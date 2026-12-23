import json
import os
import socket
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import dist
from pathlib import Path
from threading import Thread

from agent import ChatCompletions, Dialogue, ModelError, execute_tool
from app import create_app
from layout import LAYOUTS, SEATS, TYPES
from library import (
    TZ, LibraryError, confirm, database, initialize, merge_criteria, next_window, normalize_criteria, parse_window, peak,
    preferences, propose, query, save_preferences, seed_days,
)


NOW = datetime(2026, 12, 9, 8, 15, tzinfo=TZ)
SLOT = {"date": "2026-12-10", "start": "06:00", "end": "06:30"}
ADJOINING = {**SLOT, "start": "06:30", "end": "07:00"}


def tool_message(name, args):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


class ScriptedModel:
    def __init__(self, *steps):
        self.steps = list(steps)
        self.received = []

    def __call__(self, messages):
        self.received.append(messages)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step if isinstance(step, dict) else {"content": step}


class DatabaseTest(unittest.TestCase):
    def setUp(self):
        fileno, name = tempfile.mkstemp(suffix=".sqlite3")
        os.close(fileno)
        path = Path(name)
        self.addCleanup(path.unlink, missing_ok=True)
        self.path = path
        self.model = ScriptedModel()
        self.app = create_app({"DATABASE": path, "CLOCK": lambda: NOW,
                               "MODEL_CLIENT": self.model, "TESTING": True})
        self.client = self.app.test_client()

    def state(self, floor=4, window=SLOT):
        response = self.client.post("/api/state", json={"floor": floor, "window": window})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def free_seat(self, floor=4):
        return next(key for key, state in self.state(floor)["seats"].items() if state["state"] == "free")

    def insert_booking(self, db, seat, owner="other-reader", window=SLOT, key="fixture"):
        start, end = parse_window(window, NOW)
        db.execute("INSERT INTO reservations VALUES (?, ?, ?, ?, ?, NULL)", (key, seat, owner, start, end))
        db.commit()

    def action(self, action, **args):
        response = self.client.post("/api/appointment", json={"action": action, **args})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["confirmation"]

    def send(self, message, thread="test-thread"):
        response = self.client.post("/api/chat", json={"thread": thread, "text": message})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def test_map_geometry_and_numbering(self):
        self.assertEqual(len(LAYOUTS[4]["seats"]), 304)
        self.assertEqual(len(LAYOUTS[5]["seats"]), 181)
        self.assertEqual({s["type"] for s in SEATS.values()}, TYPES.keys())
        self.assertEqual({int(s["number"]) for s in SEATS.values() if s["floor"] == 4 and s["zone"] == "out"},
                         set(range(1, 249)))
        self.assertEqual({int(s["number"]) for s in SEATS.values() if s["floor"] == 5 and s["zone"] == "out"},
                         set(range(1, 124)))
        self.assertEqual(SEATS["4-out-021"]["neighbors"], {"across": "4-out-022"})
        self.assertEqual(SEATS["5-in-001"]["neighbors"]["left"], "5-in-058")
        for seat in SEATS.values():
            for other in seat["neighbors"].values():
                self.assertIn(seat["id"], SEATS[other]["neighbors"].values())
        self.assertTrue(all(s["distance"]["quiet"] is None for s in LAYOUTS[5]["seats"]))
        for floor, layout in LAYOUTS.items():
            elevators = [m for m in layout["markers"] if m["kind"] == "elevator"]
            self.assertEqual(len(elevators), 1)
            working = elevators[0]
            self.assertTrue(working["active"])
            far = SEATS[f"{floor}-in-025"]
            direct = dist((far["x"], far["y"]), (working["x"], working["y"]))
            self.assertGreater(far["distance"]["elevator"], direct + 30, floor)

    def test_damage_limit_on_fresh_and_existing_databases(self):
        for floor, total in ((4, 304), (5, 181)):
            self.assertEqual(self.state(floor)["counts"]["broken"], total // 100)
        key = self.free_seat()
        with database(self.path) as db:
            self.insert_booking(db, key)
            db.execute("UPDATE seat_condition SET broken=1 WHERE seat_id<>?", (key,))
            db.commit()
        initialize(self.path)
        for floor, total in ((4, 304), (5, 181)):
            state = self.state(floor)
            self.assertLessEqual(state["counts"]["broken"] / total, .01)
            initialize(self.path)
            self.assertEqual(state["seats"], self.state(floor)["seats"])
        self.assertEqual(self.state()["seats"][key]["state"], "occupied")

    def test_map_candidates_follow_tool_order_across_floors(self):
        self.model.steps.extend([
            tool_message("query_seats", {"mode": "availability", "floor": floor, "window": SLOT})
            for floor in (5, 4)
        ] + ["两层都有空位。"])
        result = self.send("两层各给几个候选座位")
        self.assertEqual(result["highlights"], [s for t in result["trace"] for s in t["result"]["sample_seats"]])
        self.assertEqual(result["window"], SLOT)
        self.assertEqual([s["floor"] for s in result["highlights"]], [5, 5, 5, 4, 4, 4])

    def test_map_only_shows_the_two_compared_seats_until_tie_is_resolved(self):
        args = {"mode": "recommend", "floor": 4, "window": SLOT}
        self.model.steps.extend([
            tool_message("query_seats", args), "请比较两个座位。",
            tool_message("query_seats", args), "已按顺序列出候选。",
        ])
        first = self.send("明天早上六点到六点半帮我选四楼的座位")
        self.assertTrue(first["tied"])
        self.assertEqual(first["highlights"], first["trace"][0]["result"]["seats"][:2])
        second = self.send("都可以，直接选")
        self.assertFalse(second["tied"])
        self.assertEqual(second["highlights"], second["trace"][0]["result"]["seats"])
        self.assertEqual(len(second["highlights"]), 3)

    def test_time_bounds(self):
        self.assertEqual(parse_window(SLOT, NOW)[1] - parse_window(SLOT, NOW)[0], 1800)
        self.assertEqual(parse_window({"now": True}, NOW)[1] - parse_window({"now": True}, NOW)[0], 1)
        for window in [{**SLOT, "start": "05:30"}, {**SLOT, "start": "06:15"},
                       {**SLOT, "date": "2026-12-11"}, {**SLOT, "end": "06:00"},
                       {**SLOT, "end": "22:30"}, {"now": True}]:
            with self.subTest(window=window), self.assertRaises(LibraryError):
                parse_window(window, NOW, booking=True)
        with self.assertRaises(LibraryError):
            parse_window({**SLOT, "date": "2026-12-09"}, NOW, booking=True)
        late = NOW.replace(hour=23, minute=50)
        self.assertEqual(next_window(late), {**SLOT, "end": "07:00"})

    def test_reserve_replay_adjoining_and_cancel(self):
        key = self.free_seat()
        card = self.action("book", seat_id=key, window=SLOT)
        token = {"token": card["token"]}
        result = self.client.post("/api/confirm", json=token).json
        self.assertTrue(result["ok"])
        self.assertEqual(self.client.post("/api/confirm", json=token).json, result)
        self.assertEqual(self.state()["seats"][key]["state"], "mine")
        another = self.free_seat(5)
        response = self.client.post("/api/appointment", json={"action": "book", "seat_id": another, "window": SLOT})
        self.assertEqual(response.json["code"], "my_overlap")
        other_card = self.action("book", seat_id=key, window=ADJOINING)
        self.assertTrue(self.client.post("/api/confirm", json={"token": other_card["token"]}).json["ok"])
        cancel = self.action("cancel", reservation_id=result["reservation"]["id"])
        self.assertTrue(self.client.post("/api/confirm", json={"token": cancel["token"]}).json["ok"])
        self.assertEqual(self.state()["seats"][key]["state"], "free")
        self.assertEqual(self.state(window=ADJOINING)["seats"][key]["state"], "mine")

    def test_reproduce_stale_seat_conflict(self):
        key = self.free_seat()
        card = self.action("book", seat_id=key, window=SLOT)
        with database(self.path) as db:
            self.insert_booking(db, key)
        response = self.client.post("/api/confirm", json={"token": card["token"]})
        self.assertEqual(response.json["code"], "occupied")
        self.assertFalse(self.client.get("/api/reservations").json["reservations"])

    def test_concurrent_confirmation_creates_at_most_one_reservation(self):
        key = self.free_seat()
        cards = [self.action("book", seat_id=key, window=SLOT) for _ in range(2)]

        def commit(card):
            with database(self.path) as db:
                return confirm(db, NOW, card["token"])

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(commit, cards))
        self.assertEqual(sum(r["ok"] for r in results), 1)
        self.assertIn("my_overlap", {r.get("code") for r in results})

    def test_peak_counts_simultaneous_neighbors(self):
        occupancy = {
            "left": [{"starts": 5, "ends": 20, "cancelled_at": None}],
            "right": [{"starts": 20, "ends": 40, "cancelled_at": 32}],
            "across": [{"starts": 25, "ends": 45, "cancelled_at": None}],
        }
        self.assertEqual(peak(occupancy, occupancy, 0, 60), 2)
        self.assertEqual(peak(occupancy, occupancy, 32, 60), 1)
        self.assertEqual(peak(["left", "right"], occupancy, 0, 60), 1)

    def test_full_floor_and_hard_filter(self):
        self.state()
        start, end = parse_window(SLOT, NOW)
        with database(self.path) as db:
            before = query(db, start, end, "recommend", criteria=normalize_criteria([
                {"feature": "floor", "operator": "is", "value": "5", "required": True},
                {"feature": "quiet", "operator": "near", "required": True},
            ]))
            self.assertEqual(before["seats"], [])
            self.assertIn("隔音椅", before["message"])
            db.executemany("INSERT INTO reservations VALUES (?, ?, 'fixture', ?, ?, NULL)",
                           [(f"full-{s['id']}", s["id"], start, end) for s in LAYOUTS[4]["seats"]])
            db.commit()
        state = self.state()
        self.assertEqual(state["counts"]["free"], 0)
        self.assertEqual(sum(state["counts"].values()), 304)

    def test_priority_and_tie(self):
        start, end = parse_window(SLOT, NOW)
        density = {"feature": "density", "operator": "low", "required": False}
        elevator = {"feature": "elevator", "operator": "near", "required": False}
        with database(self.path) as db:
            seed_days(db, NOW)
            self.insert_booking(db, SEATS["4-out-021"]["neighbors"]["across"])
            tied = query(db, start, end, "recommend", 4, normalize_criteria([density]))
            self.assertIn("question", tied)
            ordered = query(db, start, end, "recommend", 4, normalize_criteria([density, elevator]),
                            skip_tie=True)
            best = ordered["seats"][0]
            free_quiet = [s for s in ordered["seats"] if not s["density"]]
            self.assertEqual(best["density"], 0)
            self.assertEqual(SEATS[best["id"]]["distance"]["elevator"],
                             min(SEATS[s["id"]]["distance"]["elevator"] for s in free_quiet))

    def test_saved_preference_and_current_override(self):
        saved = normalize_criteria([
            {"feature": "floor", "operator": "is", "value": "4", "required": True},
            {"feature": "type", "operator": "is", "value": "4-inner", "required": True},
            {"feature": "density", "operator": "low", "required": False},
        ])
        with database(self.path) as db:
            save_preferences(db, saved)
            result = execute_tool(db, NOW, Dialogue(), "query_seats",
                                  {"mode": "recommend", "floor": 5, "window": SLOT}, "这次去五楼")
            self.assertTrue(result["seats"])
            self.assertTrue(all(seat["floor"] == 5 for seat in result["seats"]))
            self.assertEqual(preferences(db), saved)
        self.assertEqual(merge_criteria([], saved), saved)
        reloaded = self.client.get("/api/bootstrap").json["preferences"]
        self.assertEqual(reloaded[0]["text"], "4楼")

    def test_row_preference_filter_rank_and_memory(self):
        inner = {"feature": "row_side", "operator": "is", "value": "inner", "required": True}
        outer = {**inner, "value": "outer"}
        three = {"feature": "type", "operator": "is", "value": "4-three", "required": True}
        with self.assertRaises(LibraryError):
            normalize_criteria([{**inner, "value": "4-inner"}])
        self.model.steps.extend([
            tool_message("query_seats", {"mode": "recommend", "window": SLOT, "criteria": [three, inner]}),
            "已找到靠内圈座位。",
        ])
        answer = self.send("四楼外圈三排桌，只看靠内圈")
        self.assertTrue(answer["highlights"])
        self.assertTrue(all(s["row_label"] == "靠内圈" and SEATS[s["id"]]["type"] == "4-three"
                            for s in answer["highlights"]))
        self.client.post("/api/preferences", json={"thread": "test-thread", "action": "last"})
        self.assertIn("靠内圈", self.client.get("/api/bootstrap").json["preferences"][1]["text"])
        with database(self.path) as db:
            for criteria, expected in (([], "inner"), ([outer], "outer"), ([{**outer, "required": False}], "outer")):
                result = execute_tool(db, NOW, Dialogue(), "query_seats",
                                      {"mode": "recommend", "window": SLOT, "criteria": criteria}, "推荐")
                self.assertTrue(result["seats"])
                self.assertTrue(all(s["row_side"] == expected for s in result["seats"]))
            self.assertEqual(preferences(db)[1]["value"], "inner")
            computer = {**three, "value": "5-computer"}
            self.assertEqual(merge_criteria([computer], [inner]), [computer])
            self.assertEqual(merge_criteria([inner], [computer]), [inner])
            result = execute_tool(db, NOW, Dialogue(), "query_seats",
                                  {"mode": "recommend", "window": SLOT, "criteria": [computer, outer]}, "推荐")
            self.assertEqual(result["seats"], [])
            self.assertIn("靠外圈", result["message"])

    def test_ask_followup_and_grounded_trace(self):
        self.model.steps.extend([
            "你要查询哪个日期和起止时间？",
            tool_message("query_seats", {"mode": "availability", "floor": 5, "window": SLOT}),
            "五楼有空位。",
        ])
        first = self.send("那五楼还有位吗")
        self.assertEqual(first["trace"], [])
        second = self.send("明天 06:00 到 06:30")
        self.assertEqual(second["trace"][0]["tool"], "query_seats")
        details = second["trace"][0]["result"]
        self.assertGreater(details["matched_by_floor"]["5"], 0)
        self.assertEqual(details["matched_count"], details["matched_by_floor"]["5"])
        self.assertTrue(any(message.get("content") == "那五楼还有位吗"
                            for message in self.model.received[1] if message["role"] == "user"))
        self.assertEqual(self.model.received[2][-1]["role"], "tool")

    def test_filtered_counts_do_not_use_preview_length_or_whole_floor(self):
        for kind, side in (("5-computer", None), ("5-two", "outer")):
            criteria = [{"feature": "type", "operator": "is", "value": kind, "required": True}]
            if side:
                criteria.append({"feature": "row_side", "operator": "is", "value": side, "required": True})
            state = self.state(5)["seats"]
            matching = {k for k, s in SEATS.items() if s["type"] == kind and state[k]["state"] == "free"
                        and (not side or s.get("row_side") == side)}
            self.assertGreater(len(matching), 3)
            self.model.steps.extend([
                tool_message("query_seats", {"mode": "availability", "window": SLOT, "floor": 5, "criteria": criteria}),
                "样例有 3 席，所以全层只有 3 席。",
            ])
            response = self.send("有多少个符合条件的空位？")
            value = response["trace"][0]["result"]
            self.assertEqual(value["matched_count"], len(matching))
            self.assertEqual(value["matched_by_floor"], {"5": len(matching)})
            self.assertEqual(len(value["sample_seats"]), 3)
            self.assertEqual(response["highlights"], value["sample_seats"])
            self.assertTrue(all(s["id"] in matching for s in response["highlights"]))
            self.assertIn(f"{len(matching)} 个空位", response["answer"])
            self.assertIn("靠外圈" if side else "环形电脑座", response["answer"])
            self.assertNotIn("全层", response["answer"])
            self.assertEqual(json.loads(self.model.received[-1][-1]["content"]), value)

    def test_filtered_zero_preserves_relaxation_suggestion(self):
        args = {"mode": "availability", "floor": 5, "window": SLOT,
                "criteria": [{"feature": "quiet", "operator": "near", "required": True}]}
        self.model.steps.extend([tool_message("query_seats", args), "很多空位"])
        result = self.send("五楼必须靠近隔音椅的空位有几个？")
        self.assertIn("0 个", result["answer"])
        self.assertIn("隔音椅", result["answer"])
        self.assertEqual(result["highlights"], [])

    def test_scope_merges_floor_table_and_side_regardless_of_condition_order(self):
        for kind, expected in (("4-four", "四楼外圈四排桌中靠内圈的两排"),
                               ("4-three", "四楼外圈三排桌中靠内圈的一排"),
                               ("4-two", "四楼外圈两排桌中靠内圈的一排")):
            criteria = [{"feature": feature, "operator": "is", "value": value, "required": True}
                        for feature, value in [("row_side", "inner"), ("floor", "4"), ("type", kind)]]
            args = {"mode": "availability", "window": SLOT, "criteria": criteria}
            with database(self.path) as db:
                seed_days(db, NOW)
                result = execute_tool(db, NOW, Dialogue(), "query_seats", args, "查靠内圈的空位")
            self.assertEqual(result["scope_label"], expected)

    def test_number_lookup_disambiguates_identical_numbers_and_reuses_ids(self):
        with database(self.path) as db:
            seed_days(db, NOW)
            for floor, zone, number in [(4, "in", 1), (4, "out", 1), (5, "in", 1), (4, "out", 189)]:
                args = {"mode": "availability", "floor": floor, "zone": zone, "seat_number": number, "window": SLOT}
                value = execute_tool(db, NOW, Dialogue(), "query_seats", args, "只查这一席")
                key = f"{floor}-{zone}-{number:03}"
                self.assertEqual(value["seat"]["id"], key)
                previous = {"mode": "availability", "seat_id": key, "window": SLOT}
                self.assertEqual(value, execute_tool(db, NOW, Dialogue(), "query_seats", previous, "再查它"))

    def test_invalid_seat_fields_never_fall_back_to_broad_search(self):
        common = {"mode": "availability", "window": SLOT}
        with database(self.path) as db:
            for fields in ({"floor": 4, "seat_number": 1}, {"seat_number": 1, "zone": "out"}, {"seat_id": None},
                           {"floor": 4, "zone": "in", "seat_number": 189},
                           {"floor": 4, "zone": "out", "seat_number": True},
                           {"floor": 4, "zone": "out", "seat_number": 1, "seat_id": "4-out-002"},
                           {"floor": 5, "seat_id": "4-out-189"}):
                with self.subTest(fields=fields), self.assertRaises(LibraryError) as raised:
                    execute_tool(db, NOW, Dialogue(), "query_seats", {**common, **fields}, "查座")
                self.assertEqual(raised.exception.code, "invalid_seat")

    def test_invalid_seat_stops_repeated_guesses(self):
        args = {"mode": "availability", "window": SLOT, "seat_id": "4-outer-189"}
        self.model.steps.append(tool_message("query_seats", args))
        result = self.send("查四楼外圈的座位")
        self.assertEqual(len(self.model.received), 1)
        self.assertEqual(result["trace"][0]["result"]["code"], "invalid_seat")
        self.assertIn("核对", result["answer"])

    def test_single_seat_answer_and_pin_use_actual_state(self):
        key = self.free_seat()
        entry = SEATS[key]
        args = {"mode": "availability", "floor": 4, "zone": entry["zone"],
                "seat_number": int(entry["number"]), "window": SLOT}
        for expected in ("空闲", "已被预约"):
            self.model.steps.extend([tool_message("query_seats", args), "整层有 3 个空位。"])
            result = self.send("只查这一个")
            self.assertEqual([s["id"] for s in result["highlights"]], [key])
            self.assertIn(entry["label"], result["answer"])
            self.assertIn(expected, result["answer"])
            if expected == "空闲":
                with database(self.path) as db:
                    self.insert_booking(db, key)

    def test_first_recommendation_requires_preference(self):
        self.model.steps.extend([
            tool_message("query_seats", {"mode": "recommend", "window": SLOT}),
            "你最在意座位类型还是周边人少？也可以说随便。",
        ])
        result = self.send("帮我在钱伟长图书馆找个座位，明早六点到六点半")
        self.assertEqual(result["trace"][0]["result"]["code"], "need_preference")
        self.assertFalse(result["highlights"])

    def test_text_confirms_only_pending_action(self):
        key = self.free_seat()
        self.model.steps.extend([
            tool_message("manage_reservations", {"action": "book", "seat_id": key, "window": SLOT}),
            "请确认预约。",
        ])
        result = self.send("我想约这个座", "booking-chat")
        self.assertTrue(result["confirmation"])
        self.assertFalse(self.client.get("/api/reservations").json["reservations"])
        mismatch = self.send("确认取消", "booking-chat")
        self.assertIn("不同", mismatch["answer"])
        self.assertFalse(self.client.get("/api/reservations").json["reservations"])
        self.assertTrue(self.send("就约这个", "booking-chat")["trace"][0]["result"]["ok"])
        self.assertEqual(self.state()["seats"][key]["state"], "mine")

    def test_memory_requires_explicit_save_or_confirmation(self):
        criteria = [{"feature": "water", "operator": "near", "required": False}]
        self.model.steps.extend([
            tool_message("remember_preferences", {"criteria": criteria}), "请确认这些偏好。",
        ])
        result = self.send("今天坐茶水间近一点")
        self.assertTrue(result["memory_confirmation"])
        self.assertFalse(self.client.get("/api/bootstrap").json["preferences"])
        self.send("确认保存")
        self.assertEqual(self.client.get("/api/bootstrap").json["preferences"][0]["text"], "靠近茶水间")
        self.model.steps.extend([tool_message("query_seats", {"mode": "recommend", "window": SLOT}), "有合适的座位。"])
        self.assertTrue(self.send("按之前的偏好找座", "new-reader-chat")["highlights"])

    def test_tool_error_and_model_timeout_keep_map_operational(self):
        self.model.steps.extend([
            tool_message("query_seats", {"mode": "availability", "floor": 3, "window": SLOT}),
            ModelError("模型服务连接失败或超时。稍后可重试。"),
        ])
        result = self.send("帮我找三楼")
        self.assertEqual(result["trace"][0]["result"]["code"], "invalid_floor")
        self.assertTrue(result["error"])
        card = self.action("book", seat_id=self.free_seat(), window=SLOT)
        self.assertTrue(self.client.post("/api/confirm", json={"token": card["token"]}).json["ok"])

    @unittest.skipUnless(sys.platform == "win32", "persistent web credentials use Windows DPAPI")
    def test_model_settings_persist_without_returning_the_key(self):
        key = "temporary-synthetic-model-key"
        data = {"base_url": "https://example.test/v1/chat/completions",
                "model": "sample-chat", "api_key": key}
        saved = self.client.post("/api/model-settings", json=data)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertNotIn(key, saved.get_data(as_text=True))
        with database(self.path) as db:
            row = db.execute("SELECT protected_key FROM model_settings").fetchone()
            self.assertNotIn(key.encode(), row["protected_key"])
        restarted = create_app({"DATABASE": self.path, "CLOCK": lambda: NOW, "TESTING": True}).test_client()
        status = restarted.get("/api/model-settings").json
        self.assertEqual(status["base_url"], "https://example.test/v1")
        self.assertEqual(status["model"], "sample-chat")
        self.assertTrue(status["configured"])
        self.assertTrue(restarted.get("/api/bootstrap").json["model_ready"])
        retained = restarted.post("/api/model-settings", json={**data, "api_key": "", "model": "other-chat"})
        self.assertEqual(retained.status_code, 200)
        switched = restarted.post("/api/model-settings", json={**data, "api_key": "",
                                                               "base_url": "https://different.test/v1"})
        self.assertEqual(switched.json["code"], "key_required")
        self.assertEqual(restarted.get("/api/model-settings").json["model"], "other-chat")

    def test_model_settings_reject_foreign_origin_and_invalid_endpoint(self):
        data = {"base_url": "http://example.test/v1", "model": "sample-chat", "api_key": "test-key"}
        response = self.client.post("/api/model-settings/test", json=data)
        self.assertEqual(response.json["code"], "invalid_provider")
        cross = self.client.post("/api/model-settings", json=data, headers={"Origin": "https://example.test"})
        self.assertEqual(cross.json["code"], "local_settings_only")


class CompatibilityTest(unittest.TestCase):
    def test_http_tool_round_trip(self):
        captured = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                captured.append((self.path, body))
                if body["messages"][-1]["role"] == "tool":
                    reply = {"content": "四楼有空位，可在地图查看。"}
                else:
                    reply = tool_message("query_seats", {"mode": "availability", "floor": 4, "window": SLOT})
                encoded = json.dumps({"choices": [{"message": reply}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, *_):
                pass

        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        except socket.error as error:
            self.fail(f"Cannot bind local HTTP test adapter: {error}")
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        fileno, name = tempfile.mkstemp(suffix=".sqlite3")
        os.close(fileno)
        path = Path(name)
        self.addCleanup(path.unlink, missing_ok=True)
        app = create_app({"DATABASE": path, "CLOCK": lambda: NOW, "TESTING": True,
                          "MODEL_CLIENT": ChatCompletions(f"http://127.0.0.1:{server.server_port}/v1", "test-model", "test-key")})
        result = app.test_client().post("/api/chat", json={"thread": "http-test", "text": "明早六点半前四楼有位吗"}).json
        self.assertIn("有空位", result["answer"])
        self.assertEqual(result["trace"][0]["result"]["floor"], 4)
        self.assertEqual([entry[0] for entry in captured], ["/v1/chat/completions"] * 2)
        self.assertEqual(captured[0][1]["tool_choice"], "auto")
        self.assertEqual(captured[1][1]["messages"][-1]["tool_call_id"], "call_1")


if __name__ == "__main__":
    unittest.main()
