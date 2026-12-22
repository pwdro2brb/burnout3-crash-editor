"""A level's own time: the routine on a synthetic memory, the bytes in the start grid, exports and level patches.
Fixtures are synthetic: the functions of the game that the routine calls are stood in for here."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor import test_start_grid as grids  # noqa: E402
from editor.mips_runner import Cpu  # noqa: E402
from editor.test_level_patch import SECTOR, edit, game_files  # noqa: E402
from editor.test_program_patch import whole_executable, whole_hashes  # noqa: E402
from resources import crash_timer as ct, level_patch as lp  # noqa: E402

S = ct._SYMBOLS
GRID, STACK = 0x20000, 0x60000
PLACE = grids.R0 + ct.TIMES


def times_bytes(*times):
    """The 16 bytes write_times leaves in a level's start grid."""
    return ct.write_times(grids.track(), grids.DESCRIPTOR, times)[PLACE:PLACE + ct.TIMES_SIZE]


class Level:
    """The routine in memory with a level loaded: ``raw`` are the bytes at the place of its own times."""

    def __init__(self, raw=bytes(16), players=1, grid=GRID):
        changes = {address: new for address, _old, new in ct.timer_changes()}
        ram = bytearray(0x700000)
        ram[ct.ROOM:ct.ROOM + ct.ROOM_SIZE] = changes[ct.ROOM]
        self.set_up = []
        self.cpu = Cpu(ram, {S["SET_UP"]: self._set_up, S["TWO_PLAYERS"]: lambda *_: int(players == 2)})
        self.cpu.put32(S["GRID"], grid)
        ram[GRID + ct.TIMES:GRID + ct.TIMES + 16] = raw
        # The routine's entries, as the places in the game's code call them.
        self.entries = {address: (struct.unpack("<I", new)[0] & 0x3FFFFFF) << 2
                        for address, new in changes.items() if address != ct.ROOM and new != bytes(4)}

    def _set_up(self, _cpu, *arguments):
        self.set_up.append(arguments)
        return 0x77

    def _call(self, address, *arguments):
        saved = [0x1000 + n for n in range(8)]
        self.cpu.r[16:24] = saved
        result = self.cpu.call(self.entries[address], *arguments, sp=STACK)
        assert (self.cpu.r[16:24], self.cpu.r[29]) == (saved, STACK), "a register the game keeps has changed"
        return result

    def number(self, register):
        return struct.unpack("<f", struct.pack("<I", self.cpu.r[register] & 0xFFFFFFFF))[0]

    def to_crash(self):
        """The seconds to hit something that the game goes on with (t0)."""
        self._call(0x3933E8, 5, 6, 7)
        return self.number(8)

    def after(self, address=0x1B0808):
        """The seconds left at the crash (v1)."""
        assert self._call(address) == 1       # (the game would put its own number in v1 on a 0)
        return self.number(3)


class RoutineTests(unittest.TestCase):
    def test_a_level_without_its_own_time_has_the_game_s(self):
        for level in (dict(), dict(grid=0), dict(raw=b"\x01" * 16)):
            with self.subTest(**level):
                self.assertEqual(Level(**level).to_crash(), 30.0)
                self.assertEqual([Level(players=n, **level).after() for n in (1, 2)], [15.0, 17.0])

    def test_a_level_s_own_time_counts(self):
        raw = times_bytes(12, 120)
        self.assertEqual(Level(raw).to_crash(), 12.0)
        for address in (0x1B0808, 0x1B0DB0):                        # the two places where the game sets it
            self.assertEqual([Level(raw, players=n).after(address) for n in (1, 2)], [120.0, 122.0])

    def test_what_stood_in_the_place_of_the_routine_is_still_done(self):
        level = Level(times_bytes(12, 120))
        level.to_crash()
        self.assertEqual(level.set_up, [(5, 6, 7)])

    def test_the_game_s_own_numbers_are_skipped(self):
        for address, _old, new in ct.timer_changes()[1:]:
            word, = struct.unpack("<I", new)
            self.assertIn(word >> 26, (0, 3), hex(address))         # a call of the routine or nothing
            self.assertTrue(word >> 26 == 3 or word == 0)


class FileTests(unittest.TestCase):
    def setUp(self):
        self.data = grids.track()

    def test_the_times_are_written_read_back_and_taken_away(self):
        self.assertEqual(ct.read_times(self.data, grids.DESCRIPTOR), (30, 15))
        edited = ct.write_times(self.data, grids.DESCRIPTOR, (45, 60))
        self.assertEqual(ct.read_times(edited, grids.DESCRIPTOR), (45, 60))
        self.assertEqual(edited[PLACE:PLACE + 16], b"TIME" + struct.pack("<3f", 45, 60, 62))
        self.assertEqual((edited[:PLACE], edited[PLACE + 16:]), (self.data[:PLACE], self.data[PLACE + 16:]))
        self.assertEqual(ct.read_times(edited, grids.SECOND), (30, 15))          # the track's other level
        again = ct.write_times(edited, grids.DESCRIPTOR, (30, 20))
        self.assertEqual(ct.read_times(again, grids.DESCRIPTOR), (30, 20))
        self.assertEqual(ct.write_times(again, grids.DESCRIPTOR, ct.GAME_TIMES), self.data)
        self.assertEqual(ct.write_times(self.data, grids.DESCRIPTOR, ct.GAME_TIMES), self.data)

    def test_only_whole_seconds_in_the_range_are_taken(self):
        for times in ((4, 15), (30, 301), (30, 15.5), (30.0, 15), (True, 15), ("30", 15)):
            with self.subTest(times), self.assertRaisesRegex(ValueError, "whole seconds from 5 to 300"):
                ct.write_times(self.data, grids.DESCRIPTOR, times)
        for times in ((5, 300), (300, 5)):
            self.assertEqual(ct.read_times(ct.write_times(self.data, grids.DESCRIPTOR, times), grids.DESCRIPTOR), times)

    def test_bytes_that_are_not_a_time_are_left_alone(self):
        other = edit(self.data, PLACE + 5, b"\x01")
        self.assertEqual(ct.read_times(other, grids.DESCRIPTOR), (30, 15))
        with self.assertRaisesRegex(ValueError, "is not empty"):
            ct.write_times(other, grids.DESCRIPTOR, (40, 40))
        small = edit(self.data, grids.DESCRIPTOR + 0x3BC, struct.pack("<I", ct.TIMES + 8))
        with self.assertRaisesRegex(ValueError, "too small"):
            ct.read_times(small, grids.DESCRIPTOR)
        half = edit(self.data, PLACE, b"TIME" + struct.pack("<3f", 12.5, 15, 17))        # (another tool's, say)
        self.assertEqual(ct.read_times(half, grids.DESCRIPTOR), (12.5, 15))


class LevelPatchTests(unittest.TestCase):
    """Level patches of levels with their own time share the program's change, as levels with big goals do."""
    BGD = "TRACKS/EU/C1_V1/GAMEDATA.BGD"

    def setUp(self):
        whole_hashes(self)
        self.files = dict(game_files(), **{lp.EXECUTABLE: whole_executable()})
        self.timed = ct.patch_crash_timer(self.files[lp.EXECUTABLE])

    def track(self, **levels):
        """The file of the track of levels 1 to 20 with ``n1=(to crash, after it)``..."""
        data = self.files[self.BGD]
        for level, times in levels.items():
            data = ct.write_times(data, SECTOR * int(level[1:]), times)
        return data

    def test_two_levels_with_their_own_time_go_in_one_iso(self):
        one = lp.make_patch(self.files, {self.BGD: self.track(n1=(30, 60)), lp.EXECUTABLE: self.timed}, "one")
        two = lp.make_patch(self.files, {self.BGD: self.track(n2=(12, 15)), lp.EXECUTABLE: self.timed}, "two")
        merged, levels = lp.combine(self.files, [one, two])
        self.assertEqual(merged, {self.BGD: self.track(n1=(30, 60), n2=(12, 15)), lp.EXECUTABLE: self.timed})
        self.assertEqual([(item["level"], item.get("times")) for item in levels], [(1, [30, 60]), (2, [12, 15])])
        self.assertIn("(own time: 30 s to hit something, 60 s after the crash)", lp.describe(one))
        self.assertEqual(one.program, (lp.SHARED_TIMER,))
        self.assertTrue(lp.patch_from_dict(lp.patch_to_dict(one)).same_as(one))
        self.assertEqual(lp.describe(lp.patch_from_dict(lp.patch_to_dict(one))), lp.describe(one))

    def test_a_patch_of_one_level_takes_the_program_only_when_it_needs_it(self):
        both = {self.BGD: edit(self.track(n1=(30, 60)), 22 * SECTOR + 0x20, b"\x42"), lp.EXECUTABLE: self.timed}
        self.assertEqual(lp.make_patch(self.files, both, "one", levels=[1]).program, (lp.SHARED_TIMER,))
        other = lp.make_patch(self.files, both, "two", levels=[2])
        self.assertNotIn(lp.EXECUTABLE, other.paths())
        self.assertNotIn("own time", lp.describe(other))


if __name__ == "__main__":
    unittest.main()
