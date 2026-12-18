"""The "Start and pickups" tab: the car's start, the bonus pickups and the ramps of an event."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import math
import struct
import tkinter as tk
from tkinter import ttk

from tkinter import messagebox

from editor import theme
from resources import junctions as jn, relocate as rl
from resources import start_grid as sg
from resources import stream_sections as ss
from resources import track_transfer as tt
from resources import track_walls as tw
from resources.crash_events import bgd_path
from resources.traffic_waves import read_waves, write_waves

HELP = ("Where the car starts, the bonus pickups and the ramps of this event. Select a row, click "
        "\"Place on map\" and click a road: pickups float above it, the start and ramps face along "
        "it (Flip turns them around). Pickups in grey do not appear in a normal Crash. \"Move the whole "
        "level\" takes the start, pickups, ramps, traffic and the intro and score cameras to another junction "
        "(green rings: no level there) or to any spot of a road (\"Road spot\", then click the road), on this "
        "track or, experimentally, on another one, with or without levels of its own.")
# ASSUMPTION A-0001 (resources/track_transfer.py): the online single-race stage a moved level takes is not used
# offline. Only the offline single race on such a track was checked, so the editor says so wherever it offers it.
# ASSUMPTION A-0002 (resources/track_transfer.py): with the patched track lookup the Crash menus load the slot's track.
OTHER_TRACK = ("It takes the place of that track's online single-race stage, so a track takes one moved level (the "
               "levels it already has stay as they are), and the level leaves its own track (Undo all brings it "
               "back). The export also patches the game's "
               "executable so that Single Event loads the level's new track (its CRC stays the same, so PCSX2 "
               "patches and cheats for the game still apply). Experimental, NOT VALIDATED: the editor assumes "
               "offline play never loads that stage; only the offline single race on such a track was checked, so "
               "Road Rage, Burning Lap, Eliminator and the multiplayer modes there are untested.")
KIND_SHORT = ("B", "$", "$$", "$$$", "S", "x2", "x4", "G", "St")
KIND_COLOURS = ("#2e86de", "#2a9d8f", "#2a9d8f", "#2a9d8f", "#5d6b7b", "#e9a03b", "#d1495b", "#8e5bd0", "#5d6b7b")
MODE_NAMES = {1: "normal", 2: "A", 4: "B"}
FAR_START = 100.0   # beyond this the event's traffic is probably far from the car
PICK_RADIUS = 14    # pixels


def _modes_text(mask):
    return ", ".join(name for bit, name in MODE_NAMES.items() if mask & bit) or "none"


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


class StartTab:
    """Owns the start grid draft of the open event; the window stores it with the other edits."""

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
        self._sources = {}
        self._junctions = {}
        self._junction_cache = {}
        self._section_cache = {}
        self._wall_cache = {}
        self._staged_cache = {}
        self._targets = {}
        self._spots = {}            # track -> road spots picked on its map (resources/relocate.road_spot)
        self.target_track = None    # the track the map shows to move the level to (None: its own now)
        self.picking_spot = False
        self.moved = None
        page =ttk.Frame(tabs, style="Card.TFrame", padding=12)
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
        for key, label, width in (("what", "Item", 160), ("modes", "Shown in", 88), ("where", "Position", 110)):
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, minwidth=40, stretch=key != "modes")
        self.tree.tag_configure("hidden", foreground=theme.PALETTE["muted"])
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(left, command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.row_selected())
        kind_row = ttk.Frame(left, style="Card.TFrame")
        kind_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(kind_row, text="Pickup", style="Card.TLabel").pack(side="left")
        self.kind = ttk.Combobox(kind_row, state="readonly", width=15, values=sg.KINDS)
        self.kind.pack(side="left", padx=6)
        self.mode_vars = {}
        for bit, name in MODE_NAMES.items():
            var = tk.BooleanVar(value=bit == sg.NORMAL_MODE)
            self.mode_vars[bit] = var
            ttk.Checkbutton(kind_row, text=name, variable=var, style="Card.TCheckbutton").pack(side="left")
        ttk.Button(kind_row, text="Apply", style="Small.TButton", command=self.apply_pickup).pack(side="left",
                                                                                                padx=(6, 0))
        actions = ttk.Frame(left, style="Card.TFrame")
        actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self.place_button = ttk.Button(actions, text="Place on map", style="Accent.TButton",
                                       command=self.toggle_placing)
        self.place_button.pack(side="left")
        for text, command in (("Flip", self.flip), ("+ Pickup", self.add_pickup), ("+ Ramp", self.add_ramp),
                              ("Remove", self.remove)):
            ttk.Button(actions, text=text, style="Small.TButton", command=command).pack(side="left", padx=(6, 0))
        copy_row = ttk.Frame(left, style="Card.TFrame")
        copy_row.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(copy_row, text="Copy all from", style="Card.TLabel").pack(side="left")
        self.source = ttk.Combobox(copy_row, state="readonly", width=26)
        self.source.pack(side="left", padx=6)
        ttk.Button(copy_row, text="Copy", command=self.copy_from).pack(side="left")
        ttk.Button(copy_row, text="Undo all", command=self.reset).pack(side="left", padx=(6, 0))
        track_row = ttk.Frame(left, style="Card.TFrame")
        track_row.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Label(track_row, text="Move the whole level · track", style="Card.TLabel").pack(side="left")
        self.track_choice = ttk.Combobox(track_row, state="readonly", width=36)
        self.track_choice.pack(side="left", padx=6)
        self.track_choice.bind("<<ComboboxSelected>>", lambda _e: self.track_chosen())
        move_row = ttk.Frame(left, style="Card.TFrame")
        move_row.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        ttk.Label(move_row, text="to", style="Card.TLabel").pack(side="left")
        self.junction = ttk.Combobox(move_row, state="readonly", width=34)
        self.junction.pack(side="left", padx=6)
        self.junction.bind("<<ComboboxSelected>>", lambda _e: self.junction_chosen())
        self.spot_button = ttk.Button(move_row, text="Road spot", style="Small.TButton", command=self.toggle_spot)
        self.spot_button.pack(side="left")
        ttk.Button(move_row, text="Move level", style="Accent.TButton", command=self.move_level).pack(side="left",
                                                                                                   padx=(6, 0))
        self.move_note = tk.StringVar()
        ttk.Label(left, textvariable=self.move_note, style="CardMuted.TLabel", wraplength=420,
                  justify="left").grid(row=8, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self.summary = tk.StringVar()
        ttk.Label(left, textvariable=self.summary, style="CardMuted.TLabel", wraplength=420,
                  justify="left").grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.warning = ttk.Label(left, text="", style="Warning.TLabel", wraplength=420, justify="left")
        self.warning.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))
        right = ttk.Frame(split, style="Card.TFrame", padding=(8, 0, 0, 0))
        split.add(right, weight=5)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        bar = ttk.Frame(right, style="Card.TFrame")
        bar.grid(row=0, column=0, sticky="ew")
        self.hint = tk.StringVar(value="Wheel: zoom · drag: move · click an item to select it")
        ttk.Label(bar, textvariable=self.hint, style="CardMuted.TLabel").pack(side="left")
        ttk.Button(bar, text="Fit", style="Small.TButton", command=self.fit).pack(side="right")
        self.canvas = tk.Canvas(right, background=theme.PALETTE["map_bg"], highlightthickness=1,
                                highlightbackground=theme.PALETTE["border"], height=360)
        self.canvas.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        self.canvas.bind("<Configure>", lambda _: self.draw())
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", lambda _: setattr(self, "_drag", None))
        self.canvas.bind("<MouseWheel>", self.zoom)

    # --- data -------------------------------------------------------------------

    def load(self, event, track, initial, grid=None, copied_from=None, moved=None):
        """Show ``event``; ``initial`` is its grid on disk, ``grid``/``copied_from``/``moved`` the draft."""
        self.event, self.track, self.initial = event, track, initial
        self.grid = grid if grid is not None else initial
        self.copied_from = copied_from
        self.moved = moved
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
        if self.target_track is not None:
            self.view = None   # the map of another track follows the chosen place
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
        old = self._own_junction()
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
                (" ⚠ Another track: experimental, NOT VALIDATED (see Move level)." if self.target_track else ""))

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
        return self.grid, self.copied_from, self.moved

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
            self.draw()
            return
        tree.insert("", "end", iid="start", values=("Start (player's car)", "all", self._where(grid.position)))
        for index, pickup in enumerate(grid.pickups):
            tags = () if pickup.modes & sg.NORMAL_MODE else ("hidden",)
            tree.insert("", "end", iid=f"pickup:{index}", tags=tags,
                        values=(f"Pickup · {pickup.label}", _modes_text(pickup.modes), self._where(pickup.position)))
        for index, ramp in enumerate(grid.ramps):
            tree.insert("", "end", iid=f"ramp:{index}",
                        values=(f"Ramp (variant {ramp.variant})", "all", self._where(ramp.position)))
        iid = self._iid(self.selected)
        if iid and tree.exists(iid):
            tree.selection_set(iid)
            tree.see(iid)
        normal = len(grid.in_mode(sg.NORMAL_MODE))
        self.summary.set(f"{normal} pickups in a normal Crash ({len(grid.pickups)} in all modes, "
                         f"{sg.MAX_PICKUPS_PER_MODE} at most per mode) · {len(grid.ramps)} ramps "
                         f"({sg.MAX_RAMPS} at most)" + (" · start grid copied from level "
                                                       f"{self.window.numbers.get(self.copied_from, '?')}"
                                                       if self.copied_from else ""))
        moved = math.dist(grid.position, self.initial.position) if self.initial is not None else 0.0
        if self.moved_to and self.moved.track:
            text = (f"⚠ The whole level was moved to {self.moved_to} on {self.window.track_label(self.moved.track)}, "
                    f"with its traffic and its intro and score cameras. {OTHER_TRACK} Play it to check.")
        elif self.moved_to:
            text = (f"⚠ The whole level was moved to {self.moved_to}, with its traffic and its intro and score "
                    "cameras. The event's other tables stay at its old place (their purpose is unknown), so play "
                    "it to check.")
        elif moved > FAR_START:
            text = (f"⚠ The start is {moved:.0f} units from this event's own start. The car and the pickups go "
                    "there, but the traffic waves stay where they are: give the lanes near the new start some "
                    "traffic (Traffic waves tab), or use Move level.")
        else:
            text = ""
        self.warning.configure(text=text)
        self.draw()

    @staticmethod
    def _where(position):
        return f"{position[0]:.0f}, {position[1]:.0f}, {position[2]:.0f}"

    @staticmethod
    def _iid(selected):
        if not selected:
            return None
        return "start" if selected[0] == "start" else f"{selected[0]}:{selected[1]}"

    def row_selected(self):
        rows = self.tree.selection()
        if not rows:
            return
        kind, _, index = rows[0].partition(":")
        self.selected = (kind,) if kind == "start" else (kind, int(index))
        if kind == "pickup" and self.grid is not None:
            pickup = self.grid.pickups[int(index)]
            self.kind.set(sg.KINDS[pickup.kind])
            for bit, var in self.mode_vars.items():
                var.set(bool(pickup.modes & bit))
        self.draw()

    # --- edits --------------------------------------------------------------------

    def apply_pickup(self):
        if self.grid is None or not self.selected or self.selected[0] != "pickup":
            self.window.status.set("Select a pickup first.")
            return
        if self.kind.get() not in sg.KINDS:
            self.window.status.set("Choose the pickup type.")
            return
        modes = sum(bit for bit, var in self.mode_vars.items() if var.get())
        if not modes:
            self.window.status.set("Tick at least one Crash mode for the pickup.")
            return
        index = self.selected[1]
        pickups = list(self.grid.pickups)
        pickups[index] = replace(pickups[index], kind=sg.KINDS.index(self.kind.get()), modes=modes)
        self._set(replace(self.grid, pickups=tuple(pickups)), f"Pickup {index + 1} is now {sg.KINDS[pickups[index].kind]}.")

    def toggle_placing(self):
        if self.grid is None or not self.selected:
            self.window.status.set("Select the start, a pickup or a ramp first.")
            return
        if self.target_track is not None:   # items go on the roads of the track the level is on
            self.track_choice.set(next(iter(self._targets), ""))
            self.track_chosen()
        self._stop_picking()
        self.placing = not self.placing
        self.hint.set("Click a road to place the selected item (click Place on map again to cancel)"
                      if self.placing else "Wheel: zoom · drag: move · click an item to select it")
        self.canvas.configure(cursor="crosshair" if self.placing else "")

    def place_at(self, point, direction):
        """Move the selected item to a road ``point``; ``direction`` is the road's direction there."""
        grid, selected = self.grid, self.selected
        if grid is None or not selected:
            return False
        if selected[0] == "start":
            if sum(a * b for a, b in zip(direction, grid.at)) < 0:
                direction = tuple(-v for v in direction)
            new, what = sg.place_start(grid, point, direction, self.sections()), "The start"
        elif selected[0] == "pickup":
            pickups = list(grid.pickups)
            pickups[selected[1]] = sg.place_pickup(pickups[selected[1]], point)
            new, what = replace(grid, pickups=tuple(pickups)), f"Pickup {selected[1] + 1}"
        else:
            ramps = list(grid.ramps)
            old = ramps[selected[1]]
            if sum(a * b for a, b in zip(direction, old.at)) < 0:
                direction = tuple(-v for v in direction)
            ramps[selected[1]] = sg.place_ramp(old, point, direction)
            new, what = replace(grid, ramps=tuple(ramps)), f"Ramp {selected[1] + 1}"
        self.placing = False
        self.canvas.configure(cursor="")
        self.hint.set("Wheel: zoom · drag: move · click an item to select it")
        return self._set(new, f"{what} moved to {self._where(point)}.")

    def flip(self):
        grid, selected = self.grid, self.selected
        if grid is None or not selected or selected[0] == "pickup":
            self.window.status.set("Select the start or a ramp to turn it around.")
            return
        if selected[0] == "start":
            self._set(replace(grid, right=tuple(-v for v in grid.right), at=tuple(-v for v in grid.at)),
                      "The car now starts facing the other way.")
        else:
            ramps = list(grid.ramps)
            ramp = ramps[selected[1]]
            ramps[selected[1]] = replace(ramp, right=tuple(-v for v in ramp.right), at=tuple(-v for v in ramp.at))
            self._set(replace(grid, ramps=tuple(ramps)), f"Ramp {selected[1] + 1} turned around.")

    def add_pickup(self):
        grid = self.grid
        if grid is None:
            return
        if self.selected and self.selected[0] == "pickup":
            pickup = grid.pickups[self.selected[1]]
        else:
            ahead = tuple(grid.position[k] + grid.at[k] * 40.0 for k in range(3))
            pickup = sg.place_pickup(sg.Pickup(0, sg.NORMAL_MODE, (0.0, 0.0, 0.0)), ahead)
        if self._set(replace(grid, pickups=grid.pickups + (pickup,)),
                     f"Pickup added ({pickup.label}). Click a road to place it."):
            self.selected = ("pickup", len(self.grid.pickups) - 1)
            self.refresh()
            self.placing = False
            self.toggle_placing()

    def add_ramp(self):
        grid = self.grid
        if grid is None:
            return
        ahead = tuple(grid.position[k] + grid.at[k] * 40.0 for k in range(3))
        ramp = sg.Ramp(grid.right, grid.up, grid.at, ahead, 0)
        if self._set(replace(grid, ramps=grid.ramps + (ramp,)), "Ramp added. Click a road to place it."):
            self.selected = ("ramp", len(self.grid.ramps) - 1)
            self.refresh()
            self.placing = False
            self.toggle_placing()

    def remove(self):
        grid, selected = self.grid, self.selected
        if grid is None or not selected or selected[0] == "start":
            self.window.status.set("Select a pickup or a ramp to remove (the start cannot be removed).")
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

    def _own_junction(self):
        """The place the level is built around: where the last move took it, else the junction of
        its track nearest its pickups (or its start)."""
        if self.moved is not None and self.moved.place is not None:
            return self.moved.place
        grid = self.grid
        points = [p.position for p in grid.in_mode(sg.NORMAL_MODE)] or [p.position for p in grid.pickups] or [
            grid.position]
        centre = tuple(sum(p[i] for p in points) / len(points) for i in range(3))
        if self.target_track is None:
            junctions = list(self._junctions.values())
        else:
            found, spots = self._places()
            junctions = [dict(j, label=f"J{index}") for index, j in enumerate(found)]
        junctions = [j for j in junctions if not j.get("spot")]
        return min(junctions, key=lambda j: math.dist(j["centre"], centre)) if junctions else None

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
        problem = self._transfer_problem()
        if problem:
            self.window.status.set(problem)
            return
        old = self._own_junction()
        if old is None:
            self.window.status.set("The level's own junction was not found on its track.")
            return
        if new_track is None and math.dist(old["centre"], target["centre"]) < 1.0:
            self.window.status.set("The level is already at that junction.")
            return
        try:
            if new_track is None:
                here = getattr(window, "track_draft", None) or window.track_bytes
                plan = rl.relocate(window.schedule, self.grid, window.roads, old, target, sections=self.sections(),
                                   fits=_fits(here, window.event.event_offset), walls=self.walls())
            else:
                staged, host = self._staged(new_track)
                plan = rl.relocate(window.schedule, self.grid, window.roads, old, target,
                                   sections=self.sections(new_track), new_roads=window.roads_of(new_track),
                                   new_schedule=read_waves(staged, host.block),
                                   fits=_fits(window.with_models(staged, host.block), host.block),
                                   walls=self.walls(new_track))
        except ValueError as exc:
            self.window.status.set(str(exc))
            return
        before = sum(len(l.vehicles) for w in window.schedule.waves for l in w.lanes)
        after = sum(len(l.vehicles) for w in plan.schedule.waves for l in w.lanes)
        where = target["label"] if new_track is None else f"{target['label']} on {window.track_label(new_track)}"
        summary = (f"Move the level from {old['label']} to {where}?\n\n" + "\n".join(plan.notes) +
                   f"\n{after} of {before} vehicles are kept.\n\nThe intro camera "
                   "and the camera of the score screen get new paths along the car's road: the intro flies from "
                   "behind the car to the junction, the score camera runs along the road through it, both a few "
                   "units over the road. " +
                   (OTHER_TRACK + " Play it." if new_track else
                    "The other tables of the event stay where they were (their purpose is unknown), so this is "
                    "experimental: play it."))
        if not messagebox.askyesno("Move the whole level", summary, parent=self.page):
            return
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
        if not window.commit_schedule(plan.schedule, "w0", f"Level moved to {where}: {after} of "
                                                           f"{before} vehicles kept. Build an ISO copy to play it."):
            if new_track is not None:
                window.show_level_on(last.track if last else None)
                self.event, self.track = window.event, window.track_bytes
            self.grid = previous
            return
        self.view = None
        # Each move starts from where the last one left the level; the cameras follow the road of the last one.
        self.moved = LevelMove(target["label"], (*(last.movers if last else ()), plan.mover),
                               last.waves_before if last else schedule_before, plan.rail,
                               new_track or (last.track if last else None), target)
        if new_track is not None:
            self.copied_from = None   # the level keeps its own start grid there
            self.load(self.event, self.track, self.initial, self.grid, None, self.moved)
            return
        self.refresh()

    def reset(self):
        if self.initial is None:
            return
        self.copied_from = None
        self.view = None
        moved, self.moved = self.moved, None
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
        return [grid.position] + [p.position for p in grid.pickups] + [r.position for r in grid.ramps]

    def fit(self):
        self.view = None
        self.draw()

    def _frame(self):
        c = self.canvas
        width, height = c.winfo_width(), c.winfo_height()
        points = self._points()
        if min(width, height) < 24 or not points:
            return None
        if self.view is None:
            xs, zs = [p[0] for p in points], [p[2] for p in points]
            span = max(max(xs) - min(xs), max(zs) - min(zs), 160.0) * 1.25
            self.view = ((min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2, span)
        cx, cz, span = self.view
        scale = min(width - 20, height - 20) / span

        def project(p):
            return width / 2 + (p[0] - cx) * scale, height / 2 - (p[2] - cz) * scale

        return project, scale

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
            "   red arrow: start   circles: pickups (grey: not in a normal Crash)   triangles: ramps"
            if self.target_track is None else ""))
        c.create_text(8, 8, anchor="nw", fill=theme.PALETTE["muted"], font=(theme.FAMILY, 8), text=legend)
        marker = min(80, c.winfo_width() / 4)
        c.create_line(10, c.winfo_height() - 12, 10 + marker, c.winfo_height() - 12, fill=theme.PALETTE["muted"])
        c.create_text(10, c.winfo_height() - 16, anchor="sw", fill=theme.PALETTE["muted"], font=(theme.FAMILY, 8),
                      text=f"{marker / scale:.0f} units")
        if self.target_track is not None:
            # Another track: its roads and places only (the level's items are on the map of its own track).
            c.create_text(8, 22, anchor="nw", fill=theme.PALETTE["warn"], font=(theme.FAMILY, 9, "bold"),
                          text=f"{self.window.track_label(self.target_track)}: choose a junction or a road spot, "
                               "then Move level")
            return
        selected = self._iid(self.selected)
        for index, ramp in enumerate(grid.ramps):
            x, y = project(ramp.position)
            ax, az = ramp.at[0], ramp.at[2]
            length = math.hypot(ax, az) or 1.0
            ux, uy = ax / length, -az / length
            big = f"ramp:{index}" == selected
            size = 11 if big else 8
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
        x0, y0 = project(grid.position)
        ahead = [grid.position[k] + grid.at[k] * 30.0 for k in range(3)]
        x1, y1 = project(ahead)
        length = math.hypot(x1 - x0, y1 - y0) or 1.0
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        big = selected == "start"
        size = 17 if big else 14
        back = (x0 - ux * 8, y0 - uy * 8)
        c.create_polygon(x0 + ux * size, y0 + uy * size, back[0] - uy * 7, back[1] + ux * 7,
                         x0 - ux * 3, y0 - uy * 3, back[0] + uy * 7, back[1] - ux * 7,
                         fill=theme.PALETTE["danger"], outline=theme.PALETTE["text"] if big else "#ffffff",
                         width=2 if big else 1.5, tags=("item", "start"))
        c.create_text(x0 + 10, y0 + 10, anchor="nw", text="START", fill=theme.PALETTE["danger"],
                      font=(theme.FAMILY, 9, "bold"), tags=("item", "start"))

    def road_point(self, x, y):
        """(world point, unit road direction) of the road nearest to canvas (x, y), or None."""
        frame = self._frame()
        if frame is None:
            return None
        project, scale = frame
        best = None
        for path in self._map_roads().get("paths", []):
            points = path["center"]
            for a, b in zip(points, points[1:]):
                (ax, ay), (bx, by) = project(a), project(b)
                dx, dy = bx - ax, by - ay
                length2 = dx * dx + dy * dy
                t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length2))
                distance = math.hypot(ax + t * dx - x, ay + t * dy - y)
                if best is None or distance < best[0]:
                    best = (distance, a, b, t)
        if best is None or best[0] > 25:
            return None
        _, a, b, t = best
        point = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
        direction = tuple(b[k] - a[k] for k in range(3))
        if math.sqrt(sum(v * v for v in direction)) < 1e-6:
            return None
        return point, direction

    def toggle_spot(self):
        """Pick a road spot on the map: the level can move to any point of a road, not only junctions."""
        if self.event is None or self.grid is None:
            return
        if self.picking_spot:
            self._stop_picking()
            return
        self.placing = False
        self.picking_spot = True
        self.hint.set("Click a road: the level can move to that spot (click Road spot again to cancel)")
        self.canvas.configure(cursor="crosshair")

    def _stop_picking(self):
        if self.picking_spot:
            self.picking_spot = False
            self.hint.set("Wheel: zoom · drag: move · click an item to select it")
            self.canvas.configure(cursor="")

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
        if self.placing:
            found = self.road_point(event.x, event.y)
            if found is None:
                self.window.status.set("Click closer to a road.")
                return
            self.place_at(*found)
            return
        hit = self.canvas.find_overlapping(event.x - PICK_RADIUS / 2, event.y - PICK_RADIUS / 2,
                                           event.x + PICK_RADIUS / 2, event.y + PICK_RADIUS / 2)
        for item in reversed(hit):
            tags = [t for t in self.canvas.gettags(item) if t != "item" and t != "current"]
            if tags and (tags[0] == "start" or ":" in tags[0]):
                kind, _, index = tags[0].partition(":")
                self.selected = (kind,) if kind == "start" else (kind, int(index))
                self.refresh()
                return
        self._drag = (event.x, event.y)

    def motion(self, event):
        if self._drag is None or self.view is None:
            return
        frame = self._frame()
        if frame is None:
            return
        _, scale = frame
        dx, dy = event.x - self._drag[0], event.y - self._drag[1]
        cx, cz, span = self.view
        self.view = (cx - dx / scale, cz + dy / scale, span)
        self._drag = (event.x, event.y)
        self.draw()

    def zoom(self, event):
        if self.view is None:
            return
        cx, cz, span = self.view
        factor = 0.8 if event.delta > 0 else 1.25
        self.view = (cx, cz, max(20.0, min(20000.0, span * factor)))
        self.draw()
