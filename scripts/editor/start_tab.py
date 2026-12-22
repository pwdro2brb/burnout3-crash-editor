"""The "Start and pickups" tab: where the cars start, the bonus pickups and the ramps of an event."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import math
import struct
import tkinter as tk
from tkinter import ttk

from tkinter import messagebox

from editor import theme
from editor.camera_tools import CAMERA_NAMES, DRAWN, OWN, ROAD, Cameras, CameraTools, crash_centre
from editor.map_view import across
from resources import junctions as jn, relocate as rl, second_start
from resources import start_grid as sg
from resources import stream_sections as ss
from resources import track_transfer as tt
from resources import track_walls as tw
from resources.crash_events import bgd_path
from resources.native_roads import height_over_road, nearest_on_line
from resources.traffic_waves import read_waves, without_traffic, write_waves

HELP = ("Where the cars start (the second one in the two-player modes), the bonus pickups and the ramps. Select one, "
        "click \"Place on map\" and click a road: cars and ramps face along it (Flip turns them around). "
        "Pickups in grey do not appear in a normal Crash. Undo all brings the original back.")
MOVE_HELP = ("Takes the start, pickups, ramps, traffic and cameras to a junction (green ring: no level there; click "
             "it to choose it) or to any road spot, on this track or, experimentally, on another one.")
# ASSUMPTION A-0001 (resources/track_transfer.py): the online single-race stage a moved level takes is not used
# offline. Only the offline single race on such a track was checked, so the editor says so wherever it offers it.
# ASSUMPTION A-0002 (resources/track_transfer.py): with the patched track lookup the Crash menus load the slot's track.
OTHER_TRACK = ("It takes the place of that track's online single-race stage, so a track takes one moved level (the "
               "levels it already has stay as they are), and the level leaves its own track (Undo all brings it "
               "back). The export also patches the game's "
               "executable so that Single Event loads the level's new track (its CRC stays the same, so PCSX2 "
               "patches and cheats for the game still apply). Experimental, NOT VALIDATED: the editor assumes "
               "offline play never loads that stage; only the offline single race on such a track was checked, so "
               "Road Rage, Burning Lap, Eliminator and the two-player races there are untested.")
ONE_PLAYER = ("Only one player can play the level there: the track is too big for split screen, so Team Crush and "
              "Double Impact would stop on the loading screen.")   # (tt.one_player_only)
KIND_SHORT = ("B", "$", "$$", "$$$", "S", "x2", "x4", "G", "St")
KIND_COLOURS = ("#2e86de", "#2a9d8f", "#2a9d8f", "#2a9d8f", "#5d6b7b", "#e9a03b", "#d1495b", "#8e5bd0", "#5d6b7b")
MODE_NAMES = {1: "normal", 2: "A", 4: "B"}
CARS = ("start", "second")   # the rows of the player's car and of the second player's (Team Crush, Double Impact)
ITEMS = ("pickup", "ramp")   # the rows of the items that can stand anywhere
TURN = 15                    # degrees a ramp turns with each click
TWO_PLAYERS = 2 | 4          # the modes with a second car
FAR_START = 100.0   # beyond this the event's traffic is probably far from the car
PICK_RADIUS = 14    # pixels
STARTS_APART = 8    # pixels
MAP_HINT = "Wheel: zoom · drag: move · click: select an item or a place"


def _modes_text(mask):
    return ", ".join(name for bit, name in MODE_NAMES.items() if mask & bit) or "none"


def draw_starts(c, project, first, second=None, *, selected=None, tags=()):
    """Draw where the cars start on a map: an arrow with START for the player's and a hollow one with 2ND for the
    second player's. Each is (position, forward); ``project`` takes a world point to the canvas; their labels go
    to opposite sides, since the cars stand side by side. On a map of a whole track the two would cover each
    other: the second one shows from STARTS_APART pixels between them, or when it is ``selected``. The items have
    the tag "start" or "second", after ``tags``."""
    at, beside = project(first[0]), project(second[0]) if second is not None else None
    sx = 1 if beside is not None and beside[0] > at[0] else -1
    sy = 1 if beside is not None and beside[1] > at[1] else -1
    cars = [("start", "START", first, at, -sx, -sy)]
    if second is not None and (selected == "second" or math.dist(at, beside) >= STARTS_APART):
        cars.insert(1 if selected == "second" else 0, ("second", "2ND", second, beside, sx, sy))
    red = theme.PALETTE["danger"]
    for name, label, (position, forward), (x0, y0), side, below in cars:
        x1, y1 = project([position[k] + forward[k] * 30.0 for k in range(3)])
        length = math.hypot(x1 - x0, y1 - y0)
        # (the 3D view can look straight along the car)
        ux, uy = ((x1 - x0) / length, (y1 - y0) / length) if length > 1e-6 else (0.0, -1.0)
        big, hollow = name == selected, name == "second"
        size = 17 if big else 14
        back = (x0 - ux * 8, y0 - uy * 8)
        c.create_polygon(x0 + ux * size, y0 + uy * size, back[0] - uy * 7, back[1] + ux * 7,
                         x0 - ux * 3, y0 - uy * 3, back[0] + uy * 7, back[1] - ux * 7, fill="#ffffff" if hollow else red,
                         outline=theme.PALETTE["text"] if big else red if hollow else "#ffffff",
                         width=2 if big or hollow else 1.5, tags=(*tags, name))
        c.create_text(x0 + 10 * side, y0 + 10 * below, anchor=("n" if below > 0 else "s") + ("w" if side > 0 else "e"),
                      text=label, fill=red, font=(theme.FAMILY, 9, "bold"), tags=(*tags, name))


def _fits(data, offset):
    """Whether the traffic block at ``offset`` of ``data`` takes a schedule (relocate's ``fits``)."""
    def check(schedule):
        try:
            write_waves(data, offset, schedule)
        except ValueError:
            return False
        return True
    return check


@dataclass(frozen=True)
class LevelMove:
    """What "Move the whole level" did to an event: the junction or road spot it went to last
    (``to``, its label, and ``place``, the junction dict: the level's centre now), the movers of
    every move in order, the traffic waves from before the first move (Undo all puts them back),
    the camera rail of the last move (the export lays the intro and score cameras along the car's
    road there, resources/camera_paths.follow_rail) and ``track``, the track the level went to
    when it is no longer on its own (resources/track_transfer.py)."""
    to: str
    movers: tuple
    waves_before: object
    rail: tuple = None
    track: str = None
    place: dict = None


@dataclass(frozen=True)
class LevelChoices:
    """The answer to LevelDialog: what to remove from the level, and how its cameras go."""
    vehicles: bool = False
    pickups: bool = False
    ramps: bool = False
    cameras: str = ROAD


class LevelDialog(tk.Toplevel):
    """Asks what to keep of a level and, when it moves (``cameras``), how its cameras go there (``fitted``:
    its own paths can follow the road there). ``LevelDialog.ask(...)`` waits for the answer: LevelChoices, or
    None when cancelled."""

    def __init__(self, parent, text, counts, *, cameras=True, fitted=False):
        super().__init__(parent)
        self.choices = None
        self.title("Move the whole level" if cameras else "Clear the level")
        self.configure(background=theme.PALETTE["surface"])
        self.resizable(False, False)
        body = ttk.Frame(self, style="Card.TFrame", padding=18)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=text, style="Card.TLabel", wraplength=860 if cameras else 640, justify="left").pack(
            anchor="w")
        ttk.Label(body, text="Vehicles and pickups" if cameras else "What to remove", style="Section.TLabel").pack(
            anchor="w", pady=(14, 2))
        if cameras:
            ttk.Label(body, text="Everything goes with the level. Tick what you would rather remove, to build "
                                 "this place from zero:", style="CardMuted.TLabel").pack(anchor="w")
        self.remove = {}
        for name, more in (("vehicles", " (the waves stay, with no lanes)"), ("pickups", ""), ("ramps", "")):
            count = counts[name]
            label = f"Remove its {f'{count} {name}' if count != 1 else name[:-1]}{more}"
            self.remove[name] = tk.BooleanVar(self, value=False)
            ttk.Checkbutton(body, text=label if count else f"It has no {name}", variable=self.remove[name],
                            style="Card.TCheckbutton", state="normal" if count else "disabled",
                            command=self.changed).pack(anchor="w", pady=(2, 0))
        self.cameras = tk.StringVar(self, value=ROAD)
        if cameras:
            ttk.Label(body, text="Cameras (the intro and the score screen)", style="Section.TLabel").pack(
                anchor="w", pady=(14, 2))
            for value, label in ((ROAD, "Automatic: both fly along the car's road, a few units over it"),
                                 (OWN, "The level's own camera paths, fitted to the road there: as far beside it and as "
                                       "high over it as here" if fitted else
                                       "The level's own camera paths, moved and turned with it. Its car leaves its road "
                                       "before the crash, so\nthey cannot be fitted to the new one: they can go through "
                                       "buildings or the ground"),
                                 (DRAWN, "I choose: draw where each camera flies on the map, after the move")):
                ttk.Radiobutton(body, text=label, value=value, variable=self.cameras,
                                style="Card.TRadiobutton").pack(anchor="w", pady=(2, 0))
        buttons = ttk.Frame(body, style="Card.TFrame")
        buttons.pack(fill="x", pady=(18, 0))
        self.accept_button = ttk.Button(buttons, text="Move the level" if cameras else "Remove",
                                        style="Accent.TButton", command=self.accept)
        self.accept_button.pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.needs_choice = not cameras
        self.changed()

    def changed(self):
        ready = not self.needs_choice or any(var.get() for var in self.remove.values())
        self.accept_button.configure(state="normal" if ready else "disabled")

    def accept(self):
        self.choices = LevelChoices(**{name: var.get() for name, var in self.remove.items()},
                                    cameras=self.cameras.get())
        self.destroy()

    @classmethod
    def ask(cls, parent, text, counts, *, cameras=True, fitted=False):
        dialog = cls(parent, text, counts, cameras=cameras, fitted=fitted)
        theme.centre(dialog, parent)
        dialog.grab_set()
        dialog.accept_button.focus_set()
        dialog.wait_window()
        return dialog.choices


class StartTab(CameraTools):
    """Owns the start grid draft of the open event, and its cameras; the window stores it with the other edits."""

    def __init__(self, window, tabs):
        self.window = window
        self.event = None
        self.track = None
        self.initial = None
        self.grid = None
        self.copied_from = None
        self.selected = None
        self.placing = False
        self.view = None
        self._drag = None
        self._press = None          # where the button went down, until the mouse moves: a click, not a drag
        self._sources = {}
        self._junctions = {}
        self._junction_cache = {}
        self._own_cache = None
        self._section_cache = {}
        self._wall_cache = {}
        self._staged_cache = {}
        self._targets = {}
        self._spots = {}            # track -> road spots picked on its map (resources/relocate.road_spot)
        self.target_track = None    # the track the map shows to move the level to (None: its own now)
        self.picking_spot = False
        self.moved = None
        self.cleared = None         # the waves from before the vehicles were all removed, or None
        page = ttk.Frame(tabs, style="Card.TFrame", padding=12)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        tabs.add(page, text="Start and pickups")
        self.page = page
        self.help = ttk.Label(page, text=HELP, style="CardMuted.TLabel", wraplength=900, justify="left")
        self.help.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        page.bind("<Configure>", lambda e: self.help.configure(wraplength=max(300, e.width - 30)))
        split = ttk.Panedwindow(page, orient="horizontal")  # drag the gap to resize list and map
        split.grid(row=1, column=0, sticky="nsew")
        self.split = split
        left = ttk.Frame(split, style="Card.TFrame", padding=(0, 0, 8, 0))
        split.add(left, weight=2)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(left, columns=("what", "modes", "where"), show="headings", selectmode="browse",
                                 height=12)
        for key, label, width in (("what", "Item", 160), ("modes", "Shown in", 100), ("where", "Position", 110)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, minwidth=40, stretch=key != "modes")
        self.tree.tag_configure("hidden", foreground=theme.PALETTE["muted"])
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(left, command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.row_selected())
        self._notes = []            # the labels that wrap at the width of the column

        def buttons(row, *items):
            made = []
            for label, command, style in items:
                made.append(ttk.Button(row, text=label, command=command, style=style, width=-5))
                made[-1].pack(side="left", padx=(0, 6))
            return made

        def new_row(parent, number, **options):
            row = ttk.Frame(parent, style="Card.TFrame")
            row.grid(row=number, column=0, sticky="ew", pady=(6, 0), **options)
            return row

        self.place_button, *_ = buttons(
            new_row(left, 1, columnspan=2), ("Place on map", self.toggle_placing, "Accent.TButton"),
            ("Flip", self.flip, "Small.TButton"), ("Remove", self.remove, "Small.TButton"),
            ("Undo all", self.reset, "Small.TButton"))
        self.summary = tk.StringVar()
        self.note_label(left, textvariable=self.summary).grid(row=2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.warning = self.note_label(left, style="Warning.TLabel")
        self.warning.grid(row=3, column=0, columnspan=2, sticky="w", pady=(2, 0))
        # What to do with them, under the list: the pickups and ramps, moving the level, its cameras.
        self.tools = ttk.Notebook(left)
        self.tools.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.tools.bind("<<NotebookTabChanged>>", self._fit_tools)
        self.item_page, self.move_page, self.camera_page = (
            ttk.Frame(self.tools, style="Card.TFrame", padding=8) for _ in range(3))
        for tool, label in ((self.item_page, "Pickups and ramps"), (self.move_page, "Move level"),
                            (self.camera_page, "Cameras")):
            tool.columnconfigure(0, weight=1)
            self.tools.add(tool, text=label)

        kind_row = new_row(self.item_page, 0)
        self.item_name = tk.StringVar(value="Pickup")
        ttk.Label(kind_row, textvariable=self.item_name, style="Card.TLabel", width=6).pack(side="left")
        self.kind = ttk.Combobox(kind_row, state="readonly", width=15, values=sg.KINDS)
        self.kind.pack(side="left", padx=6)
        self.mode_vars, self.mode_boxes = {}, []
        for bit, name in MODE_NAMES.items():
            var = tk.BooleanVar(value=bit == sg.NORMAL_MODE)
            self.mode_vars[bit] = var
            self.mode_boxes.append(ttk.Checkbutton(kind_row, text=name, variable=var, style="Card.TCheckbutton"))
            self.mode_boxes[-1].pack(side="left")
        height_row = new_row(self.item_page, 1)
        ttk.Label(height_row, text="Height over road", style="Card.TLabel").pack(side="left")
        self.height = ttk.Entry(height_row, width=5)
        self.height.pack(side="left", padx=6)
        self.height.bind("<Return>", lambda _e: self.apply_item())
        _apply, *self.turn_buttons = buttons(
            height_row, ("Apply", self.apply_item, "Small.TButton"),
            (f"↶ {TURN}°", lambda: self.turn(-TURN), "Small.TButton"),
            (f"{TURN}° ↷", lambda: self.turn(TURN), "Small.TButton"))
        self.anywhere = tk.BooleanVar(value=False)
        ttk.Checkbutton(self.item_page, text="Place them anywhere, not only on a lane",
                        variable=self.anywhere, style="Card.TCheckbutton", command=self.show_hint).grid(
            row=2, column=0, sticky="w", pady=(6, 0))
        buttons(new_row(self.item_page, 3), ("+ Pickup", self.add_pickup, "Small.TButton"),
                ("+ Ramp", self.add_ramp, "Small.TButton"),
                ("Remove all vehicles, pickups…", self.clear_level, "Small.TButton"))
        self.item_note = self.note_label(self.item_page)
        self.item_note.grid(row=5, column=0, sticky="w", pady=(4, 0))
        copy_row = new_row(self.item_page, 4)
        ttk.Label(copy_row, text="Copy all from", style="Card.TLabel").pack(side="left")
        self.source = ttk.Combobox(copy_row, state="readonly", width=24)
        self.source.pack(side="left", padx=6)
        buttons(copy_row, ("Copy", self.copy_from, "Small.TButton"))

        self.note_label(self.move_page, text=MOVE_HELP).grid(row=0, column=0, sticky="w")
        track_row = new_row(self.move_page, 1)
        ttk.Label(track_row, text="Track", style="Card.TLabel", width=6).pack(side="left")
        self.track_choice = ttk.Combobox(track_row, state="readonly", width=42)
        self.track_choice.pack(side="left")
        self.track_choice.bind("<<ComboboxSelected>>", lambda _e: self.track_chosen())
        place_row = new_row(self.move_page, 2)
        ttk.Label(place_row, text="Place", style="Card.TLabel", width=6).pack(side="left")
        self.junction = ttk.Combobox(place_row, state="readonly", width=42)
        self.junction.pack(side="left")
        self.junction.bind("<<ComboboxSelected>>", lambda _e: self.junction_chosen())
        _move, self.spot_button = buttons(new_row(self.move_page, 3), ("Move level", self.move_level, "Accent.TButton"),
                                          ("Road spot", self.toggle_spot, "Small.TButton"))
        self.move_note = tk.StringVar()
        self.note_label(self.move_page, textvariable=self.move_note).grid(row=4, column=0, sticky="w", pady=(4, 0))

        self.build_camera_page(self.camera_page, buttons)
        left.bind("<Configure>", lambda e: [label.configure(wraplength=max(240, e.width - 40))
                                            for label in self._notes])
        right = ttk.Frame(split, style="Card.TFrame", padding=(8, 0, 0, 0))
        split.add(right, weight=5)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        bar = ttk.Frame(right, style="Card.TFrame")
        bar.grid(row=0, column=0, sticky="ew")
        self.hint = tk.StringVar(value=MAP_HINT)
        ttk.Button(bar, text="Fit", style="Small.TButton", width=-5, command=self.fit).pack(side="right")
        ttk.Label(bar, textvariable=self.hint, style="CardMuted.TLabel").pack(side="left")   # (last: it is cut first)
        self.canvas = tk.Canvas(right, background=theme.PALETTE["map_bg"], highlightthickness=1,
                                highlightbackground=theme.PALETTE["border"], height=360)
        self.canvas.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.canvas.bind("<ButtonPress-3>", lambda _e: self.undo_camera_point())
        self.canvas.bind("<MouseWheel>", self.zoom)

    def note_label(self, parent, style="CardMuted.TLabel", **options):
        """A label whose text wraps at the width of the left column."""
        label = ttk.Label(parent, style=style, wraplength=400, justify="left", **options)
        label.bind("<Configure>", self._fit_tools)
        self._notes.append(label)
        return label

    def _fit_tools(self, _event=None):
        """The open page of tools takes only the height it needs (a notebook takes that of its tallest page), and
        the list above it gets the rest."""
        self.tools.configure(height=self.tools.nametowidget(self.tools.select()).winfo_reqheight())

    # --- data -------------------------------------------------------------------

    def load(self, event, track, initial, grid=None, copied_from=None, moved=None, cameras=None, cleared=None):
        """Show ``event``; ``initial`` is its grid on disk, the rest the draft (what ``draft`` gives)."""
        self.event, self.track, self.initial = event, track, initial
        self.grid = grid if grid is not None else initial
        self.copied_from = copied_from
        self.moved = moved
        self.cameras = cameras
        self.cleared = cleared
        self._stop_drawing()
        self.show_cameras.set(moved is not None or cameras is not None)
        self.selected = ("start",) if self.grid is not None else None
        self.placing = False
        self.view = None
        self._sources = {}
        options = []
        if initial is not None and track is not None:
            own = initial.position
            for key, other in sorted(self.window.events.items(), key=lambda kv: self.window.numbers.get(kv[0], 0)):
                if other.key == event.key or other.track != event.track:
                    continue
                try:
                    theirs = sg.read_grid(track, other.bgd_stage_offset)
                except (ValueError, struct.error):
                    continue
                distance = math.dist(own, theirs.position)
                label = (f"Level {self.window.numbers.get(key, '?')} · {other.title.strip()} · "
                         f"{distance:.0f} units away")
                self._sources[label] = (key, theirs, distance)
                options.append(label)
        self.source.configure(values=options)
        self.source.set(options[0] if options else "")
        self.target_track = None
        self._stop_picking()
        self._fill_tracks()
        self._load_junctions()
        self.move_note.set(self.entry_note())
        self.refresh()

    def _fill_tracks(self):
        """The tracks "Move the whole level" offers: the one the level is on, then the others whose online
        race stage can hold it (no other edited level went there), first those without levels."""
        window, event = self.window, self.event
        self._targets = {}
        if event is not None:
            own = window.events.get(event.key, event).track
            taken = {draft[8].track for key, draft in getattr(window, "drafts", {}).items()
                     if key != event.key and len(draft) > 8 and draft[8] is not None and draft[8].track}
            levels = Counter(other.track for other in window.events.values())
            self._targets[f"{window.track_label(event.track)} (the level is on it)"] = None
            for track in sorted(getattr(window, "targets", ()), key=lambda name: levels[name] > 0):
                if track not in (event.track, own) and track not in taken:
                    count = levels[track]
                    has = f"{count} level{'s' if count > 1 else ''}" if count else "no levels"
                    if tt.one_player_only(track):
                        has += ", one player only"
                    self._targets[f"{window.track_label(track)} ({has})"] = track
        labels = list(self._targets)
        self.track_choice.configure(values=labels)
        self.track_choice.set(labels[0] if labels else "")

    def track_chosen(self):
        """Show the chosen track's junctions and roads, to move the level there."""
        self.target_track = self._targets.get(self.track_choice.get())
        self.view = None
        self._stop_picking()
        try:
            self._load_junctions()
        except (OSError, ValueError) as exc:
            self.window.status.set(f"The roads of that track cannot be read: {exc}")
        self.move_note.set(self.entry_note())
        self.draw()

    def junction_chosen(self):
        place = self._junctions.get(self.junction.get())
        if self.target_track is not None:
            self.view = None   # the map of another track follows the chosen place
        elif place is not None and not self._in_view(place["centre"]):
            self.view = self._around([*self._points(), place["centre"]])   # the level and the chosen place
        self.move_note.set(self.entry_note())
        self.draw()

    def entry_note(self):
        """Which road the car would drive in on at the chosen junction, or why it cannot."""
        target = self._junctions.get(self.junction.get())
        roads = getattr(self.window, "roads", None)
        if self.grid is None or target is None or not roads:
            return ""
        problem = self._transfer_problem()
        if problem:
            return "⚠ " + problem
        old = self._own_place()
        if old is None:
            return ""
        if self.target_track is None and math.dist(old["centre"], target["centre"]) < 1.0:
            return "The level is at this junction now."
        try:
            entries = rl.entry_roads(self.grid, roads, old, target, self.sections(self.target_track),
                                     new_roads=self._map_roads() if self.target_track else None,
                                     walls=self.walls(self.target_track))
        except ValueError as exc:
            return str(exc)
        if not entries:
            return "No road leads into this place from far enough away for the start."
        good = [entry for entry in entries if entry[2] and entry[3]]
        if not good:
            return "⚠ " + (rl.WALLS if any(entry[2] for entry in entries) else rl.BARRIER)
        road = max(good, key=lambda entry: entry[1])[0]
        wrong = sum(1 for entry in entries if not entry[2])
        walled = sum(1 for entry in entries if entry[2] and not entry[3])
        return (f"The car will drive in on road P{road}." +
                (f" {wrong} other road{'s' if wrong > 1 else ''} cannot be used: from there {rl.AGAINST}."
                 if wrong else "") +
                (f" {walled} other road{'s' if walled > 1 else ''} cannot be used: {rl.WALLED}." if walled else "") +
                ("" if self.walls(self.target_track) else
                 " ⚠ The game's walls could not be read for this track, so they were not checked.") +
                (" ⚠ Another track: experimental, NOT VALIDATED (see Move level)." if self.target_track else "") +
                (f" {ONE_PLAYER}" if self.target_track and tt.one_player_only(self.target_track) else ""))

    def sections(self, track=None):
        """The streaming sections of ``track`` (by default the level's track; None when STREAMED.DAT is missing)."""
        event, game = self.event, getattr(self.window, "game", None)
        if event is None or game is None:
            return None
        name = track or event.track
        if name not in self._section_cache:
            try:
                self._section_cache[name] = ss.read_sections(ss.streamed_path(game, name).read_bytes())
            except (OSError, ValueError, struct.error):
                self._section_cache[name] = None
        return self._section_cache[name]

    def walls(self, track=None):
        """The game's walls on ``track`` (resources/track_walls.py; by default the level's track; None when
        its corridor table cannot be read)."""
        event, game = self.event, getattr(self.window, "game", None)
        if event is None or game is None:
            return None
        name = track or event.track
        if name not in self._wall_cache:
            try:
                self._wall_cache[name] = tw.read_walls(bgd_path(game, name).read_bytes())
            except (OSError, ValueError, struct.error):
                self._wall_cache[name] = None
        return self._wall_cache[name]

    def _map_roads(self):
        """The roads of the track the map shows."""
        if self.target_track is None:
            return getattr(self.window, "roads", None) or {}
        return self.window.roads_of(self.target_track)

    def _places(self, track=None):
        """(junctions, its levels' spots) of ``track`` (None: the track the level is on)."""
        roads = (getattr(self.window, "roads", None) or {}) if track is None else self.window.roads_of(track)
        name = self.event.track if track is None else track
        key = (name, id(roads))
        if key not in self._junction_cache:
            same_track = [e for e in self.window.events.values() if e.track == name]
            try:
                found = jn.find_junctions(roads)
                if track is None:
                    spots = jn.event_spots(self.track, same_track)
                elif same_track:   # another track's own levels, as they are on disk
                    spots = jn.event_spots(bgd_path(self.window.game, name).read_bytes(), same_track)
                else:
                    spots = []
            except (OSError, ValueError, struct.error, KeyError):
                found, spots = [], []
            self._junction_cache[key] = (found, spots)
        return self._junction_cache[key]

    def _load_junctions(self, select=None):
        """The junctions of the shown track for "Move the whole level to", free ones first, after the
        road spots picked on it (``select``: the place to choose)."""
        self._junctions = {}
        event, track = self.event, self.track
        roads = self._map_roads() if event is not None else {}
        if event is None or track is None or not roads.get("paths"):
            self.junction.configure(values=())
            self.junction.set("")
            return
        found, spots = self._places(self.target_track)
        others = [s for s in spots if s[0] != event.key]
        junctions = jn.mark_used([dict(j) for j in found], others)
        picked = jn.mark_used([dict(s) for s in self._spots.get(self.target_track or event.track, [])], others)

        def state(place):
            if place["used_by"]:
                return "used by level " + ", ".join(str(self.window.numbers.get(k, "?")) for k in place["used_by"])
            return "free" + (f", {place['nearest']:.0f} units from other levels" if math.isfinite(place["nearest"])
                             else "")

        labels = []
        for spot in reversed(picked):
            label = f"{spot['label']} · road spot on P{spot['road']} · {len(spot['paths'])} roads · {state(spot)}"
            self._junctions[label] = spot
            labels.append(label)
        for index, junction in sorted(enumerate(junctions), key=lambda kv: (bool(kv[1]["used_by"]),
                                                                         -len(kv[1]["paths"]))):
            label = f"J{index} · {len(junction['paths'])} roads · {state(junction)}"
            junction["label"] = f"J{index}"
            self._junctions[label] = junction
            labels.append(label)
        self.junction.configure(values=labels)
        chosen = next((label for label, place in self._junctions.items() if place.get("label") == select), None)
        self.junction.set(chosen or (labels[0] if labels else ""))

    def _staged(self, track):
        """``track``'s file with the level in it, as the level is on disk, and the host stage (cached)."""
        original = self.window.events.get(self.event.key, self.event)
        key = (original.key, track)
        if key not in self._staged_cache:
            self._staged_cache[key] = tt.staged_track(self.window.game, original, track)
        return self._staged_cache[key]

    def _transfer_problem(self):
        """Why the level cannot go to the chosen other track, or None."""
        if self.target_track is None:
            return None
        window = self.window
        if window.schedule is None:
            return window.wave_error or "This event's traffic waves cannot be edited."
        try:
            self._staged(self.target_track)
        except (OSError, ValueError, struct.error) as exc:
            return str(exc)
        return None

    def clear(self):
        self.load(None, None, None)

    def draft(self):
        return self.grid, self.copied_from, self.moved, self.cameras, self.cleared

    @property
    def moved_to(self):
        """The junction "Move the whole level" took the level to last, or None."""
        return self.moved.to if self.moved is not None else None

    def _set(self, grid, message=None):
        try:
            sg.validate(grid)
        except ValueError as exc:
            self.window.status.set(str(exc))
            return False
        self.grid = grid
        self.refresh()
        if message:
            self.window.status.set(message + " Build an ISO copy to play it.")
        return True

    # --- list and summary -------------------------------------------------------

    def refresh(self):
        tree = self.tree
        tree.delete(*tree.get_children())
        grid = self.grid
        if grid is None:
            self.summary.set("Open an event to see its start, pickups and ramps." if self.event is None else
                             "This event's start grid is not in the researched layout.")
            self.warning.configure(text="")
            self.refresh_cameras()
            self.draw()
            return
        tree.insert("", "end", iid="start", values=("Start (player's car)", "all", self._where(grid.position)))
        if grid.second is not None:
            tree.insert("", "end", iid="second", values=("Second player's car", _modes_text(TWO_PLAYERS),
                                                         self._where(grid.second.position)))
        for index, pickup in enumerate(grid.pickups):
            tags = () if pickup.modes & sg.NORMAL_MODE else ("hidden",)
            tree.insert("", "end", iid=f"pickup:{index}", tags=tags,
                        values=(f"Pickup · {pickup.label}", _modes_text(pickup.modes), self._where(pickup.position)))
        for index, ramp in enumerate(grid.ramps):
            tree.insert("", "end", iid=f"ramp:{index}",
                        values=(f"Ramp · {ramp.label.lower()}", "all", self._where(ramp.position)))
        for iid, values in self.camera_rows():
            tree.insert("", "end", iid=iid, values=values)
        iid = self._iid(self.selected)
        if iid and tree.exists(iid):
            tree.selection_set(iid)
            tree.see(iid)
        self._show_item_fields()
        self.refresh_cameras()
        normal = len(grid.in_mode(sg.NORMAL_MODE))
        self.summary.set(f"{normal} pickups in a normal Crash ({len(grid.pickups)} in all modes) · "
                         f"{len(grid.ramps)} ramp{'' if len(grid.ramps) == 1 else 's'}" +
                         (f" · start grid copied from level {self.window.numbers.get(self.copied_from, '?')}"
                          if self.copied_from else ""))
        moved = math.dist(grid.position, self.initial.position) if self.initial is not None else 0.0
        if self.moved_to and self.moved.track:
            text = (f"⚠ The whole level was moved to {self.moved_to} on {self.window.track_label(self.moved.track)}: "
                    "experimental, NOT VALIDATED (it takes the place of that track's online single-race stage). "
                    "Play it to check.")
        elif self.moved_to:
            text = f"⚠ The whole level was moved to {self.moved_to}, with its traffic. Play it to check."
        elif moved > FAR_START:
            text = (f"⚠ The start is {moved:.0f} units from this event's own start. The car and the pickups go "
                    "there, but the traffic waves stay where they are: give the lanes near the new start some "
                    "traffic (Traffic waves tab), or use Move level.")
        else:
            text = ""
        alone = tt.one_player_only(self.event.track)
        if alone:
            text += ("\n" if text else "") + "⚠ " + ONE_PLAYER
        wrong = () if alone else second_start.check(grid, getattr(self.window, "roads", None), self.window.schedule,
                                                    self.walls() if grid.second is not None else None)
        if wrong:
            text += ("\n" if text else "") + (f"⚠ The second player's car would start {' and '.join(wrong)}. Select it "
                                              "in the list and place it on another lane.")
        self.warning.configure(text=text)
        (self.warning.grid if text else self.warning.grid_remove)()
        self.draw()

    @staticmethod
    def _where(position):
        return f"{position[0]:.0f}, {position[1]:.0f}, {position[2]:.0f}"

    @staticmethod
    def _iid(selected):
        if not selected:
            return None
        return selected[0] if selected[0] in CARS else f"{selected[0]}:{selected[1]}"

    @staticmethod
    def _item(iid):
        """What the row or the map item ``iid`` is, as ``selected`` holds it."""
        kind, _, index = iid.partition(":")
        return (kind,) if kind in CARS else (kind, int(index))

    def row_selected(self):
        rows = self.tree.selection()
        if not rows:
            return
        self.selected = self._item(rows[0])
        self._show_item_fields()
        self.draw()

    def _chosen(self):
        """The selected pickup or ramp, or None."""
        kind, index = (self.selected or ("start",))[0], (self.selected or ("start",))[-1]
        if self.grid is None or kind not in ITEMS:
            return None
        items = self.grid.pickups if kind == "pickup" else self.grid.ramps
        return items[index] if index < len(items) else None

    def _show_item_fields(self):
        """The fields of the selected pickup, ramp or camera point, in the page that has them."""
        self.show_point_fields()
        item = self._chosen()
        if self.selected and self.selected[0] in CAMERA_NAMES:
            self.tools.select(self.camera_page)
        elif item is not None:
            self.tools.select(self.item_page)
        ramp = isinstance(item, sg.Ramp)
        self.item_name.set("Ramp" if ramp else "Pickup")
        self.kind.configure(values=sg.RAMP_KINDS if ramp else sg.KINDS)
        for box in self.mode_boxes:
            box.state(["disabled" if ramp else "!disabled"])      # (every mode has the ramps)
        for button in self.turn_buttons:
            button.state(["!disabled" if ramp else "disabled"])
        if ramp:
            self.kind.set(item.label if item.label in sg.RAMP_KINDS else "")
        elif item is not None:
            self.kind.set(sg.KINDS[item.kind])
            for bit, var in self.mode_vars.items():
                var.set(bool(item.modes & bit))
        elif self.kind.get() not in sg.KINDS:
            self.kind.set("")
        self.height.delete(0, "end")
        self.height.insert(0, self._height_text(item))
        note = "" if item is None else self._about(item)
        self.item_note.configure(text=note)
        (self.item_note.grid if note else self.item_note.grid_remove)()

    # --- height -------------------------------------------------------------------

    def height_of(self, item):
        """How high a pickup or a ramp is over the road below it; None without roads."""
        return height_over_road(self._paths(), item.position, 1.0 if isinstance(item, sg.Pickup) else -sg.LOWEST)

    def _height_text(self, item):
        height = None if item is None else self.height_of(item)
        return "" if height is None else f"{height:.1f}".replace("-0.0", "0.0")

    def _kept_height(self, item):
        """The height over the road that a pickup or a ramp takes along to a new place: its own, or the usual one
        when that one says nothing (its road is far below, say)."""
        height, ramp = self.height_of(item), isinstance(item, sg.Ramp)
        if (height is None or not sg.LOWEST <= height <= sg.HIGHEST
                or ramp and abs(height) < rl.ON_ROAD_HEIGHT):
            return 0.0 if ramp else sg.PICKUP_HEIGHT
        return height

    def _about(self, item):
        """What a pickup or a ramp does where it is."""
        height, walls = self.height_of(item) or 0.0, self.walls()
        closed = walls is not None and not walls.open_at(item.position)
        if isinstance(item, sg.Ramp):
            length, width, left, right = item.size
            text = f"{length:g} units long and {width:g} wide; it rises " + (
                f"{left:g}." if left == right else f"{left:g} on its left side and {right:g} on its right.")
            if height >= 1.0:
                text += (" ⚠ In the air it stops nobody: a car drives under it, and only a car that comes down on it "
                         "(after another ramp, say) drives on it.")
            return text + (" ⚠ The game's walls keep the cars away from this place." if closed else "")
        text = ("A car gets it only in a jump: off the tall ramp at 53 mph it rises about 4 units."
                if height > rl.LOW_PICKUP else "")
        return text + (" " if text and closed else "") + (
            "This place is outside the roads the game leaves open: a car gets there only by flying." if closed else "")

    # --- edits --------------------------------------------------------------------

    def _with_item(self, item):
        """The start grid with ``item`` in the place of the selected pickup or ramp."""
        kind, index = self.selected
        name = f"{kind}s"
        items = list(getattr(self.grid, name))
        items[index] = item
        return replace(self.grid, **{name: tuple(items)})

    def apply_item(self):
        """Give the selected pickup or ramp the kind, the modes and the height of the fields."""
        item, status = self._chosen(), self.window.status
        if item is None:
            status.set("Select a pickup or a ramp first.")
            return
        name, names = self.selected[0], sg.RAMP_KINDS if isinstance(item, sg.Ramp) else sg.KINDS
        if self.kind.get() not in names:
            status.set(f"Choose the {name} type.")
            return
        kind = names.index(self.kind.get())
        if name == "ramp":
            new = replace(item, variant=kind)
        else:
            modes = sum(bit for bit, var in self.mode_vars.items() if var.get())
            if not modes:
                status.set("Tick at least one Crash mode for the pickup.")
                return
            new = replace(item, kind=kind, modes=modes)
        text, now = self.height.get().strip(), self.height_of(item)
        if text != self._height_text(item):
            if now is None:
                status.set("The roads of this track could not be read, so a height over them says nothing.")
                return
            try:
                height = float(text.replace(",", "."))
            except ValueError:
                height = math.nan
            if not sg.LOWEST <= height <= sg.HIGHEST:
                status.set(f"The height over the road is a number from {sg.LOWEST:g} to {sg.HIGHEST:g}.")
                return
            x, y, z = item.position
            new = replace(new, position=(x, y + height - now, z))
        text = self._height_text(new)
        what = new.label.lower() if name == "ramp" else new.label
        self._set(self._with_item(new), f"{name.title()} {self.selected[1] + 1} is now {what}"
                                        + (f", {text} units over the road." if text else "."))

    def turn(self, degrees):
        """Turn the selected ramp on its spot (to the right on the map for positive ``degrees``)."""
        ramp = self._chosen()
        if not isinstance(ramp, sg.Ramp):
            self.window.status.set("Select a ramp to turn it.")
            return
        self._set(self._with_item(sg.turn_ramp(ramp, degrees)),
                  f"Ramp {self.selected[1] + 1} turned {abs(degrees)}° to the {'right' if degrees > 0 else 'left'}.")

    def toggle_placing(self):
        if self.grid is None or not self.selected:
            self.window.status.set("Select a car, a pickup or a ramp first.")
            return
        if self.target_track is not None:   # items go on the roads of the track the level is on
            self.track_choice.set(next(iter(self._targets), ""))
            self.track_chosen()
        self._stop_picking()
        self._stop_drawing()
        self.placing = not self.placing
        self.show_hint()
        self.canvas.configure(cursor="crosshair" if self.placing else "")

    def _free(self):
        """Whether the selected item goes where the map is clicked, not on the nearest road."""
        return bool(self.selected) and (self.selected[0] in CAMERA_NAMES
                                        or self.selected[0] in ITEMS and self.anywhere.get())

    def show_hint(self):
        """Say what a click on the map does while an item is being placed."""
        if self.placing:
            where = "the map" if self._free() else "a road"
            self.hint.set(f"Click {where} to place the selected item (click Place on map again to cancel)")
        elif self.drawing is None and not self.picking_spot:
            self.hint.set(MAP_HINT)

    def _beside(self, grid):
        """``grid`` with the second player's car beside the first, on the best lane there."""
        place = None if grid.second is None else second_start.find(grid, getattr(self.window, "roads", None),
                                                                   self.window.schedule, self.walls())
        return grid if place is None else replace(grid, second=place.car)

    def place_at(self, point, direction):
        """Move the selected item to ``point``, on a road or (a pickup or a ramp, ``anywhere``) beside it at its
        height; ``direction`` is the road's direction there. A pickup and a ramp keep their height over the road."""
        grid, selected, where = self.grid, self.selected, self._where(point)
        if grid is None or not selected:
            return False
        if selected[0] in CARS:
            if sum(a * b for a, b in zip(direction, grid.at)) < 0:
                direction = tuple(-v for v in direction)
            if selected[0] == "start":
                new = self._beside(sg.place_start(grid, point, direction, self.sections()))
                what = "The start" + (", with the second player's car beside it," if new.second is not None else "")
            else:
                new, what = sg.place_second(grid, point, direction), "The second player's car"
        else:
            old = self._chosen()
            height = self._kept_height(old)
            if selected[0] == "pickup":
                item, usual = sg.place_pickup(old, point, height), sg.PICKUP_HEIGHT
            else:
                heading = (old.at[0], old.at[2]) if self.anywhere.get() else None      # (it keeps its angle there)
                if sum(a * b for a, b in zip(direction, old.at)) < 0:
                    direction = tuple(-v for v in direction)
                item, usual = sg.place_ramp(old, point, direction, heading=heading, height=height), 0.0
            new, what = self._with_item(item), f"{selected[0].title()} {selected[1] + 1}"
            if abs(height - usual) >= 0.5:
                where += f", {height:.1f} units over the road"
        self._stop_placing()
        return self._set(new, f"{what} moved to {where}.")

    def _stop_placing(self):
        if self.placing:
            self.placing = False
            self._map_idle()

    def _map_idle(self):
        """The map back to its usual clicks."""
        self.canvas.configure(cursor="")
        self.hint.set(MAP_HINT)

    def flip(self):
        grid, selected = self.grid, self.selected
        if grid is None or not selected or selected[0] not in (*CARS, "ramp"):
            self.window.status.set("Select a car or a ramp to turn it around.")
            return
        if selected[0] == "start":
            self._set(self._beside(sg.turn_around(grid)), "The car now starts facing the other way.")
        elif selected[0] == "second":
            self._set(sg.place_second(grid, grid.second.position, tuple(-v for v in grid.second.at)),
                      "The second player's car now starts facing the other way.")
        else:
            ramp = self._chosen()
            ramp = replace(ramp, right=tuple(-v for v in ramp.right), at=tuple(-v for v in ramp.at))
            self._set(self._with_item(ramp), f"Ramp {selected[1] + 1} turned around.")

    def _ahead(self, distance=40.0):
        """Where a new item goes until it is placed: (point ahead of the car at the road's height, the road's
        direction there)."""
        x, _y, z = (self.grid.position[k] + self.grid.at[k] * distance for k in range(3))
        _gap, (_x, height, _z), direction = self._road_near((x, 0.0, z))
        return (x, height, z), direction

    def _click_where(self):
        return f"Click {'the map' if self.anywhere.get() else 'a road'} to place it."

    def add_pickup(self):
        grid = self.grid
        if grid is None:
            return
        if self.selected and self.selected[0] == "pickup":
            pickup = grid.pickups[self.selected[1]]
        else:
            pickup = sg.place_pickup(sg.Pickup(0, sg.NORMAL_MODE, (0.0, 0.0, 0.0)), self._ahead()[0])
        if self._set(replace(grid, pickups=grid.pickups + (pickup,)),
                     f"Pickup added ({pickup.label}). {self._click_where()}"):
            self.selected = ("pickup", len(self.grid.pickups) - 1)
            self.refresh()
            self.placing = False
            self.toggle_placing()

    def add_ramp(self):
        grid = self.grid
        if grid is None:
            return
        if self.selected and self.selected[0] == "ramp":
            ramp = grid.ramps[self.selected[1]]
        else:
            ramp = sg.place_ramp(sg.Ramp(grid.right, grid.up, grid.at, grid.position, 0), *self._ahead(),
                                 heading=(grid.at[0], grid.at[2]))
        if self._set(replace(grid, ramps=grid.ramps + (ramp,)),
                     f"Ramp added ({ramp.label.lower()}). {self._click_where()}"):
            self.selected = ("ramp", len(self.grid.ramps) - 1)
            self.refresh()
            self.placing = False
            self.toggle_placing()

    def remove(self):
        grid, selected = self.grid, self.selected
        if grid is None or not selected or selected[0] in CARS:
            self.window.status.set("Select a pickup, a ramp or a camera point to remove (the cars cannot be removed).")
            return
        if selected[0] in CAMERA_NAMES:
            self.remove_camera_point()
            return
        if selected[0] == "pickup":
            items = list(grid.pickups)
            del items[selected[1]]
            new = replace(grid, pickups=tuple(items))
        else:
            items = list(grid.ramps)
            del items[selected[1]]
            new = replace(grid, ramps=tuple(items))
        if self._set(new, f"{selected[0].title()} {selected[1] + 1} removed."):
            self.selected = ("start",)
            self.refresh()

    def copy_from(self):
        choice = self._sources.get(self.source.get())
        if choice is None or self.grid is None:
            self.window.status.set("Choose an event of the same track to copy from.")
            return
        key, theirs, distance = choice
        name = self.source.get().split(" · ")
        if not messagebox.askyesno(
                "Copy start, pickups and ramps",
                f"Replace this event's start, pickups and ramps with those of {' · '.join(name[:2])}?\n\n"
                "The car will start there and the pickups will be that event's. The traffic waves do not "
                "change. Undo all brings the original back.", parent=self.page):
            return
        self.copied_from = key
        self.view = None
        self._set(theirs, f"Start, pickups and ramps copied from level {self.window.numbers.get(key, '?')} "
                          f"({distance:.0f} units away).")

    def _own_place(self):
        """The place the level is built around: where the last move took it, else the junction of its track,
        or the spot of a road, where its car, its traffic and its pickups meet (relocate.own_place)."""
        if self.moved is not None and self.moved.place is not None:
            return self.moved.place
        window, schedule = self.window, self.cleared or self.window.schedule   # (a cleared level: what it had)
        key = (self.grid, id(schedule), self.target_track, id(self._junctions))
        if self._own_cache is not None and self._own_cache[0] == key:
            return self._own_cache[1]
        if self.target_track is None:
            junctions = [j for j in self._junctions.values() if not j.get("spot")]
        else:
            junctions = [dict(j, label=f"J{index}") for index, j in enumerate(self._places()[0])]
        grid = self.grid if self.grid.pickups or self.initial is None else replace(self.grid,
                                                                                   pickups=self.initial.pickups)
        place = rl.own_place(schedule, grid, getattr(window, "roads", None), junctions,
                             crash_centre(self.grid, None, self.initial))
        if place is not None and place.get("spot"):
            place = dict(place, label=f"its crash area on road P{place['road']}")
        self._own_cache = (key, place)
        return place

    def move_level(self):
        """Move the start, pickups, ramps and traffic waves to another junction or road spot, of this
        track or of the chosen one."""
        window = self.window
        target = self._junctions.get(self.junction.get())
        if self.grid is None or target is None:
            self.window.status.set("Choose a junction or a road spot first.")
            return
        if window.schedule is None:
            self.window.status.set(window.wave_error or "This event's traffic waves cannot be edited.")
            return
        new_track = self.target_track
        alone = tt.one_player_only(new_track or self.event.track)
        problem = self._transfer_problem()
        if problem:
            self.window.status.set(problem)
            return
        old = self._own_place()
        if old is None:
            self.window.status.set("The level's own place was not found on its track.")
            return
        if new_track is None and math.dist(old["centre"], target["centre"]) < 1.0:
            self.window.status.set("The level is already at that junction.")
            return
        try:
            if new_track is None:
                here = getattr(window, "track_draft", None) or window.track_bytes
                plan = rl.relocate(window.schedule, self.grid, window.roads, old, target, sections=self.sections(),
                                   fits=_fits(here, window.event.event_offset), walls=self.walls(),
                                   two_players=not alone)
            else:
                staged, host = self._staged(new_track)
                plan = rl.relocate(window.schedule, self.grid, window.roads, old, target,
                                   sections=self.sections(new_track), new_roads=window.roads_of(new_track),
                                   new_schedule=read_waves(staged, host.block),
                                   fits=_fits(window.with_models(staged, host.block), host.block),
                                   walls=self.walls(new_track), two_players=not alone)
        except ValueError as exc:
            self.window.status.set(str(exc))
            return
        before = sum(len(l.vehicles) for w in window.schedule.waves for l in w.lanes)
        after = sum(len(l.vehicles) for w in plan.schedule.waves for l in w.lanes)
        where = target["label"] if new_track is None else f"{target['label']} on {window.track_label(new_track)}"
        summary = (f"Move the level from {old['label']} to {where}?\n\n" +
                   "\n".join([*plan.notes, *([ONE_PLAYER] if alone else [])]) +
                   (f"\n{after} of {before} vehicles are kept.\n\n" if before else "\nThe level has no vehicles.\n\n") +
                   (OTHER_TRACK + " Play it." if new_track else
                    "The other tables of the event stay where they were (their purpose is unknown), so this is "
                    "experimental: play it."))
        choices = LevelDialog.ask(self.page, summary, {"vehicles": after, "pickups": len(plan.grid.pickups),
                                                       "ramps": len(plan.grid.ramps)},
                                  fitted=bool(getattr(plan.mover, "rails", None)))
        if choices is None:
            return
        plan, removed = self._cleared(plan, choices)
        previous = self.grid
        schedule_before = window.schedule
        last = self.moved
        if new_track is not None:
            try:
                window.show_level_on(new_track)   # the waves are checked in the block that will hold them there
            except (OSError, ValueError, struct.error) as exc:
                window.show_level_on(last.track if last else None)
                window.status.set(f"The level cannot go to {new_track}: {exc}")
                return
            self.event, self.track = window.event, window.track_bytes
        self.grid = plan.grid  # first, so the waves map draws the new start
        done = (f"Level moved to {where}" + (f", without its {removed}. " if removed else ": ") +
                ("Give it traffic in Traffic waves." if choices.vehicles or not after else
                 f"{after} of {before} vehicles kept. Build an ISO copy to play it."))
        if not window.commit_schedule(plan.schedule, "w0", done):
            if new_track is not None:
                window.show_level_on(last.track if last else None)
                self.event, self.track = window.event, window.track_bytes
            self.grid = previous
            return
        self.view = None
        # Each move starts from where the last one left the level; the cameras follow the road of the last one.
        self.moved = LevelMove(target["label"], (*(last.movers if last else ()), plan.mover),
                               last.waves_before if last else self.cleared or schedule_before, plan.rail,
                               new_track or (last.track if last else None), target)
        # A path drawn for the old place means nothing here: the cameras are chosen again with each move.
        self.cameras = None if choices.cameras == ROAD else Cameras(choices.cameras)
        self.cleared = None
        self.selected = ("start",)
        if new_track is not None:
            self.copied_from = None   # the level keeps its own start grid there
            self.load(self.event, self.track, self.initial, self.grid, None, self.moved, self.cameras)
        else:
            self._stop_drawing()
            self.show_cameras.set(True)
            self.refresh()
        if choices.cameras == DRAWN:
            self.toggle_drawing("intro")

    @staticmethod
    def _cleared(plan, choices):
        """(``plan`` without what ``choices`` removes, what that was as text)."""
        schedule, grid = plan.schedule, plan.grid
        if choices.vehicles:
            schedule = without_traffic(schedule)
        if choices.pickups:
            grid = replace(grid, pickups=())
        if choices.ramps:
            grid = replace(grid, ramps=())
        names = [name for name in ("vehicles", "pickups", "ramps") if getattr(choices, name)]
        text = " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
        return replace(plan, schedule=schedule, grid=grid), text

    def clear_level(self):
        """Remove every vehicle, pickup or ramp of the level at once, to build it from zero."""
        window = self.window
        if self.grid is None:
            window.status.set("Open an event first.")
            return
        schedule = window.schedule
        counts = {"vehicles": sum(len(l.vehicles) for w in schedule.waves for l in w.lanes) if schedule else 0,
                  "pickups": len(self.grid.pickups), "ramps": len(self.grid.ramps)}
        choices = LevelDialog.ask(self.page, "Build this level from zero? The car's start, the times of the waves and "
                                             "the loaded models stay. Undo all brings everything back.",
                                  counts, cameras=False)
        if choices is None:
            return
        plan, removed = self._cleared(rl.Plan(schedule, self.grid, {}, [], []), choices)
        if choices.vehicles:
            if not window.commit_schedule(plan.schedule, "w0", "Vehicles removed."):
                return
            if self.moved is None and self.cleared is None:   # (a moved level has the waves from before its move)
                self.cleared = schedule
        self.selected = ("start",)
        self._set(plan.grid, f"Removed: {removed}." + (" Give the level traffic in Traffic waves." if choices.vehicles
                                                       else ""))

    def reset(self):
        if self.initial is None:
            return
        self.copied_from = None
        self.cameras = None
        self._stop_drawing()
        self.selected = ("start",)
        self.view = None
        moved, self.moved = self.moved, None
        cleared, self.cleared = self.cleared, None
        if moved is None and cleared is not None:
            self.window.commit_schedule(cleared, "w0", "The vehicles are back.")
        if moved is not None:
            if moved.track:   # back to its own track first: its waves are checked in its own block there
                self.window.show_level_on(None)
                self.event, self.track = self.window.event, self.window.track_bytes
            # The move also changed the waves: put them back as they were before it.
            self.window.commit_schedule(moved.waves_before, "w0", "Traffic waves are back to before the move.")
            if moved.track:
                self.load(self.event, self.track, self.initial, self.initial, None, None)
        self._set(self.initial, "Start, pickups and ramps are back to the original.")

    # --- map --------------------------------------------------------------------

    def _points(self):
        grid = self.grid
        if grid is None:
            return []
        if self.target_track is not None:
            # Another track: around the chosen place, else the whole track.
            chosen = self._junctions.get(self.junction.get())
            if chosen is not None:
                x, y, z = chosen["centre"]
                return [(x - 250.0, y, z - 250.0), (x + 250.0, y, z + 250.0)]
            return [p for path in self._map_roads().get("paths", []) for p in path["center"][::8]]
        return ([car.position for car in (grid, grid.second) if car is not None]
                + [p.position for p in grid.pickups] + [r.position for r in grid.ramps]
                + [p.position for which in CAMERA_NAMES for p in self.camera_points(which)])

    def fit(self):
        self.view = None
        self.draw()

    @staticmethod
    def _around(points):
        """The map's view (centre x, centre z, span) that shows ``points``."""
        xs, zs = [p[0] for p in points], [p[2] for p in points]
        span = max(max(xs) - min(xs), max(zs) - min(zs), 160.0) * 1.25
        return (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2, span

    def _in_view(self, point, margin=20):
        frame = self._frame()
        if frame is None:
            return True
        x, y = frame[0](point)
        return (margin <= x <= self.canvas.winfo_width() - margin
                and margin <= y <= self.canvas.winfo_height() - margin)

    def _frame(self):
        c = self.canvas
        width, height = c.winfo_width(), c.winfo_height()
        points = self._points()
        if min(width, height) < 24 or not points:
            return None
        if self.view is None:
            self.view = self._around(points)
        cx, cz, span = self.view
        scale = min(width - 20, height - 20) / span

        def project(p):
            return width / 2 + across(p[0] - cx) * scale, height / 2 - (p[2] - cz) * scale

        return project, scale

    def map_point(self, px, py):
        """The world (x, z) under a point of the map."""
        frame = self._frame()
        if frame is None:
            return None
        (cx, cz, _span), scale = self.view, frame[1]
        return (cx + across(px - self.canvas.winfo_width() / 2) / scale,
                cz - (py - self.canvas.winfo_height() / 2) / scale)

    def draw(self):
        c = self.canvas
        c.delete("all")
        frame = self._frame()
        if frame is None:
            return
        project, scale = frame
        for path in self._map_roads().get("paths", []):
            coords = [v for p in path["center"] for v in project(p)]
            if len(coords) >= 4:
                c.create_line(*coords, fill="#c3ccd6", width=1)
        grid = self.grid
        chosen = self._junctions.get(self.junction.get())
        for junction in self._junctions.values():
            x, y = project(junction["centre"])
            colour = "#c3ccd6" if junction["used_by"] else theme.PALETTE["ok"]
            width = 3 if junction is chosen else 1.5
            if junction.get("spot"):   # a road spot: a diamond
                c.create_polygon(x, y - 12, x + 12, y, x, y + 12, x - 12, y, outline=colour, fill="",
                                 width=width, tags=("junction",))
            else:
                c.create_oval(x - 11, y - 11, x + 11, y + 11, outline=colour, width=width, tags=("junction",))
            c.create_text(x + 13, y - 11, anchor="w", text=junction["label"], fill=colour,
                          font=(theme.FAMILY, 8, "bold"), tags=("junction",))
        legend = ("rings: junctions, diamonds: road spots (green: no level there)" + (
            "   red arrow: start (hollow: the second player's)   circles: pickups (grey: not in a normal Crash)   "
            "triangles: ramps"
            if self.target_track is None else ""))
        if self.show_cameras.get() and self.target_track is None:
            legend += "\npurple: intro camera, teal: score camera (numbered squares: the points you drew)"
        wrap = max(200, c.winfo_width() - 16)
        legend = c.create_text(8, 8, anchor="nw", fill=theme.PALETTE["muted"], font=(theme.FAMILY, 8), text=legend,
                               width=wrap)
        marker = min(80, c.winfo_width() / 4)
        c.create_line(10, c.winfo_height() - 12, 10 + marker, c.winfo_height() - 12, fill=theme.PALETTE["muted"])
        c.create_text(10, c.winfo_height() - 16, anchor="sw", fill=theme.PALETTE["muted"], font=(theme.FAMILY, 8),
                      text=f"{marker / scale:.0f} units")
        if self.target_track is not None:
            # Another track: its roads and places only (the level's items are on the map of its own track).
            c.create_text(8, c.bbox(legend)[3] + 2, anchor="nw", width=wrap, fill=theme.PALETTE["warn"],
                          font=(theme.FAMILY, 9, "bold"),
                          text=f"{self.window.track_label(self.target_track)}: choose a junction or a road spot, "
                               "then Move level")
            return
        if self.show_cameras.get():
            self.draw_cameras(project)
        selected = self._iid(self.selected)
        for index, ramp in enumerate(grid.ramps):
            x, y = project(ramp.position)
            ax, az = ramp.at[0], ramp.at[2]
            length = math.hypot(ax, az) or 1.0
            ux, uy = across(ax) / length, -az / length
            big = f"ramp:{index}" == selected
            size = 11 if big else 8
            if ramp.size[0] * scale > 2 * size:      # (close enough to see how much of the road it takes)
                long, wide = ramp.size[0] / 2, ramp.size[1] / 2
                c.create_polygon(*(v for a, b in ((-1, -1), (-1, 1), (1, 1), (1, -1)) for v in project(
                    [ramp.position[k] + ramp.at[k] * long * a + ramp.right[k] * wide * b for k in range(3)])),
                    outline="#e9a03b", fill="", width=2 if big else 1.5, tags=("item", f"ramp:{index}"))
            c.create_polygon(x + ux * size, y + uy * size, x - ux * size - uy * size * 0.7,
                             y - uy * size + ux * size * 0.7, x - ux * size + uy * size * 0.7,
                             y - uy * size - ux * size * 0.7, fill="#e9a03b",
                             outline=theme.PALETTE["text"] if big else "#ffffff", width=2 if big else 1,
                             tags=("item", f"ramp:{index}"))
        for index, pickup in enumerate(grid.pickups):
            x, y = project(pickup.position)
            big = f"pickup:{index}" == selected
            radius = 9 if big else 7
            shown = pickup.modes & sg.NORMAL_MODE
            colour = KIND_COLOURS[pickup.kind] if shown else "#c3ccd6"
            c.create_oval(x - radius, y - radius, x + radius, y + radius, fill=colour,
                          outline=theme.PALETTE["text"] if big else "#ffffff", width=2 if big else 1,
                          tags=("item", f"pickup:{index}"))
            c.create_text(x, y, text=KIND_SHORT[pickup.kind], fill="#ffffff", font=(theme.FAMILY, 7, "bold"),
                          tags=("item", f"pickup:{index}"))
        draw_starts(c, project, (grid.position, grid.at),
                    None if grid.second is None else (grid.second.position, grid.second.at),
                    selected=selected, tags=("item",))

    def road_point(self, x, y):
        """(world point, unit road direction) of the road nearest to canvas (x, y), or None."""
        frame = self._frame()
        if frame is None:
            return None
        project, _scale = frame
        best = None
        for path in self._map_roads().get("paths", []):
            hit = nearest_on_line([project(p) for p in path["center"]], x, y)
            if hit is not None and (best is None or hit[0] < best[0]):
                best = (*hit, path["center"])
        if best is None or best[0] > 25:
            return None
        _gap, index, t, points = best
        a, b = points[index], points[index + 1]
        point = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
        direction = tuple(b[k] - a[k] for k in range(3))
        if math.sqrt(sum(v * v for v in direction)) < 1e-6:
            return None
        return point, direction

    def free_point(self, x, y):
        """(world point at the height of the road there, the road's direction) under canvas (x, y), on a road or
        not, or None."""
        at = self.map_point(x, y)
        if at is None:
            return None
        _gap, (_x, height, _z), direction = self._road_near((at[0], 0.0, at[1]))
        return (at[0], height, at[1]), direction

    def toggle_spot(self):
        """Pick a road spot on the map: the level can move to any point of a road, not only junctions."""
        if self.event is None or self.grid is None:
            return
        if self.picking_spot:
            self._stop_picking()
            return
        self._stop_placing()
        self._stop_drawing()
        self.picking_spot = True
        self.hint.set("Click a road: the level can move to that spot (click Road spot again to cancel)")
        self.canvas.configure(cursor="crosshair")

    def _stop_picking(self):
        if self.picking_spot:
            self.picking_spot = False
            self._map_idle()

    def add_spot(self, point):
        """Add the road spot nearest ``point`` to the places of the shown track and choose it."""
        try:
            spot = rl.road_spot(self._map_roads(), point)
        except ValueError as exc:
            self.window.status.set(str(exc))
            return None
        spots = self._spots.setdefault(self.target_track or self.event.track, [])
        spot["label"] = f"S{len(spots) + 1}"
        spots.append(spot)
        self._stop_picking()
        self._load_junctions(select=spot["label"])
        self.move_note.set(self.entry_note())
        self.draw()
        self.window.status.set(f"Road spot {spot['label']} on road P{spot['road']}: Move level takes the level there.")
        return spot

    def press(self, event):
        if self.picking_spot:
            found = self.road_point(event.x, event.y)
            if found is None:
                self.window.status.set("Click closer to a road.")
                return
            self.add_spot(found[0])
            return
        self._press = self._drag = (event.x, event.y)   # a click (release) unless the mouse moves (motion)
        if self.drawing is not None:
            return
        if self.placing and self.selected and self.selected[0] in CAMERA_NAMES:
            self._press = self._drag = None
            self.move_camera_point(event.x, event.y)
            return
        if self.placing:
            self._press = self._drag = None
            found = (self.free_point if self._free() else self.road_point)(event.x, event.y)
            if found is None:
                self.window.status.set("Click closer to a road" + (
                    ", or tick \"Place them anywhere\"." if self.selected[0] in ITEMS else "."))
                return
            self.place_at(*found)
            return
        hit = self.canvas.find_overlapping(event.x - PICK_RADIUS / 2, event.y - PICK_RADIUS / 2,
                                           event.x + PICK_RADIUS / 2, event.y + PICK_RADIUS / 2)
        for item in reversed(hit):
            tags = [t for t in self.canvas.gettags(item) if t != "item" and t != "current"]
            if tags and (tags[0] in CARS or ":" in tags[0]):
                self._press = self._drag = None
                self.selected = self._item(tags[0])
                self.refresh()
                return

    def release(self, event):
        press, self._press, self._drag = self._press, None, None
        if press is None:
            return
        if self.drawing is not None:
            self.add_camera_point(event.x, event.y)
        else:
            self.pick_place(event.x, event.y)

    def pick_place(self, px, py):
        """Choose the junction or road spot whose ring is under a click, as the list does."""
        frame = self._frame()
        if frame is None:
            return False
        near = []
        for label, place in self._junctions.items():
            x, y = frame[0](place["centre"])
            near.append((math.hypot(x - px, y - py), label))
        if not near or min(near)[0] > PICK_RADIUS:
            return False
        label = min(near)[1]
        self.tools.select(self.move_page)
        self.junction.set(label)
        self.move_note.set(self.entry_note())   # (the map stays where it is, unlike a choice in the list)
        self.draw()
        self.window.status.set(f"{self._junctions[label]['label']} chosen: Move level takes the level there.")
        return True

    def motion(self, event):
        if self._press is not None and math.dist(self._press, (event.x, event.y)) > 3:
            self._press = None
        if self._drag is None or self._press is not None or self.view is None:
            return
        frame = self._frame()
        if frame is None:
            return
        _, scale = frame
        dx, dy = event.x - self._drag[0], event.y - self._drag[1]
        cx, cz, span = self.view
        self.view = (cx - across(dx) / scale, cz + dy / scale, span)
        self._drag = (event.x, event.y)
        self.draw()

    def zoom(self, event):
        if self.view is None:
            return
        cx, cz, span = self.view
        factor = 0.8 if event.delta > 0 else 1.25
        self.view = (cx, cz, max(20.0, min(20000.0, span * factor)))
        self.draw()
