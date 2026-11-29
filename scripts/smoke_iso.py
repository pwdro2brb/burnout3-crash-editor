"""Build a test ISO that adds two buses to the traffic of every Crash event (USA SLUS-21050).

  python scripts/smoke_iso.py --game-root <extracted game> --iso <original.iso> --out <new.iso>
                              [--report <report.md>] [--levels 1,8,91] [--dry-run]

Each event gets two buses at the back of the longest queue of its first wave (placed
15 units apart behind the last car), or, when that queue has no room before its
entry point, two buses that drive in at 1 s and 3 s. An event that loads no bus
model gets HEVYCAR20 when one of its 12 model slots is free; otherwise it gets
two of its own heaviest vehicles. When the event block has no room left for two
more vehicle records, the last two cars of the queue become buses instead.

The edits go through the same code as the editor (prepare_many, export_iso), so
playing every level of the ISO checks the writer on all 100 events. The game
files and the source ISO are never modified.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field, replace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import add_paths, resolve_paths  # noqa: E402
from resources.crash_events import bgd_path, load_crash_events  # noqa: E402
from resources.event_places import level_numbers  # noqa: E402
from resources.model_swap import add_models, can_add, extra_models, group_of  # noqa: E402
from resources.native_edit import prepare_many  # noqa: E402
from resources.native_iso import export_iso  # noqa: E402
from resources.native_traffic import read_groups  # noqa: E402
from resources.traffic_waves import (  # noqa: E402
    TRUCK_TYPE, WaveVehicle, loaded_models, read_waves, vehicle_type_for, write_waves,
)

BUS_GROUP = 2
DEFAULT_BUS = "HEVYCAR20"
SPACING = 15.0          # distance between placed vehicles in the original queues
RELEASE_TIMES = (1.0, 3.0)
HEAVY_GROUPS = (4, 3, 1)  # truck + trailer, van (type 3), van: used when no bus can be loaded


@dataclass
class BusPlan:
    """What the smoke test does to one event."""
    level: int
    title: str
    key: str
    model: str | None = None
    additions: tuple[str, ...] = ()
    lane: str = ""
    how: str = ""
    notes: list[str] = field(default_factory=list)
    schedule: object = None
    original: object = None
    groups: tuple = ()

    @property
    def ok(self) -> bool:
        return self.schedule is not None


def _vehicle(schedule, model, *, distance=0.0, time=0.0):
    kind = vehicle_type_for(schedule, model)
    trailer = (loaded_models(schedule)["trailers"] or [None])[0] if kind == TRUCK_TYPE else None
    return WaveVehicle(model, trailer=trailer, kind=kind, distance=distance, time=time)


def _with_lane(schedule, number, index, lane):
    waves = list(schedule.waves)
    lanes = list(waves[number].lanes)
    lanes[index] = lane
    waves[number] = replace(waves[number], lanes=tuple(lanes))
    return replace(schedule, waves=tuple(waves))


def _candidates(schedule, model):
    """Edits to try, best first: (description, wave number, lane index, new schedule).

    For each wave in order: two placed vehicles behind the longest queue, then two
    that drive in 1 s and 3 s after the wave starts. Turning the last two cars of a
    queue into the new model (no extra records) comes last.
    """
    waves = schedule.waves
    tried, converted = [], []
    for number, wave in enumerate(waves):
        order = sorted(range(len(wave.lanes)), key=lambda i: (-wave.lanes[i].initial, i))
        for index in order:
            lane = wave.lanes[index]
            placed, timed = list(lane.vehicles[:lane.initial]), list(lane.vehicles[lane.initial:])
            if not placed:
                continue
            last = placed[-1].distance
            distances = [round(last - SPACING * (k + 1), 3) for k in range(2)]
            if distances[-1] >= lane.entry + 1.0:
                new = replace(lane, initial=len(placed) + 2, vehicles=tuple(
                    placed + [_vehicle(schedule, model, distance=d) for d in distances] + timed))
                tried.append((f"placed at {distances[0]:.0f} and {distances[1]:.0f} behind {placed[-1].model}",
                              number, index, _with_lane(schedule, number, index, new)))
        times = [round(wave.start + t, 3) for t in RELEASE_TIMES]
        for index in order:
            lane = wave.lanes[index]
            takeover = min((w.start for w in waves[number + 1:]
                            if any((l.source, l.slot) == (lane.source, lane.slot) for l in w.lanes)),
                           default=float("inf"))
            if takeover <= times[-1]:
                continue  # a later wave takes the lane over before the new vehicles drive in
            timed = sorted(list(lane.vehicles[lane.initial:]) +
                           [_vehicle(schedule, model, time=t) for t in times], key=lambda v: v.time)
            new = replace(lane, vehicles=tuple(lane.vehicles[:lane.initial]) + tuple(timed))
            tried.append((f"drive in at {times[0]:g} s and {times[1]:g} s from entry {lane.entry:.0f}",
                          number, index, _with_lane(schedule, number, index, new)))
        for index in order:
            lane = wave.lanes[index]
            cars = [i for i in range(lane.initial) if lane.vehicles[i].kind == 1]
            if len(cars) >= 2:
                vehicles = list(lane.vehicles)
                for i in cars[-2:]:
                    vehicles[i] = _vehicle(schedule, model, distance=vehicles[i].distance)
                converted.append(("the last two cars of the queue became this model (no room for more records)",
                                  number, index, _with_lane(schedule, number, index,
                                                            replace(lane, vehicles=tuple(vehicles)))))
    return tried + converted


def plan_event(root: Path, event, level: int, track: bytes | None = None) -> BusPlan:
    """Choose the bus model and the wave-1 edit for one event, checking it with the writer."""
    track = bgd_path(root, event.track).read_bytes() if track is None else track
    offset = event.event_offset
    plan = BusPlan(level, event.title.strip(), event.key)
    original = read_waves(track, offset)
    groups = read_groups(track, offset)
    plan.original, plan.groups = original, groups
    extra = extra_models(track, offset, original)
    edited = track
    reason = None if groups[BUS_GROUP] else can_add(groups, DEFAULT_BUS, extra, root)
    if groups[BUS_GROUP]:
        plan.model = groups[BUS_GROUP][0]
    elif reason is None:
        plan.model, plan.additions = DEFAULT_BUS, (DEFAULT_BUS,)
        edited = add_models(track, offset, plan.additions)
        used = sum(len(names) for names in groups) + len(extra) + 1
        plan.notes.append(f"bus model {DEFAULT_BUS} added ({used} of 12 model slots)")
    else:
        plan.model = next((groups[g][0] for g in HEAVY_GROUPS if groups[g]), None)
        plan.notes.append(f"no bus model, and {DEFAULT_BUS} cannot be added ({reason.rstrip('.')}): two "
                          f"{plan.model or 'vehicles'} instead")
    if plan.model is None:
        plan.notes.append("no vehicle model to add")
        return plan
    schedule = read_waves(edited, offset)
    failures = []
    for how, number, index, candidate in _candidates(schedule, plan.model):
        try:
            write_waves(edited, offset, candidate)
        except ValueError as error:
            failures.append(str(error))
            continue
        lane = candidate.waves[number].lanes[index]
        plan.schedule = candidate
        plan.lane = f"wave {number + 1}, P{candidate.lane_path(lane)} (source {lane.source}, slot {lane.slot})"
        plan.how = how
        break
    if plan.schedule is None:
        plan.notes.append("no edit fitted: " + (failures[-1] if failures else "no lane to add to"))
    return plan


def plan_all(root: Path, events, levels=None, overrides=None) -> list[BusPlan]:
    """Plans for every event (or the given level numbers), in level order."""
    numbers = level_numbers(events)
    tracks: dict[str, bytes] = {}
    plans = []
    for event in sorted(events, key=lambda e: numbers[e.key]):
        level = numbers[event.key]
        if levels and level not in levels:
            continue
        if overrides and level in overrides:
            plans.append(overrides[level])
            continue
        track = tracks.setdefault(event.track, bgd_path(root, event.track).read_bytes())
        plans.append(plan_event(root, event, level, track))
    return plans


def edits_for(plans, events) -> list:
    """prepare_many entries for the plans that have an edit."""
    by_key = {event.key: event for event in events}
    edits = []
    for plan in plans:
        if not plan.ok:
            continue
        orders = [list(names) for names in plan.groups]
        for model in plan.additions:
            orders[group_of(model)].append(model)
        options = {"expected_orders": plan.groups, "waves": plan.schedule,
                   "expected_waves": plan.original.waves}
        if plan.additions:
            options["model_additions"] = plan.additions
        edits.append((by_key[plan.key], tuple(tuple(n) for n in orders), None, options))
    return edits


def report(plans) -> str:
    done = [p for p in plans if p.ok]
    lines = ["# Smoke-test ISO: two buses in every Crash event", "",
             f"{len(done)} of {len(plans)} events edited. Play each level from the menu with the new ISO "
             "(savestates made with the original ISO bring the old traffic back).", "",
             "| Level | Event | Vehicle | Lane | How | Notes |", "| ---: | --- | --- | --- | --- | --- |"]
    for p in plans:
        lines.append(f"| {p.level} | {p.title} | {p.model or '-'} | {p.lane or '-'} | {p.how or '-'} | "
                     f"{'; '.join(p.notes)} |")
    return "\n".join(lines) + "\n"


def parse_levels(text):
    if not text:
        return None
    try:
        return {int(part) for part in text.split(",") if part.strip()}
    except ValueError as error:
        raise SystemExit("Use --levels with numbers, e.g. --levels 1,8,91") from error


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    add_paths(parser)
    parser.add_argument("--iso", type=Path, help="Original USA ISO that matches the extraction")
    parser.add_argument("--out", type=Path, help="New ISO file to create")
    parser.add_argument("--report", type=Path, help="Markdown report to write (default: next to the ISO)")
    parser.add_argument("--levels", help="Only these level numbers, e.g. 1,8,91")
    parser.add_argument("--dry-run", action="store_true", help="Plan and check the edits, write nothing")
    args = parser.parse_args(argv)
    game, _ = resolve_paths(parser, args)
    if not args.dry_run and not (args.iso and args.out):
        parser.error("give --iso and --out, or --dry-run")
    events = load_crash_events(game)
    plans = plan_all(game, events, parse_levels(args.levels))
    text = report(plans)
    if args.dry_run:
        print(text)
        return 0
    changes = prepare_many(game, edits_for(plans, events))

    def progress(stage, done, total):
        if total and done in (0, total):
            print(f"{stage}: {done * 100 // total}%", flush=True)

    result = export_iso(args.iso, args.out, changes, progress)
    target = args.report or args.out.with_suffix(".md")
    target.write_text(text, encoding="utf-8")
    print(f"Wrote verified ISO {args.out} and report {target}")
    if isinstance(result, dict) and result.get("sha256"):
        print(f"SHA-256 {result['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
