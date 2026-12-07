"""Put a Crash level on a track that has no Crash events (research prototype: NOT VALIDATED).

Status: in PCSX2, Trailer Trash on US_P1_V1 and Marina Mayhem on US_M1_V1, built with these
functions, loaded and played to the results, and an offline single race on the edited track
still ran. ASSUMPTION A-0001 below is still open for the other offline modes and the user has
not played it, so the editor does not offer it yet.

How the game finds a Crash event (USA executable): the progression record of a slot
(PRGDATA.BIN) holds the pair (track, key). The track names the folder whose
``Gamedata.bgd`` is opened, and the key is looked up among the stage keys at the start of
that file (``+0x8``, count ``+0x260``); the stage descriptor at the matching pointer
(``+0x198``) is read (FUN_003bab10, FUN_0014f050). STAGEHED.BIN repeats the pair in the
slot's row. So moving a slot to another track means: a stage with the slot's key in that
track's file, and the new track in both pairs.

A track without Crash events has only race stages and no free sectors, so the level takes
the place of the online single-race stage (header key ``ONSGRCF``), whose traffic block is
its own on most of these tracks. ASSUMPTION A-0001: offline play never loads that stage.

The stage gets the level's own descriptor fields (racer table, goals, Crashbreaker count,
one car, one lap) and two new resources in the room of its old traffic block:

* a **Crash traffic block** (resource 1) built from the race block of the same track
  (``crash_block``): the track's own traffic sources, junction table (``+0x44``) and the
  ``+0xAC`` list; the first wave lists every source lane with the race speeds but no
  ambient traffic (its spawn rates are zero and its spawn lists empty, as in all 100 Crash
  events), the race-only tables are empty, and the model lists are the level's. The
  level's waves are then placed on the track's roads around the chosen junction
  (resources/relocate.py with ``new_roads``/``new_schedule``);
* the level's **resource 0** (start, pickups, ramps, race gates) in the last sector,
  moved to the new place.

The level's two cameras move the same way: the intro (DATA/INTRO.KFS, found by the event
key) and a second camera path in DATA/AFTER.KFS, found by the level number (1-100, as a
12-digit identifier; each of its 100 paths passes within 63 units of its level's pickups).
Only positions move: the integers of each keyframe are not understood, so they stay.
"""
from __future__ import annotations

from dataclasses import dataclass
import struct

from editor.catalog import encode_identifier
from resources.traffic_waves import TRAM_TYPE

SECTOR = 0x800
HEADER_KEYS = 0x8
STAGE_POINTERS = 0x198
DIRECTORY = 0x260
RESOURCE_PAIRS = 0x3BC
STAGE_PAIR = 0x390
STAGE_FIELDS = (0x3A0, 0x3BC)   # goals, Crashbreaker count, cars, laps
RACER_TABLE = 0x390             # six 0x98-byte racer entries at the start of a descriptor
STAGEHED_TABLE, STAGEHED_STRIDE = 0x278, 0x3E0
HOST_KEY = "ONSGRCF"            # ASSUMPTION A-0001: the online single-race stage is not used offline
BLOCK_VERSION = 8
BLOCK_HEADER = 0xC0
WAVE_SIZE = 0x58
CRASH_FLAGS = 7                 # +0xB4 in 77 of the 100 Crash blocks: no header models (races: 2 or 3)
GROUP_RECORD = struct.Struct("<Q4I")
GROUP_AUX = (100, 0, 1, 0)
PHYSICAL_ORDER = (0, 1, 3, 4, 2, 5)
GATES = 0x1E0                   # resource 0: four 0x20-byte race gates (point, radius, direction)
CAMERA_DATA = 0x800             # INTRO.KFS and AFTER.KFS: an entry's data is at 0x800 + its offset


def _u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def directory(bgd: bytes) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """(stage keys, descriptor offsets) of a track file."""
    if len(bgd) < 0x3000 or _u32(bgd, 0) != 9:
        raise ValueError("Incompatible track file header.")
    count = _u32(bgd, DIRECTORY)
    if not 1 <= count <= (STAGE_POINTERS - HEADER_KEYS) // 8:
        raise ValueError("The track file lists an invalid number of stages.")
    return (struct.unpack_from(f"<{count}Q", bgd, HEADER_KEYS),
            struct.unpack_from(f"<{count}I", bgd, STAGE_POINTERS))


def resources(bgd: bytes, descriptor: int) -> list[tuple[int, int]]:
    """(size, offset) of the four resources of a stage."""
    return [struct.unpack_from("<2I", bgd, descriptor + RESOURCE_PAIRS + 8 * r) for r in range(4)]


@dataclass(frozen=True)
class Host:
    """The stage that will hold the level: its place in the directory, descriptor and old traffic block."""
    index: int
    descriptor: int
    block: int
    room: int

    @property
    def grid_offset(self) -> int:
        return self.block + self.room - SECTOR


def find_host(bgd: bytes) -> Host:
    """The online race stage, if its traffic block is its own (no other resource overlaps it)."""
    keys, pointers = directory(bgd)
    wanted = encode_identifier(HOST_KEY)  # ASSUMPTION A-0001
    if wanted not in keys:
        raise ValueError("This track has no online race stage for the level to take.")
    ranges = [(i, r, off, off + size) for i, p in enumerate(pointers)
              for r, (size, off) in enumerate(resources(bgd, p))]
    for index, key in enumerate(keys):
        if key != wanted:
            continue
        size, offset = resources(bgd, pointers[index])[1]
        if size < 2 * SECTOR or offset % SECTOR or offset + size > len(bgd):
            continue
        shared = [x for x in ranges if (x[0], x[1]) != (index, 1) and x[2] < offset + size and offset < x[3]]
        if not shared:
            return Host(index, pointers[index], offset, size)
    raise ValueError("This track has no stage the level can take: its online race stage shares its traffic "
                     "block with another stage.")


def check_level(level_bgd: bytes, event_offset: int, schedule) -> None:
    """Refuse a level that needs what ``crash_block`` does not carry: header models or trams."""
    if (_u32(level_bgd, event_offset + 0xB4) != CRASH_FLAGS
            or any(level_bgd[event_offset:event_offset + 0x28])):
        raise ValueError("This level loads extra models in its traffic block header (like a tram), which "
                         "moving it to another track does not carry yet.")
    if any(v.kind == TRAM_TYPE for wave in schedule.waves for lane in wave.lanes for v in lane.vehicles):
        raise ValueError("This level has trams, which moving it to another track does not carry yet.")


class _Writer:
    def __init__(self, size: int):
        self.data = bytearray(size)
        self.end = BLOCK_HEADER

    def put(self, raw: bytes, align: int = 16) -> int:
        start = (self.end + align - 1) & ~(align - 1)
        if start + len(raw) > len(self.data):
            raise ValueError("The track's traffic tables do not fit in the room of its online race stage.")
        self.data[start:start + len(raw)] = raw
        self.end = start + len(raw)
        return start


def crash_block(race: bytes, models, size: int) -> bytes:
    """A Crash traffic block of ``size`` bytes for the track of the race block ``race``.

    It keeps the track's traffic sources (their flags cleared, as in every Crash event),
    the ``+0x44`` table and the ``+0xAC`` list, and one wave that lists every source lane
    with the race speeds and the race ``+0x28`` records but no ambient traffic and no
    lanes. ``models`` are the six model lists to load. Everything else is empty.
    """
    if len(race) < BLOCK_HEADER or _u32(race, 0x28) != BLOCK_VERSION:
        raise ValueError("Unsupported traffic block version.")
    if len(models) != 6:
        raise ValueError("Give the six model lists.")
    w = _Writer(size)
    head = bytearray(race[:BLOCK_HEADER])
    head[0x00:0x28] = bytes(0x28)   # no header models (trams and the like)
    empty = BLOCK_HEADER            # any in-block offset is valid for an empty array

    def copy(pointer, count, stride, align=16):
        return w.put(bytes(race[pointer:pointer + count * stride]), align) if count else empty

    sources, count = _u32(race, 0x3C), _u32(race, 0x40)
    entries = []
    for index in range(count):
        paths, offsets, lanes, _flags = struct.unpack_from("<4I", race, sources + 16 * index)
        if not 1 <= lanes <= 4:
            raise ValueError("A traffic source of the race block has an unexpected lane count.")
        entries.append(struct.pack("<4I", copy(paths, lanes, 4), copy(offsets, lanes, 4), lanes, 0))
    struct.pack_into("<2I", head, 0x3C, w.put(b"".join(entries)), count)
    struct.pack_into("<2I", head, 0x44, copy(_u32(race, 0x44), _u32(race, 0x48), 8), _u32(race, 0x48))

    wave = race[_u32(race, 0x4C):_u32(race, 0x4C) + WAVE_SIZE]
    speeds, rates, spawns = (_u32(wave, 0x40), _u32(wave, 0x44), _u32(wave, 0x48))
    records = wave[0x54]
    fresh = bytearray(WAVE_SIZE)
    values = copy(_u32(wave, 0x04), speeds, 4)
    speed_sources, speed_slots = copy(_u32(wave, 0x08), speeds, 1), copy(_u32(wave, 0x0C), speeds, 1)
    rate_table = w.put(bytes(rates * 0x1C)) if rates else empty          # no ambient traffic
    rate_sources, rate_slots = copy(_u32(wave, 0x14), rates, 1), copy(_u32(wave, 0x18), rates, 1)
    spawn_table = w.put(bytes(spawns * 0x14)) if spawns else empty
    for item in range(spawns):                                           # three equal offsets, no counts
        struct.pack_into("<5I", w.data, spawn_table + item * 0x14, spawn_table, spawn_table, spawn_table, 0, 0)
    spawn_sources, spawn_slots = copy(_u32(wave, 0x20), spawns, 1), copy(_u32(wave, 0x24), spawns, 1)
    record_table, record_index = copy(_u32(wave, 0x28), records, 0x48), copy(_u32(wave, 0x2C), records, 1)
    struct.pack_into("<14I", fresh, 0x00, empty, values, speed_sources, speed_slots, rate_table, rate_sources,
                     rate_slots, spawn_table, spawn_sources, spawn_slots, record_table, record_index, empty, empty)
    struct.pack_into("<2I", fresh, 0x38, empty, 0)
    struct.pack_into("<3If", fresh, 0x40, speeds, rates, spawns, 0.0)
    fresh[0x54] = records
    struct.pack_into("<2I", head, 0x4C, w.put(bytes(fresh)), 1)

    for group in PHYSICAL_ORDER:
        names = models[group]
        start = w.put(b"".join(GROUP_RECORD.pack(encode_identifier(n), *GROUP_AUX) for n in names), 8)
        struct.pack_into("<3I", head, 0x54 + 12 * group, start, len(names), len(names))
    struct.pack_into("<2I", head, 0x2C, empty, 0)    # race tables: none
    struct.pack_into("<2I", head, 0x34, empty, 0)
    struct.pack_into("<2I", head, 0xA4, empty, 0)
    struct.pack_into("<2I", head, 0x9C, empty, 0)    # the Crash points list: none (2 original events have none)
    listed = _u32(race, 0xB0)
    struct.pack_into("<2I", head, 0xAC, copy(_u32(race, 0xAC), listed, 0x20), listed)
    struct.pack_into("<I", head, 0xB4, CRASH_FLAGS)
    w.data[:BLOCK_HEADER] = head
    return bytes(w.data)


def host_stage(bgd: bytes, host: Host, level_bgd: bytes, level_descriptor: int, track_id: int, key: int,
               block: bytes) -> bytes:
    """The track file with ``host`` turned into the level's stage: the level's racer table and
    fields, the pair (track, key), ``block`` as resource 1 and the level's resource 0 (still at
    its old place: move it with start_grid.write_grid and ``move_gates``) in the last sector."""
    if len(block) != host.room - SECTOR:
        raise ValueError("The traffic block must fill the stage's room but its last sector.")
    data = bytearray(bgd)
    d = host.descriptor
    data[d:d + RACER_TABLE] = level_bgd[level_descriptor:level_descriptor + RACER_TABLE]
    struct.pack_into("<QQ", data, d + STAGE_PAIR, track_id, key)
    data[d + STAGE_FIELDS[0]:d + STAGE_FIELDS[1]] = level_bgd[level_descriptor + STAGE_FIELDS[0]:
                                                              level_descriptor + STAGE_FIELDS[1]]
    struct.pack_into("<2I", data, d + RESOURCE_PAIRS, SECTOR, host.grid_offset)
    struct.pack_into("<2I", data, d + RESOURCE_PAIRS + 8, host.room - SECTOR, host.block)
    struct.pack_into("<Q", data, HEADER_KEYS + 8 * host.index, key)
    data[host.block:host.block + len(block)] = block
    size, offset = resources(level_bgd, level_descriptor)[0]
    if size != SECTOR:
        raise ValueError("The level's start grid is not one sector.")
    data[host.grid_offset:host.grid_offset + SECTOR] = level_bgd[offset:offset + SECTOR]
    return bytes(data)


def move_gates(bgd: bytes, grid_offset: int, mover) -> bytes:
    """Resource 0's four race gates moved and turned like the level (``mover`` from relocate)."""
    data = bytearray(bgd)
    for k in range(4):
        entry = grid_offset + GATES + 0x20 * k
        x, y, z, radius, dx, dy, dz = struct.unpack_from("<7f", data, entry)
        nx, ny, nz = mover.point((x, y, z))
        ddx, ddz = mover.direction((dx, dz))
        struct.pack_into("<7f", data, entry, nx, ny, nz, radius, ddx, dy, ddz)
    return bytes(data)


def retarget_slot(stagehed: bytes, prgdata: bytes, old_pair: tuple[int, int], track_id: int) -> tuple[bytes, bytes]:
    """STAGEHED.BIN and PRGDATA.BIN with the slot's pair (track, key) naming ``track_id``."""
    old = struct.pack("<QQ", *old_pair)
    new = struct.pack("<QQ", track_id, old_pair[1])
    results = []
    for name, data in (("STAGEHED.BIN", stagehed), ("PRGDATA.BIN", prgdata)):
        if data.count(old) != 1:
            raise ValueError(f"{name} does not hold the slot's pair exactly once.")
        position = data.find(old)
        if name == "STAGEHED.BIN" and (position - STAGEHED_TABLE - STAGE_PAIR) % STAGEHED_STRIDE:
            raise ValueError("The pair in STAGEHED.BIN is not at a row's stage pair.")
        results.append(data[:position] + new + data[position + len(old):])
    return results[0], results[1]


def after_key(level: int) -> int:
    """The AFTER.KFS key of a level (1-100): its number as a 12-digit identifier."""
    if not 1 <= level <= 100:
        raise ValueError("Level numbers run from 1 to 100.")
    return encode_identifier(f"{level:012d}")


def move_camera(kfs: bytes, key: int, mover) -> bytes:
    """A camera file (INTRO.KFS by event key, AFTER.KFS by ``after_key``) with the keyframes
    of ``key`` moved like the level (``mover`` from relocate; positions only)."""
    count = _u32(kfs, 0)
    data = bytearray(kfs)
    for index in range(count):
        entry_key, size, offset = struct.unpack_from("<QII", kfs, 8 + 16 * index)
        if entry_key != key:
            continue
        chunk = CAMERA_DATA + offset
        # (1, frames, frames * 0x20, x): x is 0, or 20.0 in three AFTER.KFS paths; it stays.
        one, frames, length = struct.unpack_from("<3I", kfs, chunk) if chunk + 0x10 <= len(kfs) else (0,) * 3
        if one != 1 or not frames or length != 0x20 * frames or 0x10 + length > size or chunk + size > len(kfs):
            raise ValueError("The camera path of this level is not in the researched layout.")
        for frame in range(frames):
            at = chunk + 0x10 + 0x20 * frame
            point = struct.unpack_from("<3f", kfs, at + 4)
            struct.pack_into("<3f", data, at + 4, *mover.point(point))
        return bytes(data)
    raise ValueError("The camera file has no path for this level.")
