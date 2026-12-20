"""More than 64 crashed vehicles: the routine on a synthetic memory, the executable's patch, and level patches.
No game data: the few functions of the game that the routine calls are stood in for here."""
from pathlib import Path
import math
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.mips_runner import Cpu  # noqa: E402
from editor.test_goal_text import fake_executable, patch_hashes  # noqa: E402
from editor.test_level_patch import GOALS, edit, game_files, row  # noqa: E402
from resources import crash_guard as cg, goal_text as gt, level_patch as lp, track_transfer as tt  # noqa: E402

S = cg._SYMBOLS
LIST, SCORE, KEPT, BODIES, AIMS = S["LIST"], S["SCORE"], S["SCORE"] + S["KEPT"], S["BODIES"], S["AIMS"]
RECORDS = S["IN_USE"] - 0x210
GP, STACK = 0x4E8670, 0x6F0000
RELEASE, RELEASE_PART, FORGET_PART = 0x2000, 0x2100, 0x2200       # functions of the game the routine calls by table
CAR, TRAFFIC, WRECK, PART, GONE = 0, 3, S["BODY_WRECK"], S["BODY_PART"], S["BODY_GONE"]
SAVED = tuple(range(16, 24))                                      # s0-s7, which a function gives back as they were


class Crash:
    """A player's car at x = 0, wrecks at ``places`` along x (oldest first) and a vehicle about to crash at ``spot``."""

    def __init__(self, places, spot=0.0, limit=None, newest=2):
        code, self.labels = cg.guard_code(limit or len(places), newest)
        self.ram = bytearray(0x700000)
        self.ram[cg.ROOM:cg.ROOM + len(code)] = code
        self.released, self.calls = [], []
        self.cpu = Cpu(self.ram, {RELEASE: self._release, RELEASE_PART: lambda _c, part, *_a: self.calls.append(("release", part)),
                                  FORGET_PART: lambda _c, part, *_a: self.calls.append(("forget", part))})
        put = self.cpu.put32
        for table, functions in ((0x1000, {0x14: RELEASE}), (0x1100, {0x14: RELEASE_PART, 0x0C: FORGET_PART})):
            for offset, function in functions.items():
                put(table + offset, function)
        self.cpu.putf(GP + S["LEAST"], 0.1)
        self.cpu.putf(GP + S["FACTOR"], 1.69)
        self.bodies = 0
        put(LIST + S["PLAYERS"], 1)
        self.body(CAR, 0x3000, 0.0)
        self.score(0x3000, 10, 0.5)
        for x in places:
            self.crash(x, self.free())
        self.vehicle = self.body(TRAFFIC, 0x3100, spot)

    def _release(self, _cpu, record, *_rest):
        assert self.ram[record + 0x210] == 1
        self.ram[record + 0x210] = 0
        self.released.append(self.number(record))

    def number(self, record):
        return (record - RECORDS) // S["RECORD"]

    def record(self, number):
        return RECORDS + number * S["RECORD"]

    def free(self):
        return next(n for n in range(64) if not self.ram[self.record(n) + 0x210])

    def body(self, kind, owner, x=None, slot=0):
        """A body at the end of the list; its matrix (in a place of its own) puts it at ``x``."""
        address, matrix = BODIES + self.bodies * 0x30, 0x10000 + self.bodies * 0x40
        self.ram[address:address + 0x30] = bytes(0x30)
        self.ram[address], self.ram[address + 2] = kind, slot
        if x is not None:
            self.cpu.put32(address + 4, matrix)
            self.cpu.putf(matrix + 0x30, x)
        self.cpu.put32(address + 0xC, owner)
        self.bodies += 1
        self.cpu.put32(S["BODY_COUNT"], self.bodies)
        return address

    def score(self, owner, value, share, other=0.0):
        place = self.ram[SCORE + S["SCORED"]]
        self.cpu.put32(SCORE + 0x18 + 4 * place, owner)
        self.cpu.put32(SCORE + 0x120 + 4 * place, value)
        self.cpu.putf(SCORE + 0x228 + 4 * place, share)
        self.cpu.putf(SCORE + 0x330 + 4 * place, other)
        self.ram[SCORE + 0x4B0 + place] = place + 100
        self.ram[SCORE + S["SCORED"]] = place + 1

    def crash(self, x, number, value=1000, share=0.5, damage=1.0):
        """Fills record ``number`` with a wreck at ``x``, as the game does after the routine."""
        record, put = self.record(number), self.cpu.put32
        self.ram[record:record + S["RECORD"]] = bytes(S["RECORD"])
        put(record, 0x1000)
        self.ram[record + 0x210] = 1
        put(record + S["MATRIX"], record + 0x1000)
        self.cpu.putf(record + 0x1030, x)
        put(record + S["DAMAGE"], record + 0x1C00)
        self.cpu.putf(record + 0x1C00 + 0x370, damage)
        count = self.cpu.u32(LIST + S["COUNT"])
        assert count < 64
        put(LIST + 4 * count, record)
        put(LIST + S["COUNT"], count + 1)
        self.body(WRECK, record, x)
        self.score(record, value, share)
        return record

    def part(self, number, slot):
        """A loose part of wreck ``number`` in one of the 64 places for them."""
        part = 0x40000 + slot * 0x400
        self.cpu.put32(part, 0x1100)
        self.cpu.put32(part + S["PART_OF"], self.record(number))
        mask = self.cpu.u64(LIST + S["PARTS"])
        struct.pack_into("<Q", self.ram, LIST + S["PARTS"], mask | 1 << slot)
        return self.body(PART, part, 0.0, slot)

    def body_of(self, number):
        return next(b for b in self.all_bodies() if self.ram[b] == WRECK and self.cpu.u32(b + 0xC) == self.record(number))

    def all_bodies(self):
        return [BODIES + i * 0x30 for i in range(self.bodies)]

    def touch(self, first, second):
        pairs = self.cpu.u32(LIST + S["PAIR_COUNT"])
        self.cpu.put32(LIST + S["PAIRS"] + pairs * 0x30 + 0x24, first)
        self.cpu.put32(LIST + S["PAIRS"] + pairs * 0x30 + 0x28, second)
        self.cpu.put32(LIST + S["PAIR_COUNT"], pairs + 1)

    def step_end(self):
        """The game drops the bodies that are gone when the step ends."""
        kept = [bytes(self.ram[b:b + 0x30]) for b in self.all_bodies() if not self.ram[b + 1]]
        self.bodies = len(kept)
        self.cpu.put32(S["BODY_COUNT"], self.bodies)
        self.ram[BODIES:BODIES + 0x30 * self.bodies] = b"".join(kept)

    def listed(self):
        return [self.number(self.cpu.u32(LIST + 4 * i)) for i in range(self.cpu.u32(LIST + S["COUNT"]))]

    def scored(self):
        return [self.cpu.u32(SCORE + 0x18 + 4 * i) for i in range(self.ram[SCORE + S["SCORED"]])]

    def next_record(self, held=(), frames=((),)):
        """What the routine answers (a2). ``frames``: what each calling function keeps of s0-s7, the innermost
        first; all but the last were called for a cab or a trailer. ``held``: the routine's own s0-s7."""
        for index, kept in enumerate(frames):
            base = STACK + index * 0x90
            for place, value in enumerate(tuple(kept) + (0,) * (8 - len(kept))):
                self.cpu.put32(base + 0x10 * place, value)
            last = index == len(frames) - 1
            self.cpu.put32(base + 0x80, 0x123456 if last else S["CAB_CALL"] if index % 2 else S["TRAILER_CALL"])
        for register in SAVED:
            self.cpu.r[register] = 0x1000 + register
        self.cpu.r[20] = self.vehicle                                                 # s4
        before = [self.cpu.r[register] for register in SAVED]
        self.cpu.writes = []
        self.cpu.call(cg.ROOM, gp=GP, sp=STACK)
        assert [self.cpu.r[register] for register in SAVED] == before, "a register the game keeps has changed"
        assert self.cpu.r[29] == STACK
        return self.cpu.r[6]

    def kept(self, player=0):
        """(money, vehicles) kept for a player."""
        word = self.cpu.u32(KEPT + 4 * player)
        return word >> 8, word & 0xFF


class RoutineTests(unittest.TestCase):
    def test_a_free_record_is_found_and_nothing_else_happens(self):
        crash = Crash((50, 60, 70), limit=5)
        self.assertEqual(crash.next_record(), 3)
        crash.ram[crash.record(1) + 0x210] = 0
        self.assertEqual(crash.next_record(), 1)
        self.assertEqual([write for write in crash.cpu.writes if write[1] < STACK - 0x60], [])
        self.assertEqual(crash.released, [])

    def test_the_wreck_farthest_from_the_crash_and_the_car_gives_its_record(self):
        # 700 is the farthest from the car and 30 from the crash at 500, but 240 is far from both.
        crash = Crash((30, 240, 480, 700, 10, 20), spot=500.0)
        bodies = {b: bytes(crash.ram[b:b + 0x30]) for b in crash.all_bodies()}
        gone = crash.body_of(1)
        self.assertEqual(crash.next_record(), 1)
        self.assertEqual((crash.released, crash.listed()), ([1], [0, 2, 3, 4, 5]))
        self.assertEqual((crash.ram[gone], crash.ram[gone + 1], crash.cpu.u32(gone + 0xC)), (GONE, 1, 0))
        self.assertEqual({b for b, raw in bodies.items() if crash.ram[b:b + 0x30] != raw}, {gone})
        self.assertEqual(crash.cpu.u32(LIST + S["PLAYERS"]), 1)

    def test_height_and_depth_count_as_distance_too(self):
        crash = Crash((30, 40, 10, 20))
        crash.cpu.putf(crash.record(0) + 0x1034, 60.0)                  # 30 along x, 60 up: 67 away
        self.assertEqual(crash.next_record(), 0)
        crash = Crash((30, 40, 10, 20))
        crash.cpu.putf(crash.record(0) + 0x1038, 60.0)
        self.assertEqual(crash.next_record(), 0)

    def test_every_player_s_car_counts(self):
        crash = Crash((300, 200, 10, 20))
        other = crash.all_bodies()[1]                                   # the second player's car comes second
        crash.ram[other] = CAR
        crash.cpu.put32(other + 0xC, 0x3080)
        crash.cpu.putf(crash.cpu.u32(other + 4) + 0x30, 290.0)
        crash.cpu.put32(LIST + S["PLAYERS"], 2)
        self.assertEqual(crash.next_record(), 1)

    def test_wrecks_the_game_still_works_with_stay(self):
        places = (500, 400, 300, 200, 900, 800)                         # the two newest are the farthest
        self.assertEqual(Crash(places).next_record(), 0)
        for order in (0, 1):
            with self.subTest("it touches the new vehicle", order=order):
                crash = Crash(places)
                crash.touch(*(crash.body_of(0), crash.vehicle)[::1 - 2 * order])
                self.assertEqual(crash.next_record(), 1)
            with self.subTest("a part of it touches the new vehicle", order=order):
                crash = Crash(places)
                crash.touch(*(crash.part(0, 9), crash.vehicle)[::1 - 2 * order])
                self.assertEqual(crash.next_record(), 1)
            with self.subTest("it touches one of the newest wrecks", order=order):
                crash = Crash(places)
                crash.touch(*(crash.body_of(4), crash.body_of(0))[::1 - 2 * order])
                self.assertEqual(crash.next_record(), 1)
        with self.subTest("contacts of others do not matter"):
            crash = Crash(places)
            crash.touch(crash.body_of(0), crash.body_of(1))
            self.assertEqual(crash.next_record(), 0)
        with self.subTest("the functions that led here hold two of them"):
            crash = Crash(places)
            frames = ((0x99, 0x98), (0x97, crash.record(0)), (1, 2, 3, 4, 5, 6, 7, crash.record(1)))
            self.assertEqual(crash.next_record(frames=frames), 2)
        with self.subTest("what lies past the last frame is not looked at"):
            crash = Crash(places)
            crash.cpu.put32(STACK + 0x90, crash.record(0))
            self.assertEqual(crash.next_record(), 0)

    def test_its_money_and_the_vehicle_still_count(self):
        for value, damage, share, money, vehicles in (
                (2000, 1.0, 0.5, 2000, 1), (2000, 0.3, 0.5, 1014, 1), (2000, 0.01, 0.5, 338, 1),     # at least 0.1
                (300_000, 1.0, 0.2, 100_000, 1), (2000, 1.0, 0.0, 2000, 0)):      # at most $100,000; not the player's
            with self.subTest(value=value, damage=damage, share=share):
                crash = Crash((), limit=3, newest=2)
                for x, number in ((400, 0), (10, 1), (20, 2)):
                    crash.crash(x, number, *((value, share, damage) if number == 0 else ()))
                self.assertEqual(crash.next_record(), 0)
                self.assertEqual(crash.kept(), (money, vehicles))
                self.assertEqual(crash.kept(1), (money, 0))

    def test_two_players_share_the_money_by_their_parts(self):
        for parts, kept in (((0.6, 0.2), ((750, 1), (250, 1))), ((0.6, 0.05), ((923, 1), (0, 1))),
                            ((0.0, 0.5), ((0, 0), (1000, 1)))):
            with self.subTest(parts):
                crash = Crash((400, 10, 20))
                crash.ram[SCORE + S["SHARED"]] = 1
                for player, part in enumerate(parts):
                    crash.cpu.putf(SCORE + (0x228, 0x330)[player] + 4, part)      # (place 0 is the car's)
                self.assertEqual(crash.next_record(), 0)
                self.assertEqual((crash.kept(0), crash.kept(1)), kept)

    def test_the_last_vehicle_of_the_score_takes_its_place(self):
        crash = Crash((400, 10, 20))
        crash.next_record()
        self.assertEqual(crash.scored(), [0x3000, crash.record(2), crash.record(1)])
        self.assertEqual(list(crash.ram[SCORE + 0x4B0:SCORE + 0x4B3]), [100, 103, 102])
        for table in (0x228, 0x330):                                    # the place it left counts for nobody
            self.assertEqual(crash.cpu.f32(SCORE + table + 4 * 3), 0.0)

    def test_the_parts_that_came_off_it_go_with_it(self):
        crash = Crash((400, 300, 10, 20))
        first, other, last = crash.part(0, 5), crash.part(1, 6), crash.part(0, 63)
        parts = [crash.cpu.u32(body + 0xC) for body in (first, last)]
        self.assertEqual(crash.next_record(), 0)
        self.assertEqual(crash.calls, [(name, part) for part in parts for name in ("release", "forget")])
        self.assertEqual([(crash.ram[b], crash.ram[b + 1]) for b in (first, other, last)], [(GONE, 1), (PART, 0), (GONE, 1)])
        self.assertEqual(crash.cpu.u64(LIST + S["PARTS"]), 1 << 6)

    def test_nothing_points_at_it_any_more(self):
        crash = Crash((10, 400, 20, 30, 40))
        links = {0: 1, 2: 3}                                            # the trailer 0 of 1; 2 of 3
        for trailer, cab in links.items():
            crash.cpu.put32(crash.record(trailer) + S["PARTNER"], crash.record(cab))
            crash.ram[crash.record(trailer) + S["IS_TRAILER"]] = 1
        for place, aim in enumerate((1, 0, 1, 4, 2)):                   # the wreck each one drove into
            crash.cpu.put32(AIMS + 12 * place, 1000 + place)
            crash.cpu.put32(AIMS + 12 * place + 4, crash.record(aim))
            crash.ram[AIMS + 12 * place + 8] = 50 + place
        self.assertEqual(crash.next_record(), 1)
        self.assertEqual([(crash.cpu.u32(crash.record(n) + S["PARTNER"]), crash.ram[crash.record(n) + S["IS_TRAILER"]])
                          for n in links], [(0, 0), (crash.record(3), 1)])
        self.assertEqual([(crash.cpu.u32(AIMS + 12 * p), crash.cpu.u32(AIMS + 12 * p + 4), crash.ram[AIMS + 12 * p + 8])
                          for p in range(4)],                           # they follow the list, which closed up
                         [(1000, 0, 50), (1002, 0, 52), (1003, crash.record(4), 53), (1004, crash.record(2), 54)])

    def test_the_game_s_sums_take_in_what_was_kept(self):
        crash = Crash((400, 10, 20))
        crash.cpu.put32(KEPT, 12_345 << 8 | 7)
        crash.cpu.put32(KEPT + 4, 500 << 8 | 3)
        call, labels = crash.cpu.call, crash.labels
        for player, money, vehicles in ((0, 12_345, 7), (1, 500, 3)):
            crash.cpu.r[2] = 1000
            self.assertEqual(call(labels["total"], SCORE, player), 1000 + money)
            crash.cpu.r[2] = 40
            self.assertEqual(call(labels["number"], SCORE + 0x108 * player), 40 + vehicles)
            crash.cpu.put32(S["COUNTED"], 0x03E00008)                   # jr ra: where the game goes on
            crash.cpu.r[2], crash.cpu.r[16], crash.cpu.r[17] = 4, player, SCORE
            self.assertEqual(call(labels["left"], 0, 15), 15 - 4 - vehicles)

    def pile_up(self, limit, newest, total):
        """Crashes ``total`` vehicles one after the other; (records taken, money and vehicles in all)."""
        crash, money = Crash((), limit=limit, newest=newest), 0
        for index in range(total):
            angle = index * 2.4
            x = 150 * math.sin(angle) + index % 7
            crash.cpu.putf(crash.cpu.u32(crash.vehicle + 4) + 0x30, x)
            listed = crash.listed()
            number = crash.next_record()
            self.assertLess(number, limit)
            self.assertFalse(crash.ram[crash.record(number) + 0x210])
            self.assertEqual(crash.listed(), [n for n in listed if n not in crash.released[-1:] or len(listed) < limit])
            crash.step_end()
            crash.vehicle = next(b for b in crash.all_bodies() if crash.ram[b] == TRAFFIC)
            crash.crash(x, number, value=100 + index)
            money += 100 + index
            self.assertEqual(len(crash.scored()), 1 + len(crash.listed()))
            self.assertEqual(len(crash.listed()), min(index + 1, limit))
        live = sum(crash.cpu.u32(SCORE + 0x120 + 4 * i) for i in range(1, len(crash.scored())))
        kept, vehicles = crash.kept()
        self.assertEqual((live + kept, len(crash.listed()) + vehicles), (money, total))
        self.assertEqual(len(crash.released), total - limit)

    def test_a_crash_of_any_length_fits_the_records(self):
        self.pile_up(limit=12, newest=3, total=90)

    def test_with_the_game_s_64_records(self):
        self.pile_up(limit=cg.RECORDS, newest=cg.NEWEST, total=76)

    def test_the_limits_must_leave_a_wreck_to_take(self):
        for limit, newest in ((8, 8), (65, 8), (8, -1)):
            with self.subTest(limit=limit, newest=newest), self.assertRaisesRegex(ValueError, "fewer than"):
                cg.guard_code(limit, newest)

    def test_no_short_loop_trips_the_ps2_s_processor(self):
        """Its loops of up to six instructions may end early when their only branch is the one at the end and its
        delay slot does something (the R5900's short loop bug)."""
        code = [word for word, in struct.iter_unpack("<I", cg.guard_code()[0])]
        branches = {i for i, word in enumerate(code) if word >> 26 in (1, 4, 5, 6, 7) or word >> 21 == 0x228}
        jumps = {i for i, word in enumerate(code) if word >> 26 in (2, 3) or (word >> 26 == 0 and word & 0x3E == 8)}
        loops = 0
        for end in branches:
            start = end + 1 + struct.unpack("<h", struct.pack("<H", code[end] & 0xFFFF))[0]
            if start > end or code[end] >> 16 == 0x1000:                # forward, or always taken
                continue
            loops += 1
            inside = (branches | jumps) & set(range(start, end))
            self.assertTrue(end + 2 - start > 6 or inside or code[end + 1] == 0, f"loop at {cg.ROOM + 4 * start:#x}")
        self.assertGreater(loops, 2)


class ExecutableTests(unittest.TestCase):
    def setUp(self):
        patch_hashes(self)
        self.exe = fake_executable()
        self.patched = cg.patch_crash_guard(self.exe)

    def changed(self, patched):
        return {i for i in range(len(patched)) if patched[i] != self.exe[i]}

    def test_only_its_places_and_a_header_word_change_and_the_crc_stays(self):
        allowed = set(range(cg.GUARD_CRC_WORD, cg.GUARD_CRC_WORD + 4))
        for address, _old, new in cg.guard_changes():
            offset = tt._elf_offset(self.exe, address, len(new))
            self.assertEqual(self.patched[offset:offset + len(new)], new)
            allowed |= set(range(offset, offset + len(new)))
        self.assertLessEqual(self.changed(self.patched), allowed)
        self.assertEqual(tt.elf_crc(self.patched), tt.elf_crc(self.exe))
        self.assertEqual(cg.patch_crash_guard(self.patched), self.patched)
        self.assertEqual([cg.has_crash_guard(exe) for exe in (self.exe, self.patched, b"", b"\x7fELF", b"MZ" * 99)],
                         [False, True, False, False, False])

    def test_the_search_leads_to_the_routine_and_back(self):
        labels = cg.guard_code()[1]
        jumps = {address: struct.unpack_from("<I", new)[0] for address, _old, new in cg.guard_changes()[1:]}
        self.assertEqual({address: (word >> 26, (word & 0x3FFFFFF) << 2) for address, word in jumps.items()},
                         {cg.SEARCH: (3, labels["guard"]), cg.MONEY_END: (2, labels["total"]),
                          cg.COUNT_END: (2, labels["number"]), cg.COUNTDOWN: (2, labels["left"])})
        self.assertEqual(labels["guard"], cg.ROOM)

    def test_it_shares_no_byte_with_the_other_patches_so_the_order_does_not_matter(self):
        patches = (tt.patch_track_lookup, gt.patch_goal_text, cg.patch_crash_guard)
        changed = [self.changed(patch(self.exe)) for patch in patches]
        self.assertEqual(len(set().union(*changed)), sum(map(len, changed)))
        results = set()
        for order in ((0, 1, 2), (2, 1, 0), (1, 2, 0)):
            exe = self.exe
            for index in order:
                exe = patches[index](exe)
            results.add(exe)
        self.assertEqual(len(results), 1)
        self.assertEqual(tt.elf_crc(results.pop()), tt.elf_crc(self.exe))

    def test_another_executable_is_refused(self):
        for address, _old, new in cg.guard_changes():
            other = bytearray(self.exe)
            other[tt._elf_offset(self.exe, address, len(new)) + 1] ^= 0xFF
            with self.subTest(f"{address:#x}"), self.assertRaisesRegex(ValueError, "not the USA release"):
                cg.patch_crash_guard(bytes(other))
        half = bytearray(self.patched)                                  # patched in part
        half[0x300:0x304] = self.exe[0x300:0x304]
        with self.assertRaisesRegex(ValueError, "not the USA release"):
            cg.patch_crash_guard(bytes(half))
        with self.assertRaisesRegex(ValueError, "not an ELF"):
            cg.patch_crash_guard(b"MZ" + self.exe[2:])


class LevelPatchTests(unittest.TestCase):
    """A level patch made with the crash guard on takes it along: it is the same for every level."""

    def setUp(self):
        patch_hashes(self)
        self.files = dict(game_files(), **{lp.EXECUTABLE: fake_executable()})
        self.guarded = cg.patch_crash_guard(self.files[lp.EXECUTABLE])

    def goals(self, **golds):
        data = self.files[lp.STAGEHED]
        for level, gold in golds.items():
            data = edit(data, row(int(level[1:])) + GOALS, struct.pack("<f", gold))
        return data

    def test_every_level_takes_it_and_one_is_enough_for_the_iso(self):
        both = {lp.STAGEHED: self.goals(n1=3000, n2=4000), lp.EXECUTABLE: self.guarded}
        first = lp.make_patch(self.files, both, "first", levels=[1])
        plain = lp.make_patch(self.files, {lp.STAGEHED: self.goals(n2=4000)}, "second")
        self.assertEqual((first.program, plain.program), ((lp.SHARED_GUARD,), ()))
        self.assertIn("more than 64 vehicles can crash (NOT VALIDATED)", lp.describe(first))
        self.assertNotIn("more than 64", lp.describe(plain))
        self.assertEqual([item["level"] for item in first.levels], [1])
        for patches in ([first, plain], [plain, first], [first, lp.make_patch(self.files, both, "x", levels=[2])]):
            merged, levels = lp.combine(self.files, patches)
            self.assertEqual(merged, both)
            self.assertEqual([item["level"] for item in levels], [1, 2])

    def test_a_level_without_changes_gives_no_patch(self):
        both = {lp.STAGEHED: self.goals(n1=3000), lp.EXECUTABLE: self.guarded}
        with self.assertRaisesRegex(ValueError, "nothing to patch"):
            lp.make_patch(self.files, both, "third", levels=[3])

    def test_it_can_be_the_only_change(self):
        patch = lp.make_patch(self.files, {lp.EXECUTABLE: self.guarded}, "guard")
        self.assertEqual(lp.describe(patch), lp.GUARD_LINE)
        self.assertEqual(lp.combine(self.files, [patch]), ({lp.EXECUTABLE: self.guarded}, ()))

    def test_the_three_patches_of_the_program_are_told_apart(self):
        records = {level: record for level, record, _t, _k in lp._progression(self.files[lp.PRGDATA])}
        moved = edit(self.files[lp.PRGDATA], records[3], struct.pack("<Q", lp.encode_identifier("AS_M1_V1")))
        every = {lp.STAGEHED: self.goals(n1=1_400_000, n2=4000), lp.PRGDATA: moved,
                 lp.EXECUTABLE: tt.patch_track_lookup(gt.patch_goal_text(self.guarded))}
        programs = {level: lp.make_patch(self.files, every, f"level {level}", levels=[level]).program for level in (1, 2, 3)}
        self.assertEqual(programs, {1: (lp.SHARED_GOALS, lp.SHARED_GUARD), 2: (lp.SHARED_GUARD,),
                                    3: (lp.SHARED_LOOKUP, lp.SHARED_GUARD)})
        self.assertEqual(set(lp.make_patch(self.files, every, "all").program),
                         {lp.SHARED_LOOKUP, lp.SHARED_GOALS, lp.SHARED_GUARD})
        broken = edit(every[lp.EXECUTABLE], 0x150, b"\xAA")
        self.assertEqual(lp.program_patches(self.files[lp.EXECUTABLE], broken), ())

    def test_the_file_says_what_it_changes_in_the_program(self):
        patch = lp.make_patch(self.files, {lp.EXECUTABLE: self.guarded}, "guard")
        with tempfile.TemporaryDirectory() as folder:
            path = lp.save_patch(patch, Path(folder) / "guard.b3patch")
            self.assertEqual(lp.load_patch(path).program, (lp.SHARED_GUARD,))
        data = lp.patch_to_dict(patch)
        self.assertEqual(lp.patch_from_dict({**data, "program": []}).program, ())
        older = {name: value for name, value in data.items() if name != "program"}       # made by version 1.2
        self.assertEqual(lp.patch_from_dict(older).program, ())
        with self.assertRaisesRegex(ValueError, "invalid"):
            lp.patch_from_dict({**data, "program": "crash guard"})


if __name__ == "__main__":
    unittest.main()
