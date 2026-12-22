"""The user guide and the Help buttons that open it: the sections the windows open are headings of
docs/user-guide.md, its pictures and links exist, and the Help button of each window opens the right address."""
from pathlib import Path
import re
import sys
import tkinter as tk
from tkinter import ttk
import unittest
from unittest.mock import Mock, patch
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from editor import gui, native_events_ui, user_guide  # noqa: E402

DOCS = Path(__file__).resolve().parents[2] / "docs"
GUIDE = DOCS / "user-guide.md"


def anchors(path):
    """GitHub's anchors for the headings of a Markdown file: lower case, punctuation dropped, spaces to hyphens,
    and -1, -2… after a repeated heading."""
    found, fenced = {}, False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"#{1,6} (.+)", line)
        if heading:
            slug = re.sub(r"[^\w\- ]", "", heading.group(1).strip().lower()).replace(" ", "-")
            found[slug if slug not in found else f"{slug}-{sum(k.startswith(slug) for k in found)}"] = True
    return set(found)


def buttons(widget):
    for child in widget.winfo_children():
        if isinstance(child, ttk.Button):
            yield child
        yield from buttons(child)


class GuideDocumentTests(unittest.TestCase):
    def test_the_sections_the_windows_open_are_headings_of_the_guide(self):
        own = anchors(GUIDE)
        for section in (user_guide.DISC, *user_guide.DISC_TABS.values()):
            with self.subTest(section=section):
                self.assertIn(section, own)
        self.assertIn('<a id="models-and-goals"></a>', GUIDE.read_text(encoding="utf-8"))     # (Help of v1.2 to v1.4)

    def test_the_pictures_and_links_of_the_guide_exist(self):
        links = re.findall(r"\]\(([^)\s]+)\)", GUIDE.read_text(encoding="utf-8"))
        self.assertGreater(sum(link.startswith("images/guide/") for link in links), 0)
        for link in links:
            if "://" in link:
                continue
            with self.subTest(link=link):
                path, _, anchor = link.partition("#")
                target = (DOCS / path).resolve() if path else GUIDE
                self.assertTrue(target.is_file(), target)
                if anchor:
                    self.assertIn(anchor, anchors(target))

    def test_every_picture_of_the_guide_folder_is_used(self):
        used = set(re.findall(r"\(images/guide/([^)]+)\)", GUIDE.read_text(encoding="utf-8")))
        self.assertEqual(used, {path.name for path in (DOCS / "images" / "guide").glob("*.png")})


class OpenGuideTests(unittest.TestCase):
    def test_opens_the_guide_at_a_section(self):
        with patch.object(user_guide.webbrowser, "open", return_value=True) as browser:
            self.assertTrue(user_guide.open_guide("traffic-waves"))
        browser.assert_called_once_with(user_guide.URL + "#traffic-waves")
        self.assertEqual(user_guide.address(), user_guide.URL)

    def test_says_when_no_browser_opens(self):
        for outcome in (dict(return_value=False), dict(side_effect=webbrowser.Error("no browser")),
                        dict(side_effect=OSError("no handler"))):
            with self.subTest(outcome=repr(outcome)):
                with patch.object(user_guide.webbrowser, "open", **outcome):
                    self.assertFalse(user_guide.open_guide())


class HelpButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk unavailable: {exc}")
        cls.root.withdraw()
        cls.addClassCleanup(cls.root.destroy)

    def setUp(self):
        self.browser = self.replace(user_guide.webbrowser, "open", return_value=True)

    def replace(self, target, name, **options):
        setting = patch.object(target, name, **options)
        self.addCleanup(setting.stop)
        return setting.start()

    def help_button(self, window):
        found = [button for button in buttons(window) if button.cget("text") == "Help"]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_live_editor_help_opens_the_guide(self):
        top = tk.Toplevel(self.root)
        top.withdraw()
        app = gui.EditorApp(top, Mock())
        self.addCleanup(self.root.update)
        self.addCleanup(app._finish_close)
        button = self.help_button(top)
        self.assertIs(button, app.help_button)
        button.invoke()
        self.browser.assert_called_once_with(user_guide.URL)
        self.browser.return_value = False
        info = self.replace(gui.messagebox, "showinfo")
        button.invoke()
        self.assertIn(user_guide.URL, info.call_args.args[1])

    def test_disc_window_help_opens_the_part_about_the_open_tab(self):
        info = self.replace(native_events_ui.messagebox, "showinfo")
        with patch.object(Path, "is_file", return_value=False):
            window = native_events_ui.NativeEventsWindow(self.root, lambda: None)
        window.withdraw()
        self.addCleanup(self.root.update)
        self.addCleanup(window.destroy)
        self.addCleanup(window.worker.shutdown)
        button = self.help_button(window)
        opened = {}
        for tab in window.tabs.tabs():
            window.tabs.select(tab)
            self.browser.reset_mock()
            button.invoke()
            opened[window.tabs.tab(tab, "text")] = self.browser.call_args.args[0]
        self.assertEqual(opened, {
            "Traffic waves": user_guide.address("traffic-waves"),
            "Models": user_guide.address("models"),
            "Goals, car and time": user_guide.address("goals-car-and-time"),
            "Start and pickups": user_guide.address("start-and-pickups"),
            "Track paths": user_guide.address("editing-levels-on-the-disc")})
        info.assert_not_called()
        self.browser.return_value = False
        button.invoke()
        self.assertIn(user_guide.address("editing-levels-on-the-disc"), info.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
