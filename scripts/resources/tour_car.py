"""The car a Crash level gives the player on the World Tour (its garage is experimental).

In Single Event and with two players the player picks the car. On the World Tour the level brings one: the first racer
of its stage descriptor, a category and a model (16 bytes, the same in the level's row of STAGEHED.BIN and in the copy
in the track's GAMEDATA.BGD). Another car there needs nothing else; it does not have to be unlocked, as the game's own
levels show from the first one on.

The races leave the model out to let the player choose among a category, on the car screen. For a Crash level the game
never opens that screen. ``patch_tour_car`` changes the program so that it does when the level has no model: with a
category, that series only ("Select a super car"); with neither, the whole garage. The car chosen is then the one the
level starts with. The screen is the game's own: a car the player has not unlocked shows as a question mark with what
unlocks it, and cannot be chosen. The patch is the same for every level, and one with a car of its own starts at once
as before.

A level with a series only is closed to a player who has no car of it (needs_unlocked): the user saw it with a profile
that had no super car.

ASSUMPTION A-0008, confirmed by the user's play test (21/12/2026, PCSX2): with the patch the World Tour opens the
garage for such a level. In a hidden PCSX2: the whole garage and five of the seven series, the colour, Back, Retry, the
results and the replay, and the next level with its own car. Not tried on a real console.
"""
from __future__ import annotations

import struct

from editor.catalog import decode_identifier, encode_identifier
from resources.crash_events import read_label
from resources.program_patch import apply_changes, code_changes, has_changes
from resources.track_transfer import EXECUTABLE

CAR, CAR_SIZE = 0x00, 0x10                   # in the stage descriptor: the first racer's category and model
SERIES = {"COMP": "Compact", "MSCL": "Muscle", "CUPE": "Coupe", "SPRT": "Sports", "SUPR": "Super", "HSPC": "Special",
          "HEVY": "Heavyweight"}             # in the order of the car screen
# The 67 cars, in the order of the game's table (0x4CCF80), which its texts and the unlocked cars follow.
CARS = (*((series, f"CAR{n}") for series in ("COMP", "MSCL", "CUPE", "SPRT", "SUPR") for n in range(1, 11)),
        *(("HSPC", f"CAR{n}") for n in range(20, 24)), ("HEVY", "CAR36"), ("HSPC", "CAR24"), ("HSPC", "CAR25"),
        *(("HEVY", f"CAR{n}") for n in range(1, 11)))
GARAGE = ("", "")
FIRST_SERIES = "COMP"                        # a new profile has its first three cars, and no other car (needs_unlocked)
FIRST_UPPERCASE_NAME, FIRST_NAME = 0x626, 0x669        # of the cars' names in GLOBALUS.BIN
TOUR_CRC_WORD = 0xEC                         # a word of the ELF's unused header bytes (program_patch.py)

ROOM, ROOM_SIZE = 0x2398E8, 0xB8             # unused functions of the network library
_HEAVY = encode_identifier("HEVY")
_SYMBOLS = {
    "HIGH": 0x1E9, "CONTEXT": 0xB0, "RECORD": 0x1DC,   # the World Tour's data at 0x1E900B0, the event picked
    "KIND": 0xB8, "CRASH": 3,                # the kind of event: the car screen shows the heavyweights for a Crash
    "CHOSEN": 0x80,                          # from the context: the car picked on the car screen
    "SERIES": 0xEC, "HEAVYWEIGHTS": 6,       # the series the car screen shows
    "MODEL": 8, "IS_CRASH": 0x3A7000, "ROW": 0x30CE20, "GIVEN_CAR": 0x30CA10, "OPEN": 0x3C6754,
    "HEAVY_1": _HEAVY >> 48, "HEAVY_2": _HEAVY >> 32 & 0xFFFF, "HEAVY_3": _HEAVY >> 16 & 0xFFFF,
}
_ROUTINE = """
        # An event was picked on the World Tour. v0 = 1: it starts at once, as every Crash level of the
        # game does; 0: the game goes on to its car screen, as for a race.
start:  addiu sp, sp, -0x10
        sd    ra, 0(sp)
        jal   IS_CRASH
        nop
        beqz  v0, leave
        lui   a0, HIGH
        lw    a1, RECORD(a0)
        jal   ROW
        addiu a0, a0, CONTEXT
        beqz  v0, once
        nop
        ld    v1, MODEL(v0)
        bnez  v1, once
        lui   a0, HIGH
        li    v1, CRASH
        sw    v1, KIND(a0)
        b     leave
        move  v0, zero
once:   li    v0, 1
leave:  ld    ra, 0(sp)
        jr    ra
        addiu sp, sp, 0x10

        # The game knows the numbers of the other series; s0 is the level's category.
series: lui   v1, HEAVY_1
        ori   v1, v1, HEAVY_2
        dsll32 v1, v1, 0
        lui   v0, HEAVY_3
        or    v1, v1, v0
        lui   v0, HIGH
        bne   s0, v1, open
        move  v1, zero
        li    v1, HEAVYWEIGHTS
open:   j     OPEN
        sw    v1, SERIES(v0)

        # The level starts: a1 is its row, a0 the context. The car picked, when it has none of its own.
car:    beqz  a1, own
        nop
        ld    v0, MODEL(a1)
        bnez  v0, own
        nop
        ld    v0, CHOSEN(a0)
        beqz  v0, own
        nop
        jr    ra
        nop
own:    j     GIVEN_CAR
        nop
"""
_PLACES = (
    (0x3C65F0, "jal 0x3A7000", "jal start"),
    (0x3C66EC, "lui v1, 0x5B55\n lui v0, 0x4400", "j series\n nop"),     # the compact series, for any it does not know
    (0x30C8E8, "jal 0x30CA10", "jal car"),
)
ROOM_SHA256 = "3832c2ef0d047dacce4b5bb00d69c7a7d3e4448c31779ca543b93ae88ec2b85c"     # the unused functions' original bytes


def tour_changes() -> list:
    """(address, original code or None, new code) of every place the patch writes to."""
    return code_changes(ROOM, ROOM_SIZE, _ROUTINE, _PLACES, _SYMBOLS)


def has_tour_car(exe: bytes) -> bool:
    """Whether ``exe`` already has the patch."""
    return has_changes(exe, tour_changes())


def patch_tour_car(exe: bytes, *, original_sha256: str | None = None) -> bytes:
    """``exe`` (SLUS_210.50) opening the car screen for a World Tour level with no car (unchanged when it already
    does) and its CRC kept. ASSUMPTION A-0008."""
    return apply_changes(exe, tour_changes(), room_sha256=original_sha256 or ROOM_SHA256, crc_word=TOUR_CRC_WORD,
                         what="the World Tour garage's patch")


def read_car(data: bytes, descriptor: int) -> tuple:
    """(category, model) of the World Tour's car in the stage descriptor at ``descriptor``: ("COMP", "CAR1"), a series
    alone ("COMP", "") or GARAGE."""
    return tuple(decode_identifier(value) if value else "" for value in struct.unpack_from("<2Q", data, descriptor + CAR))


def car_bytes(car) -> bytes:
    """The 16 bytes of a car, a series or the garage in a stage descriptor."""
    category, model = car
    if tuple(car) not in CARS and not (model == "" and (category in SERIES or category == "")):
        raise ValueError(f"The game has no car {category} {model}.".rstrip())
    return struct.pack("<2Q", *(encode_identifier(part) if part else 0 for part in (category, model)))


def opens_garage(car) -> bool:
    """Whether a level with this car needs the patch: the player picks the car."""
    return not car[1]


def needs_unlocked(car) -> bool:
    """Whether the World Tour starts a level with this car only for a player who has unlocked a car of its series.
    The three first cars of a series come with its first race on the World Tour, that of the compact cars from the
    start, and the special and the heavy ones later still (FUN_00137fe0, with its table at 0x4CD4D0)."""
    category, model = car
    return not model and category not in ("", FIRST_SERIES)


def car_text(car, names) -> str:
    """A car's own name (``names``: read_names) with its series, or what the player picks among."""
    category, model = car
    if model:
        return names.get((category, model)) or f"{category}{model}"
    if not category:
        return "the player picks any car"
    return (f"the player picks one of the {SERIES.get(category, category).lower()} cars"
            + (", and needs one unlocked" if needs_unlocked(car) else ""))


def read_names(globalus: bytes) -> dict:
    """The game's own names of the 67 cars, from GLOBALUS.BIN; {} when its texts are not the USA release's."""
    try:
        names = [read_label(globalus, FIRST_NAME + n) for n in range(len(CARS))]
        capitals = [read_label(globalus, FIRST_UPPERCASE_NAME + n) for n in range(len(CARS))]
    except (ValueError, struct.error, UnicodeDecodeError):
        return {}
    def letters(text):                       # "Heavy Pickup" is "HEAVY PICK-UP" in capitals
        return "".join(filter(str.isalnum, text.upper()))
    if [letters(name) for name in names] != [letters(name) for name in capitals]:
        return {}
    return {car: name.strip() for car, name in zip(CARS, names)}


__all__ = ["CAR", "CARS", "CAR_SIZE", "EXECUTABLE", "GARAGE", "SERIES", "TOUR_CRC_WORD", "car_bytes", "car_text",
           "has_tour_car", "needs_unlocked", "opens_garage", "patch_tour_car", "read_car", "read_names", "tour_changes"]
