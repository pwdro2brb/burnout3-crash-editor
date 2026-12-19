"""Streaming sections (STREAMED.DAT) and the section a moved start writes, on generated files."""
from dataclasses import replace
import math
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources import start_grid as sg, stream_sections as ss
from test_start_grid import DESCRIPTOR, R0, resource0, track


def record(number, corners, size=0x800):
    data = bytearray(size)
    struct.pack_into("<4I", data, 0, 1, number, size, 0)
    for k, (x, z) in enumerate(corners):
        struct.pack_into("<4f", data, 0x10 + 0x10 * k, x, 0.0, z, 0.0)
    return bytes(data)


def square(x0, z0, x1, z1):
    return ((x0, z0), (x1, z0), (x1, z1), (x0, z1))


# Section 0: x 0..100, section 1: x 90..200 (overlapping 90..100), section 2: x 200..300.
STREAMED = b"".join(record(n, square(*area)) for n, area in
                    ((0, (0, -50, 100, 50)), (0, (0, -50, 100, 50)), (1, (90, -50, 200, 50)),
                     (1, (90, -50, 200, 50)), (2, (200, -50, 300, 50)), (2, (200, -50, 300, 50)))) + bytes(64)


class StreamSectionTests(unittest.TestCase):
    def setUp(self):
        self.sections = ss.read_sections(STREAMED)

    def test_records_and_lookup(self):
        self.assertEqual(sorted(self.sections), [0, 1, 2])
        self.assertEqual(len(self.sections[1]), 2)
        self.assertEqual(ss.section_of(self.sections, (50.0, 0.0, 0.0)), 0)
        self.assertEqual(ss.section_of(self.sections, (95.0, 0.0, 0.0)), 0)  # overlap: the lower number
        self.assertEqual(ss.section_of(self.sections, (250.0, 9.0, 10.0)), 2)
        self.assertIsNone(ss.section_of(self.sections, (500.0, 0.0, 0.0)))
        self.assertEqual(ss.nearest_section(self.sections, (500.0, 0.0, 0.0)), 2)
        with self.assertRaisesRegex(ValueError, "no section records"):
            ss.read_sections(bytes(0x100))
        self.assertEqual(ss.streamed_path("C:/game", "EU_C3_V1").as_posix(), "C:/game/TRACKS/EU/C3_V1/STREAMED.DAT")

    def test_points_only_in_sections_before_the_start_are_out_of_reach(self):
        self.assertEqual(ss.containing(self.sections, (95.0, 0.0, 0.0)), [0, 1])
        self.assertEqual(ss.offset(self.sections, 2, 0), 1)  # the sections form a loop
        self.assertEqual(ss.offset(self.sections, 0, 2), -1)
        points = [(50.0, 0.0, 0.0), (95.0, 0.0, 0.0), (250.0, 0.0, 0.0), (500.0, 0.0, 0.0)]
        # From section 1: x 50 is only in section 0 (behind), x 95 also in 1, x 250 in 2 (ahead),
        # and x 500 in no section at all (not counted).
        self.assertEqual(ss.out_of_reach(self.sections, 1, points), [0])
        self.assertEqual(ss.out_of_reach(self.sections, 0, points), [2])  # on a loop of three, 2 comes just before 0

    def test_a_drive_must_not_skip_sections(self):
        sections = {n: [square(100 * n, -50, 100 * n + 100, 50)] for n in range(10)}
        drive = [(float(x), 0.0, 0.0) for x in range(10, 200, 10)]  # section 0, then section 1
        self.assertEqual(ss.skips(sections, 0, drive), [])
        sections[5] = sections.pop(1)  # the area after section 0 now belongs to section 5
        self.assertEqual(ss.skips(sections, 0, drive), [10])  # x 110: from section 0 straight into 5

    def test_a_track_that_does_not_loop_has_an_end(self):
        line = {n: [square(100 * n, -50, 100 * n + 100, 50)] for n in range(20)}
        self.assertFalse(ss.loops(line))
        points = [(150.0, 0.0, 0.0), (1150.0, 0.0, 0.0), (1250.0, 0.0, 0.0), (1950.0, 0.0, 0.0), (5000.0, 0.0, 0.0)]
        self.assertEqual(ss.near_end(line, points), [2, 3])   # sections 12 and 19 of 0-19; x 5000 is in none
        ring = {n: [square(1000 * math.cos(n * math.pi / 10) - 50, 1000 * math.sin(n * math.pi / 10) - 50,
                           1000 * math.cos(n * math.pi / 10) + 50, 1000 * math.sin(n * math.pi / 10) + 50)]
                for n in range(20)}
        self.assertTrue(ss.loops(ring))
        self.assertEqual(ss.near_end(ring, [(1000 * math.cos(1.9 * math.pi), 0.0, 1000 * math.sin(1.9 * math.pi))]),
                         [])

    def test_a_moved_start_takes_its_section_and_the_back_slots_along(self):
        first = bytearray(resource0(start=(50.0, 2.0, 0.0)))
        for k in range(1, 6):  # back slots 6 units behind the car (it faces +x)
            struct.pack_into("<12f", first, k * 0x50, 0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0)
            struct.pack_into("<3f", first, k * 0x50 + 0x30, 44.0, 2.0, 0.0)
        data = track(bytes(first))
        grid = sg.read_grid(data, DESCRIPTOR)
        self.assertEqual(grid.section, 0)
        moved = sg.place_start(grid, (250.0, 2.0, 0.0), (0.0, 0.0, 1.0), self.sections)  # now facing +z
        self.assertEqual(moved.section, 2)
        out = sg.write_grid(data, DESCRIPTOR, moved)
        self.assertEqual(sg.read_grid(out, DESCRIPTOR).section, 2)
        for k in range(6):
            self.assertEqual(struct.unpack_from("<I", out, R0 + k * 0x50 + 0x40)[0], 2)
        back = struct.unpack_from("<3f", out, R0 + 0x50 + 0x30)
        self.assertAlmostEqual(math.dist(back, (250.0, 2.0, 0.0)), 6.0, places=4)
        self.assertAlmostEqual(back[2], -6.0, places=4)  # still behind the car, which now faces +z
        at = struct.unpack_from("<3f", out, R0 + 0x50 + 0x20)
        self.assertAlmostEqual(at[2], 1.0, places=5)
        # Without a sections table the section stays, and a no-op write changes nothing.
        self.assertEqual(sg.place_start(grid, (250.0, 2.0, 0.0), (1.0, 0.0, 0.0)).section, 0)
        self.assertEqual(sg.write_grid(data, DESCRIPTOR, grid), data)

    def test_per_slot_sections_are_kept_when_the_start_does_not_change_section(self):
        first = bytearray(resource0())
        struct.pack_into("<I", first, 0x50 + 0x40, 7)  # a back slot in the next section
        data = track(bytes(first))
        grid = sg.read_grid(data, DESCRIPTOR)
        nudged = replace(grid, position=(grid.position[0] + 1.0, grid.position[1], grid.position[2]))
        out = sg.write_grid(data, DESCRIPTOR, nudged)
        self.assertEqual(struct.unpack_from("<I", out, R0 + 0x50 + 0x40)[0], 7)
        with self.assertRaisesRegex(ValueError, "streaming section"):
            sg.validate(replace(grid, section=300))


if __name__ == "__main__":
    unittest.main()
