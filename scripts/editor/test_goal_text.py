"""Goals above $999,999: the briefing's text room in the executable, exports and level patches.
Fixtures are synthetic: no game data."""
import hashlib
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import encode_identifier  # noqa: E402
from editor.test_level_patch import GOALS, edit, game_files, row  # noqa: E402
from resources import crash_guard as cg, goal_text as gt, level_patch as lp, track_transfer as tt  # noqa: E402

LOOKUP_ORIGINAL = bytes(range(0x30, 0x30 + tt.TRACK_LOOKUP_SIZE))   # stands for FUN_003e8fc0's bytes
GOAL_CODE = struct.pack("<9I", 0x3C000000, gt._room(gt.ORIGINAL_ROOM), gt._jal(gt.TEXT_POOL), 1, 2, 3, 4, 5,
                        gt._jal(gt.MONEY_TEXT))                     # the shape patch_goal_text checks
GUARD_ROOM = bytes(i * 7 + 1 & 0xFF for i in range(cg.ROOM_SIZE))   # stands for the two unused functions
SEGMENTS = ((0x100, 0x100, tt.TRACK_LOOKUP - 0x40), (0x200, 0x100, gt.GOAL_TEXT - 0x44),   # file offset, size, address
            (0x300, cg.ROOM_SIZE, cg.ROOM), (0x900, 0x40, cg.SEARCH - 0x10),
            (0x940, cg.MONEY_END + 8 - cg.COUNTDOWN, cg.COUNTDOWN))


def fake_executable():
    """A small ELF with the places of the three patches: the track lookup at file offset 0x140, the goals' text code
    at 0x240 and what the crash guard changes from 0x300 on."""
    exe = bytearray(SEGMENTS[-1][0] + SEGMENTS[-1][1])
    exe[:4] = b"\x7fELF"
    struct.pack_into("<I", exe, 0x1C, 0x34)                      # program headers
    struct.pack_into("<H", exe, 0x2C, len(SEGMENTS))
    for index, (offset, size, address) in enumerate(SEGMENTS):
        struct.pack_into("<6I", exe, 0x34 + 32 * index, 1, offset, address, address, size, size)
    exe[0x140:0x140 + len(LOOKUP_ORIGINAL)] = LOOKUP_ORIGINAL
    exe[0x240:0x240 + len(GOAL_CODE)] = GOAL_CODE
    for address, code, new in cg.guard_changes():
        offset = tt._elf_offset(bytes(exe), address, len(new))
        exe[offset:offset + len(new)] = GUARD_ROOM if code is None else code
    return bytes(exe)


def patch_hashes(case):
    """Let patch_track_lookup and patch_crash_guard take the synthetic executable during ``case``."""
    for module, name, original in ((tt, "TRACK_LOOKUP_SHA256", LOOKUP_ORIGINAL), (cg, "ROOM_SHA256", GUARD_ROOM)):
        patcher = mock.patch.object(module, name, hashlib.sha256(original).hexdigest())
        patcher.start()
        case.addCleanup(patcher.stop)


class GoalTextPatchTests(unittest.TestCase):
    def setUp(self):
        patch_hashes(self)
        self.exe = fake_executable()

    def test_every_allowed_goal_fits_its_text_in_every_money_style(self):
        for goal, room in ((gt.MAX_GOAL, gt.ORIGINAL_ROOM), (gt.MAX_BIG_GOAL, gt.WIDE_ROOM)):
            for text in (f"${goal:,}", f"{goal:,} $", f"$ {goal:,}"):
                self.assertLessEqual(len(text) + 1, room)            # and the end mark
        self.assertGreater(len(f"${gt.MAX_GOAL + 1:,}") + 1, gt.ORIGINAL_ROOM)
        self.assertLess(gt.MAX_BIG_GOAL, 1 << 24)                    # whole numbers of the game's 32-bit floats

    def test_only_the_room_and_a_header_word_change_and_the_crc_stays(self):
        patched = gt.patch_goal_text(self.exe)
        self.assertEqual(struct.unpack_from("<I", patched, 0x244)[0], 0x2405000C)   # addiu a1,zero,12
        self.assertEqual([i for i in range(len(patched)) if patched[i] != self.exe[i]], [gt.GOAL_CRC_WORD, 0x244])
        self.assertEqual(tt.elf_crc(patched), tt.elf_crc(self.exe))
        self.assertEqual(gt.patch_goal_text(patched), patched)

    def test_it_shares_no_byte_with_the_track_lookup_so_the_order_does_not_matter(self):
        goals_first = tt.patch_track_lookup(gt.patch_goal_text(self.exe))
        self.assertEqual(goals_first, gt.patch_goal_text(tt.patch_track_lookup(self.exe)))
        self.assertEqual(tt.elf_crc(goals_first), tt.elf_crc(self.exe))

    def test_another_executable_is_refused(self):
        other = bytearray(self.exe)
        struct.pack_into("<I", other, 0x244, gt._room(16))
        with self.assertRaisesRegex(ValueError, "not the USA release"):
            gt.patch_goal_text(bytes(other))
        with self.assertRaisesRegex(ValueError, "not an ELF"):
            gt.patch_goal_text(b"MZ" + self.exe[2:])
        crowded = bytearray(self.exe)                                # program headers over the CRC word
        struct.pack_into("<H", crowded, 0x2C, 7)
        with self.assertRaisesRegex(ValueError, "unused header bytes"):
            gt.patch_goal_text(bytes(crowded))


class GoalTextLevelPatchTests(unittest.TestCase):
    """Level patches with goals above $999,999 share the executable's change, as moved levels do."""

    def setUp(self):
        patch_hashes(self)
        self.files = dict(game_files(), **{lp.EXECUTABLE: fake_executable()})
        self.wide = gt.patch_goal_text(self.files[lp.EXECUTABLE])

    def stagehed(self, **golds):
        data = self.files[lp.STAGEHED]
        for level, gold in golds.items():
            data = edit(data, row(int(level[1:])) + GOALS, struct.pack("<f", gold))
        return data

    def test_two_levels_with_big_goals_go_in_one_iso(self):
        one = lp.make_patch(self.files, {lp.STAGEHED: self.stagehed(n1=1_400_000), lp.EXECUTABLE: self.wide}, "one")
        two = lp.make_patch(self.files, {lp.STAGEHED: self.stagehed(n2=2_000_000), lp.EXECUTABLE: self.wide}, "two")
        merged, levels = lp.combine(self.files, [one, two])
        self.assertEqual(merged[lp.EXECUTABLE], self.wide)
        self.assertEqual(merged[lp.STAGEHED], self.stagehed(n1=1_400_000, n2=2_000_000))
        self.assertEqual([(item["level"], item.get("big_goals")) for item in levels], [(1, True), (2, True)])
        self.assertIn("(goals above $999,999)", lp.describe(one))
        self.assertEqual(one.program, (lp.SHARED_GOALS,))

    def test_a_patch_of_one_level_takes_the_room_only_when_it_needs_it(self):
        both = {lp.STAGEHED: self.stagehed(n1=1_400_000, n2=3000), lp.EXECUTABLE: self.wide}
        self.assertIn(lp.EXECUTABLE, lp.make_patch(self.files, both, "one", levels=[1]).paths())
        small = lp.make_patch(self.files, both, "two", levels=[2])
        self.assertNotIn(lp.EXECUTABLE, small.paths())
        self.assertNotIn("goals above", lp.describe(small))

    def test_a_moved_level_and_a_big_goal_keep_their_own_bytes_of_the_executable(self):
        prg = self.files[lp.PRGDATA]
        records = {level: record for level, record, _t, _k in lp._progression(prg)}
        moved_prg = edit(prg, records[3], struct.pack("<Q", encode_identifier("AS_M1_V1")))
        lookup = tt.patch_track_lookup(self.files[lp.EXECUTABLE])
        both = tt.patch_track_lookup(self.wide)
        every = {lp.STAGEHED: self.stagehed(n1=1_400_000), lp.PRGDATA: moved_prg, lp.EXECUTABLE: both}
        goal = lp.make_patch(self.files, every, "goal", levels=[1])
        move = lp.make_patch(self.files, every, "move", levels=[3])
        result = {patch.title: {f.path: f.apply(self.files[f.path]) for f in patch.files} for patch in (goal, move)}
        self.assertEqual(result["goal"][lp.EXECUTABLE], self.wide)
        self.assertEqual(result["move"][lp.EXECUTABLE], lookup)
        self.assertEqual(lp.combine(self.files, [goal, move])[0][lp.EXECUTABLE], both)
        with self.assertRaisesRegex(ValueError, "belong to no level"):   # any other change of the program
            lp.make_patch(self.files, dict(every, **{lp.EXECUTABLE: edit(both, 0x150, b"\xAA")}), "x", levels=[1])


if __name__ == "__main__":
    unittest.main()
