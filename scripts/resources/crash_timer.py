"""How long a Crash level lasts, level by level (experimental).

The game gives every Crash level the same time: 30 seconds to hit something (FUN_003933e0) and, from the crash on, 15
seconds until the score is counted, 17 with two players (FUN_001af450, in two places). The numbers stand in its code
and no level has its own. The screen shows only the last five seconds, so nothing on it changes with other times.

``write_times`` keeps a level's own times in 16 bytes of its start grid (resource 0) that are zero in all 100 levels:
they lie in a table of the races, after its last entry. ``patch_crash_timer`` changes the program so that it looks for
them there when it sets the two clocks; a level without them (every level of the game) keeps the game's times, and the
second player still brings two more seconds. The patch is the same for every level.

ASSUMPTION A-0007, confirmed by the user's play test (21/12/2026, PCSX2): with the patch a level lasts as long as its
bytes say. In a hidden PCSX2, with 12 seconds to crash the event ended after 12.0, with 40 after the crash it ended
40.0 after it, and Retry and the replay went on working. Not tried on a real console.
"""
from __future__ import annotations

import struct

from resources.event_places import event_resources
from resources.program_patch import apply_changes, code_changes, has_changes
from resources.track_transfer import EXECUTABLE

RUN, AFTER, SECOND_PLAYER = 30, 15, 2        # the game's own: seconds to crash, after it, and more with two players
GAME_TIMES = (RUN, AFTER)
MIN_TIME, MAX_TIME = 5, 300                  # what the editor takes
TIMES, TIMES_SIZE = 0x3C0, 0x10              # in resource 0: a mark, to crash, after it with one player, with two
MARK = int.from_bytes(b"TIME", "little")
TIMER_CRC_WORD = 0xF0                        # a word of the ELF's unused header bytes (program_patch.py)

ROOM, ROOM_SIZE = 0x2399A0, 0xB0             # unused functions of the network library
_SYMBOLS = {
    "GRID": 0x64870C,                        # where the level's resource 0 is in memory
    "TIMES": TIMES, "MARK_HIGH": MARK >> 16, "MARK_LOW": MARK & 0xFFFF,
    "TO_CRASH": 4, "ONE": 8, "TWO": 12,      # from the mark
    "SET_UP": 0x395970, "TWO_PLAYERS": 0x131CA0,       # the calls whose places the routine takes
}
_ROUTINE = """
        # Before the start: t0 goes out with the seconds to hit something (30.0 is 0x41F00000).
run:    addiu sp, sp, -0x10
        sd    ra, 0(sp)
        jal   SET_UP
        nop
        jal   times
        nop
        beqz  v0, ready
        lui   t0, 0x41F0
        lw    t0, TO_CRASH(v0)
ready:  ld    ra, 0(sp)
        jr    ra
        addiu sp, sp, 0x10

        # At the crash: v1 goes out with the seconds left, 15.0 or, with two players, 17.0 in the game.
        # v0 = 1 leads the game past its own numbers.
left:   addiu sp, sp, -0x10
        sd    ra, 0(sp)
        jal   TWO_PLAYERS
        nop
        move  t0, v0
        jal   times
        nop
        beqz  t0, alone
        nop
        beqz  v0, known
        lui   v1, 0x4188
        b     known
        lw    v1, TWO(v0)
alone:  beqz  v0, known
        lui   v1, 0x4170
        lw    v1, ONE(v0)
known:  ld    ra, 0(sp)
        li    v0, 1
        jr    ra
        addiu sp, sp, 0x10

        # v0: where the level's own times are, or 0 when it has none.
times:  la    v0, GRID
        lw    v0, 0(v0)
        beqz  v0, found
        lui   v1, MARK_HIGH
        ori   v1, v1, MARK_LOW
        lw    t1, TIMES(v0)
        beq   t1, v1, found
        addiu v0, v0, TIMES
        move  v0, zero
found:  jr    ra
        nop
"""
_PLACES = (
    (0x3933E8, "jal 0x395970", "jal run"),
    (0x3933F8, "lui t0, 0x41F0", "nop"),
    (0x1B0808, "jal 0x131CA0", "jal left"),
    (0x1B0818, "lui v1, 0x4188", "nop"),
    (0x1B0DB0, "jal 0x131CA0", "jal left"),
    (0x1B0DC0, "lui v1, 0x4188", "nop"),
)
ROOM_SHA256 = "f845c81002aa967a6046aa40643418648d72ce0e3c06b10ff4a8b5cd3ccd5a23"     # the unused functions' original bytes


def timer_changes() -> list:
    """(address, original code or None, new code) of every place the patch writes to."""
    return code_changes(ROOM, ROOM_SIZE, _ROUTINE, _PLACES, _SYMBOLS)


def has_crash_timer(exe: bytes) -> bool:
    """Whether ``exe`` already has the patch."""
    return has_changes(exe, timer_changes())


def patch_crash_timer(exe: bytes, *, original_sha256: str | None = None) -> bytes:
    """``exe`` (SLUS_210.50) reading each level's own times (unchanged when it already does) and its CRC kept.
    ASSUMPTION A-0007."""
    return apply_changes(exe, timer_changes(), room_sha256=original_sha256 or ROOM_SHA256, crc_word=TIMER_CRC_WORD,
                         what="the crash timer's patch")


def _place(data: bytes, descriptor: int) -> int:
    size, offset = event_resources(data, descriptor)[0]
    if size < TIMES + TIMES_SIZE or offset + size > len(data):
        raise ValueError("The event's start grid (resource 0) is too small for its times.")
    return offset + TIMES


def read_times(data: bytes, descriptor: int) -> tuple:
    """(seconds to hit something, seconds after the crash) of the level whose descriptor is at ``descriptor`` in a
    track file. GAME_TIMES when it has none of its own."""
    mark, run, after, _two = struct.unpack_from("<I3f", data, _place(data, descriptor))
    if mark != MARK:
        return GAME_TIMES
    return tuple(int(value) if value == int(value) else value for value in (run, after))


def write_times(data: bytes, descriptor: int, times) -> bytes:
    """The track file with the level's own times; GAME_TIMES take away what it had, so that it needs no patch."""
    run, after = times
    if any(type(value) is not int or not MIN_TIME <= value <= MAX_TIME for value in (run, after)):
        raise ValueError(f"Use whole seconds from {MIN_TIME} to {MAX_TIME} for a level's times.")
    place = _place(data, descriptor)
    before = data[place:place + TIMES_SIZE]
    if before != bytes(TIMES_SIZE) and struct.unpack_from("<I", before)[0] != MARK:
        raise ValueError("The place of the level's times in its start grid is not empty.")
    raw = bytes(TIMES_SIZE) if tuple(times) == GAME_TIMES else struct.pack("<I3f", MARK, run, after, after + SECOND_PLAYER)
    return data[:place] + raw + data[place + TIMES_SIZE:]


__all__ = ["AFTER", "EXECUTABLE", "GAME_TIMES", "MAX_TIME", "MIN_TIME", "RUN", "TIMER_CRC_WORD", "has_crash_timer",
           "patch_crash_timer", "read_times", "timer_changes", "write_times"]
