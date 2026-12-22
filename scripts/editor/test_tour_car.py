"""The World Tour's car: the routine that opens the garage, the bytes in the stage descriptor, names and level patches.
Fixtures are synthetic: the functions of the game that the routine calls are stood in for here."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import encode_identifier  # noqa: E402
from editor.mips_runner import Cpu  # noqa: E402
from editor.test_level_patch import SECTOR, edit, game_files, row  # noqa: E402
from editor.test_program_patch import whole_executable, whole_hashes  # noqa: E402
from resources import level_patch as lp, tour_car as tc  # noqa: E402

S = tc._SYMBOLS
HIGH = S["HIGH"] << 16
CONTEXT, KIND, SERIES, CHOSEN = HIGH + S["CONTEXT"], HIGH + S["KIND"], HIGH + S["SERIES"], HIGH + S["CONTEXT"] + S["CHOSEN"]
ROW, RECORD, STACK = 0x20000, 0x30000, 0x60000
LEVEL_CAR, PICKED = ("SPRT", "CAR1"), ("SUPR", "CAR9")


class Tour:
    """The routine in memory, with an event picked on the World Tour whose level gives ``car``."""

    def __init__(self, car=LEVEL_CAR, picked=PICKED, crash=True, found=True):
        self.changes = {address: new for address, _old, new in tc.tour_changes()}
        ram = bytearray(HIGH + 0x1000)
        ram[tc.ROOM:tc.ROOM + tc.ROOM_SIZE] = self.changes[tc.ROOM]
        ram[ROW:ROW + tc.CAR_SIZE] = tc.car_bytes(car)
        ram[CHOSEN:CHOSEN + 8] = tc.car_bytes(picked)[8:]
        self.calls = []

        def stub(name, result):
            def called(cpu, a0, a1, _a2):
                self.calls.append((name, a0, a1))
                return result
            return called
        self.cpu = Cpu(ram, {S["IS_CRASH"]: stub("is it a Crash", int(crash)), S["GIVEN_CAR"]: stub("the given car", 0x55),
                             S["ROW"]: stub("its row", ROW if found else 0), S["OPEN"]: stub("open the screen", 0)})
        self.cpu.put32(S["HIGH"] * 0x10000 + S["RECORD"], RECORD)
        self.cpu.put32(KIND, 77)
        self.cpu.put32(SERIES, 88)

    def enter(self, address, *arguments):
        """Goes where the game's code leads from ``address``; what it answers (v0)."""
        target = (struct.unpack_from("<I", self.changes[address])[0] & 0x3FFFFFF) << 2
        saved = list(self.cpu.r[16:24])
        result = self.cpu.call(target, *arguments, sp=STACK)
        assert (self.cpu.r[16:24], self.cpu.r[29]) == (saved, STACK), "a register the game keeps has changed"
        return result


class RoutineTests(unittest.TestCase):
    def test_a_level_with_a_car_starts_at_once(self):
        for options in (dict(), dict(car=("HEVY", "CAR36")), dict(found=False)):
            with self.subTest(**options):
                tour = Tour(**options)
                self.assertEqual((tour.enter(0x3C65F0, CONTEXT), tour.cpu.u32(KIND)), (1, 77))
                self.assertEqual(tour.calls, [("is it a Crash", CONTEXT, 0), ("its row", CONTEXT, RECORD)])

    def test_a_race_goes_on_as_it_did(self):
        tour = Tour(car=tc.GARAGE, crash=False)
        self.assertEqual((tour.enter(0x3C65F0, CONTEXT), tour.cpu.u32(KIND)), (0, 77))

    def test_a_level_without_a_car_opens_the_screen_for_a_crash(self):
        for car in (tc.GARAGE, ("SUPR", ""), ("HEVY", "")):
            with self.subTest(car):
                tour = Tour(car=car)
                self.assertEqual((tour.enter(0x3C65F0, CONTEXT), tour.cpu.u32(KIND)), (0, S["CRASH"]))

    def test_the_heavyweights_have_a_place_on_the_screen(self):
        for category, series in (("HEVY", 6), ("COMP", 0)):                # the others never come here
            tour = Tour()
            tour.cpu.r[16] = encode_identifier(category)                    # s0
            tour.enter(0x3C66EC)
            self.assertEqual((tour.cpu.u32(SERIES), tour.calls[0][0]), (series, "open the screen"))

    def test_the_level_starts_with_the_car_picked_when_it_has_none(self):
        picked = encode_identifier("CAR9")
        for car in (tc.GARAGE, ("SUPR", "")):
            tour = Tour(car=car)
            tour.enter(0x30C8E8, CONTEXT, ROW)
            self.assertEqual((tour.cpu.r[2], tour.calls), (picked, []))
        for options, a1 in ((dict(), ROW), (dict(car=tc.GARAGE), 0), (dict(car=tc.GARAGE, picked=tc.GARAGE), ROW)):
            with self.subTest(options, a1=a1):                              # its own, or what the game does
                tour = Tour(**options)
                self.assertEqual(tour.enter(0x30C8E8, CONTEXT, a1), 0x55)
                self.assertEqual(tour.calls, [("the given car", CONTEXT, a1)])


class CarTests(unittest.TestCase):
    def test_every_car_series_and_the_garage_are_written_and_read_back(self):
        self.assertEqual((len(tc.CARS), len(set(tc.CARS)), {car[0] for car in tc.CARS}), (67, 67, set(tc.SERIES)))
        for car in (*tc.CARS, *((category, "") for category in tc.SERIES), tc.GARAGE):
            raw = b"\xFF" * 8 + tc.car_bytes(car) + b"\xFF" * 8
            self.assertEqual((len(raw), tc.read_car(raw, 8), tc.opens_garage(car)), (32, car, car[1] == ""))

    def test_a_car_the_game_does_not_have_is_refused(self):
        for car in (("COMP", "CAR11"), ("", "CAR1"), ("RACE", ""), ("HSPC", "CAR1")):
            with self.subTest(car), self.assertRaisesRegex(ValueError, "The game has no car"):
                tc.car_bytes(car)

    def test_a_car_is_told_by_its_name_or_by_what_the_player_picks(self):
        names = {("SUPR", "CAR9"): "Example GT"}
        self.assertEqual([tc.car_text(car, names) for car in (("SUPR", "CAR9"), ("SUPR", "CAR8"), ("SUPR", ""), tc.GARAGE,
                                                              ("COMP", ""), ("XRAY", ""))],
                         ["Example GT", "SUPRCAR8", "the player picks one of the super cars, and needs one unlocked",
                          "the player picks any car", "the player picks one of the compact cars",
                          "the player picks one of the xray cars, and needs one unlocked"])
        self.assertEqual([car for car in (("SUPR", "CAR9"), tc.GARAGE, *((series, "") for series in tc.SERIES))
                          if not tc.needs_unlocked(car)], [("SUPR", "CAR9"), tc.GARAGE, ("COMP", "")])

    @staticmethod
    def texts(names, capitals):
        """A GLOBALUS.BIN with the cars' names in their two places."""
        labels = ["X"] * (tc.FIRST_NAME + len(tc.CARS) + 1)
        labels[tc.FIRST_NAME:tc.FIRST_NAME + len(names)] = names
        labels[tc.FIRST_UPPERCASE_NAME:tc.FIRST_UPPERCASE_NAME + len(capitals)] = capitals
        data = bytearray(16 + 4 * len(labels))
        struct.pack_into("<II", data, 8, len(labels), 16)
        for index, label in enumerate(labels):
            struct.pack_into("<I", data, 16 + 4 * index, len(data))
            data += (label + "\0").encode("utf-16le")
        return bytes(data)

    def test_the_names_come_from_the_game_and_only_when_both_lists_agree(self):
        names = [f"Car Number-{n}" for n in range(67)]
        capitals = [f"CAR NUMBER {n}" for n in range(67)]
        read = tc.read_names(self.texts(names, capitals))
        self.assertEqual((len(read), read[("COMP", "CAR1")], read[("HEVY", "CAR10")]), (67, "Car Number-0", "Car Number-66"))
        capitals[5] = "ANOTHER"
        for data in (self.texts(names, capitals), b"", bytes(64), game_files()[lp.GLOBALUS]):
            self.assertEqual(tc.read_names(data), {})


class LevelPatchTests(unittest.TestCase):
    BGD = "TRACKS/EU/C1_V1/GAMEDATA.BGD"

    def setUp(self):
        whole_hashes(self)
        self.files = dict(game_files(), **{lp.EXECUTABLE: whole_executable()})
        self.files = self.cars(n1=("HEVY", "CAR1"), n2=("SPRT", "CAR1"), n3=("COMP", "CAR2"))    # the game's own
        self.open = tc.patch_tour_car(self.files[lp.EXECUTABLE])

    def cars(self, **levels):
        """Every file of the game with ``n1=car``... in the two tables of those levels."""
        files = dict(self.files)
        for level, car in levels.items():
            n, raw = int(level[1:]), tc.car_bytes(car)
            files[lp.STAGEHED] = edit(files[lp.STAGEHED], row(n) + tc.CAR, raw)
            files[self.BGD] = edit(files[self.BGD], SECTOR * n + tc.CAR, raw)
        return files

    def edited(self, executable=None, **levels):
        files = self.cars(**levels)
        return {lp.STAGEHED: files[lp.STAGEHED], self.BGD: files[self.BGD],
                **({} if executable is None else {lp.EXECUTABLE: executable})}

    def test_a_car_of_its_own_needs_no_change_of_the_program(self):
        one = lp.make_patch(self.files, self.edited(n1=("SUPR", "CAR9")), "one")
        self.assertEqual((one.paths(), one.program), ((lp.STAGEHED, self.BGD), ()))
        self.assertEqual([(item["level"], item["tour_car"]) for item in one.levels], [(1, "SUPRCAR9")])
        self.assertEqual(lp.describe(one), "1. Evento 0 (World Tour car: SUPRCAR9)")

    def test_two_levels_go_in_one_iso_with_the_garage_of_one(self):
        one = lp.make_patch(self.files, self.edited(self.open, n1=tc.GARAGE), "one")
        two = lp.make_patch(self.files, self.edited(n2=("HEVY", "CAR3")), "two")
        merged, levels = lp.combine(self.files, [one, two])
        self.assertEqual(merged, self.edited(self.open, n1=tc.GARAGE, n2=("HEVY", "CAR3")))
        self.assertEqual([(item["level"], item["tour_car"]) for item in levels],
                         [(1, "the player picks any car"), (2, "HEVYCAR3")])
        self.assertEqual((one.program, two.program), ((lp.SHARED_GARAGE,), ()))
        again = lp.patch_from_dict(lp.patch_to_dict(one))
        self.assertEqual((again.same_as(one), lp.describe(again)), (True, lp.describe(one)))

    def test_a_patch_of_one_level_takes_the_garage_only_when_it_needs_it(self):
        both = self.edited(self.open, n1=("COMP", ""), n2=("HEVY", "CAR3"))
        self.assertEqual(lp.make_patch(self.files, both, "one", levels=[1]).program, (lp.SHARED_GARAGE,))
        self.assertNotIn(lp.EXECUTABLE, lp.make_patch(self.files, both, "two", levels=[2]).paths())


if __name__ == "__main__":
    unittest.main()
