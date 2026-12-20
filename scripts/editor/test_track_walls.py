"""The game's walls read from a generated corridor table (resources/track_walls.py)."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources import track_walls as tw

REGION = 0x800


def corridor_file(corridors):
    """A track file whose corridor table holds ``corridors``: (sections, kinds, loop) each, sections
    being ((left x, z), (right x, z)) and kinds one per stretch between two sections."""
    vertices, entries = [], []
    for sections, kinds, loop in corridors:
        pairs = []
        for left, right in sections:
            pairs.append((len(vertices), len(vertices) + 1))
            vertices += [left, right]
        entries.append((pairs, kinds, loop))
    table = tw.VERTICES + 0x90 + 0x10 * len(vertices)          # vertices from +0xB0
    data = bytearray(REGION + table + 0x10 * len(entries))
    struct.pack_into("<I", data, tw.REGION, REGION)
    struct.pack_into("<9I", data, REGION, 3, len(entries), 0, 0x30, 8, table, 0, 0, 0xB0)
    for i, (x, z) in enumerate(vertices):
        struct.pack_into("<4f", data, REGION + 0xB0 + 0x10 * i, x, 1.0, z, 0.0)
    for k, (pairs, kinds, loop) in enumerate(entries):
        entry = REGION + table + 0x10 * k
        a = len(data) - entry
        data += b"".join(struct.pack("<2H", *pair) for pair in pairs)
        b = len(data) - entry
        data += b"".join(struct.pack("<2f", 10.0 * i, 5.0) for i in range(len(pairs)))
        c = len(data) - entry
        records = [struct.pack("<HBBBBHH", i, 0xFF, kind, 0xFF, 0xFF, i, i) for i, kind in enumerate(kinds)]
        if not loop:
            records.append(bytes(10))                   # the record that closes a corridor
        data += b"".join(records)
        data += bytes(-len(data) % 16)
        struct.pack_into("<4I", data, entry, a, b, c, (len(pairs) - 1) | (tw.LOOP if loop else 0))
    return bytes(data)


def strip(z0, z1, x0=0.0, x1=100.0, steps=10):
    """Cross sections of a corridor running east from x0 to x1 between z0 (right) and z1 (left)."""
    return [((x0 + (x1 - x0) * i / steps, z1), (x0 + (x1 - x0) * i / steps, z0)) for i in range(steps + 1)]


# A road (kind 0) from x 0 to 100 between z -5 and 5, a verge (kind 4) north of it, a closed band (kind 5)
# south of it, and a side road (kind 1) north of the verge whose middle stretches are closed.
ROAD = (strip(-5, 5), [0] * 10, False)
VERGE = (strip(5, 8), [4] * 10, False)
BAND = (strip(-30, -5), [5] * 10, False)
SIDE = (strip(8, 20), [1, 1, 1, 5, 5, 1, 1, 1, 1, 1], False)


class TrackWallsTests(unittest.TestCase):
    def setUp(self):
        self.data = corridor_file([ROAD, VERGE, BAND, SIDE])
        self.walls = tw.read_walls(self.data)

    def test_the_corridors_and_their_kinds_are_read(self):
        corridors = tw.read_corridors(self.data)
        self.assertEqual([c.index for c in corridors], [0, 1, 2, 3])
        self.assertEqual(corridors[0].sections[0], ((0.0, 5.0), (0.0, -5.0)))
        self.assertEqual(corridors[0].sections[-1], ((100.0, 5.0), (100.0, -5.0)))
        self.assertEqual(corridors[2].kinds, (5,) * 10)
        self.assertEqual(corridors[3].kinds, (1, 1, 1, 5, 5, 1, 1, 1, 1, 1))
        self.assertFalse(corridors[0].loop)

    def test_the_car_may_be_on_roads_and_verges_but_not_in_closed_corridors(self):
        self.assertTrue(self.walls.open_at((50.0, 0.0)))
        self.assertTrue(self.walls.open_at((50.0, 0.0, 6.0)))     # (x, y, z): on the verge
        self.assertFalse(self.walls.open_at((50.0, -10.0)))     # the closed band
        self.assertFalse(self.walls.open_at((35.0, 12.0)))      # the closed stretch of the side road
        self.assertTrue(self.walls.open_at((15.0, 12.0)))
        self.assertFalse(self.walls.open_at((150.0, 0.0)))      # beyond every corridor

    def test_a_car_needs_its_width_inside_the_open_area(self):
        self.assertTrue(self.walls.open_across((50.0, -3.0), (1.0, 0.0)))
        self.assertFalse(self.walls.open_across((50.0, -4.5), (1.0, 0.0)))   # its right side in the band

    def test_the_straight_run_ends_at_the_first_wall(self):
        self.assertAlmostEqual(self.walls.straight_run((10.0, 0.0), (1.0, 0.0)), 90.0, delta=1.0)
        # Heading 45 degrees to the right, the car's right side reaches the band at z -5.
        run = self.walls.straight_run((10.0, 0.0), (1.0, -1.0))
        self.assertAlmostEqual(run, 5.0 * 2 ** 0.5 - tw.CAR_HALF_WIDTH, delta=1.0)

    def test_the_route_runs_the_way_of_the_nearest_stretch_the_game_would_find(self):
        # The road runs east; the closed band beside it is left out even where it is nearer.
        self.assertEqual(self.walls.route_way((50.0, 1.0, 0.0)), (1.0, 0.0))
        self.assertEqual(self.walls.route_way((50.0, 1.0, -20.0)), (1.0, 0.0))
        # A westbound road 10 units above the eastbound one: the car on the upper one takes its way.
        upper = tw.Corridor(4, False, tuple(reversed(strip(-5, 5))), (0,) * 10,
                            tuple((11.0, 11.0) for _ in range(11)))
        walls = tw.Walls(tw.read_corridors(self.data) + [upper])
        self.assertEqual(walls.route_way((50.0, 11.0, 0.0)), (-1.0, 0.0))
        self.assertEqual(walls.route_way((50.0, 1.0, 0.0)), (1.0, 0.0))
        self.assertIsNone(tw.Walls([]).route_way((0.0, 0.0, 0.0)))

    def test_where_two_passes_share_a_street_the_game_s_rounding_picks_the_pass(self):
        # One stretch run east by corridor 0 and west by corridor 1, which lists the same corners in the
        # opposite order (as the two passes of the race along a street of Tropical Drive do).
        def passes(xs):
            corners = [((xs[0], 5.0), (xs[1], -5.0)), ((xs[2], 5.0), (xs[3], -5.0))]
            east = tw.Corridor(0, False, tuple(corners), (0,), ((0.0, 0.0), (0.0, 0.0)))
            west = tw.Corridor(1, False, tuple((r, l) for l, r in reversed(corners)), (0,), ((0.0, 0.0), (0.0, 0.0)))
            return east, west
        east, west = passes([0.0, 0.0, 10.0, 10.0])
        # Whole numbers add up exactly: the two centres are the same, so the first corridor wins everywhere.
        self.assertEqual(tw.Walls([east, west]).route_way((6.0, 0.0, 1.0)), (1.0, 0.0))
        self.assertEqual(tw.Walls([west, east]).route_way((4.0, 0.0, 1.0)), (-1.0, 0.0))
        # Here the westbound pass's centre comes out one rounding step further east, so east of the centres
        # the game takes the westbound pass, which double precision would call a tie.
        xs = [tw.single(x) for x in (765.343, 765.284, 772.569, 773.36)]
        east, west = passes(xs)
        walls = tw.Walls([east, west])
        centre = sum(xs) / 4
        self.assertEqual(walls.route_way((centre - 1.0, 0.0, 0.0)), (1.0, 0.0))
        self.assertEqual(walls.route_way((centre + 1.0, 0.0, 0.0)), (-1.0, 0.0))
        self.assertEqual(set(walls.route_ways((centre + 1.0, 0.0, 0.0))), {(-1.0, 0.0)})
        self.assertEqual(set(walls.route_ways((centre + 0.1, 0.0, 0.0))), {(1.0, 0.0), (-1.0, 0.0)})  # too near
        self.assertEqual(tw.chopped(1.0 + 2 ** -30), 1.0)
        self.assertEqual(tw.chopped(-(1.0 + 2 ** -30)), -1.0)
        self.assertEqual(tw.single(1.0 + 2 ** -24 + 2 ** -30), 1.0 + 2 ** -23)

    def test_a_closed_loop_has_one_record_per_stretch(self):
        ring = [((0.0, 5.0), (0.0, -5.0)), ((50.0, 5.0), (50.0, -5.0)), ((50.0, 25.0), (50.0, 15.0)),
                ((0.0, 5.0), (0.0, -5.0))]
        walls = tw.read_walls(corridor_file([(ring, [0, 0, 0], True)]))
        self.assertTrue(walls.corridors[0].loop)
        self.assertEqual(walls.corridors[0].kinds, (0, 0, 0))
        self.assertTrue(walls.open_at((25.0, 0.0)))

    def test_tables_outside_the_researched_layout_are_refused(self):
        with self.assertRaises(ValueError):
            tw.read_corridors(bytes(0x100))
        data = bytearray(self.data)
        struct.pack_into("<I", data, REGION + tw.ENTRY_COUNT, 0)
        with self.assertRaises(ValueError):
            tw.read_corridors(bytes(data))
        data = bytearray(self.data)
        table = struct.unpack_from("<I", data, REGION + tw.ENTRY_TABLE)[0]
        a = struct.unpack_from("<I", data, REGION + table)[0]
        struct.pack_into("<H", data, REGION + table + a, 999)      # a vertex the table does not have
        with self.assertRaisesRegex(ValueError, "vertex"):
            tw.read_corridors(bytes(data))


if __name__ == "__main__":
    unittest.main()
