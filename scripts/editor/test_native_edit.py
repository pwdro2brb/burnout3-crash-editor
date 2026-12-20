"""Exercise the native export from selection through verified resource copies."""
from dataclasses import replace
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import encode_identifier
from editor.test_native_traffic import EVENT, GROUPS, make_bgd
from resources.crash_events import (
    CrashEvent, CRASHBREAKER_OFFSET, STAGE_KEYS, STAGE_STRIDE, STAGE_TABLE,
    THRESHOLDS_OFFSET, bgd_path, stagehed_path,
)
from editor.test_goal_text import fake_executable, patch_hashes
from resources.crash_guard import patch_crash_guard
from resources.goal_text import EXECUTABLE, patch_goal_text
from resources.native_edit import export_resources, prepare_changes, prepare_many
from resources.native_traffic import reorder_groups


class NativeEditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "game"
        self.output = Path(tmp.name) / "exports"
        self.output.mkdir()
        goals = (280000.0, 200000.0, 60000.0)
        self.event = CrashEvent("1G0007EUC3V1", "EU_C3_V1", "Example", 96, 0,
                                STAGE_TABLE, 0x800, EVENT, goals, goals, 8, 8)
        self.new_order = (GROUPS[0][::-1], *GROUPS[1:])
        self.new_goals = (300000, 180000, 70000)
        self.stage = stagehed_path(self.root)
        self.track = bgd_path(self.root, self.event.track)
        self.stage_name = self.stage.relative_to(self.root).as_posix()
        self.track_name = self.track.relative_to(self.root).as_posix()
        for path, offset, source in (
                (self.stage, STAGE_TABLE, bytes(STAGE_TABLE + 2 * STAGE_STRIDE)),
                (self.track, self.event.bgd_stage_offset, make_bgd())):
            data = bytearray(source)
            struct.pack_into("<QQ", data, offset + STAGE_KEYS,
                             encode_identifier(self.event.track), encode_identifier(self.event.key))
            struct.pack_into("<3f", data, offset + THRESHOLDS_OFFSET, *goals)
            struct.pack_into("<I", data, offset + CRASHBREAKER_OFFSET, self.event.crashbreaker_wrecks)
            path.parent.mkdir(parents=True)
            path.write_bytes(data)

    def test_both_replacements_match_bytes_and_verified_exports_are_independent(self):
        original_stage, original_track = self.stage.read_bytes(), self.track.read_bytes()
        plan = prepare_changes(self.root, self.event, self.new_order, self.new_goals,
                               expected_orders=GROUPS, crashbreaker_wrecks=6)
        expected_stage, expected_track = bytearray(original_stage), bytearray(original_track)
        for data, offset in ((expected_stage, self.event.stage_offset), (expected_track, self.event.bgd_stage_offset)):
            struct.pack_into("<3f", data, offset + THRESHOLDS_OFFSET, *self.new_goals)
            struct.pack_into("<I", data, offset + CRASHBREAKER_OFFSET, 6)
        for offset, name in zip((EVENT + 0x120, EVENT + 0x138), self.new_order[0]):
            struct.pack_into("<Q", expected_track, offset, encode_identifier(name))
        self.assertEqual(plan, {self.stage_name: (original_stage, expected_stage),
                                self.track_name: (original_track, expected_track)})
        dirs = [export_resources(self.root, self.output, self.event, plan) for _ in range(2)]
        self.assertNotEqual(*dirs)
        for target in dirs:
            for rel, (_, data) in plan.items():
                self.assertEqual((target / rel).read_bytes(), data)
        self.assertEqual(self.stage.read_bytes(), original_stage)
        self.assertEqual(self.track.read_bytes(), original_track)

    def test_traffic_only_preserves_distinct_local_thresholds(self):
        local = (290000.0, 200000.0, 60000.0)
        event = replace(self.event, bgd_thresholds=local)
        original = bytearray(self.track.read_bytes())
        pos = event.bgd_stage_offset + THRESHOLDS_OFFSET
        struct.pack_into("<3f", original, pos, *local)
        self.track.write_bytes(original)
        plan = prepare_changes(self.root, event, self.new_order)
        self.assertEqual(set(plan), {self.track_name})
        self.assertEqual(struct.unpack_from("<3f", plan[self.track_name][1], pos), local)
        with self.assertRaisesRegex(ValueError, "differ"):
            prepare_changes(self.root, event, self.new_order, self.new_goals)
        plan = prepare_changes(self.root, event, GROUPS, crashbreaker_wrecks=15)
        for rel, offset in ((self.stage_name, event.stage_offset), (self.track_name, event.bgd_stage_offset)):
            source, edited = plan[rel]
            expected = bytearray(source)
            struct.pack_into("<I", expected, offset + CRASHBREAKER_OFFSET, 15)
            self.assertEqual(edited, expected)

    def test_crashbreaker_source_mismatch_preserves_edits_to_other_fields(self):
        original = bytearray(self.track.read_bytes())
        pos = self.event.bgd_stage_offset + CRASHBREAKER_OFFSET
        struct.pack_into("<I", original, pos, 9)
        self.track.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "files changed"):
            prepare_changes(self.root, self.event, GROUPS, crashbreaker_wrecks=12)
        event = replace(self.event, bgd_crashbreaker_wrecks=9)
        with self.assertRaisesRegex(ValueError, "same Crashbreaker value"):
            prepare_changes(self.root, event, GROUPS, crashbreaker_wrecks=12)
        plan = prepare_changes(self.root, event, self.new_order, self.new_goals)
        self.assertEqual(struct.unpack_from("<I", plan[self.track_name][1], pos), (9,))
        self.assertEqual(struct.unpack_from("<I", plan[self.stage_name][1],
                                           event.stage_offset + CRASHBREAKER_OFFSET), (8,))

    def test_crashbreaker_rejects_outside_range_or_unknown_baseline(self):
        for count in (5, 16, -1, True, 8.0, "8"):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "6 and 15"):
                prepare_changes(self.root, self.event, self.new_order, crashbreaker_wrecks=count)
        legacy = replace(self.event, crashbreaker_wrecks=None, bgd_crashbreaker_wrecks=None)
        with self.assertRaisesRegex(ValueError, "same Crashbreaker value"):
            prepare_changes(self.root, legacy, GROUPS, crashbreaker_wrecks=12)
        self.assertEqual(set(prepare_changes(self.root, legacy, self.new_order)), {self.track_name})
        with self.assertRaisesRegex(ValueError, "before exporting"):
            prepare_changes(self.root, self.event, GROUPS, crashbreaker_wrecks=8)

    def test_unchanged_invalid_and_lossy_thresholds(self):
        for goals in (None, self.event.thresholds, (4, 4, 1), (4, 2, 0), (16777217, 2, 1), (3.5, 2, 1)):
            with self.subTest(goals=goals), self.assertRaises(ValueError):
                prepare_changes(self.root, self.event, GROUPS, goals)

    def test_goals_must_fit_the_games_medal_text(self):
        # "$1,400,000" overflows the 10-character medal text into the next one in the game.
        with self.assertRaisesRegex(ValueError, "at most 999,999"):
            prepare_changes(self.root, self.event, GROUPS, (1_400_000, 850_000, 550_000))
        plan = prepare_changes(self.root, self.event, GROUPS, (999_999, 850_000, 550_000), big_goals=True)
        self.assertEqual(set(plan), {self.stage_name, self.track_name})   # the game's own text is enough

    def test_the_experimental_mode_takes_bigger_goals_with_more_room_in_the_executable(self):
        goals, exe = (9_999_999, 1_000_000, 550_000), fake_executable()
        with self.assertRaisesRegex(ValueError, "no SLUS_210.50"):
            prepare_changes(self.root, self.event, GROUPS, goals, big_goals=True)
        (self.root / EXECUTABLE).write_bytes(exe)
        with self.assertRaisesRegex(ValueError, "at most 9,999,999"):
            prepare_changes(self.root, self.event, GROUPS, (10_000_000, 2, 1), big_goals=True)
        plan = prepare_changes(self.root, self.event, GROUPS, goals, big_goals=True)
        self.assertEqual(set(plan), {self.stage_name, self.track_name, EXECUTABLE})
        self.assertEqual(plan[EXECUTABLE], (exe, patch_goal_text(exe)))
        for name, offset in ((self.stage_name, self.event.stage_offset), (self.track_name, self.event.bgd_stage_offset)):
            self.assertEqual(struct.unpack_from("<3f", plan[name][1], offset + THRESHOLDS_OFFSET), goals)
        self.assertEqual(prepare_many(self.root, [(self.event, GROUPS, goals, {"big_goals": True})]), plan)
        folder = export_resources(self.root, self.output, self.event, plan)
        self.assertEqual((folder / EXECUTABLE).read_bytes(), patch_goal_text(exe))
        (self.root / EXECUTABLE).write_bytes(patch_goal_text(exe))          # an ISO that already has the room
        self.assertNotIn(EXECUTABLE, prepare_changes(self.root, self.event, GROUPS, goals, big_goals=True))

    def test_more_than_64_crashed_vehicles_patch_the_executable_alone_or_with_other_changes(self):
        patch_hashes(self)
        exe = fake_executable()
        with self.assertRaisesRegex(ValueError, "^More than 64 crashed vehicles also change .* no SLUS_210.50"):
            prepare_changes(self.root, self.event, GROUPS, crash_guard=True)
        with self.assertRaisesRegex(ValueError, "^Goals above 999,999 and more than 64 crashed vehicles also change"):
            prepare_changes(self.root, self.event, GROUPS, (2_000_000, 2, 1), big_goals=True, crash_guard=True)
        (self.root / EXECUTABLE).write_bytes(exe)
        plan = prepare_changes(self.root, self.event, GROUPS, crash_guard=True)
        self.assertEqual(plan, {EXECUTABLE: (exe, patch_crash_guard(exe))})
        folder = export_resources(self.root, self.output, self.event, plan)
        self.assertEqual((folder / EXECUTABLE).read_bytes(), patch_crash_guard(exe))
        plan = prepare_changes(self.root, self.event, self.new_order, (2_000_000, 2, 1), big_goals=True, crash_guard=True)
        self.assertEqual(set(plan), {self.stage_name, self.track_name, EXECUTABLE})
        self.assertEqual(plan[EXECUTABLE][1], patch_goal_text(patch_crash_guard(exe)))

    def test_every_event_of_an_export_can_ask_for_the_crash_guard(self):
        patch_hashes(self)
        exe = fake_executable()
        (self.root / EXECUTABLE).write_bytes(exe)
        other = replace(self.event, key="1G0003USC2V1", track="US_C2_V1", stage_offset=STAGE_TABLE + STAGE_STRIDE)
        pair = struct.pack("<QQ", encode_identifier(other.track), encode_identifier(other.key))
        stage, track = bytearray(self.stage.read_bytes()), bytearray(self.track.read_bytes())
        stage[other.stage_offset:] = stage[STAGE_TABLE:other.stage_offset]
        for data, offset in ((stage, other.stage_offset), (track, other.bgd_stage_offset)):
            data[offset + STAGE_KEYS:offset + STAGE_KEYS + 16] = pair
        self.stage.write_bytes(stage)
        path = bgd_path(self.root, other.track)
        path.parent.mkdir(parents=True)
        path.write_bytes(track)
        plan = prepare_many(self.root, [(event, self.new_order, None, {"crash_guard": True})
                                        for event in (self.event, other)])
        self.assertEqual(plan[EXECUTABLE], (exe, patch_crash_guard(exe)))
        self.assertEqual(len(plan), 3)                                  # the program and both tracks

    def test_a_game_that_has_the_crash_guard_needs_another_change(self):
        patch_hashes(self)
        (self.root / EXECUTABLE).write_bytes(patch_crash_guard(fake_executable()))
        with self.assertRaisesRegex(ValueError, "before exporting. The game's program already lets more than 64"):
            prepare_changes(self.root, self.event, GROUPS, crash_guard=True)
        plan = prepare_changes(self.root, self.event, self.new_order, crash_guard=True)
        self.assertEqual(set(plan), {self.track_name})

    def test_reject_changed_group_order_even_on_goals_only_export(self):
        self.track.write_bytes(reorder_groups(self.track.read_bytes(), EVENT, self.new_order))
        with self.assertRaisesRegex(ValueError, "original model order"):
            prepare_changes(self.root, self.event, GROUPS, self.new_goals, expected_orders=GROUPS)

    def test_moved_or_truncated_track_descriptor_and_stale_stage(self):
        track = self.track.read_bytes()
        moved = bytearray(track)
        struct.pack_into("<I", moved, self.event.bgd_stage_offset + 0x3C8, EVENT + 0x800)
        for data in (moved, track[:self.event.bgd_stage_offset + THRESHOLDS_OFFSET + 12]):
            self.track.write_bytes(data)
            with self.assertRaises(ValueError):
                prepare_changes(self.root, self.event, self.new_order)
        self.track.write_bytes(track)
        stage = bytearray(self.stage.read_bytes())
        stage[self.event.stage_offset + STAGE_KEYS] ^= 1
        self.stage.write_bytes(stage)
        with self.assertRaisesRegex(ValueError, "files changed"):
            prepare_changes(self.root, self.event, self.new_order)

    def test_refuses_unsafe_or_obsolete_export_without_creating_files(self):
        plan = prepare_changes(self.root, self.event, self.new_order)
        for folder in (self.root, self.track.parent):
            with self.assertRaises(ValueError):
                export_resources(self.root, folder, self.event, plan)
        for invalid in ({"../foreign": (b"a", b"b")}, {self.track_name: (b"a", b"bc")}):
            with self.assertRaises(ValueError):
                export_resources(self.root, self.output, self.event, invalid)
        self.track.write_bytes(plan[self.track_name][1])
        with self.assertRaisesRegex(ValueError, "source resource changed"):
            export_resources(self.root, self.output, self.event, plan)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_a_moved_level_takes_its_intro_and_score_cameras(self):
        from editor.test_camera_paths import camera_file
        from resources import camera_paths as cam, relocate
        key, other = encode_identifier(self.event.key), encode_identifier("1G0003USC2V1")
        intro = camera_file(((other, ((1.0, 0.0, 1.0),), 0.0), (key, ((10.0, 2.0, 0.0), (20.0, 2.0, 0.0)), 0.0)))
        after = camera_file(((cam.after_key(4), ((1.0, 0.0, 1.0),), 0.0), (cam.after_key(5), ((10.0, 2.0, 0.0),), 20.0)))
        (self.root / cam.INTRO).write_bytes(intro)
        (self.root / cam.AFTER).write_bytes(after)
        mover = relocate.Mover((0.0, 0.0, 0.0), (100.0, 5.0, 0.0), 0.0)
        plan = prepare_changes(self.root, self.event, GROUPS, camera_moves=(mover,), level=5)
        self.assertEqual(set(plan), {cam.INTRO, cam.AFTER})       # nothing else changed
        self.assertEqual((plan[cam.INTRO][0], plan[cam.AFTER][0]), (intro, after))
        self.assertEqual(cam.points(plan[cam.INTRO][1], key), [(110.0, 7.0, 0.0), (120.0, 7.0, 0.0)])
        self.assertEqual(cam.points(plan[cam.INTRO][1], other), [(1.0, 0.0, 1.0)])   # another level's intro
        self.assertEqual(cam.points(plan[cam.AFTER][1], cam.after_key(5)), [(110.0, 7.0, 0.0)])
        self.assertEqual(cam.points(plan[cam.AFTER][1], cam.after_key(4)), [(1.0, 0.0, 1.0)])
        target = export_resources(self.root, self.output, self.event, plan)
        for rel, (_, data) in plan.items():
            self.assertEqual((target / rel).read_bytes(), data)
        self.assertEqual((self.root / cam.INTRO).read_bytes(), intro)
        # With a reorder too, and chained: the second call starts from the cameras the first one moved.
        current = {}
        prepare_changes(self.root, self.event, self.new_order, camera_moves=(mover,), level=5, current=current)
        again = prepare_changes(self.root, self.event, self.new_order, camera_moves=(mover,), level=5,
                                current=current)
        self.assertEqual(set(again), {cam.INTRO, cam.AFTER, self.track_name})
        self.assertEqual(again[cam.INTRO][0], intro)                # reported against the original file
        self.assertEqual(cam.points(again[cam.INTRO][1], key), [(210.0, 12.0, 0.0), (220.0, 12.0, 0.0)])
        with self.assertRaisesRegex(ValueError, "level number is needed"):
            prepare_changes(self.root, self.event, self.new_order, camera_moves=(mover,))
        with self.assertRaisesRegex(ValueError, r"^Example: AFTER\.KFS: The camera file has no path for this level"):
            prepare_changes(self.root, self.event, self.new_order, camera_moves=(mover,), level=6)

    def test_a_moved_level_s_cameras_follow_the_car_s_road(self):
        from editor.test_camera_paths import STRAIGHT, camera_file
        from resources import camera_paths as cam
        key, other = encode_identifier(self.event.key), encode_identifier("1G0003USC2V1")
        intro = camera_file(((other, ((1.0, 0.0, 1.0),), 0.0), (key, ((10.0, 2.0, 0.0), (20.0, 2.0, 0.0)), 0.0)))
        after = camera_file(((cam.after_key(5), ((10.0, 2.0, 0.0),) * 3, 20.0),))
        (self.root / cam.INTRO).write_bytes(intro)
        (self.root / cam.AFTER).write_bytes(after)
        plan = prepare_changes(self.root, self.event, GROUPS, camera_rail=STRAIGHT, level=5,
                               camera_moves=("ignored when there is a rail",))
        self.assertEqual(set(plan), {cam.INTRO, cam.AFTER})
        self.assertEqual(plan[cam.INTRO][1], cam.follow_rail(intro, key, STRAIGHT, True))
        self.assertEqual(plan[cam.AFTER][1], cam.follow_rail(after, cam.after_key(5), STRAIGHT, False))
        self.assertEqual(cam.points(plan[cam.INTRO][1], other), [(1.0, 0.0, 1.0)])   # another level's intro
        with self.assertRaisesRegex(ValueError, "level number is needed"):
            prepare_changes(self.root, self.event, GROUPS, camera_rail=STRAIGHT)

    def test_drawn_cameras_go_over_the_way_the_level_s_cameras_go(self):
        from editor.test_camera_paths import STRAIGHT, camera_file
        from resources import camera_paths as cam, relocate
        key = encode_identifier(self.event.key)
        intro = camera_file(((key, ((10.0, 2.0, 0.0), (20.0, 2.0, 0.0)), 0.0),))
        after = camera_file(((cam.after_key(5), ((10.0, 2.0, 0.0),) * 3, 20.0),))
        (self.root / cam.INTRO).write_bytes(intro)
        (self.root / cam.AFTER).write_bytes(after)
        line = (cam.CameraPoint((0.0, 9.0, 0.0), "crash"), cam.CameraPoint((50.0, 9.0, 0.0)))
        crash, car = (50.0, 0.0, 90.0), (-40.0, 0.0, 0.0)
        # A level that was not moved: only the camera that was drawn changes.
        plan = prepare_changes(self.root, self.event, GROUPS, level=5,
                               camera_points=cam.DrawnCameras(line, (), crash, car))
        self.assertEqual(set(plan), {cam.INTRO})
        self.assertEqual(plan[cam.INTRO], (intro, cam.draw_path(intro, key, line, True, crash, car)))
        # A moved one: the other camera still follows the car's road, or moves with the level.
        mover = relocate.Mover((0.0, 0.0, 0.0), (100.0, 5.0, 0.0), 0.0)
        for option, score in ((dict(camera_rail=STRAIGHT), cam.follow_rail(after, cam.after_key(5), STRAIGHT, False)),
                              (dict(camera_moves=(mover,)), cam.move_camera(after, cam.after_key(5), mover))):
            plan = prepare_changes(self.root, self.event, GROUPS, level=5,
                                   camera_points=cam.DrawnCameras(line, (), crash, car), **option)
            self.assertEqual(cam.points(plan[cam.INTRO][1], key), [(0.0, 9.0, 0.0), (50.0, 9.0, 0.0)])
            self.assertEqual(plan[cam.AFTER][1], score)
        with self.assertRaisesRegex(ValueError, "level number is needed"):
            prepare_changes(self.root, self.event, GROUPS, camera_points=cam.DrawnCameras(line))
        with self.assertRaisesRegex(ValueError, "^Example: Intro camera: Draw between 2 and 2 camera points"):
            prepare_changes(self.root, self.event, GROUPS, level=5, camera_points=cam.DrawnCameras(line[:1]))

    def test_readback_error_leaves_no_partial_copy(self):
        plan = prepare_changes(self.root, self.event, self.new_order, self.new_goals)
        read = Path.read_bytes
        def damaged(path):
            if path.name == self.track.name and path.is_relative_to(self.output):
                return b"test readback error"
            return read(path)
        with patch.object(Path, "read_bytes", damaged), self.assertRaisesRegex(OSError, "verify the copy"):
            export_resources(self.root, self.output, self.event, plan)
        self.assertEqual(list(self.output.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
