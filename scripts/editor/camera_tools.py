"""The cameras of a level in the "Start and pickups" tab: which way the intro and score cameras go, and
drawing their paths on the map (resources/camera_paths.py writes them)."""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from pathlib import Path
import struct
import tkinter as tk
from tkinter import ttk

from editor import theme
from editor.catalog import encode_identifier
from resources import camera_paths as cam
from resources import start_grid as sg
from resources.native_roads import nearest_on_line

# How the two cameras of a level go, and the labels of the Cameras list.
ROAD, OWN, DRAWN = "road", "own", "drawn"
CAMERA_MODES = {ROAD: "Along the car's road (automatic)", OWN: "The level's own paths, moved with it",
                DRAWN: "Drawn on the map (by you)"}
OWN_IN_PLACE = "The level's own paths"     # a level that was not moved
LOOK_LABELS = {"ahead": "looks ahead", "crash": "looks at the crash", "car": "looks at the car"}
CAMERA_HELP = ("The intro and the camera of the score screen. Draw one, then click the map where it flies, in order.")
CAMERA_HEIGHT = 8.0                        # a new point of the intro is this far over the road
CAMERA_COLOURS = {"intro": "#8e5bd0", "score": "#0b7285"}
CAMERA_NAMES = {"intro": "Intro camera", "score": "Score camera"}


@dataclass(frozen=True)
class Cameras:
    """How the level's cameras go when it is not the usual way (along the car's road for a moved level,
    the level's own paths for the others): OWN, or DRAWN with the points (camera_paths.CameraPoint) of
    the paths drawn so far; a camera without a drawn path goes the usual way."""
    mode: str
    intro: tuple = ()
    score: tuple = ()


def crash_centre(grid, moved=None, initial=None):
    """The middle of the crash area: of the level's pickups or, when it has none left, the place it was
    moved to, or the middle of the pickups of ``initial``, its grid on disk."""
    def middle(source):
        points = [p.position for p in source.in_mode(sg.NORMAL_MODE) or source.pickups] if source is not None else []
        return tuple(sum(p[k] for p in points) / len(points) for k in range(3)) if points else None

    place = tuple(moved.place["centre"]) if moved is not None and moved.place is not None else None
    return (middle(grid) or place or middle(initial)
            or tuple(grid.position[k] + grid.at[k] * 150.0 for k in range(3)))


def drawn_cameras(cameras, grid, moved=None, initial=None):
    """The drawn camera paths of a draft as the export takes them (camera_paths.DrawnCameras), or None."""
    if cameras is None or cameras.mode != DRAWN or grid is None or not (cameras.intro or cameras.score):
        return None
    return cam.DrawnCameras(cameras.intro, cameras.score, crash_centre(grid, moved, initial), tuple(grid.position))


class CameraTools:
    """The camera part of the Start and pickups tab (editor/start_tab.StartTab), which has the level's
    draft, the list of its items and the map."""

    def build_camera_page(self, page, buttons):
        """The Cameras page: how they go, the buttons to draw them and the fields of the selected point."""
        self.cameras = None         # Cameras, or None: the usual way
        self.drawing = None         # "intro" or "score" while its path is being drawn
        self._camera_files = {}     # (game folder, file) -> the game's camera file
        self._camera_lines = {}     # camera -> the points of its path, as the map draws them
        self._camera_labels = {}
        self.note_label(page, text=CAMERA_HELP).grid(row=0, column=0, sticky="w")
        self.camera_mode = ttk.Combobox(page, state="readonly", width=40)
        self.camera_mode.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.camera_mode.bind("<<ComboboxSelected>>", lambda _e: self.camera_mode_chosen())
        row = ttk.Frame(page, style="Card.TFrame")
        row.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        self.draw_buttons = dict(zip(CAMERA_NAMES, buttons(
            row, *((f"Draw {which}", lambda name=which: self.toggle_drawing(name), "Small.TButton")
                   for which in CAMERA_NAMES))))
        self.show_cameras = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Show on the map", variable=self.show_cameras, style="Card.TCheckbutton",
                        command=self.draw).pack(side="left", padx=(4, 0))
        row = ttk.Frame(page, style="Card.TFrame")
        row.grid(row=3, column=0, sticky="ew", pady=(6, 0))
        ttk.Label(row, text="Point: height", style="Card.TLabel").pack(side="left")
        self.camera_height = ttk.Entry(row, width=5)
        self.camera_height.pack(side="left", padx=6)
        self.camera_look = ttk.Combobox(row, state="readonly", width=15, values=list(LOOK_LABELS.values()))
        self.camera_look.pack(side="left", padx=(0, 6))
        self.point_buttons = buttons(row, ("Apply", self.apply_camera_point, "Small.TButton"),
                                     ("To all", lambda: self.apply_camera_point(every=True), "Small.TButton"))
        self.camera_note = tk.StringVar()
        self.note_label(page, textvariable=self.camera_note).grid(row=4, column=0, sticky="w", pady=(4, 0))

    # --- the paths --------------------------------------------------------------

    def _usual_mode(self):
        """How the cameras go unless the user says otherwise: along the car's road once the level moved."""
        return ROAD if self.moved is not None and self.moved.rail is not None else OWN

    def camera_points(self, which):
        """The points of the path drawn for a camera ("intro" or "score"), while drawn paths are in use."""
        return getattr(self.cameras, which) if self.cameras is not None and self.cameras.mode == DRAWN else ()

    def camera_rows(self):
        """(row id, values) of every camera point, for the list of the level's items."""
        for which, name in CAMERA_NAMES.items():
            for index, point in enumerate(self.camera_points(which)):
                yield f"{which}:{index}", (f"{name} {index + 1}",
                                           LOOK_LABELS[point.look].removeprefix("looks ") if which == "intro" else "",
                                           self._where(point.position))

    def _camera_file(self, which):
        """(the game's camera file, the key of the level's path in it); raises when there is none."""
        game = getattr(self.window, "game", None)
        rel = cam.INTRO if which == "intro" else cam.AFTER
        if game is None:
            raise ValueError("No game folder is open.")
        if (game, rel) not in self._camera_files:
            self._camera_files[game, rel] = (Path(game) / rel).read_bytes()
        number = self.window.numbers.get(self.event.key)
        if which == "score" and number is None:
            raise ValueError("The level number is needed for the score camera.")
        return self._camera_files[game, rel], (
            encode_identifier(self.event.key) if which == "intro" else cam.after_key(number))

    def _camera_frames(self, which):
        """How many keyframes the level's path has, and so how many points a drawn one can have; None (and
        a message) when the game's camera file cannot be read."""
        try:
            return len(cam.points(*self._camera_file(which)))
        except (OSError, ValueError, struct.error) as exc:
            self.window.status.set(f"The game's camera file cannot be read: {exc}")
            return None

    def camera_path(self, which):
        """(the camera file with the level's path as the export would write it, its key)."""
        data, key = self._camera_file(which)
        mode = self.cameras.mode if self.cameras is not None else self._usual_mode()
        if self.moved is not None:
            if mode == OWN or self.moved.rail is None:
                for mover in self.moved.movers:
                    data = cam.move_camera(data, key, mover)
            else:
                data = cam.follow_rail(data, key, self.moved.rail, which == "intro")
        drawn = drawn_cameras(self.cameras, self.grid, self.moved, self.initial)
        if drawn is not None and getattr(drawn, which):
            data = cam.draw_path(data, key, getattr(drawn, which), which == "intro", drawn.crash, drawn.car)
        return data, key

    def refresh_cameras(self):
        """The Cameras list, its note and the paths the map draws."""
        self._camera_lines, self._camera_labels = {}, {}
        shown = self.grid is not None and self.event is not None
        for button in self.draw_buttons.values():
            button.configure(state="normal" if shown else "disabled")
        if not shown:
            self.camera_mode.configure(values=())
            self.camera_mode.set("")
            self.camera_note.set("")
            return
        usual = self._usual_mode()
        for mode in (ROAD, OWN, DRAWN) if usual == ROAD else (OWN, DRAWN):
            self._camera_labels[OWN_IN_PLACE if mode == OWN and self.moved is None else CAMERA_MODES[mode]] = mode
        mode = self.cameras.mode if self.cameras is not None else usual
        self.camera_mode.configure(values=list(self._camera_labels))
        self.camera_mode.set(next((text for text, value in self._camera_labels.items() if value == mode), ""))
        notes, problems = [], []
        for which, name in CAMERA_NAMES.items():
            points = self.camera_points(which)
            try:
                data, key = self.camera_path(which)
                self._camera_lines[which] = cam.points(data, key)
            except (OSError, ValueError, struct.error) as exc:
                if points:
                    self._camera_lines[which] = [p.position for p in points]
                    problems.append(f"{name}: {str(exc).rstrip('.')}")
                continue
            if points:
                text = f"{name}: {len(points)} of up to {len(self._camera_lines[which])} points"
                if which == "intro":
                    line = [p.position for p in points]
                    length = sum(math.dist(a, b) for a, b in zip(line, line[1:]))
                    seconds = cam.duration(data, key)
                    speed = length / seconds if seconds > 0 else 0.0
                    text += f", {length:.0f} units in {seconds:.0f} s"
                    if speed > cam.FASTEST_ORIGINAL:
                        problems.append(f"the intro flies {speed:.0f} units a second, faster than any of the game's "
                                        "own: draw it shorter")
                notes.append(text + ".")
                problem = self._out_of_sight(which)
                if problem is not None:
                    problems.append(problem)
        if mode == ROAD:
            notes.append("Both cameras fly along the car's road, a few units over it.")
        elif mode == OWN and self.moved is not None:
            if all(getattr(mover, "rails", None) for mover in self.moved.movers):
                notes.append("Both cameras keep the level's own paths, fitted to the road here: as far beside it and as "
                             "high over it as at the old place. They can still pass through a building.")
            else:
                problems.append("the level's own paths were made for the old place and its car leaves its road there, "
                                "so they cannot be fitted to the road here: they can go through buildings or the ground")
        elif mode == DRAWN:
            rest = [name.lower() for which, name in CAMERA_NAMES.items() if not self.camera_points(which)]
            if rest:
                notes.append(f"The {' and the '.join(rest)} {'go' if len(rest) > 1 else 'goes'} "
                             + ("along the car's road" if usual == ROAD else "the level's own way")
                             + " until you draw a path.")
            problems.append("the map shows only the roads, so a camera can go through a building: watch it in the game")
        self.camera_note.set(" ".join(notes + [f"⚠ {text[0].upper()}{text[1:]}." for text in problems]))

    def camera_mode_chosen(self):
        mode = self._camera_labels.get(self.camera_mode.get())
        if mode is None or self.grid is None:
            return
        if mode != DRAWN:
            self._stop_drawing()
        old = self.cameras or Cameras(mode)
        new = Cameras(mode, old.intro, old.score)   # (the drawn points are kept, to come back to them)
        self.cameras = None if new == Cameras(self._usual_mode()) else new
        self.show_cameras.set(True)
        if self.selected and self.selected[0] in CAMERA_NAMES:
            self.selected = ("start",)
        self.refresh()
        self.window.status.set(f"Cameras: {self.camera_mode.get()}. Build an ISO copy to play it.")

    # --- drawing ----------------------------------------------------------------

    def _set_points(self, which, points, message):
        self.cameras = replace(self.cameras or Cameras(DRAWN), mode=DRAWN, **{which: tuple(points)})
        self.show_cameras.set(True)
        self.refresh()
        self.window.status.set(message)

    def toggle_drawing(self, which):
        """Draw a camera's path: each click on the map adds the next point the camera flies to."""
        if self.event is None or self.grid is None:
            self.window.status.set("Open an event first.")
            return
        if self.drawing == which:
            self._stop_drawing()
            self.refresh()
            return
        frames = self._camera_frames(which)
        if frames is None:
            return
        if self.target_track is not None:   # the level's cameras are on the track it is on
            self.track_choice.set(next(iter(self._targets), ""))
            self.track_chosen()
        self._stop_picking()
        self._stop_placing()
        self._stop_drawing()
        self._set_points(which, self.camera_points(which) or getattr(self.cameras, which, ()),
                         f"{CAMERA_NAMES[which]}: click the map where it flies, in order (2 to {frames} points)."
                         + (" Pass through the crash area: the game shows the part nearest the wrecks."
                            if which == "score" else " The game's own intros go from the car to the crash."))
        self.drawing = which
        self.tools.select(self.camera_page)
        self.draw_buttons[which].configure(text="Stop drawing")
        self.hint.set(f"{CAMERA_NAMES[which]}: click to add its next point · right-click: take the last back")
        self.canvas.configure(cursor="crosshair")

    def _stop_drawing(self):
        if self.drawing is not None:
            self.draw_buttons[self.drawing].configure(text=f"Draw {self.drawing}")
            self.drawing = None
            self._map_idle()

    def ground(self, point):
        """The height of the road nearest ``point`` as the map shows it (x, z). Where roads pass over one
        another: the one whose height is nearest that of the start or the crash area, whichever is closer."""
        return self._road_under(point)[1]

    def _road_under(self, point):
        """(how far ``point`` is from the nearest road as the map shows it, the height of that road: ``ground``);
        0.0 and the height of the start or the crash area without roads."""
        x, z = point[0], point[2]
        near = min((self.grid.position, crash_centre(self.grid, self.moved, self.initial)),
                   key=lambda p: math.hypot(p[0] - x, p[2] - z))[1]
        hits = []
        for path in (getattr(self.window, "roads", None) or {}).get("paths", []):
            hit = nearest_on_line([(p[0], p[2]) for p in path["center"]], x, z)
            if hit is not None:
                gap, index, share = hit
                a, b = path["center"][index][1], path["center"][index + 1][1]
                hits.append((gap, a + (b - a) * share))
        if not hits:
            return 0.0, near
        nearest = min(hits)[0]
        return nearest, min((height for gap, height in hits if gap <= nearest + 10.0),
                            key=lambda height: abs(height - near))

    def _out_of_sight(self, which):
        """What to say of the points of a drawn path that are too far from the roads or too high over them, or
        None: the game's map is made to be seen from its roads."""
        bad = []
        for number, point in enumerate(self.camera_points(which), start=1):
            gap, road = self._road_under(point.position)
            if gap > cam.FAR_FROM_ROAD or point.position[1] - road > cam.TOO_HIGH:
                bad.append(str(number))
        if not bad:
            return None
        return (f"{CAMERA_NAMES[which].lower()}: point{'s' if len(bad) > 1 else ''} {', '.join(bad)} "
                f"{'are' if len(bad) > 1 else 'is'} far from the roads or high over them, where the game can show the "
                f"edge of its map. Its own intros stay within {cam.FAR_FROM_ROAD:.0f} units of a road and "
                f"{cam.TOO_HIGH:.0f} over it")

    def _over_road(self, at, height):
        """The point ``height`` units over the road at the map's (x, z) ``at``."""
        return at[0], self.ground((at[0], 0.0, at[1])) + height, at[1]

    def add_camera_point(self, px, py):
        """The next point of the path being drawn, as high over the road as the one before it."""
        which, at = self.drawing, self.map_point(px, py)
        frames = self._camera_frames(which) if which is not None and at is not None else None
        if frames is None:
            return
        points = list(self.camera_points(which))
        if len(points) >= frames:
            self.window.status.set(f"This level's {CAMERA_NAMES[which].lower()} has {frames} keyframes, so its path "
                                   f"takes {frames} points at most. Remove one, or place one elsewhere.")
            return
        last = points[-1] if points else None
        height = last.position[1] - self.ground(last.position) if last else (
            CAMERA_HEIGHT if which == "intro" else cam.SCORE_HEIGHT)
        position = self._over_road(at, height)
        if last is not None and math.dist(last.position, position) < 1.0:
            return   # a double click
        points.append(cam.CameraPoint(position, last.look if last else "crash" if which == "intro" else "ahead"))
        self.selected = (which, len(points) - 1)
        self._set_points(which, points, f"{CAMERA_NAMES[which]} point {len(points)} of up to {frames} at "
                                        f"{self._where(position)}.")

    def undo_camera_point(self):
        """Right-click while drawing: take the last point back."""
        which = self.drawing
        points = self.camera_points(which) if which else ()
        if points:
            self.selected = (which, len(points) - 2) if len(points) > 1 else ("start",)
            self._set_points(which, points[:-1], f"{CAMERA_NAMES[which]} point {len(points)} removed.")

    # --- one point --------------------------------------------------------------

    def _picked_point(self):
        """(camera, index, the points of its path) of the selected camera point, or None."""
        which, index = (self.selected or ("start",))[0], (self.selected or ("start",))[-1]
        points = list(self.camera_points(which)) if which in CAMERA_NAMES else []
        return (which, index, points) if points and index < len(points) else None

    def show_point_fields(self):
        """Fill the fields of the selected camera point (disabled when something else is selected)."""
        picked = self._picked_point()
        for widget in (self.camera_height, *self.point_buttons):
            widget.configure(state="normal" if picked else "disabled")
        self.camera_look.configure(state="readonly" if picked and picked[0] == "intro" else "disabled")
        if picked is None:
            return
        _which, index, points = picked
        self.camera_height.delete(0, "end")
        self.camera_height.insert(0, f"{points[index].position[1] - self.ground(points[index].position):.1f}")
        self.camera_look.set(LOOK_LABELS[points[index].look])

    def apply_camera_point(self, every=False):
        """Give the selected camera point, or every point of its path, the typed height and the look."""
        picked = self._picked_point()
        if picked is None:
            self.window.status.set("Select a camera point first.")
            return
        which, index, points = picked
        try:
            height = float(self.camera_height.get().replace(",", "."))
        except ValueError:
            height = math.nan
        if not -50.0 <= height <= 500.0:
            self.window.status.set("Type the camera's height over the road: a number from -50 to 500.")
            return
        look = next((key for key, text in LOOK_LABELS.items() if text == self.camera_look.get()), points[index].look)
        for k in range(len(points)) if every else (index,):
            x, _y, z = points[k].position
            points[k] = cam.CameraPoint(self._over_road((x, z), height), look)
        self._set_points(which, points, f"{CAMERA_NAMES[which]}: {'every point' if every else f'point {index + 1}'} "
                                        f"is {height:g} units over the road"
                                        + (f" and {LOOK_LABELS[look]}." if which == "intro" else "."))

    def move_camera_point(self, px, py):
        """Place on map for a camera point: anywhere on the map, as high over the road as it was."""
        picked, at = self._picked_point(), self.map_point(px, py)
        self._stop_placing()
        if picked is None or at is None:
            return
        which, index, points = picked
        old = points[index]
        points[index] = replace(old, position=self._over_road(at, old.position[1] - self.ground(old.position)))
        self._set_points(which, points, f"{CAMERA_NAMES[which]} point {index + 1} moved to "
                                        f"{self._where(points[index].position)}.")

    def remove_camera_point(self):
        which, index, points = self._picked_point()
        del points[index]
        self.selected = (which, min(index, len(points) - 1)) if points else ("start",)
        self._set_points(which, points, f"{CAMERA_NAMES[which]} point {index + 1} removed.")

    # --- map --------------------------------------------------------------------

    def draw_cameras(self, project):
        """The two paths on the map, dashed unless drawn by the user, whose points are numbered squares."""
        c = self.canvas
        if any(point.look == "crash" for point in self.camera_points("intro")):
            x, y = project(crash_centre(self.grid, self.moved, self.initial))
            for dx, dy in ((7, 0), (0, 7)):
                c.create_line(x - dx, y - dy, x + dx, y + dy, fill=CAMERA_COLOURS["intro"], width=2, tags=("camera",))
            c.create_text(x + 10, y, anchor="w", text="the crash", fill=CAMERA_COLOURS["intro"],
                          font=(theme.FAMILY, 8), tags=("camera",))
        for which, line in self._camera_lines.items():
            colour, points = CAMERA_COLOURS[which], self.camera_points(which)
            if len(line) >= 2:
                c.create_line(*(v for p in line for v in project(p)), fill=colour, width=2, arrow=tk.LAST,
                              arrowshape=(10, 12, 4), dash=() if points else (5, 3), tags=("camera",))
            for index, point in enumerate(points):
                x, y = project(point.position)
                big = (which, index) == self.selected
                radius, tags = 9 if big else 7, ("item", f"{which}:{index}")
                c.create_rectangle(x - radius, y - radius, x + radius, y + radius, fill=colour,
                                   outline=theme.PALETTE["text"] if big else "#ffffff", width=2 if big else 1, tags=tags)
                c.create_text(x, y, text=str(index + 1), fill="#ffffff", font=(theme.FAMILY, 7, "bold"), tags=tags)
