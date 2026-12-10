"""The two camera paths of a Crash level: the intro (DATA/INTRO.KFS) and the score screen (DATA/AFTER.KFS).

Both files start with a count (u32) and one 16-byte entry per path: u64 key, u32 size, u32
offset. A path's data is at 0x800 + its offset: four words (1, frames, frames * 0x20, x),
then ``frames`` keyframes of 0x20 bytes: a float that never decreases along the path (in
INTRO.KFS it starts at 0 and reads like seconds, the last keyframe at 9 to 18), the camera
point (three floats) at +4 and four words at +0x10. x is 0, or 20.0 in three AFTER.KFS
paths. INTRO.KFS finds a level's path by its event key and AFTER.KFS by its level number
(1-100, as a 12-digit identifier); each AFTER.KFS path passes within 63 units of its
level's pickups. Each file has the 100 paths of the 100 levels. The last path of a file
declares a whole sector, but the file ends right after its data.

In PCSX2, the intro and score cameras of moved levels followed them, on another track
(resources/track_transfer.py) and at another junction of the same track. Only the points
move: the four words of a keyframe are not understood (they are not the streaming section
of the point), so they stay, and a path keeps the shape it had at the old place.
"""
from __future__ import annotations

from pathlib import Path
import struct

from editor.catalog import encode_identifier

INTRO = "DATA/INTRO.KFS"      # relative to the game root, as in an export
AFTER = "DATA/AFTER.KFS"
CAMERA_DATA = 0x800           # an entry's data is at 0x800 + its offset
FRAME = 0x20


def after_key(level: int) -> int:
    """The AFTER.KFS key of a level (1-100): its number as a 12-digit identifier."""
    if not 1 <= level <= 100:
        raise ValueError("Level numbers run from 1 to 100.")
    return encode_identifier(f"{level:012d}")


def _frames(kfs: bytes, key: int) -> tuple[int, int]:
    """(start of the data, number of keyframes) of the path of ``key``."""
    count = struct.unpack_from("<I", kfs, 0)[0] if len(kfs) >= 4 else 0
    if 8 + 16 * count > min(len(kfs), CAMERA_DATA):
        raise ValueError("The camera file is not in the researched layout.")
    for index in range(count):
        entry_key, size, offset = struct.unpack_from("<QII", kfs, 8 + 16 * index)
        if entry_key != key:
            continue
        chunk = CAMERA_DATA + offset
        one, frames, length = struct.unpack_from("<3I", kfs, chunk) if chunk + 0x10 <= len(kfs) else (0,) * 3
        if (one != 1 or not frames or length != FRAME * frames or 0x10 + length > size
                or chunk + 0x10 + length > len(kfs)):
            raise ValueError("The camera path of this level is not in the researched layout.")
        return chunk + 0x10, frames
    raise ValueError("The camera file has no path for this level.")


def points(kfs: bytes, key: int) -> list[tuple[float, float, float]]:
    """The camera points of the path of ``key``, in order."""
    start, frames = _frames(kfs, key)
    return [struct.unpack_from("<3f", kfs, start + FRAME * frame + 4) for frame in range(frames)]


def move_camera(kfs: bytes, key: int, mover) -> bytes:
    """A camera file (INTRO.KFS by event key, AFTER.KFS by ``after_key``) with the keyframes
    of ``key`` moved like the level (``mover`` from resources/relocate.py; positions only)."""
    start, frames = _frames(kfs, key)
    data = bytearray(kfs)
    for frame in range(frames):
        at = start + FRAME * frame + 4
        struct.pack_into("<3f", data, at, *mover.point(struct.unpack_from("<3f", kfs, at)))
    return bytes(data)


def move_level_cameras(root: Path, event_key: str, level: int, movers, files: dict | None = None) -> dict:
    """INTRO.KFS and AFTER.KFS (relative path -> bytes) with the level's two paths moved by
    each of ``movers`` in turn. ``files`` holds versions already edited for other levels;
    the game folder gives the rest."""
    result = {}
    for rel, key in ((INTRO, encode_identifier(event_key)), (AFTER, after_key(level))):
        data = files[rel] if files and rel in files else (Path(root) / rel).read_bytes()
        try:
            for mover in movers:
                data = move_camera(data, key, mover)
        except ValueError as exc:
            raise ValueError(f"{Path(rel).name}: {exc}") from exc
        result[rel] = data
    return result
