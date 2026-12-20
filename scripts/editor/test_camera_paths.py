"""The intro and score camera paths of a level (resources/camera_paths.py), on generated files."""
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import encode_identifier
from resources import camera_paths as cam, relocate as rl

EVENT_KEY = "1G0007EUC3V1"
KEY = encode_identifier(EVENT_KEY)
FLAGS, FIELD_OF_VIEW = 0x80000020, 190 << 8          # a keyframe that moves on; about 89 degrees


def turn(angle_degrees, axis):
    """The quaternion (x, y, z, w) of a turn about the x, y or z axis."""
    half = math.radians(angle_degrees) / 2
    q = [0.0, 0.0, 0.0, math.cos(half)]
    q["xyz".index(axis)] = math.sin(half)
    return tuple(q)


def product(a, b):
    """Hamilton product: the turn b, then the turn a."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


LOOK = product(turn(40, "y"), turn(12, "x"))         # turned 40 degrees, looking down 12


def camera_file(paths, last_sector=False):
    """A KFS camera file: (key, size, offset) entries, each path's data at 0x800 + offset: (1, frames,
    frames * 0x20, x), then 0x20-byte keyframes (time, point, packed rotation, flags, field of view, 0).
    With ``last_sector`` the last entry declares a whole sector and the file ends right after its data,
    as in the game's two files."""
    data = bytearray(cam.CAMERA_DATA)
    struct.pack_into("<I", data, 0, len(paths))
    chunks = bytearray()
    for number, (key, points, x) in enumerate(paths):
        chunk = struct.pack("<3If", 1, len(points), 0x20 * len(points), x) + b"".join(
            struct.pack("<f3f4I", 0.5 * k, *point, cam.pack_rotation(LOOK), FLAGS, FIELD_OF_VIEW, 0)
            for k, point in enumerate(points))
        size = 0x800 if last_sector and number == len(paths) - 1 else len(chunk)
        struct.pack_into("<QII", data, 8 + 16 * number, key, size, len(chunks))
        chunks += chunk
    return bytes(data + chunks)


def angle(a, b):
    dot = sum(p * q for p, q in zip(a, b)) / (math.hypot(*a) * math.hypot(*b))
    return math.degrees(math.acos(max(-1.0, min(1.0, dot))))


def assert_turned(test, word, turned, mover, tolerance=3.0):
    """The up and look axes of ``turned`` are those of ``word`` turned by ``mover``, within the precision
    of the packing (the game's own words are up to about 2.3 degrees off an exact turn)."""
    before, after = cam.camera_axes(cam.unpack_rotation(word)), cam.camera_axes(cam.unpack_rotation(turned))
    origin = mover.point((0.0, 0.0, 0.0))
    for i in (3, 6):
        want = [b - a for a, b in zip(origin, mover.point(before[i:i + 3]))]
        test.assertLess(angle(after[i:i + 3], want), tolerance)


STRAIGHT = (tuple((float(x), 10.0, 0.0) for x in range(0, 401, 5)), 100.0, 300.0)   # car at 100, junction at 300


def street(corners, start, sides=(-30.0, 30.0), bridge=None):
    """The car's road at a place, as relocate.Mover.rails has it: a point every 5 units along ``corners``, the
    car at ``start``, the outermost lanes at ``sides`` and a ``bridge`` (distance, height over the road)."""
    points, at = [], 0.0
    for a, b in zip(corners, corners[1:]):
        steps = round(math.hypot(b[0] - a[0], b[2] - a[2]) / 5.0)
        points += [tuple(a[k] + (b[k] - a[k]) * i / steps for k in range(3)) for i in range(steps)]
    points.append(corners[-1])
    heights = tuple(bridge[1] if bridge is not None and k * 5.0 == bridge[0] else None for k in range(len(points)))
    return tuple(points), start, start + 200.0, heights, (sides,) * len(points)


def keyframes(kfs, key, times, fovs, last_flags, flags=None):
    """``kfs`` with the times, fields of view, ``flags`` (when given) and last flags of the path of ``key`` set."""
    data = bytearray(kfs)
    start, frames = cam._frames(kfs, key)
    for k, (time, fov) in enumerate(zip(times, fovs)):
        struct.pack_into("<f", data, start + 0x20 * k, time)
        data[start + 0x20 * k + 0x19] = fov
        if flags is not None:
            struct.pack_into("<I", data, start + 0x20 * k + 0x14, flags[k])
    struct.pack_into("<I", data, start + 0x20 * (frames - 1) + 0x14, last_flags)
    return bytes(data)


def over_road(point, road):
    """(horizontal distance from ``point`` to the polyline ``road``, height of ``point`` over the road there)."""
    best = None
    for a, b in zip(road, road[1:]):
        dx, dz = b[0] - a[0], b[2] - a[2]
        t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[2] - a[2]) * dz) / (dx * dx + dz * dz)))
        gap = math.hypot(a[0] + dx * t - point[0], a[2] + dz * t - point[2])
        if best is None or gap < best[0]:
            best = (gap, point[1] - (a[1] + (b[1] - a[1]) * t))
    return best


def assert_points(test, found, expected):
    test.assertEqual(len(found), len(expected))
    for point, want in zip(found, expected):
        for value, wanted in zip(point, want):
            test.assertAlmostEqual(value, wanted, places=3)


class CameraPathTests(unittest.TestCase):
    def test_the_rotation_is_unpacked_as_the_game_does_it(self):
        """FUN_00446a90: ring k and place j from bits 14-31, |w| * 1023 in bits 0-9, signs in bits 10-13."""
        self.assertEqual(cam.unpack_rotation(0x3FF), (0.0, 0.0, 0.0, 1.0))           # no turn
        self.assertEqual(cam.camera_axes((0.0, 0.0, 0.0, 1.0)), (1, 0, 0, 0, 1, 0, 0, 0, 1))
        x, y, z, w = cam.unpack_rotation(0)                                            # half a turn about +y
        self.assertAlmostEqual(y, 1.0)
        self.assertEqual((x, z, w), (0.0, 0.0, 0.0))
        k, j, s = 18, 1, 550                       # a word of the game's INTRO.KFS: 0x00514626
        word = (k * k + j) << 14 | 0x400 | s
        self.assertEqual(word, 0x00514626)
        r = math.sqrt(1 - (s / 1023) ** 2)
        x, y = -r * math.sin(math.pi / 2 * j / (2 * k)), r * math.cos(math.pi / 2 * k / 511)
        expected = (x, y, math.sqrt(1 - x * x - y * y - (s / 1023) ** 2), s / 1023)
        for value, wanted in zip(cam.unpack_rotation(word), expected):
            self.assertAlmostEqual(value, wanted, places=9)
        for bit, axis in ((0x800, 1), (0x1000, 2), (0x2000, 3)):
            flipped = cam.unpack_rotation(word | bit)
            self.assertAlmostEqual(flipped[axis], -expected[axis], places=9)
        # The camera looks along the third row (at): with no turn, along +z.
        self.assertEqual(cam.look_direction(0x3FF), (0, 0, 1))

    def test_packing_keeps_the_camera_axes(self):
        for yaw in range(-180, 180, 15):
            for pitch in (-40, -12, 0, 7, 30):
                for roll in (0, 5):
                    q = product(turn(yaw, "y"), product(turn(pitch, "x"), turn(roll, "z")))
                    word = cam.pack_rotation(q)
                    axes, want = cam.camera_axes(cam.unpack_rotation(word)), cam.camera_axes(q)
                    for i in (0, 3, 6):
                        self.assertLess(angle(axes[i:i + 3], want[i:i + 3]), 3.0, (yaw, pitch, roll))
                    again = cam.pack_rotation(cam.unpack_rotation(word))
                    self.assertEqual(cam.camera_axes(cam.unpack_rotation(again)), axes)
        with self.assertRaisesRegex(ValueError, "cannot be zero"):
            cam.pack_rotation((0.0, 0.0, 0.0, 0.0))

    def test_a_turned_level_turns_the_camera_with_it(self):
        word = cam.pack_rotation(LOOK)
        for degrees in (90, -31.17, 180, 5):
            mover = rl.Mover((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), math.radians(degrees))
            assert_turned(self, word, cam.turn_rotation(word, mover.angle), mover)
        self.assertEqual(cam.turn_rotation(word, 0.0), word)                        # no turn keeps the word
        self.assertEqual(cam.turn_rotation(word, 2 * math.pi), word)
        # Mover.point turns (0, 0, 1) to (-1, 0, 0) at 90 degrees: a camera looking along +z then looks along -x.
        assert_points(self, [rl.Mover((0, 0, 0), (0, 0, 0), math.pi / 2).point((0.0, 0.0, 1.0))], [(-1.0, 0.0, 0.0)])
        self.assertLess(angle(cam.look_direction(cam.turn_rotation(0x3FF, math.pi / 2)), (-1.0, 0.0, 0.0)), 1.0)

    def test_a_moved_level_s_intro_flies_along_the_car_s_road(self):
        kfs = camera_file(((cam.after_key(1), ((1.0, 1.0, 1.0),), 0.0), (KEY, ((0.0, 0.0, 0.0),) * 4, 0.0)))
        kfs = keyframes(kfs, KEY, times=(0.0, 3.0, 6.0, 12.0), fovs=(145, 190, 190, 125), last_flags=0x80000800,
                        flags=(0x80000000, 0x80000010, 0x80000000, 0))    # cuts and a linear blend in between
        made = cam.follow_rail(kfs, KEY, STRAIGHT, intro=True)
        start, frames = cam._frames(made, KEY)
        rows = [struct.unpack_from("<f3fIIBB", made, start + 0x20 * k) for k in range(frames)]
        # From 20 units behind the car (at 100) to 25 before the junction (at 300), at an even speed over
        # the intro's own times, rising from 5 to 8 units over the road (at height 10).
        assert_points(self, [r[1:4] for r in rows],
                      ((80.0, 15.0, 0.0), (128.75, 15.75, 0.0), (177.5, 16.5, 0.0), (275.0, 18.0, 0.0)))
        self.assertEqual([r[0] for r in rows], [0.0, 3.0, 6.0, 12.0])
        self.assertEqual([r[5] for r in rows], [cam.SMOOTH] * 3 + [0x80000800])   # the last keeps its flags
        self.assertEqual({r[7] for r in rows}, {190})                               # the level's usual view
        # Each looks 40 units ahead along the road (the last at the junction), a little down; up is up.
        for (_, x, y, _, word, *_), ahead in zip(rows, (120.0, 168.75, 217.5, 300.0)):
            self.assertLess(angle(cam.look_direction(word), (ahead - x, 11.5 - y, 0.0)), 1.5)
            self.assertGreater(cam.camera_axes(cam.unpack_rotation(word))[4], 0.9)
        self.assertEqual(len(made), len(kfs))
        self.assertEqual(made[:start], kfs[:start])             # the other level's path and the directory stay

    def test_a_moved_level_s_score_camera_runs_along_the_car_s_road_through_the_junction(self):
        kfs = camera_file(((cam.after_key(7), ((0.0, 0.0, 0.0),) * 5, 20.0),))
        made = cam.follow_rail(kfs, cam.after_key(7), STRAIGHT, intro=False)
        # From 160 units before the junction to 100 past it (here the end of the road), 7 units over the road.
        assert_points(self, cam.points(made, cam.after_key(7)),
                      [(x, 17.0, 0.0) for x in (140.0, 205.0, 270.0, 335.0, 400.0)])
        start, frames = cam._frames(made, cam.after_key(7))
        for k in range(frames):                                # times, flags and field of view stay
            at = start + 0x20 * k
            self.assertEqual((made[at:at + 4], made[at + 0x14:at + 0x20]), (kfs[at:at + 4], kfs[at + 0x14:at + 0x20]))
        self.assertEqual(struct.unpack_from("<3If", made, cam.CAMERA_DATA), (1, 5, 0xA0, 20.0))
        # Each looks 40 units on along the road and 4 lower, as the game's score camera does, even
        # where that runs past the end of the road.
        for word in (struct.unpack_from("<I", made, start + 0x20 * k + 0x10)[0] for k in range(frames)):
            self.assertLess(angle(cam.look_direction(word), (40.0, -4.0, 0.0)), 1.5)

    def test_under_a_bridge_the_cameras_fly_lower(self):
        clear = tuple(6.0 if 180.0 <= p[0] <= 200.0 else None for p in STRAIGHT[0])   # 6 units up at x 180-200
        rail = (*STRAIGHT, clear)
        kfs = camera_file(((KEY, ((0.0, 0.0, 0.0),) * 5, 0.0), (cam.after_key(3), ((0.0, 0.0, 0.0),) * 6, 0.0)))
        kfs = keyframes(kfs, KEY, times=(0.0, 4.0, 8.0, 12.0, 16.0), fovs=(190,) * 5, last_flags=0x80000800)
        # The intro at 80, 128.75, 177.5, 226.25 and 275: the three whose stretch meets the bridge stay
        # 2.5 under it (3.5 over the road, at height 10), the others rise from 5 to 8 as usual.
        heights = [round(p[1] - 10.0, 6) for p in cam.points(cam.follow_rail(kfs, KEY, rail, True), KEY)]
        self.assertEqual(heights, [5.0, 3.5, 3.5, 3.5, 8.0])
        # The score camera at 140, 192, 244, 296, 348 and 400.
        heights = [round(p[1] - 10.0, 6) for p in cam.points(cam.follow_rail(kfs, cam.after_key(3), rail, False),
                                                              cam.after_key(3))]
        self.assertEqual(heights, [3.5, 3.5, 3.5, 7.0, 7.0, 7.0])
        for bridge, lowest in ((4.5, 12.0), (3.0, 11.5)):        # lower bridges: never under 1.5 over the road
            low = (*STRAIGHT, tuple(bridge if c else None for c in clear))
            self.assertEqual(min(p[1] for p in cam.points(cam.follow_rail(kfs, KEY, low, True), KEY)), lowest)

    def test_from_a_far_start_the_intro_begins_nearer_the_junction(self):
        rail = (tuple((float(x), 0.0, 0.0) for x in range(0, 2001, 5)), 100.0, 1900.0)
        kfs = keyframes(camera_file(((KEY, ((0.0, 0.0, 0.0),) * 4, 0.0),)), KEY, times=(0.0, 1.0, 2.0, 4.0),
                        fovs=(190,) * 4, last_flags=0x80000800)
        # 1,795 units in 4 seconds would be a blur: at most 45 a second, ending 25 before the junction.
        xs = [p[0] for p in cam.points(cam.follow_rail(kfs, KEY, rail, True), KEY)]
        assert_points(self, [(x, 0.0, 0.0) for x in xs], [(x, 0.0, 0.0) for x in (1695.0, 1740.0, 1785.0, 1875.0)])

    def test_on_a_bending_road_the_cameras_stay_over_it(self):
        corner = [(float(x), 0.0, 0.0) for x in range(0, 201, 5)] + [(200.0, 3.0, float(z)) for z in range(5, 201, 5)]
        rail = (tuple(corner), 60.0, 200.0)                   # the junction at the corner, the road climbs after it
        kfs = camera_file(((KEY, ((0.0, 0.0, 0.0),) * 6, 0.0), (cam.after_key(2), ((0.0, 0.0, 0.0),) * 9, 0.0)))
        for key, intro, low, high in ((KEY, True, 5.0, 8.0), (cam.after_key(2), False, 7.0, 7.0)):
            for point in cam.points(cam.follow_rail(kfs, key, rail, intro), key):
                gap, height = over_road(point, corner)
                self.assertLess(gap, 0.01, (key, point))         # right over the road's centre line
                self.assertTrue(low - 0.01 <= height <= high + 0.01, (key, point, height))
        with self.assertRaisesRegex(ValueError, "too short"):
            cam.follow_rail(kfs, KEY, (((0.0, 0.0, 0.0),), 0.0, 0.0), True)

    def test_both_files_of_a_level_follow_the_road(self):
        intro = camera_file(((KEY, ((0.0, 0.0, 0.0),) * 3, 0.0),))
        after = camera_file(((cam.after_key(4), ((0.0, 0.0, 0.0),) * 2, 0.0),))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "DATA").mkdir()
            (root / cam.INTRO).write_bytes(intro)
            (root / cam.AFTER).write_bytes(after)
            files = cam.rail_level_cameras(root, EVENT_KEY, 4, STRAIGHT)
            self.assertEqual(files[cam.INTRO], cam.follow_rail(intro, KEY, STRAIGHT, True))
            self.assertEqual(files[cam.AFTER], cam.follow_rail(after, cam.after_key(4), STRAIGHT, False))
            self.assertEqual((root / cam.INTRO).read_bytes(), intro)    # the game folder is only read
            with self.assertRaisesRegex(ValueError, r"^AFTER\.KFS: The camera file has no path for this level\."):
                cam.rail_level_cameras(root, EVENT_KEY, 5, STRAIGHT)

    def test_the_score_camera_is_found_by_the_level_number(self):
        self.assertEqual(cam.after_key(3), encode_identifier("000000000003"))
        self.assertEqual(cam.after_key(100), encode_identifier("000000000100"))
        for level in (0, 101):
            with self.assertRaisesRegex(ValueError, "1 to 100"):
                cam.after_key(level)

    def test_both_cameras_move_with_the_level(self):
        mover = rl.Mover((0.0, 0.0, 0.0), (5000.0, 10.0, 0.0), math.pi / 2)
        kfs = camera_file(((KEY, ((10.0, 2.0, 0.0), (0.0, 3.0, 20.0)), 0.0),
                           (cam.after_key(7), ((1.0, 1.0, 1.0),), 20.0)))
        moved = cam.move_camera(kfs, KEY, mover)
        frames = [cam.CAMERA_DATA + 0x10 + 0x20 * k for k in range(2)]
        assert_points(self, cam.points(moved, KEY), ((5000.0, 12.0, 10.0), (4980.0, 13.0, 0.0)))
        changed = {i for i, (a, b) in enumerate(zip(kfs, moved)) if a != b}
        self.assertLessEqual(changed, {i for at in frames for i in range(at + 4, at + 0x14)})  # point, rotation
        for at in frames:
            assert_turned(self, struct.unpack_from("<I", kfs, at + 0x10)[0], struct.unpack_from("<I", moved, at + 0x10)[0],
                          mover)
            self.assertEqual(moved[at + 0x14:at + 0x20], kfs[at + 0x14:at + 0x20])   # flags, field of view
        second = cam.CAMERA_DATA + 0x50                    # the second path follows the first (0x10 + 2 * 0x20)
        after = cam.move_camera(kfs, cam.after_key(7), mover)
        self.assertEqual(struct.unpack_from("<3If", after, second), (1, 1, 0x20, 20.0))
        assert_points(self, cam.points(after, cam.after_key(7)), ((4999.0, 11.0, 1.0),))
        self.assertEqual(after[:second], kfs[:second])
        with self.assertRaisesRegex(ValueError, "no path for this level"):
            cam.move_camera(kfs, cam.after_key(8), mover)
        broken = bytearray(kfs)
        struct.pack_into("<I", broken, cam.CAMERA_DATA, 2)
        with self.assertRaisesRegex(ValueError, "researched layout"):
            cam.move_camera(bytes(broken), KEY, mover)
        with self.assertRaisesRegex(ValueError, "camera file is not in the researched layout"):
            cam.points(struct.pack("<I", 200) + kfs[4:], KEY)         # more entries than fit before the data

    def fitted(self, points, old, new, looks=LOOK):
        """The level's own ``points`` (each looking along ``looks``) moved from the road ``old`` to ``new``."""
        mover = rl.Mover((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 0.0, rails=(old, new))
        kfs = camera_file(((cam.after_key(1), ((1.0, 1.0, 1.0),), 0.0), (KEY, points, 0.0)))
        moved = cam.move_camera(kfs, KEY, mover)
        self.assertEqual(cam.points(moved, cam.after_key(1)), cam.points(kfs, cam.after_key(1)))
        start, frames = cam._frames(moved, KEY)
        words = [struct.unpack_from("<I", moved, start + cam.FRAME * k + cam.ROTATION)[0] for k in range(frames)]
        return cam.points(moved, KEY), [cam.look_direction(word) for word in words]

    def test_the_level_s_own_path_keeps_its_place_by_the_new_road(self):
        # At the old place the car drives east from (100, 10, 0); at the new one north from (50, 0, 100).
        old = street([(0.0, 10.0, 0.0), (600.0, 10.0, 0.0)], 100.0)
        new = street([(50.0, 0.0, 0.0), (50.0, 0.0, 700.0)], 100.0)
        points = ((95.0, 14.0, 4.0), (200.0, 18.0, -6.0), (350.0, 11.0, 0.0))
        found, looks = self.fitted(points, old, new)
        # As far along the road from the start, as far beside it (left is left) and as high over it.
        assert_points(self, found, ((46.0, 4.0, 95.0), (56.0, 8.0, 200.0), (50.0, 1.0, 350.0)))
        east = cam.look_direction(cam.pack_rotation(LOOK))
        for look in looks:                                       # turned as the road is: east became north
            self.assertLess(angle(look, (-east[2], east[1], east[0])), 3.0)

    def test_the_level_s_own_path_follows_the_bends_and_the_height_of_the_new_road(self):
        old = street([(0.0, 0.0, 0.0), (600.0, 0.0, 0.0)], 100.0)
        # 200 units east, then north, climbing one unit in ten.
        new = street([(0.0, 0.0, 0.0), (200.0, 0.0, 0.0), (200.0, 40.0, 400.0)], 100.0)
        found, looks = self.fitted(((110.0, 5.0, 3.0), (400.0, 5.0, 3.0), (500.0, -9.0, 0.0)), old, new)
        assert_points(self, found[:2], ((110.0, 5.0, 3.0), (197.0, 25.0, 200.0)))
        self.assertAlmostEqual(found[2][1], 30.0 + cam.OWN_LOWEST, places=3)       # 9 under the old road: over this one
        self.assertLess(angle(looks[0], cam.look_direction(cam.pack_rotation(LOOK))), 3.0)
        # Past the end of the new road the path goes on straight.
        short = street([(0.0, 0.0, 0.0), (300.0, 0.0, 0.0)], 100.0)
        assert_points(self, self.fitted(((420.0, 5.0, 3.0),), old, short)[0], ((420.0, 5.0, 3.0),))

    def test_the_level_s_own_path_passes_under_a_bridge_of_the_new_road(self):
        old = street([(0.0, 0.0, 0.0), (600.0, 0.0, 0.0)], 100.0)
        new = street([(0.0, 0.0, 0.0), (600.0, 0.0, 0.0)], 100.0, bridge=(300.0, 8.0))
        found, _ = self.fitted(((200.0, 12.0, 0.0), (295.0, 12.0, 0.0)), old, new)
        self.assertAlmostEqual(found[0][1], 12.0, places=3)
        self.assertAlmostEqual(found[1][1], max(cam.LOWEST, 8.0 - cam.HEADROOM), places=3)

    def test_the_level_s_own_path_stays_over_the_lanes_of_the_new_street(self):
        # At the old place it flies over the lanes on the car's right (12 units); the new street has them on its
        # left: the whole path changes sides, seen as in a mirror.
        old = street([(0.0, 0.0, 0.0), (600.0, 0.0, 0.0)], 100.0, sides=(-12.0, 6.0))
        new = street([(0.0, 0.0, 0.0), (600.0, 0.0, 0.0)], 100.0, sides=(0.0, 36.0))
        points = ((110.0, 4.0, -12.0), (300.0, 4.0, -5.0))
        found, looks = self.fitted(points, old, new)
        assert_points(self, found, ((110.0, 4.0, 12.0), (300.0, 4.0, 5.0)))
        x, y, z = cam.look_direction(cam.pack_rotation(LOOK))
        for look in looks:
            self.assertLess(angle(look, (x, y, -z)), 3.0)
        # A narrower street: what lies past its edge is drawn in to it, with its old distance past the edge.
        narrow = street([(0.0, 0.0, 0.0), (600.0, 0.0, 0.0)], 100.0, sides=(-4.0, 4.0))
        found, _ = self.fitted(((110.0, 4.0, -12.0), (300.0, 4.0, -3.0), (400.0, 4.0, 14.0)), old, narrow)
        assert_points(self, found, ((110.0, 4.0, -4.0 - cam.STREET_EDGE), (300.0, 4.0, -3.0), (400.0, 4.0, 12.0)))

    def test_the_last_path_of_a_file_ends_with_the_file(self):
        """Level 100's paths are last in both files: they declare a sector the file does not have."""
        mover = rl.Mover((0.0, 0.0, 0.0), (100.0, 0.0, 0.0), 0.0)
        kfs = camera_file(((cam.after_key(99), ((1.0, 0.0, 0.0),), 0.0),
                           (cam.after_key(100), ((2.0, 0.0, 0.0), (3.0, 0.0, 0.0)), 0.0)), last_sector=True)
        self.assertEqual(len(kfs), cam.CAMERA_DATA + 0x30 + 0x50)
        moved = cam.move_camera(kfs, cam.after_key(100), mover)
        assert_points(self, cam.points(moved, cam.after_key(100)), ((102.0, 0.0, 0.0), (103.0, 0.0, 0.0)))
        self.assertEqual(len(moved), len(kfs))
        with self.assertRaisesRegex(ValueError, "researched layout"):
            cam.move_camera(kfs[:-4], cam.after_key(100), mover)    # the last keyframe is cut short

    def test_both_files_of_a_level_take_every_move_in_turn(self):
        first = rl.Mover((0.0, 0.0, 0.0), (100.0, 0.0, 0.0), 0.0)
        second = rl.Mover((100.0, 0.0, 0.0), (100.0, 0.0, 100.0), math.pi / 2)
        intro = camera_file(((encode_identifier("1G0003USC2V1"), ((5.0, 0.0, 5.0),), 0.0),
                             (KEY, ((10.0, 2.0, 0.0),), 0.0)))
        after = camera_file(((cam.after_key(4), ((10.0, 2.0, 0.0), (20.0, 0.0, 0.0)), 0.0),))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "DATA").mkdir()
            (root / cam.INTRO).write_bytes(intro)
            (root / cam.AFTER).write_bytes(after)
            files = cam.move_level_cameras(root, EVENT_KEY, 4, (first, second))
            self.assertEqual(set(files), {cam.INTRO, cam.AFTER})
            assert_points(self, cam.points(files[cam.INTRO], KEY), ((100.0, 2.0, 110.0),))
            assert_points(self, cam.points(files[cam.INTRO], encode_identifier("1G0003USC2V1")), ((5.0, 0.0, 5.0),))
            assert_points(self, cam.points(files[cam.AFTER], cam.after_key(4)),
                          ((100.0, 2.0, 110.0), (100.0, 0.0, 120.0)))
            rotation = cam.CAMERA_DATA + 0x30 + 0x10 + cam.ROTATION      # the intro keyframe of KEY
            assert_turned(self, cam.pack_rotation(LOOK), struct.unpack_from("<I", files[cam.INTRO], rotation)[0],
                          rl.Mover((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), first.angle + second.angle))
            self.assertEqual((root / cam.INTRO).read_bytes(), intro)    # the game folder is only read
            # Files already edited for another level are the starting point, not the game folder.
            again = cam.move_level_cameras(root, EVENT_KEY, 4, (first,), files)
            assert_points(self, cam.points(again[cam.INTRO], KEY), ((200.0, 2.0, 110.0),))
            with self.assertRaisesRegex(ValueError, r"^AFTER\.KFS: The camera file has no path for this level\."):
                cam.move_level_cameras(root, EVENT_KEY, 5, (first,))


class DrawnPathTests(unittest.TestCase):
    """Camera paths drawn in the editor (draw_path)."""
    CRASH, CAR = (40.0, 8.5, 80.0), (-60.0, 8.5, 30.0)

    def setUp(self):
        kfs = camera_file(((cam.after_key(1), ((1.0, 1.0, 1.0),), 0.0), (KEY, ((0.0, 0.0, 0.0),) * 6, 0.0),
                           (cam.after_key(7), ((0.0, 0.0, 0.0),) * 4, 20.0)))
        self.kfs = keyframes(kfs, KEY, times=(1.0, 2.0, 4.0, 8.0, 9.0, 11.0), fovs=(145, 190, 190, 190, 125, 125),
                             last_flags=0x80000800, flags=(0x80000000, 0x80000010, 0x80000000, 0, 0x80000020, 0))
        self.drawn = (cam.CameraPoint((0.0, 10.0, 0.0)), cam.CameraPoint((40.0, 10.0, 0.0), "crash"),
                      cam.CameraPoint((40.0, 10.0, 60.0), "car"))

    def rows(self, kfs, key):
        start, frames = cam._frames(kfs, key)
        return [struct.unpack_from("<f3fIIBB", kfs, start + 0x20 * k) for k in range(frames)]

    def test_the_keyframes_left_over_go_to_the_longest_stretches(self):
        line = ((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (40.0, 0.0, 0.0))
        self.assertEqual(cam._spread(line, 3), [(0, 0.0), (1, 0.0), (1, 1.0)])
        self.assertEqual(cam._spread(line, 5), [(0, 0.0), (1, 0.0), (1, 1 / 3), (1, 2 / 3), (1, 1.0)])
        self.assertEqual(cam._spread(line, 6), [(0, 0.0), (0, 0.5), (1, 0.0), (1, 1 / 3), (1, 2 / 3), (1, 1.0)])

    def test_the_intro_flies_through_the_drawn_points_at_an_even_speed(self):
        made = cam.draw_path(self.kfs, KEY, self.drawn, True, self.CRASH, self.CAR)
        rows = self.rows(made, KEY)
        # 40 units, then 60 in three parts: every 20 units, as many seconds after one another.
        assert_points(self, [r[1:4] for r in rows],
                      ((0.0, 10.0, 0.0), (20.0, 10.0, 0.0), (40.0, 10.0, 0.0), (40.0, 10.0, 20.0), (40.0, 10.0, 40.0),
                       (40.0, 10.0, 60.0)))
        for row, want in zip(rows, (1.0, 3.0, 5.0, 7.0, 9.0, 11.0)):     # from its first time to its last
            self.assertAlmostEqual(row[0], want, places=5)
        self.assertEqual(cam.duration(made, KEY), cam.duration(self.kfs, KEY))
        self.assertEqual([r[5] for r in rows], [cam.SMOOTH] * 5 + [0x80000800])
        self.assertEqual({r[7] for r in rows}, {190})
        # The first looks 40 units ahead along the path, the third at the crash, the last at the car, and
        # the one between the first two half way from one look to the other.
        looks = [cam.look_direction(r[4]) for r in rows]
        self.assertLess(angle(looks[0], (40.0, -4.0, 0.0)), 1.5)
        self.assertLess(angle(looks[2], (0.0, 0.0, 80.0)), 1.5)
        self.assertLess(angle(looks[5], (-100.0, 0.0, -30.0)), 1.5)
        half = (math.atan2(20.0, 20.0) + math.atan2(20.0, 80.0)) / 2     # (the path turns the corner 20 units on)
        self.assertLess(angle(looks[1][::2], (math.sin(half), math.cos(half))), 1.5)
        for row in rows:
            self.assertGreater(cam.camera_axes(cam.unpack_rotation(row[4]))[4], 0.9)     # up is up
        for key in (cam.after_key(1), cam.after_key(7)):
            self.assertEqual(self.rows(made, key), self.rows(self.kfs, key))

    def test_the_look_turns_the_shorter_way_round(self):
        # From 10 degrees left of "behind" to 10 degrees right of it: through "behind", not through "ahead".
        drawn = (cam.CameraPoint((0.0, 8.5, 0.0), "crash"), cam.CameraPoint((0.0, 8.5, 100.0), "car"))
        made = cam.draw_path(self.kfs, KEY, drawn, True, (-17.6, 7.0, -100.0), (17.6, 7.0, 0.0))
        for row in self.rows(made, KEY):
            self.assertLess(cam.look_direction(row[4])[2], -0.9)

    def test_the_score_camera_takes_only_the_points(self):
        key = cam.after_key(7)
        drawn = (cam.CameraPoint((0.0, 10.0, 0.0), "car"), cam.CameraPoint((90.0, 10.0, 0.0)))
        made = cam.draw_path(self.kfs, key, drawn, False, self.CRASH, self.CAR)
        assert_points(self, cam.points(made, key), [(x, 10.0, 0.0) for x in (0.0, 30.0, 60.0, 90.0)])
        for before, row in zip(self.rows(self.kfs, key), self.rows(made, key)):
            self.assertEqual((before[0], before[5:]), (row[0], row[5:]))         # times, flags, field of view
            self.assertLess(angle(cam.look_direction(row[4]), (40.0, -4.0, 0.0)), 1.5)   # along the path
        self.assertEqual(self.rows(made, KEY), self.rows(self.kfs, KEY))

    def test_a_path_that_cannot_be_flown_is_refused(self):
        point = cam.CameraPoint
        for drawn, text in (
                ((), "between 2 and 6 camera points"), (self.drawn[:1], "between 2 and 6 camera points"),
                (tuple(point((10.0 * k, 0.0, 0.0)) for k in range(7)), "this level's path has 6 keyframes"),
                ((point((0.0, 0.0, 0.0)), point((math.nan, 0.0, 0.0))), "finite"),
                ((point((0.0, 0.0, 0.0)), point((50.0, 0.0, 0.0), "up")), "looks ahead, crash or car"),
                ((point((0.0, 0.0, 0.0)), point((0.1, 0.0, 0.0)), point((90.0, 0.0, 0.0))), "at the same place"),
                ((point((0.0, 0.0, 0.0)), point((5.0, 0.0, 0.0))), "too short")):
            with self.assertRaisesRegex(ValueError, text):
                cam.draw_path(self.kfs, KEY, drawn, True, self.CRASH, self.CAR)

    def test_only_the_drawn_cameras_of_the_level_change(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "DATA").mkdir()
            (root / cam.INTRO).write_bytes(self.kfs)
            (root / cam.AFTER).write_bytes(self.kfs)
            line = self.drawn
            self.assertEqual(cam.draw_level_cameras(root, EVENT_KEY, 7, cam.DrawnCameras()), {})
            files = cam.draw_level_cameras(root, EVENT_KEY, 7, cam.DrawnCameras(line, (), self.CRASH, self.CAR))
            self.assertEqual(files, {cam.INTRO: cam.draw_path(self.kfs, KEY, line, True, self.CRASH, self.CAR)})
            files = cam.draw_level_cameras(root, EVENT_KEY, 7, cam.DrawnCameras((), line, self.CRASH, self.CAR),
                                           {cam.AFTER: files[cam.INTRO]})    # on a file edited before
            self.assertEqual(files, {cam.AFTER: cam.draw_path(cam.draw_path(
                self.kfs, KEY, line, True, self.CRASH, self.CAR), cam.after_key(7), line, False, self.CRASH, self.CAR)})
            with self.assertRaisesRegex(ValueError, r"^Score camera: Draw between 2 and 4 camera points"):
                cam.draw_level_cameras(root, EVENT_KEY, 7, cam.DrawnCameras(line, line[:1]))


if __name__ == "__main__":
    unittest.main()
