"""Level numbers and shared start places, on generated track files."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources.crash_events import CrashEvent, bgd_path
from resources import event_places as ep


def event(key, track, order, descriptor):
    goals = (300.0, 200.0, 100.0)
    return CrashEvent(key, track, key, order, 0, 0, descriptor, 0x4000, goals, goals, 8, 8)


def track_file(starts):
    """A track file whose descriptors (0x800, 0x1000, ...) point at their own resource 0."""
    data = bytearray(0x8000)
    for index, start in enumerate(starts):
        descriptor = 0x800 * (index + 1)
        resource0 = 0x4000 + 0x800 * index
        struct.pack_into("<8I", data, descriptor + ep.RESOURCE_PAIRS,
                         0x800, resource0, 0x800, 0x6000, 0x800, 0x6800, 0x800, 0x7000)
        struct.pack_into("<3f", data, resource0 + ep.START_POSITION, *start)
    return bytes(data)


class EventPlacesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.events = [event("1G0001USC2V1", "US_C2_V1", 98, 0x800),
                       event("1G0002USC2V1", "US_C2_V1", 96, 0x1000),
                       event("1G0003USC2V1", "US_C2_V1", 97, 0x1800),
                       event("1G0004EUC3V1", "EU_C3_V1", 99, 0x800)]
        for track, starts in (("US_C2_V1", [(0, 0, 0), (12, 0, 5), (500, 0, 0)]), ("EU_C3_V1", [(1, 0, 1)])):
            path = bgd_path(self.root, track)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(track_file(starts))

    def test_level_numbers_follow_the_progression_order(self):
        numbers = ep.level_numbers(self.events)
        self.assertEqual(numbers, {"1G0002USC2V1": 1, "1G0003USC2V1": 2, "1G0001USC2V1": 3, "1G0004EUC3V1": 4})

    def test_close_starts_on_one_track_share_a_place(self):
        found = ep.places(self.root, self.events)
        self.assertEqual(found["1G0001USC2V1"]["shared_with"], ["1G0002USC2V1"])
        self.assertEqual(found["1G0002USC2V1"]["place"], found["1G0001USC2V1"]["place"])
        self.assertEqual(found["1G0003USC2V1"]["shared_with"], [])
        # Another track never shares a place, even at the same coordinates.
        self.assertEqual(found["1G0004EUC3V1"]["shared_with"], [])
        self.assertEqual(found["1G0001USC2V1"]["start"], (0.0, 0.0, 0.0))
        self.assertEqual(found["1G0001USC2V1"]["resources"][2], (0x800, 0x6800))

    def test_a_start_between_two_groups_joins_them(self):
        found = ep.places(self.root, self.events, radius=600)
        self.assertEqual(set(found["1G0003USC2V1"]["shared_with"]), {"1G0001USC2V1", "1G0002USC2V1"})

    def test_start_transform_gives_the_car_direction(self):
        data = bytearray(track_file([(10, 2, 30)]))
        struct.pack_into("<3f", data, 0x4000 + ep.START_FORWARD, 0.0, 0.0, -1.5)  # not unit length
        position, forward = ep.start_transform(bytes(data), 0x800)
        self.assertEqual(position, (10.0, 2.0, 30.0))
        self.assertEqual(forward, (0.0, 0.0, -1.0))
        with self.assertRaises(ValueError):  # a zero "at" vector is not a start
            ep.start_transform(track_file([(10, 2, 30)]), 0x800)

    def test_copying_a_start_grid_replaces_resource_0_only(self):
        data = bytearray(track_file([(0, 0, 0), (500, 0, 0)]))
        struct.pack_into("<2I", data, 0x4800 + 0x3E0, 0x400, 0x5A0)  # self-relative offsets
        struct.pack_into("<3f", data, 0x4800 + ep.START_FORWARD, 1.0, 0.0, 0.0)
        data = bytes(data)
        copied = ep.copy_start_grid(data, 0x800, 0x1000)
        self.assertEqual(copied[0x4000:0x4800], data[0x4800:0x5000])
        self.assertEqual(copied[:0x4000] + copied[0x4800:], data[:0x4000] + data[0x4800:])
        self.assertEqual(ep.start_transform(copied, 0x800), ((500.0, 0.0, 0.0), (1.0, 0.0, 0.0)))
        bad = bytearray(data)
        struct.pack_into("<I", bad, 0x800 + ep.RESOURCE_PAIRS, 0x400)
        with self.assertRaisesRegex(ValueError, "different sizes"):
            ep.copy_start_grid(bytes(bad), 0x800, 0x1000)

    def test_moving_the_start_keeps_or_sets_the_heading(self):
        import math
        data = bytearray(track_file([(10, 2, 30)]))
        struct.pack_into("<12f", data, 0x4000, 0, 0, 1, 0, 0, 1, 0, 0, -1, 0, 0, 0)  # right, up, at
        data = bytes(data)
        moved = ep.move_start(data, 0x800, (40, 2, 30))
        self.assertEqual(ep.start_transform(moved, 0x800), ((40.0, 2.0, 30.0), (-1.0, 0.0, 0.0)))
        self.assertEqual(moved[0x4000:0x4030], data[0x4000:0x4030])
        turned = ep.move_start(data, 0x800, (40, 2, 30), forward=(0, 0, 2))
        rows = [struct.unpack_from("<3f", turned, 0x4000 + 0x10 * k) for k in range(3)]
        self.assertEqual(rows[2], (0.0, 0.0, 1.0))
        for a_row in rows:
            self.assertAlmostEqual(math.sqrt(sum(v * v for v in a_row)), 1.0, places=6)
        self.assertAlmostEqual(sum(x * y for x, y in zip(rows[0], rows[2])), 0.0, places=6)
        right = [rows[1][1] * rows[2][2] - rows[1][2] * rows[2][1], rows[1][2] * rows[2][0] - rows[1][0] * rows[2][2],
                 rows[1][0] * rows[2][1] - rows[1][1] * rows[2][0]]  # up x at
        for got, want in zip(rows[0], right):
            self.assertAlmostEqual(got, want, places=6)
        with self.assertRaises(ValueError):
            ep.move_start(data, 0x800, (0, 0, 0), forward=(0, 1, 0))

    def test_unreadable_tracks_are_left_out(self):
        missing = self.events + [event("1G0005ASC1V1", "AS_C1_V1", 100, 0x800)]
        found = ep.places(self.root, missing)
        self.assertNotIn("1G0005ASC1V1", found)
        with self.assertRaises(ValueError):
            ep.start_position(bytes(0x900), 0x0)


if __name__ == "__main__":
    unittest.main()
