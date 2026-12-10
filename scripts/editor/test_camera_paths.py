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


def camera_file(paths, last_sector=False):
    """A KFS camera file: (key, size, offset) entries, each path's data at 0x800 + offset: (1, frames,
    frames * 0x20, x), then 0x20-byte frames with the camera point at +4. With ``last_sector`` the last
    entry declares a whole sector and the file ends right after its data, as in the game's two files."""
    data = bytearray(cam.CAMERA_DATA)
    struct.pack_into("<I", data, 0, len(paths))
    chunks = bytearray()
    for number, (key, points, x) in enumerate(paths):
        chunk = struct.pack("<3If", 1, len(points), 0x20 * len(points), x) + b"".join(
            struct.pack("<I3f4f", 7 + k, *point, 0.25, 0.5, 0.75, 1.0) for k, point in enumerate(points))
        size = 0x800 if last_sector and number == len(paths) - 1 else len(chunk)
        struct.pack_into("<QII", data, 8 + 16 * number, key, size, len(chunks))
        chunks += chunk
    return bytes(data + chunks)


def assert_points(test, found, expected):
    test.assertEqual(len(found), len(expected))
    for point, want in zip(found, expected):
        for value, wanted in zip(point, want):
            test.assertAlmostEqual(value, wanted, places=3)


class CameraPathTests(unittest.TestCase):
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
        points = [cam.CAMERA_DATA + 0x10 + 0x20 * k + 4 for k in range(2)]
        assert_points(self, cam.points(moved, KEY), ((5000.0, 12.0, 10.0), (4980.0, 13.0, 0.0)))
        changed = {i for i, (a, b) in enumerate(zip(kfs, moved)) if a != b}
        self.assertLessEqual(changed, {i for at in points for i in range(at, at + 12)})   # positions only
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
            self.assertEqual((root / cam.INTRO).read_bytes(), intro)    # the game folder is only read
            # Files already edited for another level are the starting point, not the game folder.
            again = cam.move_level_cameras(root, EVENT_KEY, 4, (first,), files)
            assert_points(self, cam.points(again[cam.INTRO], KEY), ((200.0, 2.0, 110.0),))
            with self.assertRaisesRegex(ValueError, r"^AFTER\.KFS: The camera file has no path for this level\."):
                cam.move_level_cameras(root, EVENT_KEY, 5, (first,))


if __name__ == "__main__":
    unittest.main()
