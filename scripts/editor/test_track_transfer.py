"""Putting a Crash level on a track without Crash events (resources/track_transfer.py), on generated files."""
from dataclasses import replace
import math
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import encode_identifier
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


def level_schedule():
    """The level's waves at test_relocate's old junction: queues on roads 0 and 1, speeds on roads 0, 2 and 5."""
    car = places.car
    first = TrafficWave(0.0, (WaveLane(0, 0, 100.0, 3, (car(250.0), car(235.0), car(220.0))),
                              WaveLane(1, 0, 100.0, 1, (car(260.0), car(time=2.0)))),
                        (LaneSpeed(0, 0, 0.0), LaneSpeed(2, 0, 60.0)))
    later = TrafficWave(5.0, (WaveLane(0, 0, 100.0, 0, (car(time=6.0),)),),
                        (LaneSpeed(0, 0, 20.0), LaneSpeed(5, 0, 70.0)))
    return WaveSchedule((first, later), tuple(TrafficSource((k,), (0,)) for k in range(8)), {"COMPCAR14": 0})


def camera_file(paths):
    """A KFS camera file: (key, size, offset) entries, each path's data at 0x800 + offset: (1, frames,
    frames * 0x20, x), then 0x20-byte frames with the camera point at +4."""
    data = bytearray(tt.CAMERA_DATA)
    struct.pack_into("<I", data, 0, len(paths))
    chunks = bytearray()
    for number, (key, points, x) in enumerate(paths):
        chunk = struct.pack("<3If", 1, len(points), 0x20 * len(points), x) + b"".join(
            struct.pack("<I3f4f", 7 + k, *point, 0.25, 0.5, 0.75, 1.0) for k, point in enumerate(points))
        struct.pack_into("<QII", data, 8 + 16 * number, key, len(chunk), len(chunks))
        chunks += chunk
    return bytes(data + chunks)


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

    def test_levels_with_trams_or_header_models_are_refused(self):
        schedule = tw.read_waves(self.level, levels.EVENT)
        tt.check_level(self.level, levels.EVENT, schedule)
        for offset, value in ((0xB4, 3), (0x08, 1)):
            edited = bytearray(self.level)
            struct.pack_into("<I", edited, levels.EVENT + offset, value)
            with self.assertRaisesRegex(ValueError, "extra models"):
                tt.check_level(bytes(edited), levels.EVENT, schedule)
        wave = schedule.waves[0]
        lane = wave.lanes[0]
        lane = replace(lane, vehicles=lane.vehicles + (replace(lane.vehicles[0], kind=tw.TRAM_TYPE),))
        trams = replace(schedule, waves=(replace(wave, lanes=(lane,) + wave.lanes[1:]),) + schedule.waves[1:])
        with self.assertRaisesRegex(ValueError, "trams"):
            tt.check_level(self.level, levels.EVENT, trams)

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
        self.assertEqual(sorted(path for path, _length, ok in entries if ok), [20, 21, 22, 23])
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
        old, new = junctions()
        holder = WaveSchedule((TrafficWave(0.0, (), (LaneSpeed(0, 0, 40.0),)),),
                              (TrafficSource((20,), (0,)), TrafficSource((22,), (0,))), {"COMPCAR14": 0})
        plan = rl.relocate(level_schedule(), sg.read_grid(self.level, LEVEL), places.ROADS, old, new, approach=22,
                           new_roads=NEW_ROADS, new_schedule=holder)
        self.assertEqual([plan.schedule.lane_path(lane) for lane in plan.schedule.waves[0].lanes], [20])
        self.assertIn("Roads with no traffic source in the event block (their lanes were left out): P21.",
                      plan.notes)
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

    def test_the_second_camera_is_found_by_the_level_number(self):
        self.assertEqual(tt.after_key(3), encode_identifier("000000000003"))
        self.assertEqual(tt.after_key(100), encode_identifier("000000000100"))
        for level in (0, 101):
            with self.assertRaisesRegex(ValueError, "1 to 100"):
                tt.after_key(level)

    def test_both_cameras_move_with_the_level(self):
        mover = rl.Mover((0.0, 0.0, 0.0), (5000.0, 10.0, 0.0), math.pi / 2)
        kfs = camera_file(((KEY, ((10.0, 2.0, 0.0), (0.0, 3.0, 20.0)), 0.0),
                           (tt.after_key(7), ((1.0, 1.0, 1.0),), 20.0)))
        moved = tt.move_camera(kfs, KEY, mover)
        points = [tt.CAMERA_DATA + 0x10 + 0x20 * k + 4 for k in range(2)]
        for at, expected in zip(points, ((5000.0, 12.0, 10.0), (4980.0, 13.0, 0.0))):
            for value, want in zip(struct.unpack_from("<3f", moved, at), expected):
                self.assertAlmostEqual(value, want, places=3)
        changed = {i for i, (a, b) in enumerate(zip(kfs, moved)) if a != b}
        self.assertLessEqual(changed, {i for at in points for i in range(at, at + 12)})   # positions only
        second = tt.CAMERA_DATA + 0x50                     # the second path follows the first (0x10 + 2 * 0x20)
        after = tt.move_camera(kfs, tt.after_key(7), mover)
        self.assertEqual(struct.unpack_from("<3If", after, second), (1, 1, 0x20, 20.0))
        for value, want in zip(struct.unpack_from("<3f", after, second + 0x14), (4999.0, 11.0, 1.0)):
            self.assertAlmostEqual(value, want, places=3)
        self.assertEqual(after[:second], kfs[:second])
        with self.assertRaisesRegex(ValueError, "no path for this level"):
            tt.move_camera(kfs, tt.after_key(8), mover)
        broken = bytearray(kfs)
        struct.pack_into("<I", broken, tt.CAMERA_DATA, 2)
        with self.assertRaisesRegex(ValueError, "researched layout"):
            tt.move_camera(bytes(broken), KEY, mover)


if __name__ == "__main__":
    unittest.main()
