"""Put a Crash level on another track, with or without Crash events of its own (experimental: NOT VALIDATED).

Status: in PCSX2, Single Event > Crash loaded level 65 (T-boned) moved to Continental Run
(EU_P2_V1) on that track and it played, first with the executable patch below written into
memory and then from a test ISO built by the editor with the patched executable. The user has
played levels moved to other tracks in four test ISOs since, and a moved level also loads its
new track from the World Tour, Team Crush and Double Impact. ASSUMPTION A-0001 below is still
open for the other offline modes, so the editor offers it ("Move the whole level", another
track) as an experimental move with those warnings. (An earlier run, Trailer Trash and Marina
Mayhem without the patch, was misread as loading the new tracks: without it Single Event loads
the level's own track, as a play test of level 65 showed.)

How the game finds a Crash event (USA executable): a slot's pair (track, key) names the folder
whose ``Gamedata.bgd`` is opened, and the key is looked up among the stage keys at the start of
that file (``+0x8``, count ``+0x260``); the stage descriptor at the matching pointer
(``+0x198``) is read (FUN_003bab10, FUN_0014f050). The World Tour takes the pair from the slot's
progression record (PRGDATA.BIN; STAGEHED.BIN repeats it in the slot's row), but Single Event,
the multiplayer Crash setup and other menus make the track out of the key's own characters
(FUN_003e8fc0, see the executable patch below). So moving a slot to another track means: a stage
with the slot's key in that track's file, the new track in both pairs, and the patched lookup.

The track files have no free sectors, so the level takes the place of the track's online
single-race stage (header key ``ONSGRCF``). On 33 of the 36 tracks that stage's traffic block is
its own: the 18 tracks with Crash events, whose own levels stay as they are, and 15 of the 18
without (``find_host``). A track takes one moved level. ASSUMPTION A-0001: offline play never
loads that stage.

The stage gets the level's own descriptor fields (racer table, goals, Crashbreaker count,
one car, one lap) and two new resources in the room of its old traffic block:

* a **Crash traffic block** (resource 1) built from the race block of the same track
  (``crash_block``): the track's own traffic sources, junction table (``+0x44``) and the
  ``+0xAC`` list; the first wave lists every source lane with the race speeds but no
  ambient traffic (its spawn rates are zero and its spawn lists empty, as in all 100 Crash
  events), the race-only tables are empty, and the model lists and the header models (the
  tram, or a train no wave uses: docs/trams-and-trains.md) are the level's. The level's
  waves are then placed on the track's roads around the chosen junction
  (resources/relocate.py with ``new_roads``/``new_schedule``);
* the level's **resource 0** (start, pickups, ramps, race gates) in the last sector,
  moved to the new place.

The level's two cameras (resources/camera_paths.py): the intro (DATA/INTRO.KFS, found by the
event key) and the score screen's camera (DATA/AFTER.KFS, found by the level number). follow_rail
lays them along the car's road at the new place from the plan's camera rail, as the editor's Move
does; move_camera moves and turns the old paths instead (the test transfers did that).

Only one player can play a level on the M and P tracks (``one_player_only``): in split screen the game keeps
less memory for a track's scenery than theirs needs, and it stops on the loading screen.

For the editor: ``transfer_targets`` lists the tracks a level can go to, ``variant_names`` their
route names (from the executable's track table), ``staged_track`` builds the new track's file
with the level in it as the level is on disk, ``hosted_event`` is the level as it is found
there, and ``stage_for_export`` adds what an export writes besides the level's own edits: that
track file with the race gates moved, and the slot's pair in STAGEHED.BIN and PRGDATA.BIN.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
from pathlib import Path
import re
import struct

from editor.catalog import decode_identifier, encode_identifier
from resources.camera_paths import after_key, follow_rail, move_camera  # noqa: F401 (a transfer sets both cameras)
from resources.crash_events import bgd_path, stagehed_path
from resources.native_traffic import read_groups
from resources.traffic_waves import HEADER_COUNT, HEADER_FLAGS, HEADER_MODELS

SECTOR = 0x800
HEADER_KEYS = 0x8
STAGE_POINTERS = 0x198
DIRECTORY = 0x260
RESOURCE_PAIRS = 0x3BC
STAGE_PAIR = 0x390
STAGE_FIELDS = (0x3A0, 0x3BC)   # goals, Crashbreaker count, cars, laps
RACER_TABLE = 0x390             # six 0x98-byte racer entries at the start of a descriptor
STAGEHED_TABLE, STAGEHED_STRIDE = 0x278, 0x3E0
STAGEHED_COUNT = 0x260         # the number of rows
HOST_KEY = "ONSGRCF"            # ASSUMPTION A-0001: the online single-race stage is not used offline
BLOCK_VERSION = 8
BLOCK_HEADER = 0xC0
WAVE_SIZE = 0x58
CRASH_FLAGS = 7                 # byte +0xB4 of all 100 Crash blocks (races: 2 or 3)
HEADER_IDS = 0x28               # the five model IDs of the header models, at the start of a block
GROUP_RECORD = struct.Struct("<Q4I")
GROUP_AUX = (100, 0, 1, 0)
PHYSICAL_ORDER = (0, 1, 3, 4, 2, 5)
GATES = 0x1E0                   # resource 0: four 0x20-byte race gates (point, radius, direction)
SPLIT_SCREEN_ROOM = 0x580000    # bytes the game keeps for STATIC.DAT in split screen; 0x780000 with one player
EXECUTABLE = "SLUS_210.50"
VARIANTS, VARIANT_LABELS, VARIANT_COUNT = 0x3CC560, 0x3CC680, 36   # its track table: identifiers, then labels
PRGDATA = "DATA/PRGDATA.BIN"
TRACK_ID = re.compile(r"(US|EU|AS)_[CMP][0-9]+_V[0-9]+")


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
    """The online race stage, if its traffic block is its own (no other resource overlaps it). EU_C1_V2 lists
    the online race twice with the same block, which would then belong to two stages: it is refused."""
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


def level_header(level_bgd: bytes, event_offset: int) -> tuple[bytes, bytes]:
    """The header models of the level's traffic block, for ``crash_block``: the five model IDs at the
    start of the block and the four bytes at +0xB4 (the Crash flags, which IDs the game loads, how many)."""
    models = bytes(level_bgd[event_offset:event_offset + HEADER_IDS])
    flags = bytes(level_bgd[event_offset + 0xB4:event_offset + 0xB8])
    loaded = [offset for bit, offset in HEADER_MODELS if flags[HEADER_FLAGS - 0xB4] & bit]
    if (len(models) != HEADER_IDS or len(flags) != 4 or flags[0] != CRASH_FLAGS or flags[3]
            or flags[HEADER_COUNT - 0xB4] != len(loaded)
            or any((offset in loaded) != any(models[offset:offset + 8]) for _bit, offset in HEADER_MODELS)):
        raise ValueError("This level's traffic block header is not one the research covers, so the level "
                         "cannot move to another track.")
    return models, flags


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


def crash_block(race: bytes, models, size: int, header=None) -> bytes:
    """A Crash traffic block of ``size`` bytes for the track of the race block ``race``.

    It keeps the track's traffic sources (their flags cleared, as in every Crash event),
    the ``+0x44`` table and the ``+0xAC`` list, and one wave that lists every source lane
    with the race speeds and the race ``+0x28`` records but no ambient traffic and no
    lanes. ``models`` are the six model lists to load and ``header`` (``level_header``) the
    header models, such as the tram (None: none). Everything else is empty.
    """
    if len(race) < BLOCK_HEADER or _u32(race, 0x28) != BLOCK_VERSION:
        raise ValueError("Unsupported traffic block version.")
    if len(models) != 6:
        raise ValueError("Give the six model lists.")
    w = _Writer(size)
    head = bytearray(race[:BLOCK_HEADER])
    head[:HEADER_IDS], flags = header or (bytes(HEADER_IDS), struct.pack("<I", CRASH_FLAGS))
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
    head[0xB4:0xB8] = flags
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



# The executable patch (ASSUMPTION A-0002, confirmed in PCSX2: from the editor's test ISOs it made
# Single Event > Crash, and Team Crush and Double Impact for the multiplayer Crash setup, load a
# moved level's new track; Party Crash was not run with one).
#
# Single Event's Crash menu (FUN_003c9340), the multiplayer Crash setup (FUN_0030be20) and other
# menus ask FUN_003e8fc0 for an event's track, and that function makes it out of the key's own
# characters 7-12 ("1G0304USC1V2" -> "US_C1_V2"); only the World Tour reads the pair of the
# slot's PRGDATA.BIN record (FUN_0030c560). The Crash menus also sort the levels into regions and
# areas by those characters (FUN_003e9240, FUN_003e9150), so a key cannot be renamed. The patch
# replaces FUN_003e8fc0, in the same 28 instructions, with: the track of the STAGEHED.BIN row
# whose key is the one asked for (the loaded file is at *STAGEHED_LOADED, as FUN_0030ce20 reads
# it), else the original rule. In the original files each of the 196 keyed rows names the track
# its key's characters give, so only a moved level's answer changes.
TRACK_LOOKUP = 0x3E8FC0                 # FUN_003e8fc0 (key -> track), 0x70 bytes
TRACK_LOOKUP_SIZE = 0x70
TRACK_LOOKUP_SHA256 = "c67697eb6733694e13d54b72a212d9b1c1a56d151b00f5f6695a4b373c0fad58"   # its original bytes
STAGEHED_LOADED = 0x51A86C              # pointer to STAGEHED.BIN as loaded at boot (FUN_00131480)
DECODE_ID, ENCODE_ID = 0x21ADF0, 0x21AEF0   # identifier -> 12 characters and a NUL; string -> identifier
# PCSX2 knows a game by the XOR of its executable's 32-bit words (the CRC, BEBF8793 for the USA
# release) and finds the player's patches, cheats (cheats/BEBF8793.pnach) and savestates by it. The
# patch keeps that CRC by changing this word of the zero bytes between the ELF's program headers and
# its first segment, which are never loaded.
CRC_WORD = 0xFC
_REGISTERS = {"zero": 0, "v0": 2, "v1": 3, "a0": 4, "a1": 5, "a2": 6, "t0": 8, "t1": 9, "sp": 29, "ra": 31}


def _immediate(op, rs, rt, value):
    return (op << 26) | (_REGISTERS[rs] << 21) | (_REGISTERS[rt] << 16) | (value & 0xFFFF)


def track_lookup_code() -> bytes:
    """The 28 MIPS (R5900) instructions that replace FUN_003e8fc0. The key comes in a0 (64 bits)
    and the track goes out in v0. The loop has two branches, so the R5900 short-loop erratum
    (a loop of six instructions or fewer with a single branch) does not apply."""
    high = (STAGEHED_LOADED + 0x8000) >> 16
    low = STAGEHED_LOADED - (high << 16)
    row_key = STAGEHED_TABLE + STAGE_PAIR + 8      # 0x610: the first row's key, from the file's start
    row_track = STAGEHED_TABLE + STAGE_PAIR        # 0x608
    loop, text, back = 6, 12, 25
    words = [
        _immediate(0x09, "sp", "sp", -0x20),           # 0  addiu sp,sp,-0x20
        _immediate(0x0F, "zero", "v0", high),          # 1  lui   v0,high
        _immediate(0x23, "v0", "v1", low),             # 2  lw    v1,low(v0)       the loaded STAGEHED.BIN
        _immediate(0x04, "v1", "zero", text - 4),      # 3  beq   v1,zero,text     not loaded: the original rule
        _immediate(0x3F, "sp", "ra", 0),               # 4  sd    ra,0(sp)         (delay slot)
        _immediate(0x23, "v1", "a2", STAGEHED_COUNT),  # 5  lw    a2,0x260(v1)     row count
        _immediate(0x37, "v1", "t0", row_key),         # 6  ld    t0,0x610(v1)     loop: the row's key
        _immediate(0x37, "v1", "v0", row_track),       # 7  ld    v0,0x608(v1)     and its track
        _immediate(0x04, "t0", "a0", back - 9),        # 8  beq   t0,a0,back       found: return the track
        _immediate(0x09, "a2", "a2", -1),              # 9  addiu a2,a2,-1         (delay slot)
        _immediate(0x07, "a2", "zero", loop - 11),     # 10 bgtz  a2,loop
        _immediate(0x09, "v1", "v1", STAGEHED_STRIDE), # 11 addiu v1,v1,0x3E0      (delay slot) next row
        (0x03 << 26) | (DECODE_ID >> 2),               # 12 jal   decode           text: the original rule
        _immediate(0x09, "sp", "a1", 0x10),            # 13 addiu a1,sp,0x10       (delay slot) 12 characters
        _immediate(0x25, "sp", "t0", 0x16),            # 14 lhu   t0,0x16(sp)      characters 7-8
        _immediate(0x25, "sp", "t1", 0x18),            # 15 lhu   t1,0x18(sp)      characters 9-10
        _immediate(0x09, "zero", "v0", 0x5F),          # 16 li    v0,'_'
        _immediate(0x29, "sp", "t0", 0x14),            # 17 sh    t0,0x14(sp)
        _immediate(0x28, "sp", "v0", 0x16),            # 18 sb    v0,0x16(sp)
        _immediate(0x28, "sp", "t1", 0x17),            # 19 sb    t1,0x17(sp)
        (_REGISTERS["t1"] << 16) | (_REGISTERS["t1"] << 11) | (8 << 6) | 0x02,   # 20 srl t1,t1,8
        _immediate(0x28, "sp", "t1", 0x18),            # 21 sb    t1,0x18(sp)
        _immediate(0x28, "sp", "v0", 0x19),            # 22 sb    v0,0x19(sp)      0x14: "US_C1_V2" (11-12 in place)
        (0x03 << 26) | (ENCODE_ID >> 2),               # 23 jal   encode
        _immediate(0x09, "sp", "a0", 0x14),            # 24 addiu a0,sp,0x14       (delay slot)
        _immediate(0x37, "sp", "ra", 0),               # 25 ld    ra,0(sp)         back
        (_REGISTERS["ra"] << 21) | 0x08,               # 26 jr    ra
        _immediate(0x09, "sp", "sp", 0x20),            # 27 addiu sp,sp,0x20       (delay slot)
    ]
    code = struct.pack(f"<{len(words)}I", *words)
    assert len(code) == TRACK_LOOKUP_SIZE
    return code


def _elf_offset(exe: bytes, address: int, size: int) -> int:
    """File offset of ``size`` bytes at ``address`` in a loadable segment of the ELF ``exe``."""
    if exe[:4] != b"\x7fELF":
        raise ValueError("The executable is not an ELF file.")
    table, = struct.unpack_from("<I", exe, 0x1C)
    count, = struct.unpack_from("<H", exe, 0x2C)
    for index in range(count):
        kind, offset, start, _physical, file_size = struct.unpack_from("<5I", exe, table + 32 * index)
        if kind == 1 and start <= address and address + size <= start + file_size:
            return offset + address - start
    raise ValueError("The executable has no code at the address to patch.")


def elf_crc(exe: bytes) -> int:
    """PCSX2's CRC of an executable: the XOR of its little-endian 32-bit words."""
    crc = 0
    for (word,) in struct.iter_unpack("<I", exe[:len(exe) // 4 * 4]):
        crc ^= word
    return crc


def _crc_word(exe: bytes, word: int = CRC_WORD) -> int:
    """``word``, after checking that it lies after the program headers and before every loaded byte."""
    table, = struct.unpack_from("<I", exe, 0x1C)
    count, = struct.unpack_from("<H", exe, 0x2C)
    segments = [struct.unpack_from("<5I", exe, table + 32 * index) for index in range(count)]
    loaded = [offset for _kind, offset, _start, _physical, size in segments if size]
    if not (table + 32 * count <= word and word + 4 <= min(loaded, default=0)):
        raise ValueError("The executable has no unused header bytes to keep its CRC with.")
    return word


def patch_track_lookup(exe: bytes, *, original_sha256: str | None = None) -> bytes:
    """``exe`` (SLUS_210.50) with FUN_003e8fc0 replaced by track_lookup_code (unchanged when it
    already is) and its CRC kept (CRC_WORD). ASSUMPTION A-0002: the patched lookup is what the
    Crash menus use."""
    offset = _elf_offset(exe, TRACK_LOOKUP, TRACK_LOOKUP_SIZE)
    code = track_lookup_code()
    current = exe[offset:offset + TRACK_LOOKUP_SIZE]
    if current == code:
        return exe
    if hashlib.sha256(current).hexdigest() != (original_sha256 or TRACK_LOOKUP_SHA256):
        raise ValueError("The executable is not the USA release the track lookup patch was made for.")
    if offset % 4:
        raise ValueError("The track lookup is not word-aligned in the executable.")
    word = _crc_word(exe)
    change = 0
    for (before,), (after,) in zip(struct.iter_unpack("<I", current), struct.iter_unpack("<I", code)):
        change ^= before ^ after
    patched = bytearray(exe)
    patched[offset:offset + TRACK_LOOKUP_SIZE] = code
    struct.pack_into("<I", patched, word, struct.unpack_from("<I", exe, word)[0] ^ change)
    return bytes(patched)


def variant_names(root) -> dict:
    """Route name of each track variant ("EU_P2_V1": "Continental Run Eastbound"), from the USA
    executable's track table and GLOBALUS.BIN; {} when either is missing or not that layout."""
    try:
        exe = (Path(root) / EXECUTABLE).read_bytes()
        text = (Path(root) / "DATA" / "GLOBALUS.BIN").read_bytes()
        count, table = struct.unpack_from("<2I", text, 8)
        names = {}
        for index in range(VARIANT_COUNT):
            track = decode_identifier(struct.unpack_from("<Q", exe, VARIANTS + 8 * index)[0])
            label = struct.unpack_from("<I", exe, VARIANT_LABELS + 4 * index)[0]
            if not TRACK_ID.fullmatch(track) or not 0 <= label < count:
                return {}
            start, end = struct.unpack_from("<2I", text, table + 4 * label)
            names[track] = text[start:end].decode("utf-16le").rstrip("\0").title()
        return names
    except (OSError, ValueError, struct.error, UnicodeDecodeError):
        return {}


def transfer_targets(root) -> list[str]:
    """The track variants a level can move to: those whose online race stage can hold it (find_host),
    with or without Crash events of their own."""
    targets = []
    for path in sorted((Path(root) / "TRACKS").glob("*/*/GAMEDATA.BGD")):
        track = f"{path.parent.parent.name}_{path.parent.name}"
        if not TRACK_ID.fullmatch(track):
            continue
        try:
            find_host(path.read_bytes())
        except (OSError, ValueError, struct.error):
            continue
        targets.append(track)
    return targets


def one_player_only(track: str) -> bool:
    """Whether ``track`` is too big for split screen (Team Crush and Double Impact): the M and P tracks are.

    The game lays out its memory for one player or for two (FUN_00222650; split screen always takes the second
    layout, FUN_0013cc70), and the second leaves SPLIT_SCREEN_ROOM for the track's scenery. STATIC.DAT is read
    without looking at its size: the C tracks' fit (at most 0x560000 bytes), and the 16 M and P tracks', which have
    no Crash levels, do not (0x6A0000 to 0x780000). Two levels moved to such tracks stopped on the loading screen
    of Team Crush in PCSX2, with the end of the scenery overwritten by the streamed sections."""
    return re.match(r"(US|EU|AS)_[MP]", track) is not None


def staged_track(root, event, track: str, target: bytes | None = None) -> tuple[bytes, Host]:
    """(``track``'s file with its online race stage holding ``event``'s level as the level is on
    disk, the host stage). The level's edits (waves, start, models, goals) go on top of it.
    ``target`` is the track's file when other levels were already edited in it (default: as on disk)."""
    if track == event.track:
        raise ValueError("The level is already on that track.")
    level = bgd_path(root, event.track).read_bytes()
    if target is None:
        target = bgd_path(root, track).read_bytes()
    if encode_identifier(event.key) in directory(target)[0]:
        # The level's own track, opened from an ISO where the level is on another one: two stages with
        # one key, and the game would load the first.
        raise ValueError("This level's original stage is still in that track's file, so it cannot go there "
                         "from this ISO. Open the original ISO to edit the level on its own track.")
    host = find_host(target)
    block = crash_block(target[host.block:host.block + host.room], read_groups(level, event.event_offset),
                        host.room - SECTOR, level_header(level, event.event_offset))
    staged = host_stage(target, host, level, event.bgd_stage_offset, encode_identifier(track),
                        encode_identifier(event.key), block)
    return staged, host


def hosted_event(event, track: str, host: Host):
    """``event`` as it is found once its level is on ``track``: in the host stage, with its block."""
    return replace(event, track=track, bgd_stage_offset=host.descriptor, event_offset=host.block)


def stage_for_export(root, event, track: str, movers, current: dict):
    """Put ``event``'s level on ``track`` for an export and return the event as it is found there.

    ``current`` (relative path -> bytes, as resources/native_edit.prepare_changes chains files)
    receives ``track``'s file with the level's stage (its race gates moved and turned by
    ``movers``, every move of "Move the whole level" in order), STAGEHED.BIN and PRGDATA.BIN
    with the slot's pair naming ``track``, and the executable with the patched track lookup
    (patch_track_lookup). The track's own levels may already be edited in ``current``: the
    level's stage goes next to them. ASSUMPTION A-0001: the stage it takes is not used offline.
    ASSUMPTION A-0002: the Crash menus then load ``track``.
    """
    root = Path(root)
    track_rel = bgd_path(root, track).relative_to(root).as_posix()
    target = current.get(track_rel)
    if target is not None:
        find_host(bgd_path(root, track).read_bytes())   # (says why when the track never had a stage to take)
        try:
            find_host(target)
        except ValueError:
            raise ValueError(f"Two levels are moved to {track}; a track takes only one.") from None
    staged, host = staged_track(root, event, track, target)
    for mover in movers:
        staged = move_gates(staged, host.grid_offset, mover)
    stage_rel = stagehed_path(root).relative_to(root).as_posix()
    stage = current.get(stage_rel) or stagehed_path(root).read_bytes()
    progression = current.get(PRGDATA) or (root / PRGDATA).read_bytes()
    current[stage_rel], current[PRGDATA] = retarget_slot(
        stage, progression, (encode_identifier(event.track), encode_identifier(event.key)), encode_identifier(track))
    # ASSUMPTION A-0002: with the patched lookup the Crash menus load the track of the slot's STAGEHED row.
    current[EXECUTABLE] = patch_track_lookup(current.get(EXECUTABLE) or (root / EXECUTABLE).read_bytes())
    current[track_rel] = staged
    return hosted_event(event, track, host)
