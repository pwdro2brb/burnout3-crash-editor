"""The cards "World Tour car" and "Time" of the page "Goals, car and time" (native_events_ui.py has its goals).

Both edit a draft that the window keeps with the event's other edits: the car (category, model), as
resources/tour_car.py names it, and the texts of the two times (resources/crash_timer.py)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from editor import theme
from resources import crash_timer as ct, tour_car as tc

CAR_HELP = ("The car the player drives on this level in the World Tour. In Single Event and with two players, the "
            "player picks the car, as always.")
UNLOCKED = "The player does not need to have unlocked this car."
# ASSUMPTION A-0008 (resources/tour_car.py): the patched program then asks for the car before the level.
GARAGE_NOTE = ("⚠ Experimental: the export also changes the game's program, so that the World Tour asks for the car "
               "before this level. A car the player has not unlocked yet shows as a question mark and cannot be picked.")
FIRST_SERIES_NOTE = " Every player has compact cars from the start, so everyone can play this level."
TIME_HELP = (f"The game gives every level {ct.RUN} seconds to hit something and {ct.AFTER} more after the crash; a second "
             f"player adds {ct.SECOND_PLAYER} to the time after the crash. The countdown shows only in the last 5 seconds.")
# ASSUMPTION A-0007 (resources/crash_timer.py): with the patched program the level lasts as long as its times say.
TIME_NOTE = ("⚠ Experimental: the export also changes the game's program, so that it reads the time of this level. More "
             "time lets more vehicles crash, and the game freezes past 64 of them, unless \"let more than 64 vehicles "
             "crash\" is on (page Traffic waves).")
TIME_RANGE = f"Use whole seconds from {ct.MIN_TIME} to {ct.MAX_TIME}."


def series_warning(car) -> str:
    """What to say of a level that some players cannot start yet: it takes a car of one series, and they have none.
    "" when every player can start it."""
    if not tc.needs_unlocked(car):
        return ""
    return (f"⚠ Not every player can start this level on the World Tour: only those who have unlocked one of the "
            f"{tc.SERIES.get(car[0], car[0]).lower()} cars. A new player has compact cars only. For a level everyone can play, "
            "give a car or let the player pick any car.")


def car_choices(names) -> dict:
    """label -> (category, model) of what a level can give the player, in the order of the list: the player's own
    choice first, then the 67 cars, series by series. ``names``: the game's names of the cars (tour_car.read_names)."""
    labels = {"Let the player pick any car": tc.GARAGE}
    labels.update({f"Let the player pick one of the {name.lower()} cars": (category, "")
                   for category, name in tc.SERIES.items()})
    for category, name in tc.SERIES.items():
        labels.update({f"{name} · {tc.car_text(car, names)}": car for car in tc.CARS if car[0] == category})
    return labels


def time_texts(times) -> tuple:
    """The two times (seconds to hit something, after the crash) as the fields show them."""
    return tuple(format(value, "g") for value in times)


def parse_times(texts) -> tuple:
    """The two times typed in the fields; ValueError when one is not a whole number the export takes."""
    try:
        times = tuple(int(text) for text in texts)
    except ValueError:
        raise ValueError(TIME_RANGE) from None
    if not all(ct.MIN_TIME <= value <= ct.MAX_TIME for value in times):
        raise ValueError(TIME_RANGE)
    return times


class CarAndTime:
    """The two cards, in the rows ``row`` and ``row + 1`` of ``page``."""

    def __init__(self, page, row):
        self.names = {}
        self.own = None                      # the car the level gives on disk
        self._cars = {}
        self._labels = []
        car = theme.card(page, padding=12, row=row, column=0, sticky="ew", pady=(12, 0))
        car.columnconfigure(0, weight=1)
        ttk.Label(car, text="World Tour car", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self._text(car, 1, text=CAR_HELP)
        self.car = ttk.Combobox(car, state="disabled", width=48, height=20)
        self.car.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.car.bind("<<ComboboxSelected>>", lambda _e: self.changed())
        self.series_text = tk.StringVar()
        self.series_banner = theme.banner(car, self.series_text, wraplength=700)
        self.series_banner.grid(row=3, column=0, sticky="ew", pady=(8, 2))
        self.series_banner.grid_remove()
        self.car_note = self._text(car, 4)
        time = theme.card(page, padding=12, row=row + 1, column=0, sticky="ew", pady=(12, 0))
        ttk.Label(time, text="Time", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self._text(time, 1, text=TIME_HELP)
        fields = ttk.Frame(time, style="Card.TFrame")
        fields.grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.times = []
        for column, label in enumerate(("Seconds to hit something", "Seconds after the crash")):
            ttk.Label(fields, text=label, style="CardMuted.TLabel").grid(row=0, column=column, sticky="w", padx=(0, 18))
            entry = ttk.Entry(fields, width=8, state="disabled")
            entry.grid(row=1, column=column, sticky="w", padx=(0, 18))
            entry.bind("<KeyRelease>", lambda _e: self.changed())
            self.times.append(entry)
        self.reset_button = ttk.Button(fields, text="The game's times", style="Small.TButton", state="disabled",
                                       command=lambda: self._set_times(time_texts(ct.GAME_TIMES)))
        self.reset_button.grid(row=1, column=2)
        self.time_note = self._text(time, 3)

    def _text(self, parent, row, text=""):
        label = ttk.Label(parent, text=text, style="CardMuted.TLabel", wraplength=700, justify="left")
        label.grid(row=row, column=0, sticky="w", pady=(4, 0))
        self._labels.append(label)
        return label

    def wrap(self, width):
        for label in self._labels:
            label.configure(wraplength=width)
        self.series_banner.configure(wraplength=width - 30)

    def load(self, own, car, texts):
        """Show a level: ``own`` is its car on disk (None: not readable), ``car`` and ``texts`` its draft."""
        self.own = own
        self._cars = {label + (" (the level's own)" if choice == own else ""): choice
                      for label, choice in car_choices(self.names).items()}
        if car is not None and car not in self._cars.values():
            self._cars[tc.car_text(car, self.names) + (" (the level's own)" if car == own else "")] = car
        self.car.configure(values=list(self._cars), state="disabled" if own is None else "readonly")
        self.car.set(next((label for label, choice in self._cars.items() if choice == car), ""))
        self.reset_button.state(["!disabled"])
        self._set_times(texts)

    def clear(self):
        self.own, self._cars = None, {}
        self.car.set("")
        self.car.configure(values=(), state="disabled")
        self._set_times(("", ""), state="disabled")
        self.reset_button.state(["disabled"])

    def _set_times(self, texts, state="normal"):
        for entry, text in zip(self.times, texts):
            entry.configure(state="normal")
            entry.delete(0, "end")
            entry.insert(0, text)
            entry.configure(state=state)
        self.changed()

    def draft(self) -> tuple:
        return self._cars.get(self.car.get(), self.own), tuple(entry.get().strip() for entry in self.times)

    def changed(self):
        """Say under each card what the choice means."""
        car, texts = self.draft()
        garage = car is not None and tc.opens_garage(car)
        self._note(self.car_note, "" if car is None else UNLOCKED if not garage else
                   GARAGE_NOTE + (FIRST_SERIES_NOTE if car == (tc.FIRST_SERIES, "") else ""), warning=garage)
        self.series_text.set(series_warning(car) if garage else "")
        (self.series_banner.grid if self.series_text.get() else self.series_banner.grid_remove)()
        if not any(texts):
            self._note(self.time_note, "")
            return
        try:
            times = parse_times(texts)
        except ValueError as exc:
            self._note(self.time_note, f"⚠ {exc}", warning=True)
        else:
            self._note(self.time_note, "" if times == ct.GAME_TIMES else TIME_NOTE, warning=True)

    @staticmethod
    def _note(label, text, warning=False):
        label.configure(text=text, style="Warning.TLabel" if warning else "CardMuted.TLabel")
        (label.grid if text else label.grid_remove)()


__all__ = ["CarAndTime", "car_choices", "parse_times", "series_warning", "time_texts"]
