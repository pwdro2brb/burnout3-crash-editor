"""Disc reports for comparing game versions. Fixtures are synthetic: no game data."""
import contextlib
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import disc_report  # noqa: E402
from resources import iso_folder, native_iso, track_transfer as tt  # noqa: E402
from test_level_patch import game_files, make_iso  # noqa: E402


class DiscReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        usa = game_files()
        usa["SYSTEM.CNF"] = b"BOOT2 = cdrom0:\\SLUS_210.50;1\r\nVER = 1.00\r\nVMODE = NTSC\r\n"
        europe = {path: data for path, data in usa.items() if path not in ("SLUS_210.50", "DATA/GLOBALUS.BIN")}
        europe["SYSTEM.CNF"] = b"BOOT2 = cdrom0:\\SLES_525.85;1\r\nVER = 1.00\r\nVMODE = PAL\r\n"
        europe["SLES_525.85"] = bytes(range(255, -1, -1)) * 16
        europe["DATA/GLOBALEN.BIN"] = b"strings"
        europe["TRACKS/EU/C1_V1/GAMEDATA.BGD"] = usa["TRACKS/EU/C1_V1/GAMEDATA.BGD"][:-1] + b"\x01"
        self.usa, self.europe = usa, europe
        self.usa_iso, self.europe_iso = self.folder / "usa.iso", self.folder / "europe.iso"
        self.usa_iso.write_bytes(make_iso(usa)[0])
        self.europe_iso.write_bytes(make_iso(europe, b"SLES_52585")[0])

    def test_report_names_the_version_and_hashes_every_file(self):
        data = disc_report.report(self.usa_iso)
        who = data["identity"]
        self.assertEqual((who["serial"], who["executable"], who["volume"]), ("SLUS-21050", "SLUS_210.50", "SLUS_21050"))
        self.assertEqual(who["pcsx2_crc"], f"{tt.elf_crc(self.usa['SLUS_210.50']):08X}")
        self.assertEqual(who["known_as"], "Burnout 3: Takedown USA")
        self.assertEqual(set(data["files"]), set(self.usa))
        stage = data["files"]["DATA/STAGEHED.BIN"]
        self.assertEqual(stage["sha256"], hashlib.sha256(self.usa["DATA/STAGEHED.BIN"]).hexdigest())
        self.assertIn("supported by the editor", disc_report.describe(data))
        europe = disc_report.report(self.europe_iso)
        self.assertEqual(europe["identity"]["serial"], "SLES-52585")
        self.assertIn("not supported", disc_report.describe(europe))

    def test_compare_splits_the_files_the_editor_reads(self):
        parts = disc_report.compare(disc_report.report(self.usa_iso), disc_report.report(self.europe_iso))
        editor = parts["editor"]
        self.assertEqual(editor["different"], ["SYSTEM.CNF", "TRACKS/EU/C1_V1/GAMEDATA.BGD"])
        self.assertEqual(editor["only_first"], ["DATA/GLOBALUS.BIN", "SLUS_210.50"])
        self.assertEqual(editor["only_second"], [])
        self.assertIn("DATA/STAGEHED.BIN", editor["same"])
        self.assertEqual(parts["other"]["only_second"], ["DATA/GLOBALEN.BIN", "SLES_525.85"])

    def test_editor_names_the_disc_it_refuses(self):
        for read in (lambda: native_iso._files(self.europe_iso.open("rb")),
                     lambda: iso_folder.extract(self.europe_iso, self.folder / "opened")):
            with self.assertRaisesRegex(ValueError, "This disc is SLES_52585, not Burnout 3 USA"):
                read()

    def test_command_line_writes_a_new_report_and_compares_two(self):
        usa, europe = self.folder / "usa.json", self.folder / "europe.json"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as errors:
            self.assertEqual(disc_report.main(["report", str(self.usa_iso), "--out", str(usa)]), 0)
            self.assertEqual(disc_report.main(["report", str(self.europe_iso), "--out", str(europe)]), 0)
            self.assertEqual(disc_report.main(["report", str(self.usa_iso), "--out", str(usa)]), 1)
        self.assertIn("error:", errors.getvalue())
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            self.assertEqual(disc_report.main(["compare", str(usa), str(europe)]), 0)
        self.assertIn("different: TRACKS/EU/C1_V1/GAMEDATA.BGD", shown.getvalue())
        self.assertIn("Second: Burnout 3: Takedown Europe (SLES-52585)", shown.getvalue())


if __name__ == "__main__":
    unittest.main()
