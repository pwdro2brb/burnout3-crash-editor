"""Where the second player's car starts when a level's start moves (resources/second_start.py), on generated roads."""
from dataclasses import replace
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources import second_start, start_grid as sg, track_walls as tw
from resources.traffic_waves import LaneSpeed, TrafficSource, TrafficWave, WaveLane, WaveSchedule, WaveVehicle
from test_relocate import east, road


def lane(index, z, way=1, height=0.0):
    """A lane along x from 0 to 600 at ``z``, running east (``way`` 1) or west."""
    ends = [(0, height, z), (600, height, z)]
    return road(index, *ends[::way])


def roads(*lanes):
    return {"paths": list(lanes)}


def cars(*distances):
    return tuple(WaveVehicle("COMPCAR14", distance=d) for d in distances)


def traffic(road_id, distances, speed, start=0.0, lanes=6):
    """One wave from ``start`` with vehicles placed at ``distances`` of one road, driving at ``speed``."""
    wave = TrafficWave(start, (WaveLane(road_id, 0, 0.0, len(distances), cars(*distances)),),
                       (LaneSpeed(road_id, 0, speed),))
    first = () if start <= 0.0 else (TrafficWave(0.0, ()),)
    return WaveSchedule((*first, wave), tuple(TrafficSource((k,), (0,)) for k in range(lanes)), {"COMPCAR14": 0})


GRID = sg.StartGrid((0.0, 0.0, -1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0), (300.0, 0.0, 0.0))   # on z 0, facing +x
OWN, BESIDE, AGAINST, FARTHER = lane(0, 0), lane(1, 6), lane(2, -6, way=-1), lane(3, 12)
# The open area from one end of the lanes to the other, around the car's own lane only.
NARROW = tw.Walls([east(0, 0, 600, -3, 3)])


class SecondStartTests(unittest.TestCase):
    def place(self, network, schedule=None, walls=None, grid=GRID):
        place = second_start.find(grid, network, schedule, walls)
        self.assertGreater(place.car.at[0], 0.99)                           # it always faces the first car's way
        return place, tuple(round(v, 3) for v in place.car.position)

    def test_the_nearest_lane_beside_the_car_is_used(self):
        place, at = self.place(roads(OWN, BESIDE, AGAINST, FARTHER))
        self.assertEqual((place.road, place.way, at, place.problems), (1, 1, (300.0, 0.0, 6.0), ()))
        self.assertEqual(place.text, "In Team Crush and Double Impact the second car starts 6 units beside the first, "
                                     "on road P1.")
        # A lane that runs the other way does too, as in 44 of the original levels: the car faces the first one's way.
        place, at = self.place(roads(OWN, AGAINST, FARTHER))
        self.assertEqual((place.road, place.way, at), (2, -1, (300.0, 0.0, -6.0)))
        self.assertIn("on road P2, which runs the other way.", place.text)

    def test_the_side_of_the_level_s_own_second_car_goes_first(self):
        network = roads(OWN, BESIDE, lane(4, -6))
        for side in (6.0, -6.0):
            grid = sg.place_second(GRID, (300.0, 0.0, side * 2), GRID.at)
            self.assertEqual(self.place(network, grid=grid)[1], (300.0, 0.0, side))

    def test_lanes_at_another_height_or_across_the_road_are_not_beside_the_car(self):
        bridge, across, far = lane(1, 6, height=5.0), road(2, (306, 0, -300), (306, 0, 300)), lane(3, 40)
        place, at = self.place(roads(OWN, bridge, across, far))
        self.assertEqual((place.road, at), (None, (300.0, 0.0, 5.0)))       # beside the car, on no lane
        self.assertIn("starts 5 units beside the first.", place.text)

    def test_the_traffic_leaves_the_place_free(self):
        network = roads(OWN, BESIDE, AGAINST)
        # (speed 60 is about 27 units per second)
        for what, schedule, expected in (
                ("a vehicle stands there", traffic(1, (309.0,), 0.0), 2),
                ("one stands right ahead, on its lane", traffic(1, (326.0,), 0.0), 2),
                ("one stands farther ahead", traffic(1, (330.0,), 0.0), 1),
                ("one stands right ahead on another lane", traffic(3, (326.0,), 0.0), 1),
                ("one stands behind it", traffic(1, (280.0,), 0.0), 1),
                ("one drives through 5 seconds after the start", traffic(1, (166.0,), 60.0), 2),
                ("one drives through after 11 seconds", traffic(1, (2.0,), 60.0), 1),
                ("one behind never moves", traffic(1, (200.0,), 0.0), 1),
                ("one is already past it", traffic(1, (330.0,), 60.0), 1),
                ("one sets off right ahead of it", traffic(1, (320.0,), 60.0), 2),
                ("one comes with a wave that loads later", traffic(1, (166.0,), 60.0, start=8.0), 1),
                ("it stands there when a later wave loads", traffic(1, (300.0,), 0.0, start=5.0), 2)):
            with self.subTest(what):
                place, _at = self.place(network, schedule)
                self.assertEqual((place.road, place.problems), (expected, ()))

    def test_the_second_car_stays_inside_the_roads_the_game_leaves_open(self):
        network = roads(OWN, BESIDE, AGAINST)
        both = tw.Walls([east(0, 0, 600, -9, 3)])                           # the lane on z 6 is closed
        self.assertEqual(self.place(network, walls=both)[0].road, 2)
        verge = tw.Walls([east(0, 0, 600, -3, 3), east(1, 0, 600, 3, 7)])   # (on z 6 a car needs up to 7.25)
        place, at = self.place(roads(OWN, AGAINST), walls=verge)
        self.assertEqual((place.road, at), (None, (300.0, 0.0, 5.0)))
        place, at = self.place(network, walls=NARROW)                       # no room beside: ahead on the same road
        self.assertEqual((place.road, place.ahead, at, place.problems), (0, True, (308.0, 0.0, 0.0), ()))
        self.assertIn("starts 8 units ahead of the first, on the same road.", place.text)

    def test_a_wall_between_the_cars_or_a_short_run_ahead_is_a_last_choice(self):
        walls = tw.Walls([east(0, 0, 600, -3, 14), east(1, 0, 600, -9, -4)])    # a closed strip from z -4 to -3
        network = roads(OWN, AGAINST, FARTHER)
        self.assertEqual(self.place(network, walls=walls)[0].road, 3)       # 12 units away, with nothing between
        self.assertEqual(self.place(roads(OWN, AGAINST), walls=walls)[0].road, 2)
        short = tw.Walls([east(0, 0, 600, -9, 3), east(1, 0, 320, 3, 9)])   # the lane on z 6 ends 20 units ahead
        self.assertEqual(self.place(roads(OWN, BESIDE, AGAINST), walls=short)[0].road, 2)

    def test_with_no_good_place_the_plan_says_what_is_wrong(self):
        place, _at = self.place(roads(OWN), traffic(0, (305.0, 310.0, 316.0), 0.0), NARROW)
        self.assertEqual(place.problems, (second_start.STANDING,))          # the least bad: on the road, near a vehicle
        self.assertIn("Warning: no good place for it was found there: it would start against a vehicle", place.text)
        closed = tw.Walls([east(0, 0, 600, -9, 9, kind=tw.CLOSED_KIND)])
        self.assertEqual(self.place(roads(OWN, BESIDE), walls=closed)[0].problems, (second_start.OUTSIDE,))
        self.assertIsNone(second_start.find(GRID, None))
        self.assertIsNone(second_start.find(GRID, {"paths": []}))

    def test_a_place_chosen_by_hand_is_checked_too(self):
        network = roads(OWN, BESIDE, AGAINST)
        at = lambda *point: sg.place_second(GRID, point, GRID.at)  # noqa: E731
        check = second_start.check
        self.assertEqual(check(at(300, 0, 6), network, traffic(1, (2.0,), 60.0), tw.Walls([east(0, 0, 600, -9, 9)])), ())
        self.assertEqual(check(at(300, 0, 6), network, walls=NARROW), (second_start.OUTSIDE,))
        self.assertEqual(check(at(300, 0, 6), network, traffic(1, (166.0,), 60.0)),
                         (second_start.TRAFFIC.format(5),))
        self.assertEqual(check(at(400, 0, 0), network), (second_start.FAR.format(100),))
        ends = tw.Walls([east(0, 0, 320, -9, 9)])
        self.assertEqual(check(at(300, 0, 6), network, walls=ends), (second_start.WALL.format(20),))
        # The route runs the other way: the red barrier would stand in front of the car.
        back = tw.Walls([replace(c, sections=tuple(reversed(c.sections))) for c in [east(0, 0, 600, -9, 9)]])
        self.assertEqual(check(at(300, 0, 6), network, walls=back), (second_start.ROUTE,))
        self.assertEqual(check(GRID, network), ())                          # a grid that does not know its second car
        self.assertEqual(check(at(300, 0, 6), None), ())

    def test_when_the_traffic_meets_a_place(self):
        paths = {0: OWN, 1: BESIDE}
        meets = lambda schedule, *point: second_start.meets(schedule, paths, point)  # noqa: E731
        self.assertAlmostEqual(meets(traffic(1, (166.0,), 60.0), 300, 0, 6), 134 / (60 * 1.609344 / 3.6), places=6)
        self.assertIsNone(meets(traffic(1, (166.0,), 60.0), 300, 0, 0))     # on the other lane
        self.assertIsNone(meets(traffic(1, (166.0,), 60.0), 300, 8, 6))     # under the place
        self.assertEqual(meets(traffic(1, (301.0,), 0.0), 300, 0, 6), 0.0)
        # A vehicle that drives in later: from the lane's entry, at its time after the wave loads.
        late = TrafficWave(4.0, (WaveLane(1, 0, 166.0, 0, (WaveVehicle("COMPCAR14", time=2.0),)),))
        schedule = traffic(1, (500.0,), 60.0)
        schedule = replace(schedule, waves=(*schedule.waves, late))         # (it keeps the first wave's speed)
        self.assertAlmostEqual(meets(schedule, 300, 0, 6), 6.0 + 134 / (60 * 1.609344 / 3.6), places=6)


if __name__ == "__main__":
    unittest.main()
