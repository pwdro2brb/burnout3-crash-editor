"""Start, pickups and ramps of an event (resource 0), on generated track files."""
from dataclasses import replace
import math
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resources import start_grid as sg

DESCRIPTOR, SECOND, R0, R0_SECOND = 0x800, 0x1000, 0x2000, 0x2800


def pickup_entry(position, kind, modes):
    return struct.pack("<4f", *position, 0.0) + struct.pack("<4I", kind | modes << 8, 0, 0, 0)


def ramp_entry(position, variant):
    rows = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), position)
    return b"".join(struct.pack("<4f", *row, 0.0) for row in rows) + struct.pack("<4I", variant, 0, 0, 0)


def resource0(start=(10.0, 2.0, 30.0), pickups=((0, 7), (5, 7), (4, 6), (8, 4)), ramps=1, second=None):
    """``second``: the position of the second player's car, which transforms 1-5 hold (zeros without it)."""
    data = bytearray(sg.GRID_SIZE)
    for k, position in enumerate([start] + ([second] * 5 if second else [])):
        struct.pack_into("<12f", data, k * 0x50, 0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0)  # right, up, at (+x)
        struct.pack_into("<3f", data, k * 0x50 + 0x30, *position)
    entries = b"".join(pickup_entry((100.0 + 10 * k, 3.8, 30.0), kind, modes)
                       for k, (kind, modes) in enumerate(pickups))
    ramp_bytes = b"".join(ramp_entry((60.0 + 20 * k, 2.0, 30.0), k) for k in range(ramps))
    data[0x400:0x400 + len(entries)] = entries
    end = 0x400 + len(entries)
    data[end:end + len(ramp_bytes)] = ramp_bytes
    struct.pack_into("<8I", data, 0x3E0, 0x400, end, 5, 2, 2, 0, len(pickups), ramps)
    return bytes(data)


def track(first=None, second=None):
    data = bytearray(0x3000)
    for descriptor, offset in ((DESCRIPTOR, R0), (SECOND, R0_SECOND)):
        struct.pack_into("<2I", data, descriptor + 0x3BC, sg.GRID_SIZE, offset)
    data[R0:R0 + sg.GRID_SIZE] = first or resource0()
    data[R0_SECOND:R0_SECOND + sg.GRID_SIZE] = second or resource0(start=(500.0, 2.0, 30.0), pickups=((1, 1),),
                                                                   ramps=0)
    return bytes(data)


class StartGridTests(unittest.TestCase):
    def setUp(self):
        self.data = track()
        self.grid = sg.read_grid(self.data, DESCRIPTOR)

    def test_reads_the_start_pickups_and_ramps(self):
        grid = self.grid
        self.assertEqual((grid.position, grid.at), ((10.0, 2.0, 30.0), (1.0, 0.0, 0.0)))
        self.assertEqual([(p.kind, p.modes) for p in grid.pickups], [(0, 7), (5, 7), (4, 6), (8, 4)])
        self.assertEqual([p.label for p in grid.in_mode()], ["Boost", "Multiplier x2"])
        self.assertEqual(len(grid.ramps), 1)
        self.assertEqual((grid.ramps[0].position, grid.ramps[0].variant), ((60.0, 2.0, 30.0), 0))

    def test_unchanged_grid_is_written_byte_for_byte(self):
        self.assertEqual(sg.write_grid(self.data, DESCRIPTOR, self.grid), self.data)

    def test_adding_and_removing_moves_the_ramp_list(self):
        more = replace(self.grid, pickups=self.grid.pickups + (sg.Pickup(6, 1, (1.0, 2.0, 3.0)),))
        edited = sg.write_grid(self.data, DESCRIPTOR, more)
        back = sg.read_grid(edited, DESCRIPTOR)
        self.assertEqual(len(back.pickups), 5)
        self.assertEqual(back.ramps, self.grid.ramps)
        self.assertEqual(struct.unpack_from("<I", edited, R0 + 0x3E4)[0], 0x400 + 5 * 0x20)
        changed = [i for i in range(len(edited)) if edited[i] != self.data[i]]
        self.assertTrue(all(R0 + 0x3E0 <= i < R0 + sg.GRID_SIZE for i in changed))
        fewer = replace(self.grid, pickups=self.grid.pickups[:1], ramps=())
        edited = sg.write_grid(self.data, DESCRIPTOR, fewer)
        self.assertEqual(sg.read_grid(edited, DESCRIPTOR), fewer)
        self.assertFalse(any(edited[R0 + 0x420:R0 + sg.GRID_SIZE]))  # nothing left after the lists
        self.assertEqual(edited[R0_SECOND:R0_SECOND + sg.GRID_SIZE], self.data[R0_SECOND:R0_SECOND + sg.GRID_SIZE])

    def test_limits_are_checked(self):
        too_many = replace(self.grid, pickups=tuple(sg.Pickup(1, 1, (0.0, 0.0, float(k))) for k in range(21)))
        with self.assertRaisesRegex(ValueError, "at most 20"):
            sg.write_grid(self.data, DESCRIPTOR, too_many)
        with self.assertRaisesRegex(ValueError, "At most 5 ramps"):
            sg.validate(replace(self.grid, ramps=self.grid.ramps * 6))
        with self.assertRaisesRegex(ValueError, "does not exist"):
            sg.validate(replace(self.grid, pickups=(sg.Pickup(9, 1, (0.0, 0.0, 0.0)),)))
        with self.assertRaisesRegex(ValueError, "at least one Crash mode"):
            sg.validate(replace(self.grid, pickups=(sg.Pickup(1, 0, (0.0, 0.0, 0.0)),)))
        with self.assertRaisesRegex(ValueError, "do not fit"):
            # 20 pickups per mode are allowed, but 30 split over two modes do not fit with 5 ramps.
            split = tuple(sg.Pickup(1, 2 if k % 2 else 4, (0.0, 0.0, float(k))) for k in range(30))
            sg.validate(replace(self.grid, pickups=split, ramps=self.grid.ramps * 5))
        with self.assertRaisesRegex(ValueError, "finite"):
            sg.validate(replace(self.grid, position=(math.nan, 0.0, 0.0)))

    def test_a_ramp_faces_any_way_on_the_slope_of_the_road(self):
        ramp = sg.place_ramp(self.grid.ramps[0], (5.0, 2.0, 7.0), (0.0, 1.0, 10.0), heading=(-3.0, 3.0), height=2.5)
        self.assertEqual(ramp.position, (5.0, 4.5, 7.0))
        along = sg.place_ramp(self.grid.ramps[0], (5.0, 2.0, 7.0), (0.0, 1.0, 10.0))
        for a, b in zip(ramp.up, along.up):
            self.assertAlmostEqual(a, b)                       # it lies on the same slope
        self.assertAlmostEqual(math.degrees(math.atan2(-ramp.at[0], ramp.at[2])), 45.0, delta=0.5)
        self.assertGreater(ramp.at[1], 0.05)                   # half of the way is uphill
        for a, b in ((ramp.right, ramp.at), (ramp.up, ramp.at), (ramp.right, ramp.up)):
            self.assertAlmostEqual(sum(x * y for x, y in zip(a, b)), 0.0)
        self.assertEqual([round(v, 6) for v in sg.frame((0.0, 0.0, 1.0), level=False)[0]], [1.0, 0.0, 0.0])

    def test_a_ramp_turns_to_the_right_on_the_map(self):
        ramp = sg.place_ramp(self.grid.ramps[0], (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        quarter = sg.turn_ramp(ramp, 90)                       # (north to east: X grows to the left of a map with Z up)
        self.assertEqual([round(v, 6) + 0.0 for v in quarter.at], [-1.0, 0.0, 0.0])
        self.assertEqual([round(v, 6) + 0.0 for v in quarter.right], [0.0, 0.0, 1.0])
        back = ramp
        for _ in range(24):
            back = sg.turn_ramp(back, 15)
        for a, b in zip((*back.at, *back.right), (*ramp.at, *ramp.right)):
            self.assertAlmostEqual(a, b)
        self.assertEqual((back.up, back.position), (ramp.up, ramp.position))

    def test_the_kinds_of_ramp_have_names_and_sizes(self):
        ramps = [replace(self.grid.ramps[0], variant=k) for k in range(5)]
        self.assertEqual([r.label for r in ramps], [*sg.RAMP_KINDS, "kind 4"])
        self.assertEqual(ramps[1].size, (12.0, 8.0, 3.0, 3.0))
        (_l, _w, left, right), (_l2, _w2, left2, right2) = ramps[2].size, ramps[3].size
        self.assertGreater(right, left)                        # "High right side"
        self.assertEqual((left2, right2), (right, left))

    def test_placing_on_a_road(self):
        pickup = sg.place_pickup(self.grid.pickups[0], (5.0, -2.0, 7.0))
        self.assertEqual(pickup.position, (5.0, -2.0 + sg.PICKUP_HEIGHT, 7.0))
        start = sg.place_start(self.grid, (1.0, 2.0, 3.0), (0.0, 5.0, -2.0))  # slope is ignored for the car
        self.assertEqual((start.position, start.at), ((1.0, 2.0, 3.0), (0.0, 0.0, -1.0)))
        ramp = sg.place_ramp(self.grid.ramps[0], (0.0, 0.0, 0.0), (3.0, 0.0, 4.0 * math.tan(0.0) + 4.0))
        uphill = sg.place_ramp(self.grid.ramps[0], (0.0, 0.0, 0.0), (0.0, 1.0, 10.0))
        self.assertGreater(uphill.at[1], 0.09)  # a ramp tilts with the road
        for vectors in ((start.right, start.up, start.at), (ramp.right, ramp.up, ramp.at),
                        (uphill.right, uphill.up, uphill.at)):
            right, up, at = vectors
            self.assertAlmostEqual(sum(a * b for a, b in zip(right, at)), 0.0, places=6)
            self.assertAlmostEqual(sum(a * b for a, b in zip(up, at)), 0.0, places=6)
            self.assertAlmostEqual(math.sqrt(sum(a * a for a in up)), 1.0, places=6)
            cross = (up[1] * at[2] - up[2] * at[1], up[2] * at[0] - up[0] * at[2], up[0] * at[1] - up[1] * at[0])
            for got, want in zip(right, cross):  # right = up x at, as in the game's matrices
                self.assertAlmostEqual(got, want, places=6)
        with self.assertRaises(ValueError):
            sg.place_start(self.grid, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))

    def test_the_second_player_s_car_is_read_and_written(self):
        self.assertIsNone(self.grid.second)                         # (the other fixtures have no second car)
        data = track(resource0(second=(10.0, 2.0, 36.0)))
        grid = sg.read_grid(data, DESCRIPTOR)
        self.assertEqual((grid.second.position, grid.second.at), ((10.0, 2.0, 36.0), (1.0, 0.0, 0.0)))
        self.assertEqual(sg.write_grid(data, DESCRIPTOR, grid), data)
        # On its own it moves without the first car: only the rows of transforms 1 to 5 change.
        edited = sg.write_grid(data, DESCRIPTOR, sg.place_second(grid, (12.0, 2.0, 24.0), (0.0, 0.0, 3.0)))
        back = sg.read_grid(edited, DESCRIPTOR)
        self.assertEqual((back.second.position, back.second.at), ((12.0, 2.0, 24.0), (0.0, 0.0, 1.0)))
        self.assertEqual(replace(back, second=None), replace(grid, second=None))
        for k in range(1, 6):
            self.assertEqual(edited[R0 + k * 0x50:R0 + k * 0x50 + 0x40], edited[R0 + 0x50:R0 + 0x90])
        changed = [i - R0 for i in range(len(edited)) if edited[i] != data[i]]
        self.assertTrue(changed and all(0x50 <= i < 6 * 0x50 and i % 0x50 < 0x40 for i in changed))
        with self.assertRaisesRegex(ValueError, "second car's start direction"):
            sg.validate(replace(grid, second=replace(grid.second, at=(0.0, 0.0, 0.0))))

    def test_the_second_player_s_car_goes_along_with_the_first(self):
        data = track(resource0(second=(10.0, 2.0, 36.0)))           # 6 units to the side of a car that faces +x
        grid = sg.read_grid(data, DESCRIPTOR)
        moved = sg.place_start(grid, (100.0, 5.0, 0.0), (0.0, 0.0, 1.0))
        self.assertEqual([round(v, 6) for v in moved.second.position], [94.0, 5.0, 0.0])
        self.assertEqual([round(v, 6) for v in moved.second.at], [0.0, 0.0, 1.0])
        # A grid that does not know its second car has it carried along when it is written.
        self.assertEqual(sg.write_grid(data, DESCRIPTOR, replace(moved, second=None)),
                         sg.write_grid(data, DESCRIPTOR, moved))
        around = sg.turn_around(grid)
        self.assertEqual((around.position, around.at, around.right), (grid.position, (-1.0, 0.0, 0.0), (0.0, 0.0, 1.0)))
        self.assertEqual([round(v, 5) for v in around.second.position], [10.0, 2.0, 24.0])
        self.assertEqual([round(v, 5) for v in around.second.at], [-1.0, 0.0, 0.0])

    def test_copying_takes_the_whole_resource(self):
        copied = sg.copy_grid(self.data, DESCRIPTOR, SECOND)
        self.assertEqual(copied[R0:R0 + sg.GRID_SIZE], self.data[R0_SECOND:R0_SECOND + sg.GRID_SIZE])
        self.assertEqual(sg.read_grid(copied, DESCRIPTOR).position, (500.0, 2.0, 30.0))

    def test_unexpected_layouts_are_refused(self):
        bad = bytearray(self.data)
        struct.pack_into("<I", bad, R0 + 0x3E0, 0x420)
        with self.assertRaisesRegex(ValueError, "researched layout"):
            sg.read_grid(bytes(bad), DESCRIPTOR)
        bad = bytearray(self.data)
        struct.pack_into("<I", bad, DESCRIPTOR + 0x3BC, 0x1000)
        with self.assertRaisesRegex(ValueError, "0x800"):
            sg.read_grid(bytes(bad), DESCRIPTOR)


class StartGridExportTests(unittest.TestCase):
    """The start grid travels through prepare_changes like the other edits."""

    def setUp(self):
        from dataclasses import replace as _replace
        from test_traffic_waves import WaveExportTests
        fixture = WaveExportTests("test_prepare_changes_writes_waves_with_model_order")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root, self.event, self.track = fixture.root, fixture.event, fixture.track
        data = bytearray(self.track.read_bytes())
        data[0x1000:0x1800] = resource0()
        struct.pack_into("<2I", data, 0x5000 + 0x3BC, sg.GRID_SIZE, 0x5800)
        data[0x5800:0x6000] = resource0(start=(500.0, 2.0, 30.0), pickups=((1, 1),), ramps=0)
        self.track.write_bytes(bytes(data))
        self.other = _replace(self.event, key="1G0008EUC3V1", bgd_stage_offset=0x5000)
        self.grid = sg.read_grid(bytes(data), self.event.bgd_stage_offset)

    def test_a_moved_start_changes_resource_0_only(self):
        from resources.native_edit import prepare_changes
        from test_traffic_waves import GROUPS
        moved = sg.place_start(self.grid, (40.0, 2.0, 30.0), (0.0, 0.0, 1.0))
        (rel, (old, new)), = prepare_changes(self.root, self.event, GROUPS, start_grid=moved,
                                             expected_start_grid=self.grid).items()
        self.assertEqual(sg.read_grid(new, self.event.bgd_stage_offset).position, (40.0, 2.0, 30.0))
        changed = [i for i in range(len(new)) if new[i] != old[i]]
        self.assertTrue(changed and all(0x1000 <= i < 0x1800 for i in changed))
        with self.assertRaisesRegex(ValueError, "start grid changed on disk"):
            prepare_changes(self.root, self.event, GROUPS, start_grid=moved, expected_start_grid=moved)

    def test_copying_from_another_event_then_editing(self):
        from resources.native_edit import prepare_changes
        from test_traffic_waves import GROUPS
        theirs = sg.read_grid(self.track.read_bytes(), self.other.bgd_stage_offset)
        edited = replace(theirs, pickups=theirs.pickups + (sg.Pickup(5, 1, (510.0, 3.8, 30.0)),))
        (_rel, (old, new)), = prepare_changes(self.root, self.event, GROUPS, start_grid=edited,
                                              start_grid_from=self.other, expected_start_grid=self.grid).items()
        self.assertEqual(sg.read_grid(new, self.event.bgd_stage_offset), sg._rounded(edited))  # float32
        self.assertEqual(new[0x5800:0x6000], old[0x5800:0x6000])  # the source keeps its own grid
        stranger = replace(self.other, track="US_C2_V1")
        with self.assertRaisesRegex(ValueError, "same track"):
            prepare_changes(self.root, self.event, GROUPS, start_grid=edited, start_grid_from=stranger)


if __name__ == "__main__":
    unittest.main()
