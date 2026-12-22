"""The page "Goals, car and time": the World Tour's car and the level's own time, with hidden windows."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor import native_events_ui as ui, rules_tab, theme  # noqa: E402
from editor.test_native_events_ui import GROUPS, WindowCase  # noqa: E402
from resources import tour_car as tc  # noqa: E402


class ChoiceTests(unittest.TestCase):
    def test_the_list_has_the_player_s_choice_first_and_then_every_car(self):
        choices = rules_tab.car_choices({car: f"Name {n}" for n, car in enumerate(tc.CARS)})
        labels = list(choices)
        self.assertEqual(len(labels), 1 + 7 + 67)
        self.assertEqual((labels[0], choices[labels[0]]), ("Let the player pick any car", tc.GARAGE))
        self.assertEqual((labels[1], choices[labels[7]]), ("Let the player pick one of the compact cars", ("HEVY", "")))
        self.assertEqual((labels[8], choices["Special · Name 50"]), ("Compact · Name 0", ("HSPC", "CAR20")))
        self.assertEqual(set(choices.values()), {tc.GARAGE, *((series, "") for series in tc.SERIES), *tc.CARS})
        self.assertEqual(len(rules_tab.car_choices({})), 75)                    # without the game's names

    def test_times_are_whole_seconds_the_export_takes(self):
        self.assertEqual(rules_tab.parse_times((" 40", "300")), (40, 300))
        self.assertEqual(rules_tab.time_texts((30, 12.5)), ("30", "12.5"))
        for texts in (("4", "15"), ("30", "301"), ("30", ""), ("12.5", "15"), ("x", "15")):
            with self.subTest(texts), self.assertRaisesRegex(ValueError, "^Use whole seconds from 5 to 300.$"):
                rules_tab.parse_times(texts)


class RulesPageTests(WindowCase):
    OWN = "Sports · SPRTCAR1 (the level's own)"

    def setUp(self):
        self.replace(tc, "read_car", return_value=("SPRT", "CAR1"))
        super().setUp()
        self.page = self.window.car_time

    def choose(self, label):
        self.assertIn(label, self.page.car.cget("values"))
        self.page.car.set(label)
        self.page.car.event_generate("<<ComboboxSelected>>")
        self.root.update()

    def set_time(self, field, text):
        self.page.times[field].delete(0, "end")
        self.page.times[field].insert(0, text)
        self.page.changed()

    def shown(self):
        return self.page.car.get(), tuple(entry.get() for entry in self.page.times)

    @staticmethod
    def note(label):
        """The text of a note, or None when it takes no room."""
        return label.cget("text") if label.winfo_manager() else None

    def warning(self):
        """The band on a level that takes a car some players do not have, or None when it takes no room."""
        return self.page.series_text.get() if self.page.series_banner.winfo_manager() else None

    def test_a_level_shows_its_car_and_the_game_s_time(self):
        self.assertEqual(self.shown(), (self.OWN, ("30", "15")))
        self.assertEqual((self.note(self.page.car_note), self.note(self.page.time_note)), (rules_tab.UNLOCKED, None))
        self.assertEqual(self.window.get_draft(), self.window.initial)
        self.page.names = {("SPRT", "CAR1"): "Example Sport"}                   # the game's own names, when it has them
        self.window.focus_event(self.b.key)
        self.assertEqual(self.page.car.get(), "Sports · Example Sport (the level's own)")

    def test_each_choice_says_what_it_does(self):
        self.choose("Heavyweight · HEVYCAR36")
        self.assertEqual(self.note(self.page.car_note), rules_tab.UNLOCKED)
        self.choose("Let the player pick any car")
        self.assertEqual(self.note(self.page.car_note), rules_tab.GARAGE_NOTE)
        self.assertIsNone(self.warning())
        self.choose("Let the player pick one of the super cars")
        self.assertEqual(self.note(self.page.car_note), rules_tab.GARAGE_NOTE)
        self.set_time(1, "60")
        self.assertEqual(self.note(self.page.time_note), rules_tab.TIME_NOTE)
        self.set_time(0, "400")
        self.assertEqual(self.note(self.page.time_note), "⚠ Use whole seconds from 5 to 300.")
        self.page.reset_button.invoke()
        self.assertEqual((self.shown()[1], self.note(self.page.time_note)), (("30", "15"), None))

    def test_a_level_some_players_cannot_start_yet_says_so(self):
        for category, name in tc.SERIES.items():
            with self.subTest(category):
                self.choose(f"Let the player pick one of the {name.lower()} cars")
                if category == "COMP":                                          # (a new player has three of them)
                    self.assertIsNone(self.warning())
                    self.assertEqual(self.note(self.page.car_note), rules_tab.GARAGE_NOTE + rules_tab.FIRST_SERIES_NOTE)
                else:
                    self.assertIn("Not every player can start this level", self.warning())
                    self.assertIn(f"unlocked one of the {name.lower()} cars", self.warning())
        self.choose("Super · SUPRCAR9")                                         # given by the level: nobody has to have it
        self.assertIsNone(self.warning())
        self.choose("Let the player pick one of the muscle cars")
        self.window.query.set("no such event")
        self.assertIsNone(self.warning())
        self.window.query.set("grand")
        self.assertIsNotNone(self.warning())

    def test_the_draft_stays_with_its_event(self):
        self.choose("Super · SUPRCAR9")
        self.set_time(1, "45")
        self.window.focus_event(self.b.key)
        self.assertEqual(self.shown(), (self.OWN, ("30", "15")))
        self.window.query.set("no such event")
        self.assertEqual((self.shown(), str(self.page.car.cget("state"))), (("", ("", "")), "disabled"))
        self.assertTrue(self.page.reset_button.instate(["disabled"]))
        self.assertEqual((self.note(self.page.car_note), self.note(self.page.time_note)), (None, None))
        self.window.query.set("grand")
        self.assertEqual(self.shown(), ("Super · SUPRCAR9", ("30", "45")))
        self.choose(self.OWN)                                                   # back to what the disc has
        self.page.reset_button.invoke()
        self.window.remember_draft()
        self.assertNotIn(self.a.key, self.window.drafts)

    def test_the_car_and_the_time_go_with_the_export(self):
        changes = {"DATA/STAGEHED.BIN": (b"old", b"new")}
        prepared = self.replace(ui, "prepare_changes", return_value=changes)
        self.replace(ui, "export_resources", return_value=self.game / "result")
        self.replace(ui.filedialog, "askdirectory", return_value=str(self.game))
        self.choose("Let the player pick any car")
        self.window.export(False)
        self.finish_job()
        self.assertEqual(prepared.call_args.kwargs,
                         {"expected_orders": GROUPS, "crashbreaker_wrecks": None, "tour_car": tc.GARAGE})
        self.set_time(1, "3")
        self.window.export(False)
        self.assertEqual(self.window.status.get(),
                         "Grand Slam, page Goals, car and time: Use whole seconds from 5 to 300.")
        self.assertEqual(prepared.call_count, 1)
        self.set_time(1, "90")
        self.choose(self.OWN)
        self.window.export(False)
        self.finish_job()
        self.assertEqual(prepared.call_args.kwargs,
                         {"expected_orders": GROUPS, "crashbreaker_wrecks": None, "times": (30, 90)})

    def test_a_track_file_without_a_readable_car_keeps_it(self):
        tc.read_car.side_effect = ValueError("not a name")
        self.window.focus_event(self.b.key)
        self.assertEqual((self.page.car.get(), str(self.page.car.cget("state"))), ("", "disabled"))
        self.assertIsNone(self.note(self.page.car_note))
        self.set_time(1, "60")
        plan = self.window._export_plan(self.b, self.window.get_draft(), self.window.initial)
        self.assertEqual(plan[2]["times"], (30, 60))
        self.assertNotIn("tour_car", plan[2])


class ScrollAreaTests(WindowCase):
    def test_a_page_scrolls_only_when_the_window_is_too_low_and_the_wheel_changes_no_list(self):
        area = theme.ScrollArea(self.root)
        self.addCleanup(area.destroy)
        lines = [ui.ttk.Label(area.inner, text=f"Line {n}") for n in range(20)]
        choice = ui.ttk.Combobox(area.inner, values=("one", "two", "three"), state="readonly")
        for widget in (*lines, choice):
            widget.pack()
        choice.set("two")
        area.bind_wheel()
        for height, scrolls in ((2000, False), (100, True), (2000, False)):
            with self.subTest(height=height):
                area.place(x=0, y=0, width=300, height=height)
                self.root.update()
                self.assertEqual((area.scrolls, bool(area.bar.winfo_manager())), (scrolls, scrolls))
                area.canvas.yview_moveto(0)
                choice.event_generate("<MouseWheel>", delta=-120)
                self.root.update()
                self.assertEqual((area.canvas.yview()[0] > 0, choice.get()), (scrolls, "two"))


if __name__ == "__main__":
    unittest.main()
