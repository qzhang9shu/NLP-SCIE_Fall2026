import re
import unittest
from math import cos, pi, sin

from layout import LAYOUTS, MULTI_ROW_TYPES, SEATS, walk_network


def vertices(outline):
    """Approximate the map's cubic walls for point-in-floor checks."""
    fields = iter(re.findall(r"[MLCZ]|-?\d+(?:\.\d+)?", outline))
    points = []
    for command in fields:
        if command in ("M", "L"):
            points.append((float(next(fields)), float(next(fields))))
        elif command == "C":
            controls = [points[-1], *[(float(next(fields)), float(next(fields))) for _ in range(3)]]
            for step in range(1, 21):
                t = step / 20
                weights = ((1 - t)**3, 3*(1 - t)**2*t, 3*(1 - t)*t**2, t**3)
                points.append(tuple(sum(q * w for q, w in zip(axis, weights)) for axis in zip(*controls)))
    return list(zip(points, points[1:] + points[:1]))


def contains(edges, x, y):
    return sum((ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay)
               for (ax, ay), (bx, by) in edges) % 2 == 1


class LayoutGeometryTest(unittest.TestCase):
    def test_multi_row_sides_follow_table_orientation(self):
        examples = {"4-out-001": "outer", "4-out-002": "inner",
                    "4-out-039": "outer", "4-out-042": "inner",
                    "4-out-135": "inner", "4-out-138": "outer",
                    "4-out-193": "inner", "4-out-194": "middle", "4-out-195": "outer",
                    "5-out-001": "inner", "5-out-004": "outer",
                    "5-out-073": "outer", "5-out-074": "inner"}
        for key, side in examples.items():
            self.assertEqual(SEATS[key]["row_side"], side, key)
        for seat in SEATS.values():
            self.assertEqual("row_side" in seat, seat["type"] in MULTI_ROW_TYPES)
            if "row_side" in seat:
                opposite = SEATS[seat["neighbors"]["across"]]
                self.assertEqual(seat["row_side"], opposite["row_side"])
                if seat["row_side"] == "middle":
                    self.assertEqual(seat["type"], "4-three")

    def test_facility_signs_fit_inside_wall_islands_at_minimum_zoom(self):
        for plan in LAYOUTS.values():
            islands = [vertices(path) for path in plan["outlines"][1:3]]
            for m in plan["markers"]:
                # Includes the white border at maximum sign enlargement plus wall clearance.
                half = 27.5
                self.assertTrue(any(all(contains(edges, m['x'] + dx, m['y'] + dy)
                                        for dx in (-half, half) for dy in (-half, half))
                                    for edges in islands), m)

    def test_seat_marks_clear_the_walls(self):
        for layout in LAYOUTS.values():
            walls = [vertices(path) for path in layout["outlines"]]
            blocked = []
            for seat in layout["seats"]:
                angle = seat["angle"] * pi / 180
                # All four rotated corners, including the outline and wall clearance.
                for dx, dy in [(0, 0), (-6, -6), (-6, 6), (6, -6), (6, 6)]:
                    x = seat["x"] + dx*cos(angle) - dy*sin(angle)
                    y = seat["y"] + dx*sin(angle) + dy*cos(angle)
                    if not contains(walls[0], x, y) or any(contains(wall, x, y) for wall in walls[1:]):
                        blocked.append(seat["id"])
                        break
            self.assertEqual(blocked, [], layout["floor"])

    def test_reception_faces_the_west_passage_on_four_only(self):
        floor = LAYOUTS[4]
        desk = floor["reception"]
        self.assertEqual(desk["label"], "前台")
        self.assertLess(desk["x"], floor["passages"][0]["x"])
        self.assertLess(abs(desk["y"] - floor["passages"][0]["y"]), 15)
        self.assertTrue(contains(vertices(floor["outlines"][0]), desk["x"], desk["y"]))
        self.assertIsNone(LAYOUTS[5]["reception"])

    def test_open_passages_and_separate_computer_tables(self):
        for floor, layout in LAYOUTS.items():
            self.assertEqual(len(layout["passages"]), 2)
            walls = [vertices(path) for path in layout["outlines"]]
            for passage in layout["passages"]:
                x, y = passage["x"], passage["y"]
                self.assertTrue(contains(vertices(passage["outline"]), x, y), floor)
                self.assertTrue(contains(walls[0], x, y), floor)
                self.assertFalse(any(contains(wall, x, y) for wall in walls[1:]), floor)
        desks = LAYOUTS[5]["desks"]
        self.assertEqual(sum(desk["shape"] == "triangle" for desk in desks), 2)
        self.assertEqual(sum(desk["shape"] == "round" for desk in desks), 3)

    def test_elevator_opens_into_both_rings(self):
        for floor, layout in LAYOUTS.items():
            nodes, rings, links, elevator, entrances = walk_network(floor)
            self.assertEqual(layout["elevator_access"], entrances)
            self.assertEqual(len([edge for edge in links if elevator in edge]), 2)
            walls = [vertices(path) for path in layout["outlines"]]
            for ring, entrance in zip(rings, entrances):
                door = nodes.index(entrance)
                self.assertIn((door, elevator), links)
                self.assertTrue(any(door in edge for edge in ring))
                self.assertTrue(contains(walls[0], *entrance))
                self.assertFalse(any(contains(wall, *entrance) for wall in walls[1:]))

    def test_facilities_show_areas_at_the_expected_floors(self):
        for floor, expected in ((4, {"water", "quiet"}), (5, {"water"})):
            layout = LAYOUTS[floor]
            self.assertEqual({area["kind"] for area in layout["facility_areas"]}, expected)
            self.assertFalse(any(marker["kind"] in expected for marker in layout["markers"]))
            exterior = vertices(layout["outlines"][0])
            for area in layout["facility_areas"]:
                boundary = area["boundary"]
                outline = list(zip(boundary, boundary[1:] + boundary[:1]))
                self.assertTrue(contains(outline, *area["label_at"]))
                self.assertTrue(all(contains(exterior, *point) for point in boundary))
