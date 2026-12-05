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
