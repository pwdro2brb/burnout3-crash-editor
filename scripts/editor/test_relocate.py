"""Moving a level to another junction, and finding junctions, on generated roads."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources import junctions as jn, relocate as rl, start_grid as sg, track_walls as tw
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


def replace_wave(wave, **changes):
    from dataclasses import replace
    return replace(wave, **changes)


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
                    12: [quad(2100, -400, 2700, 400), quad(1900, 100, 2100, 400), quad(1900, -400, 2100, -100)],
                    13: [quad(-400, 400, 400, 800)]}                          # next to section 0: a loop
        self.assertLess(rl.relocate(self.schedule, self.grid, roads, old, new).grid.at[0], -0.99)  # longest road
        plan = rl.relocate(self.schedule, self.grid, roads, old, new, sections=sections)
        self.assertGreater(plan.grid.at[0], 0.99)  # in from the west, eastbound
        self.assertEqual(plan.grid.section, 10)
        self.assertTrue(any(note.startswith("Not used: P5 ") for note in plan.notes))
        entries = {path: ok for path, _length, ok, _clear in rl.entry_roads(self.grid, roads, old, new, sections)}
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

    def test_no_vehicle_stands_on_the_car_s_start_when_the_event_begins(self):
        # A vehicle on the car's own road where the car starts (176 units before the junction), and one
        # near the junction; a wave released later finds the car gone, so it keeps both.
        lane = WaveLane(2, 0, 0.0, 2, (car(124.0), car(280.0)))
        schedule = WaveSchedule((TrafficWave(0.0, (lane,)), TrafficWave(3.0, (lane,))), self.schedule.sources,
                                {"COMPCAR14": 0})
        plan = rl.relocate(schedule, self.grid, ROADS, self.old, self.new, approach=4)
        first, later = (wave.lanes[0] for wave in plan.schedule.waves)
        self.assertEqual([round(v.distance) for v in first.vehicles], [280])
        self.assertEqual(first.initial, 1)
        self.assertEqual([round(v.distance) for v in later.vehicles], [124, 280])
        self.assertIn("1 vehicle would stand within 12 units of the car's start and was left out.", plan.notes)

    def test_a_full_block_keeps_each_wave_s_list_of_lane_speeds(self):
        # As in the game, the wave lists a speed for every road of the track; the block has no room for
        # a new list, so the list keeps its roads and the roads the lanes moved to take their speeds.
        listed = tuple(LaneSpeed(k, 0, 10.0 * k) for k in range(8))
        wave = replace_wave(self.schedule.waves[0], speeds=listed)
        schedule = WaveSchedule((wave,), self.schedule.sources, {"COMPCAR14": 0})
        keys = [(item.source, item.slot) for item in listed]

        def fits(candidate):
            return all([(i.source, i.slot) for i in w.speeds] == keys for w in candidate.waves)

        roomy = rl.relocate(schedule, self.grid, ROADS, self.old, self.new, approach=4)
        self.assertFalse(fits(roomy.schedule))   # moved roads first: a new list
        plan = rl.relocate(schedule, self.grid, ROADS, self.old, self.new, approach=4, fits=fits)
        self.assertTrue(fits(plan.schedule))
        speeds = {item.source: item.speed for item in plan.schedule.waves[0].speeds}
        moved_to = {new: old for old, (new, _offset) in plan.lane_map.items()}
        for road in range(8):
            self.assertEqual(speeds[road], 10.0 * moved_to.get(road, road))
        self.assertEqual((speeds[7], speeds[4]), (0.0, 20.0))   # the queue's road and the car's road
        self.assertEqual(plan.schedule.waves[0].lanes, roomy.schedule.waves[0].lanes)   # every lane is kept
        self.assertIn("The event block has no room for new lists of lane speeds, so each wave keeps its list: the "
                      "roads the lanes moved to take their speeds, the other roads keep theirs.", plan.notes)

    def test_no_road_leading_in_far_enough(self):
        with self.assertRaisesRegex(ValueError, "far enough"):
            far = sg.place_start(self.grid, (5.0, 0.0, -298.0), (0.0, 0.0, 1.0))
            rl.relocate(self.schedule, far, ROADS, self.old, self.new)


# A highway far from the junctions: eastbound road 8 and westbound road 9, 10 units apart, no junction.
HIGHWAY = {"paths": ROADS["paths"] + [road(8, (0, 0, 995), (3000, 0, 995)), road(9, (3000, 0, 1005), (0, 0, 1005))]}


def corridor(index, sections, kind=0):
    """A corridor of the game (resources/track_walls.py) of one kind through ``sections`` ((left x, z), (right x, z))."""
    return tw.Corridor(index, False, tuple(sections), (kind,) * (len(sections) - 1))


def east(index, x0, x1, z0, z1, kind=0, steps=20):
    """A corridor running east from x0 to x1 between z0 and z1."""
    return corridor(index, [((x0 + (x1 - x0) * i / steps, z1), (x0 + (x1 - x0) * i / steps, z0))
                            for i in range(steps + 1)], kind)


def north(index, z0, z1, x0, x1, kind=0, steps=20):
    """A corridor running north from z0 to z1 between x0 and x1."""
    return corridor(index, [((x0, z0 + (z1 - z0) * i / steps), (x1, z0 + (z1 - z0) * i / steps))
                            for i in range(steps + 1)], kind)


def bend(index, corner, length=300.0):
    """A road running east from x 0 to ``corner``, then north."""
    points = [(x, 0.0, 0.0) for x in range(0, int(corner))] + [(corner, 0.0, z) for z in range(0, int(length))]
    distances = [0.0]
    for a, b in zip(points, points[1:]):
        distances.append(distances[-1] + math.dist(a, b))
    return {"id": index, "center": points, "control_centers": points, "control_distances": distances}


class WallTests(unittest.TestCase):
    """Roads closed by the game's walls (resources/track_walls.py) are not used for the car's start."""

    def setUp(self):
        junctions = jn.find_junctions(ROADS)
        self.old = min(junctions, key=lambda j: math.dist(j["centre"], (0, 0, 0)))
        self.new = min(junctions, key=lambda j: math.dist(j["centre"], (2000, 0, 0)))
        sources = tuple(TrafficSource((k,), (0,)) for k in range(8))
        self.schedule = WaveSchedule((TrafficWave(0.0, (WaveLane(0, 0, 100.0, 1, (car(250.0),)),)),), sources,
                                     {"COMPCAR14": 0})
        self.grid = sg.StartGrid((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (5.0, 0.0, -176.0),
                                 (sg.Pickup(5, 1, (5.0, 1.8, 60.0)),), ())

    def test_roads_the_game_closes_with_walls_are_not_used(self):
        # Only the east-west road through the new junction is open (its route runs east); the game closes
        # the north-south one.
        walls = tw.Walls([east(0, 1650, 2350, -12, 12)])
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, walls=walls)
        self.assertGreater(plan.grid.at[0], 0.99)       # in eastbound on the east-west road
        self.assertTrue(any(note.startswith("The drive stays inside the roads the game leaves open; the car has ")
                            for note in plan.notes))
        entries = rl.entry_roads(self.grid, ROADS, self.old, self.new, walls=walls)
        self.assertEqual({path: clear for path, _length, _reaches, clear in entries},
                         {4: True, 5: True, 6: False, 7: False})
        # With an open northbound corridor south of the junction, crossed by a closed band, the northbound
        # road runs the route's way but meets the band.
        walls = tw.Walls([east(0, 1650, 2350, -12, 12), north(1, -400, -80, 1988, 2012),
                          north(2, -80, -60, 1988, 2012, kind=tw.CLOSED_KIND), north(3, -60, -12, 1988, 2012)])
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, walls=walls)
        self.assertGreater(plan.grid.at[0], 0.99)
        self.assertIn("Not used: P6 (a wall of the game on the way or right ahead of the start).", plan.notes)
        # A closed band across the eastbound lane on the way to the junction closes that road too.
        walls = tw.Walls([east(0, 1650, 1880, -12, 12), east(1, 1880, 1900, -12, 0, kind=tw.CLOSED_KIND),
                          east(2, 1880, 1900, 0, 12), east(3, 1900, 2350, -12, 12)])
        entries = rl.entry_roads(self.grid, ROADS, self.old, self.new, walls=walls)
        self.assertEqual({path: clear for path, _length, _reaches, clear in entries},
                         {4: False, 5: True, 6: False, 7: False})

    def test_the_car_comes_in_the_way_the_race_route_runs(self):
        # The route runs west along the east-west road: coming in eastbound the car would face the red
        # barrier the game puts behind it as the route runs, so it comes in westbound.
        walls = tw.Walls([corridor(0, list(reversed(east(0, 1650, 2350, -12, 12).sections)))])
        self.assertEqual(walls.route_way((1800.0, 0.0, -5.0)), (-1.0, 0.0))
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, walls=walls)
        self.assertLess(plan.grid.at[0], -0.99)
        entries = rl.entry_roads(self.grid, ROADS, self.old, self.new, walls=walls)
        self.assertEqual({path: reaches for path, _length, reaches, _clear in entries},
                         {4: False, 5: True, 6: False, 7: False})
        with self.assertRaisesRegex(ValueError, "race route runs the other way"):
            rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, approach=4, walls=walls)

    def test_where_the_route_takes_a_street_both_ways_the_pass_the_game_finds_decides(self):
        # The east-west road is covered by an eastbound pass and a westbound one sharing its corners; with
        # whole-number corners the distances tie and the game keeps the pass it finds first.
        eastbound = east(0, 1650, 2350, -12, 12)
        westbound = corridor(1, [(r, l) for l, r in reversed(eastbound.sections)])
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, walls=tw.Walls([eastbound, westbound]))
        self.assertGreater(plan.grid.at[0], 0.99)
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, walls=tw.Walls([westbound, eastbound]))
        self.assertLess(plan.grid.at[0], -0.99)

    def test_a_level_keeps_away_from_the_end_of_a_track_that_does_not_loop(self):
        # Sections 100 units long in a line along x; the new junction (x 2000) is in section 30.
        def line(count):
            return {n: [quad(100 * n - 1000, -400, 100 * n - 900, 400)] for n in range(count)}
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, approach=4, sections=line(60))
        self.assertEqual(plan.grid.section, 28)
        with self.assertRaisesRegex(ValueError, "end of a track that does not loop"):
            rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, approach=4, sections=line(33))

    def test_without_the_walls_the_plan_says_they_were_not_checked(self):
        plan = rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new)
        self.assertIn("Warning: the game's walls (the glowing barriers that close roads) were not checked.", plan.notes)

    def test_a_place_every_road_into_which_meets_a_wall_is_refused(self):
        walls = tw.Walls([east(0, 1950, 2050, -12, 12)])     # only the junction itself is open
        with self.assertRaisesRegex(ValueError, "glowing barriers"):
            rl.relocate(self.schedule, self.grid, ROADS, self.old, self.new, walls=walls)

    def test_the_car_needs_room_straight_ahead_of_its_start(self):
        # The road turns north 35 units after the car's start: the drive stays on the open road, but
        # driving straight on the car would meet the wall beyond the bend after about 41 units.
        for corner, clear in ((45.0, False), (70.0, True)):
            walls = tw.Walls([east(0, -10, corner + 6, -6, 6), north(1, -6, 300, corner - 6, corner + 6)])
            path = bend(20, corner)
            cross = corner + 200.0                     # the junction lies 200 units up the northern leg
            ok, run = rl._clear(walls, (path, cross, None), cross - 10.0)
            self.assertEqual(ok, clear)
            self.assertAlmostEqual(run, corner - 4.0, delta=1.0)


def schedule_with(*waves, roads=12):
    return WaveSchedule(tuple(waves), tuple(TrafficSource((k,), (0,)) for k in range(roads)), {"COMPCAR14": 0})


class RoadSpotTests(unittest.TestCase):
    """A level moved to a spot of a road instead of a junction, and its lanes recreated there."""

    def setUp(self):
        self.old = min(jn.find_junctions(ROADS), key=lambda j: math.dist(j["centre"], (0, 0, 0)))
        self.grid = sg.StartGrid((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (5.0, 0.0, -176.0),
                                 (sg.Pickup(5, 1, (5.0, 1.8, 60.0)),), ())

    def test_a_spot_takes_the_road_point_nearest_the_click_and_the_roads_through_it(self):
        spot = rl.road_spot(HIGHWAY, (1500.0, 3.0, 990.0))
        self.assertEqual(spot["road"], 8)
        self.assertEqual(spot["paths"], [8, 9])   # the other way's lane, 10 units away, takes part too
        for got, expected in zip(spot["centre"], (1500.0, 0.0, 995.0)):
            self.assertAlmostEqual(got, expected, places=3)
        self.assertTrue(spot["spot"])
        with self.assertRaisesRegex(ValueError, "no road there"):
            rl.road_spot({"paths": []}, (0.0, 0.0, 0.0))

    def test_a_level_moves_to_a_spot_and_a_crossing_queue_is_recreated_on_the_other_way(self):
        # The eastbound queue crossed in front of the car; on the highway no road crosses, so the queue
        # comes in on the westbound lane, 50-80 units before the spot, never on the car's own road.
        waves = (TrafficWave(0.0, (WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0))),)),)
        spot = rl.road_spot(HIGHWAY, (1500.0, 0.0, 995.0))
        plan = rl.relocate(schedule_with(*waves), self.grid, HIGHWAY, self.old, spot, approach=8)
        self.assertAlmostEqual(plan.grid.position[0], 1500 - 176, delta=1)
        self.assertGreater(plan.grid.at[0], 0.99)
        self.assertEqual(plan.lane_map[0][0], 9)
        lane = plan.schedule.waves[0].lanes[0]
        self.assertEqual(plan.schedule.lane_path(lane), 9)
        self.assertEqual([round(v.distance) for v in lane.vehicles], [1450, 1435, 1420])
        self.assertEqual(round(lane.entry), 1300)
        self.assertIn("Lanes recreated on another road, since no road there plays their part: P0 -> P9.",
                      plan.notes)
        self.assertEqual(plan.dropped, [])
        before = rl.relocate(schedule_with(*waves), self.grid, HIGHWAY, self.old, spot, approach=8)
        self.assertEqual(before.lane_map, plan.lane_map)   # the same every time

    def test_two_lanes_share_a_road_only_when_no_wave_lists_both(self):
        spot = rl.road_spot(HIGHWAY, (1500.0, 0.0, 995.0))
        east, west = (WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0))),
                      WaveLane(1, 0, 100.0, 1, (car(260.0), car(time=2.0))))
        apart = schedule_with(TrafficWave(0.0, (east,)), TrafficWave(5.0, (west,)))
        plan = rl.relocate(apart, self.grid, HIGHWAY, self.old, spot, approach=8)
        self.assertEqual((plan.lane_map[0][0], plan.lane_map[1][0]), (9, 9))
        self.assertEqual([plan.schedule.lane_path(w.lanes[0]) for w in plan.schedule.waves], [9, 9])
        together = schedule_with(TrafficWave(0.0, (east, west)))
        plan = rl.relocate(together, self.grid, HIGHWAY, self.old, spot, approach=8)
        self.assertEqual([plan.schedule.lane_path(lane) for lane in plan.schedule.waves[0].lanes], [9])
        self.assertEqual(plan.dropped, [1])   # no westbound road where its queue would stand
        self.assertIn("Roads whose lanes no road there can take (their lanes were left out): P1.", plan.notes)

    def test_a_queue_standing_still_and_traffic_driving_through_never_share_a_road(self):
        # A road has one speed at a time: on road 9 the standing queue's 0 would hold the second
        # wave's westbound traffic too, so that traffic is left out instead of standing there.
        spot = rl.road_spot(HIGHWAY, (1500.0, 0.0, 995.0))
        east, west = (WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0))),
                      WaveLane(1, 0, 100.0, 1, (car(260.0), car(time=2.0))))

        def moved(stopped_speed):
            speeds = (LaneSpeed(0, 0, stopped_speed), LaneSpeed(1, 0, 30.0))
            schedule = schedule_with(TrafficWave(0.0, (east,), speeds), TrafficWave(5.0, (west,)))
            return rl.relocate(schedule, self.grid, HIGHWAY, self.old, spot, approach=8)

        plan = moved(0.0)
        self.assertEqual(plan.lane_map[0][0], 9)
        self.assertEqual(plan.dropped, [1])
        self.assertEqual([len(wave.lanes) for wave in plan.schedule.waves], [1, 0])
        self.assertEqual(plan.schedule.waves[0].speeds[0], LaneSpeed(9, 0, 0.0))
        together = moved(30.0)   # the same speed: both take road 9
        self.assertEqual((together.lane_map[0][0], together.lane_map[1][0]), (9, 9))
        self.assertEqual(together.dropped, [])

    def test_a_lane_keeps_the_speed_of_its_own_source_not_of_another_one_on_its_road(self):
        # Source 12 runs along road 0 too, at 30, and comes first in the list; the queue stands on
        # source 0's lane of that road at 0, and keeps standing on road 9.
        spot = rl.road_spot(HIGHWAY, (1500.0, 0.0, 995.0))
        queue = WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0)))
        base = schedule_with(roads=12)
        schedule = WaveSchedule((TrafficWave(0.0, (queue,), (LaneSpeed(12, 0, 30.0), LaneSpeed(0, 0, 0.0))),),
                                base.sources + (TrafficSource((0,), (0,)),), base.models)
        plan = rl.relocate(schedule, self.grid, HIGHWAY, self.old, spot, approach=8)
        self.assertEqual(plan.schedule.lane_path(plan.schedule.waves[0].lanes[0]), 9)
        self.assertEqual(plan.schedule.waves[0].speeds[0], LaneSpeed(9, 0, 0.0))
        self.assertIn(LaneSpeed(12, 0, 30.0), plan.schedule.waves[0].speeds)   # the other source keeps its own

    def test_recreated_lanes_the_event_block_has_no_room_for_are_left_out(self):
        # The car's own lane (north, 20 units before the junction) keeps its part on the highway; the
        # crossing queue would be recreated on the westbound lane, but the block takes no lane there.
        own = WaveLane(2, 0, 0.0, 1, (car(280.0),))
        crossing_queue = WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0)))
        schedule = schedule_with(TrafficWave(0.0, (own, crossing_queue)))
        spot = rl.road_spot(HIGHWAY, (1500.0, 0.0, 995.0))

        def fits(candidate):
            return all(candidate.lane_path(lane) != 9 for wave in candidate.waves for lane in wave.lanes)

        plan = rl.relocate(schedule, self.grid, HIGHWAY, self.old, spot, approach=8, fits=fits)
        self.assertEqual([plan.schedule.lane_path(lane) for lane in plan.schedule.waves[0].lanes], [8])
        self.assertEqual(plan.dropped, [0])
        self.assertIn("The event block has no room for these recreated lanes, so they were left out: P0 -> P9.",
                      plan.notes)
        self.assertFalse(any(note.startswith("Lanes recreated") for note in plan.notes))
        roomy = rl.relocate(schedule, self.grid, HIGHWAY, self.old, spot, approach=8, fits=lambda _s: True)
        self.assertEqual(sorted(roomy.schedule.lane_path(lane) for lane in roomy.schedule.waves[0].lanes), [8, 9])

    def test_a_lane_away_from_the_junction_goes_where_the_move_takes_it(self):
        # Road 10 runs east 100 units south of the old junction; road 11 does the same at the new one.
        roads = {"paths": ROADS["paths"] + [road(10, (-300, 0, -100), (300, 0, -100)),
                                            road(11, (1700, 0, -100), (2300, 0, -100))]}
        junctions = jn.find_junctions(roads)
        old = min(junctions, key=lambda j: math.dist(j["centre"], (0, 0, 0)))
        new = min(junctions, key=lambda j: math.dist(j["centre"], (2000, 0, 0)))
        waves = (TrafficWave(0.0, (WaveLane(10, 0, 20.0, 2, (car(300.0), car(280.0), car(time=3.0))),)),)
        plan = rl.relocate(schedule_with(*waves), self.grid, roads, old, new, approach=6)   # northbound again
        self.assertEqual(plan.lane_map[10][0], 11)
        lane = plan.schedule.waves[0].lanes[0]
        self.assertEqual([round(v.distance) for v in lane.vehicles[:2]], [300, 280])
        self.assertEqual((lane.initial, lane.vehicles[2].time, round(lane.entry)), (2, 3.0, 20))
        self.assertIn("P10 -> P11", plan.notes[-1])
        # Without a road running east there, the lane is left out (the westbound P5 does not take it).
        lonely = {"paths": [p for p in roads["paths"] if p["id"] != 11]}
        plan = rl.relocate(schedule_with(*waves), self.grid, lonely, old, new, approach=6)
        self.assertEqual(plan.dropped, [10])


if __name__ == "__main__":
    unittest.main()
