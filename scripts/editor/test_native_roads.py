"""Read-only native traffic geometry tests using generated track files."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources.native_roads import height_over_road, nearest_on_line, read_roads, road_near


def make_track(start=2048, controls=3):
    section = bytearray(2048)
    struct.pack_into('<3I', section, 0, 12, 0x100, 1)
    struct.pack_into('<5I', section, 12, 0x20, 0x80, 0x90, 0, controls)
    for i in range(controls):
        struct.pack_into('<2H', section, 0x20 + 4 * i, i * 2, i * 2 + 1)
        for side, x in enumerate((-5, 5)):
            struct.pack_into('<3f', section, 0x100 + 16 * (i * 2 + side), x, 1, i * 60)
    header = bytearray(start)
    header[:8] = bytes.fromhex('0900000078013200')
    struct.pack_into('<2I', header, 0x270, start, start + len(section))
    return header + section


def straight(start, end, *, steps=20, drawn=None):
    """A straight road from ``start`` to ``end``; its drawn line has only the points ``drawn``."""
    points = [[a + (b - a) * k / steps for a, b in zip(start, end)] for k in range(steps + 1)]
    length = sum((b - a) ** 2 for a, b in zip(start, end)) ** 0.5
    return {'center': points if drawn is None else [points[k] for k in drawn], 'control_centers': points,
            'control_distances': [length * k / steps for k in range(steps + 1)]}


class RoadUnderTests(unittest.TestCase):
    """The road under a point of the map, and how high an item is over it."""

    def setUp(self):
        # Two lanes of one street going north, and a bridge 9 units over them going east.
        self.lanes = [straight((0, 5, -100), (0, 5, 100)), straight((4, 5.2, 100), (4, 5.2, -100))]
        self.roads = [*self.lanes, straight((-100, 14, 0), (100, 14, 0))]

    def test_the_nearest_road_with_its_point_and_direction(self):
        gap, point, direction = road_near(self.roads, 5.0, 60.0, lambda height: abs(height - 5.0))
        self.assertAlmostEqual(gap, 1.0)
        self.assertEqual([round(v, 3) for v in point], [4.0, 5.2, 60.0])
        self.assertLess(direction[2], 0.0)
        self.assertIsNone(road_near([], 5.0, 60.0, abs))

    def test_where_roads_cross_the_height_decides_and_then_the_nearest_lane(self):
        for height, expected in ((5.0, 5.0), (14.0, 14.0)):
            _gap, point, _direction = road_near(self.roads, 1.0, 1.0, lambda h: abs(h - height))
            self.assertAlmostEqual(point[1], expected)
        # On the street: the nearer lane, not the one a little nearer in height.
        self.assertAlmostEqual(road_near(self.roads, 1.0, 1.0, lambda h: abs(h - 5.2))[1][1], 5.0)

    def test_the_height_comes_from_the_road_and_not_from_its_drawn_line(self):
        hill = straight((0, 0, 0), (0, 0, 200))
        for k, point in enumerate(hill['control_centers']):
            point[1] = 10.0 if k == 10 else 0.0
        hill['center'] = [hill['control_centers'][k] for k in (0, 20)]
        self.assertAlmostEqual(road_near([hill], 3.0, 100.0, abs)[1][1], 10.0)
        flat = {'center': [[0, 0, 0], [0, 8, 200]]}                      # (a road with only its drawn line)
        self.assertAlmostEqual(road_near([flat], 3.0, 100.0, abs)[1][1], 4.0)

    def test_an_item_is_over_the_road_below_it(self):
        self.assertAlmostEqual(height_over_road(self.roads, (0.0, 6.8, 0.0)), 1.8)     # under the bridge
        self.assertAlmostEqual(height_over_road(self.roads, (0.0, 15.8, 0.0)), 1.8)    # on it
        self.assertAlmostEqual(height_over_road(self.roads, (0.0, 13.5, 0.0)), -0.5)   # sunk in it a little
        self.assertAlmostEqual(height_over_road(self.roads, (0.0, 4.0, 60.0)), -1.0)   # nothing below: the lowest
        self.assertAlmostEqual(height_over_road(self.roads, (0.0, 11.5, 0.0), above=3.0), -2.5)
        self.assertIsNone(height_over_road([], (0.0, 5.0, 0.0)))


class NativeRoadsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'GAMEDATA.BGD'

    def parse(self, data, **options):
        self.path.write_bytes(data)
        return read_roads(self.path, **options)

    def test_native_ids_and_cubic_spline_boundaries(self):
        data = make_track()
        result = self.parse(data)
        self.assertEqual(self.path.read_bytes(), data)
        self.assertEqual(result['control_pair_count'], 3)
        self.assertEqual(result['path_count'], 1)
        road = result['paths'][0]
        self.assertEqual((road['id'], road['count'], road['sample_count']), (0, 3, 3))
        for side, x in [('left', -5), ('center', 0), ('right', 5)]:
            for point, z in zip(road[side], [10, 60, 110]):
                for actual, expected in zip(point, (x, 1, z)):
                    self.assertAlmostEqual(actual, expected)

    def test_digest_tracks_section_contents_across_relocations(self):
        first = self.parse(make_track())
        second = self.parse(make_track(start=4096), max_samples_per_path=2)
        self.assertEqual(first['section_sha256'], second['section_sha256'])
        self.assertNotEqual(first['section_offset'], second['section_offset'])
        self.assertEqual(second['paths'][0]['sample_count'], 2)
        self.assertEqual(first['paths'][0]['left'][::2], second['paths'][0]['left'])
        data = make_track()
        struct.pack_into('<f', data, 2048 + 0x100, -4)
        self.assertNotEqual(self.parse(data)['section_sha256'], first['section_sha256'])

    def test_bad_header_section_range_and_truncated_file(self):
        for field, value in [(0, 0), (0x270, 2049), (0x274, 2048), (0x274, 8192)]:
            with self.subTest(field=field, value=value):
                data = make_track()
                struct.pack_into('<I', data, field, value)
                with self.assertRaises(ValueError):
                    self.parse(data)
        with self.assertRaises(ValueError):
            self.parse(b'')

    def test_reject_bad_descriptor_ranges_or_invalid_vertex_index(self):
        for field, value in [(0, 0), (4, 16), (8, 0), (12, 28), (16, 32),
                             (20, 8192), (24, 1), (28, 0), (32, 0xffff)]:
            with self.subTest(field=field, value=value):
                data = make_track()
                struct.pack_into('<I', data, 2048 + field, value)
                with self.assertRaises(ValueError):
                    self.parse(data)

    def test_reject_nonfinite_coordinates_even_when_preview_skips_them(self):
        data = make_track(controls=10)
        struct.pack_into('<f', data, 2048 + 0x100 + 16 * 9, float('nan'))
        with self.assertRaisesRegex(ValueError, 'non-finite'):
            self.parse(data, max_samples_per_path=2)

    def test_the_nearest_spot_of_a_line_is_on_its_stretches(self):
        line = [(0.0, 0.0), (100.0, 0.0), (100.0, 50.0)]
        self.assertEqual(nearest_on_line(line, 40.0, 3.0), (3.0, 0, 0.4))       # between two points
        self.assertEqual(nearest_on_line(line, 104.0, 25.0), (4.0, 1, 0.5))
        self.assertEqual(nearest_on_line(line, 103.0, 54.0), (5.0, 1, 1.0))     # past the end
        self.assertEqual(nearest_on_line([(5.0, 5.0), (5.0, 5.0)], 5.0, 6.0), (1.0, 0, 0.0))
        self.assertIsNone(nearest_on_line(line[:1], 0.0, 0.0))

    def test_sampling_budget_must_be_bounded_integer(self):
        for value in (True, 1, 1.5, 257):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.parse(make_track(), max_samples_per_path=value)


if __name__ == '__main__':
    unittest.main()
