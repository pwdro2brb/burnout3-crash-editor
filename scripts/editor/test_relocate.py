"""Moving a level to another junction, and finding junctions, on generated roads."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources import junctions as jn, relocate as rl, start_grid as sg
from resources.traffic_waves import TrafficSource, TrafficWave, WaveLane, WaveSchedule, WaveVehicle, LaneSpeed


def road(index, start, end, steps=60):
    points = [[start[k] + (end[k] - start[k]) * i / steps for k in range(3)] for i in range(steps + 1)]
    length = math.dist(start, end)
    return {"id": index, "center": points, "control_centers": points,
            "control_distances": [length * i / steps for i in range(steps + 1)]}


def crossing(first, x):
    """Four one-way lanes crossing at (x, 0, 0): eastbound, westbound, northbound, southbound."""
    return [road(first, (x - 300, 0, -5), (x + 300, 0, -5)), road(first + 1, (x + 300, 0, 5), (x - 300, 0, 5)),
            road(first + 2, (x + 5, 0, -300), (x + 5, 0, 300)), road(first + 3, (x - 5, 0, 300), (x - 5, 0, -300))]


ROADS = {"paths": crossing(0, 0) + crossing(4, 2000)}


def quad(x0, z0, x1, z1):
    return ((x0, z0), (x1, z0), (x1, z1), (x0, z1))


def replace_section(grid, section):
    from dataclasses import replace
    return replace(grid, section=section)


def car(distance=0.0, time=0.0):
    return WaveVehicle("COMPCAR14", distance=distance, time=time)


class RelocateTests(unittest.TestCase):
    def setUp(self):
        self.junctions = jn.find_junctions(ROADS)
        self.old = min(self.junctions, key=lambda j: math.dist(j["centre"], (0, 0, 0)))
        self.new = min(self.junctions, key=lambda j: math.dist(j["centre"], (2000, 0, 0)))
        sources = tuple(TrafficSource((k,), (0,)) for k in range(8))
        # Eastbound queue 50-80 units before the old junction, westbound one 40 units before it.
        waves = (TrafficWave(0.0, (WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0))),
                                   WaveLane(1, 0, 100.0, 1, (car(260.0), car(time=2.0)))),
                             (LaneSpeed(0, 0, 0.0), LaneSpeed(2, 0, 60.0))),)
        self.schedule = WaveSchedule(waves, sources, {"COMPCAR14": 0})
        # The car starts on the northbound road, 176 units before the old junction.
        self.grid = sg.StartGrid((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (5.0, 0.0, -176.0),
                                 (sg.Pickup(5, 1, (5.0, 1.8, 60.0)),), ())

    def test_the_cameras_get_the_road_the_car_takes(self):
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, approach=4)  # arrive eastbound
        points, start, junction, clearances = plan.rail
        # Along road 4, from 40 units behind the start (176 before the junction) to 150 past the junction.
        self.assertAlmostEqual(start, 40.0, places=6)
        self.assertAlmostEqual(junction, 216.0, places=6)
        self.assertAlmostEqual(points[0][0], 2000 - 216, places=6)
        self.assertAlmostEqual(points[-1][0], 2150, places=6)
        self.assertTrue(all(abs(p[2] + 5) < 1e-9 and abs(p[1]) < 1e-9 for p in points))
        self.assertLessEqual(max(math.dist(a, b) for a, b in zip(points, points[1:])), rl.RAIL_STEP + 1e-9)
        self.assertEqual(clearances, (None,) * len(points))     # the crossing roads lie at the same height

    def test_the_cameras_know_where_a_bridge_passes_over_their_road(self):
        east = road(0, (-300, 0, 0), (300, 0, 0))
        bridge = road(1, (100, 8, -300), (100, 8, 300))         # 8 units over the car's road, 12 wide
        bridge["left"], bridge["right"] = [(94, 8, -300), (94, 8, 300)], [(106, 8, -300), (106, 8, 300)]
        level = road(2, (60, 2, -300), (60, 2, 300))            # 2 units higher: the same level, no bridge
        points, _, _, clearances = rl.camera_rail({"paths": [east, bridge, level]}, east, 100.0, 300.0,
                                                  {"centre": (0.0, 0.0, 0.0), "paths": [0]}, (1.0, 0.0))
        self.assertEqual(len(clearances), len(points))
        under = [(round(p[0]), c) for p, c in zip(points, clearances) if c is not None]
        self.assertEqual(under, [(95, 8.0), (100, 8.0), (105, 8.0)])

    def test_where_the_car_s_road_ends_the_cameras_go_on_along_the_road_that_turns_least(self):
        east = road(0, (-300, 0, 0), (0, 0, 0))                       # the car's road ends at the junction
        roads = {"paths": [east, road(1, (0, 0, -300), (0, 0, 300)), road(2, (0, 0, 0), (212.132, 0, 212.132))]}
        junction = {"centre": (0.0, 0.0, 0.0), "paths": [0, 1, 2]}
        points, start, at, _ = rl.camera_rail(roads, east, 100.0, 300.0, junction, (1.0, 0.0))
        self.assertEqual((start, at), (40.0, 240.0))
        # North-east turns 45 degrees, north or south 90: the rail goes on north-east for 150 units.
        self.assertAlmostEqual(points[-1][0], 150 / math.sqrt(2), places=3)
        self.assertAlmostEqual(points[-1][2], 150 / math.sqrt(2), places=3)
        # A dead end: the rail stops where the road does.
        points, _, _, _ = rl.camera_rail({"paths": [east]}, east, 100.0, 300.0, {"centre": (0.0, 0.0, 0.0), "paths": [0]},
                                      (1.0, 0.0))
        self.assertEqual(points[-1], (0, 0, 0))

    def test_junctions_are_found_and_marked(self):
        self.assertEqual(len(self.junctions), 2)
        self.assertEqual(sorted(self.old["paths"]), [0, 1, 2, 3])
        spots = [("1G0001USC1V1", self.grid.position, (5.0, 1.8, 60.0))]
        marked = jn.mark_used([dict(j) for j in self.junctions], spots)
        used = [j for j in marked if j["used_by"]]
        self.assertEqual(len(used), 1)
        self.assertLess(math.dist(used[0]["centre"], (0, 0, 0)), 10)

    def test_the_level_keeps_its_shape_at_the_new_junction(self):
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, approach=4)  # arrive eastbound
        # The car starts 176 units before the new junction, facing east.
        self.assertAlmostEqual(plan.grid.position[0], 2000 - 176, delta=6)
        self.assertGreater(plan.grid.at[0], 0.99)
        # North became east, so the eastbound queue (to the car's right) is now southbound,
        # still 50-80 units before the junction; the westbound lane is northbound.
        self.assertEqual(plan.lane_map[0][0], 7)
        self.assertEqual(plan.lane_map[1][0], 6)
        lanes = plan.schedule.waves[0].lanes
        south = next(l for l in lanes if plan.schedule.lane_path(l) == 7)
        self.assertEqual([round(v.distance) for v in south.vehicles], [250, 235, 220])
        self.assertEqual(round(south.entry), 100)
        north = next(l for l in lanes if plan.schedule.lane_path(l) == 6)
        self.assertEqual((north.initial, north.vehicles[1].time), (1, 2.0))
        # The lane speeds follow their roads; the pickup keeps its place ahead of the car.
        speeds = {plan.schedule.sources[i.source].paths[i.slot]: i.speed for i in plan.schedule.waves[0].speeds}
        self.assertEqual(speeds[7], 0.0)
        self.assertEqual(speeds[4], 60.0)  # the car's old road -> its new road
        pickup = plan.grid.pickups[0].position
        self.assertAlmostEqual(pickup[0], 2060, delta=6)
        self.assertAlmostEqual(pickup[1], sg.PICKUP_HEIGHT, places=4)
        self.assertEqual(plan.dropped, [])

    def test_the_start_gets_the_streaming_section_of_its_new_place(self):
        sections = {4: [((-400, -400), (400, -400), (400, 400), (-400, 400))],
                    9: [((1600, -400), (2400, -400), (2400, 400), (1600, 400))]}
        moved = rl.relocate(self.schedule, replace_section(self.grid, 4), ROADS, self.old, self.new, approach=4,
                            sections=sections)
        self.assertEqual(moved.grid.section, 9)
        self.assertTrue(any("from 4 to 9" in note for note in moved.notes))
        blind = rl.relocate(self.schedule, replace_section(self.grid, 4), ROADS, self.old, self.new, approach=4)
        self.assertEqual(blind.grid.section, 4)
        self.assertTrue(any("would not load the map" in note for note in blind.notes))

    def test_the_car_drives_in_towards_higher_sections(self):
        # The westbound road into the new junction is the longest, but it comes from section 12, after the
        # junction's section 11: the barrier the game puts behind the start would stand in front of the car.
        roads = {"paths": ROADS["paths"][:5] + [road(5, (2600, 0, 5), (1700, 0, 5))] + ROADS["paths"][6:]}
        junctions = jn.find_junctions(roads)
        old = min(junctions, key=lambda j: math.dist(j["centre"], (0, 0, 0)))
        new = min(junctions, key=lambda j: math.dist(j["centre"], (2000, 0, 0)))
        sections = {0: [quad(-400, -400, 400, 400)],
                    10: [quad(1500, -400, 1900, 400)],                       # west of the new junction
                    11: [quad(1900, -100, 2100, 100)],                       # the new junction
                    12: [quad(2100, -400, 2700, 400), quad(1900, 100, 2100, 400), quad(1900, -400, 2100, -100)]}
        self.assertLess(rl.relocate(self.schedule, self.grid, roads, old, new).grid.at[0], -0.99)  # longest road
        plan = rl.relocate(self.schedule, self.grid, roads, old, new, sections=sections)
        self.assertGreater(plan.grid.at[0], 0.99)  # in from the west, eastbound
        self.assertEqual(plan.grid.section, 10)
        self.assertTrue(any(note.startswith("Not used: P5 ") for note in plan.notes))
        entries = {path: ok for path, _length, ok in rl.entry_roads(self.grid, roads, old, new, sections)}
        self.assertEqual(entries, {4: True, 5: False, 6: False, 7: False})
        with self.assertRaisesRegex(ValueError, "red barrier"):
            rl.relocate(self.schedule, self.grid, roads, old, new, approach=5, sections=sections)
        sections[12].append(sections.pop(10)[0])  # now every road comes in from after the junction's section
        with self.assertRaisesRegex(ValueError, "red barrier"):
            rl.relocate(self.schedule, self.grid, roads, old, new, sections=sections)

    def test_vehicles_past_the_end_of_a_short_road_are_left_out(self):
        short = {"paths": ROADS["paths"][:4] + [road(4, (1700, 0, -5), (2300, 0, -5)),
                                               road(5, (2300, 0, 5), (1700, 0, 5)),
                                               road(6, (2005, 0, -300), (2005, 0, 300)),
                                               road(7, (1995, 0, 30), (1995, 0, -300))]}  # starts 30 north
        junctions = jn.find_junctions(short)
        new = min(junctions, key=lambda j: math.dist(j["centre"], (2000, 0, 0)))
        plan = rl.relocate(self.schedule, self.grid, short, self.old, new, approach=4)
        # The queue would stand 20-50 units before a road that starts 30 units before the junction.
        self.assertNotIn(7, [plan.schedule.lane_path(l) for l in plan.schedule.waves[0].lanes])
        self.assertTrue(any("3 vehicles" in note and "left out" in note for note in plan.notes))

    def test_no_road_leading_in_far_enough(self):
        with self.assertRaisesRegex(ValueError, "far enough"):
            far = sg.place_start(self.grid, (5.0, 0.0, -298.0), (0.0, 0.0, 1.0))
            rl.relocate(self.schedule, far, ROADS, self.old, self.new)


if __name__ == "__main__":
    unittest.main()
