"""Exercise the native-event Tk controls with hidden windows and generated inputs."""
from dataclasses import replace
import math
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor import gui, native_events_ui as ui
from editor.test_map_view import on_the_right
from resources.crash_events import CrashEvent, bgd_path
from resources.native_traffic import read_groups


GROUPS = (("COMPCAR14", "COMPCAR12"), ("HEVYCAR33",), (), (), (), ())


class WindowCase(unittest.TestCase):
    """The window with two generated events open, and no test of its own."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game = Path(folder.name)
        self.a = CrashEvent("1G0007EUC3V1", "EU_C3_V1", "Grand Slam", 97, 0, 0, 0,
                            2048, (300, 200, 100), (300, 200, 100), 10, 10)
        self.b = CrashEvent("1G0003USC2V1", "US_C2_V1", "Other", 96, 1, 0, 0,
                            4096, (700, 400, 100), (800, 400, 100), 9, 8)
        for event in (self.a, self.b):
            path = bgd_path(self.game, event.track)
            path.parent.mkdir(parents=True)
            path.write_bytes(b"track")
        self.active = None
        self.catalog = self.replace(ui, "load_crash_events", return_value=(self.b, self.a))
        self.groups = self.replace(ui, "read_groups", return_value=GROUPS)
        self.replace(ui, "read_roads", return_value={
            "path_count": 1, "paths": [{"id": 0, "center": [[0, 0, 0], [20, 0, 12]]}]})
        self.error = self.replace(ui.messagebox, "showerror")
        self.info = self.replace(ui.messagebox, "showinfo")
        self.confirm = self.replace(ui.messagebox, "askyesno", return_value=False)
        with patch.object(Path, "is_file", return_value=False):
            self.window = ui.NativeEventsWindow(self.root, lambda: self.active)
        self.window.withdraw()
        self.addCleanup(self.clean_window)
        self.window.open_game(self.game)
        self.finish_job()

    def replace(self, target, name, **options):
        setting = patch.object(target, name, **options)
        self.addCleanup(setting.stop)
        return setting.start()

    def clean_window(self):
        if self.window.winfo_exists():
            self.window.worker.shutdown()
            self.window.destroy()
        self.root.update()

    def finish_job(self):
        end = time.monotonic() + 5
        while self.window.job is not None and time.monotonic() < end:
            self.root.update()
            time.sleep(0.005)
        self.assertIsNone(self.window.job)
        self.root.update()

    def swap_first_group(self):
        self.window.models.selection_set("0/0", "0/1")
        self.window.swap()


class NativeEventGuiTests(WindowCase):
    def test_offline_browsing_locate_and_divergent_thresholds(self):
        window = self.window
        self.assertEqual(window.event, self.a)
        self.groups.assert_called_once()  # Initial selection only decodes its own track.
        self.assertEqual(window.fields[0].get(), "300")
        self.assertEqual(window.crash_count.get(), "10")
        self.assertEqual(len(window.models.get_children()), 3)
        window.locate()
        self.assertIn("paused", window.status.get())
        window.query.set("Grand")
        self.active = {"event_key": self.b.key}
        window.locate()
        self.assertEqual(window.event, self.b)
        self.assertEqual(window.query.get(), "")
        self.assertEqual(str(window.fields[0].cget("state")), "readonly")
        self.assertEqual(window.fields[0].get(), "700")
        self.assertEqual(str(window.crash_count.cget("state")), "readonly")
        self.assertIn("differ", window.limit_note.get())
        self.error.assert_not_called()

    def test_goals_of_a_million_or_more_are_flagged(self):
        window = self.window
        entry = window.fields[0]
        entry.delete(0, "end")
        entry.insert(0, "1400000")
        window.goals_changed()
        self.assertIn("Goals can be at most 999,999", window.goal_note.get())
        self.assertIn("turn on the experimental mode", window.goal_note.get())
        entry.delete(0, "end")
        entry.insert(0, "999999")
        window.goals_changed()
        self.assertEqual(window.goal_note.get(), "")

    def test_the_experimental_mode_asks_first_and_then_allows_bigger_goals(self):
        window = self.window
        ask = self.replace(ui.theme.BigWarning, "ask", return_value=False)
        window.big_goals.set(True)
        window.big_goals_toggled()                       # refused: the mode stays off
        self.assertFalse(window.big_goals.get())
        self.assertEqual(window.big_goal_banner.winfo_manager(), "")
        for entry, value in zip(window.fields, ("1400000", "850000", "550000")):
            entry.delete(0, "end")
            entry.insert(0, value)
        plan = lambda: window._export_plan(window.event, window.get_draft(), window.initial)
        self.assertNotIn("big_goals", plan()[2])         # prepare_changes then refuses them
        ask.return_value = True
        window.big_goals.set(True)
        window.big_goals_toggled()
        self.assertIn("EXPERIMENTAL", ask.call_args.args[1])
        self.assertIn("IMPOSSIBLE to win", ask.call_args.args[2])
        self.assertEqual(window.big_goal_banner.winfo_manager(), "grid")
        self.assertIn("EXPERIMENTAL MODE ON", window.big_goal_note.get())
        self.assertEqual(window.goal_note.get(), "")
        self.assertEqual((plan()[1], plan()[2]["big_goals"]), ((1400000, 850000, 550000), True))
        name = self.replace(ui.filedialog, "asksaveasfilename", return_value="")
        self.replace(ui.filedialog, "askopenfilename", return_value=str(self.game / "source.iso"))
        window.export(True)
        self.assertEqual(name.call_args.kwargs["initialfile"], "Grand Slam - edited.iso")
        window.fields[0].insert("end", "0")              # 14,000,000
        window.goals_changed()
        self.assertIn("at most 9,999,999", window.goal_note.get())
        window.big_goals.set(False)
        window.big_goals_toggled()                       # turning it off does not ask
        self.assertEqual(ask.call_count, 2)
        self.assertEqual(window.big_goal_banner.winfo_manager(), "")

    def test_more_than_64_crashed_vehicles_can_be_the_only_change_of_an_iso(self):
        window = self.window
        name = self.replace(ui.filedialog, "asksaveasfilename", return_value=str(self.game / "dest.iso"))
        self.replace(ui.filedialog, "askopenfilename", return_value=str(self.game / "source.iso"))
        self.assertFalse(window.crash_guard.get())
        window.export(True)
        self.assertIn("Change a model", window.status.get())
        self.assertEqual(window.guard_note.winfo_manager(), "")
        window.guard_button.invoke()
        self.assertTrue(window.crash_guard.get())
        self.assertEqual(window.guard_note.winfo_manager(), "grid")
        self.assertIn("not on a console yet", window.guard_note.cget("text"))
        prepared = self.replace(ui, "prepare_changes", return_value={"SLUS_210.50": (b"old", b"new")})
        self.replace(ui, "export_iso")
        window.export(True)
        self.finish_job()
        prepared.assert_called_once_with(self.game, self.a, GROUPS, None, expected_orders=GROUPS, crash_guard=True)
        self.assertEqual(name.call_args.kwargs["initialfile"],
                         "Burnout 3 - over 64 crashed vehicles - edited.iso")
        self.assertIn("More than 64 crashed vehicles · verified copy", window.status.get())
        self.swap_first_group()                          # with an edit, it goes along
        window.export(True)
        self.finish_job()
        self.assertEqual(prepared.call_args.kwargs, {"expected_orders": GROUPS, "crashbreaker_wrecks": None,
                                                     "crash_guard": True})
        self.assertEqual(name.call_args.kwargs["initialfile"],
                         "Grand Slam - over 64 crashed vehicles - edited.iso")
        window.guard_button.invoke()
        self.assertEqual(window.guard_note.winfo_manager(), "")

    def test_the_patch_for_more_crashed_vehicles_goes_with_every_event_of_an_export(self):
        window = self.window
        self.swap_first_group()
        window.focus_event(self.b.key)
        self.swap_first_group()
        window.guard_button.invoke()
        many = self.replace(ui, "prepare_many", return_value={"DATA/STAGEHED.BIN": (b"old", b"new")})
        self.replace(ui, "export_resources", return_value=self.game / "result")
        self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        self.confirm.return_value = True
        window.export(False)
        self.finish_job()
        self.assertEqual([options["crash_guard"] for _e, _o, _g, options in many.call_args.args[1]], [True, True])

    def test_a_game_that_has_the_patch_for_more_crashed_vehicles_shows_it(self):
        window = self.window
        (self.game / ui.EXECUTABLE).write_bytes(b"the game's program")
        has = self.replace(ui, "has_crash_guard", return_value=True)
        window.open_game(self.game)
        self.finish_job()
        has.assert_called_once_with(b"the game's program")
        self.assertTrue(window.crash_guard.get())
        self.assertTrue(window.guard_button.instate(["disabled"]))
        self.assertIn("already has the patch", window.guard_note.cget("text"))
        has.return_value = False                         # another game: off again
        window.open_game(self.game)
        self.finish_job()
        self.assertFalse(window.crash_guard.get())
        self.assertTrue(window.guard_button.instate(["!disabled"]))
        self.assertNotIn("already has", window.guard_note.cget("text"))

    def test_the_big_warning_gives_the_answer_of_its_buttons(self):
        for button, answer in (("accept_button", True), ("refuse_button", False)):
            dialog = ui.theme.BigWarning(self.window, ui.BIG_GOALS_TITLE, ui.BIG_GOALS_TEXT, "Go on")
            getattr(dialog, button).invoke()
            self.assertEqual((dialog.accepted, bool(dialog.winfo_exists())), (answer, False))

    def test_filter_remembers_model_order_and_thresholds(self):
        window = self.window
        window.models.selection_set("0/0", "1/0")
        window.swap()
        self.assertEqual(window.orders, GROUPS)
        self.swap_first_group()
        window.fields[0].delete(0, "end")
        window.fields[0].insert(0, "425")
        window.crash_count.delete(0, "end")
        window.crash_count.insert(0, "12")
        window.query.set("no such event")
        self.assertIsNone(window.event)
        self.assertFalse(window.models.get_children())
        window.query.set("grand")
        self.assertEqual(window.orders[0], ("COMPCAR12", "COMPCAR14"))
        self.assertEqual(window.fields[0].get(), "425")
        self.assertEqual(window.crash_count.get(), "12")
        self.assertFalse(window.close())
        self.assertTrue(window.winfo_exists())
        self.confirm.assert_called_once()

    def test_export_buttons_use_snapshot_and_recognize_exported_edit(self):
        window = self.window
        self.swap_first_group()
        expected = (("COMPCAR12", "COMPCAR14"), *GROUPS[1:])
        changes = {"DATA/STAGEHED.BIN": (b"old", b"new")}
        prepared = self.replace(ui, "prepare_changes", return_value=changes)
        written = self.replace(ui, "export_resources", return_value=self.game / "result")
        self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        window.export(False)
        self.finish_job()
        prepared.assert_called_once_with(self.game, self.a, expected, None, expected_orders=GROUPS,
                                         crashbreaker_wrecks=None)
        written.assert_called_once_with(self.game, self.game, self.a, changes)
        self.assertIn("result", window.status.get())
        self.replace(ui.filedialog, "askopenfilename", return_value=str(self.game / "source.iso"))
        self.replace(ui.filedialog, "asksaveasfilename", return_value=str(self.game / "dest.iso"))
        iso = self.replace(ui, "export_iso")
        window.export(True)
        window.focus_event(self.b.key)  # In-flight export belongs to the event clicked.
        self.finish_job()
        iso.assert_called_once()
        self.assertEqual(iso.call_args.args, (self.game / "source.iso", self.game / "dest.iso", changes))
        self.assertTrue(callable(iso.call_args.kwargs["progress"]))
        self.assertIn("Grand Slam", window.status.get())
        self.assertTrue(window.close())
        self.confirm.assert_not_called()

    def test_one_export_can_hold_every_edited_event(self):
        window = self.window
        self.swap_first_group()                      # edit Grand Slam
        window.focus_event(self.b.key)
        self.swap_first_group()                      # edit the other event too
        changes = {"DATA/STAGEHED.BIN": (b"old", b"new")}
        many = self.replace(ui, "prepare_many", return_value=changes)
        single = self.replace(ui, "prepare_changes", return_value=changes)
        written = self.replace(ui, "export_resources", return_value=self.game / "result")
        self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        self.confirm.return_value = True
        window.export(False)
        self.finish_job()
        single.assert_not_called()
        edits = many.call_args.args[1]
        self.assertEqual({edit[0].key for edit in edits}, {self.a.key, self.b.key})
        self.assertEqual([e.key for e in written.call_args.args[2]], [self.b.key, self.a.key])
        self.assertIn("Grand Slam", window.status.get())
        self.confirm.return_value = False
        self.assertTrue(window.close())          # both drafts count as exported now

    def test_declining_the_combined_export_keeps_the_open_event_only(self):
        window = self.window
        self.swap_first_group()
        window.focus_event(self.b.key)
        self.swap_first_group()
        changes = {"DATA/STAGEHED.BIN": (b"old", b"new")}
        single = self.replace(ui, "prepare_changes", return_value=changes)
        many = self.replace(ui, "prepare_many", return_value=changes)
        self.replace(ui, "export_resources", return_value=self.game / "result")
        self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        self.confirm.return_value = False
        window.export(False)
        self.finish_job()
        many.assert_not_called()
        self.assertEqual(single.call_args.args[1], self.b)

    def test_crashbreaker_alone_can_be_exported_within_observed_range(self):
        folder = self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        window = self.window
        window.crash_count.delete(0, "end")
        window.crash_count.insert(0, "16")
        window.export(False)
        self.assertIn("6 to 15", window.status.get())
        folder.assert_not_called()
        window.crash_count.delete(0, "end")
        window.crash_count.insert(0, "6")
        prepared = self.replace(ui, "prepare_changes", return_value={})
        self.replace(ui, "export_resources", return_value=self.game / "result")
        window.export(False)
        self.finish_job()
        prepared.assert_called_once_with(self.game, self.a, GROUPS, None, expected_orders=GROUPS,
                                         crashbreaker_wrecks=6)
        window.close()
        self.confirm.assert_not_called()

    def test_unchanged_invalid_and_failed_exports_retain_current_draft(self):
        dialog = self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        window = self.window
        window.export(False)
        self.assertIn("Change a model", window.status.get())
        window.fields[0].insert("end", "x")
        window.export(False)
        self.assertIn("whole numbers", window.status.get())
        dialog.assert_not_called()
        window.fields[0].delete(0, "end")
        window.fields[0].insert(0, "450")
        self.replace(ui, "prepare_changes", side_effect=ValueError("Track changed"))
        window.export(False)
        self.finish_job()
        self.assertEqual(window.status.get(), "Track changed")
        self.assertEqual(window.fields[0].get(), "450")
        self.error.assert_called_once()
        self.assertFalse(window.close())

    def test_opening_a_folder_preserves_draft_if_loading_or_confirmation_fails(self):
        self.swap_first_group()
        self.catalog.side_effect = ValueError("Other region")
        self.window.open_game(self.game)
        self.finish_job()
        self.assertIn("region", self.window.status.get())
        self.confirm.assert_not_called()
        self.catalog.side_effect = None
        self.window.open_game(self.game)
        self.finish_job()
        self.assertEqual(self.window.orders[0], ("COMPCAR12", "COMPCAR14"))
        self.confirm.assert_called_once()
        self.assertIn("were kept", self.window.status.get())

    def test_project_entry_works_disconnected_and_observes_pause_state(self):
        app = gui.EditorApp.__new__(gui.EditorApp)
        app.root = self.root
        app.connected = app.profile_valid = app.core_paused = False
        app.native_identity = {"event_key": self.a.key}
        app.closed = app.busy = app.pending = False
        app._submit = Mock()
        app.controller = Mock()
        with patch.object(ui, "NativeEventsWindow", return_value=self.window) as ctor:
            app.open_native_events()
            current = ctor.call_args.args[1]
        self.assertIsNone(current())
        app.connected = app.profile_valid = True
        self.assertIsNone(current())
        app.core_paused = True
        self.assertEqual(current(), app.native_identity)
        self.swap_first_group()
        app.close()
        app._submit.assert_not_called()
        self.assertTrue(self.window.winfo_exists())


class StartTabTests(NativeEventGuiTests):
    """The Start and pickups tab edits a draft start grid that the export writes."""

    def setUp(self):
        from editor import test_start_grid as synthetic
        from resources import start_grid as sg
        self.sg = sg
        self.grid = sg.read_grid(synthetic.track(), synthetic.DESCRIPTOR)
        patch.object(ui, "read_grid", return_value=self.grid).start()
        self.addCleanup(patch.stopall)
        super().setUp()
        self.tab = self.window.start_tab
        self.window.tabs.select(self.tab.page)
        self.tab.canvas.configure(width=400, height=300)
        self.root.update()

    def pick(self, iid):
        self.tab.tree.selection_set(iid)
        self.root.update()
        self.tab.row_selected()

    def test_lists_the_start_pickups_and_ramps(self):
        tab = self.tab
        self.assertEqual(tab.tree.get_children(), ("start", "pickup:0", "pickup:1", "pickup:2", "pickup:3", "ramp:0"))
        self.assertIn("2 pickups in a normal Crash (4 in all modes", tab.summary.get())
        self.assertEqual(tab.tree.item("pickup:2", "tags"), ("hidden",))  # skull only in the other modes
        self.pick("pickup:1")
        self.assertEqual(tab.kind.get(), "Multiplier x2")
        tab.kind.set("Multiplier x4")
        tab.mode_vars[2].set(False)
        tab.apply_item()
        self.assertEqual((tab.grid.pickups[1].kind, tab.grid.pickups[1].modes), (6, 5))
        self.assertIn("Multiplier x4", self.window.status.get())

    def test_pickups_and_ramps_get_a_height_over_the_road(self):
        tab, status = self.tab, self.window.status
        self.pick("pickup:1")
        self.assertEqual((tab.item_name.get(), tab.height.get()), ("Pickup", "3.8"))   # (the only road is at height 0)
        self.assertIn("only in a jump", tab.item_note.cget("text"))
        for text in ("high", "", "61", "-3.5", "nan"):
            tab.height.delete(0, "end")
            tab.height.insert(0, text)
            tab.apply_item()
            self.assertIn("a number from -3 to 60", status.get())
        before = tab.grid.pickups[1]
        tab.height.delete(0, "end")
        tab.height.insert(0, "2,5")
        tab.apply_item()
        self.assertEqual(tab.grid.pickups[1], replace(before, position=(before.position[0], 2.5, before.position[2])))
        self.assertIn("is now Multiplier x2, 2.5 units over the road", status.get())
        self.assertEqual(tab.item_note.cget("text"), "")
        # The height goes along to another place, unless it says nothing there.
        tab.place_at((10.0, 4.0, 6.0), (20.0, 0.0, 12.0))
        self.assertAlmostEqual(tab.grid.pickups[1].position[1], 6.5)
        self.assertIn("moved to 10, 4, 6, 2.5 units over the road", status.get())
        tab.grid = replace(tab.grid, pickups=(replace(before, position=(10.0, 400.0, 6.0)),))
        tab.selected = ("pickup", 0)
        tab.place_at((10.0, 0.0, 6.0), (20.0, 0.0, 12.0))
        self.assertAlmostEqual(tab.grid.pickups[0].position[1], self.sg.PICKUP_HEIGHT)
        # A car has none of these.
        self.pick("start")
        self.assertEqual(tab.height.get(), "")
        tab.apply_item()
        self.assertEqual(status.get(), "Select a pickup or a ramp first.")

    def test_a_ramp_has_a_kind_an_angle_and_a_height(self):
        tab, status = self.tab, self.window.status
        self.assertEqual(tab.tree.item("ramp:0", "values")[0], "Ramp · low")
        self.pick("pickup:0")
        self.assertTrue(all(button.instate(["disabled"]) for button in tab.turn_buttons))
        tab.turn(15)
        self.assertEqual(status.get(), "Select a ramp to turn it.")
        self.pick("ramp:0")
        self.assertEqual((tab.item_name.get(), tab.kind.get(), tab.height.get()), ("Ramp", "Low", "2.0"))
        self.assertEqual(tuple(tab.kind.cget("values")), self.sg.RAMP_KINDS)
        self.assertTrue(all(box.instate(["disabled"]) for box in tab.mode_boxes))
        self.assertIn("8 units long and 6 wide; it rises 1.2.", tab.item_note.cget("text"))
        self.assertIn("a car drives under it", tab.item_note.cget("text"))
        tab.kind.set("High right side")
        tab.height.delete(0, "end")
        tab.height.insert(0, "0")
        tab.apply_item()
        ramp = tab.grid.ramps[0]
        self.assertEqual((ramp.variant, ramp.position[1]), (2, 0.0))
        self.assertIn("Ramp 1 is now high right side, 0.0 units over the road", status.get())
        self.assertIn("it rises 1 on its left side and 3.2 on its right.", tab.item_note.cget("text"))
        self.assertNotIn("drives under", tab.item_note.cget("text"))
        self.assertTrue(all(button.instate(["!disabled"]) for button in tab.turn_buttons))
        tab.turn_buttons[1].invoke()
        self.assertEqual(tab.grid.ramps[0], self.sg.turn_ramp(ramp, 15))
        self.assertIn("turned 15° to the right", status.get())
        tab.turn_buttons[0].invoke()
        self.assertAlmostEqual(tab.grid.ramps[0].at[0], ramp.at[0])
        with patch.object(tab, "walls", return_value=Mock(open_at=Mock(return_value=False))):
            tab.refresh()
            self.assertIn("walls keep the cars away", tab.item_note.cget("text"))
            self.pick("pickup:1")
            self.assertIn("gets there only by flying", tab.item_note.cget("text"))
        self.pick("pickup:1")
        self.assertEqual(tuple(tab.kind.cget("values")), self.sg.KINDS)
        self.assertTrue(all(box.instate(["!disabled"]) for box in tab.mode_boxes))

    def test_pickups_and_ramps_go_anywhere_when_asked(self):
        tab, status = self.tab, self.window.status
        project, _ = tab._frame()
        away = project((60.0, 0.0, 60.0))                      # 40 units past the end of the only road
        self.pick("ramp:0")
        tab.toggle_placing()
        self.assertIn("Click a road", tab.hint.get())
        tab.press(Mock(x=away[0], y=away[1]))
        self.assertIn("or tick", status.get())
        self.assertTrue(tab.placing)
        tab.anywhere.set(True)
        tab.show_hint()
        self.assertIn("Click the map", tab.hint.get())
        before = tab.grid.ramps[0]
        tab.press(Mock(x=away[0], y=away[1]))
        self.assertFalse(tab.placing)
        ramp = tab.grid.ramps[0]
        self.assertEqual([round(v) for v in ramp.position], [60, 2, 60])       # as high over the road as before
        self.assertEqual([round(v, 6) for v in ramp.at], [round(v, 6) for v in before.at])
        self.assertIn("2.0 units over the road", status.get())
        # The same on a road: the ramp keeps its angle there; without it, it faces along the road.
        tab.place_at((10.0, 0.0, 6.0), (20.0, 0.0, 12.0))
        self.assertAlmostEqual(tab.grid.ramps[0].at[0], before.at[0])
        tab.anywhere.set(False)
        tab.place_at((10.0, 0.0, 6.0), (20.0, 0.0, 12.0))
        self.assertAlmostEqual(tab.grid.ramps[0].at[0] / tab.grid.ramps[0].at[2], 20.0 / 12.0)
        # The cars stay on the roads.
        tab.anywhere.set(True)
        self.pick("start")
        tab.toggle_placing()
        self.assertIn("Click a road", tab.hint.get())
        start = tab.grid.position
        tab.press(Mock(x=away[0], y=away[1]))
        self.assertEqual((status.get(), tab.grid.position), ("Click closer to a road.", start))
        # Without roads there is still a place, at the height of the start, but no height over a road to set.
        self.window.roads = {"paths": []}
        self.assertEqual(tab.free_point(*project((20.0, 0.0, 30.0)))[0][1], start[1])
        self.pick("pickup:0")
        self.assertEqual(tab.height.get(), "")
        tab.height.insert(0, "3")
        tab.apply_item()
        self.assertIn("a height over them says nothing", status.get())
        tab.height.delete(0, "end")
        tab.apply_item()
        self.assertIn("Pickup 1 is now", status.get())

    def test_new_items_start_at_the_height_of_the_road_and_copy_the_selected_one(self):
        tab = self.tab
        self.pick("start")
        tab.add_pickup()                                       # (the start is 2 units over the only road)
        self.assertAlmostEqual(tab.grid.pickups[-1].position[1], self.sg.PICKUP_HEIGHT)
        tab.toggle_placing()
        self.pick("start")
        tab.anywhere.set(True)
        tab.add_ramp()
        self.assertIn("Click the map to place it", self.window.status.get())
        ramp = tab.grid.ramps[-1]
        self.assertEqual((ramp.position[1], ramp.variant), (0.0, 0))
        self.assertAlmostEqual(ramp.at[0], 1.0)                # the way the car starts, not the road's
        tab.toggle_placing()
        tab.kind.set("Tall")
        tab.apply_item()
        tab.add_ramp()
        self.assertEqual(len(tab.grid.ramps), 3)
        self.assertEqual(tab.grid.ramps[2], tab.grid.ramps[1])
        self.assertEqual(tab.selected, ("ramp", 2))

    def test_the_open_page_of_tools_leaves_the_rest_to_the_list(self):
        tab = self.tab
        heights = []
        for page in (tab.item_page, tab.move_page, tab.camera_page, tab.item_page):
            tab.tools.select(page)
            self.root.update()
            heights.append(int(tab.tools.cget("height")))
            self.assertEqual(heights[-1], page.winfo_reqheight())
        self.assertEqual(heights[0], heights[-1])
        self.assertGreater(len(set(heights)), 1)               # (each page has its own height)
        self.pick("ramp:0")                                    # its note takes room under the buttons
        self.root.update()
        self.assertGreater(int(tab.tools.cget("height")), heights[0])

    def test_the_map_shows_how_big_a_ramp_is_from_close(self):
        tab = self.tab
        tab.draw()
        self.assertEqual(len(tab.canvas.find_withtag("ramp:0")), 1)           # the whole level: only its triangle
        x, _y, z = tab.grid.ramps[0].position
        tab.view = (x, z, 60.0)
        tab.draw()
        outline, _triangle = tab.canvas.find_withtag("ramp:0")
        xs, ys = tab.canvas.coords(outline)[::2], tab.canvas.coords(outline)[1::2]
        scale = tab._frame()[1]
        self.assertAlmostEqual(max(ys) - min(ys), 8.0 * scale)                # (it faces up the map)
        self.assertAlmostEqual(max(xs) - min(xs), 6.0 * scale)

    def test_placing_on_the_map_follows_the_road(self):
        tab = self.tab
        self.pick("start")
        tab.toggle_placing()
        self.assertTrue(tab.placing)
        project, _ = tab._frame()
        x, y = project((10.0, 0.0, 6.0))  # middle of the only road, from (0, 0, 0) to (20, 0, 12)
        area = ((-50.0, -50.0), (50.0, -50.0), (50.0, 50.0), (-50.0, 50.0))
        with patch.object(tab, "sections", return_value={12: [area]}):
            tab.press(Mock(x=x, y=y))
        self.assertFalse(tab.placing)
        self.assertEqual([round(v, 3) for v in tab.grid.position], [10.0, 0.0, 6.0])
        self.assertEqual(tab.grid.section, 12)  # the streaming section follows the car
        # The car kept facing +x, so it faces along the road rather than against it.
        self.assertGreater(tab.grid.at[0], 0.8)
        tab.flip()
        self.assertLess(tab.grid.at[0], -0.8)
        tab.add_pickup()  # a new boost in the normal mode, waiting for a click
        self.assertTrue(tab.placing)
        tab.place_at((20.0, 0.0, 12.0), (20.0, 0.0, 12.0))
        added = tab.grid.pickups[-1]
        self.assertEqual((added.kind, added.modes), (0, 1))
        self.assertAlmostEqual(added.position[1], self.sg.PICKUP_HEIGHT, places=5)
        self.pick("ramp:0")
        tab.remove()
        self.assertEqual(tab.grid.ramps, ())

    def test_the_second_player_s_car_is_listed_drawn_and_placed(self):
        tab = self.tab
        grid = self.sg.place_second(self.grid, (10.0, 2.0, 36.0), self.grid.at)     # 6 units beside the first
        tab.load(tab.event, tab.track, grid)
        self.root.update()
        self.assertEqual(tab.tree.get_children()[:3], ("start", "second", "pickup:0"))
        self.assertEqual([str(v) for v in tab.tree.item("second", "values")],
                         ["Second player's car", "A, B", "10, 2, 36"])
        self.assertEqual(tab.warning.cget("text"), "")
        self.assertEqual(len(tab.canvas.find_withtag("second")), 2)                  # the hollow arrow and its label
        # A click on its arrow selects it; placed or turned, the first car stays where it is.
        project, _ = tab._frame()
        x, y = project(grid.second.position)
        away = project(grid.position)
        tab.press(Mock(x=x + (x - away[0]) / 3, y=y + (y - away[1]) / 3))
        self.assertEqual((tab.selected, tab.tree.selection()), (("second",), ("second",)))
        tab.place_at((10.0, 0.0, 6.0), (-20.0, 0.0, -12.0))
        self.assertEqual((tab.grid.second.position, tab.grid.position), ((10.0, 0.0, 6.0), grid.position))
        self.assertGreater(tab.grid.second.at[0], 0.8)                               # the first car's way
        self.assertIn("The second player's car moved to", self.window.status.get())
        tab.flip()
        self.assertLess(tab.grid.second.at[0], -0.8)
        self.assertEqual(tab.grid.at, grid.at)
        tab.remove()
        self.assertIn("the cars cannot be removed", self.window.status.get())
        self.assertIsNotNone(tab.grid.second)
        # A bad place is said under the list.
        tab.place_at((300.0, 2.0, 30.0), (1.0, 0.0, 0.0))
        self.assertIn("The second player's car would start 290 units from the first car", tab.warning.cget("text"))
        # The first car takes the second one along when it is placed or turned.
        self.pick("start")
        with patch.object(tab, "sections", return_value=None):
            tab.place_at((10.0, 0.0, 6.0), (20.0, 0.0, 12.0))
        self.assertAlmostEqual(math.dist(tab.grid.second.position, (10.0, 0.0, 6.0)), 5.0, places=6)
        self.assertIn("with the second player's car beside it", self.window.status.get())
        self.assertEqual(tab.warning.cget("text"), "")
        before = tab.grid.second
        tab.flip()
        self.assertAlmostEqual(math.dist(tab.grid.second.position, tab.grid.position), 5.0, places=6)
        self.assertLess(sum(a * b for a, b in zip(tab.grid.second.at, before.at)), -0.99)
        tab.reset()
        self.assertEqual(tab.grid, grid)

    def test_the_starts_are_drawn_apart_on_a_map(self):
        from editor.start_tab import draw_starts
        first, second = ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)), ((6.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        canvas = self.tab.canvas
        for scale, selected, order in ((4.0, None, ["second", "start"]), (4.0, "second", ["start", "second"]),
                                       (0.5, None, ["start"]), (0.5, "second", ["start", "second"])):
            with self.subTest(scale=scale, selected=selected):
                canvas.delete("all")
                draw_starts(canvas, lambda p: (100 + p[0] * scale, 100 - p[2] * scale), first, second,
                            selected=selected, tags=("item",))
                arrows = [i for i in canvas.find_all() if canvas.type(i) == "polygon"]
                self.assertEqual([canvas.gettags(i)[1] for i in arrows], order)
                labels = {canvas.itemcget(i, "text"): canvas.bbox(i) for i in canvas.find_all()
                          if canvas.type(i) == "text"}
                if len(order) > 1:                                                    # the labels do not touch
                    self.assertLess(labels["START"][2], labels["2ND"][0])

    def test_copying_another_events_grid_asks_first(self):
        from editor import start_tab
        tab = self.tab
        far = self.sg.place_start(self.grid, (900.0, 0.0, 30.0), (1.0, 0.0, 0.0))
        tab._sources = {"Level 12 · Other · 890 units away": (self.b.key, far, 890.0)}
        tab.source.set("Level 12 · Other · 890 units away")
        with patch.object(start_tab.messagebox, "askyesno", return_value=False) as ask:
            tab.copy_from()
        ask.assert_called_once()
        self.assertIsNone(tab.copied_from)
        with patch.object(start_tab.messagebox, "askyesno", return_value=True):
            tab.copy_from()
        self.assertEqual((tab.copied_from, tab.grid.position), (self.b.key, (900.0, 0.0, 30.0)))
        self.assertIn("traffic waves stay where they are", tab.warning.cget("text"))
        tab.reset()
        self.assertEqual(tab.warning.cget("text"), "")

    def test_moving_the_whole_level_updates_waves_and_start_and_can_be_undone(self):
        from editor import start_tab
        from resources import relocate
        tab, window = self.tab, self.window
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        there = {"centre": (900.0, 0.0, 30.0), "paths": [2, 3], "used_by": [], "nearest": 790.0, "label": "J1"}
        tab._junctions = {"J0 · 2 roads · used": here, "J1 · 2 roads · free": there}
        tab.junction.set("J1 · 2 roads · free")
        moved_grid = self.sg.place_start(self.grid, (700.0, 0.0, 30.0), (1.0, 0.0, 0.0))
        old_schedule, new_schedule = Mock(name="old waves"), Mock(name="new waves")
        old_schedule.waves = new_schedule.waves = ()
        window.schedule = old_schedule
        mover = relocate.Mover(here["centre"], there["centre"], 0.0)
        rail = (((700.0, 0.0, 30.0), (900.0, 0.0, 30.0)), 0.0, 200.0)
        plan = relocate.Plan(new_schedule, moved_grid, {}, [], ["The car starts 200 units before it."], mover, rail)
        commit = Mock(return_value=True)
        with patch.object(window, "commit_schedule", commit), \
                patch.object(start_tab.rl, "relocate", return_value=plan) as moved, \
                patch.object(start_tab.LevelDialog, "ask", return_value=start_tab.LevelChoices()) as ask:
            tab.move_level()
            self.assertIs(moved.call_args.args[3], here)  # the level's own junction is the nearest one
            self.assertIn("from J0 to J1", ask.call_args.args[1])
            self.assertEqual(ask.call_args.args[2], {"vehicles": 0, "pickups": 4, "ramps": 1})
            self.assertIs(commit.call_args.args[0], new_schedule)
            self.assertEqual(tab.grid, moved_grid)
            self.assertEqual(tab.moved, start_tab.LevelMove("J1", (mover,), old_schedule, rail, place=there))
            self.assertIn("whole level was moved to J1, with its traffic", tab.warning.cget("text"))
            self.assertIsNone(tab.cameras)
            self.assertEqual(tab.camera_mode.get(), "Along the car's road (automatic)")
            tab.reset()
            self.assertIs(commit.call_args.args[0], old_schedule)  # the traffic is put back too
        self.assertEqual(tab.grid, self.grid)
        self.assertIsNone(tab.moved_to)

    def test_the_cameras_take_every_move_and_the_move_survives_switching_events(self):
        from editor import start_tab
        from resources import relocate
        from resources.traffic_waves import WaveSchedule
        tab, window = self.tab, self.window
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        there = {"centre": (900.0, 0.0, 30.0), "paths": [2, 3], "used_by": [], "nearest": 790.0, "label": "J1"}
        far = {"centre": (900.0, 0.0, 900.0), "paths": [4, 5], "used_by": [], "nearest": 870.0, "label": "J2"}
        tab._junctions = {"J0": here, "J1": there, "J2": far}
        before, middle, after = (WaveSchedule((), (), {name: 0}) for name in ("BEFORE", "MIDDLE", "AFTER"))
        window.schedule = before
        first = relocate.Mover(here["centre"], there["centre"], 0.0)
        second = relocate.Mover(there["centre"], far["centre"], math.pi / 2)
        rails = [(((700.0, 0.0, 30.0), (900.0, 0.0, 30.0)), 0.0, 200.0),
                 (((900.0, 0.0, 700.0), (900.0, 0.0, 900.0)), 0.0, 200.0)]
        plans = [relocate.Plan(middle, self.sg.place_start(self.grid, (800.0, 0.0, 30.0), (1.0, 0.0, 0.0)),
                               {}, [], [], first, rails[0]),
                 relocate.Plan(after, self.sg.place_start(self.grid, (900.0, 0.0, 800.0), (0.0, 0.0, 1.0)),
                               {}, [], [], second, rails[1])]

        def commit(schedule, *_args):
            window.schedule = schedule
            return True

        with patch.object(window, "commit_schedule", side_effect=commit), \
                patch.object(start_tab.rl, "relocate", side_effect=plans), \
                patch.object(start_tab.LevelDialog, "ask", return_value=start_tab.LevelChoices()):
            tab.junction.set("J1")
            tab.move_level()
            with patch.object(tab, "_own_place", return_value=there):
                tab.junction.set("J2")
                tab.move_level()
        # The waves from before the first move; the cameras follow the road of the last one.
        moved = start_tab.LevelMove("J2", (first, second), before, rails[1], place=far)
        self.assertEqual(tab.moved, moved)
        self.assertIs(tab._own_place(), far)    # the next move starts from where this one left the level
        key = window.event.key
        options = window._export_plan(window.event, window.get_draft(), window.initial)[2]
        self.assertEqual(options["camera_rail"], rails[1])
        self.assertNotIn("camera_moves", options)
        self.assertEqual(options["level"], window.numbers[key])
        tab.moved = start_tab.LevelMove("J2", (first, second), before)    # a move without a rail: the movers
        self.assertEqual(window._export_plan(window.event, window.get_draft(), window.initial)[2]["camera_moves"],
                         (first, second))
        tab.moved = moved
        # Another event and back: the move is part of the event's draft.
        for other in ((self.a.key, self.b.key)[key == self.a.key], key):
            window.event_list.selection_set(other)
            self.root.update()
            window.select()
            self.assertEqual(window.event.key, other)
        self.assertEqual(tab.moved, moved)
        self.assertIs(window.schedule, after)
        with patch.object(window, "commit_schedule", side_effect=commit):
            tab.reset()
        self.assertIs(window.schedule, before)     # Undo all still finds the waves from before the move
        self.assertIsNone(tab.moved)
        self.assertEqual(tab.grid, self.grid)

    def test_a_road_spot_is_picked_on_the_map_and_the_level_moves_there(self):
        from editor import start_tab
        from resources import relocate
        tab, window = self.tab, self.window
        roads = {"path_count": 1, "paths": [{"id": 0, "center": [[0.0, 0.0, 0.0], [20.0, 0.0, 12.0]],
                                             "control_centers": [[0.0, 0.0, 0.0], [20.0, 0.0, 12.0]],
                                             "control_distances": [0.0, math.hypot(20.0, 12.0)]}]}
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        window.roads = roads
        tab._junctions = {"J0 · 2 roads · used": here}
        tab.toggle_spot()
        self.assertTrue(tab.picking_spot)
        project, _ = tab._frame()
        with patch.object(tab, "_places", return_value=([here], [])):
            x, y = project((10.0, 0.0, 6.0))   # the middle of the only road
            tab.press(Mock(x=x, y=y))
        self.assertFalse(tab.picking_spot)
        spot = tab._junctions[tab.junction.get()]
        self.assertTrue(tab.junction.get().startswith("S1 · road spot on P0 · 1 roads · free"))
        self.assertEqual([round(v, 3) for v in spot["centre"]], [10.0, 0.0, 6.0])
        window.schedule = Mock(name="old waves", waves=())
        plan = relocate.Plan(Mock(name="new waves", waves=()), self.grid, {}, [], [], relocate.Mover(
            here["centre"], spot["centre"], 0.0), ((), 0.0, 0.0))
        with patch.object(window, "commit_schedule", return_value=True), \
                patch.object(tab, "_own_place", return_value=here), \
                patch.object(start_tab.rl, "relocate", return_value=plan) as moved, \
                patch.object(start_tab.LevelDialog, "ask", return_value=start_tab.LevelChoices()) as ask:
            tab.move_level()
        self.assertIs(moved.call_args.args[4], spot)
        self.assertIn("from J0 to S1?", ask.call_args.args[1])
        self.assertEqual((tab.moved.to, tab.moved.place, tab.moved.track), ("S1", spot, None))

    def test_moving_the_level_to_another_track_and_back(self):
        from editor import start_tab
        from resources import relocate, track_transfer as tt
        from resources.traffic_waves import WaveSchedule
        tab, window = self.tab, self.window
        window.targets, window.track_names = ["US_P1_V1", "EU_P2_V1"], {"US_P1_V1": "Kings Of The Road Westbound"}
        before, holder, after = (WaveSchedule((), (), {name: 0}) for name in ("BEFORE", "HOLDER", "AFTER"))
        window.schedule = before
        original = window.event
        tab._fill_tracks()
        labels = list(tab._targets)
        self.assertEqual(labels[1:], ["US_P1_V1 · Kings Of The Road Westbound (no levels, one player only)",
                                      "EU_P2_V1 (no levels, one player only)"])
        host = tt.Host(1, 0x1000, 0x4800, 0x1800)
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        there = {"centre": (5000.0, 0.0, 0.0), "paths": [20, 21], "used_by": [], "nearest": math.inf, "label": "J0"}
        mover = relocate.Mover(here["centre"], there["centre"], 0.0)
        rail = (((4800.0, 0.0, 0.0), (5000.0, 0.0, 0.0)), 0.0, 200.0)
        moved_grid = self.sg.place_start(self.grid, (4824.0, 0.0, 0.0), (1.0, 0.0, 0.0))
        plan = relocate.Plan(after, moved_grid, {}, [], ["The car starts 176 units before the new junction."],
                             mover, rail)

        def commit(schedule, *_args):
            window.schedule = schedule
            return True

        with patch.object(tt, "staged_track", return_value=(b"staged track", host)) as staged, \
                patch.object(start_tab, "read_waves", return_value=holder), \
                patch.object(tab, "_own_place", return_value=here), \
                patch.object(window, "commit_schedule", side_effect=commit), \
                patch.object(start_tab.rl, "relocate", return_value=plan) as moved, \
                patch.object(start_tab.LevelDialog, "ask", return_value=start_tab.LevelChoices()) as ask:
            tab.track_choice.set(labels[1])
            tab.track_chosen()
            self.assertEqual(tab.target_track, "US_P1_V1")
            tab._junctions = {"J0 · 2 roads · free": there}
            tab.junction.set("J0 · 2 roads · free")
            tab.move_level()
            self.assertEqual(moved.call_args.kwargs["new_schedule"], holder)
            self.assertEqual(staged.call_args.args[1:], (original, "US_P1_V1"))
            self.assertIn("NOT VALIDATED", ask.call_args.args[1])
            self.assertIn("Road Rage, Burning Lap, Eliminator", ask.call_args.args[1])
            self.assertIn(start_tab.ONE_PLAYER, ask.call_args.args[1])
            self.assertIs(moved.call_args.kwargs["two_players"], False)
        self.assertIn(start_tab.ONE_PLAYER, tab.warning.cget("text"))
        # The level is edited where it went: the host stage of the new track, with that track's roads.
        self.assertEqual((window.event.track, window.event.event_offset, window.event.bgd_stage_offset),
                         ("US_P1_V1", 0x4800, 0x1000))
        self.assertEqual(window.track_bytes, b"staged track")
        self.assertIs(window.schedule, after)
        self.assertEqual(tab.moved, start_tab.LevelMove("J0", (mover,), before, rail, "US_P1_V1", there))
        self.assertIsNone(tab.target_track)
        self.assertIn("NOT VALIDATED", tab.warning.cget("text"))
        self.assertIn("moved to US_P1_V1 · Kings Of The Road Westbound", window.heading.get())
        options = window._export_plan(original, window.get_draft(), window.initial)[2]
        self.assertEqual(options["transfer"], ("US_P1_V1", (mover,)))
        self.assertIs(options["waves"], after)
        self.assertEqual((options["start_grid"], options["expected_start_grid"]), (moved_grid, self.grid))
        self.assertEqual(options["camera_rail"], rail)
        self.assertNotIn("expected_waves", options)
        # Another event and back: still on the new track; another level cannot go to that track.
        key = window.event.key
        other = (self.a.key, self.b.key)[key == self.a.key]
        with patch.object(tt, "staged_track", return_value=(b"staged track", host)):
            for chosen in (other, key):
                window.event_list.selection_set(chosen)
                self.root.update()
                window.select()
                if chosen == other:
                    self.assertNotIn("US_P1_V1", tab._targets.values())
        self.assertEqual((window.event.track, tab.moved.track), ("US_P1_V1", "US_P1_V1"))
        self.assertIs(window.schedule, after)
        # Undo all brings the level back to its own track and its own waves.
        with patch.object(window, "commit_schedule", side_effect=commit):
            tab.reset()
        self.assertEqual(window.event, original)
        self.assertIs(window.schedule, before)
        self.assertIsNone(tab.moved)
        self.assertEqual(tab.grid, self.grid)

    def test_a_level_with_trams_goes_to_another_track(self):
        from editor import start_tab
        from resources import relocate, track_transfer as tt
        from resources.traffic_waves import TRAM_GROUP, TRAM_TYPE, TrafficWave, WaveLane, WaveSchedule, WaveVehicle
        tab, window = self.tab, self.window
        tram = WaveVehicle("TSPCCAR3", kind=TRAM_TYPE)
        window.schedule = WaveSchedule((TrafficWave(0.0, (WaveLane(0, 0, 0.0, 1, (tram,)),)),), (),
                                       {"TSPCCAR3": TRAM_GROUP})
        window.targets = ["US_P1_V1"]
        tab._fill_tracks()
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        there = {"centre": (5000.0, 0.0, 0.0), "paths": [20, 21], "used_by": [], "nearest": math.inf, "label": "J0"}
        plan = relocate.Plan(window.schedule, self.grid, {}, [], [], relocate.Mover(here["centre"], there["centre"], 0.0),
                             ((), 0.0, 0.0))
        with patch.object(tt, "staged_track", return_value=(b"staged track", tt.Host(1, 0x1000, 0x4800, 0x1800))), \
                patch.object(start_tab, "read_waves", return_value=window.schedule), \
                patch.object(tab, "_own_place", return_value=here), \
                patch.object(window, "commit_schedule", return_value=True), \
                patch.object(start_tab.rl, "relocate", return_value=plan) as moved, \
                patch.object(start_tab.LevelDialog, "ask", return_value=start_tab.LevelChoices()):
            tab.track_choice.set(list(tab._targets)[1])
            tab.track_chosen()
            tab._junctions = {"J0": there}
            tab.junction.set("J0")
            self.assertIsNone(tab._transfer_problem())
            tab.move_level()
        moved.assert_called_once()
        self.assertEqual(tab.moved.track, "US_P1_V1")

    def test_tracks_with_levels_are_offered_after_those_without(self):
        from types import SimpleNamespace
        tab, window = self.tab, self.window
        window.targets = ["EU_C2_V1", "US_P1_V1", "AS_C1_V1", "EU_P2_V1"]
        others = {f"k{n}": SimpleNamespace(track=track) for n, track in enumerate(("EU_C2_V1", "EU_C2_V1", "AS_C1_V1"))}
        with patch.object(window, "events", {**window.events, **others}):
            tab._fill_tracks()
        self.assertEqual(list(tab._targets)[1:], ["US_P1_V1 (no levels, one player only)",
                                                  "EU_P2_V1 (no levels, one player only)",
                                                  "EU_C2_V1 (2 levels)", "AS_C1_V1 (1 level)"])

    def test_the_junctions_of_another_tracks_levels_are_marked(self):
        from editor import start_tab
        from types import SimpleNamespace
        tab, window = self.tab, self.window
        other = SimpleNamespace(track="EU_C2_V1")
        with patch.object(window, "events", {**window.events, "k": other}), \
                patch.object(window, "roads_of", return_value={"paths": []}), \
                patch.object(start_tab, "bgd_path") as path, \
                patch.object(start_tab.jn, "find_junctions", return_value=["J0"]), \
                patch.object(start_tab.jn, "event_spots", return_value=["spot"]) as spots:
            path.return_value.read_bytes.return_value = b"EU_C2_V1 file"
            self.assertEqual(tab._places("EU_C2_V1"), (["J0"], ["spot"]))
            self.assertEqual(spots.call_args.args, (b"EU_C2_V1 file", [other]))
            self.assertEqual(tab._places("US_P1_V1"), (["J0"], []))      # a track without levels
            self.assertEqual(spots.call_count, 1)

    def test_the_junction_note_names_the_road_in_or_warns_about_the_barrier(self):
        from editor import start_tab
        tab = self.tab
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        there = {"centre": (900.0, 0.0, 30.0), "paths": [2, 3], "used_by": [], "nearest": 790.0, "label": "J1"}
        tab._junctions = {"J0 · 2 roads · used": here, "J1 · 2 roads · free": there}
        tab.junction.set("J1 · 2 roads · free")
        walls = object()
        with patch.object(self.window, "roads", {"paths": [{"id": 0, "center": [(0.0, 0.0, 0.0), (9.0, 0.0, 0.0)]}]},
                          create=True), patch.object(tab, "walls", return_value=walls), \
                patch.object(start_tab.rl, "entry_roads",
                             return_value=[(16, 600.0, False, True), (49, 400.0, True, True)]) as entries:
            tab.junction_chosen()
            self.assertIs(entries.call_args.args[3], there)
            self.assertIs(entries.call_args.kwargs["walls"], walls)
            self.assertEqual(tab.move_note.get(), "The car will drive in on road P49. 1 other road cannot be used: "
                                                  f"from there {start_tab.rl.AGAINST}.")
            self.assertIn("race route runs the other way", start_tab.rl.AGAINST)
            entries.return_value = [(16, 600.0, False, True), (49, 400.0, True, True), (50, 500.0, True, False)]
            tab.junction_chosen()
            self.assertTrue(tab.move_note.get().endswith(" 1 other road cannot be used: a wall of the game on the "
                                                         "way or right ahead of the start."))
            entries.return_value = [(16, 600.0, False, True), (50, 500.0, True, False)]
            tab.junction_chosen()
            self.assertTrue(tab.move_note.get().startswith("⚠ Every road into this place"))
            entries.return_value = [(16, 600.0, False, True)]
            tab.junction_chosen()
            self.assertTrue(tab.move_note.get().startswith("⚠ No road into this place"))
            tab.junction.set("J0 · 2 roads · used")
            tab.junction_chosen()
            self.assertEqual(tab.move_note.get(), "The level is at this junction now.")

    # --- what stays in the level and how its cameras go ------------------------------

    def camera_files(self):
        """The game's two camera files, with a path of five keyframes for each camera of the open level."""
        from editor.catalog import encode_identifier
        from editor.test_camera_paths import camera_file
        from resources import camera_paths as cam
        key, number = encode_identifier(self.window.event.key), self.window.numbers[self.window.event.key]
        (self.game / "DATA").mkdir()
        line = tuple((10.0 * k, 5.0, 0.0) for k in range(5))
        (self.game / cam.INTRO).write_bytes(camera_file(((key, line, 0.0),)))
        (self.game / cam.AFTER).write_bytes(camera_file(((cam.after_key(number), line, 20.0),)))
        return cam

    def test_the_map_is_no_mirror_image_of_the_road(self):
        tab = self.tab
        project, scale = tab._frame()
        cx, cz, _span = tab.view
        for forward in ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (-0.6, 0.0, 0.8)):
            self.assertTrue(on_the_right(project, forward, at=(cx + 5.0, 0.0, cz - 8.0)))
        x, z = tab.map_point(*project((cx + 12.0, 3.0, cz - 7.0)))        # and back
        self.assertAlmostEqual(x, cx + 12.0)
        self.assertAlmostEqual(z, cz - 7.0)
        held = project((cx, 0.0, cz))
        self.click(*held, to=(held[0] + 30, held[1] + 12))                # a drag holds the map
        self.assertAlmostEqual(tab._frame()[0]((cx, 0.0, cz))[0], held[0] + 30)
        self.assertAlmostEqual(tab._frame()[0]((cx, 0.0, cz))[1], held[1] + 12)
        self.assertEqual(tab._frame()[1], scale)
        # A ramp is a triangle that points where it is driven up: X is to the left of the screen.
        ramp = replace(tab.grid.ramps[0], at=(1.0, 0.0, 0.0), right=(0.0, 0.0, -1.0), up=(0.0, 1.0, 0.0))
        tab.grid = replace(tab.grid, ramps=(ramp, *tab.grid.ramps[1:]))
        tab.draw()
        tip, (x, _y) = tab.canvas.coords(tab.canvas.find_withtag("ramp:0")[0])[:2], tab._frame()[0](ramp.position)
        self.assertLess(tip[0], x - 5)

    def click(self, x, y, to=None):
        self.tab.press(Mock(x=x, y=y))
        if to is not None:
            self.tab.motion(Mock(x=to[0], y=to[1]))
        self.tab.release(Mock(x=(to or (x, y))[0], y=(to or (x, y))[1]))

    def busy_schedule(self):
        """Two waves with three lanes and six vehicles."""
        from editor import test_traffic_waves as synthetic
        from resources.traffic_waves import read_waves
        return read_waves(synthetic.make_bgd(), synthetic.EVENT)

    def commit(self, schedule, keep=None, message=""):
        self.window.schedule = schedule
        self.window.status.set(message)
        return True

    def move(self, choices, rail=True, rails=None):
        """Move the open level to J1 with ``choices`` as the answer to the dialog; returns the plan. ``rails``:
        the car's road at both places (relocate.Mover), for the level's own camera paths."""
        from editor import start_tab
        from resources import relocate
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        there = {"centre": (900.0, 0.0, 30.0), "paths": [2, 3], "used_by": [], "nearest": 790.0, "label": "J1"}
        self.tab._junctions = {"J0": here, "J1": there}
        self.tab.junction.set("J1")
        points = tuple((700.0 + 5.0 * k, 0.0, 30.0) for k in range(61))
        plan = relocate.Plan(self.busy_schedule(), self.sg.place_start(self.grid, (720.0, 0.0, 30.0), (1.0, 0.0, 0.0)),
                             {}, [], [], relocate.Mover(here["centre"], there["centre"], 0.0, rails),
                             (points, 20.0, 200.0) if rail else None)
        with patch.object(self.window, "commit_schedule", side_effect=self.commit), \
                patch.object(start_tab.rl, "relocate", return_value=plan), \
                patch.object(start_tab.LevelDialog, "ask", return_value=choices) as ask:
            self.tab.move_level()
        self.assertEqual(ask.call_args.args[2], {"vehicles": 6, "pickups": 4, "ramps": 1})
        self.assertEqual(ask.call_args.kwargs, {"fitted": rails is not None})
        return plan

    def test_the_move_dialog_asks_what_to_remove_and_how_the_cameras_go(self):
        from editor import start_tab
        counts = {"vehicles": 12, "pickups": 8, "ramps": 0}
        dialog = start_tab.LevelDialog(self.window, "Move the level?", counts)
        dialog.withdraw()
        dialog.accept()                                       # nothing ticked: everything goes with it
        self.assertEqual(dialog.choices, start_tab.LevelChoices(False, False, False, start_tab.ROAD))
        dialog = start_tab.LevelDialog(self.window, "Move the level?", counts)
        dialog.withdraw()
        dialog.remove["vehicles"].set(True)
        dialog.cameras.set(start_tab.DRAWN)
        dialog.accept()
        self.assertEqual(dialog.choices, start_tab.LevelChoices(True, False, False, start_tab.DRAWN))
        dialog = start_tab.LevelDialog(self.window, "Clear the level?", counts, cameras=False)
        dialog.withdraw()
        self.assertEqual(str(dialog.accept_button.cget("state")), "disabled")     # nothing to remove yet
        dialog.remove["pickups"].set(True)
        dialog.changed()
        self.assertEqual(str(dialog.accept_button.cget("state")), "normal")
        dialog.destroy()
        self.assertIsNone(dialog.choices)                     # closed without an answer
        with patch.object(start_tab.LevelDialog, "wait_window", autospec=True,
                          side_effect=lambda dialog: dialog.accept()), patch.object(start_tab.LevelDialog, "grab_set"):
            self.assertEqual(start_tab.LevelDialog.ask(self.window, "Move?", counts), start_tab.LevelChoices())

    def test_the_move_dialog_says_whether_the_level_s_own_cameras_fit_the_new_road(self):
        from editor import start_tab
        for fitted, said, unsaid in ((True, "fitted to the road there", "go through buildings"),
                                     (False, "go through buildings", "fitted to the road there")):
            dialog = start_tab.LevelDialog(self.window, "Move?", {"vehicles": 1, "pickups": 1, "ramps": 1}, fitted=fitted)
            dialog.withdraw()
            waiting, labels = [dialog], []
            while waiting:
                widget = waiting.pop()
                waiting += widget.winfo_children()
                if widget.winfo_class() == "TRadiobutton" and str(widget.cget("value")) == start_tab.OWN:
                    labels.append(widget.cget("text"))
            dialog.destroy()
            self.assertEqual(len(labels), 1)
            self.assertIn(said, labels[0])
            self.assertNotIn(unsaid, labels[0])

    def test_a_cancelled_move_changes_nothing(self):
        before = self.window.get_draft()
        self.window.schedule = schedule = self.busy_schedule()
        self.move(None)
        self.assertIs(self.window.schedule, schedule)
        self.assertEqual(self.tab.draft(), before[6:11])

    def test_a_moved_level_can_leave_its_vehicles_pickups_and_ramps_behind(self):
        from editor import start_tab
        tab, window = self.tab, self.window
        window.schedule = before = self.busy_schedule()
        plan = self.move(start_tab.LevelChoices(vehicles=True, pickups=True, ramps=True))
        self.assertEqual([(w.start, w.lanes) for w in window.schedule.waves], [(0.0, ()), (9.0, ())])
        self.assertEqual((tab.grid.position, tab.grid.pickups, tab.grid.ramps), (plan.grid.position, (), ()))
        self.assertIn("without its vehicles, pickups and ramps. Give it traffic", window.status.get())
        self.assertEqual(tab.moved.waves_before, before)
        with patch.object(window, "commit_schedule", side_effect=self.commit):
            tab.reset()                                       # Undo all: everything is back
        self.assertIs(window.schedule, before)
        self.assertEqual(tab.grid, self.grid)
        window.schedule = self.busy_schedule()
        self.move(start_tab.LevelChoices(pickups=True))       # only some of it
        self.assertEqual(window.schedule, self.busy_schedule())
        self.assertEqual((len(tab.grid.pickups), len(tab.grid.ramps)), (0, 1))

    def test_a_level_can_be_cleared_where_it_is(self):
        from editor import start_tab
        tab, window = self.tab, self.window
        window.schedule = before = self.busy_schedule()
        with patch.object(window, "commit_schedule", side_effect=self.commit) as commit, \
                patch.object(start_tab.LevelDialog, "ask", return_value=None) as ask:
            tab.clear_level()                                 # cancelled
            self.assertEqual(ask.call_args.args[2], {"vehicles": 6, "pickups": 4, "ramps": 1})
            commit.assert_not_called()
            ask.return_value = start_tab.LevelChoices(vehicles=True, pickups=True)
            tab.clear_level()
            self.assertEqual([w.lanes for w in window.schedule.waves], [(), ()])
            self.assertEqual((tab.grid.pickups, len(tab.grid.ramps)), ((), 1))
            self.assertIn("Removed: vehicles and pickups.", window.status.get())
            # The draft keeps it when another event is opened, and Undo all brings everything back.
            key = window.event.key
            for other in ((self.a.key, self.b.key)[key == self.a.key], key):
                window.event_list.selection_set(other)
                self.root.update()
                window.select()
            self.assertIs(tab.cleared, before)
            tab.reset()
            self.assertIs(window.schedule, before)
            self.assertEqual((tab.grid, tab.cleared), (self.grid, None))
            # Cleared, then moved: Undo all still goes back to the traffic it had.
            tab.clear_level()
        window.schedule = self.busy_schedule()
        self.move(start_tab.LevelChoices())
        self.assertIs(tab.moved.waves_before, before)
        self.assertIsNone(tab.cleared)

    def test_a_cleared_level_is_still_moved_from_its_own_place(self):
        tab = self.tab
        near = {"centre": (110.0, 3.8, 30.0), "paths": [0], "used_by": [], "nearest": 0.0, "label": "J0"}
        at_start = {"centre": (12.0, 2.0, 30.0), "paths": [1], "used_by": [], "nearest": 0.0, "label": "J1"}
        tab._junctions = {"J0": near, "J1": at_start}
        self.assertIs(tab._own_place(), near)              # nearest its pickups
        tab._set(replace(tab.grid, pickups=()))
        self.assertIs(tab._own_place(), near)              # (of the original ones, now that it has none)

    def test_a_level_between_junctions_is_moved_from_its_crash_area(self):
        tab = self.tab
        line = [(x, 3.8, 30.0) for x in range(-200, 401, 20)]
        self.window.roads = {"paths": [{"id": 0, "center": line, "control_centers": line,
                                        "control_distances": [20.0 * k for k in range(len(line))]}]}
        tab._junctions = {}                                # a highway: no junction near the crash
        place = tab._own_place()
        self.assertTrue(place["spot"])
        self.assertEqual(place["label"], "its crash area on road P0")
        self.assertIs(tab._own_place(), place)             # worked out once

    def test_the_level_s_own_paths_follow_the_new_road(self):
        from editor import start_tab
        tab, window = self.tab, self.window
        self.camera_files()
        window.schedule = self.busy_schedule()
        straight = lambda x, z: (tuple((x + 5.0 * k, 0.0, z) for k in range(80)), 100.0, 300.0,  # noqa: E731
                                 (None,) * 80, ((-6.0, 6.0),) * 80)
        plan = self.move(start_tab.LevelChoices(cameras=start_tab.OWN), rails=(straight(-100.0, 0.0), straight(700.0, 30.0)))
        self.assertIn("fitted to the road here", tab.camera_note.get())
        self.assertNotIn("\u26a0", tab.camera_note.get())
        # The road at the new place lies 30 units to the side and the car starts 800 units further on.
        for found, want in zip(tab._camera_lines["intro"], ((800.0, 5.0, 30.0), (810.0, 5.0, 30.0))):
            for value, wanted in zip(found, want):
                self.assertAlmostEqual(value, wanted, places=3)
        options = window._export_plan(window.event, window.get_draft(), window.initial)[2]
        self.assertEqual(options["camera_moves"], (plan.mover,))

    def test_drawn_points_far_from_the_roads_or_high_over_them_get_a_warning(self):
        from editor import start_tab
        tab, window = self.tab, self.window
        cam = self.camera_files()
        window.roads = {"paths": [{"id": 0, "center": [(0.0, 2.0, 0.0), (400.0, 2.0, 0.0)]}]}

        def note(*points):
            tab.cameras = start_tab.Cameras(start_tab.DRAWN, tuple(cam.CameraPoint(point, "crash") for point in points))
            tab.refresh_cameras()
            return tab.camera_note.get()

        self.assertNotIn("edge of its map", note((0.0, 10.0, 0.0), (100.0, 24.0, 40.0)))   # 22 over it, 40 beside it
        self.assertIn("Intro camera: points 1, 3 are far from the roads or high over them",
                      note((0.0, 10.0, 41.0), (100.0, 10.0, 0.0), (200.0, 24.5, 0.0)))
        self.assertIn("Intro camera: point 2 is far from the roads", note((0.0, 10.0, 0.0), (600.0, 10.0, 0.0)))

    def test_the_cameras_can_keep_the_level_s_own_paths(self):
        from editor import start_tab
        tab, window = self.tab, self.window
        self.camera_files()
        window.schedule = self.busy_schedule()
        self.assertEqual(tab.camera_mode.get(), "The level's own paths")
        plan = self.move(start_tab.LevelChoices(cameras=start_tab.OWN))
        self.assertEqual(tab.cameras, start_tab.Cameras(start_tab.OWN))
        self.assertIn("can go through buildings", tab.camera_note.get())
        export = lambda: window._export_plan(window.event, window.get_draft(), window.initial)[2]
        self.assertEqual(export()["camera_moves"], (plan.mover,))
        self.assertNotIn("camera_rail", export())
        shift = plan.mover.point((0.0, 5.0, 0.0))
        for found, want in zip(tab._camera_lines["intro"][0], shift):  # the map shows them where they go
            self.assertAlmostEqual(found, want, places=4)
        # And back to the automatic way from the list.
        tab.camera_mode.set("Along the car's road (automatic)")
        tab.camera_mode_chosen()
        self.assertIsNone(tab.cameras)
        self.assertEqual(export()["camera_rail"], plan.rail)
        self.assertNotIn("camera_moves", export())

    def test_a_camera_path_is_drawn_on_the_map(self):
        from editor import start_tab
        tab, window = self.tab, self.window
        cam = self.camera_files()
        window.schedule = self.busy_schedule()
        self.move(start_tab.LevelChoices(cameras=start_tab.DRAWN))
        self.assertEqual(tab.drawing, "intro")                # after the move the map waits for the first point
        self.assertEqual(tab.tools.select(), str(tab.camera_page))
        self.assertIn("go along the car's road until you draw a path", tab.camera_note.get())
        self.assertNotIn("camera_points", window._export_plan(window.event, window.get_draft(), window.initial)[2])
        project, scale = tab._frame()
        places = ((750.0, 40.0), (800.0, 10.0), (880.0, 30.0))
        with patch.object(tab, "ground", return_value=2.0):
            for x, z in places:
                self.click(*project((x, 0.0, z)))
            self.click(*project((880.0, 0.0, 30.0)))           # a double click adds nothing
            view = tab.view
            self.click(200, 100, to=(230, 120))                # a drag moves the map instead
            self.assertNotEqual(tab.view, view)
            points = tab.camera_points("intro")
            self.assertEqual([(round(p.position[0], 3), p.position[1], round(p.position[2], 3)) for p in points],
                             [(x, 10.0, z) for x, z in places])            # 8 units over the road
            self.assertEqual({p.look for p in points}, {"crash"})
            self.assertEqual(tab.tree.item("intro:2", "values")[:2], ("Intro camera 3", "at the crash"))
            self.assertEqual(tab.selected, ("intro", 2))
            for x in (900.0, 940.0):                           # the level's path has five keyframes
                self.click(*tab._frame()[0]((x, 0.0, 30.0)))
            self.click(*tab._frame()[0]((990.0, 0.0, 30.0)))
            self.assertEqual(len(tab.camera_points("intro")), 5)
            self.assertIn("takes 5 points at most", window.status.get())
            tab.undo_camera_point()                            # right-click: one back
            self.assertEqual(len(tab.camera_points("intro")), 4)
            # One point higher, looking at the car; then all of them.
            self.pick("intro:1")
            self.assertEqual(tab.camera_height.get(), "8.0")
            tab.camera_height.delete(0, "end")
            tab.camera_height.insert(0, "25,5")
            tab.camera_look.set("looks at the car")
            tab.apply_camera_point()
            points = tab.camera_points("intro")
            self.assertEqual([(p.position[1], p.look) for p in points],
                             [(10.0, "crash"), (27.5, "car"), (10.0, "crash"), (10.0, "crash")])
            tab.apply_camera_point(every=True)
            self.assertEqual({(p.position[1], p.look) for p in tab.camera_points("intro")}, {(27.5, "car")})
            tab.camera_height.delete(0, "end")
            tab.apply_camera_point()
            self.assertIn("Type the camera's height", window.status.get())
            # Place on map moves the selected point, anywhere on the map.
            tab.toggle_placing()
            self.assertIsNone(tab.drawing)
            tab.press(Mock(x=40, y=50))
            self.assertFalse(tab.placing)
            x, z = tab.map_point(40, 50)
            self.assertEqual(tab.camera_points("intro")[1].position, (x, 27.5, z))
            tab.remove()
        drawn = tab.camera_points("intro")
        self.assertEqual(len(drawn), 3)
        self.assertIn("Intro camera: 3 of up to 5 points", tab.camera_note.get())
        self.assertIn("The score camera goes along the car's road", tab.camera_note.get())
        options = window._export_plan(window.event, window.get_draft(), window.initial)[2]
        self.assertEqual(options["camera_points"], cam.DrawnCameras(drawn, (), start_tab.crash_centre(tab.grid, tab.moved),
                                                                    tab.grid.position))
        self.assertEqual((options["camera_rail"], options["level"]), (tab.moved.rail, window.numbers[window.event.key]))
        # The map shows the path as the export writes it.
        data, key = tab._camera_file("intro")
        made = cam.draw_path(data, key, drawn, True, options["camera_points"].crash, options["camera_points"].car)
        self.assertEqual(tab._camera_lines["intro"], cam.points(made, key))
        # Another way and back: the drawn points are kept. Another event and back too. Undo all drops them.
        for mode in ("Along the car's road (automatic)", "Drawn on the map (by you)"):
            tab.camera_mode.set(mode)
            tab.camera_mode_chosen()
            self.assertEqual(tab.camera_points("intro"), drawn if mode.startswith("Drawn") else ())
        key = window.event.key
        for other in ((self.a.key, self.b.key)[key == self.a.key], key):
            window.event_list.selection_set(other)
            self.root.update()
            window.select()
        self.assertEqual(tab.camera_points("intro"), drawn)
        with patch.object(window, "commit_schedule", side_effect=self.commit):
            tab.reset()
        self.assertIsNone(tab.cameras)

    def test_a_level_that_stays_can_have_drawn_cameras(self):
        from editor import start_tab
        tab, window = self.tab, self.window
        self.camera_files()
        tab.camera_mode.set("Drawn on the map (by you)")
        tab.camera_mode_chosen()
        self.assertIsNone(window._export_plan(window.event, window.get_draft(), window.initial))   # nothing drawn yet
        with patch.object(tab, "ground", return_value=0.0):
            tab.toggle_drawing("score")
            self.assertEqual(tab.draw_buttons["score"].cget("text"), "Stop drawing")
            for x, y in ((60, 60), (300, 200)):
                self.click(x, y)
            tab.toggle_drawing("score")
        self.assertIsNone(tab.drawing)
        self.assertEqual(tab.draw_buttons["score"].cget("text"), "Draw score")
        self.assertIn("The intro camera goes the level's own way", tab.camera_note.get())
        orders, goals, options = window._export_plan(window.event, window.get_draft(), window.initial)
        self.assertEqual((options["camera_points"].intro, len(options["camera_points"].score)), ((), 2))
        self.assertEqual({p.position[1] for p in options["camera_points"].score}, {7.0})
        self.assertEqual(options["camera_points"].crash, start_tab.crash_centre(self.grid))
        for absent in ("camera_rail", "camera_moves", "start_grid", "waves"):
            self.assertNotIn(absent, options)

    def test_without_the_camera_files_nothing_is_drawn(self):
        self.tab.toggle_drawing("intro")                      # this game folder has no DATA folder
        self.assertIsNone(self.tab.drawing)
        self.assertIn("camera file cannot be read", self.window.status.get())

    def test_a_camera_point_stands_over_the_road_of_its_level(self):
        tab, window = self.tab, self.window
        window.roads = {"paths": [{"id": 0, "center": [(0.0, 2.0, 0.0), (200.0, 2.0, 0.0)]},      # the street
                                  {"id": 1, "center": [(100.0, 30.0, -90.0), (100.0, 30.0, 90.0)]},  # a bridge over it
                                  {"id": 2, "center": [(0.0, 60.0, 400.0), (200.0, 80.0, 400.0)]}]}
        self.assertEqual(tab.ground((100.0, 0.0, 1.0)), 2.0)          # the start is at height 2
        self.assertEqual(tab.ground((100.0, 0.0, 60.0)), 30.0)        # only the bridge is near
        self.assertEqual(tab.ground((150.0, 0.0, 380.0)), 75.0)       # between two points of a road
        window.roads = {"paths": []}
        self.assertEqual(tab.ground((0.0, 0.0, 0.0)), self.grid.position[1])

    def test_a_click_on_a_ring_chooses_the_place(self):
        tab = self.tab
        here = {"centre": (110.0, 3.8, 30.0), "paths": [0, 1], "used_by": ["x"], "nearest": 0.0, "label": "J0"}
        there = {"centre": (60.0, 0.0, 90.0), "paths": [2, 3], "used_by": [], "nearest": 790.0, "label": "J1"}
        tab._junctions = {"J0 · used": here, "J1 · free": there}
        tab.junction.set("J0 · used")
        x, y = tab._frame()[0](there["centre"])
        self.click(x + 30, y + 30)                            # not on it
        self.click(x, y, to=(x + 40, y))                      # a drag that begins on it
        self.assertEqual(tab.junction.get(), "J0 · used")
        x, y = tab._frame()[0](there["centre"])
        view = tab.view
        with patch.object(tab, "entry_note", return_value="The car will drive in on road P3."):
            self.click(x + 4, y - 4)
        self.assertEqual(tab.junction.get(), "J1 · free")
        self.assertEqual(tab.move_note.get(), "The car will drive in on road P3.")
        self.assertEqual(tab.view, view)                      # the map stays where it is
        self.assertEqual(tab.tools.select(), str(tab.move_page))
        self.assertIn("J1 chosen", self.window.status.get())

    def test_a_place_chosen_in_the_list_comes_into_view(self):
        tab = self.tab
        places = {"J0 · used": (110.0, 3.8, 30.0), "J1 · free": (60.0, 0.0, 90.0), "J2 · free": (3000.0, 0.0, 30.0)}
        tab._junctions = {label: {"centre": centre, "paths": [0, 1], "used_by": [], "nearest": 0.0, "label": label[:2]}
                          for label, centre in places.items()}
        tab._frame()
        view = tab.view
        for label, stays in (("J1 · free", True), ("J2 · free", False)):
            tab.junction.set(label)
            with patch.object(tab, "entry_note", return_value=""):
                tab.junction_chosen()
            self.assertEqual(tab.view == view, stays)
            self.assertTrue(tab._in_view(places[label]))
            self.assertTrue(tab._in_view(tab.grid.position))  # with the level

    def test_the_draft_is_exported_and_kept_when_switching_events(self):
        tab, window = self.tab, self.window
        self.pick("pickup:0")
        tab.remove()
        plan = window._export_plan(window.event, window.get_draft(), window.initial)
        options = plan[2]
        self.assertEqual(len(options["start_grid"].pickups), 3)
        self.assertEqual(options["expected_start_grid"], self.grid)
        self.assertNotIn("start_grid_from", options)
        window.event_list.selection_set(self.b.key)
        self.root.update()
        window.select()
        self.assertEqual(len(tab.grid.pickups), 4)  # the other event has its own grid
        window.event_list.selection_set(self.a.key)
        self.root.update()
        window.select()
        self.assertEqual(len(tab.grid.pickups), 3)
        tab.reset()
        self.assertIsNone(window._export_plan(window.event, window.get_draft(), window.initial))


class NativeWaveTabTests(NativeEventGuiTests):
    """The Traffic waves tab edits a draft schedule and exports it with the other fields."""

    def setUp(self):
        from editor import test_traffic_waves as synthetic
        from resources import traffic_waves as tw
        self.tw = tw
        self.bgd = synthetic.make_bgd()
        self.base = tw.read_waves(self.bgd, synthetic.EVENT)
        self.offset = synthetic.EVENT
        real_write = tw.write_waves
        patch.object(ui, "read_waves", return_value=self.base).start()
        patch.object(ui, "write_waves", side_effect=lambda _d, _o, s: real_write(self.bgd, self.offset, s)).start()
        self.addCleanup(patch.stopall)
        super().setUp()

    def pick(self, iid):
        self.window.wave_tree.selection_set(iid)
        self.root.update()
        self.window.wave_selected()

    def test_wave_edits_validate_and_export_with_the_draft(self):
        window = self.window
        self.assertEqual(window.wave_tree.item("w1", "text"), "Wave 2")
        self.pick("w1")
        window.wave_start.delete(0, "end")
        window.wave_start.insert(0, "0")
        window.apply_wave()
        self.assertIn("increase", window.status.get())       # rejected, draft unchanged
        self.assertEqual(window.schedule, self.base)
        window.wave_start.delete(0, "end")
        window.wave_start.insert(0, "4")
        window.apply_wave()
        self.assertEqual(window.schedule.waves[1].start, 4.0)
        self.pick("w0/l0/v0")
        window.duplicate_vehicle()
        lane = window.schedule.waves[0].lanes[0]
        self.assertEqual((lane.initial, len(lane.vehicles)), (3, 4))
        self.assertEqual(lane.vehicles[1].distance, 135.0)
        self.pick("w0/l0/v2")  # a placed van becomes a timed vehicle
        window.vehicle_role.set("released")
        window.vehicle_value.delete(0, "end")
        window.vehicle_value.insert(0, "0.25")
        window.apply_vehicle()
        lane = window.schedule.waves[0].lanes[0]
        self.assertEqual(lane.initial, 2)
        self.assertEqual([(v.model, round(v.time, 2)) for v in lane.vehicles[lane.initial:]],
                         [("HEVYCAR33", 0.25), ("HEVYCAR22", 0.5)])
        window.add_wave()
        self.assertEqual(len(window.schedule.waves), 3)
        self.pick("w2")
        window.add_lane()
        self.assertEqual(len(window.schedule.waves[2].lanes), 1)
        prepared = self.replace(ui, "prepare_changes", return_value={"x": (b"a", b"b")})
        self.replace(ui, "export_resources", return_value=self.game / "result")
        self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        window.export(False)
        self.finish_job()
        kwargs = prepared.call_args.kwargs
        self.assertEqual(kwargs["waves"], window.schedule)
        self.assertEqual(kwargs["expected_waves"], self.base.waves)
        self.assertTrue(window.close())
        self.confirm.assert_not_called()

    def lane_map(self):
        """Nine roads side by side along x, 40 apart, on a map where a unit is a pixel; returns a click."""
        def road(z):
            line = [(0.0, 0.0, z), (150.0, 0.0, z), (300.0, 0.0, z)]
            return {"center": line, "control_centers": line, "control_distances": [0.0, 150.0, 300.0]}
        window = self.window
        window.roads = {"path_count": 9, "paths": [{"id": k, **road(40.0 * k)} for k in range(9)]}
        self.replace(window, "_map_frame", return_value=(lambda p: (p[0], p[2]), 1.0))
        window.map_view = (1.0, 2.0, 3.0)

        def click(x, y, to=None):
            window.map_press(Mock(x=x, y=y))
            if to is not None:
                window.map_motion(Mock(x=to[0], y=to[1]))
            window.map_release(Mock(x=(to or (x, y))[0], y=(to or (x, y))[1]))
            self.root.update()
            return window.wave_tree.selection()
        return click

    def test_a_click_on_the_map_selects_a_vehicle_or_its_lane(self):
        window = self.window
        self.pick("w0")
        click = self.lane_map()
        self.assertEqual(click(152, 121), ("w0/l0/v0",))      # on road P3 (z 120): a car at 150, a truck at 135
        self.assertEqual(window.vehicle_value.get(), "150.000")
        self.assertIn("COMPCAR14 on road P3 selected", window.status.get())
        self.assertEqual(click(134, 118), ("w0/l0/v1",))
        self.assertEqual(click(71, 281), ("w0/l1/v0",))       # road P7
        self.assertEqual(click(161, 122), ("w0/l0",))         # the road, next to its vehicles
        self.assertIn("Lane P3 of wave 1 selected", window.status.get())
        self.assertEqual(window.map_view, (1.0, 2.0, 3.0))    # the map stays where it is
        self.assertEqual(click(250, 140), ("w0/l0",))         # between two roads: nothing new
        self.assertIn("Nothing there", window.status.get())
        self.assertEqual(click(71, 281, to=(90, 290)), ("w0/l0",))   # a drag moves the map
        self.assertNotEqual(window.map_view, (1.0, 2.0, 3.0))
        self.pick("w1")                                       # in wave 2, road P4 has the traffic
        self.assertEqual(click(121, 160), ("w1/l0/v0",))

    def test_a_click_on_a_free_road_chooses_it_for_a_new_lane(self):
        window = self.window
        self.pick("w0/l0/v0")
        click = self.lane_map()
        self.assertEqual(click(220, 161), ("w0",))            # road P4: no traffic there in wave 1
        self.assertTrue(window.new_lane.get().startswith("P4 · used in wave 2"), window.new_lane.get())
        self.assertIn("Road P4 chosen", window.status.get())
        self.assertEqual(window._spot_on(4), 220.0)
        self.assertIsNone(window._spot_on(3))
        window.add_lane()
        lanes = window.schedule.waves[0].lanes
        self.assertEqual([window.schedule.lane_path(lane) for lane in lanes], [3, 7, 4])
        self.assertEqual([v.distance for v in lanes[2].vehicles], [220.0])       # where the map was clicked
        self.assertEqual(lanes[2].entry, self.base.waves[1].lanes[0].entry)      # (the road's entry in wave 2)
        self.assertIn("where you clicked", window.status.get())
        self.assertIsNone(window.new_lane_spot)
        self.assertEqual(click(220, 1), ("w0",))              # road P0: in none of the event's sources
        self.assertIn("none of this event's traffic sources covers it", window.status.get())
        self.assertFalse(window.new_lane.get().startswith("P0"))

    def test_pick_on_map_takes_a_click_anywhere_along_a_road(self):
        window = self.window
        self.pick("w0")
        click = self.lane_map()
        window.toggle_pick_lane()
        self.assertIn("Click a blue road", window.map_hint.get())
        click(80, 120)                                        # road P3 has traffic in this wave: not offered
        self.assertTrue(window.picking_lane)
        self.assertIn("No free road lane there", window.status.get())
        click(80, 164)                                        # 70 units from the nearest point of road P4
        self.assertFalse(window.picking_lane)
        self.assertTrue(window.new_lane.get().startswith("P4"))
        self.assertEqual(window.map_hint.get(), ui.MAP_HINTS[0])
        self.assertEqual(window._spot_on(4), 80.0)
        window._lane_choice_changed()                         # a choice in the list is of the road only
        window.add_lane()
        lane = window.schedule.waves[0].lanes[2]
        self.assertEqual([v.distance for v in lane.vehicles], [lane.entry + 50.0])

    def test_a_clicked_spot_keeps_the_entry_of_a_new_lane_behind_its_car(self):
        from resources.traffic_waves import TrafficSource
        window = self.window
        window.schedule = replace(self.base, sources=(*self.base.sources, TrafficSource((5,), (0,))))
        self.pick("w0")
        self.lane_map()
        for at, entry in ((290.0, 40.0), (100.0, 0.0)):
            window.new_lane.set(next(label for label in window.lane_choices if label.startswith("P5 ")))
            window.new_lane_spot = (window.roads["paths"][5], at)
            with patch.object(window, "commit_schedule") as commit:
                window.add_lane()
            lane = commit.call_args.args[0].waves[0].lanes[-1]
            self.assertEqual((lane.entry, lane.vehicles[0].distance), (entry, at))

    def test_a_new_lane_takes_a_source_that_makes_the_road_drive(self):
        from resources.traffic_waves import LaneSpeed, TrafficSource
        window = self.window
        first = self.base.waves[0]
        sources = (*self.base.sources, TrafficSource((5,), (0,)), TrafficSource((5, 6), (0, 4)))
        window.schedule = replace(self.base, sources=sources, waves=(
            replace(first, speeds=(*first.speeds, LaneSpeed(3, 0, 60.0))), *self.base.waves[1:]))
        options = window._lane_options(0)
        self.assertEqual([pair for label, pair in options.items() if label.startswith("P5 ")], [(3, 0)])
        self.assertEqual([pair for label, pair in options.items() if label.startswith("P6 ")], [(3, 1)])
        self.pick("w0")
        for road, stands in (("P5 ", False), ("P6 ", True)):      # no source gives P6 a speed
            with patch.object(window, "commit_schedule") as commit:
                window.new_lane.set(next(label for label in options if label.startswith(road)))
                window.add_lane()
            self.assertEqual("its cars stand still" in commit.call_args.args[2], stands)

    def test_space_meter_shows_the_room_left_and_explains_a_full_level(self):
        window = self.window
        window.show_waves()
        room = window.space_status()
        self.assertEqual((room["used"], room["free"]), (240, self.base.free_bytes))
        self.assertIn("Traffic space: 240 of 3,420 bytes used", window.space_note.get())
        self.assertIn(f"Room for about {self.base.free_bytes // 32} more vehicles", window.space_note.get())
        # A lane far longer than the free space: the writer refuses and the reason is explained.
        lane = self.base.waves[0].lanes[0]
        crowd = replace(lane, vehicles=lane.vehicles + tuple(
            replace(lane.vehicles[-1], time=1.0 + i * 0.1) for i in range(200)))
        self.assertFalse(window.commit_schedule(window._with_lane(0, 0, crowd)))
        self.assertIn("No room left in this level", window.status.get())
        self.assertIn("more bytes", window.status.get())
        self.assertIn("fixed-size part of the track file", window.wave_warning.cget("text"))
        self.assertEqual(window.schedule, self.base)

    def test_too_many_vehicles_are_warned_about_until_the_patch_for_them_is_on(self):
        window = self.window
        lane = self.base.waves[0].lanes[0]                    # its last vehicle is a truck with a trailer
        crowd = replace(lane, vehicles=lane.vehicles + tuple(
            replace(lane.vehicles[-1], time=1.0 + i * 0.1) for i in range(60)))
        self.assertTrue(window.commit_schedule(window._with_lane(0, 0, crowd)))
        text = window.wave_warning.cget("text")
        self.assertIn("66 vehicles (127 with the trailers)", text)
        self.assertIn("freezes when one more crashes", text)
        self.assertIn('tick "let more than 64 vehicles crash" below', text)
        self.assertEqual(str(window.wave_warning.cget("style")), "Danger.TLabel")
        window.guard_button.invoke()
        text = window.wave_warning.cget("text")
        self.assertIn("above 50 the game does not work properly", text)
        self.assertNotIn("freezes", text)
        self.assertEqual(str(window.wave_warning.cget("style")), "Warning.TLabel")

    def test_space_error_text_keeps_other_errors_unchanged(self):
        explain = ui.NativeEventsWindow.explain_space_error
        self.assertEqual(explain("Wave 2 must start after wave 1."), "Wave 2 must start after wave 1.")
        text = explain("Not enough free space in this event block for the requested waves "
                       "(64 more bytes needed).", {"capacity": 1000})
        self.assertIn("It needs 64 more bytes", text)
        self.assertIn("can hold 1,000 bytes", text)

    def test_a_wave_can_be_duplicated_copied_and_pasted(self):
        window = self.window
        self.pick("w1/l0")  # anything inside wave 2 selects that wave
        window.duplicate_wave()
        waves = window.schedule.waves
        self.assertEqual(len(waves), 3)
        self.assertEqual(waves[2].start, 14.0)  # 5 s after the last wave
        original, copy = waves[1], waves[2]
        self.assertEqual([(l.source, l.slot) for l in copy.lanes], [(l.source, l.slot) for l in original.lanes])
        shift = copy.start - original.start
        lane_a, lane_b = original.lanes[0], copy.lanes[0]
        self.assertEqual([v.distance for v in lane_b.vehicles[:lane_b.initial]],
                         [v.distance for v in lane_a.vehicles[:lane_a.initial]])
        self.assertEqual([round(v.time, 3) for v in lane_b.vehicles[lane_b.initial:]],
                         [round(v.time + shift, 3) for v in lane_a.vehicles[lane_a.initial:]])
        self.assertEqual(copy.speeds, original.speeds)
        self.assertIn("pasted as wave 3", window.status.get())
        window.wave_clipboard["track"] = "US_C2_V1"
        window.paste_wave()
        self.assertIn("only be pasted into events of the same track", window.status.get())
        self.assertEqual(len(window.schedule.waves), 3)

    def test_main_window_buttons_open_the_waves_tab(self):
        self.window.tabs.select(0)
        self.window.show_waves()
        self.assertEqual(self.window.tabs.select(), str(self.window.waves_page))
        self.assertIn("up to 6 on the road", self.window.wave_note.get())
        self.assertEqual(self.window.wave_warning.cget("text"), "")

    def test_waves_json_round_trip_through_the_tab(self):
        window = self.window
        target = self.game / "grand.waves.json"
        self.replace(ui.filedialog, "asksaveasfilename", return_value=str(target))
        window.export_waves_json()
        data = __import__("json").loads(target.read_text(encoding="utf-8"))
        self.assertEqual(data["event"], self.a.key)
        data["waves"][1]["start_s"] = 6.5
        target.write_text(__import__("json").dumps(data), encoding="utf-8")
        self.replace(ui.filedialog, "askopenfilename", return_value=str(target))
        window.import_waves_json()
        self.assertEqual(window.schedule.waves[1].start, 6.5)
        data["event"] = self.b.key
        target.write_text(__import__("json").dumps(data), encoding="utf-8")
        window.import_waves_json()
        self.assertIn("belongs to event", window.status.get())

    def test_add_several_fills_a_lane_on_the_road_and_later(self):
        window = self.window
        self.pick("w0/l0")
        window.quick_model.set("COMPCAR12")
        window.quick_count.set("2")
        window.quick_role.set("placed")
        _set = ui._set
        _set(window.quick_spacing, "20")
        window.add_vehicles_to_lane()
        lane = window.schedule.waves[0].lanes[0]
        placed = [round(v.distance, 1) for v in lane.vehicles[:lane.initial]]
        self.assertEqual(placed[-2:], [115.0, 95.0])
        window.quick_role.set("released")
        _set(window.quick_start, "2")
        _set(window.quick_every, "0.5")
        window.add_vehicles_to_lane()
        lane = window.schedule.waves[0].lanes[0]
        times = [round(v.time, 2) for v in lane.vehicles[lane.initial:]]
        self.assertEqual(times, [0.5, 2.0, 2.5])
        self.assertIn("drive in from 2 s", window.status.get())

    def test_inspector_shows_only_the_selected_level(self):
        window = self.window
        self.pick("w1")
        self.assertTrue(window.wave_panel.winfo_ismapped() or window.wave_panel.grid_info())
        self.assertFalse(window.vehicle_panel.grid_info())
        self.pick("w0/l0/v0")
        self.assertTrue(window.vehicle_panel.grid_info())
        self.assertFalse(window.lane_panel.grid_info())
        self.assertIn("On the road", window.inspector_text.get())


class NativeModelEditTests(unittest.TestCase):
    """Replacing and adding models and lane speeds, on a generated track file (no patched readers)."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)

    def setUp(self):
        from editor import test_traffic_waves as synthetic
        from resources import traffic_waves as tw
        self.tw = tw
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.game = Path(folder.name)
        self.event = CrashEvent("1G0007EUC3V1", "EU_C3_V1", "Grand Slam", 97, 0, 0, 0,
                                synthetic.EVENT, (300, 200, 100), (300, 200, 100), 10, 10)
        path = bgd_path(self.game, self.event.track)
        path.parent.mkdir(parents=True)
        self.bgd = synthetic.make_bgd()
        path.write_bytes(self.bgd)
        self.base = tw.read_waves(self.bgd, synthetic.EVENT)
        for target, name, options in ((ui, "load_crash_events", dict(return_value=(self.event,))),
                                      (ui, "read_roads", dict(return_value={"path_count": 1, "paths": [
                                          {"center": [[0, 0, 0], [20, 0, 12]]}]})),
                                      (ui.messagebox, "showerror", {}), (ui.messagebox, "showinfo", {})):
            setting = patch.object(target, name, **options)
            self.addCleanup(setting.stop)
            setting.start()
        self.answer = True
        setting = patch.object(ui.messagebox, "askyesno", side_effect=lambda *a, **k: self.answer)
        self.addCleanup(setting.stop)
        setting.start()
        with patch.object(Path, "is_file", return_value=False):
            self.window = ui.NativeEventsWindow(self.root, lambda: None)
        self.window.withdraw()
        self.addCleanup(self.clean)
        self.window.open_game(self.game)
        self.wait_job()

    def wait_job(self):
        end = time.monotonic() + 5
        while self.window.job is not None and time.monotonic() < end:
            self.root.update()
            time.sleep(0.005)
        self.root.update()

    def clean(self):
        if self.window.winfo_exists():
            self.window.worker.shutdown()
            self.window.destroy()
        self.root.update()

    def pick(self, iid):
        self.window.wave_tree.selection_set(iid)
        self.root.update()
        self.window.wave_selected()

    def replace_second_car(self, target):
        window = self.window
        window.models.selection_set("0/1")
        window.model_selected()
        window.replacement.set(next(o for o in window.replacement.cget("values") if o.startswith(target)))
        window.replace_model()

    def export_kwargs(self):
        with patch.object(ui, "prepare_changes", return_value={"x": (b"a", b"b")}) as call, \
                patch.object(ui, "export_resources", return_value=self.game / "result"), \
                patch.object(ui.filedialog, "askdirectory", return_value=str(self.game)):
            self.window.export(False)
            self.wait_job()
            return call.call_args.kwargs

    def test_replace_model_updates_groups_waves_and_export(self):
        window = self.window
        self.replace_second_car("COMPCAR18")
        self.assertEqual(window.orders[0], ("COMPCAR14", "COMPCAR18"))
        names = {v.model for w in window.schedule.waves for l in w.lanes for v in l.vehicles}
        self.assertIn("COMPCAR18", names)
        self.assertNotIn("COMPCAR12", names)
        self.assertIn("replaces COMPCAR12", window.models.item("0/1", "values"))
        kwargs = self.export_kwargs()
        self.assertEqual(kwargs["model_swaps"], {"COMPCAR12": "COMPCAR18"})
        self.assertNotIn("waves", kwargs)
        self.replace_second_car("COMPCAR12")  # back to the original removes the change
        self.assertEqual(window.swaps, ())
        self.assertEqual(window.schedule.waves, self.base.waves)

    def test_wave_edit_after_a_replacement_uses_the_new_name(self):
        window = self.window
        self.replace_second_car("COMPCAR18")
        self.pick("w0/l0")
        window.quick_model.set("COMPCAR18")
        window.quick_count.set("1")
        window.add_vehicles_to_lane()
        lane = window.schedule.waves[0].lanes[0]
        self.assertEqual(lane.vehicles[lane.initial - 1].model, "COMPCAR18")

    def test_vehicle_can_use_a_model_the_event_did_not_load(self):
        window = self.window
        self.pick("w0/l0/v0")
        labels = window.vehicle_model.cget("values")
        self.assertTrue(any(l.startswith("COMPCAR18") and l.endswith(ui.NOT_LOADED) for l in labels))
        window.vehicle_model.set(next(l for l in labels if l.startswith("COMPCAR18")))
        window.apply_vehicle()
        self.assertEqual(window.schedule.waves[0].lanes[0].vehicles[0].model, "COMPCAR18")
        self.assertIn("COMPCAR18", window.additions)
        self.assertEqual(window.orders[0], ("COMPCAR14", "COMPCAR12", "COMPCAR18"))
        self.assertIn("added", window.models.item("0/2", "values")[4])
        kwargs = self.export_kwargs()
        self.assertEqual(kwargs["model_additions"], ["COMPCAR18"])
        self.assertEqual(kwargs["waves"].waves[0].lanes[0].vehicles[0].model, "COMPCAR18")
        # The writers accept the same draft: add the model, then write the waves.
        from resources.model_swap import add_models
        offset = self.event.event_offset
        new = self.tw.write_waves(add_models(self.bgd, offset, kwargs["model_additions"]), offset, kwargs["waves"])
        self.assertEqual(read_groups(new, offset)[0], ("COMPCAR14", "COMPCAR12", "COMPCAR18"))
        self.assertEqual(self.tw.read_waves(new, offset).waves[0].lanes[0].vehicles[0].model, "COMPCAR18")

    def test_a_vehicle_becomes_a_tram_and_the_header_loads_it(self):
        window = self.window
        orders = window.orders
        self.pick("w0/l0/v0")
        labels = window.vehicle_model.cget("values")
        tram = next(l for l in labels if l.startswith("TSPCCAR3"))
        self.assertTrue(tram.endswith(ui.NOT_LOADED))
        window.vehicle_model.set(tram)
        window.apply_vehicle()
        vehicle = window.schedule.waves[0].lanes[0].vehicles[0]
        self.assertEqual((vehicle.model, vehicle.kind, vehicle.trailer), ("TSPCCAR3", self.tw.TRAM_TYPE, None))
        self.assertEqual(window.additions, ("TSPCCAR3",))
        self.assertEqual(window.orders, orders)   # the six lists do not change
        self.assertEqual(window.models.item("h/0", "values")[2], "TSPCCAR3")
        self.assertIn("added", window.models.item("h/0", "values")[4])
        self.assertIn("7 of 12 used, including TSPCCAR3", window.model_budget.get())
        kwargs = self.export_kwargs()
        self.assertEqual(kwargs["model_additions"], ["TSPCCAR3"])
        from resources.model_swap import add_models, header_models
        offset = self.event.event_offset
        new = self.tw.write_waves(add_models(self.bgd, offset, kwargs["model_additions"]), offset, kwargs["waves"])
        self.assertEqual(header_models(new, offset), ("TSPCCAR3",))
        self.assertEqual(read_groups(new, offset), read_groups(self.bgd, offset))
        self.assertEqual(self.tw.read_waves(new, offset).waves[0].lanes[0].vehicles[0].kind, self.tw.TRAM_TYPE)
        # The tram stays while a vehicle uses it.
        window.models.selection_set("h/0")
        window.remove_added_model()
        self.assertIn("Change them first", window.status.get())
        self.assertEqual(window.additions, ("TSPCCAR3",))

    def test_the_tram_is_added_and_removed_in_models(self):
        window = self.window
        tram = next(o for o in window.addition.cget("values") if o.startswith("TSPCCAR3"))
        self.assertIn("Event header", tram)
        window.addition.set(tram)
        window.add_model()
        self.assertEqual(window.additions, ("TSPCCAR3",))
        self.assertEqual(window.schedule.models["TSPCCAR3"], self.tw.TRAM_GROUP)
        self.assertFalse(any(o.startswith("TSPCCAR3") for o in window.addition.cget("values")))
        window.models.selection_set("h/0")
        window.model_selected()
        self.assertFalse(window.replacement.cget("values"))
        window.replace_model()
        self.assertIn("cannot be replaced", window.status.get())
        window.models.selection_set("0/0", "h/0")
        window.swap()
        self.assertIn("same group", window.status.get())
        window.models.selection_set("h/0")
        window.remove_added_model()
        self.assertEqual(window.additions, ())
        self.assertNotIn("TSPCCAR3", window.schedule.models)   # the waves no longer see it
        self.assertFalse(window.models.exists("h/0"))

    def test_a_level_moved_to_another_track_can_take_the_tram(self):
        window = self.window
        window.event = replace(window.event, track="EU_P2_V1")
        self.assertTrue(window.add_model("TSPCCAR3"))
        self.assertEqual(window.additions, ("TSPCCAR3",))
        self.assertIn("The tram (TSPCCAR3) is now loaded", window.status.get())

    def test_declining_the_addition_keeps_the_vehicle(self):
        window = self.window
        self.answer = False
        self.pick("w0/l0/v0")
        window.vehicle_model.set(next(l for l in window.vehicle_model.cget("values") if l.startswith("COMPCAR18")))
        window.apply_vehicle()
        self.assertEqual(window.schedule.waves[0].lanes[0].vehicles[0].model, "COMPCAR14")
        self.assertEqual(window.additions, ())

    def test_lane_speed_is_shown_and_edited(self):
        window = self.window
        self.pick("w0/l0")
        self.assertEqual(window.lane_speed.get(), "")  # the generated wave 1 sets no speed
        ui._set(window.lane_speed, "45")
        window.apply_lane_speed()
        lane = window.schedule.waves[0].lanes[0]
        self.assertEqual(self.tw.lane_speed(window.schedule, 0, lane.source, lane.slot), (45.0, 0))
        self.assertIn("72 km/h", window.lane_speed_note.get())
        self.assertIn("speed 45", window.wave_tree.item("w0/l0", "values")[1])
        kwargs = self.export_kwargs()
        self.assertEqual(kwargs["waves"].waves[0].speeds[-1].speed, 45.0)

    def test_lane_options_are_readable_and_can_be_added(self):
        window = self.window
        self.pick("w1")
        options = window.new_lane.cget("values")
        self.assertTrue(options)
        self.assertTrue(all(o.startswith("P") for o in options))
        self.assertTrue(any("used in wave" in o or "not used" in o for o in options))
        window.new_lane.set(options[0])
        window.add_lane()
        self.assertEqual(len(window.schedule.waves[1].lanes), 2)

    def test_3d_map_matches_the_top_view_when_looking_straight_down(self):
        import math
        window = self.window
        window.roads = {"path_count": 1, "paths": [{"center": [[0, 0, 0], [100, 20, 50]]}]}
        window.wave_canvas.configure(width=300, height=200)
        self.root.update()
        window.map_view, window.map_cy = (50.0, 25.0, 120.0), 10.0
        flat, _ = window._map_frame()
        window.map_3d.set(True)
        window.map_yaw, window.map_pitch = 0.0, math.pi / 2
        top, _ = window._map_frame()
        for point in ([0, 0, 0], [100, 20, 50], [30, -5, 80]):
            self.assertAlmostEqual(flat(point)[0], top(point)[0], places=6)
            self.assertAlmostEqual(flat(point)[1], top(point)[1], places=6)
        window.map_pitch = 0.3  # tilted: a higher point is drawn higher on screen
        tilted, _ = window._map_frame()
        self.assertLess(tilted([50, 40, 25])[1], tilted([50, 0, 25])[1])

    def test_the_lane_map_is_no_mirror_image_of_the_road(self):
        import math
        window = self.window
        window.roads = {"path_count": 1, "paths": [{"center": [[0, 0, 0], [100, 0, 50]]}]}
        window.wave_canvas.configure(width=300, height=200)
        self.root.update()
        window.map_view, window.map_cy = (50.0, 25.0, 120.0), 0.0
        self.assertTrue(on_the_right(window._map_frame()[0]))
        window.map_3d.set(True)
        for window.map_yaw in (-2.0, 0.0, 0.6, 3.0):
            for window.map_pitch in (0.3, 0.75, math.pi / 2):
                self.assertTrue(on_the_right(window._map_frame()[0], at=(40.0, 0.0, 30.0)))

    def test_what_a_drag_or_the_wheel_holds_stays_under_the_pointer(self):
        import math
        window = self.window
        window.roads = {"path_count": 1, "paths": [{"center": [[0, 0, 0], [100, 0, 50]]}]}
        window.wave_canvas.configure(width=300, height=200)
        self.root.update()
        point = [64.0, 0.0, 31.0]
        for turned, yaw, pitch in ((False, 0.0, 0.0), (True, 0.6, 0.75), (True, -2.2, math.pi / 2)):
            window.map_view, window.map_cy = (50.0, 25.0, 120.0), 0.0
            window.map_3d.set(turned)
            window.map_yaw, window.map_pitch = yaw, pitch
            x, y = window._map_frame()[0](point)
            window.map_press(Mock(x=x, y=y))
            window.map_motion(Mock(x=x + 40, y=y - 25))
            self.assertAlmostEqual(window._map_frame()[0](point)[0], x + 40, places=6)
            self.assertAlmostEqual(window._map_frame()[0](point)[1], y - 25, places=6)
            window.map_release(Mock(x=x + 40, y=y - 25))
            if not turned:                                     # (the 3D view zooms on its centre)
                window.map_zoom(Mock(x=x + 40, y=y - 25, delta=120))
                self.assertAlmostEqual(window._map_frame()[0](point)[0], x + 40, places=6)
                self.assertAlmostEqual(window._map_frame()[0](point)[1], y - 25, places=6)

    def test_player_start_is_drawn_on_the_map(self):
        import math
        window = self.window
        window.roads = {"path_count": 1, "paths": [{"center": [[0, 0, 0], [100, 0, 50]]}]}
        window.wave_canvas.configure(width=300, height=200)
        self.root.update()
        window.start = ((50.0, 0.0, 25.0), (1.0, 0.0, 0.0))
        window.draw_waves()
        items = window.wave_canvas.find_withtag("start")
        self.assertEqual(len(items), 2)  # the arrow and its label
        arrow = window.wave_canvas.coords(items[0])
        self.assertLess(arrow[0], arrow[2])  # the tip points to +x (left on screen: editor/map_view.py)
        with patch.object(window, "_current_starts", return_value=[window.start, ((50.0, 0.0, 45.0), (1.0, 0.0, 0.0))]):
            window.draw_waves()                              # the second player's car, 20 units beside it
        self.assertEqual(len(window.wave_canvas.find_withtag("second")), 2)
        window.map_3d.set(True)
        window.map_yaw, window.map_pitch = 0.0, 0.0
        window.start = ((50.0, 0.0, 25.0), (0.0, 0.0, 1.0))  # pointing straight into the screen
        window.draw_waves()
        self.assertEqual(len(window.wave_canvas.find_withtag("start")), 2)
        window.start = None
        window.draw_waves()
        self.assertEqual(window.wave_canvas.find_withtag("start"), ())

    def test_level_number_and_shared_start_appear_in_the_heading(self):
        window = self.window
        window.numbers = {self.event.key: 8}
        window.places = {self.event.key: {"shared_with": []}}
        window.event = None
        window.select()
        self.assertIn("Level 8", window.heading.get())

    def test_add_several_shows_a_preview_before_adding(self):
        window = self.window
        self.pick("w0/l0")
        window.quick_model.set("COMPCAR12")
        window.quick_count.set("2")
        ui._set(window.quick_spacing, "10")
        window.preview_changed()
        self.assertIn("125, 115", window.quick_preview.get())
        self.assertIn("behind HEVYCAR33 at 135", window.quick_preview.get())


if __name__ == "__main__":
    unittest.main()
