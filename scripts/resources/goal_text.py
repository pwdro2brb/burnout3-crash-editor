"""Goals above $999,999 (experimental).

The briefing before a Crash event (FUN_0039c570) writes each medal's goal into a text of its
own, taken from a pool of 3,072 characters: 10 characters each, gold, silver and bronze one
after the other. "$999,999" and its end mark take 9. "$1,400,000" takes 11: its end mark falls on
the first character of the next medal's text, which the game writes afterwards, so the two read
as one ("$1,400,000$850,000", seen in the game). ``patch_goal_text`` gives each goal 12
characters by changing the number in one instruction, and keeps PCSX2's CRC of the executable
with a header word of its own, so that this patch and the track lookup's (track_transfer.py)
change no byte in common and level patches with either go together.

Only the texts need this. The game compares the score with the goals as whole numbers
(FUN_0014e7e0, FUN_00155a40), and the briefing is the only code found that writes the goals of a
Crash event as text. Some languages put the sign after the number and a space between them
("9,999,999 $"): the longest text is then 11 characters and its end mark, which 12 still hold.

ASSUMPTION A-0005, confirmed by the user's play test (18/12/2026, PCSX2): with 12 characters the
briefing shows goals of seven digits right ($1,400,000 / $850,000 / $550,000 and $9,999,999).
So does the World Tour's, and beating a gold of $2,000,000 there gives the medal (19/12/2026).
Without the patch the goals still count.
"""
from __future__ import annotations

import struct

from resources.track_transfer import EXECUTABLE, _crc_word, _elf_offset

MAX_GOAL = 999_999            # "$999,999" fits the game's own 10 characters
MAX_BIG_GOAL = 9_999_999      # experimental: "$9,999,999" fits the patched 12
HIGHEST_ORIGINAL = 850_000    # the highest gold of the 100 original events (T-boned)
GOAL_TEXT = 0x39CA24          # addiu a1,zero,10: the characters of each goal's text in the briefing
TEXT_POOL, MONEY_TEXT = 0x3B88E0, 0x3B8840   # the pool's allocator and the money writer it is followed by
ORIGINAL_ROOM, WIDE_ROOM = 10, 12
GOAL_CRC_WORD = 0xF8          # a word of the ELF's unused header bytes, next to the track lookup's


def _room(characters: int) -> int:
    return 0x24050000 | characters            # addiu a1,zero,characters


def _jal(address: int) -> int:
    return 0x0C000000 | address >> 2


def patch_goal_text(exe: bytes) -> bytes:
    """``exe`` (SLUS_210.50) with 12 characters for each goal in the briefing (unchanged when it
    already has them) and its CRC kept. ASSUMPTION A-0005."""
    start = GOAL_TEXT - 4
    offset = _elf_offset(exe, start, 0x24)
    words = struct.unpack_from("<9I", exe, offset)
    if words[2] != _jal(TEXT_POOL) or words[8] != _jal(MONEY_TEXT) or words[1] not in (
            _room(ORIGINAL_ROOM), _room(WIDE_ROOM)):
        raise ValueError("The executable is not the USA release the goals' text patch was made for.")
    if words[1] == _room(WIDE_ROOM):
        return exe
    word = _crc_word(exe, GOAL_CRC_WORD)
    patched = bytearray(exe)
    struct.pack_into("<I", patched, offset + 4, _room(WIDE_ROOM))
    struct.pack_into("<I", patched, word, struct.unpack_from("<I", exe, word)[0] ^ words[1] ^ _room(WIDE_ROOM))
    return bytes(patched)


def big_goals(thresholds) -> bool:
    """Whether a level's goals need the patched text."""
    return max(thresholds) > MAX_GOAL


__all__ = ["EXECUTABLE", "GOAL_CRC_WORD", "GOAL_TEXT", "HIGHEST_ORIGINAL", "MAX_BIG_GOAL", "MAX_GOAL",
           "big_goals", "patch_goal_text"]
