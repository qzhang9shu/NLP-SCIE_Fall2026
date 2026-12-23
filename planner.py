"""Validated single-stop requests and campus itinerary selection."""

import sqlite3
from itertools import product
from math import ceil

from campus import ALL_SEATS, DEFAULT_SPEED, DINING, DINING_CODES, NAMES, PLANS, VENUES, VENUE_HELP, route
from library import (
    LibraryError,
    USER,
    overlaps,
    local_time,
    merge_criteria,
    normalize_criteria,
    parse_window,
    preferences,
    walking_speed,
    public_window,
    query,
)

PERIODS = {
    "morning": ("09:00", "11:00"),
    "noon": ("11:30", "12:30"),
    "afternoon": ("13:00", "16:00"),
    "evening": ("18:00", "21:00"),
}
MEAL_START = {"morning": "07:30", "noon": "11:30", "evening": "17:30"}
BUFFER = 10
DEFAULT_MEAL = 40
GROUPS = {"library": ("qwc", "study"), "dining": DINING}
FIELDS = {
    "venue",
    "period",
    "window",
    "date",
    "floor",
    "zone",
    "people",
    "meal_minutes",
    "start_is_arrival",
    "criteria",
    "book",
    "seat_id",
    "seat_number",
}
COMMON = {"density", "left", "right", "across"}
SUPPORTED = {
    "study": COMMON | {"toilet", "water", "entrance", "gate2", "gate3", "zone"},
    "qwc": COMMON | {"toilet", "water", "quiet", "elevator", "row_side", "floor", "type"},
}


def applicable(venue, criteria):
    return [
        c
        for c in criteria
        if c["feature"] in SUPPORTED.get(venue, COMMON)
        and (c["feature"] != "type" or c["value"].startswith(("4-", "5-")))
    ]


def default_start(spec):
    period = spec.get("period")
    if spec.get("venue") in (*DINING, "dining") and isinstance(period, str):
        return MEAL_START.get(period, "00:00")
    return PERIODS.get(str(period), ("00:00",))[0]


def service_period(at, venue):
    start = local_time(at)
    minute = start.hour * 60 + start.minute
    return next(((lo, hi) for lo, hi in VENUES[venue]["hours"] if lo <= minute < hi), None)


def meal_info(a, b, venue):
    """The travel block surrounds the actual meal. Only arrival determines seat availability."""
    first, last = a + BUFFER * 60, b - BUFFER * 60
    if first >= last:
        raise LibraryError("invalid_time", "用餐总时段须超过 20 分钟，前后各预留 10 分钟。")
    service = service_period(first, venue)
    if (
        not service
        or local_time(first).date() != local_time(last).date()
        or service != service_period(last - 1, venue)
    ):
        raise LibraryError("closed", "实际用餐须在同一供餐时段内，可选 06:30–09:00、10:30–13:30、16:30–19:30。")
    return dict(window=public_window(first, last), minutes=(last - first) // 60, before=BUFFER, after=BUFFER)


def meal_slot(now, spec, venue, window, flexible):
    duration = spec.get("meal_minutes", DEFAULT_MEAL)
    arrival = spec.get("start_is_arrival", False)
    if type(duration) is not int or duration < 1 or duration > 180 or type(arrival) is not bool:
        raise LibraryError("invalid_time", "实际用餐时长须为 1–180 的整数分钟，另预留前后各 10 分钟。")
    if flexible:
        if arrival:
            raise LibraryError("time_required", "请给出具体到店时间。")
        if spec["period"] not in MEAL_START:
            raise LibraryError("time_required", "下午用餐请说明是午餐还是晚餐，或给出出发时间。")
        window["start"] = MEAL_START[spec["period"]]
    if not window.get("start") or window.get("now"):
        raise LibraryError("time_required", "请给出用餐的出发时间，或说明早餐、午餐、晚餐。")
    a, b = parse_window(window, now, venue=venue, meal_block=True)
    if arrival:
        a -= BUFFER * 60
        if window.get("end"):
            b += BUFFER * 60
    length = (duration + 2 * BUFFER) * 60
    if not window.get("end"):
        b = a + length
    elif "meal_minutes" in spec and b - a != length:
        raise LibraryError("invalid_time", "用餐时长与总时段不一致，请核对前后各 10 分钟的路程。")
    if flexible and a < now.timestamp() < b:
        a = ceil(now.timestamp() / 60) * 60
        b = a + length
    return a, b, flexible, ""


def scheduled_meal(spec):
    """Distinguish a meal plan from a point-in-time occupancy question."""
    window = spec.get("window", {})
    return (
        "meal_minutes" in spec
        or spec.get("start_is_arrival")
        or (
            not window.get("now")
            and (
                (spec.get("period") and not window.get("start"))
                or (window.get("start") and spec.get("mode") != "availability")
            )
        )
    )


def slot(now, spec, venue):
    period = spec.get("period")
    window = spec.get("window", {})
    if not isinstance(window, dict) or (
        period is not None and (not isinstance(period, str) or period not in PERIODS)
    ):
        raise LibraryError("invalid_time", "请核对日期和上午、中午、下午或晚上的时段。")
    window = dict(window)
    if "date" in spec:
        window["date"] = spec["date"]
    flexible = bool(period and not window.get("start") and not window.get("now"))
    if venue in DINING:
        if scheduled_meal(spec):
            return meal_slot(now, spec, venue, window, flexible)
    elif "meal_minutes" in spec or "start_is_arrival" in spec:
        raise LibraryError("invalid_arguments", "只有食堂可指定用餐时长和到店时间。")
    if flexible:
        window["start"], window["end"] = PERIODS[period]
    elif not window.get("start") and not window.get("now"):
        if spec.get("book") or window:
            raise LibraryError("time_required", "请补充具体时段或说明上午、中午、下午、晚上。")
        window = {"now": True}
    a, b = parse_window(window, now, venue=venue)
    note = ""
    if flexible and a < now.timestamp() < b:
        a = ceil(now.timestamp() / 1800) * 1800
        note = "时段已开始，调整至下个可选半点"
    return a, b, flexible, note


def check_seat(spec, venue):
    zone, n, key = spec.get("zone"), spec.get("seat_number"), spec.get("seat_id")
    if zone is not None and not isinstance(zone, str):
        raise LibraryError("invalid_zone", "请使用座位图上的区域编号。")
    if n is not None:
        if type(n) is not int or not 1 <= n <= 999 or key is not None:
            raise LibraryError("invalid_seat", "请核对座号和区域。")
        if venue == "qwc":
            key = f"{spec.get('floor')}-{zone}-{n:03}"
        else:
            zone = zone or DINING_CODES.get(venue)
            key = f"{venue}-{zone}{n:03}"
    if "seat_id" in spec or "seat_number" in spec:
        s = ALL_SEATS.get(key) if isinstance(key, str) else None
        if (
            not s
            or s.get("venue", "qwc") != venue
            or (zone and s["zone"] != zone)
            or (spec.get("floor") is not None and s["floor"] != spec["floor"])
        ):
            if venue in DINING:
                seats = PLANS[venue, 1]["seats"]
                raise LibraryError("invalid_seat", f"{NAMES[venue]}可查 {seats[0]['code']}–{seats[-1]['code']}。")
            raise LibraryError("invalid_seat", "请核对地点与编号。图书楼可查 A001–018、B001–171、C001–114。")
    elif zone is not None and (venue != "study" or zone not in ("A", "B", "C")):
        raise LibraryError("invalid_zone", "请核对区域，图书楼可选 A、B、C 区。")
    return key


def lookup(db, spec, venue, start, end, mode="recommend"):
    floor = spec.get("floor")
    if floor is not None and (type(floor) != int or floor not in ((4, 5) if venue == "qwc" else (1,))):
        raise LibraryError("invalid_floor", "钱伟长馆可查四、五楼，其他地点请省略楼层。")
    people = spec.get("people", 1)
    if type(people) != int or not 1 <= people <= (4 if venue in DINING else 1):
        raise LibraryError("invalid_people", "食堂可查 1–4 人同桌，图书馆按单人推荐。")
    key = check_seat(spec, venue)
    if key:
        floor = ALL_SEATS[key]["floor"]
    current = normalize_criteria(spec.get("criteria"))
    if len(applicable(venue, current)) != len(current):
        raise LibraryError("invalid_criteria", "该地点不支持这项条件，请核对区域、座型或设施。")
    for feat, value in (
        ("zone", spec.get("zone") if venue == "study" else None),
        ("floor", str(floor) if venue == "qwc" and floor else None),
    ):
        if value:
            current = [dict(feature=feat, operator="is", value=value, required=True)] + [
                c for c in current if c["feature"] != feat
            ]
    applied = (
        merge_criteria(current, applicable(venue, preferences(db)))
        if mode == "recommend" and venue not in DINING
        else current
    )
    return query(db, start, end, mode, floor, applied, key, True, venue, people)


def meal_lookup(db, spec, venue, a, b, mode="recommend"):
    meal = meal_info(a, b, venue)
    result = lookup(db, spec, venue, a + BUFFER * 60, b - BUFFER * 60, mode)
    result.update(meal=meal, schedule=public_window(a, b))
    return result


def option(db, now, spec, venue, earliest=None, following=None):
    item = dict(venue=venue, name=NAMES[venue], seats=[], ok=False, status="error")
    try:
        if spec.keys() - FIELDS or type(spec.get("book", False)) != bool:
            raise LibraryError("invalid_arguments", "请核对该站的查询条件。")
        a, b, flexible, note = slot(now, spec, venue)
        dining = venue in DINING and scheduled_meal(spec)
        if dining and flexible and b > now.timestamp():
            if earliest and local_time(earliest).date() != local_time(a).date():
                earliest = None
            overlaps_next = following is not None and b > following
            if (earliest and a < earliest) or overlaps_next:
                # Prefer leaving immediately after the previous station. Never
                # turn dinner into lunch or move it into the past.
                duration = b - a
                options = [earliest]
                if overlaps_next:
                    options.append(following - duration)
                service = service_period(a + BUFFER * 60, venue)
                for t in options:
                    if not t or t < max(earliest or 0, now.timestamp()):
                        continue
                    if (
                        service
                        and service_period(t + BUFFER * 60, venue) == service
                        and service_period(t + duration - BUFFER * 60 - 1, venue) == service
                    ):
                        a, b = t, t + duration
                        break
        item["window"] = public_window(a, b) if a < b else None
        if b <= now.timestamp() or a >= b:
            return dict(item, ok=True, status="past", message="该时段已过，已跳过。")
        if not dining and flexible and earliest and a < earliest:
            later = ceil(earliest / 1800) * 1800
            if later - a <= 1800:
                a, b, note = later, b + later - a, "为步行预留时间，顺延半小时"
                parse_window(public_window(a, b), now, venue=venue)
        fetch = meal_lookup if dining else lookup
        result = fetch(db, spec, venue, a, b)
        if flexible and not result["seats"] and not dining:
            try:
                parse_window(public_window(a + 1800, b + 1800), now, venue=venue)
                later = lookup(db, spec, venue, a + 1800, b + 1800)
                if later["seats"]:
                    result, a, b, note = later, a + 1800, b + 1800, "原时段无合适座位，顺延半小时"
            except LibraryError:
                pass
        if dining:
            result["window"] = result.pop("schedule")
        item.update(
            result,
            status="ready" if result["seats"] else "full",
            starts=a,
            ends=b,
            note=note,
            book=spec.get("book", False),
        )
        if venue in DINING and item["book"]:
            item["note"] += " 食堂仅查询，不支持预约。"
    except LibraryError as error:
        item.update(error.result())
    except (sqlite3.Error, TimeoutError, OSError, RuntimeError):
        item.update(code="station_error", message="本站查询失败，请单独重试。")
    return item


def extra_walk(minutes, left, right):
    reserved = sum(BUFFER for stop in (left, right) if stop.get("meal"))
    return max(0, minutes - reserved)


def evaluate(stops, compare=False, speed=DEFAULT_SPEED):
    legs, prev = [], None
    if not compare:
        for i, s in enumerate(stops):
            if "starts" not in s:
                continue
            if prev is not None:
                last = stops[prev]
                leg = dict(route(last["venue"], s["venue"], speed), from_index=prev, to_index=i)
                gap = (s["starts"] - last["ends"]) // 60
                extra = extra_walk(leg["minutes"], last, s)
                leg["over_buffer"] = extra if last.get("meal") or s.get("meal") else 0
                leg["shortfall"] = max(0, extra - gap)
                leg["slack"] = max(0, gap - extra)
                legs.append(leg)
            prev = i
    meters = sum(l["meters"] for l in legs)
    score = (
        sum(s["status"] in ("error", "full") for s in stops),
        sum(l["shortfall"] for l in legs),
        sum(s.get("penalty", 0) for s in stops),
        meters,
        sum(s["seats"][0]["density"] for s in stops if s["seats"]),
    )
    return score, dict(
        stops=stops, walking_speed=speed, legs=legs, meters=meters, minutes=sum(l["minutes"] for l in legs)
    )


def alternatives(venue):
    group = DINING if venue in DINING else GROUPS["library"]
    return (v for v in group if v != venue)


def plan(db, now, specs, compare=False, reuse=None):
    speed = walking_speed(db)
    if not isinstance(specs, list) or not 1 <= len(specs) <= 6 or not all(isinstance(s, dict) for s in specs):
        raise LibraryError("invalid_arguments", "请提供 1–6 个行程站点。")
    cache, choices = {}, []
    for i, sp in enumerate(specs):
        v = sp.get("venue")
        if reuse and i in reuse:
            choices.append([reuse[i]["venue"]])
        elif isinstance(v, str) and (v in VENUES or v in GROUPS):
            choices.append(GROUPS.get(v, (v,)))
        else:
            choices.append([None])

    def build(combo):
        items, prev = [], None
        for i, v in enumerate(combo):
            if reuse and i in reuse:
                item = reuse[i]
            elif not v:
                item = dict(
                    ok=False,
                    status="error",
                    name="未支持地点",
                    venue=None,
                    seats=[],
                    code="invalid_venue",
                    message=VENUE_HELP,
                )
            else:
                earliest = following = None
                if not compare and specs[i].get("period"):
                    if prev:
                        earliest = prev["ends"]
                        if v not in DINING:
                            earliest += extra_walk(route(prev["venue"], v, speed)["minutes"], prev, {}) * 60
                    if v in DINING and i + 1 < len(combo) and combo[i + 1] in GROUPS["library"]:
                        try:
                            following = slot(now, specs[i + 1], combo[i + 1])[0]
                        except LibraryError:
                            pass
                k = i, v, earliest, following
                if k not in cache:
                    cache[k] = option(db, now, specs[i], v, earliest, following)
                item = cache[k]
            items.append(dict(item, index=i))
            if "starts" in item:
                prev = item
        return evaluate(items, compare, speed)

    combos = list(product(*choices))
    ranked = [build(c) for c in combos]
    best, result = min(ranked, key=lambda pair: pair[0])
    result.update(
        ok=True,
        compare=compare,
        combinations=[
            dict(venues=c, meters=data["meters"], unavailable=score[0], shortfall=score[1])
            for c, (score, data) in zip(combos, ranked)
        ],
    )
    selected = [s["venue"] for s in result["stops"]]
    for i, stop in enumerate(result["stops"]):
        v = selected[i]
        if not v or len(choices[i]) > 1 or stop["status"] == "past" or (reuse and i in reuse):
            continue
        candidates = []
        for alternate in alternatives(v):
            score, other = build(selected[:i] + [alternate] + selected[i + 1 :])
            alt = other["stops"][i]
            if alt["status"] == "ready" and (
                stop["status"] != "ready"
                or score[1] < best[1]
                or (score[:3] <= best[:3] and best[3] - score[3] >= 75)
                or (score[1] <= best[1] and alt["matched_count"] >= stop["matched_count"] * 2 + 10)
            ):
                candidates.append((score, other, alt))
        if candidates:
            _, other, alt = min(candidates, key=lambda x: x[0])
            stop["alternative"] = dict(
                venue=alt["venue"],
                name=alt["name"],
                matched_count=alt["matched_count"],
                window=alt["window"],
                meal=alt.get("meal"),
                meters=other["meters"],
                seats=alt["seats"],
            )
    add_advice(db, now, specs, result)
    return result


LONG_WALK_METERS = 1000


def add_advice(db, now, specs, result):
    """Test revised trips against opening hours, free seats, travel and existing bookings."""
    speed = result["walking_speed"]
    warnings = result["warnings"] = []
    result["suggestions"] = []
    if result["compare"]:
        return
    active = [s for s in result["stops"] if "starts" in s]
    long_walk = result["meters"] > LONG_WALK_METERS
    if long_walk:
        warnings.append(f"全程超过 {LONG_WALK_METERS // 1000} 公里，步行较远。")
    reservations = [
        row
        for row in overlaps(
            db, int(now.timestamp()), int(now.timestamp()) + 2 * 86400, "AND owner = :owner", owner=USER
        )
        if row["cancelled_at"] is None
    ]

    def collision(a, b):
        return next((r for r in reservations if r["starts"] < b and r["ends"] > a), None)

    conflict = False
    long_legs = []
    for leg in result["legs"]:
        if leg["over_buffer"]:
            i, j = leg["from_index"], leg["to_index"]
            long_legs.append((i, j))
            gap = f"还差 {leg['shortfall']} 分钟" if leg["shortfall"] else "相邻空档足够"
            warnings.append(
                f"第 {i+1} → {j+1} 站步行约 {leg['minutes']} 分钟，预留 {leg['minutes'] - leg['over_buffer']} 分钟，{gap}。"
            )
            conflict |= bool(leg["shortfall"])
        elif leg["shortfall"]:
            i, j = leg["from_index"], leg["to_index"]
            left, right = result["stops"][i], result["stops"][j]
            reason = "时段重叠" if left["ends"] > right["starts"] else "步行时间不足"
            warnings.append(f"第 {i+1}、{j+1} 站{reason}，还差 {leg['shortfall']} 分钟。")
            conflict = True
    for stop in active:
        clash = collision(stop["starts"], stop["ends"])
        if clash:
            warnings.append(f"第 {stop['index']+1} 站与已有预约 {ALL_SEATS[clash['seat_id']]['label']} 时间冲突。")
            conflict = True
    unavailable = [s for s in result["stops"] if s["status"] == "full" or s.get("code") == "closed"]
    for s in unavailable:
        warnings.append(f"第 {s['index']+1} 站{s['name']}在所选时段未能安排。")
    if not warnings:
        return

    # Try keeping all venues first. A backwards pass can move an earlier study
    # period when a lunch slot cannot be pushed any later.
    checked = {}

    def fit(venues, backward, delay=None):
        proposed = []
        edge = None
        sequence = list(zip(active, venues))
        for stop, v in reversed(sequence) if backward else sequence:
            a, b = stop["starts"], stop["ends"]
            step = 60 if stop.get("meal") else 1800
            if stop["index"] == delay:
                a, b = a + 1800, b + 1800
            if edge:
                travel = extra_walk(route(v, edge["venue"], speed)["minutes"], stop, edge) * 60
                if backward:
                    shift = min(0, (edge["starts"] - travel - b) // step) * step
                else:
                    shift = max(0, ceil((edge["ends"] + travel - a) / step)) * step
                a, b = a + shift, b + shift
            for _ in range(len(reservations) + 1):
                busy = collision(a, b)
                if not busy:
                    break
                shift = ((busy["starts"] - b) // step if backward else ceil((busy["ends"] - a) / step)) * step
                a, b = a + shift, b + shift
            if (
                a < int(now.timestamp())
                or local_time(a).date() != local_time(stop["starts"]).date()
                or (stop["window"].get("now") and a != stop["starts"])
            ):
                return None
            if v == stop["venue"] and a == stop["starts"]:
                candidate = stop
            else:
                i = stop["index"]
                key = (i, v, a, b)
                if key not in checked:
                    sp = {
                        k: x
                        for k, x in specs[i].items()
                        if k not in ("date", "period", "book", "start_is_arrival")
                    }
                    sp.update(venue=v, window=public_window(a, b))
                    relaxed = []
                    if v != stop["venue"]:
                        # A substitute hall has its own numbering scheme. Never transfer
                        # a floor, zone or printed seat ID to the other building.
                        for field, label in (
                            ("floor", "楼层"),
                            ("zone", "分区"),
                            ("seat_number", "座号"),
                            ("seat_id", "座号"),
                        ):
                            if field in sp:
                                sp.pop(field)
                                relaxed.append(label)
                        original_criteria = stop.get("criteria", [])
                        sp["criteria"] = applicable(v, original_criteria)
                        if any(
                            c not in sp["criteria"] and c["feature"] not in ("floor", "zone")
                            for c in original_criteria
                        ):
                            relaxed.append("原馆专属条件")
                    checked[key] = dict(option(db, now, sp, v), relaxed=relaxed)
                candidate = checked[key]
            if candidate["status"] != "ready":
                return None
            proposed.append(candidate)
            edge = candidate
        if backward:
            proposed.reverse()
        score, trip = evaluate(proposed, speed=speed)
        if score[1]:
            return None
        changes = []
        for old, new in zip(active, proposed):
            if (old["venue"], old["starts"]) != (new["venue"], new["starts"]):
                changes.append(
                    dict(
                        index=old["index"],
                        venue=new["venue"],
                        name=new["name"],
                        window=new["window"],
                        meal=new.get("meal"),
                        seats=new["seats"],
                        relaxed=new.get("relaxed", []),
                    )
                )
        if not changes:
            return None
        return dict(
            changes=changes,
            meters=trip["meters"],
            minutes=trip["minutes"],
            saved=result["meters"] - trip["meters"],
            legs=[
                dict(
                    minutes=l["minutes"],
                    slack=l["slack"],
                    over_buffer=l["over_buffer"],
                    from_index=active[l["from_index"]]["index"],
                    to_index=active[l["to_index"]]["index"],
                )
                for l in trip["legs"]
            ],
        )

    original = [s["venue"] for s in active]
    suggestions = result["suggestions"]
    if not unavailable:
        # A nearby dining room can resolve a tight leg even if total distance grows.
        shorter = []
        for i, v in enumerate(original):
            meal_swaps = []
            for alternate in alternatives(v):
                venues = original[:i] + [alternate] + original[i + 1 :]
                candidate = fit(venues, False) or fit(venues, True)
                if not candidate:
                    continue
                if (
                    v in DINING
                    and len(candidate["changes"]) == 1
                    and any(active[i]["index"] in pair for pair in long_legs)
                    and sum(bool(l["over_buffer"]) for l in candidate["legs"]) < len(long_legs)
                ):
                    meal_swaps.append(dict(candidate, kind="meal"))
                elif candidate["saved"] > 0:
                    shorter.append(candidate)
            if meal_swaps:
                suggestions.append(min(meal_swaps, key=lambda x: x["meters"]))
        if conflict:
            fixed = fit(original, False) or fit(original, True)
            if fixed:
                suggestions.append(dict(fixed, kind="time"))
        if shorter and (long_walk or not suggestions):
            best = min(shorter, key=lambda c: (c["meters"], len(c["changes"])))
            suggestions.append(dict(best, kind="walk"))
        if not suggestions and not conflict:
            for leg in sorted(result["legs"], key=lambda l: -l["minutes"]):
                fixed = fit(original, False, delay=leg["to_index"])
                if fixed:
                    suggestions.append(dict(fixed, kind="space"))
                    break
    if not suggestions:
        suggest_local_changes(db, now, specs, result, unavailable, active, collision)


def suggest_local_changes(db, now, specs, result, unavailable, active, collision):
    # No feasible complete trip. Check local changes against their immediate
    # neighbours and the reader's bookings, never present them as a full fix.
    suggestions = result["suggestions"]
    speed = result["walking_speed"]
    targets = {s["index"] for s in unavailable}
    targets.update(s["index"] for s in active if collision(s["starts"], s["ends"]))
    for leg in result["legs"]:
        if leg["shortfall"] or leg["over_buffer"]:
            targets.update((leg["to_index"], leg["from_index"]))
    for i in sorted(targets):
        stop, spec = result["stops"][i], specs[i]
        v = stop["venue"]
        if not stop.get("window") or stop["window"].get("now"):
            continue
        if v in DINING:
            try:
                a, b, _, _ = slot(now, spec, v)
            except LibraryError:
                continue
            base = local_time(a).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
            starts = [
                int(base) + m * 60
                for lo, hi in VENUES[v]["hours"]
                for m in range(lo - BUFFER, hi + BUFFER - (b - a) // 60 + 1, 5)
            ]
        elif "starts" in stop:
            a, b = stop["starts"], stop["ends"]
            starts = [a + m * 1800 for m in range(-47, 48)]
        else:
            continue
        left = next((s for s in reversed(active) if s["index"] < i), None)
        right = next((s for s in active if s["index"] > i), None)
        for t in sorted(starts, key=lambda x: abs(x - a)):
            end = t + b - a
            if t == a or t < now.timestamp() or local_time(t).date() != local_time(a).date() or collision(t, end):
                continue
            approx = {"meal": v in DINING}
            if (
                left
                and t < left["ends"] + extra_walk(route(left["venue"], v, speed)["minutes"], left, approx) * 60
            ):
                continue
            if (
                right
                and end + extra_walk(route(v, right["venue"], speed)["minutes"], approx, right) * 60
                > right["starts"]
            ):
                continue
            sp = {k: x for k, x in spec.items() if k not in ("date", "period", "book", "start_is_arrival")}
            candidate = option(db, now, dict(sp, window=public_window(t, end)), v)
            if candidate["status"] == "ready":
                change = {k: candidate[k] for k in ("name", "venue", "window", "seats")}
                change.update(index=i, meal=candidate.get("meal"))
                suggestions.append(dict(kind="partial", changes=[change]))
                break
    if not suggestions:
        result["warnings"].append("相邻时段、营业时间和可用座位无法同时满足，未找到可核实的替代时段。")
