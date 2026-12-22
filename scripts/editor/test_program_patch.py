"""The editor's patches of the game's program, one by one and together, on a synthetic executable: no game data."""
import hashlib
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.test_goal_text import GOAL_CODE, GUARD_ROOM, LOOKUP_ORIGINAL, patch_hashes  # noqa: E402
from resources import (  # noqa: E402
    crash_guard as cg, crash_timer as ct, goal_text as gt, program_patch as pp, tour_car as tc, track_transfer as tt,
)
from resources.level_patch import changed_runs  # noqa: E402

START, SIZE, OFFSET = 0x100000, 0x2F0000, 0x100      # the segment of the program: where it starts, its size, in the file
TIMER_ROOM = bytes(i * 5 + 3 & 0xFF for i in range(ct.ROOM_SIZE))      # stand for the unused functions
GARAGE_ROOM = bytes(i * 3 + 9 & 0xFF for i in range(tc.ROOM_SIZE))
PATCHES = {"lookup": tt.patch_track_lookup, "goals": gt.patch_goal_text, "guard": cg.patch_crash_guard,
           "timer": ct.patch_crash_timer, "garage": tc.patch_tour_car}


def whole_executable() -> bytes:
    """An ELF of 3 MB with the places of every patch where the game has them (test_goal_text has a small one)."""
    exe = bytearray(OFFSET + SIZE)
    exe[:4] = b"\x7fELF"
    struct.pack_into("<I", exe, 0x1C, 0x34)                      # program headers
    struct.pack_into("<H", exe, 0x2C, 1)
    struct.pack_into("<6I", exe, 0x34, 1, OFFSET, START, START, SIZE, SIZE)
    places = [(tt.TRACK_LOOKUP, LOOKUP_ORIGINAL), (gt.GOAL_TEXT - 4, GOAL_CODE)]
    for changes, room in ((cg.guard_changes(), GUARD_ROOM), (ct.timer_changes(), TIMER_ROOM),
                          (tc.tour_changes(), GARAGE_ROOM)):
        places += [(address, room if code is None else code) for address, code, _new in changes]
    for address, code in places:
        exe[OFFSET + address - START:OFFSET + address - START + len(code)] = code
    return bytes(exe)


def whole_hashes(case):
    """Let every patch take the synthetic executable during ``case``."""
    patch_hashes(case)
    for module, original in ((ct, TIMER_ROOM), (tc, GARAGE_ROOM)):
        patcher = mock.patch.object(module, "ROOM_SHA256", hashlib.sha256(original).hexdigest())
        patcher.start()
        case.addCleanup(patcher.stop)


def changed(before, after):
    return {offset + k for offset, raw in changed_runs(before, after) for k in range(len(raw))}


class ProgramPatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = whole_executable()

    def setUp(self):
        whole_hashes(self)

    def test_the_timer_and_the_garage_change_only_their_places_and_keep_the_crc(self):
        for name, changes, word, has in (("timer", ct.timer_changes(), ct.TIMER_CRC_WORD, ct.has_crash_timer),
                                         ("garage", tc.tour_changes(), tc.TOUR_CRC_WORD, tc.has_tour_car)):
            with self.subTest(name):
                patched, allowed = PATCHES[name](self.exe), set(range(word, word + 4))
                for address, _old, new in changes:
                    offset = OFFSET + address - START
                    self.assertEqual(patched[offset:offset + len(new)], new)
                    allowed |= set(range(offset, offset + len(new)))
                self.assertLessEqual(changed(self.exe, patched), allowed)
                self.assertEqual(tt.elf_crc(patched), tt.elf_crc(self.exe))
                self.assertIs(PATCHES[name](patched), patched)
                self.assertEqual([has(exe) for exe in (self.exe, patched, b"", b"\x7fELF", b"MZ" * 99)],
                                 [False, True, False, False, False])

    def test_the_five_patches_share_no_byte_so_the_order_does_not_matter(self):
        places = [changed(self.exe, patch(self.exe)) for patch in PATCHES.values()]
        self.assertTrue(all(places))
        self.assertEqual(len(set().union(*places)), sum(map(len, places)))
        results, names = set(), list(PATCHES)
        for order in (names, names[::-1], names[2:] + names[:2], names[1::2] + names[::2]):
            exe = self.exe
            for name in order:
                exe = PATCHES[name](exe)
            results.add(exe)
        self.assertEqual(len(results), 1)
        self.assertEqual(tt.elf_crc(results.pop()), tt.elf_crc(self.exe))

    def test_another_program_is_refused(self):
        for name, changes in (("timer", ct.timer_changes()), ("garage", tc.tour_changes())):
            for address, _old, new in changes:
                other = bytearray(self.exe)
                other[OFFSET + address - START + 1] ^= 0xFF
                with self.subTest(name, address=hex(address)), self.assertRaisesRegex(ValueError, "not the USA release"):
                    PATCHES[name](bytes(other))
            with self.assertRaisesRegex(ValueError, "not an ELF"):
                PATCHES[name](b"MZ" + self.exe[2:])

    def test_a_routine_must_fit_its_room_and_is_cleared_after_it(self):
        room = 0x2399A0
        changes = pp.code_changes(room, 12, "first: jr ra\n nop", ((0x1000, "jal 0x2000", "jal first"),))
        self.assertEqual(changes, [(room, None, struct.pack("<3I", 0x03E00008, 0, 0)),
                                   (0x1000, struct.pack("<I", 0x0C000800), struct.pack("<I", 0x0C08E668))])
        with self.assertRaisesRegex(ValueError, "does not fit"):
            pp.code_changes(room, 4, "jr ra\n nop", ())


if __name__ == "__main__":
    unittest.main()
