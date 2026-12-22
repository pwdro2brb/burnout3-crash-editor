"""Prepare fixed-size edits to the two native USA Crash event resources."""
from __future__ import annotations

from pathlib import Path
import re
import struct
import tempfile

from editor.catalog import encode_identifier
from resources import camera_paths as cam, crash_timer as ct, tour_car as tc, track_transfer as tt
from resources.crash_events import (
    CrashEvent, CRASHBREAKER_OFFSET, STAGE_KEYS, STAGE_STRIDE, THRESHOLDS_OFFSET, bgd_path, stagehed_path,
)
from resources.crash_guard import patch_crash_guard
from resources.native_traffic import read_groups, reorder_groups
from resources.goal_text import MAX_BIG_GOAL, MAX_GOAL, big_goals as needs_wide_text, patch_goal_text
from resources.model_swap import add_models, replace_models
from resources.start_grid import read_grid, write_grid
from resources.traffic_waves import read_waves, write_waves


def _checked_descriptor(data, start, event, values, wrecks):
    pair = struct.pack("<QQ", encode_identifier(event.track), encode_identifier(event.key))
    if (start < 0 or start + STAGE_STRIDE > len(data)
            or data[start + STAGE_KEYS:start + STAGE_KEYS + 16] != pair
            or data[start + THRESHOLDS_OFFSET:start + THRESHOLDS_OFFSET + 12] != struct.pack("<3f", *values)
            or (wrecks is not None and struct.unpack_from("<I", data, start + CRASHBREAKER_OFFSET)[0] != wrecks)):
        raise ValueError("The event files changed. Reopen the extracted folder.")


def prepare_changes(root: Path, event: CrashEvent, orders, thresholds=None, *,
                    expected_orders=None, crashbreaker_wrecks=None, waves=None, expected_waves=None,
                    model_swaps=None, model_additions=None, start_grid=None, start_grid_from=None,
                    expected_start_grid=None, camera_moves=(), camera_rail=None, camera_points=None, level=None,
                    transfer=None, big_goals=False, crash_guard=False, tour_car=None, times=None, current=None):
    """Return relative path -> (source, replacement). Omitted fields retain each original value.

    ``waves`` is a WaveSchedule from resources.traffic_waves; ``expected_waves``
    guards against a track file that changed since the schedule was read.
    ``model_swaps`` maps an original model to a model of the same group from
    another event (resources.model_swap); ``model_additions`` lists models the
    event should also load. Both are applied first, so ``orders`` and ``waves``
    use the final names.

    ``start_grid`` (resources.start_grid.StartGrid) replaces the start, pickups and
    ramps; ``start_grid_from`` (an event of the same track) first copies that
    event's whole resource 0, as the play test did, except for the level's own times;
    ``expected_start_grid`` guards against a track file that changed since it was read.

    ``camera_rail`` is the camera rail of "Move the whole level" (resources/relocate.py): the
    level's intro camera (DATA/INTRO.KFS) and score camera (DATA/AFTER.KFS, found by ``level``,
    the level number 1-100) are laid along the car's road at the new place. Without it,
    ``camera_moves`` (the movers of the moves, in order) move and turn both cameras like the start.
    ``camera_points`` (camera_paths.DrawnCameras) then lays the cameras it has a path for through the
    points drawn in the editor. All three need ``level``.

    ``transfer`` = (track, movers) moves the level to another track first (experimental,
    resources/track_transfer.py, NOT VALIDATED): that track's file gets the level's stage, with
    its race gates moved by ``movers``, next to the track's own levels if it has any, and the
    slot's pair in STAGEHED.BIN and PRGDATA.BIN names it; the executable gets the patched track
    lookup (ASSUMPTION A-0002), without which the Crash menus load the track the key's characters
    name. Every other option then applies to the level there: ``waves``, ``start_grid``,
    ``expected_start_grid`` and the model options in that track's terms, ``expected_orders`` and
    the goals as on the level's own track (``expected_waves`` is not checked).

    ``big_goals`` allows goals above MAX_GOAL, up to MAX_BIG_GOAL (experimental,
    resources/goal_text.py): the executable then gets more room for the goals' texts in the
    briefing (ASSUMPTION A-0005, confirmed by a play test).

    ``crash_guard`` also patches the executable so that the game goes on when more than 64
    vehicles crash (experimental, resources/crash_guard.py, ASSUMPTION A-0006, confirmed by a
    play test). It is the same patch for every level, and it can be the only change.

    ``tour_car`` ((category, model), resources/tour_car.py) is the car the World Tour gives the
    player on this level. Without a model the player picks it: the executable then gets the patch
    that opens the car screen (experimental, ASSUMPTION A-0008).

    ``times`` (whole seconds to hit something and after the crash, resources/crash_timer.py) are the
    level's own. Other times than the game's need the executable's patch that reads them
    (experimental, ASSUMPTION A-0007).

    ``current`` chains several events into one export: a dict of relative path ->
    bytes already edited by earlier calls. This call starts from those bytes,
    stores its result there and still reports (original file, edited) pairs.
    """
    if transfer is not None:
        if start_grid_from is not None:
            raise ValueError("A level moved to another track keeps its own start grid; copy it before the move.")
        current = {} if current is None else current
        # ASSUMPTION A-0001 (track_transfer.py): the stage the level takes there is not used offline.
        event = tt.stage_for_export(root, event, transfer[0], transfer[1], current)
        expected_waves = None
    stage_path = stagehed_path(root)
    track_path = bgd_path(root, event.track)
    stage_rel, track_rel = (path.relative_to(root).as_posix() for path in (stage_path, track_path))
    original_stage = stage_path.read_bytes()
    original_track = track_path.read_bytes()
    stage = current.get(stage_rel, original_stage) if current is not None else original_stage
    track = current.get(track_rel, original_track) if current is not None else original_track
    _checked_descriptor(stage, event.stage_offset, event, event.thresholds, event.crashbreaker_wrecks)
    _checked_descriptor(track, event.bgd_stage_offset, event, event.bgd_thresholds, event.bgd_crashbreaker_wrecks)
    if struct.unpack_from("<I", track, event.bgd_stage_offset + 0x3C8)[0] != event.event_offset:
        raise ValueError("The traffic block moved. Reopen the extracted folder.")
    if expected_orders is not None and read_groups(track, event.event_offset) != expected_orders:
        raise ValueError("The original model order changed. Reopen the extracted folder.")
    if expected_waves is not None and read_waves(track, event.event_offset).waves != expected_waves:
        raise ValueError("The event's traffic waves changed on disk. Reopen the extracted folder.")
    edited_track = replace_models(track, event.event_offset, model_swaps or {})
    if model_additions:
        edited_track = add_models(edited_track, event.event_offset, model_additions)
    edited_track = reorder_groups(edited_track, event.event_offset, orders)
    if waves is not None:
        if not any(lane.vehicles for wave in waves.waves for lane in wave.lanes):
            raise ValueError(f"{event.title.strip()}: the level has no traffic vehicles (the game's own levels have 15 "
                             "or more). Add some in Traffic waves before you export it.")
        edited_track = write_waves(edited_track, event.event_offset, waves)
    if expected_start_grid is not None and read_grid(track, event.bgd_stage_offset) != expected_start_grid:
        raise ValueError("The event's start grid changed on disk. Reopen the extracted folder.")
    if start_grid_from is not None:
        if start_grid_from.track != event.track:
            raise ValueError("A start grid can only be copied from an event of the same track.")
        size, target = struct.unpack_from("<2I", original_track, event.bgd_stage_offset + 0x3BC)
        source_size, source = struct.unpack_from("<2I", original_track, start_grid_from.bgd_stage_offset + 0x3BC)
        if size != source_size or target + size > len(edited_track) or source + size > len(original_track):
            raise ValueError("The two start grids have different sizes.")
        copied = bytearray(original_track[source:source + size])
        own_times = slice(ct.TIMES, ct.TIMES + ct.TIMES_SIZE)
        copied[own_times] = edited_track[target:target + size][own_times]
        edited_track = edited_track[:target] + bytes(copied) + edited_track[target + size:]
    if start_grid is not None:
        edited_track = write_grid(edited_track, event.bgd_stage_offset, start_grid)
    if times is not None:
        edited_track = ct.write_times(edited_track, event.bgd_stage_offset, times)
    fields = []
    if thresholds is not None:
        if event.thresholds != event.bgd_thresholds:
            raise ValueError("The two goal tables differ for this event.")
        if (len(thresholds) != 3 or any(type(n) is not int or not 0 < n <= 0x7fffffff for n in thresholds)
                or not thresholds[0] > thresholds[1] > thresholds[2]):
            raise ValueError("Use three positive whole-number goals in decreasing order.")
        if needs_wide_text(thresholds) and not big_goals:
            raise ValueError(f"Goals can be at most {MAX_GOAL:,}: the game writes each medal's goal into a "
                             "10-character text, so $1,000,000 runs into the next one (a gold of 1,400,000 "
                             "showed as $1,400,000$850,000). The experimental mode for bigger goals goes past it.")
        if max(thresholds) > MAX_BIG_GOAL:
            raise ValueError(f"Goals can be at most {MAX_BIG_GOAL:,}, even in the experimental mode.")
        raw = struct.pack("<3f", *thresholds)
        if struct.unpack("<3f", raw) != tuple(thresholds):
            raise ValueError("One of the goals loses precision in the game's number format.")
        fields.append((THRESHOLDS_OFFSET, raw))
    if crashbreaker_wrecks is not None:
        if event.crashbreaker_wrecks is None or event.crashbreaker_wrecks != event.bgd_crashbreaker_wrecks:
            raise ValueError("Both tables must confirm the same Crashbreaker value.")
        if type(crashbreaker_wrecks) is not int or not 6 <= crashbreaker_wrecks <= 15:
            raise ValueError("Use between 6 and 15 wrecks for the Crashbreaker.")
        fields.append((CRASHBREAKER_OFFSET, struct.pack("<I", crashbreaker_wrecks)))
    if tour_car is not None:
        here, there = event.stage_offset + tc.CAR, event.bgd_stage_offset + tc.CAR
        if stage[here:here + tc.CAR_SIZE] != track[there:there + tc.CAR_SIZE]:
            raise ValueError("The two tables of this event name different World Tour cars.")
        fields.append((tc.CAR, tc.car_bytes(tour_car)))
    edited_stage = stage
    for offset, raw in fields:
        stage_pos = event.stage_offset + offset
        track_pos = event.bgd_stage_offset + offset
        edited_stage = edited_stage[:stage_pos] + raw + edited_stage[stage_pos + len(raw):]
        edited_track = edited_track[:track_pos] + raw + edited_track[track_pos + len(raw):]
    cameras = {}
    if camera_rail is not None or camera_moves or camera_points is not None:
        if level is None:
            raise ValueError("The level number is needed to move the score camera.")
        try:
            if camera_rail is not None:
                cameras = cam.rail_level_cameras(root, event.key, level, camera_rail, current)
            elif camera_moves:
                cameras = cam.move_level_cameras(root, event.key, level, camera_moves, current)
            if camera_points is not None:
                cameras.update(cam.draw_level_cameras(root, event.key, level, camera_points,
                                                      {**(current or {}), **cameras}))
        except ValueError as exc:
            raise ValueError(f"{event.title.strip()}: {exc}") from exc
    executable = None
    program = []         # (what needs it, the patch of the game's program)
    if thresholds is not None and needs_wide_text(thresholds):
        # ASSUMPTION A-0005 (goal_text.py): the briefing then shows goals of seven digits right.
        program.append((f"goals above {MAX_GOAL:,}", patch_goal_text))
    if crash_guard:
        # ASSUMPTION A-0006 (crash_guard.py): the game then goes on past 64 crashed vehicles.
        program.append(("more than 64 crashed vehicles", patch_crash_guard))
    if times is not None and tuple(times) != ct.GAME_TIMES:
        # ASSUMPTION A-0007 (crash_timer.py): the level then lasts as long as its own times say.
        program.append(("a level's own times", ct.patch_crash_timer))
    if tour_car is not None and tc.opens_garage(tour_car):
        # ASSUMPTION A-0008 (tour_car.py): the World Tour then asks for the car before the level.
        program.append(("a World Tour car the player picks", tc.patch_tour_car))
    if program:
        try:
            original_executable = (Path(root) / tt.EXECUTABLE).read_bytes()
        except OSError as exc:
            reasons = " and ".join(reason for reason, _patch in program)
            raise ValueError(f"{reasons[0].upper()}{reasons[1:]} also change the game's executable, and this "
                             f"folder has no {tt.EXECUTABLE}.") from exc
        executable = (current or {}).get(tt.EXECUTABLE) or original_executable
        for _reason, patch in program:
            executable = patch(executable)
    camera_originals = {rel: (Path(root) / rel).read_bytes() for rel in cameras}
    cameras_moved = any(data != (current or {}).get(rel, camera_originals[rel]) for rel, data in cameras.items())
    patched = executable is not None and executable != original_executable
    if stage == edited_stage and track == edited_track and not cameras_moved and transfer is None and not patched:
        raise ValueError("Change a model, a goal, the Crashbreaker count, the World Tour car, the time, a traffic wave "
                         "or the start and pickups before exporting."
                         + (" The game's program already lets more than 64 vehicles crash." if crash_guard else ""))
    if current is not None:
        current[stage_rel], current[track_rel] = edited_stage, edited_track
        current.update(cameras)
        if executable is not None:
            current[tt.EXECUTABLE] = executable
    changes = {rel: (old, new)
               for rel, old, new in ((stage_rel, original_stage, edited_stage), (track_rel, original_track, edited_track),
                                     *((rel, camera_originals[rel], data) for rel, data in cameras.items()))
               if old != new}
    if transfer is not None:
        changes[tt.PRGDATA] = ((Path(root) / tt.PRGDATA).read_bytes(), current[tt.PRGDATA])
        # ASSUMPTION A-0002 (track_transfer.py): the patched lookup makes the Crash menus load the new track.
        changes[tt.EXECUTABLE] = ((Path(root) / tt.EXECUTABLE).read_bytes(), current[tt.EXECUTABLE])
    elif executable is not None and executable != original_executable:
        changes[tt.EXECUTABLE] = (original_executable, executable)
    return changes


def prepare_many(root: Path, edits) -> dict:
    """Combine the edits of several events into one change set.

    ``edits`` is a sequence of ``(event, orders, thresholds, options)`` where
    ``options`` are prepare_changes keyword arguments. Events that share a
    track file (or STAGEHED.BIN) are applied one after the other.
    """
    current, changes = {}, {}
    keys = set()
    for event, orders, thresholds, options in edits:
        if event.key in keys:
            raise ValueError(f"Event {event.key} is listed twice.")
        keys.add(event.key)
        for rel, pair in prepare_changes(root, event, orders, thresholds, current=current, **options).items():
            changes[rel] = (pair[0], pair[1])
    for rel in changes:
        changes[rel] = (changes[rel][0], current[rel])
    if not changes:
        raise ValueError("None of the events has a change to export.")
    return changes


def export_resources(root: Path, parent: Path, event, changes) -> Path:
    """Create a unique directory, verifying each exported file against the planned bytes.

    ``event`` is one CrashEvent or a sequence of them (one export for several events).
    """
    root, parent = root.resolve(), parent.resolve()
    events = list(event) if isinstance(event, (list, tuple)) else [event]
    if parent.is_relative_to(root):
        raise ValueError("Choose an output folder outside the game extraction.")
    if not events or any(not re.fullmatch(r"1G[A-Z0-9]{10}", item.key) for item in events):
        raise ValueError("Invalid event key for export.")
    event = events[0]
    allowed = {stagehed_path(root).relative_to(root).as_posix()}
    allowed |= {bgd_path(root, item.track).relative_to(root).as_posix() for item in events}
    allowed |= {cam.INTRO, cam.AFTER}   # the level's cameras, when "Move the whole level" moved them
    # The slot's pair and the track lookup, when a level moved to another track; the program's other patches.
    allowed |= {tt.PRGDATA, tt.EXECUTABLE}
    if not changes or not all(rel in allowed or re.fullmatch(r"TRACKS/(US|EU|AS)/[CMP][0-9]+_V[0-9]+/GAMEDATA\.BGD", rel)
                              for rel in changes):
        raise ValueError("Unexpected files in the export.")
    for rel, (source, replacement) in changes.items():
        if not isinstance(source, bytes) or not isinstance(replacement, bytes) or len(source) != len(replacement):
            raise ValueError("The original size of " + rel + " must be preserved.")
        if (root / rel).read_bytes() != source:
            raise ValueError("The source resource changed. Reopen the extracted folder.")
    # A fresh directory isolates concurrent exports and never replaces an existing file.
    directory = Path(tempfile.mkdtemp(prefix=event.key + "-", dir=parent))
    created = []
    try:
        for rel, (_, replacement) in changes.items():
            dest = directory / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as output:
                created.append(dest)
                output.write(replacement)
            if dest.read_bytes() != replacement:
                raise OSError("Could not verify the copy of " + rel)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        for path in sorted(directory.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if path.is_dir():
                path.rmdir()
        directory.rmdir()
        raise
    return directory
