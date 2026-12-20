"""Level patches and opening an ISO in the editor. Fixtures are synthetic: no game data."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor.catalog import encode_identifier  # noqa: E402
from resources import iso_folder, level_patch as lp  # noqa: E402
from resources import crash_events as events  # noqa: E402
from resources.camera_paths import AFTER, INTRO, after_key  # noqa: E402
from resources.native_iso import SECTOR  # noqa: E402
import test_crash_events  # noqa: E402

GOALS = events.THRESHOLDS_OFFSET


def kfs(keys):
    """A camera file with a two-keyframe path for each key."""
    data = bytearray(0x800)
    struct.pack_into("<I", data, 0, len(keys))
    for index, key in enumerate(keys):
        offset = len(data) - 0x800
        struct.pack_into("<QII", data, 8 + 16 * index, key, 0x50, offset)
        data += struct.pack("<3I", 1, 2, 0x40) + bytes(range(index, index + 0x40))
    return bytes(data)


def game_files():
    """path -> bytes of a synthetic game: 100 levels on five tracks (test_crash_events), two camera
    files with paths for levels 1-3, and an executable."""
    fixture = test_crash_events.NativeCrashCatalogTests("test_join_uses_native_keys_and_preserves_both_source_values")
    fixture.setUp()
    try:
        files = {path.relative_to(fixture.root).as_posix(): path.read_bytes()
                 for path in fixture.root.rglob("*") if path.is_file()}
    finally:
        fixture.doCleanups()
    for tier in range(5):
        name = f"TRACKS/EU/C{tier + 1}_V1/GAMEDATA.BGD"
        bgd = bytearray(files[name]) + bytes(20 * SECTOR)   # room for each stage's resource 0
        for position in range(20):
            stage = SECTOR * (position + 1)
            struct.pack_into("<4I", bgd, stage + 0x3BC, SECTOR, (41 + position) * SECTOR,
                             SECTOR, (21 + position) * SECTOR)
        files[name] = bytes(bgd)
    files[INTRO] = kfs([encode_identifier(f"1GTEST{n}") for n in range(3)])
    files[AFTER] = kfs([after_key(n) for n in range(1, 4)])
    files[lp.EXECUTABLE] = bytes(range(256)) * 16
    return files


def edit(data, offset, raw):
    return data[:offset] + raw + data[offset + len(raw):]


def row(level):
    """Offset of a level's row in STAGEHED.BIN (the fixture stores level n at row 100 - n)."""
    return events.STAGE_TABLE + events.STAGE_STRIDE * (100 - level)


def frames(path_index):
    return 0x800 + path_index * 0x50 + 0x10


class LevelPatchTests(unittest.TestCase):
    def setUp(self):
        self.files = game_files()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def patched(self, **changes):
        return {path: data for path, data in changes.items()}

    def level_one(self):
        """Level 1 edited: goals in its STAGEHED row and track descriptor, a byte of its traffic
        block and its intro camera."""
        f = self.files
        bgd = "TRACKS/EU/C1_V1/GAMEDATA.BGD"
        return {
            lp.STAGEHED: edit(f[lp.STAGEHED], row(1) + GOALS, struct.pack("<f", 4000)),
            bgd: edit(edit(f[bgd], SECTOR + GOALS, struct.pack("<f", 4000)), 21 * SECTOR + 0x10, b"\x99"),
            INTRO: edit(f[INTRO], frames(0) + 4, b"\x7f\x7f"),
        }

    def level_two(self):
        f = self.files
        bgd = "TRACKS/EU/C1_V1/GAMEDATA.BGD"
        return {
            lp.STAGEHED: edit(f[lp.STAGEHED], row(2) + GOALS, struct.pack("<f", 3000)),
            bgd: edit(f[bgd], 22 * SECTOR + 0x20, b"\x42\x43"),
            AFTER: edit(f[AFTER], frames(1) + 8, b"\x01"),
        }

    def test_patch_holds_only_changed_bytes_and_names_the_level(self):
        patch = lp.make_patch(self.files, self.level_one(), "Level one")
        self.assertEqual([item["level"] for item in patch.levels], [1])
        self.assertEqual(patch.levels[0]["files"], sorted(self.level_one()))
        for item in patch.files:
            original = self.files[item.path]
            for offset, raw in item.runs:
                self.assertTrue(all(value != original[offset + k] for k, value in enumerate(raw)))
            self.assertEqual(item.apply(original), self.level_one()[item.path])
        saved = lp.save_patch(patch, self.folder / "one.b3patch")
        self.assertTrue(lp.load_patch(saved).same_as(patch))
        self.assertIn("1. Evento 0", lp.describe(lp.load_patch(saved)))
        with self.assertRaises(FileExistsError):
            lp.save_patch(patch, saved)

    def test_two_levels_in_the_same_files_go_together(self):
        one = lp.make_patch(self.files, self.level_one(), "one")
        two = lp.make_patch(self.files, self.level_two(), "two")
        merged, levels = lp.combine(self.files, [one, two, one])
        self.assertEqual([item["level"] for item in levels], [1, 2])
        expected_stage = edit(self.level_one()[lp.STAGEHED], row(2) + GOALS, struct.pack("<f", 3000))
        self.assertEqual(merged[lp.STAGEHED], expected_stage)
        self.assertEqual(merged[INTRO], self.level_one()[INTRO])
        self.assertEqual(merged[AFTER], self.level_two()[AFTER])

    def test_same_level_or_same_byte_from_two_patches_is_refused(self):
        one = lp.make_patch(self.files, self.level_one(), "one")
        other = dict(self.level_one())
        other[lp.STAGEHED] = edit(self.files[lp.STAGEHED], row(1) + GOALS + 4, struct.pack("<f", 900))
        other = lp.make_patch(self.files, {lp.STAGEHED: other[lp.STAGEHED]}, "other")
        with self.assertRaisesRegex(lp.PatchConflict, "Level 1"):
            lp.combine(self.files, [one, other])
        clash = lp.make_patch(self.files, {INTRO: edit(self.files[INTRO], frames(0) + 4, b"\x10")}, "clash")
        with self.assertRaisesRegex(lp.PatchConflict, "Level 1"):
            lp.combine(self.files, [one, clash])
        a = lp.make_patch(self.files, {lp.STAGEHED: edit(self.files[lp.STAGEHED], 0x10, b"\x01")}, "a")
        b = lp.make_patch(self.files, {lp.STAGEHED: edit(self.files[lp.STAGEHED], 0x10, b"\x02")}, "b")
        with self.assertRaisesRegex(lp.PatchConflict, "0x10 differently"):
            lp.combine(self.files, [a, b])
        same = lp.make_patch(self.files, {lp.STAGEHED: edit(self.files[lp.STAGEHED], 0x10, b"\x01"),
                                          AFTER: edit(self.files[AFTER], 0x7F0, b"\x03")}, "same byte")
        self.assertEqual(lp.combine(self.files, [a, same])[0][lp.STAGEHED][0x10], 1)

    def test_patch_made_on_top_of_another_continues_it(self):
        one = lp.make_patch(self.files, self.level_one(), "one")
        base, _levels = lp.combine(self.files, [one])
        on_disc = dict(self.files, **base)
        later = {lp.STAGEHED: edit(on_disc[lp.STAGEHED], row(1) + GOALS, struct.pack("<f", 5000))}
        on_top = lp.make_patch(on_disc, later, "on top")
        merged, levels = lp.combine(self.files, lp.ordered(self.files, [on_top, one]))
        self.assertEqual(merged[lp.STAGEHED], later[lp.STAGEHED])
        self.assertEqual([item["level"] for item in levels], [1])
        with self.assertRaisesRegex(ValueError, "on top of other edits"):
            lp.combine(self.files, [on_top])

    def test_patch_made_on_an_iso_with_a_moved_level_continues_it(self):
        """The editor's patch of an ISO built from one with a moved level names that ISO's
        executable (with the track lookup), not the original one."""
        def lookup(exe):
            return edit(exe, 0x100, b"LOOKUP")
        prg = self.files[lp.PRGDATA]
        records = {level: record for level, record, _t, _k in lp._progression(prg)}
        moved = {lp.PRGDATA: edit(prg, records[3], struct.pack("<Q", encode_identifier("AS_M1_V1"))),
                 lp.EXECUTABLE: lookup(self.files[lp.EXECUTABLE])}
        with mock.patch.object(lp.tt, "patch_track_lookup", side_effect=lookup):
            first = lp.make_patch(self.files, dict(moved, **self.level_one()), "first")
            on_disc = dict(self.files, **lp.combine(self.files, [first])[0])
            later = {lp.STAGEHED: edit(on_disc[lp.STAGEHED], row(1) + GOALS, struct.pack("<f", 5000))}
            elsewhere = {AFTER: edit(on_disc[AFTER], frames(1) + 8, b"\x01")}   # a file "first" left alone
            on_top = lp.make_patch(on_disc, later, "on top")
            beside = lp.make_patch(on_disc, elsewhere, "beside")
            self.assertEqual(on_top.executable_sha256, lp.sha256(moved[lp.EXECUTABLE]))
            merged, levels = lp.combine(self.files, lp.ordered(self.files, [beside, on_top, first]))
            self.assertEqual(merged[lp.STAGEHED], later[lp.STAGEHED])
            self.assertEqual(merged[AFTER], elsewhere[AFTER])
            self.assertEqual(merged[lp.EXECUTABLE], moved[lp.EXECUTABLE])
            self.assertEqual({item["level"]: item.get("moved_to_track") for item in levels},
                             {1: None, 2: None, 3: "AS_M1_V1"})
            for alone in (on_top, beside):
                with self.assertRaisesRegex(ValueError, "add the patches of that ISO"):
                    lp.combine(self.files, [alone])

    def test_level_filter_keeps_one_level_and_refuses_ownerless_bytes(self):
        both = dict(self.level_one())
        for path, data in self.level_two().items():
            both[path] = bytes(a if a != b else c for a, b, c in zip(both.get(path, self.files[path]),
                                                                  self.files[path], data))
        only_two = lp.make_patch(self.files, both, "two only", levels=[2])
        merged, levels = lp.combine(self.files, [only_two])
        self.assertEqual([item["level"] for item in levels], [2])
        self.assertEqual(merged[lp.STAGEHED], self.level_two()[lp.STAGEHED])
        header = {lp.STAGEHED: edit(self.files[lp.STAGEHED], 0x10, b"\x01")}
        with self.assertRaisesRegex(ValueError, "belong to no level"):
            lp.make_patch(self.files, header, "header", levels=[1])
        self.assertEqual(lp.make_patch(self.files, header, "header").levels, ())

    def test_level_filter_cuts_changes_that_run_from_one_level_into_the_next(self):
        border = row(1)                                        # level 2's row ends where level 1's begins
        both = edit(self.files[lp.STAGEHED], border - 1, b"\xA1\xA2")
        self.assertEqual(lp.changed_runs(self.files[lp.STAGEHED], both), ((border - 1, b"\xA1\xA2"),))
        for level, offset, value in ((1, border, b"\xA2"), (2, border - 1, b"\xA1")):
            patch = lp.make_patch(self.files, {lp.STAGEHED: both}, f"level {level}", levels=[level])
            self.assertEqual([item["level"] for item in patch.levels], [level])
            self.assertEqual(patch.files[0].runs, ((offset, value),))

    def test_track_lookup_is_shared_by_moved_levels(self):
        def lookup(exe):
            return edit(exe, 0x100, b"LOOKUP")
        moved_exe = lookup(self.files[lp.EXECUTABLE])
        prg = self.files[lp.PRGDATA]
        records = {level: record for level, record, _t, _k in lp._progression(prg)}

        def move(level, track):
            return edit(prg, records[level], struct.pack("<Q", encode_identifier(track)))

        with mock.patch.object(lp.tt, "patch_track_lookup", side_effect=lookup):
            first = lp.make_patch(self.files, {lp.PRGDATA: move(3, "AS_M1_V1"), lp.EXECUTABLE: moved_exe}, "3")
            second = lp.make_patch(self.files, {lp.PRGDATA: move(5, "EU_P2_V1"), lp.EXECUTABLE: moved_exe}, "5")
            self.assertIn(" (moved to EU_P2_V1, one player only, NOT VALIDATED)", lp.describe(second))
            self.assertEqual(lp.moved_mark({"moved_to_track": "AS_C1_V2"}), "moved to AS_C1_V2, NOT VALIDATED")
            self.assertEqual(lp.moved_mark({"level": 1}), "")
            merged, levels = lp.combine(self.files, [first, second])
            self.assertEqual(merged[lp.EXECUTABLE], moved_exe)
            self.assertEqual({item["level"]: item.get("moved_to_track") for item in levels},
                             {3: "AS_M1_V1", 5: "EU_P2_V1"})
            both = {lp.PRGDATA: bytes(a if a != b else c for a, b, c in zip(move(3, "AS_M1_V1"), prg,
                                                                            move(5, "EU_P2_V1"))),
                    lp.EXECUTABLE: moved_exe}
            only_five = lp.make_patch(self.files, both, "5", levels=[5])
            self.assertIn(lp.EXECUTABLE, only_five.paths())
            self.assertEqual([item["level"] for item in only_five.levels], [5])

    def test_patch_file_is_checked_when_read(self):
        patch = lp.make_patch(self.files, self.level_one(), "one")
        data = lp.patch_to_dict(patch)
        for broken in ({**data, "format": "x"}, {**data, "version": 2},
                       {**data, "game": {"serial": "SLES-52584"}},
                       {**data, "files": [{**data["files"][0], "path": "../X"}]},
                       {**data, "files": [{**data["files"][0], "runs": ["FFFFFFFF:00"]}]}):
            with self.assertRaises(ValueError):
                lp.patch_from_dict(broken)
        wrong = dict(self.files, **{lp.STAGEHED: edit(self.files[lp.STAGEHED], 0x20, b"\x05")})
        with self.assertRaisesRegex(ValueError, "neither the original"):
            lp.combine(wrong, [patch])


# --- ISO fixtures ----------------------------------------------------------------------------------

def dual(value, size):
    return value.to_bytes(size, "little") + value.to_bytes(size, "big")


def record(name, extent, size, directory=False):
    out = bytearray(33 + len(name) + (not len(name) % 2))
    out[0] = len(out)
    out[2:10] = dual(extent, 4)
    out[10:18] = dual(size, 4)
    out[25] = 2 if directory else 0
    out[28:32] = dual(1, 2)
    out[32] = len(name)
    out[33:33 + len(name)] = name
    return bytes(out)


def make_iso(files, volume=b"SLUS_21050"):
    """A small ISO9660 image (by default with the Burnout 3 USA volume name) holding ``files``
    (path -> bytes)."""
    directories = {""}
    for path in files:
        parts = path.split("/")[:-1]
        directories.update("/".join(parts[:n]) for n in range(1, len(parts) + 1))
    order = sorted(directories, key=lambda d: (d.count("/"), d))
    dir_sector = {d: 20 + i for i, d in enumerate(order)}
    sector = 20 + len(order)
    file_sector = {}
    for path in sorted(files):
        file_sector[path] = sector
        sector += max(1, -(-len(files[path]) // SECTOR))
    image = bytearray((sector + 1) * SECTOR)
    for d in order:
        parent = d.rsplit("/", 1)[0] if "/" in d else ""
        body = record(b"\0", dir_sector[d], SECTOR, True) + record(b"\1", dir_sector[parent], SECTOR, True)
        for child in sorted(x for x in order if x and (x.rsplit("/", 1)[0] if "/" in x else "") == d):
            body += record(child.rsplit("/", 1)[-1].encode(), dir_sector[child], SECTOR, True)
        for path in sorted(p for p in files if (p.rsplit("/", 1)[0] if "/" in p else "") == d):
            body += record(path.rsplit("/", 1)[-1].encode() + b";1", file_sector[path], len(files[path]))
        assert len(body) <= SECTOR
        image[dir_sector[d] * SECTOR:dir_sector[d] * SECTOR + len(body)] = body
    for path, data in files.items():
        image[file_sector[path] * SECTOR:file_sector[path] * SECTOR + len(data)] = data
    primary = bytearray(SECTOR)
    primary[:7] = b"\x01CD001\x01"
    primary[40:72] = volume.ljust(32, b" ")
    primary[80:88] = dual(len(image) // SECTOR, 4)
    primary[120:128] = dual(1, 2) * 2
    primary[128:132] = dual(SECTOR, 2)
    primary[132:140] = dual(10, 4)
    struct.pack_into("<I", primary, 140, 18)
    struct.pack_into(">I", primary, 148, 19)
    root = record(b"\0", dir_sector[""], SECTOR, True)
    primary[156:156 + len(root)] = root
    image[16 * SECTOR:17 * SECTOR] = primary
    image[17 * SECTOR:17 * SECTOR + 7] = b"\xffCD001\x01"
    return bytes(image), file_sector


class IsoTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.files = game_files()
        self.files["PVEH/COMP/CAR1.BTV"] = b"model"
        self.files["TRACKS/CRASH1.RWS"] = b"music, not read by the editor"
        image, self.sectors = make_iso(self.files)
        self.original = self.folder / "original.iso"
        self.original.write_bytes(image)

    def edited_iso(self, changes, name="edited.iso"):
        image = bytearray(self.original.read_bytes())
        for path, data in changes.items():
            start = self.sectors[path] * SECTOR
            image[start:start + len(data)] = data
        target = self.folder / name
        target.write_bytes(image)
        return target

    def test_patch_from_an_edited_iso_rebuilds_it_exactly(self):
        bgd = "TRACKS/EU/C1_V1/GAMEDATA.BGD"
        changes = {lp.STAGEHED: edit(self.files[lp.STAGEHED], row(1) + GOALS, b"\x00\x00\x7a\x45"),
                   bgd: edit(self.files[bgd], 21 * SECTOR + 0x30, b"\x11\x22")}
        edited = self.edited_iso(changes)
        self.assertEqual(lp.changed_files(self.original, edited), sorted(changes))
        patch = lp.patch_from_isos(self.original, edited)
        self.assertEqual(patch.title, "edited")
        self.assertEqual([item["level"] for item in patch.levels], [1])
        rebuilt = self.folder / "rebuilt.iso"
        result = lp.build_iso(self.original, [patch], rebuilt)
        self.assertEqual(rebuilt.read_bytes(), edited.read_bytes())
        self.assertEqual(result["sha256"], hashlib.sha256(edited.read_bytes()).hexdigest())

    def test_isos_with_other_layouts_are_refused(self):
        other = make_iso(dict(self.files, **{"DATA/EXTRA.BIN": b"x"}))[0]
        target = self.folder / "other.iso"
        target.write_bytes(other)
        with self.assertRaisesRegex(ValueError, "same files"):
            lp.changed_files(self.original, target)

    def test_open_iso_copies_only_what_the_editor_reads(self):
        folder = self.folder / "opened"
        iso_folder.extract(self.original, folder)
        copied = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
        self.assertIn("PVEH/COMP/CAR1.BTV", copied)
        self.assertIn(lp.STAGEHED, copied)
        self.assertNotIn("TRACKS/CRASH1.RWS", copied)
        self.assertEqual((folder / lp.STAGEHED).read_bytes(), self.files[lp.STAGEHED])
        self.assertEqual(iso_folder.source_iso(folder), self.original.resolve())
        self.assertEqual(len(events.load_crash_events(folder)), 100)
        self.assertEqual(iso_folder.extract(self.original, folder), folder)   # reused as it is
        note = json.loads((folder / iso_folder.SOURCE_NOTE).read_text(encoding="utf-8"))
        self.assertEqual(note["files"][lp.STAGEHED], hashlib.sha256(self.files[lp.STAGEHED]).hexdigest())
        stat = self.original.stat()
        os.utime(self.original, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))
        self.assertIsNone(iso_folder.source_iso(folder))
        with self.assertRaises(FileExistsError):
            iso_folder.extract(self.original, folder)


class EditorPatchTests(unittest.TestCase):
    def window(self):
        """The disc editor window (hidden), with no game folder open."""
        import tkinter as tk
        from editor import native_events_ui as ui
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        root.withdraw()
        self.addCleanup(root.destroy)
        with mock.patch.object(Path, "is_file", return_value=False):   # not the local game folder
            window = ui.NativeEventsWindow(root, lambda: None)
        window.withdraw()

        def close():
            window.worker.shutdown()
            window.destroy()
            root.update()
        self.addCleanup(close)

        class Hidden(ui.ProgressDialog):
            def __init__(self, *args, **options):
                super().__init__(*args, **options)
                self.withdraw()
        quiet = mock.patch.object(ui, "ProgressDialog", Hidden)
        quiet.start()
        self.addCleanup(quiet.stop)
        return ui, root, window

    def wait(self, root, done):
        end = time.monotonic() + 30
        while not done() and time.monotonic() < end:
            root.update()
            time.sleep(0.02)

    def test_open_iso_copies_the_files_and_opens_that_folder(self):
        ui, root, window = self.window()
        image, _sectors = make_iso(game_files())
        with tempfile.TemporaryDirectory() as name:
            iso = Path(name) / "Edited disc.iso"
            iso.write_bytes(image)
            with mock.patch.object(ui, "OPENED_ISOS", Path(name) / "opened"), \
                    mock.patch.object(ui.filedialog, "askopenfilename", return_value=str(iso)), \
                    mock.patch.object(ui.messagebox, "showerror") as error:
                window.choose_iso()
                self.wait(root, lambda: window.game is not None and window.job is None)
                error.assert_not_called()
                self.assertEqual(window.game, Path(name) / "opened" / "Edited disc")
                self.assertEqual(len(window.events), 100)
                self.assertEqual(iso_folder.source_iso(window.game), iso.resolve())

    def test_patch_buttons_make_a_patch_and_build_the_iso_from_it(self):
        ui, root, window = self.window()
        image, sectors = make_iso(game_files())
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            original = folder / "original.iso"
            original.write_bytes(image)
            edited_image = bytearray(image)
            start = sectors[lp.STAGEHED] * SECTOR + row(7) + GOALS
            edited_image[start:start + 4] = struct.pack("<f", 2500)
            edited = folder / "Level seven.iso"
            edited.write_bytes(edited_image)
            patch_path, rebuilt = folder / "Level seven.b3patch", folder / "rebuilt.iso"
            with mock.patch.object(ui.filedialog, "askopenfilename",
                                   side_effect=[str(original), str(edited), str(original)]), \
                    mock.patch.object(ui.filedialog, "asksaveasfilename",
                                      side_effect=[str(patch_path), str(rebuilt)]), \
                    mock.patch.object(ui.filedialog, "askopenfilenames", return_value=[str(patch_path)]), \
                    mock.patch.object(ui.messagebox, "showerror") as error:
                dialog = ui.PatchesDialog(window)
                dialog.withdraw()
                dialog.choose(window.make_patch)
                self.wait(root, lambda: window.job is None and patch_path.exists())
                self.assertFalse(dialog.winfo_exists())
                self.assertIn("Level patch written", window.status.get())
                self.assertEqual([item["level"] for item in lp.load_patch(patch_path).levels], [7])
                window.build_from_patches()
                self.wait(root, lambda: window.job is None and "Verified copy" in window.status.get())
                error.assert_not_called()
            self.assertEqual(rebuilt.read_bytes(), edited.read_bytes())

    def test_build_iso_copy_writes_a_patch_next_to_the_iso(self):
        from editor import native_events_ui as ui
        files = game_files()
        with tempfile.TemporaryDirectory() as name:
            game = Path(name) / "game"
            for path, data in files.items():
                (game / path).parent.mkdir(parents=True, exist_ok=True)
                (game / path).write_bytes(data)
            changes = {lp.STAGEHED: (files[lp.STAGEHED], edit(files[lp.STAGEHED], row(4) + GOALS, b"\x01\x02"))}
            iso = Path(name) / "Level four - edited.iso"
            note = ui.write_patch(game, changes, iso)
            self.assertEqual(note, "level patch Level four - edited.b3patch")
            patch = lp.load_patch(iso.with_suffix(".b3patch"))
            self.assertEqual([item["level"] for item in patch.levels], [4])
            self.assertIn("no level patch", ui.write_patch(game, changes, iso))   # never replaces a file
            with mock.patch.object(ui, "OPENED_ISOS", Path(name) / "opened"):
                self.assertEqual(ui.opened_folder(Path(name) / "Some disc.iso"),
                                 Path(name) / "opened" / "Some disc")


if __name__ == "__main__":
    unittest.main()
