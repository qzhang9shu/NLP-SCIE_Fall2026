"""Time validation, simulated reservations and deterministic seat ranking."""

import hashlib
import json
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from layout import LAYOUTS, MULTI_ROW_TYPES, ROW_LABELS, TYPES
from campus import (
    DEFAULT_SPEED,
    VENUE_HELP,
    ALL_SEATS as SEATS,
    AMENITIES as FACILITIES,
    DINING,
    KINDS,
    NAMES,
    PLANS,
    VENUES,
)


TZ = ZoneInfo("Asia/Shanghai")
USER = "local-reader"
SIDES = {"left": "左侧", "right": "右侧", "across": "对面"}
BANDS = {"near": "较近", "middle": "适中", "far": "较远", "absent": "本层无此设施"}
CHOICES = {"floor": ("4", "5"), "type": KINDS, "zone": ("A", "B", "C"), "row_side": ("inner", "outer")}
FEATURES = [*CHOICES, "density", *SIDES, *FACILITIES]


class LibraryError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

    def result(self):
        return {"ok": False, "code": self.code, "message": str(self)}


def current_time():
    return datetime.now(TZ)


def local_time(timestamp):
    return datetime.fromtimestamp(timestamp, TZ)


def next_window(now):
    start = now.replace(second=0, microsecond=0) + timedelta(minutes=30 - now.minute % 30)
    if start.date() != now.date() or start.hour >= 22:
        start = datetime.combine(now.date() + timedelta(days=1), time(6), TZ)
    elif start.hour < 6:
        start = datetime.combine(now.date(), time(6), TZ)
    return {
        "date": start.date().isoformat(),
        "start": start.strftime("%H:%M"),
        "end": (start + timedelta(minutes=60 if start.time() < time(21, 30) else 30)).strftime("%H:%M"),
    }


def parse_window(value, now, booking=False, venue="qwc", *, meal_block=False):
    if not isinstance(value, dict):
        raise LibraryError("time_required", "请给出日期和起止时间，例如明天 14:00 到 16:00。")
    if not isinstance(venue, str) or venue not in VENUES:
        raise LibraryError("invalid_venue", VENUE_HELP)
    if "now" in value and type(value["now"]) != bool:
        raise LibraryError("invalid_time", "请核对是否查询此刻。")
    if booking and venue in DINING:
        raise LibraryError("not_bookable", "食堂仅可查询和推荐，不支持预约。")
    today = now.date()
    tomorrow = today + timedelta(days=1)
    if value.get("now") is True and booking:
        raise LibraryError("time_required", "预约前请指定起止时间。")
    if value.get("now") is True and not booking:
        begin = now.replace(microsecond=0)
        finish = begin + timedelta(seconds=1)
    else:

        def stamp(day, hm, end=False):
            if not isinstance(day, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                raise ValueError
            if end and hm == "24:00":
                return stamp(day, "00:00") + timedelta(days=1)
            pattern = r"\d{2}:[0-5]\d" if venue in DINING else r"\d{2}:(00|30)"
            if not isinstance(hm, str) or not re.fullmatch(pattern, hm):
                raise ValueError
            return datetime.fromisoformat(day + "T" + hm).replace(tzinfo=TZ)

        try:
            day = value.get("date", today.isoformat())
            begin = stamp(day, value.get("start"))
            finish = (
                begin + timedelta(minutes=1)
                if venue in DINING and not value.get("end")
                else stamp(value.get("end_date", day), value.get("end"), True)
            )
        except (ValueError, OverflowError):
            if venue in DINING:
                raise LibraryError("invalid_time", "请用 HH:MM 指定用餐时间，例如 12:10。") from None
            raise LibraryError("invalid_time", "起止时间须对齐整点或半点，跨夜请标明结束日期。") from None
        if begin.date() not in (today, tomorrow) or finish > datetime.combine(
            tomorrow + timedelta(days=1), time(), TZ
        ):
            raise LibraryError("invalid_day", "仅开放今天和明天，最晚到明天 24:00。")
        if finish <= begin:
            raise LibraryError("invalid_time", "结束时间须晚于开始时间，跨夜请选择次日。")
    minute = begin.hour * 60 + begin.minute
    if venue in DINING:
        if not meal_block and not any(a <= minute < b for a, b in VENUES[venue]["hours"]):
            raise LibraryError("closed", "非供餐时段，可选 06:30–09:00、10:30–13:30、16:30–19:30。")
    elif venue == "qwc" and (minute < 360 or finish > begin.replace(hour=22, minute=0, second=0)):
        raise LibraryError("closed", "钱伟长图书馆开放时间为 06:00–22:00，可改查图书楼。")
    if booking and begin < now.replace(microsecond=0):
        raise LibraryError("past_time", "预约的开始时间须尚未过去，请重新选择起止时间。")
    return int(begin.timestamp()), int(finish.timestamp())


def public_window(start, end):
    a, b = local_time(start), local_time(end)
    if end - start == 1:
        return {"date": a.date().isoformat(), "now": True, "at": a.strftime("%H:%M:%S")}
    if b.date() != a.date() and b.time() == time():
        return {"date": a.date().isoformat(), "start": a.strftime("%H:%M"), "end": "24:00"}
    return {
        **({"end_date": b.date().isoformat()} if b.date() != a.date() else {}),
        "date": a.date().isoformat(),
        "start": a.strftime("%H:%M"),
        "end": b.strftime("%H:%M"),
    }


def normalize_criteria(values):
    if values is None:
        return []
    if not isinstance(values, list) or len(values) > len(FEATURES):
        raise LibraryError("invalid_criteria", "选座条件的格式有误，请重新表达偏好。")
    result = []
    for item in values:
        if not isinstance(item, dict):
            raise LibraryError("invalid_criteria", "选座条件的格式有误。")
        feat, op, value = item.get("feature"), item.get("operator"), item.get("value")
        required = item.get("required", False)
        if not isinstance(feat, str) or not isinstance(op, str):
            raise LibraryError("invalid_criteria", "选座条件的名称和操作须为文本。")
        if feat in CHOICES:
            valid = isinstance(value, str) and value in CHOICES[feat] and op in ("is", "is_not")
        elif feat in ("density", *SIDES):
            valid = op == "empty" or (op == "low" and not required)
        elif feat in FACILITIES:
            valid = op in ("near", "far")
        else:
            valid = False
        if not valid or type(required) is not bool or any(c["feature"] == feat for c in result):
            raise LibraryError("invalid_criteria", "选座条件、取值或优先级有误，请重新表达。")
        result.append(
            {
                "feature": feat,
                "operator": op,
                "value": value if feat in CHOICES else None,
                "required": required,
            }
        )
    return result


def merge_criteria(current, saved):
    explicit = {criterion["feature"] for criterion in current}
    # A specific floor/type refers to the same section of the map and may make
    # a saved seat type/floor impossible. Explicit conflicts still get reported.
    floor_requirements = {
        c["value"] for c in current if c["feature"] == "floor" and c["operator"] == "is" and c["required"]
    }
    type_floors = {
        c["value"][0] for c in current if c["feature"] == "type" and c["operator"] == "is" and c["required"]
    }
    outside_tables = any(
        c["feature"] == "type" and c["operator"] == "is" and c["value"] not in MULTI_ROW_TYPES for c in current
    )
    compatible = []
    for c in saved:
        if c["feature"] in explicit:
            continue
        if c["feature"] == "row_side" and outside_tables:
            continue
        if (
            "row_side" in explicit
            and c["feature"] == "type"
            and c["operator"] == "is"
            and c["value"] not in MULTI_ROW_TYPES
        ):
            continue
        if (
            c["feature"] == "type"
            and c["operator"] == "is"
            and floor_requirements
            and c["value"][0] not in floor_requirements
        ):
            continue
        if c["feature"] == "floor" and type_floors:
            wanted = c["value"] in type_floors
            if wanted != (c["operator"] == "is"):
                continue
        compatible.append(c)
    return current + compatible


SCHEMA = """
CREATE TABLE IF NOT EXISTS seat_condition (
    seat_id TEXT PRIMARY KEY, broken INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS seeded_days (day TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS reservations (
    id TEXT PRIMARY KEY, seat_id TEXT NOT NULL, owner TEXT NOT NULL,
    starts INTEGER NOT NULL, ends INTEGER NOT NULL, cancelled_at INTEGER,
    CHECK (starts < ends)
);
CREATE INDEX IF NOT EXISTS reservations_by_time ON reservations(starts, ends);
CREATE INDEX IF NOT EXISTS reservations_by_owner ON reservations(owner, starts);
CREATE TABLE IF NOT EXISTS pending_actions (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, action TEXT NOT NULL,
    data TEXT NOT NULL, expires INTEGER NOT NULL, result TEXT
);
CREATE TABLE IF NOT EXISTS preferences (
    owner TEXT PRIMARY KEY, criteria TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS walking_preferences (
    owner TEXT PRIMARY KEY, speed INTEGER NOT NULL CHECK (speed BETWEEN 1 AND 300)
);
CREATE TABLE IF NOT EXISTS saved_itineraries (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
    created_at INTEGER NOT NULL, data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS model_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    base_url TEXT NOT NULL, model TEXT NOT NULL, protected_key BLOB NOT NULL
);
"""


@contextmanager
def database(path):
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def walking_speed(db):
    row = db.execute("SELECT speed FROM walking_preferences WHERE owner=?", (USER,)).fetchone()
    return row["speed"] if row else DEFAULT_SPEED


def set_walking_speed(db, speed):
    if type(speed) is not int or not 1 <= speed <= 300:
        raise LibraryError("invalid_speed", "步行速度请输入 1–300 之间的整数，单位为米/分钟。")
    db.execute(
        "INSERT INTO walking_preferences VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET speed=excluded.speed",
        (USER, speed),
    )


def fixture_number(text):
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:4], "big")


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with database(path) as db:
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        # Keep a stable subset of the original fixtures. On existing databases
        # only repair excess damage, never break a previously usable chair.
        existing = dict(db.execute("SELECT seat_id, broken FROM seat_condition"))
        for layout in PLANS.values():
            ids = [seat["id"] for seat in layout["seats"]]
            damaged = [key for key in ids if existing.get(key, fixture_number(key) % 29 == 0)]
            keep = set(sorted(damaged, key=fixture_number)[: len(ids) // 100])
            db.executemany(
                "INSERT OR IGNORE INTO seat_condition VALUES (?, ?)",
                [(key, int(key in keep)) for key in ids if key not in existing],
            )
            db.executemany(
                "UPDATE seat_condition SET broken = 0 WHERE seat_id = ?",
                [(key,) for key in damaged if key not in keep and key in existing],
            )
        db.commit()


def seed_days(db, now):
    damaged = {row["seat_id"] for row in db.execute("SELECT seat_id FROM seat_condition WHERE broken")}
    for day in (now.date(), now.date() + timedelta(days=1)):
        midnight = int(datetime.combine(day, time(), TZ).timestamp())
        for venue in ("study", *DINING):
            key = f"{venue}:{day}"
            if db.execute("SELECT 1 FROM seeded_days WHERE day=?", (key,)).fetchone():
                continue
            entries = []
            for seat in PLANS[venue, 1]["seats"]:
                sid = seat["id"]
                if sid in damaged:
                    continue
                for m in range(0, 1440, 30):
                    if venue in DINING:
                        if not any(a <= m < b for a, b in VENUES[venue]["hours"]):
                            continue
                        demand = 65 if m in (450, 480, 690, 720, 750, 1050, 1080) else 26
                    else:
                        demand = 12 if m < 390 or m >= 1320 else 47 if 780 <= m < 1080 else 32
                    block = m if venue in DINING else m // 120
                    # Groups arrive together. Simulate both whole-table and individual arrivals.
                    if venue in DINING and fixture_number(f"{day}:{venue}:{seat['table']}:{m}") % 3 == 0:
                        block_key = f"{day}:{venue}:table:{seat['table']}:{m}"
                    else:
                        block_key = f"{day}:{sid}:{block}"
                    if fixture_number(block_key) % 100 < demand:
                        t = midnight + 60 * m
                        entries.append((f"seed:{day}:{sid}:{m}", sid, t, t + 1800))
            db.executemany("INSERT OR IGNORE INTO reservations VALUES (?,?,'simulated',?,?,NULL)", entries)
            db.execute("INSERT OR IGNORE INTO seeded_days VALUES (?)", (key,))
        if db.execute("SELECT 1 FROM seeded_days WHERE day = ?", (day.isoformat(),)).fetchone():
            continue
        before = int(datetime.combine(day, time(6), TZ).timestamp())
        entries = []
        for seat_key in SEATS.keys() - damaged:
            if SEATS[seat_key].get("venue", "qwc") != "qwc":
                continue
            number = fixture_number(f"{day}:{seat_key}")
            # Four repeatable demand peaks, sampled independently per seat.
            for block, offsets, length, probability in [
                (0, (1, 2, 3), 4, 36),
                (1, (8, 9, 10), 4, 43),
                (2, (15, 16, 17), 5, 58),
                (3, (23, 24, 25), 7, 43),
            ]:
                if (number >> (block * 7)) % 100 < probability:
                    start = before + offsets[(number >> (block * 5 + 2)) % 3] * 1800
                    entries.append(
                        (
                            f"seed:{day}:{seat_key}:{block}",
                            seat_key,
                            "simulated",
                            start,
                            start + length * 1800,
                        )
                    )
        db.executemany(
            "INSERT OR IGNORE INTO reservations(id,seat_id,owner,starts,ends) VALUES (?,?,?,?,?)", entries
        )
        db.execute("INSERT OR IGNORE INTO seeded_days VALUES (?)", (day.isoformat(),))
    db.commit()


# A cancellation truncates the original record. Historical query windows retain
# the portion that was in force before cancellation.
OVERLAP = """starts < :ends
    AND MIN(ends, COALESCE(cancelled_at, ends)) > :starts
    AND MIN(ends, COALESCE(cancelled_at, ends)) > starts"""


def overlaps(db, start, end, extra="", **params):
    return db.execute(
        f"SELECT * FROM reservations WHERE {OVERLAP} {extra}", {"starts": start, "ends": end, **params}
    ).fetchall()


def peak(neighbors, occupancy, start, end):
    events = []
    for neighbor in neighbors:
        for record in occupancy.get(neighbor, ()):
            finish = min(end, record["ends"], record["cancelled_at"] or record["ends"])
            begin = max(start, record["starts"])
            if begin < finish:
                events.extend([(begin, 1), (finish, -1)])
    value = highest = 0
    for _, step in sorted(events):
        value += step
        highest = max(value, highest)
    return highest


def snapshot(db, start, end, floor=None, venue="qwc"):
    if venue in DINING:
        end = start + 1
    broken = {row["seat_id"] for row in db.execute("SELECT seat_id FROM seat_condition WHERE broken")}
    occupancy = {}
    for row in overlaps(db, start, end):
        occupancy.setdefault(row["seat_id"], []).append(row)
    details = {}
    for key, entry in SEATS.items():
        if entry.get("venue", "qwc") != venue or (floor is not None and entry["floor"] != floor):
            continue
        rows = occupancy.get(key, [])
        sides = {side: neighbor in occupancy for side, neighbor in entry["neighbors"].items()}
        state = (
            "broken"
            if key in broken
            else "mine" if any(r["owner"] == USER for r in rows) else "occupied" if rows else "free"
        )
        details[key] = {
            "state": state,
            "density": peak(entry["neighbors"].values(), occupancy, start, end),
            "neighbors": sides,
        }
    return details


def preferences(db):
    row = db.execute("SELECT criteria FROM preferences WHERE owner = ?", (USER,)).fetchone()
    return json.loads(row["criteria"]) if row else []


def save_preferences(db, criteria):
    normalized = normalize_criteria(criteria)
    db.execute(
        "INSERT INTO preferences VALUES (?,?) ON CONFLICT(owner) DO UPDATE SET criteria=excluded.criteria",
        (USER, json.dumps(normalized, ensure_ascii=False)),
    )
    db.commit()
    return normalized


def criteria_label(criterion):
    feat, op, value = criterion["feature"], criterion["operator"], criterion["value"]
    if feat == "row_side":
        return "外圈多排桌" + ("避开" if op == "is_not" else "") + ROW_LABELS[value]
    if feat in ("floor", "type", "zone"):
        label = f"{value}楼" if feat == "floor" else f"{value}区" if feat == "zone" else KINDS[value]
        return f"避开{label}" if op == "is_not" else label
    if feat in FACILITIES:
        return f"{'靠近' if op == 'near' else '远离'}{FACILITIES[feat]}"
    label = "周边" if feat == "density" else SIDES[feat]
    return f"{label}无人" if op == "empty" else f"{label}人少"


def measure(entry, status, criterion):
    feat, op, value = criterion["feature"], criterion["operator"], criterion["value"]
    if feat == "row_side":
        side = entry.get("row_side")
        if not side:
            return 3, False
        matches = (side == value) == (op == "is")
        if side == "middle":
            return 1, matches
        return (0 if matches else 2), matches
    if feat in ("floor", "type", "zone"):
        matches = (str(entry[feat]) == value) == (op == "is")
        return int(not matches), matches
    if feat in FACILITIES:
        d, band = entry["distance"].get(feat), entry["band"].get(feat, "absent")
        if op == "near":
            return (d if d is not None else float("inf")), band == "near"
        return (-d if d is not None else float("-inf")), band in ("far", "absent")
    count = status["density"] if feat == "density" else int(status["neighbors"].get(feat, False))
    return count, count == 0


def summarize(entry, status, criteria):
    reasons = [
        (
            f"预计到店时有 {status['density']} 个邻座有人"
            if entry.get("venue") in DINING
            else f"时段内最多 {status['density']} 个邻座与您时段重叠"
        )
    ]
    for criterion in criteria:
        feat = criterion["feature"]
        if feat == "row_side" and "row_label" in entry:
            reasons.append("外圈多排桌" + entry["row_label"])
        elif feat in FACILITIES:
            reasons.append(f"{FACILITIES[feat]}：{BANDS[entry['band'].get(feat,'absent')]}")
        elif feat in SIDES:
            reasons.append(f"{SIDES[feat]}{'有重叠预约' if status['neighbors'].get(feat) else '无重叠预约'}")
    return {
        "venue": entry.get("venue", "qwc"),
        "zone": entry["zone"],
        "table": entry.get("table"),
        "id": entry["id"],
        "label": entry["label"],
        "floor": entry["floor"],
        "type": KINDS[entry["type"]],
        "row_side": entry.get("row_side"),
        "row_label": entry.get("row_label"),
        "density": status["density"],
        "reasons": reasons,
    }


def tie_difference(first, second, applied):
    used = {c["feature"] for c in applied}
    for facility in first["band"]:
        a, b = first["band"][facility], second["band"][facility]
        if facility not in used and a != b and ("near" in (a, b) or "absent" in (a, b)):
            place = FACILITIES[facility]
            return (
                f"按你给的条件，这两个座位并列。{first['label']}（{place}：{BANDS[a]}），"
                f"{second['label']}（{place}：{BANDS[b]}）。你在意这项距离，还是直接选一个？"
            )
    if "type" not in used and first["type"] != second["type"]:
        return f"两座的类型分别是「{TYPES[first['type']]}」和「{TYPES[second['type']]}」。你更喜欢哪一种？"
    return None


def availability_scope(floor, hard):
    """Describe exactly the filters used to compute matched_count."""
    required = {c["feature"]: c["value"] for c in hard if c["operator"] == "is"}
    kind = required.get("type")
    side = required.get("row_side")
    labels = []
    for level in ("4", "5"):
        if level in (str(floor), required.get("floor")) and (not kind or not kind.startswith(level + "-")):
            labels.append({"4": "四楼", "5": "五楼"}[level])
    if kind in MULTI_ROW_TYPES:
        rows = "两排" if kind.endswith("-four") else "一排"
        labels.append(TYPES[kind] + "桌" + (f"中{ROW_LABELS[side]}的{rows}" if side else ""))
    else:
        if kind:
            labels.append(TYPES[kind])
        if side:
            labels.append(ROW_LABELS[side])
    labels.extend(criteria_label(c) for c in hard if c["operator"] != "is")
    return "、".join(labels) or "四楼和五楼"


def query(db, start, end, mode, floor=None, criteria=(), seat_key=None, skip_tie=False, venue="qwc", people=1):
    details = snapshot(db, start, end, floor, venue)
    scope = [SEATS[s] for s in details if seat_key is None or s == seat_key]
    if seat_key and not scope:
        raise LibraryError("invalid_seat", "该楼层没有这个座位，请核对楼层、区域和编号。")
    candidates = [s for s in scope if details[s["id"]]["state"] == "free"]
    hard = [c for c in criteria if c["required"]]
    soft = [c for c in criteria if not c["required"]]
    eligible = [s for s in candidates if all(measure(s, details[s["id"]], c)[1] for c in hard)]
    result = {
        "ok": True,
        "mode": mode,
        "venue": venue,
        "matched_count": len(eligible),
        "window": public_window(start, end),
        "floor": floor,
        "criteria": list(criteria),
    }
    if seat_key and scope:
        result["seat"] = {
            **summarize(scope[0], details[seat_key], criteria),
            "state": details[seat_key]["state"],
        }

    def preference_penalty(seat):
        return sum((len(soft) - i) * int(not measure(seat, details[seat["id"]], c)[1]) for i, c in enumerate(soft))

    if venue != "qwc":
        result["scope_label"] = (
            result["seat"]["label"] if seat_key else NAMES[venue] + " ".join(criteria_label(c) for c in hard)
        )
        result["floor"] = 1
        ranked = sorted(
            eligible,
            key=lambda s: (
                *[measure(s, details[s["id"]], c)[0] for c in soft],
                details[s["id"]]["density"],
                s["id"],
            ),
        )

        def summary(s):
            return summarize(s, details[s["id"]], criteria)

        if venue in DINING:
            tables = {}
            for s in ranked:
                tables.setdefault(s["table"], []).append(s)
            groups = [row for row in tables.values() if len(row) >= people]
            result.update(people=people, table_count=len(groups), arrival_only=True)
            ranked = groups[0][:people] if groups else []
        samples = [summary(s) for s in (ranked if venue in DINING else ranked[:3])]
        result.update(seats=samples, sample_seats=samples)
        if ranked:
            result["penalty"] = preference_penalty(ranked[0])
        if not samples:
            result["message"] = (
                "暂无可供同桌的空位，请换个时间或食堂。"
                if venue in DINING
                else "无符合条件的空位，可换区或调整时段。"
            )
        return result
    if mode == "availability":
        # Count before truncating the map preview. A filtered total is never a floor total.
        result["scope_label"] = result["seat"]["label"] if seat_key else availability_scope(floor, hard)
        result["matched_count"] = len(eligible)
        result["sample_seats"] = [summarize(s, details[s["id"]], criteria) for s in eligible[:3]]
        if not seat_key:
            result["matched_by_floor"] = {
                str(n): sum(s["floor"] == n for s in eligible) for n in (4, 5) if floor is None or n == floor
            }
            if not hard:
                result["capacity_by_floor"] = {
                    str(n): len(LAYOUTS[int(n)]["seats"]) for n in result["matched_by_floor"]
                }
    else:
        result["counts"] = {
            str(n): {
                "free": sum(s["floor"] == n for s in eligible),
                "total": sum(s["floor"] == n for s in scope),
            }
            for n in (4, 5)
            if floor is None or n == floor
        }
        result["seats"] = []
    if not eligible:
        if candidates and hard:
            relax = [
                c
                for c in hard
                if any(
                    all(measure(s, details[s["id"]], other)[1] for other in hard if other != c) for s in candidates
                )
            ]
            result["message"] = (
                "此时段没有满足硬条件的座位。可以考虑放宽："
                + "、".join(criteria_label(c) for c in (relax or hard))
                + "。"
            )
        else:
            result["message"] = "所查范围内没有状态完好且空闲的座位。可以换时段或查看其他楼层。"
        return result
    if mode == "availability":
        return result

    def score(entry):
        status = details[entry["id"]]
        return (*[measure(entry, status, c)[0] for c in soft], status["density"])

    ordered = sorted(eligible, key=lambda s: (score(s), s["floor"], s["number"], s["zone"]))
    best = ordered[0]
    result["penalty"] = preference_penalty(best)
    if not skip_tie:
        for challenger in ordered[1:]:
            if score(best) != score(challenger):
                break
            question = tie_difference(best, challenger, criteria)
            if question:
                result["question"] = question
                ordered = [best, challenger, *[s for s in ordered if s not in (best, challenger)]]
                break
    result["seats"] = [summarize(s, details[s["id"]], criteria) for s in ordered[:3]]
    return result


def reservation_view(row, now):
    return {
        "venue": SEATS[row["seat_id"]].get("venue", "qwc"),
        "id": row["id"],
        "seat_id": row["seat_id"],
        "label": SEATS[row["seat_id"]]["label"],
        "window": public_window(row["starts"], row["ends"]),
        "status": (
            "cancelled"
            if row["cancelled_at"] is not None
            else (
                "ended"
                if row["ends"] <= now.timestamp()
                else "active" if row["starts"] <= now.timestamp() else "upcoming"
            )
        ),
    }


def list_reservations(db, now):
    rows = db.execute("SELECT * FROM reservations WHERE owner = ? ORDER BY starts DESC", (USER,))
    return [reservation_view(row, now) for row in rows]


def booking_conflict(db, key, start, end, now):
    if db.execute("SELECT broken FROM seat_condition WHERE seat_id = ?", (key,)).fetchone()["broken"]:
        raise LibraryError("broken", "这把椅子已标记损坏，请选其他座位。")
    if overlaps(db, start, end, "AND owner = :owner", owner=USER):
        code, message = "my_overlap", "你在这个时段已有预约。"
    elif overlaps(db, start, end, "AND seat_id = :key", key=key):
        code, message = "occupied", "该座在这个时段已被预约。"
    else:
        return

    # Find the next same-duration slot for this chair, without creating a hold.
    for offset in range(1800, 48 * 3600, 1800):
        a, b = start + offset, end + offset
        window = public_window(a, b)
        try:
            parse_window(window, now, booking=True, venue=SEATS[key].get("venue", "qwc"))
        except LibraryError as error:
            if error.code == "invalid_day":
                break
            continue
        if not overlaps(db, a, b, "AND (owner = :owner OR seat_id = :key)", owner=USER, key=key):
            note = f"该座可改选 {local_time(a):%m-%d %H:%M} 至 {local_time(b):%m-%d %H:%M}。"
            raise LibraryError(code, message + note)
    raise LibraryError(code, message + "当前可预约日期内没有同座等长时段，请缩短时长或换座。")


def pending_action(db, action, data, now):
    token = secrets.token_urlsafe(18)
    db.execute(
        "INSERT INTO pending_actions VALUES (?,?,?,?,?,NULL)",
        (token, USER, action, json.dumps(data), int(now.timestamp()) + 600),
    )
    db.commit()
    return {"token": token, "action": action, **data}


def propose(db, now, action, key, window=None):
    if action == "book":
        if not isinstance(key, str) or key not in SEATS:
            raise LibraryError("invalid_seat", "请选择带楼层与内外圈编号的座位。")
        start, end = parse_window(window, now, booking=True, venue=SEATS[key].get("venue", "qwc"))
        booking_conflict(db, key, start, end, now)
        data = {
            "venue": SEATS[key].get("venue", "qwc"),
            "seat_id": key,
            "label": SEATS[key]["label"],
            "window": public_window(start, end),
        }
    elif action == "cancel":
        if not isinstance(key, str):
            raise LibraryError("invalid_reservation", "请先选择要取消的个人预约。")
        row = db.execute("SELECT * FROM reservations WHERE id = ? AND owner = ?", (key, USER)).fetchone()
        if not row or row["cancelled_at"] is not None or row["ends"] <= now.timestamp():
            raise LibraryError("invalid_reservation", "该预约无法取消。请查看当前个人预约。")
        data = {
            "reservation_id": key,
            "seat_id": row["seat_id"],
            "label": SEATS[row["seat_id"]]["label"],
            "window": public_window(row["starts"], row["ends"]),
        }
    else:
        raise LibraryError("invalid_action", "请选择预约或取消。")
    return pending_action(db, action, data, now)


def confirm(db, now, token):
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT * FROM pending_actions WHERE id = ? AND owner = ?", (token, USER)).fetchone()
    if not row:
        raise LibraryError("invalid_confirmation", "找不到这张确认卡，请重新操作。")
    if row["result"]:
        return json.loads(row["result"])
    data = json.loads(row["data"])
    stamp = int(now.timestamp())
    try:
        if stamp >= row["expires"]:
            raise LibraryError("confirmation_expired", "确认卡已过期，请重新查座或选择预约。")
        if row["action"] == "book":
            start, end = parse_window(
                data["window"], now, booking=True, venue=SEATS[data["seat_id"]].get("venue", "qwc")
            )
            booking_conflict(db, data["seat_id"], start, end, now)
            key = "R-" + secrets.token_hex(4).upper()
            db.execute(
                "INSERT INTO reservations VALUES (?,?,?,?,?,NULL)", (key, data["seat_id"], USER, start, end)
            )
        else:
            key = data["reservation_id"]
            cursor = db.execute(
                """UPDATE reservations SET cancelled_at = ?
                WHERE id = ? AND owner = ? AND cancelled_at IS NULL AND ends > ?""",
                (stamp, key, USER, stamp),
            )
            if not cursor.rowcount:
                raise LibraryError("invalid_reservation", "该预约已经取消或结束，请刷新预约列表。")
        record = db.execute("SELECT * FROM reservations WHERE id = ?", (key,)).fetchone()
        verb = "模拟预约成功" if row["action"] == "book" else "预约已取消"
        result = {
            "ok": True,
            "message": f"{verb} · {data['label']}",
            "reservation": reservation_view(record, now),
        }
    except LibraryError as error:
        result = error.result()
    db.execute(
        "UPDATE pending_actions SET result = ? WHERE id = ?", (json.dumps(result, ensure_ascii=False), token)
    )
    db.commit()
    return result
