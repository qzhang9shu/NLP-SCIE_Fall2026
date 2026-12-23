"""Seat geometry traced from the two reference floor plans, in map units."""

from bisect import bisect_right
from heapq import heappop, heappush
from math import atan2, cos, degrees, dist, radians, sin


FACILITIES = {"toilet": "洗手间", "water": "茶水间", "quiet": "隔音椅区", "elevator": "在用电梯"}
TYPES = {
    "4-inner": "四楼内圈", "4-four": "四楼外圈四排", "4-three": "四楼外圈三排",
    "4-two": "四楼外圈两排", "4-single": "四楼外圈单独座",
    "5-inner": "五楼内圈", "5-four": "五楼外圈四排", "5-two": "五楼外圈两排",
    "5-computer": "五楼环形电脑座",
}
ROW_LABELS = {"inner": "靠内圈", "middle": "中间排", "outer": "靠外圈"}
MULTI_ROW_TYPES = {"4-four", "4-three", "4-two", "5-four", "5-two"}

# Native coordinates of the unannotated 1416 × 1079 plans. The view omits
# the title column. Each group gives its first number, row count, center and angle.
VIEW_SIZE = (1195, 1079)
GROUPS = {
    4: [
        (1, 2, 503, 138, -28), (5, 2, 550, 117, -23), (9, 2, 600, 103, -17),
        (13, 2, 652, 94, -2), (17, 2, 705, 97, 10), (21, 1, 758, 110, 22),
        (23, 4, 578, 206, -22), (31, 4, 637, 191, -13), (39, 4, 700, 184, 0),
        (47, 4, 762, 194, 14), (55, 4, 818, 223, 32), (63, 4, 866, 265, 47),
        (71, 4, 903, 316, 57), (79, 4, 937, 374, 59), (87, 4, 962, 427, 65),
        (95, 4, 1009, 547, 69), (103, 4, 1025, 601, 79), (111, 4, 1032, 655, 84),
        (119, 4, 1032, 709, 95), (127, 4, 864, 918, -23), (135, 4, 804, 934, -8),
        (143, 4, 742, 937, 4), (151, 4, 675, 927, 12), (159, 4, 614, 910, 18),
        (167, 1, 639, 985, 12), (169, 1, 593, 973, 17), (171, 1, 547, 959, 18),
        (173, 1, 500, 940, 25), (175, 2, 451, 924, 27), (179, 2, 403, 899, 28),
        (183, 2, 356, 873, 30), (187, 3, 308, 853, 32), (193, 3, 236, 808, 40),
        (199, 3, 192, 770, 46), (205, 3, 156, 728, 52), (211, 3, 125, 686, 55),
        (217, 4, 272, 386, -46), (225, 4, 319, 343, -39), (233, 4, 370, 308, -32),
        (241, 4, 425, 276, -27),
    ],
    5: [
        (1, 4, 562, 229, -16), (9, 4, 621, 220, -6), (17, 4, 681, 219, 4),
        (25, 4, 740, 233, 20), (33, 4, 786, 265, 41), (41, 4, 827, 308, 54),
        (49, 4, 859, 356, 60), (57, 4, 884, 405, 65), (65, 4, 901, 455, 71),
        (73, 2, 732, 138, 18), (77, 2, 786, 158, 22), (81, 2, 838, 185, 33),
        (85, 2, 882, 222, 47), (89, 2, 916, 267, 59), (93, 2, 942, 320, 68),
    ],
}

# Each floor has an exterior, two separate wall islands, and the central void.
# Splitting the islands creates two open corridors directly in the floor shape.
OUTLINES = {
    4: [
        "M 64 598 C 80 470 179 335 282 248 C 413 136 551 46 677 60 C 791 70 905 181 970 271 C 1070 406 1158 551 1149 687 C 1145 836 1036 968 903 996 C 788 1036 667 1035 539 1005 C 389 978 241 907 152 817 C 90 766 58 700 64 598 Z",
        "M 276 506 C 315 431 430 363 534 312 C 624 267 665 257 714 270 C 774 279 800 301 843 378 C 905 483 977 635 941 732 L 862 710 C 886 637 840 523 798 435 C 774 385 753 345 701 352 C 663 353 616 372 547 396 C 469 425 426 468 389 507 Z",
        "M 272 573 L 389 572 C 429 643 570 727 658 760 C 733 786 801 787 824 763 L 882 820 C 833 866 782 879 718 868 C 596 855 470 781 388 715 C 325 664 287 617 272 573 Z",
        "M 482 540 C 489 484 556 451 622 428 C 663 414 706 426 728 455 C 753 490 770 550 790 604 C 810 661 784 702 747 718 C 705 735 644 700 586 672 C 529 644 469 598 482 540 Z",
    ],
    5: [
        "M 66 501 C 62 412 91 339 156 291 C 235 232 322 178 426 143 C 543 103 642 79 750 85 C 878 91 950 167 1009 284 C 1062 395 1071 526 1072 657 C 1073 793 1043 889 980 953 C 908 1035 816 1068 705 1054 C 618 1046 536 1013 460 982 C 343 925 242 825 169 731 C 106 648 66 584 66 501 Z",
        "M 251 496 C 275 434 341 402 423 347 C 513 293 597 256 650 256 C 738 249 792 308 835 390 C 892 490 936 625 904 714 L 823 693 C 846 622 811 544 778 471 C 750 409 734 359 696 345 C 648 328 598 355 528 382 C 455 414 385 455 362 497 Z",
        "M 253 565 L 363 565 C 415 644 545 719 650 750 C 702 767 744 765 779 748 L 830 816 C 791 851 742 861 682 848 C 566 827 455 754 375 697 C 319 657 268 606 253 565 Z",
        "M 450 531 C 455 480 513 442 580 418 C 644 394 680 407 707 444 C 739 484 755 548 768 588 C 788 649 753 693 716 705 C 667 724 608 687 556 665 C 507 642 441 589 450 531 Z",
    ],
}

PASSAGES = {
    4: [
        ("M 276 506 L 389 507 L 389 572 L 272 573 Z", (331, 539), 0),
        ("M 824 763 L 862 710 L 941 732 L 882 820 Z", (875, 765), 35),
    ],
    5: [
        ("M 251 496 L 362 497 L 363 565 L 253 565 Z", (306, 531), 0),
        ("M 779 748 L 823 693 L 904 714 L 830 816 Z", (836, 754), 34),
    ],
}

# Path nodes on either ring meet at exactly the corridor positions on the map.
WALKS = {
    4: [
        [(262, 539), (298, 442), (418, 347), (531, 287), (646, 239), (760, 249),
         (866, 353), (926, 452), (963, 559), (977, 676), (911, 789), (815, 866),
         (725, 894), (589, 866), (468, 812), (349, 720), (267, 626)],
        [(410, 539), (432, 475), (487, 435), (577, 392), (671, 373), (737, 380),
         (782, 451), (817, 533), (839, 610), (842, 689), (810, 727), (753, 758),
         (665, 748), (569, 707), (478, 655), (422, 592)],
    ],
    5: [
        [(228, 531), (264, 422), (356, 356), (484, 276), (578, 252), (681, 245),
         (766, 274), (828, 336), (878, 429), (925, 529), (937, 664), (871, 780),
         (798, 855), (697, 872), (573, 837), (451, 771), (344, 696), (253, 615)],
        [(388, 531), (408, 463), (481, 414), (551, 380), (638, 358), (706, 369),
         (755, 438), (791, 520), (812, 607), (811, 677), (787, 718), (723, 746),
         (641, 739), (552, 706), (466, 652), (408, 592)],
    ],
}
BRIDGES = {4: [(0, 0), (10, 10)], 5: [(0, 0), (11, 10)]}

# Entries for a bridge's two toilets are rendered as separate facility points.
MARKERS = {
    4: [
        ("elevator", 483, 382, True),
        ("toilet", 352, 476, True), ("toilet", 352, 605, True),
        ("toilet", 903, 681, True), ("toilet", 810, 815, True),
    ],
    5: [
        ("elevator", 447, 379, True),
        ("toilet", 328, 464, True), ("toilet", 328, 599, True),
        ("toilet", 864, 662, True), ("toilet", 767, 805, True),
    ],
}

# The blue rooms face the outer ring. The green strip follows the fourth-floor
# exterior, with access along its seat-facing edge.
FACILITY_AREAS = {
    4: [
        {"kind": "water", "boundary": [(720, 268), (771, 283), (751, 333), (707, 319)],
         "label_at": (738, 300), "access": [(745, 276)]},
        {"kind": "quiet",
         "boundary": [(1046, 472), (1083, 448), (1108, 504), (1132, 565), (1145, 639),
                      (1145, 703), (1131, 773), (1109, 816), (1068, 804), (1088, 750),
                      (1101, 693), (1105, 640), (1095, 583), (1075, 525)],
         "label_at": (1124, 654), "access": [(1046, 472), (1075, 525), (1095, 583),
                                              (1105, 640), (1101, 693), (1088, 750), (1068, 804)]},
    ],
    5: [
        {"kind": "water", "boundary": [(690, 263), (741, 277), (722, 325), (679, 313)],
         "label_at": (709, 295), "access": [(716, 270)]},
    ],
}


def seat_id(floor, zone, number):
    return f"{floor}-{zone}-{number:03}"


def seat(floor, zone, number, kind, x, y, angle, neighbors):
    identifier = seat_id(floor, zone, number)
    return {
        "id": identifier, "floor": floor, "zone": zone, "number": f"{number:03}",
        "type": kind, "label": f"{floor}楼{'内圈' if zone == 'in' else '外圈'} {number:03}号",
        "x": round(x, 2), "y": round(y, 2), "angle": round(angle, 2),
        "neighbors": {side: seat_id(floor, zone, n) for side, n in neighbors.items() if n is not None},
    }


def table_seats(floor, first, rows, x, y, angle):
    # Seen from either chair, "left" and "right" swap across the table.
    kind = f"{floor}-{ {1: 'single', 2: 'two', 3: 'three', 4: 'four'}[rows] }"
    columns = [list(range(first, first + rows)), list(range(first + 2 * rows - 1, first + rows - 1, -1))]
    if (floor == 5 and first < 73) or (floor == 4 and first >= 217):
        columns = [column[::-1] for column in columns]
    if floor == 4 and 127 <= first <= 173:
        columns.reverse()
    if floor == 4 and first in (179, 183, 187, 199, 205, 211):
        columns = [column[::-1] for column in columns[::-1]]
    if floor == 4 and first in (175, 193):
        columns = [list(range(first + rows, first + 2 * rows)), list(range(first, first + rows))]
    rot = radians(angle)
    # Project the direction to the atrium onto the long axis of this desk.
    # Across-the-table pairs share a row, irrespective of how seats are numbered.
    toward_atrium = -(VIEW_SIZE[0] / 2 - x) * sin(rot) + (VIEW_SIZE[1] / 2 - y) * cos(rot)
    for column, numbers in enumerate(columns):
        offset_x = (column - 0.5) * 23
        for row, number in enumerate(numbers):
            offset_y = (row - (rows - 1) / 2) * 11.6
            previous = numbers[row - 1] if row else None
            following = numbers[row + 1] if row + 1 < rows else None
            left, right = (previous, following) if column == 0 else (following, previous)
            entry = seat(floor, "out", number, kind,
                         x + offset_x * cos(rot) - offset_y * sin(rot),
                         y + offset_x * sin(rot) + offset_y * cos(rot), angle + 180 * column,
                         {"left": left, "right": right, "across": columns[1 - column][row]})
            if rows > 1:
                side = "middle" if offset_y == 0 else "inner" if toward_atrium * offset_y > 0 else "outer"
                entry.update(row_side=side, row_label=ROW_LABELS[side])
            yield entry


def catmull(points, closed=False):
    """Sample a spline through every traced control point."""
    for index in range(len(points) if closed else len(points) - 1):
        length = len(points)
        p0 = points[(index - 1) % length] if closed or index else points[0]
        p1, p2 = points[index], points[(index + 1) % length]
        p3 = points[(index + 2) % length] if closed or index + 2 < length else points[-1]
        for part in range(10):
            t = part / 10
            yield tuple(0.5 * (2*b + (-a+c)*t + (2*a-5*b+4*c-d)*t*t + (-a+3*b-3*c+d)*t*t*t)
                        for a, b, c, d in zip(p0, p1, p2, p3))
    yield points[0] if closed else points[-1]


def evenly_spaced(points, count):
    path = list(catmull(points))
    lengths = [0.0]
    for a, b in zip(path, path[1:]):
        lengths.append(lengths[-1] + dist(a, b))
    for i in range(count):
        target = lengths[-1] * i / (count - 1)
        segment = min(bisect_right(lengths, target) - 1, len(path) - 2)
        a, b = path[segment:segment + 2]
        ratio = (target - lengths[segment]) / (lengths[segment + 1] - lengths[segment])
        yield tuple(x + ratio * (y - x) for x, y in zip(a, b))


def inner_seats(floor):
    if floor == 4:
        lower = [(466, 550), (467, 576), (489, 616), (539, 661), (612, 698),
                 (672, 725), (724, 734), (758, 726), (784, 705)]
        upper = [(793, 693), (809, 651), (805, 613), (787, 548), (764, 496),
                 (739, 450), (697, 419), (648, 410), (600, 421), (549, 440),
                 (507, 464), (477, 505), (466, 534)]
        count = 56
    else:
        lower = [(431, 538), (434, 568), (457, 605), (507, 654), (570, 686),
                 (630, 715), (681, 726), (726, 719), (758, 697)]
        upper = [(769, 682), (786, 648), (791, 612), (777, 559), (758, 514),
                 (732, 460), (704, 417), (670, 398), (621, 390), (573, 403),
                 (524, 424), (473, 456), (445, 489), (432, 522)]
        count = 58
    points = [*evenly_spaced(lower, 25), *evenly_spaced(upper, count - 25)]
    for i, (x, y) in enumerate(points):
        before, after = points[i - 1], points[(i + 1) % count]
        facing = degrees(atan2(after[1] - before[1], after[0] - before[0])) - 90
        yield seat(floor, "in", i + 1, f"{floor}-inner", x, y, facing,
                   {"left": (i - 1) % count + 1, "right": (i + 1) % count + 1})


COMPUTER_TRIANGLES = [
    ((497, 846), [(97, 512, 839), (98, 497, 863), (99, 484, 839)]),
    ((442, 821), [(100, 456, 816), (102, 442, 838), (101, 429, 815)]),
]
COMPUTER_ROUNDS = [
    ((362, 779), [109, 108, 107, 106, 105, 104, 103]),
    ((293, 731), [113, 112, 111, 110, 116, 115, 114]),
    ((234, 666), [120, 119, 118, 117, 123, 122, 121]),
]


def computer_groups():
    for (x, y), points in COMPUTER_TRIANGLES:
        yield {"shape": "triangle", "x": x, "y": y}, points
    for (x, y), numbers in COMPUTER_ROUNDS:
        points = []
        for i, number in enumerate(numbers):
            angle = radians(-81 + i * 360 / len(numbers))
            points.append((number, x + 25*cos(angle), y + 25*sin(angle)))
        yield {"shape": "round", "x": x, "y": y}, points


def project(point, nodes, edges):
    best = None
    for i, j in edges:
        a, b = nodes[i], nodes[j]
        dx, dy = b[0] - a[0], b[1] - a[1]
        fraction = max(0, min(1, ((point[0] - a[0])*dx + (point[1] - a[1])*dy) / (dx*dx + dy*dy)))
        offset = dist(point, (a[0] + fraction*dx, a[1] + fraction*dy))
        if best is None or offset < best[0]:
            best = (offset, i, j, fraction*dist(a, b))
    return best


def walk_network(floor):
    outer, inner = WALKS[floor]
    nodes = outer + inner
    edges = [[(start + i, start + (i + 1) % len(loop)) for i in range(len(loop))]
             for start, loop in ((0, outer), (len(outer), inner))]
    bridges = [(a, len(outer) + b) for a, b in BRIDGES[floor]]
    center = next((x, y) for kind, x, y, active in MARKERS[floor] if kind == "elevator" and active)
    elevator = len(nodes)
    nodes.append(center)
    entrances = []
    for ring in edges:
        _, a, b, distance_along = project(center, nodes, ring)
        ratio = distance_along / dist(nodes[a], nodes[b])
        entry = tuple(start + (end - start) * ratio for start, end in zip(nodes[a], nodes[b]))
        if ratio == 0:
            doorway = a
        elif ratio == 1:
            doorway = b
        else:
            doorway = len(nodes)
            nodes.append(entry)
            ring.remove((a, b))
            ring.extend(((a, doorway), (doorway, b)))
        entrances.append(entry)
        bridges.append((doorway, elevator))
    return nodes, edges, bridges, elevator, entrances


def travel_distances(floor, seats, network):
    nodes, edges, bridges, elevator, _ = network
    graph = [[] for _ in nodes]
    for a, b in edges[0] + edges[1] + bridges:
        length = dist(nodes[a], nodes[b])
        graph[a].append((b, length))
        graph[b].append((a, length))

    def endpoints(projection):
        offset, a, b, length = projection
        return [(a, offset + length), (b, offset + dist(nodes[a], nodes[b]) - length)]

    attachments = [project((s["x"], s["y"]), nodes, edges[s["zone"] == "in"]) for s in seats]
    for feature in FACILITIES:
        if feature == "elevator":
            sources = []
            queue = [(elevator, 0)]
        else:
            sources = [project((x, y), nodes, bridges[:len(BRIDGES[floor])])
                       for kind, x, y, active in MARKERS[floor] if kind == feature and active]
            sources.extend(project(point, nodes, edges[0]) for area in FACILITY_AREAS[floor]
                           if area["kind"] == feature for point in area["access"])
            queue = [item for source in sources for item in endpoints(source)]
        if not queue:
            for entry in seats:
                entry["distance"][feature] = None
                entry["band"][feature] = "absent"
            continue
        frontier, shortest = [], {}
        for node, cost in queue:
            heappush(frontier, (cost, node))
        while frontier:
            cost, node = heappop(frontier)
            if node in shortest:
                continue
            shortest[node] = cost
            for nxt, weight in graph[node]:
                if nxt not in shortest:
                    heappush(frontier, (cost + weight, nxt))
        values = []
        for projection in attachments:
            cost = min(shortest[node] + offset for node, offset in endpoints(projection))
            for source in sources:
                if source[1:3] == projection[1:3]:
                    cost = min(cost, source[0] + projection[0] + abs(source[3] - projection[3]))
            values.append(round(cost))
        ordered = sorted(values)
        near, far = ordered[len(ordered)//3], ordered[2*len(ordered)//3]
        for entry, value in zip(seats, values):
            entry["distance"][feature] = value
            entry["band"][feature] = "near" if value <= near else "far" if value >= far else "middle"


def make_layout(floor):
    entries = list(inner_seats(floor))
    desks = []
    for group in GROUPS[floor]:
        entries.extend(table_seats(floor, *group))
        _, rows, x, y, angle = group
        desks.append({"shape": "paired", "rows": rows, "x": x, "y": y, "angle": angle})
    if floor == 5:
        for desk, points in computer_groups():
            desks.append(desk)
            for i, (number, x, y) in enumerate(points):
                adjacent = {"left": points[i - 1][0], "right": points[(i + 1) % len(points)][0]}
                facing = degrees(atan2(desk["y"] - y, desk["x"] - x))
                entries.append(seat(5, "out", number, "5-computer", x, y, facing, adjacent))
    for entry in entries:
        entry.update(distance={}, band={})
    network = walk_network(floor)
    travel_distances(floor, entries, network)
    markers = [{"kind": kind, "x": x, "y": y, "active": active,
                "label": FACILITIES[kind]} for kind, x, y, active in MARKERS[floor]]
    passages = [{"outline": outline, "x": point[0], "y": point[1], "angle": angle}
                for outline, point, angle in PASSAGES[floor]]
    areas = [{**area, "label": FACILITIES[area["kind"]]} for area in FACILITY_AREAS[floor]]
    entrances = network[-1]
    return {"floor": floor, "view_size": VIEW_SIZE, "outlines": OUTLINES[floor], "markers": markers,
            "reception": {"x": 185, "y": 531, "label": "前台"} if floor == 4 else None,
            "passages": passages, "elevator_access": entrances, "facility_areas": areas,
            "desks": desks, "seats": entries}


LAYOUTS = {floor: make_layout(floor) for floor in (4, 5)}
SEATS = {entry["id"]: entry for layout in LAYOUTS.values() for entry in layout["seats"]}
