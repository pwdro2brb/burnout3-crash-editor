"""What the editor's patches of the game's executable have in common (crash_guard.py, crash_timer.py, tour_car.py).

A patch is a list of changes: (address, the code that was there, the new code). The first one is the room of its
routine, some functions of the game's network library that nothing calls; what was there is known by its SHA-256
only, so that no code of the game is kept here. The others are the places in the game's code that lead to the routine.

PCSX2 finds a game's cheats and patches by a CRC of its executable: the XOR of its words. Each patch undoes what it did
to it in a word of its own among the unused bytes of the ELF's header, so that patches made on their own share no byte
and can go into one disc (level_patch.py).
"""
from __future__ import annotations

import hashlib
import struct

from resources.mips import assemble
from resources.track_transfer import _crc_word, _elf_offset


def code_changes(room: int, size: int, routine: str, places, symbols=None) -> list:
    """The changes of ``routine`` (mips.py), written at ``room`` (``size`` bytes of it, the rest cleared), and of
    ``places``: (address, the instructions there, the new ones), which may name the routine's labels."""
    code, labels = assemble(routine, room, symbols)
    if len(code) > size:
        raise ValueError("The routine does not fit the unused functions.")
    return [(room, None, code + bytes(size - len(code))),
            *((address, assemble(before, address)[0], assemble(after, address, labels)[0])
              for address, before, after in places)]


def _places(exe: bytes, changes) -> list:
    """(file offset, original code or None, new code) of every change, in ``exe``."""
    return [(_elf_offset(exe, address, len(new)), old, new) for address, old, new in changes]


def has_changes(exe: bytes, changes) -> bool:
    """Whether ``exe`` already holds every one of ``changes``."""
    try:
        return all(exe[offset:offset + len(new)] == new for offset, _old, new in _places(exe, changes))
    except (ValueError, struct.error):      # not the game's executable
        return False


def apply_changes(exe: bytes, changes, *, room_sha256: str, crc_word: int, what: str) -> bytes:
    """``exe`` with ``changes`` (unchanged when it already has them) and its CRC kept in the header word
    ``crc_word``. Refuses an executable whose code at those places is not the original one; ``what`` names the patch."""
    if has_changes(exe, changes):
        return exe
    places = _places(exe, changes)
    current = [exe[offset:offset + len(new)] for offset, _old, new in places]
    room, *rest = current
    if hashlib.sha256(room).hexdigest() != room_sha256 or rest != [old for _offset, old, _new in places[1:]]:
        raise ValueError(f"The executable is not the USA release {what} was made for.")
    if any(offset % 4 for offset, _old, _new in places):
        raise ValueError(f"The places of {what} are not word-aligned in the executable.")
    word = _crc_word(exe, crc_word)
    patched, change = bytearray(exe), 0
    for (offset, _old, new), before in zip(places, current):
        patched[offset:offset + len(new)] = new
        for (a,), (b,) in zip(struct.iter_unpack("<I", before), struct.iter_unpack("<I", new)):
            change ^= a ^ b
    struct.pack_into("<I", patched, word, struct.unpack_from("<I", exe, word)[0] ^ change)
    return bytes(patched)
