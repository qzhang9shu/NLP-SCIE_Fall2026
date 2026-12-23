import json
import os
import tempfile
import unittest
from datetime import datetime
from itertools import combinations
from math import ceil, dist
from pathlib import Path
from unittest.mock import patch

from agent import ModelError
from app import create_app
from campus import ALL_SEATS, EAST_GATE_2, GRAPH, PLANS, VENUES, route
from library import TZ, LibraryError, database, initialize, parse_window, public_window, seed_days
from planner import plan, lookup, evaluate


NOW = datetime(2026, 12, 21, 8, 15, tzinfo=TZ)
EXAMPLE = [
    dict(venue="qwc", floor=4, period="morning", book=True),
    dict(venue="liuyun", period="noon"),
    dict(venue="study", period="afternoon"),
]
NIGHT = dict(date="2026-12-21", start="23:00", end_date="2026-12-22", end="02:00")


def tool(name, args):
    return {"tool_calls": [dict(id="step", function=dict(name=name, arguments=json.dumps(args)))]}


class MapTest(unittest.TestCase):
    def test_capacity_chairs_and_numbering(self):
        self.assertEqual(len(ALL_SEATS), 1220)
        study = PLANS["study", 1]["seats"]
        self.assertEqual(
            {s["code"] for s in study},
            {f"{z}{i:03}" for z, n in zip("ABC", [18, 171, 114]) for i in range(1, n + 1)},
        )
        for venue, n in [("study", 303), ("liuyun", 120), ("shuixiu", 96), ("yixin", 116), ("shanming", 100)]:
            layout = PLANS[venue, 1]
            self.assertEqual(len(layout["seats"]), n)
            for a, b in combinations(layout["seats"], 2):
                self.assertGreater(dist((a["x"], a["y"]), (b["x"], b["y"])), 14)
            for s in layout["seats"]:
                for key in s["neighbors"].values():
                    self.assertIn(s["id"], ALL_SEATS[key]["neighbors"].values())
        self.assertEqual(len(PLANS["liuyun", 1]["desks"]), 30)
        self.assertEqual(sum(d["capacity"] == 2 for d in PLANS["shuixiu", 1]["desks"]), 16)

    def test_all_fifteen_pairs(self):
        for a, b in combinations(VENUES, 2):
            leg = route(a, b)
            points = leg["points"]
            self.assertEqual(points[0], VENUES[a]["point"])
            self.assertEqual(points[-1], VENUES[b]["point"])
            self.assertEqual(leg["meters"], route(b, a)["meters"])
            self.assertEqual(
                leg["meters"], round(sum(GRAPH[p][q] for p, q in zip(points, points[1:])) * 1000 / 990)
            )
            self.assertEqual(leg["minutes"], ceil(leg["meters"] / 75))

    def test_overnight_bounds(self):
        a, b = parse_window(NIGHT, NOW, True, "study")
        self.assertEqual(public_window(a, b), NIGHT)
        self.assertEqual(b - a, 10800)
        last = dict(date="2026-12-22", start="23:30", end="24:00")
        self.assertEqual(public_window(*parse_window(last, NOW, True, "study")), last)
        with self.assertRaises(LibraryError):
            parse_window(NIGHT, NOW, True, "qwc")
        with self.assertRaises(LibraryError):
            parse_window(dict(NIGHT, end_date="2026-12-23"), NOW, True, "study")

    def test_southern_crossing_and_round_trip(self):
        for west in ("study", "shuixiu"):
            for east in ("liuyun", "qwc"):
                points = route(west, east)["points"]
                self.assertIn(EAST_GATE_2, points)
                self.assertIn((1020, 783), points)
                self.assertNotIn((991, 351), points)
                self.assertEqual(points[::-1], route(east, west)["points"])
        visits = ["study", "shuixiu", "qwc", "liuyun", "study"]
        legs = [route(a, b) for a, b in zip(visits, visits[1:])]
        self.assertEqual([EAST_GATE_2 in leg["points"] for leg in legs], [False, True, False, True])
        self.assertLess(sum(leg["meters"] for leg in legs), 1900)

    def test_right_turn_facilities_and_nearest_toilet(self):
        layout = PLANS["study", 1]
        markers = layout["markers"]
        door = next(m for m in markers if m["kind"] == "gate2")
        outside = [m for m in markers if m["x"] > door["x"] and m["y"] > door["y"]]
        self.assertEqual({m["kind"] for m in outside}, {"toilet", "water"})
        toilets = [(m["x"], m["y"]) for m in markers if m["kind"] == "toilet"]
        self.assertEqual(len(toilets), 2)
        for seat in layout["seats"]:
            nearest = min(dist((seat["x"], seat["y"]), pos) for pos in toilets)
            self.assertEqual(seat["distance"]["toilet"], round(nearest))
        self.assertEqual(ALL_SEATS["study-A001"]["band"]["water"], "near")
        self.assertEqual(ALL_SEATS["study-B043"]["band"]["toilet"], "near")


class CampusTest(unittest.TestCase):
    def setUp(self):
        f, path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(f)
        self.path = Path(path)
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.steps = []

        def model(messages):
            stage = self.steps.pop(0)
            if isinstance(stage, Exception):
                raise stage
            return stage

        self.client = create_app(
            dict(DATABASE=self.path, CLOCK=lambda: NOW, MODEL_CLIENT=model, TESTING=True)
        ).test_client()

    def post(self, path, **args):
        return self.client.post("/api/" + path, json={"thread": "campus-test", **args}).get_json()

    def ask(self, stops=EXAMPLE, **args):
        self.steps.extend([tool("plan_itinerary", dict(stops=stops, **args)), dict(content="推荐如下")])
        return self.post("chat", text="上午预约钱伟长四楼，中午留韵吃饭，下午图书楼学习")

    def test_zone_followup_after_lunch_edit(self):
        question = "下午改坐 B 区，其他不变。"
        self.assertTrue(self.post("chat", thread="fresh-chat", text=question)["clarification"])
        original = self.ask([EXAMPLE[0], EXAMPLE[1], dict(EXAMPLE[2], book=True)])["itinerary"]
        for text, change in [("午餐换成水秀，其他安排不变。", dict(index=1, venue="shuixiu")),
                             (question, dict(index=2, zone="B"))]:
            self.steps.extend([tool("plan_itinerary", dict(update=True, stops=[change])), dict(content="已更新")])
            result = self.post("chat", text=text)
            self.assertEqual(result["trace"][0]["tool"], "plan_itinerary")
        stops = result["itinerary"]["stops"]
        self.assertEqual([s["window"] for s in stops], [s["window"] for s in original["stops"]])
        self.assertEqual(stops[0]["floor"], 4)
        self.assertEqual(stops[1]["venue"], "shuixiu")
        self.assertEqual(stops[2]["seats"][0]["zone"], "B")
        self.assertEqual([c["index"] for c in result["confirmations"]], [0, 2])

    def test_example_and_edit(self):
        result = self.ask()
        self.assertEqual(len(result["confirmations"]), 1)
        self.assertEqual(result["confirmations"][0]["index"], 0)
        data = result["itinerary"]
        self.assertEqual(len(data["legs"]), 2)
        self.assertEqual([s["window"]["start"] for s in data["stops"]], ["09:00", "11:30", "13:00"])
        for s in data["stops"]:
            self.assertEqual(s["status"], "ready")
            seat = s["seats"][0]
            state = self.post(
                "state", venue=s["venue"], floor=seat["floor"], window=(s.get("meal") or s)["window"]
            )
            self.assertEqual(state["seats"][seat["id"]]["state"], "free")
            self.assertEqual(state["counts"]["free"], s["matched_count"])
        changed = self.ask([dict(index=1, venue="shuixiu")], update=True)["itinerary"]
        self.assertNotEqual(data["meters"], changed["meters"])
        self.assertEqual(changed["stops"][0]["seats"], data["stops"][0]["seats"])
        changed = self.ask([dict(index=2, zone="B"), dict(index=0, floor=5)], update=True)["itinerary"]
        self.assertEqual(changed["stops"][0]["seats"][0]["floor"], 5)
        self.assertEqual(changed["stops"][1]["venue"], "shuixiu")
        self.assertEqual(changed["stops"][2]["seats"][0]["zone"], "B")

    def test_combinations_explicit_time_and_comparison(self):
        data = self.ask([dict(venue="library", period="morning"), dict(venue="dining", period="noon")])[
            "itinerary"
        ]
        self.assertEqual(len(data["combinations"]), 8)
        self.assertEqual(data["meters"], min(s["meters"] for s in data["combinations"]))
        overlap = [dict(venue=v, window=dict(start="12:00", end="12:30")) for v in ("liuyun", "shuixiu")]
        self.assertFalse(self.ask(overlap, compare=True)["itinerary"]["legs"])
        data = self.ask(overlap)["itinerary"]
        self.assertGreater(data["legs"][0]["shortfall"], 0)
        self.assertEqual(data["stops"][1]["window"]["start"], "12:00")

    def test_skipped_and_shortened(self):
        with database(self.path) as db:
            data = plan(db, NOW.replace(hour=14), EXAMPLE)
            self.assertEqual([s["status"] for s in data["stops"]], ["past", "past", "ready"])
            self.assertEqual(data["stops"][-1]["window"]["start"], "14:30")
            self.assertEqual(data["legs"], [])

    def test_two_cards_conflict_and_replay(self):
        result = self.ask([EXAMPLE[0], dict(EXAMPLE[2], book=True)])
        first, second = result["confirmations"]
        self.assertIn("多张", self.post("chat", text="确认")["answer"])
        self.assertEqual(self.client.get("/api/reservations").json["reservations"], [])
        done = self.post("confirm", token=first["token"])
        self.assertTrue(done["ok"])
        self.assertEqual(done, self.post("confirm", token=first["token"]))
        state = self.post("state", venue="study", window=first["window"])
        free = next(k for k, v in state["seats"].items() if v["state"] == "free")
        self.assertEqual(
            self.post("appointment", action="book", seat_id=free, window=first["window"])["code"],
            "my_overlap",
        )
        self.assertEqual(self.post("chat", text="确认预约")["confirmed_token"], second["token"])

    def test_night_book_cancel(self):
        state = self.post("state", venue="study", window=NIGHT)
        key = next(k for k, v in state["seats"].items() if v["state"] == "free")
        card = self.post("appointment", action="book", seat_id=key, window=NIGHT)["confirmation"]
        done = self.post("confirm", token=card["token"])
        self.assertEqual(done["reservation"]["window"], NIGHT)
        key2 = self.post("appointment", action="cancel", reservation_id=done["reservation"]["id"])["confirmation"]
        self.assertTrue(self.post("confirm", token=key2["token"])["ok"])
        self.assertEqual(self.post("state", venue="study", window=NIGHT)["seats"][key]["state"], "free")

    def test_dining_arrival_and_groups(self):
        w = dict(start="11:30", end="12:30")
        a, b = parse_window(w, NOW, venue="shuixiu")
        with database(self.path) as db:
            db.execute("INSERT INTO reservations VALUES ('next','shuixiu-S001','other',?,?,NULL)", (a + 1800, b))
            for n in range(1, 5):
                r = lookup(db, dict(people=n), "shuixiu", a, b)
                self.assertEqual(len(r["seats"]), n)
                self.assertEqual(len({s["table"] for s in r["seats"]}), 1)
                self.assertEqual(r["matched_count"], 96)
            for s in PLANS["shuixiu", 1]["seats"]:
                if int(s["number"]) % 2:
                    db.execute("INSERT INTO reservations VALUES (?,?,'other',?,?,NULL)", (s["id"], s["id"], a, b))
            r = lookup(db, dict(people=3), "shuixiu", a, b)
            self.assertEqual((r["matched_count"], r["table_count"], r["seats"]), (48, 0, []))

        self.assertEqual(
            self.post("appointment", action="book", seat_id="shuixiu-S001", window=w)["code"], "not_bookable"
        )

    def test_station_timeout_and_retry(self):
        def unreliable(db, spec, v, *args):
            if v == "liuyun":
                raise TimeoutError
            return lookup(db, spec, v, *args)

        with patch("planner.lookup", side_effect=unreliable):
            data = self.ask()
        self.assertEqual([s["status"] for s in data["itinerary"]["stops"]], ["ready", "error", "ready"])
        retry = self.post("itinerary/retry", index=1)
        self.assertEqual(retry["itinerary"]["stops"][1]["status"], "ready")
        self.assertEqual(retry["confirmations"], data["confirmations"])

    def test_bad_station_and_no_tool(self):
        result = self.ask([EXAMPLE[0], dict(venue="unknown"), dict(venue="study", zone="D", period="afternoon")])
        self.assertEqual([s["status"] for s in result["itinerary"]["stops"]], ["ready", "error", "error"])
        self.steps.extend([dict(content="还有 99 个空位。"), tool("weather", {}), ModelError("超时")])
        self.assertIn("未匹配", self.post("chat", text="明天的电影")["answer"])
        self.assertIn("留韵", self.post("chat", text="天气")["answer"])
        self.assertIn("当前模型调用失败", self.post("chat", text="还有座吗")["answer"])

    def test_mixed_and_repair(self):
        self.steps.extend(
            [
                tool("query_seats", dict(mode="bad")),
                tool("query_seats", dict(venue="liuyun", period="noon", mode="availability")),
                dict(content="99 个空位"),
            ]
        )
        r = self.post("chat", text="留韵中午有座吗，菜单有哪些？")
        self.assertIn("暂不支持", r["answer"])
        self.assertIn("到店", r["answer"])
        self.assertTrue(r["highlights"])

    def test_study_query_and_distance(self):
        self.steps.extend(
            [
                tool(
                    "query_seats",
                    dict(
                        venue="study",
                        period="afternoon",
                        zone="C",
                        mode="recommend",
                        criteria=[dict(feature="gate2", operator="near", required=False)],
                    ),
                ),
                dict(content="已找到"),
            ]
        )
        r = self.post("chat", text="图书楼下午13:00–16:00 C区靠近2号门")
        distances = [ALL_SEATS[s["id"]]["distance"]["gate2"] for s in r["highlights"]]
        self.assertTrue(distances)
        self.assertEqual(distances, sorted(distances))
        self.assertTrue(all(s["zone"] == "C" for s in r["highlights"]))

    def test_preexisting_days_and_repeat_seed(self):
        with database(self.path) as db:
            db.execute("INSERT INTO seeded_days VALUES ('2026-12-21')")
            db.execute("INSERT INTO reservations VALUES ('old','4-out-001','local-reader',1,2,NULL)")
            db.commit()
            seed_days(db, NOW)
            before = db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
            self.assertGreater(before, 500)
        initialize(self.path)
        with database(self.path) as db:
            seed_days(db, NOW)
            self.assertEqual(before, db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0])
            self.assertEqual(
                db.execute("SELECT seat_id FROM reservations WHERE id='old'").fetchone()[0], "4-out-001"
            )
            self.assertEqual(db.execute("SELECT COUNT(*) FROM seeded_days").fetchone()[0], 12)

    def test_explicit_adjustment_date_and_closed_meal(self):
        stops = [
            dict(venue="qwc", window={"date": "2026-12-22", "start": "09:00", "end": "11:30"}),
            dict(venue="liuyun", period="noon", date="2026-12-22"),
        ]
        result = self.ask(stops)["itinerary"]
        self.assertEqual(result["stops"][1]["window"]["start"], "11:30")
        self.assertEqual(result["stops"][1]["meal"]["window"]["start"], "11:40")
        self.assertEqual(result["legs"][0]["shortfall"], 0)
        amended = self.ask([dict(index=1, venue="shuixiu")], update=True)["itinerary"]
        self.assertEqual(amended["stops"][1]["window"]["date"], "2026-12-22")
        self.assertEqual(self.post("state", venue="liuyun", window=dict(start="14:00"))["code"], "closed")

    def test_partial_model_timeout_never_fabricates_result(self):
        self.steps.extend([tool("plan_itinerary", dict(stops=EXAMPLE)), ModelError("连接失败")])
        r = self.post("chat", text="查三站")
        self.assertTrue(r["error"])
        self.assertIn("当前模型调用失败", r["answer"])
        self.assertEqual(len(r["itinerary"]["stops"]), 3)
        self.assertEqual(len(r["confirmations"]), 1)
        self.assertEqual(self.client.get("/api/reservations").json["reservations"], [])

    def test_invalid_args_only_one_repair(self):
        self.steps.extend([tool("query_seats", {}), tool("query_seats", dict(mode="bad"))])
        r = self.post("chat", text="查座")
        self.assertEqual(len(r["trace"]), 2)
        self.assertTrue(r["error"])
        self.assertFalse(r["highlights"])

    def test_area_filters_and_wrong_seat(self):
        self.steps.extend(
            [
                tool(
                    "query_seats",
                    dict(mode="availability", venue="study", zone="C", seat_number=109, period="afternoon"),
                ),
                dict(content="虚构99席"),
                tool("query_seats", dict(mode="availability", venue="study", zone="C", seat_number=115)),
            ]
        )
        r = self.post("chat", text="下午 C109 有人吗")
        self.assertIn("C109", r["answer"])
        self.assertEqual(r["highlights"][0]["id"], "study-C109")
        self.assertNotIn("虚构", r["answer"])
        r = self.post("chat", text="C115呢")
        self.assertEqual(r["trace"][0]["result"]["code"], "invalid_seat")

    def test_lunch_peak_and_declared_capacity(self):
        for venue in ("liuyun", "shuixiu", "yixin", "shanming"):
            early = self.post("state", venue=venue, window=dict(start="10:30"))
            busy = self.post("state", venue=venue, window=dict(start="12:00"))
            self.assertLess(busy["counts"]["free"], early["counts"]["free"])
            self.assertFalse(busy["bookable"])
            self.assertEqual(sum(busy["counts"].values()), len(PLANS[venue, 1]["seats"]))

    def test_west_dining_tables_and_search(self):
        for venue, prefix, total, tables in (("yixin", "Y", 116, 34), ("shanming", "M", 100, 30)):
            layout = self.client.get(f"/api/layout/{venue}/1").json
            self.assertEqual(len(layout["desks"]), tables)
            self.assertEqual(sum(d["capacity"] == 2 for d in layout["desks"]), 10)
            self.assertEqual(
                [s["code"] for s in layout["seats"]], [f"{prefix}{i:03}" for i in range(1, total + 1)]
            )
            start, end = parse_window(dict(start="10:30"), NOW, venue=venue)
            with database(self.path) as db:
                for n in range(1, 5):
                    seats = lookup(db, dict(people=n), venue, start, end)["seats"]
                    self.assertEqual(len(seats), n)
                    self.assertEqual(len({s["table"] for s in seats}), 1)
                seat = lookup(db, dict(seat_number=total), venue, start, end, "availability")["seat"]
                self.assertEqual(seat["id"], f"{venue}-{prefix}{total}")
            self.assertEqual(
                self.post("appointment", action="book", seat_id=seat["id"], window=dict(start="10:30"))["code"],
                "not_bookable",
            )
            self.assertEqual(self.post("state", venue=venue, window=dict(start="14:00"))["code"], "closed")

    def test_west_dining_single_seat_chat(self):
        for venue, name, prefix, last in [("yixin", "益新", "Y", 116), ("shanming", "山明", "M", 100)]:
            args = dict(
                venue=venue, zone=prefix, seat_number=last, window=dict(start="11:00"), mode="availability"
            )
            self.steps.extend([tool("query_seats", args), dict(content="已查询")])
            result = self.post("chat", text=f"上午11点{name}的{prefix}{last}座位空吗？")
            self.assertIn(f"{prefix}{last}", result["answer"])
            self.assertIn("到店", result["answer"])
            with database(self.path) as db:
                with self.assertRaisesRegex(LibraryError, f"{prefix}001–{prefix}{last}"):
                    lookup(db, dict(seat_number=last + 1), venue, 0, 1)

    def test_west_dining_comparison_and_route_choice(self):
        names = ["yixin", "shanming", "liuyun", "shuixiu"]
        comparison = self.ask([dict(venue=v, period="noon", people=2) for v in names], compare=True)["itinerary"]
        self.assertEqual(comparison["legs"], [])
        self.assertEqual({s["venue"] for s in comparison["stops"] if len(s["seats"]) == 2}, set(names))
        trip = self.ask([dict(venue="study", period="morning"), dict(venue="dining", period="noon")])["itinerary"]
        self.assertEqual(len(trip["combinations"]), 4)
        self.assertEqual(trip["stops"][1]["venue"], "yixin")
        changed = self.ask([dict(index=1, venue="shanming")], update=True)["itinerary"]
        self.assertEqual(changed["legs"][0]["target"], "shanming")
        self.assertEqual(changed["stops"][0]["window"], trip["stops"][0]["window"])

    def test_speed_retimes_without_rebooking_and_persists(self):
        self.assertEqual(self.client.get("/api/bootstrap").json["walking_speed"], 75)
        original = self.ask(
            [
                dict(venue="liuyun", period="evening"),
                dict(venue="study", window=dict(start="18:00", end="21:00"), book=True),
            ]
        )
        self.assertEqual(original["itinerary"]["legs"][0]["shortfall"], 1)
        slow = self.post("walking-speed", speed=60)["metrics"]
        self.assertEqual(slow["minutes"], 14)
        self.assertEqual(slow["legs"][0]["shortfall"], 4)
        self.assertIn("还差 4 分钟", "".join(slow["warnings"]))
        self.assertTrue(any(c["venue"] == "yixin" for item in slow["suggestions"] for c in item["changes"]))
        fast = self.post("walking-speed", speed=90)["metrics"]
        self.assertEqual(fast["minutes"], 10)
        self.assertEqual(fast["warnings"], [])
        self.assertEqual(slow["legs"][0]["points"], fast["legs"][0]["points"])
        self.assertTrue(self.post("confirm", token=original["confirmation"]["token"])["ok"])
        self.assertTrue(self.post("itineraries", plan_id=original["plan_id"], title="晚上学习")["ok"])
        self.client = create_app(dict(DATABASE=self.path, CLOCK=lambda: NOW, TESTING=True)).test_client()
        self.assertEqual(self.client.get("/api/bootstrap").json["walking_speed"], 90)
        reopened = self.post("itineraries/" + original["plan_id"] + "/open", date="2026-12-22")
        self.assertEqual(reopened["itinerary"]["minutes"], 10)

    def test_speed_input_validation(self):
        self.assertTrue(self.post("walking-speed", speed=68)["ok"])
        for speed in [0, -5, 301, 60.5, True, "75", None]:
            response = self.client.post("/api/walking-speed", json=dict(speed=speed))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json["code"], "invalid_speed")
        self.assertEqual(self.client.get("/api/bootstrap").json["walking_speed"], 68)

    def test_follow_up_requires_missing_hall_or_window_before_booking(self):
        for text, part in [("明天上午去钱伟长图书馆", "开始和结束时间"), ("上午约9点到10点", "钱伟长图书馆")]:
            reply = self.post("chat", text=text, thread="clarify-" + str(len(text)))
            self.assertTrue(reply["clarification"])
            self.assertIn(part, reply["answer"])
            self.assertEqual(reply["trace"], [])
            self.assertFalse(reply["highlights"])
            self.assertIsNone(reply["confirmation"])
        self.assertIn("24 小时", self.post("chat", text="明天上午去图书馆")["answer"])
        self.assertIn("结束时间", self.post("chat", text="图书楼")["answer"])
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0], 0)
        self.steps.extend(
            [
                tool(
                    "query_seats",
                    dict(
                        venue="study",
                        window=dict(date="2026-12-22", start="09:00", end="10:00"),
                        mode="recommend",
                    ),
                ),
                dict(content="推荐如下"),
            ]
        )
        result = self.post("chat", text="9点到10点")
        self.assertEqual(result["window"]["date"], "2026-12-22")
        self.assertEqual(result["highlights"][0]["venue"], "study")

    def test_edit_preferences_priority_validation_and_clear(self):
        criteria = [
            dict(feature="zone", operator="is", value="B", required=True),
            dict(feature="gate2", operator="near", required=False),
        ]
        self.assertTrue(self.post("preferences", action="edit", criteria=criteria)["ok"])
        self.assertFalse(self.post("preferences", action="edit", criteria=[criteria[0]] * 2)["ok"])
        self.assertFalse(self.post("preferences", action="edit")["ok"])
        saved = self.client.get("/api/bootstrap").json["preferences"]
        self.assertEqual([x["feature"] for x in saved], ["zone", "gate2"])
        self.assertTrue(saved[0]["required"])
        with database(self.path) as db:
            stops = plan(db, NOW, [EXAMPLE[2]])["stops"]
            self.assertTrue(stops[0]["seats"])
            self.assertTrue(all(s["zone"] == "B" for s in stops[0]["seats"]))
        self.assertEqual(self.post("preferences", action="edit", criteria=[])["preferences"], [])
        self.assertEqual(self.client.get("/api/bootstrap").json["preferences"], [])

    def test_long_route_respects_original_and_offers_real_shortcut(self):
        direct = self.ask()["itinerary"]
        self.assertIn("相邻空档足够", "".join(direct["warnings"]))
        self.assertFalse(any(l["shortfall"] for l in direct["legs"]))
        self.assertLess(direct["meters"], 1000)
        data = self.ask([*EXAMPLE, dict(venue="qwc", period="evening")])["itinerary"]
        self.assertIn("步行较远", "".join(data["warnings"]))
        self.assertEqual(data["stops"][2]["venue"], "study")
        shorter = next(s for s in data["suggestions"] if s["kind"] == "walk")
        self.assertGreater(shorter["saved"], 0)
        self.assertEqual(shorter["meters"] + shorter["saved"], data["meters"])
        self.assertEqual(shorter["changes"][0]["venue"], "qwc")
        self.assertTrue(shorter["changes"][0]["seats"])

    def test_study_water_recommendation(self):
        spec = dict(
            venue="study",
            period="afternoon",
            criteria=[dict(feature="water", operator="near", required=True)],
        )
        stop = self.ask([spec])["itinerary"]["stops"][0]
        self.assertTrue(stop["seats"])
        for s in stop["seats"]:
            self.assertEqual(ALL_SEATS[s["id"]]["band"]["water"], "near")

    def test_conflict_checked_shift_and_no_compare_warning(self):
        specs = [
            dict(venue="qwc", window=dict(start="09:00", end="11:00")),
            dict(venue="study", window=dict(start="10:30", end="12:30")),
        ]
        data = self.ask(specs)["itinerary"]
        self.assertIn("时段重叠", "".join(data["warnings"]))
        later = next(s for s in data["suggestions"] if s["kind"] == "time")["changes"][0]
        self.assertEqual(later["window"]["start"], "11:30")
        self.assertEqual(later["window"]["end"], "13:30")
        self.assertTrue(later["seats"])
        self.assertEqual(data["stops"][1]["window"]["start"], "10:30")
        self.assertFalse(self.ask(specs, compare=True)["itinerary"]["warnings"])

    def test_existing_booking_conflict_is_avoided(self):
        card = self.ask()["confirmation"]
        self.assertTrue(self.post("confirm", token=card["token"])["ok"])
        data = self.ask([dict(venue="study", window=dict(start="09:00", end="10:00"))])["itinerary"]
        self.assertIn("已有预约", data["warnings"][0])
        self.assertEqual(data["suggestions"][0]["changes"][0]["window"]["start"], "11:00")

    def test_clearance_to_nearby_rows(self):
        def radius(code):
            s = ALL_SEATS["study-" + code]
            return dist((776, 632), (s["x"], s["y"]))

        self.assertGreater(radius("A010") - radius("B097"), 24)
        self.assertGreater(radius("C095") - radius("C109"), 30)

    def test_booking_conflict_offers_checked_next_slot(self):
        existing = self.ask()["confirmation"]
        self.assertTrue(self.post("confirm", token=existing["token"])["ok"])
        w = existing["window"]
        other = self.post("state", venue="study", window=w)
        key = next(k for k, v in other["seats"].items() if v["state"] == "free")
        conflict = self.post("appointment", action="book", seat_id=key, window=w)
        self.assertEqual(conflict["code"], "my_overlap")
        self.assertIn("可改选", conflict["message"])
        self.assertEqual(len(self.client.get("/api/reservations").json["reservations"]), 1)

    def test_alternative_hall_labels_dropped_zone(self):
        result = self.ask(
            [EXAMPLE[0], EXAMPLE[1], dict(EXAMPLE[2], zone="B"), dict(venue="qwc", period="evening")]
        )["itinerary"]
        self.assertEqual(result["stops"][2]["seats"][0]["zone"], "B")
        shortcut = next(s for s in result["suggestions"] if s["kind"] == "walk")
        self.assertIn("分区", shortcut["changes"][0]["relaxed"])

    def test_five_stops_dinner_short_by_one_minute(self):
        specs = [
            dict(venue="study", zone="B", window=dict(start="08:00", end="12:00"), book=True),
            dict(venue="shuixiu", period="noon"),
            dict(
                venue="qwc",
                floor=4,
                window=dict(start="13:00", end="17:00"),
                criteria=[dict(feature="water", operator="near", required=False)],
                book=True,
            ),
            dict(venue="liuyun", period="evening"),
            dict(venue="study", zone="A", window=dict(start="18:00", end="21:00"), book=True),
        ]
        result = self.ask([dict(s, date="2026-12-22") for s in specs])
        trip = result["itinerary"]
        self.assertEqual([s["status"] for s in trip["stops"]], ["ready"] * 5)
        self.assertEqual([c["index"] for c in result["confirmations"]], [0, 2, 4])
        lunch, dinner = (trip["stops"][i] for i in [1, 3])
        for meal, hour in ((lunch, 12), (dinner, 17)):
            self.assertEqual(meal["window"], dict(date="2026-12-22", start=f"{hour}:00", end=f"{hour+1}:00"))
            self.assertEqual(meal["meal"]["window"], dict(date="2026-12-22", start=f"{hour}:10", end=f"{hour}:50"))
        self.assertEqual([l["shortfall"] for l in trip["legs"]], [0, 0, 0, 1])
        self.assertIn("还差 1 分钟", "".join(trip["warnings"]))
        options = {s["kind"]: s for s in trip["suggestions"]}
        swap = options["meal"]
        self.assertEqual(swap["changes"][0]["venue"], "shuixiu")
        self.assertEqual(swap["changes"][0]["window"], dinner["window"])
        self.assertEqual([x["minutes"] for x in swap["legs"]][-2:], [7, 6])
        self.assertEqual(swap["saved"], -20)
        time_change = options["time"]["changes"][0]
        self.assertEqual(time_change["index"], 4)
        self.assertEqual(time_change["window"], dict(date="2026-12-22", start="18:30", end="21:30"))
        self.assertEqual(result["confirmations"][-1]["window"]["start"], "18:00")
        for proposal in trip["suggestions"]:
            for change in proposal["changes"]:
                state = self.post(
                    "state",
                    venue=change["venue"],
                    floor=change["seats"][0]["floor"],
                    window=(change.get("meal") or change)["window"],
                )
                self.assertEqual(state["seats"][change["seats"][0]["id"]]["state"], "free")
        self.assertEqual(self.client.get("/api/reservations").json["reservations"], [])

    def test_meal_defaults_and_edit_duration(self):
        specs = [dict(venue="shuixiu", period=p, date="2026-12-22") for p in ("morning", "noon", "evening")]
        data = self.ask(specs)["itinerary"]
        self.assertEqual(
            [(s["window"]["start"], s["window"]["end"]) for s in data["stops"]],
            [("07:30", "08:30"), ("11:30", "12:30"), ("17:30", "18:30")],
        )
        for duration in (20, 30, 60):
            stops = self.ask([dict(index=1, meal_minutes=duration)], update=True)["itinerary"]["stops"]
            self.assertEqual(stops[0]["window"], data["stops"][0]["window"])
            self.assertEqual(stops[2]["window"], data["stops"][2]["window"])
            self.assertEqual(stops[1]["ends"] - stops[1]["starts"], (duration + 20) * 60)
            self.assertEqual(stops[1]["meal"]["before"], 10)
            self.assertEqual(stops[1]["meal"]["after"], 10)
            self.assertEqual(stops[1]["meal"]["minutes"], duration)

    def test_departure_and_precise_arrival(self):
        spec = dict(venue="liuyun", window=dict(start="12:00"), meal_minutes=30)
        stop = self.ask([spec])["itinerary"]["stops"][0]
        self.assertEqual(stop["window"]["end"], "12:50")
        self.assertEqual(stop["meal"]["window"]["start"], "12:10")
        self.assertEqual(stop["meal"]["window"]["end"], "12:40")
        arrived = self.ask([dict(spec, start_is_arrival=True)])["itinerary"]["stops"][0]
        self.assertEqual(arrived["window"]["start"], "11:50")
        self.assertEqual(arrived["window"]["end"], "12:40")
        self.steps.extend([tool("query_seats", dict(spec, mode="recommend")), dict(content="推荐")])
        result = self.post("chat", text="12点去留韵吃30分钟")
        self.assertEqual(result["window"]["start"], "12:10")
        self.assertIn("12:00–12:50", result["answer"])
        self.assertEqual(
            self.post("state", venue="qwc", floor=4, window=dict(start="12:10", end="13:00"))["code"],
            "invalid_time",
        )

    def test_counts_are_sampled_at_arrival(self):
        with database(self.path) as db:
            start, end = parse_window(dict(start="11:30", end="12:00"), NOW, venue="shuixiu")
            db.execute("INSERT INTO reservations VALUES ('before','shuixiu-S001','other',?,?,NULL)", (start, end))
            trial = plan(db, NOW, [dict(venue="shuixiu", window=dict(start="11:53"))])
            stop = trial["stops"][0]
            self.assertEqual(stop["meal"]["window"]["start"], "12:03")
            self.assertEqual(stop["matched_count"], 96)
            self.assertEqual(lookup(db, {}, "shuixiu", start, end)["matched_count"], 95)

    def test_walk_threshold(self):
        stops = [
            dict(venue="liuyun", starts=0, ends=3600, meal=dict(before=10, after=10), status="ready", seats=[]),
            dict(venue="study", starts=3600, ends=7200, status="ready", seats=[]),
        ]
        for minutes in (10, 11):
            with patch("planner.route", return_value=dict(meters=minutes * 75, minutes=minutes)):
                leg = evaluate(stops)[1]["legs"][0]
                self.assertEqual(leg["shortfall"], minutes - 10)
                self.assertEqual(leg["over_buffer"], minutes - 10)

    def test_closed_meal_and_invalid_duration(self):
        result = self.ask([dict(venue="liuyun", window=dict(start="13:00"))])["itinerary"]
        self.assertEqual(result["stops"][0]["code"], "closed")
        alt = result["suggestions"][0]["changes"][0]
        self.assertEqual(alt["meal"]["window"]["end"], "13:30")
        self.assertTrue(alt["seats"])
        bad = self.ask([dict(venue="liuyun", period="noon", meal_minutes=-5)])["itinerary"]
        self.assertEqual(bad["stops"][0]["code"], "invalid_time")

    def test_explicit_window_and_full_dining_alternative(self):
        spec = dict(venue="shuixiu", window=dict(start="11:50", end="12:50"))
        result = self.ask([EXAMPLE[0], spec, EXAMPLE[2]])["itinerary"]
        self.assertEqual(result["stops"][1]["meal"]["window"]["start"], "12:00")
        changed = self.ask([dict(index=1, meal_minutes=20)], update=True)["itinerary"]["stops"]
        self.assertEqual(changed[1]["window"]["end"], "12:30")
        self.assertEqual(changed[2]["window"], result["stops"][2]["window"])
        with database(self.path) as db:
            a, b = parse_window(dict(start="12:00", end="12:30"), NOW, venue="shuixiu")
            for s in PLANS["shuixiu", 1]["seats"]:
                db.execute("INSERT INTO reservations VALUES (?,?,'other',?,?,NULL)", (s["id"], s["id"], a, b))
            trip = plan(db, NOW, [spec])
            self.assertEqual(trip["stops"][0]["status"], "full")
            option = trip["suggestions"][0]["changes"][0]
            self.assertFalse("12:00" <= option["meal"]["window"]["start"] < "12:30")
            self.assertTrue(option["seats"])

    def test_default_dinner_does_not_move_to_lunch(self):
        specs = [
            dict(venue="qwc", window=dict(start="09:00", end="12:00")),
            dict(venue="liuyun", period="evening"),
            dict(venue="study", window=dict(start="18:00", end="21:00")),
        ]
        trip = self.ask(specs)["itinerary"]
        self.assertEqual(trip["stops"][1]["window"]["start"], "17:00")
        self.assertEqual(trip["legs"][1]["shortfall"], 1)

    def test_query_exact_seat_availability_uses_requested_minute(self):
        self.steps.extend(
            [
                tool("query_seats", dict(mode="availability", venue="liuyun", window=dict(start="12:05"))),
                dict(content="已查询"),
            ]
        )
        r = self.post("chat", text="留韵食堂 12:05 有空位吗")
        self.assertEqual(r["window"]["start"], "12:05")
        self.assertIn("12:05", r["answer"])

    def test_bookmarked_trip_survives_restart_and_can_be_edited(self):
        original = self.ask()
        saved_id = original["plan_id"]
        # Save an earlier reply after a later edit to check version isolation.
        self.ask([dict(index=1, venue="shuixiu")], update=True)
        for _ in range(2):
            self.assertTrue(self.post("itineraries", plan_id=saved_id, title="周二复习")["ok"])
        self.client = create_app(
            dict(
                DATABASE=self.path,
                CLOCK=lambda: NOW,
                TESTING=True,
                MODEL_CLIENT=lambda messages: self.steps.pop(0),
            )
        ).test_client()
        entries = self.client.get("/api/itineraries").json["plans"]
        self.assertEqual(len(entries), 1)
        item = entries[0]
        self.assertEqual(item["title"], "周二复习")
        self.assertEqual(item["stops"][1]["venue"], "liuyun")
        self.assertEqual(item["stops"][0]["positions"][0]["id"], original["confirmation"]["seat_id"])
        self.assertEqual(item["legs"], original["itinerary"]["legs"])
        self.assertNotIn("specs", item)
        with database(self.path) as db:
            data = db.execute("SELECT data FROM saved_itineraries").fetchone()[0]
            self.assertNotIn(original["confirmation"]["token"], data)
            self.assertNotIn('"book"', data)
            pending = db.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0]
        opened = self.post(f"itineraries/{saved_id}/open", date="2026-12-22")
        self.assertEqual(opened["confirmations"], [])
        self.assertTrue(all(s["window"]["date"] == "2026-12-22" for s in opened["itinerary"]["stops"]))
        edited = self.ask([dict(index=1, venue="shuixiu", meal_minutes=30)], update=True)
        self.assertEqual(edited["itinerary"]["stops"][1]["meal"]["minutes"], 30)
        self.assertEqual(edited["itinerary"]["stops"][0]["seats"][0]["floor"], 4)
        self.assertEqual(edited["confirmations"], [])
        with database(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0], pending)
        self.assertEqual(self.client.get("/api/itineraries").json["plans"], entries)

    def test_reopening_rechecks_seats_and_removing_keeps_booking(self):
        original = self.ask()
        key = original["plan_id"]
        self.post("itineraries", plan_id=key, title="我的一天")
        self.assertTrue(self.post("confirm", token=original["confirmation"]["token"])["ok"])
        opened = self.post(f"itineraries/{key}/open", date="2026-12-21")
        self.assertIn("已有预约", "".join(opened["itinerary"]["warnings"]))
        self.assertNotEqual(opened["itinerary"]["stops"][0]["seats"][0]["id"], original["confirmation"]["seat_id"])
        self.assertTrue(self.post(f"itineraries/{key}/remove")["ok"])
        self.assertEqual(self.client.get("/api/itineraries").json["plans"], [])
        self.assertEqual(len(self.client.get("/api/reservations").json["reservations"]), 1)
        self.assertEqual(self.post(f"itineraries/{key}/open", date="2026-12-21")["code"], "missing_plan")

    def test_saved_overnight_reuse_and_input_validation(self):
        original = self.ask([dict(venue="study", window=NIGHT, book=True)])
        key = original["plan_id"]
        self.assertEqual(self.post("itineraries", plan_id=key, title="  ")["code"], "invalid_title")
        self.assertEqual(
            self.post("itineraries", plan_id=key, thread="unrelated", title="test")["code"], "invalid_plan"
        )
        self.assertTrue(self.post("itineraries", plan_id=key, title="跨夜学习")["ok"])
        self.client = create_app(
            dict(DATABASE=self.path, CLOCK=lambda: NOW.replace(day=24), TESTING=True)
        ).test_client()
        self.assertEqual(self.client.get("/api/itineraries").json["plans"][0]["days"], 2)
        self.assertEqual(self.post(f"itineraries/{key}/open", date="2026-12-25")["code"], "invalid_day")
        reused = self.post(f"itineraries/{key}/open", date="2026-12-24")
        self.assertEqual(
            reused["itinerary"]["stops"][0]["window"], dict(NIGHT, date="2026-12-24", end_date="2026-12-25")
        )
        self.assertFalse(reused["confirmations"])
