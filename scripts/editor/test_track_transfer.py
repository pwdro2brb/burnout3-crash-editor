"""Putting a Crash level on a track without Crash events (resources/track_transfer.py), on generated files."""
from dataclasses import replace
import math
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import decode_identifier, encode_identifier
from resources import junctions as jn, relocate as rl, start_grid as sg, track_transfer as tt, traffic_waves as tw
from resources.native_traffic import read_groups
from resources.traffic_waves import LaneSpeed, TrafficSource, TrafficWave, WaveLane, WaveSchedule
import test_relocate as places
import test_start_grid as grids
import test_traffic_waves as levels

TRACK = encode_identifier("US_P1_V1")
OLD_TRACK = encode_identifier("US_C1_V1")
KEY = encode_identifier("1G0007EUC3V1")
RACE_KEY = encode_identifier("OFFSGRCF")
LEVEL = 0x800                                      # the level's descriptor in its own track file
HOST_BLOCK, HOST_ROOM = 0x4800, 0x1800             # the online race stage's traffic block
NEW_ROADS = {"paths": places.crossing(20, 5000)}   # the new track: one junction at (5000, 0, 0), roads 20-23
GATE = (10.0, 1.0, -100.0, 12.0, 0.0, 0.5, 1.0)    # point, radius, direction
LEVEL_GRID = sg.StartGrid((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (5.0, 0.0, -176.0),
                          (sg.Pickup(5, 1, (5.0, 1.8, 60.0)),), ())


LOOKUP_ORIGINAL = bytes(range(0x30, 0x30 + tt.TRACK_LOOKUP_SIZE))   # stands for FUN_003e8fc0's bytes


def fake_executable(code=LOOKUP_ORIGINAL):
    """A small ELF whose one loadable segment holds ``code`` at the track lookup's address."""
    exe = bytearray(0x200)
    exe[:4] = b"\x7fELF"
    struct.pack_into("<I", exe, 0x1C, 0x34)                      # program headers
    struct.pack_into("<H", exe, 0x2C, 1)
    struct.pack_into("<6I", exe, 0x34, 1, 0x100, tt.TRACK_LOOKUP - 0x40, tt.TRACK_LOOKUP - 0x40, 0x100, 0x100)
    exe[0x140:0x140 + len(code)] = code
    return bytes(exe)


def run_mips(code, memory, registers, hooks, base=tt.TRACK_LOOKUP, steps=100000):
    """Run R5900 ``code`` placed at ``base`` until it returns: the few instructions the track
    lookup uses, delay slots included. ``memory`` maps addresses to a bytearray from 0x100000;
    ``hooks`` maps a jal target to a Python function of (memory, registers)."""
    mask = (1 << 64) - 1
    r = registers

    def sext32(value):
        value &= 0xFFFFFFFF
        return (value - (1 << 32) if value & 0x80000000 else value) & mask

    def at(address, size):
        if not 0x100000 <= address <= len(memory) - size:
            raise AssertionError(f"read or write outside the test memory: {address:#x}")
        return address

    returned = 0xFFF0
    r[31] = returned
    pc, pending = base, None
    for _ in range(steps):
        if pc == returned:
            return r
        if base <= pc < base + len(code):
            word, = struct.unpack_from("<I", code, pc - base)
        else:
            raise AssertionError(f"jumped to {pc:#x}")
        op, rs, rt, imm = word >> 26, (word >> 21) & 31, (word >> 16) & 31, word & 0xFFFF
        simm = imm - 0x10000 if imm & 0x8000 else imm
        target = None
        if op == 0 and word & 63 == 0x08:
            target = r[rs]
        elif op == 0 and word & 63 == 0x02:
            r[(word >> 11) & 31] = sext32((r[rt] & 0xFFFFFFFF) >> ((word >> 6) & 31))
        elif op == 0x09:
            r[rt] = sext32(r[rs] + simm)
        elif op == 0x0F:
            r[rt] = sext32(imm << 16)
        elif op == 0x23:
            r[rt] = sext32(struct.unpack_from("<I", memory, at(sext32(r[rs] + simm), 4))[0])
        elif op == 0x25:
            r[rt] = struct.unpack_from("<H", memory, at(sext32(r[rs] + simm), 2))[0]
        elif op == 0x37:
            r[rt] = struct.unpack_from("<Q", memory, at(sext32(r[rs] + simm), 8))[0]
        elif op == 0x3F:
            struct.pack_into("<Q", memory, at(sext32(r[rs] + simm), 8), r[rt])
        elif op == 0x29:
            struct.pack_into("<H", memory, at(sext32(r[rs] + simm), 2), r[rt] & 0xFFFF)
        elif op == 0x28:
            memory[at(sext32(r[rs] + simm), 1)] = r[rt] & 0xFF
        elif op == 0x04:
            target = pc + 4 + (simm << 2) if r[rs] == r[rt] else None
        elif op == 0x07:
            target = pc + 4 + (simm << 2) if 0 < (r[rs] if r[rs] < 1 << 63 else r[rs] - (1 << 64)) else None
        elif op == 0x03:
            r[31] = pc + 8
            target = ((pc + 4) & 0xF0000000) | ((word & 0x3FFFFFF) << 2)
        else:
            raise AssertionError(f"instruction {word:#010x} is not in the interpreter")
        r[0] = 0
        if pending is not None:          # this instruction was a delay slot
            pc, pending = pending, None
        elif op in (0x03, 0x04, 0x07) or (op == 0 and word & 63 == 0x08):
            pending = target if target is not None else pc + 8
            pc += 4
            continue
        else:
            pc += 4
        if pc in hooks:
            hooks[pc](memory, r)
            pc = r[31]
    raise AssertionError("the code did not return")


def race_block(size=HOST_ROOM):
    """A race traffic block: header models, race tables, three sources on roads 20-23 and one wave with
    lane speeds, ambient traffic rates, spawn lists and a 0x48-byte record."""
    b = bytearray(size)
    b[0x00:0x28] = b"\x11" * 0x28                   # header models (a tram, say)
    struct.pack_into("<I", b, 0x28, 8)
    struct.pack_into("<2I", b, 0x2C, 0x400, 1)      # race tables
    struct.pack_into("<2I", b, 0x34, 0x460, 1)
    struct.pack_into("<2I", b, 0x3C, 0xC0, 3)       # traffic sources
    struct.pack_into("<2I", b, 0x44, 0x120, 3)
    struct.pack_into("<2I", b, 0x4C, 0x200, 1)      # one wave
    struct.pack_into("<2I", b, 0x9C, 0x480, 2)      # Crash points
    struct.pack_into("<2I", b, 0xA4, 0x490, 1)      # another race table
    struct.pack_into("<2I", b, 0xAC, 0x4A0, 2)
    struct.pack_into("<I", b, 0xB4, 2)
    struct.pack_into("<12I", b, 0xC0, 0xF0, 0xF8, 2, 5, 0x100, 0x104, 1, 5, 0x108, 0x10C, 1, 5)
    struct.pack_into("<6I", b, 0xF0, 21, 20, 6, 2, 22, 1)
    struct.pack_into("<2I", b, 0x108, 23, 0)
    b[0x120:0x138] = bytes(range(1, 25))            # the +0x44 table
    wave = 0x200
    struct.pack_into("<12I", b, wave, 0x3F0, 0x260, 0x270, 0x274, 0x280, 0x2B8, 0x2BC, 0x2C0, 0x2E8, 0x2EC,
                     0x300, 0x348)
    struct.pack_into("<3If", b, wave + 0x40, 4, 2, 2, 0.0)
    b[wave + 0x53], b[wave + 0x54] = 1, 1
    struct.pack_into("<4f", b, 0x260, 40.0, 45.0, 50.0, 55.0)
    b[0x270:0x278] = bytes((0, 0, 1, 2, 0, 1, 0, 0))  # speed sources, then slots
    b[0x280:0x2B8] = b"\x22" * 0x38                  # ambient traffic rates
    b[0x2B8:0x2BE] = bytes((0, 1, 0, 0, 0, 0))
    for item in range(2):                              # spawn lists
        struct.pack_into("<5I", b, 0x2C0 + 0x14 * item, 0x400, 0x400, 0x400, 3, 1)
    b[0x2E8:0x2EE] = bytes((1, 2, 0, 0, 0, 0))
    b[0x300:0x348] = b"\x33" * 0x48
    b[0x3F0:0x3F6] = b"\x44" * 6
    b[0x400:0x4E0] = b"\x55" * 0xE0                  # race tables, Crash points and the +0xAC list
    return bytes(b)


def race_track(*, shared=False):
    """A race-only track file: an offline race stage, then the online race stage with its own traffic
    block (with ``shared``, the offline stage's block)."""
    data = bytearray(0x6000)
    struct.pack_into("<I", data, 0, 9)
    struct.pack_into("<2Q", data, tt.HEADER_KEYS, RACE_KEY, encode_identifier(tt.HOST_KEY))
    struct.pack_into("<2I", data, tt.STAGE_POINTERS, 0x800, 0x1000)
    struct.pack_into("<3I", data, tt.DIRECTORY, 2, 0x800, 0x1800)
    online = (0x1000, 0x2000) if shared else (HOST_ROOM, HOST_BLOCK)
    for descriptor, key, start, block in ((0x800, RACE_KEY, 0x1800, (0x1000, 0x2000)),
                                          (0x1000, encode_identifier(tt.HOST_KEY), 0x4000, online)):
        data[descriptor:descriptor + tt.RACER_TABLE] = b"\x77" * tt.RACER_TABLE
        struct.pack_into("<QQ", data, descriptor + tt.STAGE_PAIR, TRACK, key)
        data[descriptor + 0x3A0:descriptor + tt.RESOURCE_PAIRS] = b"\x88" * 0x1C
        struct.pack_into("<8I", data, descriptor + tt.RESOURCE_PAIRS, tt.SECTOR, start, *block,
                         0x800, 0x3000, 0x800, 0x3800)   # resources 2 and 3 are the track's
    race = race_block()
    data[0x2000:0x3000] = race[:0x1000]
    data[0x3000:0x4000] = b"\x66" * 0x1000
    data[HOST_BLOCK:HOST_BLOCK + HOST_ROOM] = race
    return bytes(data)


def level_track():
    """The level's own track file (test_traffic_waves.make_bgd) with descriptor fields, a start at
    test_relocate's old junction, race gates and the Crash block flags."""
    data = bytearray(levels.make_bgd())
    data[LEVEL:LEVEL + tt.RACER_TABLE] = b"\x99" * tt.RACER_TABLE
    struct.pack_into("<Q", data, LEVEL + tt.STAGE_PAIR, OLD_TRACK)
    data[LEVEL + 0x3A0:LEVEL + tt.RESOURCE_PAIRS] = b"\xAA" * 0x1C
    grid = bytearray(grids.resource0())
    for k in range(4):
        struct.pack_into("<7f", grid, tt.GATES + 0x20 * k, GATE[0] * k, *GATE[1:])
    data[0x1000:0x1000 + sg.GRID_SIZE] = grid
    struct.pack_into("<I", data, levels.EVENT + 0xB4, tt.CRASH_FLAGS)
    return sg.write_grid(bytes(data), LEVEL, LEVEL_GRID)


def with_tram(level):
    """``level`` (level_track) whose traffic block header loads the tram, as in 13 of the 100 Crash events."""
    data = bytearray(level)
    struct.pack_into("<Q", data, levels.EVENT + 0x10, encode_identifier(tw.TRAM_MODEL))
    data[levels.EVENT + 0xB5:levels.EVENT + 0xB7] = bytes((0x04, 1))
    return bytes(data)


def level_schedule():
    """The level's waves at test_relocate's old junction: queues on roads 0 and 1, speeds on roads 0, 2 and 5."""
    car = places.car
    first = TrafficWave(0.0, (WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0))),
                              WaveLane(1, 0, 100.0, 1, (car(260.0), car(time=2.0)))),
                        (LaneSpeed(0, 0, 0.0), LaneSpeed(2, 0, 60.0)))
    later = TrafficWave(5.0, (WaveLane(0, 0, 100.0, 0, (car(time=6.0),)),),
                        (LaneSpeed(0, 0, 20.0), LaneSpeed(5, 0, 70.0)))
    return WaveSchedule((first, later), tuple(TrafficSource((k,), (0,)) for k in range(8)), {"COMPCAR14": 0})


def junctions():
    old = min(jn.find_junctions(places.ROADS), key=lambda j: math.dist(j["centre"], (0, 0, 0)))
    return old, jn.find_junctions(NEW_ROADS)[0]


class TrackTransferTests(unittest.TestCase):
    def setUp(self):
        self.level = level_track()
        self.track = race_track()
        self.host = tt.find_host(self.track)
        block = tt.crash_block(self.track[self.host.block:self.host.block + self.host.room],
                               read_groups(self.level, levels.EVENT), self.host.room - tt.SECTOR)
        self.staged = tt.host_stage(self.track, self.host, self.level, LEVEL, TRACK, KEY, block)

    def test_the_online_race_stage_takes_the_level_when_its_traffic_block_is_its_own(self):
        host = self.host
        self.assertEqual((host.index, host.descriptor, host.block, host.room, host.grid_offset),
                         (1, 0x1000, HOST_BLOCK, HOST_ROOM, HOST_BLOCK + HOST_ROOM - tt.SECTOR))
        with self.assertRaisesRegex(ValueError, "shares its traffic block"):
            tt.find_host(race_track(shared=True))
        renamed = bytearray(self.track)
        struct.pack_into("<Q", renamed, tt.HEADER_KEYS + 8, encode_identifier("OFFBTRCF"))
        with self.assertRaisesRegex(ValueError, "no online race stage"):
            tt.find_host(bytes(renamed))
        with self.assertRaisesRegex(ValueError, "header"):
            tt.find_host(self.track[:0x2000])

    def test_a_twin_online_race_stage_is_refused(self):
        # EU_C1_V2 lists the online race twice with the same block: the level's block would belong to two
        # stages, which the editor's block reader (native_traffic) refuses.
        twin = bytearray(self.track) + bytearray(0x800)
        struct.pack_into("<I", twin, tt.DIRECTORY, 3)
        struct.pack_into("<Q", twin, tt.HEADER_KEYS + 16, encode_identifier(tt.HOST_KEY))
        struct.pack_into("<I", twin, tt.STAGE_POINTERS + 8, 0x6000)
        twin[0x6000:0x6800] = self.track[0x1000:0x1800]
        with self.assertRaisesRegex(ValueError, "shares its traffic block"):
            tt.find_host(bytes(twin))

    def test_the_levels_header_models_go_with_it(self):
        self.assertEqual(tt.level_header(self.level, levels.EVENT), (bytes(0x28), bytes((7, 0, 0, 0))))
        self.assertEqual(self.staged[HOST_BLOCK:HOST_BLOCK + 0x28], bytes(0x28))
        tram = with_tram(self.level)
        header = tt.level_header(tram, levels.EVENT)
        block = tt.crash_block(self.track[self.host.block:self.host.block + self.host.room],
                               read_groups(tram, levels.EVENT), self.host.room - tt.SECTOR, header)
        staged = tt.host_stage(self.track, self.host, tram, LEVEL, TRACK, KEY, block)
        self.assertEqual(tw.header_models(staged, HOST_BLOCK), (tw.TRAM_MODEL,))
        self.assertEqual(tw.read_waves(staged, HOST_BLOCK).models[tw.TRAM_MODEL], tw.TRAM_GROUP)
        self.assertEqual(staged[HOST_BLOCK + 0xB4:HOST_BLOCK + 0xB8], bytes((7, 0x04, 1, 0)))
        # Only headers like those of the 100 Crash blocks: flags 7, each loaded model's bit and ID, the count.
        for offset, value in ((0xB4, 3), (0xB6, 2), (0xB7, 1), (0xB5, 0x06), (0x08, 1)):
            edited = bytearray(tram)
            edited[levels.EVENT + offset] = value
            with self.assertRaisesRegex(ValueError, "header is not one the research covers"):
                tt.level_header(bytes(edited), levels.EVENT)

    def test_the_crash_block_keeps_the_tracks_traffic_sources_without_race_traffic(self):
        block = self.staged[HOST_BLOCK:HOST_BLOCK + HOST_ROOM - tt.SECTOR]

        def u32(offset):
            return struct.unpack_from("<I", block, offset)[0]

        self.assertEqual(block[:0x28], bytes(0x28))                                   # no header models
        self.assertEqual(u32(0xB4), tt.CRASH_FLAGS)
        self.assertEqual([u32(count) for count in (0x30, 0x38, 0xA0, 0xA8)], [0, 0, 0, 0])
        self.assertEqual([u32(u32(0x3C) + 16 * k + 12) for k in range(3)], [0, 0, 0])  # source flags cleared
        self.assertEqual((block[u32(0x44):u32(0x44) + 24], u32(0x48)), (bytes(range(1, 25)), 3))
        self.assertEqual((block[u32(0xAC):u32(0xAC) + 0x40], u32(0xB0)), (b"\x55" * 0x40, 2))
        wave = u32(0x4C)
        self.assertEqual((u32(0x50), u32(wave + 0x3C), block[wave + 0x53]), (1, 0, 0))
        self.assertEqual(block[u32(wave + 0x10):u32(wave + 0x10) + 0x38], bytes(0x38))  # no ambient traffic
        spawns = u32(wave + 0x1C)
        self.assertEqual(struct.unpack_from("<5I", block, spawns + 0x14), (spawns, spawns, spawns, 0, 0))
        self.assertEqual(block[u32(wave + 0x28):u32(wave + 0x28) + 0x48], b"\x33" * 0x48)
        # The game's reader (traffic_waves) sees the track's sources, the race speeds and the level's models.
        schedule = tw.read_waves(self.staged, HOST_BLOCK)
        self.assertEqual([(s.paths, s.offsets) for s in schedule.sources],
                         [((21, 20), (6, 2)), ((22,), (1,)), ((23,), (0,))])
        self.assertEqual(schedule.waves[0].lanes, ())
        self.assertEqual([(i.source, i.slot, i.speed) for i in schedule.waves[0].speeds],
                         [(0, 0, 40.0), (0, 1, 45.0), (1, 0, 50.0), (2, 0, 55.0)])
        self.assertEqual(read_groups(self.staged, HOST_BLOCK), levels.GROUPS)

    def test_the_crash_block_refuses_what_it_cannot_build(self):
        race, groups = race_block(), read_groups(self.level, levels.EVENT)
        with self.assertRaisesRegex(ValueError, "do not fit"):
            tt.crash_block(race, groups, 0x200)
        with self.assertRaisesRegex(ValueError, "six model lists"):
            tt.crash_block(race, groups[:5], 0x1000)
        for offset, value, message in ((0x28, 7, "version"), (0xC0 + 8, 5, "lane count")):
            edited = bytearray(race)
            struct.pack_into("<I", edited, offset, value)
            with self.assertRaisesRegex(ValueError, message):
                tt.crash_block(bytes(edited), groups, 0x1000)

    def test_the_host_stage_gets_the_levels_descriptor_key_and_start(self):
        d, staged, grid_offset = self.host.descriptor, self.staged, self.host.grid_offset
        self.assertEqual(tt.directory(staged), ((RACE_KEY, KEY), (0x800, 0x1000)))
        self.assertEqual(struct.unpack_from("<QQ", staged, d + tt.STAGE_PAIR), (TRACK, KEY))
        self.assertEqual(staged[d:d + tt.RACER_TABLE], b"\x99" * tt.RACER_TABLE)
        self.assertEqual(staged[d + 0x3A0:d + tt.RESOURCE_PAIRS], b"\xAA" * 0x1C)
        self.assertEqual(tt.resources(staged, d), [(tt.SECTOR, grid_offset), (HOST_ROOM - tt.SECTOR, HOST_BLOCK),
                                                   (0x800, 0x3000), (0x800, 0x3800)])
        self.assertEqual(staged[grid_offset:grid_offset + tt.SECTOR], self.level[0x1000:0x1800])
        self.assertEqual(sg.read_grid(staged, d), sg.read_grid(self.level, LEVEL))
        # Only the host's key, descriptor and room change.
        changed = {i for i, (a, b) in enumerate(zip(self.track, staged)) if a != b}
        allowed = (set(range(tt.HEADER_KEYS + 8, tt.HEADER_KEYS + 16)) | set(range(d, d + tt.RESOURCE_PAIRS + 16))
                   | set(range(HOST_BLOCK, HOST_BLOCK + HOST_ROOM)))
        self.assertLessEqual(changed, allowed)
        with self.assertRaisesRegex(ValueError, "fill the stage's room"):
            tt.host_stage(self.track, self.host, self.level, LEVEL, TRACK, KEY, bytes(tt.SECTOR))
        wide = bytearray(self.level)
        struct.pack_into("<I", wide, LEVEL + tt.RESOURCE_PAIRS, 2 * tt.SECTOR)
        with self.assertRaisesRegex(ValueError, "not one sector"):
            tt.host_stage(self.track, self.host, bytes(wide), LEVEL, TRACK, KEY, bytes(HOST_ROOM - tt.SECTOR))

    def test_a_level_moved_to_a_junction_of_the_new_track(self):
        old, new = junctions()
        grid = sg.read_grid(self.level, LEVEL)
        entries = rl.entry_roads(grid, places.ROADS, old, new, new_roads=NEW_ROADS)
        self.assertEqual(sorted(path for path, _length, ok, _clear in entries if ok), [20, 21, 22, 23])
        holder = tw.read_waves(self.staged, HOST_BLOCK)
        plan = rl.relocate(level_schedule(), grid, places.ROADS, old, new, approach=22, new_roads=NEW_ROADS,
                           new_schedule=holder)
        staged = tw.write_waves(self.staged, HOST_BLOCK, plan.schedule)
        staged = sg.write_grid(staged, self.host.descriptor, plan.grid)
        staged = tt.move_gates(staged, self.host.grid_offset, plan.mover)

        # The lanes run on the new track's roads, through its own traffic sources.
        again = tw.read_waves(staged, HOST_BLOCK)
        self.assertEqual(again.sources, holder.sources)
        first, later = again.waves
        lanes = {again.lane_path(lane): lane for lane in first.lanes}
        self.assertEqual(sorted(lanes), [20, 21])
        self.assertEqual([round(v.distance) for v in lanes[20].vehicles], [250, 235, 220])
        self.assertEqual((lanes[21].initial, lanes[21].vehicles[1].time), (1, 2.0))
        self.assertEqual([again.lane_path(lane) for lane in later.lanes], [20])
        # Wave 1 keeps the speed of every lane the new track's block lists, and the level's own speeds win
        # on the roads its lanes moved to; later waves change only those roads (P5 is not at the junction).
        self.assertEqual([(i.source, i.slot, i.speed) for i in first.speeds],
                         [(0, 1, 0.0), (1, 0, 60.0), (0, 0, 40.0), (2, 0, 55.0)])
        self.assertEqual([(i.source, i.slot, i.speed) for i in later.speeds], [(0, 1, 20.0)])
        # The start, the pickup and the race gates moved with the level; nothing else changed.
        moved = sg.read_grid(staged, self.host.descriptor)
        self.assertAlmostEqual(moved.position[0], 5005, delta=1)
        self.assertAlmostEqual(moved.position[2], -176, delta=1)
        self.assertGreater(moved.at[2], 0.99)
        self.assertAlmostEqual(moved.pickups[0].position[0], 5005, delta=1)
        gate = struct.unpack_from("<7f", staged, self.host.grid_offset + tt.GATES + 0x20)
        for value, expected in zip(gate, (5010.0,) + GATE[1:]):
            self.assertAlmostEqual(value, expected, delta=0.01)
        self.assertEqual(staged[:0x1800], self.staged[:0x1800])
        self.assertEqual(staged[0x1800:HOST_BLOCK], self.track[0x1800:HOST_BLOCK])

    def test_lanes_whose_new_road_has_no_traffic_source_are_left_out_with_a_note(self):
        # P1's queue would go to P21, which has no traffic source here; P20 already holds P0's queue in
        # the same wave, P22 is the car's road and no other road runs west where the queue would stand.
        old, new = junctions()
        holder = WaveSchedule((TrafficWave(0.0, (), (LaneSpeed(0, 0, 40.0),)),),
                              (TrafficSource((20,), (0,)), TrafficSource((22,), (0,))), {"COMPCAR14": 0})
        plan = rl.relocate(level_schedule(), sg.read_grid(self.level, LEVEL), places.ROADS, old, new, approach=22,
                           new_roads=NEW_ROADS, new_schedule=holder)
        self.assertEqual([plan.schedule.lane_path(lane) for lane in plan.schedule.waves[0].lanes], [20])
        self.assertEqual(plan.dropped, [1])
        self.assertIn("Roads whose lanes no road there can take (their lanes were left out): P1.", plan.notes)
        self.assertEqual([(i.source, i.slot, i.speed) for i in plan.schedule.waves[0].speeds],
                         [(0, 0, 0.0), (1, 0, 60.0)])

    def test_race_gates_turn_with_the_level(self):
        grid = bytearray(sg.GRID_SIZE)
        struct.pack_into("<7f", grid, tt.GATES + 0x20, *GATE)
        mover = rl.Mover((0.0, 0.0, 0.0), (5000.0, 10.0, 0.0), math.pi / 2)
        gate = struct.unpack_from("<7f", tt.move_gates(bytes(grid), 0, mover), tt.GATES + 0x20)
        for value, expected in zip(gate, (5100.0, 11.0, 10.0, 12.0, -1.0, 0.5, 0.0)):
            self.assertAlmostEqual(value, expected, places=3)

    def test_the_slot_names_the_new_track_in_both_tables(self):
        old_pair = (OLD_TRACK, KEY)
        row = tt.STAGEHED_TABLE + 2 * tt.STAGEHED_STRIDE + tt.STAGE_PAIR
        stagehed = bytearray(tt.STAGEHED_TABLE + 4 * tt.STAGEHED_STRIDE)
        prgdata = bytearray(0x400)
        struct.pack_into("<QQ", stagehed, row, *old_pair)
        struct.pack_into("<QQ", prgdata, 0x128, *old_pair)
        stagehed, prgdata = bytes(stagehed), bytes(prgdata)
        new_stagehed, new_prgdata = tt.retarget_slot(stagehed, prgdata, old_pair, TRACK)
        new_pair = struct.pack("<QQ", TRACK, KEY)
        self.assertEqual(new_stagehed, stagehed[:row] + new_pair + stagehed[row + 16:])
        self.assertEqual(new_prgdata, prgdata[:0x128] + new_pair + prgdata[0x128 + 16:])
        pair = struct.pack("<QQ", *old_pair)
        with self.assertRaisesRegex(ValueError, "PRGDATA.BIN does not hold the slot's pair exactly once"):
            tt.retarget_slot(stagehed, prgdata + pair, old_pair, TRACK)
        with self.assertRaisesRegex(ValueError, "STAGEHED.BIN does not hold"):
            tt.retarget_slot(bytes(len(stagehed)), prgdata, old_pair, TRACK)
        with self.assertRaisesRegex(ValueError, "not at a row's stage pair"):
            tt.retarget_slot(bytes(8) + stagehed[:-8], prgdata, old_pair, TRACK)



class TrackLookupPatchTests(unittest.TestCase):
    """The executable patch that makes the Crash menus load a moved level's track (ASSUMPTION
    A-0002), run on run_mips with the game's identifier rules as its two calls."""

    @staticmethod
    def characters(value):
        """FUN_0021adf0: an identifier's 12 characters (base 40, last character first)."""
        out = []
        for _ in range(12):
            value, code = divmod(value, 40)
            out.append("_" if code == 39 else " -/"[code] if code < 3 else chr(code + 45) if code < 13
                       else chr(code + 52))
        return "".join(reversed(out))

    @staticmethod
    def identifier(text):
        """FUN_0021aef0: a string (up to 12 characters, padded) as an identifier."""
        value = 0
        for c in text.ljust(12)[:12]:
            code = 39 if c == "_" else " -/".index(c) if c in " -/" else ord(c) - 45 if c.isdigit() else ord(c) - 52
            value = value * 40 + code
        return value

    def lookup(self, key, rows, loaded=True):
        memory = bytearray(0x800000)
        table = 0x600000                         # STAGEHED.BIN as loaded
        if loaded:
            struct.pack_into("<I", memory, tt.STAGEHED_LOADED, table)
        struct.pack_into("<I", memory, table + tt.STAGEHED_COUNT, len(rows))
        for index, (track, row_key) in enumerate(rows):
            struct.pack_into("<QQ", memory, table + tt.STAGEHED_TABLE + index * tt.STAGEHED_STRIDE + tt.STAGE_PAIR,
                             encode_identifier(track), encode_identifier(row_key))
        registers = [0] * 32
        registers[4], registers[29] = encode_identifier(key), 0x700000

        def decode(memory, r):
            memory[r[5]:r[5] + 13] = self.characters(r[4]).encode("ascii") + b"\0"
            r[2] = r[8] = r[9] = 0xDEAD          # what a call may leave in scratch registers

        def encode(memory, r):
            r[2] = self.identifier(memory[r[4]:memory.index(0, r[4])].decode("ascii"))

        result = run_mips(tt.track_lookup_code(), memory, registers, {tt.DECODE_ID: decode, tt.ENCODE_ID: encode})
        self.assertEqual(result[29], 0x700000)   # the stack is back where it was
        return decode_identifier(result[2])

    def test_the_identifier_rules_match_the_catalog(self):
        for text in ("US_C1_V2", "1G0304USC1V2", "EU_P2_V1"):
            self.assertEqual(self.identifier(text), encode_identifier(text))
            self.assertEqual(self.characters(encode_identifier(text)).strip(), text)

    def test_a_level_gets_the_track_of_its_stagehed_row(self):
        rows = [("US_C1_V1", "1G0302USC1V1"), ("EU_P2_V1", "1G0304USC1V2"), ("US_C1_V2", "1G0305USC1V2")]
        self.assertEqual(self.lookup("1G0304USC1V2", rows), "EU_P2_V1")   # the moved level
        self.assertEqual(self.lookup("1G0305USC1V2", rows), "US_C1_V2")
        self.assertEqual(self.lookup("1G0302USC1V1", rows), "US_C1_V1")

    def test_keys_without_a_row_and_lookups_before_stagehed_loads_keep_the_original_rule(self):
        rows = [("EU_P2_V1", "1G0304USC1V2")]
        self.assertEqual(self.lookup("1G0000USC3V1", rows), "US_C3_V1")
        self.assertEqual(self.lookup("1G0304USC1V2", rows, loaded=False), "US_C1_V2")   # reads no low memory
        self.assertEqual(self.lookup("0A0305EUP2V1", []), "EU_P2_V1")

    def test_the_patch_fills_the_functions_room_with_standard_instructions(self):
        words = struct.unpack("<28I", tt.track_lookup_code())
        self.assertEqual(len(words) * 4, tt.TRACK_LOOKUP_SIZE)
        self.assertEqual(words[0], 0x27BDFFE0)    # addiu sp,sp,-0x20
        self.assertEqual(words[2], 0x8C43A86C)    # lw v1,-0x5794(v0), as the game's FUN_0030ce20 reads it
        self.assertEqual(words[12], 0x0C086B7C)   # jal 0x21adf0
        self.assertEqual(words[26], 0x03E00008)   # jr ra

    def test_the_executable_is_patched_once_and_only_the_expected_release(self):
        import hashlib
        exe = fake_executable()
        sha = hashlib.sha256(LOOKUP_ORIGINAL).hexdigest()
        patched = tt.patch_track_lookup(exe, original_sha256=sha)
        self.assertEqual(patched[0x140:0x1B0], tt.track_lookup_code())
        # Only the code and the CRC word change, and PCSX2's CRC (the XOR of the words) stays.
        self.assertEqual(patched[:tt.CRC_WORD] + patched[tt.CRC_WORD + 4:0x140] + patched[0x1B0:],
                         exe[:tt.CRC_WORD] + exe[tt.CRC_WORD + 4:0x140] + exe[0x1B0:])
        self.assertNotEqual(patched[tt.CRC_WORD:tt.CRC_WORD + 4], bytes(4))
        self.assertEqual(tt.elf_crc(patched), tt.elf_crc(exe))
        self.assertEqual(tt.patch_track_lookup(patched, original_sha256=sha), patched)
        crowded = bytearray(exe)                 # program headers that run past the CRC word: no room
        struct.pack_into("<H", crowded, 0x2C, 7)
        with self.assertRaisesRegex(ValueError, "unused header bytes"):
            tt.patch_track_lookup(bytes(crowded), original_sha256=sha)
        with self.assertRaisesRegex(ValueError, "not the USA release"):
            tt.patch_track_lookup(exe)                         # the real game's bytes are expected
        with self.assertRaisesRegex(ValueError, "not an ELF"):
            tt.patch_track_lookup(b"MZ" + exe[2:], original_sha256=sha)


class TransferExportTests(unittest.TestCase):
    """The export of a level moved to another track (native_edit.prepare_changes with ``transfer``)
    in a generated game folder: the level's track, a race-only track, STAGEHED.BIN and PRGDATA.BIN."""

    GOALS = (280000.0, 200000.0, 60000.0)

    def setUp(self):
        import tempfile
        from resources.crash_events import (CrashEvent, CRASHBREAKER_OFFSET, STAGE_KEYS, STAGE_STRIDE,
                                            STAGE_TABLE, THRESHOLDS_OFFSET, bgd_path, stagehed_path)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        level = bytearray(level_track())
        struct.pack_into("<3f", level, LEVEL + THRESHOLDS_OFFSET, *self.GOALS)
        struct.pack_into("<I", level, LEVEL + CRASHBREAKER_OFFSET, 8)
        self.level = bytes(level)
        self.event = CrashEvent("1G0007EUC3V1", "US_C1_V1", "Example", 96, 0, STAGE_TABLE, LEVEL, levels.EVENT,
                                self.GOALS, self.GOALS, 8, 8)
        stage = bytearray(STAGE_TABLE + 2 * STAGE_STRIDE)
        struct.pack_into("<QQ", stage, STAGE_TABLE + STAGE_KEYS, OLD_TRACK, KEY)
        struct.pack_into("<3f", stage, STAGE_TABLE + THRESHOLDS_OFFSET, *self.GOALS)
        struct.pack_into("<I", stage, STAGE_TABLE + CRASHBREAKER_OFFSET, 8)
        progression = bytearray(0x100)
        struct.pack_into("<QQ", progression, 0x40, OLD_TRACK, KEY)
        self.files = {bgd_path(root, "US_C1_V1"): self.level, bgd_path(root, "US_P1_V1"): race_track(),
                      stagehed_path(root): bytes(stage), root / tt.PRGDATA: bytes(progression),
                      root / tt.EXECUTABLE: fake_executable()}
        import hashlib
        from unittest import mock
        patcher = mock.patch.object(tt, "TRACK_LOOKUP_SHA256", hashlib.sha256(LOOKUP_ORIGINAL).hexdigest())
        patcher.start()
        self.addCleanup(patcher.stop)
        for path, data in self.files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.names = {path: path.relative_to(root).as_posix() for path in self.files}
        old, new = junctions()
        staged, self.host = tt.staged_track(root, self.event, "US_P1_V1")
        self.plan = rl.relocate(level_schedule(), sg.read_grid(self.level, LEVEL), places.ROADS, old, new,
                                approach=22, new_roads=NEW_ROADS, new_schedule=tw.read_waves(staged, HOST_BLOCK))

    def prepare(self, **options):
        from resources.native_edit import prepare_changes
        options = {"transfer": ("US_P1_V1", (self.plan.mover,)), "waves": self.plan.schedule,
                   "start_grid": self.plan.grid, "expected_start_grid": sg.read_grid(self.level, LEVEL), **options}
        return prepare_changes(self.root, self.event, read_groups(self.level, levels.EVENT), (300000, 180000, 70000),
                               expected_orders=read_groups(self.level, levels.EVENT), **options)

    def test_the_level_goes_to_the_new_track_with_its_edits(self):
        from resources.crash_events import THRESHOLDS_OFFSET, bgd_path, load_crash_events, stagehed_path
        changes = self.prepare()
        track, stage, progression = (self.names[bgd_path(self.root, "US_P1_V1")], self.names[stagehed_path(self.root)],
                                     tt.PRGDATA)
        self.assertEqual(set(changes), {track, stage, progression, tt.EXECUTABLE})   # not the level's own track
        self.assertEqual(changes[tt.EXECUTABLE][1][0x140:0x1B0], tt.track_lookup_code())
        for rel, (before, after) in changes.items():
            self.assertEqual(before, (self.root / rel).read_bytes())
            self.assertEqual(len(before), len(after))
        edited = changes[track][1]
        host = self.host
        self.assertEqual(tt.directory(edited)[0], (RACE_KEY, KEY))
        self.assertEqual(tw.read_waves(edited, HOST_BLOCK).waves, self.plan.schedule.waves)
        self.assertEqual(sg.read_grid(edited, host.descriptor),   # (as stored: 32-bit floats)
                         sg.read_grid(sg.write_grid(self.level, LEVEL, self.plan.grid), LEVEL))
        self.assertEqual(struct.unpack_from("<3f", edited, host.descriptor + THRESHOLDS_OFFSET), (300000, 180000, 70000))
        gate = struct.unpack_from("<7f", edited, host.grid_offset + tt.GATES + 0x20)
        self.assertAlmostEqual(gate[0], 5010.0, delta=0.01)           # the race gates moved with the level
        for rel in (stage, progression):
            self.assertEqual(changes[rel][1].count(struct.pack("<QQ", TRACK, KEY)), 1)
            self.assertEqual(changes[rel][1].count(struct.pack("<QQ", OLD_TRACK, KEY)), 0)
        self.assertEqual(struct.unpack_from("<3f", changes[stage][1], self.event.stage_offset + THRESHOLDS_OFFSET),
                         (300000, 180000, 70000))

    def test_a_moved_level_with_big_goals_gets_both_patches_of_the_executable(self):
        import hashlib
        from unittest import mock
        from editor import test_goal_text as goals
        from resources import goal_text as gt
        from resources.native_edit import prepare_changes
        exe = goals.fake_executable()
        (self.root / tt.EXECUTABLE).write_bytes(exe)
        with mock.patch.object(tt, "TRACK_LOOKUP_SHA256", hashlib.sha256(goals.LOOKUP_ORIGINAL).hexdigest()):
            changes = prepare_changes(
                self.root, self.event, read_groups(self.level, levels.EVENT), (1_400_000, 180000, 70000),
                transfer=("US_P1_V1", (self.plan.mover,)), waves=self.plan.schedule, big_goals=True)
            self.assertEqual(changes[tt.EXECUTABLE], (exe, gt.patch_goal_text(tt.patch_track_lookup(exe))))

    def test_a_moved_level_takes_its_car_and_its_times_along(self):
        from editor.test_program_patch import whole_executable, whole_hashes
        from resources import crash_timer as ct, tour_car as tc
        from resources.crash_events import bgd_path, stagehed_path
        whole_hashes(self)
        exe, car = whole_executable(), tc.car_bytes(("HEVY", "CAR1"))
        (self.root / tt.EXECUTABLE).write_bytes(exe)
        for path, offset in ((bgd_path(self.root, "US_C1_V1"), LEVEL), (stagehed_path(self.root), self.event.stage_offset)):
            data = path.read_bytes()
            path.write_bytes(data[:offset] + car + data[offset + 16:])
        self.level = ct.write_times(bgd_path(self.root, "US_C1_V1").read_bytes(), LEVEL, (20, 90))
        bgd_path(self.root, "US_C1_V1").write_bytes(self.level)          # (times it had before the move)
        track, stage = self.names[bgd_path(self.root, "US_P1_V1")], self.names[stagehed_path(self.root)]
        for options, given, times, program in (
                ({}, ("HEVY", "CAR1"), (20, 90), ()),
                (dict(tour_car=("COMP", ""), times=(30, 60)), ("COMP", ""), (30, 60),
                 (ct.patch_crash_timer, tc.patch_tour_car))):
            with self.subTest(options):
                changes = self.prepare(**options)
                edited = changes[track][1]
                self.assertEqual(ct.read_times(edited, self.host.descriptor), times)
                self.assertEqual(tc.read_car(edited, self.host.descriptor), given)
                self.assertEqual(tc.read_car(changes[stage][1], self.event.stage_offset), given)
                expected = tt.patch_track_lookup(exe)
                for patch in program:
                    expected = patch(expected)
                self.assertEqual(changes[tt.EXECUTABLE], (exe, expected))

    def test_what_a_move_to_another_track_refuses(self):
        from resources.native_edit import prepare_many
        lane = self.plan.schedule.waves[0].lanes[0]
        tram = replace(lane, vehicles=(replace(lane.vehicles[0], kind=tw.TRAM_TYPE),) + lane.vehicles[1:])
        trams = replace(self.plan.schedule, waves=(replace(self.plan.schedule.waves[0],
                                                           lanes=(tram,) + self.plan.schedule.waves[0].lanes[1:]),)
                        + self.plan.schedule.waves[1:])
        with self.assertRaisesRegex(ValueError, "not loaded by this event as a tram"):
            self.prepare(waves=trams)      # the level does not load the tram: add it in Models
        with self.assertRaisesRegex(ValueError, "keeps its own start grid"):
            self.prepare(start_grid_from=self.event)
        with self.assertRaisesRegex(ValueError, "already on that track"):
            self.prepare(transfer=("US_C1_V1", ()))
        other = replace(self.event, key="1G0008EUC3V1")
        options = dict(transfer=("US_P1_V1", ()))
        with self.assertRaisesRegex(ValueError, "takes only one"):
            prepare_many(self.root, [(self.event, read_groups(self.level, levels.EVENT), None,
                                      dict(waves=self.plan.schedule, **options)),
                                     (other, read_groups(self.level, levels.EVENT), None, options)])

    def test_the_tram_goes_with_the_level_or_is_added_there(self):
        from resources.crash_events import bgd_path
        schedule = self.plan.schedule
        lane = schedule.waves[0].lanes[0]
        lane = replace(lane, vehicles=(replace(lane.vehicles[0], model=tw.TRAM_MODEL, kind=tw.TRAM_TYPE),)
                       + lane.vehicles[1:])
        first = replace(schedule.waves[0], lanes=(lane,) + schedule.waves[0].lanes[1:])
        trams = replace(schedule, waves=(first,) + schedule.waves[1:],
                        models={**schedule.models, tw.TRAM_MODEL: tw.TRAM_GROUP})
        track = self.names[bgd_path(self.root, "US_P1_V1")]
        # Added once the level is on the new track (page Models), as on its own track.
        changes = self.prepare(waves=trams, model_additions=(tw.TRAM_MODEL,))
        self.assertEqual(tw.header_models(changes[track][1], HOST_BLOCK), (tw.TRAM_MODEL,))
        self.assertEqual(tw.read_waves(changes[track][1], HOST_BLOCK).waves, trams.waves)
        # Loaded by the level on its own track: the move carries it.
        bgd_path(self.root, "US_C1_V1").write_bytes(with_tram(self.level))
        changes = self.prepare(waves=trams)
        self.assertEqual(tw.header_models(changes[track][1], HOST_BLOCK), (tw.TRAM_MODEL,))
        self.assertEqual(tw.read_waves(changes[track][1], HOST_BLOCK).waves, trams.waves)

    def test_the_level_goes_next_to_the_tracks_own_edited_levels(self):
        from resources.crash_events import bgd_path
        track = self.names[bgd_path(self.root, "US_P1_V1")]
        edited = bytearray(race_track())
        edited[0x3000:0x3010] = b"\x5A" * 0x10        # an edit of the track's own level, earlier in the export
        current = {track: bytes(edited)}
        event = tt.stage_for_export(self.root, self.event, "US_P1_V1", (), current)
        self.assertEqual(current[track][0x3000:0x3010], b"\x5A" * 0x10)
        self.assertEqual(tt.directory(current[track])[0], (RACE_KEY, KEY))
        self.assertEqual((event.track, event.bgd_stage_offset, event.event_offset), ("US_P1_V1", 0x1000, HOST_BLOCK))
        with self.assertRaisesRegex(ValueError, "takes only one"):
            tt.stage_for_export(self.root, replace(self.event, key="1G0008EUC3V1"), "US_P1_V1", (), current)

    def test_the_export_folder_takes_the_new_track_and_prgdata(self):
        import tempfile
        from resources.native_edit import export_resources
        changes = self.prepare()
        with tempfile.TemporaryDirectory() as out:
            folder = export_resources(self.root, Path(out), self.event, changes)
            for rel, (_before, after) in changes.items():
                self.assertEqual((folder / rel).read_bytes(), after)

    def test_the_m_and_p_tracks_are_too_big_for_split_screen(self):
        for track, alone in (("EU_P2_V1", True), ("AS_M1_V2", True), ("US_M1_V1", True), ("AS_C1_V2", False),
                             ("US_C3_V1", False), ("", False), ("?", False)):
            with self.subTest(track):
                self.assertIs(tt.one_player_only(track), alone)

    def test_tracks_a_level_can_move_to_and_their_names(self):
        from resources.crash_events import bgd_path
        self.assertEqual(tt.transfer_targets(self.root), ["US_P1_V1"])   # US_C1_V1 has no online race stage
        crash = bytearray(race_track())                                    # a track with a Crash level of its own
        struct.pack_into("<Q", crash, tt.HEADER_KEYS, encode_identifier("1G0042USC1V2"))
        bgd_path(self.root, "US_C1_V2").parent.mkdir(parents=True, exist_ok=True)
        bgd_path(self.root, "US_C1_V2").write_bytes(bytes(crash))
        self.assertEqual(tt.transfer_targets(self.root), ["US_C1_V2", "US_P1_V1"])
        self.assertEqual(tt.variant_names(self.root), {})               # an executable without the track table
        exe = bytearray(tt.VARIANT_LABELS + 4 * tt.VARIANT_COUNT)
        text = bytearray(0x10 + 8 + 0x40)
        struct.pack_into("<2I", text, 8, 2, 0x10)
        struct.pack_into("<3I", text, 0x10, 0x20, 0x20, 0x20 + 2 * len("KINGS OF THE ROAD WESTBOUND\0"))
        text[0x20:0x20 + 56] = "KINGS OF THE ROAD WESTBOUND\0".encode("utf-16le")
        for index in range(tt.VARIANT_COUNT):
            struct.pack_into("<Q", exe, tt.VARIANTS + 8 * index, TRACK)
            struct.pack_into("<I", exe, tt.VARIANT_LABELS + 4 * index, 1)
        (self.root / tt.EXECUTABLE).write_bytes(bytes(exe))
        (self.root / "DATA" / "GLOBALUS.BIN").write_bytes(bytes(text))
        self.assertEqual(tt.variant_names(self.root), {"US_P1_V1": "Kings Of The Road Westbound"})
        struct.pack_into("<I", exe, tt.VARIANT_LABELS, 9)               # a label the text table does not have
        (self.root / tt.EXECUTABLE).write_bytes(bytes(exe))
        self.assertEqual(tt.variant_names(self.root), {})


if __name__ == "__main__":
    unittest.main()
