"""Campus coordinates are pixels on the supplied 1388 x 1080 illustration."""

from functools import lru_cache
from heapq import heappop, heappush
from math import ceil, cos, dist, radians, sin

from layout import LAYOUTS, TYPES, FACILITIES

DEFAULT_SPEED = 75
MEALS = [(390, 540), (630, 810), (990, 1170)]
VENUES = {
    "qwc": dict(name="钱伟长图书馆", point=(1112, 800), hours=[(360, 1320)], bookable=True),
    "study": dict(name="图书楼 · 24 小时自习室", point=(475, 548), hours=[(0, 1440)], bookable=True),
    "liuyun": dict(name="留韵食堂", point=(1108, 746), hours=MEALS, bookable=False),
    "shuixiu": dict(name="水秀食堂", point=(780, 541), hours=MEALS, bookable=False),
    "yixin": dict(name="益新食堂", point=(203, 572), hours=MEALS, bookable=False),
    "shanming": dict(name="山明食堂", point=(208, 408), hours=MEALS, bookable=False),
}
NAMES = {k: v["name"] for k, v in VENUES.items()}
DINING_CODES = {"liuyun": "L", "shuixiu": "S", "yixin": "Y", "shanming": "M"}
DINING = tuple(DINING_CODES)
VENUE_HELP = "可查询钱伟长馆、图书楼以及留韵、水秀、益新、山明四家食堂。"
KINDS = {
    **TYPES,
    "ring": "环形自习座",
    "edge": "外沿自习座",
    "center": "中心圆桌（推定编号）",
    "two": "双人餐桌",
    "four": "四人餐桌",
}
AMENITIES = {**FACILITIES, "gate2": "2 号门", "gate3": "3 号门", "entrance": "出入口"}

# The southern crossing opposite 东区正门 is missing from the illustration.
EAST_GATE_2 = (962, 784)
PATHS = [
    # West campus: the forecourt south of 图书楼, west bank of the pond
    # and the paths around the student residences and two dining halls.
    [(475, 548), (451, 554), (427, 561), (395, 572), (342, 572), (295, 572), (248, 572), (203, 572)],
    [
        (342, 572),
        (342, 547),
        (344, 530),
        (350, 495),
        (358, 464),
        (365, 448),
        (381, 425),
        (400, 406),
        (430, 390),
        (464, 375),
        (487, 372),
    ],
    [(358, 464), (303, 464), (246, 464), (236, 448), (244, 430), (255, 412), (244, 408), (208, 408)],
    [
        (208, 408),
        (171, 410),
        (144, 408),
        (127, 404),
        (127, 442),
        (129, 475),
        (129, 536),
        (133, 571),
        (158, 578),
        (203, 572),
    ],
    [(236, 448), (199, 445), (159, 445), (127, 442)],
    [
        (1112, 800),
        (1111, 780),
        (1108, 746),
        (1115, 714),
        (1112, 695),
        (1101, 691),
        (1102, 630),
        (1101, 554),
        (1101, 507),
        (1098, 493),
        (1085, 486),
        (1085, 411),
        (1084, 351),
        (991, 351),
    ],
    [(1111, 780), (1078, 779), (1020, 783), (991, 786), (991, 638), (991, 490), (991, 351)],
    # From the plaza at 水秀 past HD/HE, then across 南陈路 into the east campus.
    [
        (797, 582),
        (814, 602),
        (833, 629),
        (840, 642),
        (843, 663),
        (861, 694),
        (879, 709),
        (899, 738),
        (921, 770),
        (946, 782),
        EAST_GATE_2,
        (991, 786),
    ],
    [(991, 351), (958, 353), (850, 351), (784, 356), (701, 354), (663, 354), (583, 354), (541, 354)],
    [(701, 354), (708, 364), (702, 376), (699, 389), (710, 430), (726, 449), (742, 480), (761, 508), (780, 541)],
    [(663, 354), (678, 366), (699, 389)],
    [
        (541, 354),
        (500, 363),
        (487, 372),
        (497, 396),
        (511, 421),
        (538, 448),
        (546, 462),
        (548, 488),
        (549, 504),
        (558, 511),
        (555, 532),
        (540, 549),
        (517, 554),
        (475, 548),
    ],
    [
        (475, 548),
        (502, 567),
        (541, 581),
        (552, 599),
        (571, 618),
        (595, 625),
        (614, 621),
        (637, 610),
        (673, 608),
        (724, 608),
        (747, 606),
        (767, 601),
        (788, 590),
        (797, 582),
        (790, 562),
        (780, 541),
    ],
]
GRAPH = {}
for path in PATHS:
    for a, b in zip(path, path[1:]):
        GRAPH.setdefault(a, {})[b] = GRAPH.setdefault(b, {})[a] = dist(a, b)


def route(source, target, speed=DEFAULT_SPEED):
    meters, points = shortest_path(source, target)
    return dict(source=source, target=target, meters=meters, minutes=ceil(meters / speed), points=points)


@lru_cache(maxsize=len(VENUES) ** 2)
def shortest_path(source, target):
    start, goal = VENUES[source]["point"], VENUES[target]["point"]
    queue, seen = [(0, start, [start])], set()
    while queue:
        length, node, points = heappop(queue)
        if node in seen:
            continue
        if node == goal:
            meters = round(length * 1000 / 990)
            return meters, points
        seen.add(node)
        for other, cost in GRAPH[node].items():
            if other not in seen:
                heappush(queue, (length + cost, other, points + [other]))
    raise ValueError("地图道路未连通")


def chair(venue, zone, number, kind, x, y, angle, table):
    code = f"{zone}{number:03}"
    return dict(
        id=f"{venue}-{code}",
        venue=venue,
        floor=1,
        zone=zone,
        number=f"{number:03}",
        code=code,
        label=f"{NAMES[venue]} {table+'桌 ' if venue in DINING else ''}{code}",
        type=kind,
        table=table,
        x=round(x, 2),
        y=round(y, 2),
        angle=angle,
        neighbors={},
        distance={},
        band={},
    )


def study_layout():
    seats, desks = [], []
    cx, cy = 776, 632

    # Desk radii, seat radii and angles follow the printed endpoints.
    def arc(zone, lo, hi, r, sr, start, end):
        group = f"{zone}{lo}"
        desks.append(dict(zone=zone, r=r, start=start, end=end, x=cx, y=cy))
        row = []
        for n in range(lo, hi + 1):
            angle = start + (end - start) * (n - lo) / (hi - lo)
            t = radians(angle)
            s = chair(
                "study",
                zone,
                n,
                "edge" if zone == "A" else "ring",
                cx + sr * cos(t),
                cy + sr * sin(t),
                angle + (180 if sr > r else 0),
                group,
            )
            if row:
                s["neighbors"]["left"] = row[-1]["id"]
                row[-1]["neighbors"]["right"] = s["id"]
            row.append(s)
        seats.extend(row)

    for i in range(7):
        seats.append(chair("study", "A", i + 1, "edge", 1381 - 42 * i, 241 + 23 * i, -119, "A1"))
    arc("A", 8, 18, 386, 367, 36, 124)
    arc("B", 1, 43, 380, 360, -38, -178)
    for first, sr in [(44, 341), (108, 294)]:
        for i, (a, b) in enumerate([(-35, -67), (-74, -103), (-110, -142), (-149, -184)]):
            arc("B", first + i * 8, first + i * 8 + (9 if i == 3 else 7), 319, sr, a, b)
        arc("B", first + 34, first + 43, 319, sr, 135, 97)
        arc("B", first + 44, first + 53, 319, sr, 86, 54)
        arc("B", first + 54, first + 63, 319, sr, 8, -28)
    for first, sr, count in [(1, 187, 22), (55, 141, 19)]:
        cut = count // 3
        for offset, size, a, b in [
            (0, cut, -20, -55),
            (cut, count - 2 * cut, -69, -109),
            (count - cut, cut, -121, -157),
        ]:
            arc("C", first + offset, first + offset + size - 1, 164, sr, a, b)
        start = first + count
        for j, (a, b) in enumerate([(181, 128), (115, 68), (56, 0)]):
            num = (11, 10, 11) if first == 1 else (7, 7, 7)
            k = start + sum(num[:j])
            arc("C", k, k + num[j] - 1, 164, sr, a, b)
    arc("C", 95, 101, 93, 72, -40, -143)
    arc("C", 102, 108, 93, 72, 185, 43)
    for i in range(6):
        a = -54 + 60 * i
        s = chair(
            "study", "C", 109 + i, "center", cx + 38 * cos(radians(a)), cy + 38 * sin(radians(a)), a + 180, "C109"
        )
        s["neighbors"] = {side: f"study-C{109+(i+d)%6}" for side, d in [("left", -1), ("right", 1)]}
        seats.append(s)
    markers = [
        dict(kind=k, x=x, y=y, label=AMENITIES[k])
        for k, x, y in [
            ("gate2", 1469, 349),
            ("gate3", 313, 781),
            ("toilet", 300, 676),
            ("toilet", 1574, 551),
            ("water", 1574, 636),
        ]
    ]
    for s in seats:
        p = (s["x"], s["y"])
        distances = {}
        for marker in markers:
            k = marker["kind"]
            d = dist(p, (marker["x"], marker["y"]))
            distances[k] = min(distances.get(k, d), d)
        distances["entrance"] = min(distances["gate2"], distances["gate3"])
        s["distance"] = {k: round(v) for k, v in distances.items()}
    for key in seats[0]["distance"]:
        values = sorted(s["distance"][key] for s in seats)
        for s in seats:
            v = s["distance"][key]
            s["band"][key] = "near" if v <= values[100] else "far" if v >= values[202] else "middle"
    return dict(
        venue="study",
        floor=1,
        seats=seats,
        desks=desks,
        view_size=[1670, 1150],
        markers=markers,
    )


def dining_tables(venue):
    if venue == "liuyun":
        for row in range(5):
            for col in range(6):
                yield 104 + col * 140 + 90 * (col >= 3), 165 + row * 111, 4
    elif venue == "shuixiu":
        for row in range(4):
            for col, x in enumerate([82, 172, 323, 435, 563, 675, 825, 915]):
                yield x, 196 + row * 134, 4 if 2 <= col <= 5 else 2
    elif venue == "yixin":
        # Four-seat tables surround a planted courtyard, with pairs by the windows.
        for row in range(5):
            for col, x in enumerate([78, 193, 315, 438, 562, 685, 807, 922]):
                if col in (3, 4) and row in (1, 2, 3):
                    continue
                yield x, 158 + row * 113, 2 if col in (0, 7) else 4
    elif venue == "shanming":
        # Two dining wings flank a central island with three serving counters.
        for row in range(5):
            for col, x in enumerate([83, 213, 343, 657, 787, 917]):
                yield x, 148 + row * 115, 2 if col in (0, 5) else 4


def dining_layout(venue):
    seats, desks = [], []
    for i, (x, y, capacity) in enumerate(dining_tables(venue)):
        table = f"{i+1:02}"
        desks.append(dict(x=x, y=y, table=table, capacity=capacity))
        row_seats = []
        for j in range(capacity):
            dx = (j // 2 * 2 - 1) * 17 if capacity == 4 else 0
            s = chair(
                venue,
                DINING_CODES[venue],
                len(seats) + 1,
                "four" if capacity == 4 else "two",
                x + dx,
                y + (-24 if j % 2 == 0 else 24),
                90 if j % 2 == 0 else -90,
                table,
            )
            row_seats.append(s)
            seats.append(s)
        for j, s in enumerate(row_seats):
            s["neighbors"]["across"] = row_seats[j ^ 1]["id"]
            if capacity == 4:
                s["neighbors"]["left" if j in (1, 2) else "right"] = row_seats[j ^ 2]["id"]
    return dict(venue=venue, floor=1, seats=seats, desks=desks, view_size=[1000, 730], markers=[])


PLANS = {("qwc", f): {**v, "venue": "qwc"} for f, v in LAYOUTS.items()}
PLANS["study", 1] = study_layout()
for venue in DINING:
    PLANS[venue, 1] = dining_layout(venue)
ALL_SEATS = {s["id"]: s for plan in PLANS.values() for s in plan["seats"]}
