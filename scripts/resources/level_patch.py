"""Level patches: small files that hold only what an edit changed.

An edited ISO made by the editor differs from the original USA release (SLUS-21050) only
inside a few files, which keep their size (native_iso.export_iso). A level patch
(``.b3patch``, JSON) lists, for each of those files, the bytes that differ from the original
file, with the SHA-256 of the original file and of the edited one. It holds no unchanged byte
of the original, so it is a few kilobytes where the ISO is 2.87 GB. Anyone with the original
ISO can build the edited copy from it (``build_iso``), and several patches can go into one ISO:

* each patch is laid over the original files on its own, so two patches combine when they
  change different bytes, or the same bytes to the same values (the executable's track
  lookup, which every level moved to another track needs, is the same in all of them, and
  so are the room for goals above $999,999, the patch for more than 64 crashed vehicles, the
  one that reads a level's own times and the one that opens the World Tour's garage);
* two patches that change one byte to different values are refused, and so are two patches
  that change the same level: taking both would mix two versions of the level;
* a patch made on top of others (the editor's patch of an ISO it built from an edited ISO)
  names, for each file and for the executable, the one those others made; listed after them,
  it continues them.

``Context.owners`` tells which level each changed byte belongs to: the level's row in
STAGEHED.BIN, its record in PRGDATA.BIN, its stage in a track file (the slot in the file's
header, the descriptor sector and the four resources it points to, in the original and in the
edited layout), and its two camera paths (INTRO.KFS by the event key, AFTER.KFS by the level
number). The executable's track lookup patch (track_transfer.patch_track_lookup) is shared by
every moved level, its goal text patch (goal_text.patch_goal_text) by every level with a goal
above $999,999, its crash timer (crash_timer.patch_crash_timer) by every level with times of its
own, its World Tour garage (tour_car.patch_tour_car) by every level whose car the player picks,
and its crash guard (crash_guard.patch_crash_guard), which changes nothing until 64 vehicles have
crashed, by every level. Any other changed byte belongs to no level.

``patch_from_isos`` makes a patch from an edited ISO and the original one (an ISO from any
earlier version of the editor works: they all change files in place); ``make_patch`` makes one
from files in memory, for example an export's change set, and can keep only some levels.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import struct
from typing import Iterable, Mapping

from editor.catalog import decode_identifier, encode_identifier
from resources import crash_guard as cg, crash_timer as ct, goal_text as gt, tour_car as tc, track_transfer as tt
from resources.camera_paths import AFTER, CAMERA_DATA, INTRO, after_key
from resources.crash_events import (
    FIRST_CRASH, STAGE_KEYS, STAGE_STRIDE, STAGE_TABLE, THRESHOLDS_OFFSET, _read_progression, _read_titles,
)
from resources.native_iso import _files, export_iso
from resources.native_traffic import stage_offsets

FORMAT = "burnout3-crash-editor level patch"
VERSION = 1
SUFFIX = ".b3patch"
SERIAL = "SLUS-21050"
STAGEHED = "DATA/STAGEHED.BIN"
PRGDATA = tt.PRGDATA
GLOBALUS = "DATA/GLOBALUS.BIN"
EXECUTABLE = tt.EXECUTABLE
CONTEXT = (STAGEHED, PRGDATA, GLOBALUS, INTRO, AFTER, EXECUTABLE)   # read to tell the owner of a byte
SHARED_LOOKUP = "track lookup"   # owner of the executable's track lookup patch
SHARED_GOALS = "goal text"       # owner of the executable's patch for goals above $999,999
SHARED_GUARD = "crash guard"     # owner of the executable's patch for more than 64 crashed vehicles
SHARED_TIMER = "crash timer"     # owner of the executable's patch that reads the levels' own times
SHARED_GARAGE = "World Tour garage"      # owner of the executable's patch for levels whose car the player picks
RECORD_SIZE = 0x18               # a level's progression record: pair (track, key), index, mode
RESOURCE_PAIRS = 0x3BC           # a stage descriptor's four (size, offset) resource pairs
TRACK_FILE = re.compile(r"TRACKS/(US|EU|AS)/([CMP][0-9]+_V[0-9]+)/GAMEDATA\.BGD")
ISO_PATH = re.compile(r"[A-Z0-9_.-]+(/[A-Z0-9_.-]+)*")
MAX_RUNS = 200_000
MAX_TITLE = 200
CHUNK = 8 * 1024 * 1024


class PatchConflict(ValueError):
    """Two patches change the same level, or the same byte differently."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


def _name(value: int) -> str | None:
    try:
        return decode_identifier(value)
    except ValueError:
        return None


@dataclass(frozen=True)
class FilePatch:
    """The changed bytes of one file: (offset, new bytes) runs over the original file."""
    path: str
    size: int
    original_sha256: str
    patched_sha256: str
    runs: tuple[tuple[int, bytes], ...]

    def apply(self, original: bytes) -> bytes:
        if len(original) != self.size or sha256(original) != self.original_sha256:
            raise ValueError(f"{self.path} on this disc is not the original file the patch was made for "
                             "(use the original USA ISO, SLUS-21050).")
        data = bytearray(original)
        for offset, raw in self.runs:
            data[offset:offset + len(raw)] = raw
        result = bytes(data)
        if sha256(result) != self.patched_sha256:
            raise ValueError(f"{self.path}: the patched file does not match the patch's SHA-256.")
        return result


@dataclass(frozen=True)
class Patch:
    title: str
    files: tuple[FilePatch, ...]
    levels: tuple[dict, ...] = ()        # what the patch changes, level by level (shown to the player)
    executable_sha256: str = ""          # SHA-256 of the executable on the disc the patch was made on
    notes: str = ""
    program: tuple[str, ...] = ()        # which of the executable's own patches it holds (SHARED_LOOKUP...)

    def paths(self) -> tuple[str, ...]:
        return tuple(f.path for f in self.files)

    def same_as(self, other: "Patch") -> bool:
        return {(f.path, f.patched_sha256) for f in self.files} == {(f.path, f.patched_sha256) for f in other.files}


def changed_runs(original: bytes, patched: bytes) -> tuple[tuple[int, bytes], ...]:
    """(offset, new bytes) of every stretch where ``patched`` differs from ``original``."""
    if len(original) != len(patched):
        raise ValueError("An edited file must keep the size of the original.")
    runs: list[tuple[int, bytes]] = []
    step = 4096
    for block in range(0, len(original), step):
        a, b = original[block:block + step], patched[block:block + step]
        if a == b:
            continue
        i, n = 0, len(a)
        while i < n:
            if a[i] == b[i]:
                i += 1
                continue
            j = i
            while j < n and a[j] != b[j]:
                j += 1
            start = block + i
            if runs and runs[-1][0] + len(runs[-1][1]) == start:
                runs[-1] = (runs[-1][0], runs[-1][1] + b[i:j])
            else:
                runs.append((start, b[i:j]))
            i = j
    return tuple(runs)


def _progression(prgdata: bytes) -> list[tuple[int, int, str, str]]:
    """(level, record offset, track, key) of the 100 Crash levels in PRGDATA.BIN."""
    _read_progression(prgdata)   # the editor's own checks of the layout
    groups = _u32(prgdata, 4)
    tiers, tier_count = struct.unpack_from("<2I", prgdata, groups + 8)
    found = []
    for tier in range(tier_count):
        entries, count = struct.unpack_from("<2I", prgdata, tiers + tier * 0x18 + 0x10)
        for entry in range(count):
            record = _u32(prgdata, entries + entry * 0x40 + 0x34)
            track, key = struct.unpack_from("<QQ", prgdata, record)
            level = _u32(prgdata, record + 0x10) - FIRST_CRASH + 1
            found.append((level, record, decode_identifier(track), decode_identifier(key)))
    return found


def _kfs_parts(kfs: bytes, owners: Mapping[int, int]) -> list[tuple[int, int, int]]:
    """(start, end, level) of each camera path's directory entry and data."""
    if len(kfs) < 8:
        return []
    count = _u32(kfs, 0)
    if 8 + 16 * count > min(len(kfs), CAMERA_DATA):
        return []
    parts = []
    for index in range(count):
        key, size, offset = struct.unpack_from("<QII", kfs, 8 + 16 * index)
        level = owners.get(key)
        if level is None:
            continue
        parts.append((8 + 16 * index, 8 + 16 * index + 16, level))
        start = CAMERA_DATA + offset
        parts.append((start, min(len(kfs), start + size), level))
    return parts


def _level_stages(bgd: bytes, keys: Mapping[str, int]) -> list[tuple[int, int, int]]:
    """(index, offset, level) of every stage of a track file that is a Crash level's."""
    try:
        stages = stage_offsets(bgd)
    except ValueError:
        return []
    found = []
    for index, stage in enumerate(stages):
        level = keys.get(_name(_u64(bgd, stage + STAGE_KEYS + 8)) or "")
        if level is None:
            level = keys.get(_name(_u64(bgd, 8 + 8 * index)) or "")
        if level is not None:
            found.append((index, stage, level))
    return found


def _track_parts(bgd: bytes, keys: Mapping[str, int]) -> list[tuple[int, int, int]]:
    """(start, end, level) of every part of a track file that belongs to a Crash level's stage."""
    parts = []
    for index, stage, level in _level_stages(bgd, keys):
        parts += [(8 + 8 * index, 16 + 8 * index, level), (0x198 + 4 * index, 0x19C + 4 * index, level),
                  (stage, stage + 0x800, level)]
        for resource in range(4):
            size, offset = struct.unpack_from("<2I", bgd, stage + RESOURCE_PAIRS + 8 * resource)
            if size and offset + size <= len(bgd):
                parts.append((offset, offset + size, level))
    return parts


def _executable_parts(original: bytes, patched: bytes) -> list[tuple[int, int, str]]:
    """(start, end, owner) of the executable's changed bytes when the editor's own patches, one or
    more, make ``patched`` out of ``original``; [] for any other change. They share no byte."""
    data, parts = original, []
    for owner, patch in ((SHARED_LOOKUP, tt.patch_track_lookup), (SHARED_GOALS, gt.patch_goal_text),
                         (SHARED_GUARD, cg.patch_crash_guard), (SHARED_TIMER, ct.patch_crash_timer),
                         (SHARED_GARAGE, tc.patch_tour_car)):
        try:
            runs = changed_runs(original, patch(original))
        except ValueError:   # not the release the patch was made for
            continue
        if runs and all(patched[offset:offset + len(raw)] == raw for offset, raw in runs):
            parts += [(offset, offset + len(raw), owner) for offset, raw in runs]
            data = patch(data)
    return parts if parts and data == patched else []


def program_patches(original: bytes, patched: bytes) -> tuple[str, ...]:
    """The editor's own patches (SHARED_LOOKUP, SHARED_GOALS...) that make the executable ``patched`` out of
    ``original``."""
    return tuple(dict.fromkeys(owner for _start, _end, owner in _executable_parts(original, patched)))


class Context:
    """What the original game tells about its 100 levels: keys, rows, records and titles."""

    def __init__(self, files: Mapping[str, bytes]):
        missing = [name for name in (STAGEHED, PRGDATA) if name not in files]
        if missing:
            raise ValueError("Missing original files: " + ", ".join(missing))
        levels = _progression(files[PRGDATA])
        self.keys = {key: level for level, _record, _track, key in levels}
        self.tracks = {level: track for level, _record, track, _key in levels}
        self.records = {level: record for level, record, _track, _key in levels}
        try:
            titles = _read_titles(files[GLOBALUS]) if GLOBALUS in files else ()
        except ValueError:
            titles = ()
        self.titles = {n: titles[n - 1].strip() for n in range(1, len(titles) + 1)}
        stagehed = files[STAGEHED]
        self.rows = {}
        for row in range(_u32(stagehed, 0x260)):
            start = STAGE_TABLE + row * STAGE_STRIDE
            level = self.keys.get(_name(_u64(stagehed, start + STAGE_KEYS + 8)) or "")
            if level is not None:
                self.rows[row] = level
        self.cars = self.tour_cars(stagehed)
        try:
            self.car_names = tc.read_names(files[GLOBALUS]) if GLOBALUS in files else {}
        except (ValueError, struct.error):
            self.car_names = {}
        self.intro = {encode_identifier(key): level for key, level in self.keys.items()}
        self.after = {after_key(level): level for level in self.keys.values()}

    def title(self, level: int) -> str:
        return self.titles.get(level, f"Level {level}")

    def parts(self, path: str, original: bytes, patched: bytes) -> list[tuple[int, int, object]]:
        """(start, end, owner) of the parts of one file: a level number or the name of a shared patch."""
        if path == STAGEHED:
            return [(STAGE_TABLE + row * STAGE_STRIDE, STAGE_TABLE + (row + 1) * STAGE_STRIDE, level)
                    for row, level in self.rows.items()]
        if path == PRGDATA:
            return [(record, record + RECORD_SIZE, level) for level, record in self.records.items()]
        if path in (INTRO, AFTER):
            owners = self.intro if path == INTRO else self.after
            return _kfs_parts(original, owners) + _kfs_parts(patched, owners)
        if path == EXECUTABLE:
            return _executable_parts(original, patched)
        if TRACK_FILE.fullmatch(path):
            return _track_parts(original, self.keys) + _track_parts(patched, self.keys)
        return []

    def owners(self, path: str, original: bytes, patched: bytes, runs) -> list[set]:
        """The owners of each run (an empty set: the run belongs to no level)."""
        parts = sorted(self.parts(path, original, patched), key=lambda part: part[0])
        result = []
        for offset, raw in runs:
            end = offset + len(raw)
            result.append({owner for start, stop, owner in parts if start < end and stop > offset})
        return result

    def pieces(self, path: str, original: bytes, patched: bytes, runs) -> tuple[tuple[int, bytes], ...]:
        """The runs cut wherever a part begins or ends: the bytes of two owners can stand side by side."""
        edges = sorted({edge for start, end, _owner in self.parts(path, original, patched) for edge in (start, end)})
        result = []
        for offset, raw in runs:
            end = offset + len(raw)
            cuts = [offset, *edges[bisect_right(edges, offset):bisect_left(edges, end)], end]
            result += [(a, raw[a - offset:b - offset]) for a, b in zip(cuts, cuts[1:])]
        return tuple(result)

    def moved(self, patched_prgdata: bytes | None) -> dict[int, str]:
        """Levels whose progression record names another track: level -> new track."""
        if patched_prgdata is None:
            return {}
        return {level: track for level, _record, track, _key in _progression(patched_prgdata)
                if track != self.tracks.get(level)}

    def big_goals(self, stagehed: bytes | None) -> set[int]:
        """Levels with a goal above $999,999 in a STAGEHED.BIN (resources/goal_text.py)."""
        if stagehed is None:
            return set()
        return {level for row, level in self.rows.items() if gt.big_goals(
            struct.unpack_from("<3f", stagehed, STAGE_TABLE + row * STAGE_STRIDE + THRESHOLDS_OFFSET))}

    def tour_cars(self, stagehed: bytes) -> dict[int, tuple]:
        """The World Tour's car of each level in a STAGEHED.BIN (resources/tour_car.py)."""
        cars = {}
        for row, level in self.rows.items():
            try:
                cars[level] = tc.read_car(stagehed, STAGE_TABLE + row * STAGE_STRIDE)
            except ValueError:
                pass
        return cars

    def new_cars(self, stagehed: bytes | None) -> dict[int, tuple]:
        """The levels an edited STAGEHED.BIN gives another World Tour car: level -> (category, model)."""
        if stagehed is None:
            return {}
        return {level: car for level, car in self.tour_cars(stagehed).items() if car != self.cars.get(level)}

    def own_times(self, patched_files: Mapping[str, bytes]) -> dict[int, tuple]:
        """The levels with times of their own in the edited track files (resources/crash_timer.py)."""
        times = {}
        for path, data in patched_files.items():
            if not TRACK_FILE.fullmatch(path):
                continue
            for _index, stage, level in _level_stages(data, self.keys):
                try:
                    found = ct.read_times(data, stage)
                except (ValueError, struct.error):
                    continue
                if found != ct.GAME_TIMES:
                    times[level] = found
        return times


def _level_summary(context: Context, found: Mapping[int, set], moved: Mapping[int, str],
                   edited: Mapping[str, bytes]) -> tuple[dict, ...]:
    """What the patches tell of each level they change; ``edited``: path -> bytes of the edited files."""
    summary = []
    big, times = context.big_goals(edited.get(STAGEHED)), context.own_times(edited)
    cars = context.new_cars(edited.get(STAGEHED))
    for level in sorted(found):
        item = dict(level=level, title=context.title(level), track=context.tracks.get(level, ""),
                    files=sorted(found[level]))
        if level in moved:
            item["moved_to_track"] = moved[level]
        if level in big:
            item["big_goals"] = True
        if level in cars:
            item["tour_car"] = tc.car_text(cars[level], context.car_names)
        if level in times:
            item["times"] = list(times[level])
        summary.append(item)
    return tuple(summary)


def make_patch(original_files: Mapping[str, bytes], patched_files: Mapping[str, bytes], title: str, *,
               levels: Iterable[int] | None = None, notes: str = "") -> Patch:
    """A patch with what ``patched_files`` (path -> edited bytes) changed in the original files.

    ``original_files`` holds the original of every edited file and the CONTEXT files that exist.
    ``levels`` keeps only the bytes of those level numbers (and the executable's track lookup
    when one of them is moved to another track, its goal text room when one has a goal above
    $999,999, its crash timer when one has times of its own, its World Tour garage when the
    player picks the car of one, and its crash guard); a changed byte that belongs to no level
    then stops the patch, since it could be needed by any level.
    """
    context = Context(original_files)
    wanted = None if levels is None else set(levels)
    if wanted is not None and not wanted <= set(context.tracks):
        raise ValueError("Levels run from 1 to 100.")
    moved = context.moved(patched_files.get(PRGDATA))
    cars = context.new_cars(patched_files.get(STAGEHED))
    needed = {SHARED_LOOKUP: set(moved), SHARED_GOALS: context.big_goals(patched_files.get(STAGEHED)),
              SHARED_TIMER: set(context.own_times(patched_files)),
              SHARED_GARAGE: {level for level, car in cars.items() if tc.opens_garage(car)}}
    files, found, program = [], {}, ()
    for path in sorted(patched_files):
        original, patched = original_files[path], patched_files[path]
        runs = changed_runs(original, patched)
        if not runs:
            continue
        if wanted is not None:
            runs = context.pieces(path, original, patched, runs)
        owners = context.owners(path, original, patched, runs)
        if wanted is not None:
            keep = []
            for run, owner in zip(runs, owners):
                if not owner:
                    raise ValueError(f"{path} has changes at 0x{run[0]:X} that belong to no level; "
                                     "make a patch of the whole ISO instead.")
                if (owner & wanted or SHARED_GUARD in owner
                        or any(name in owner and levels & wanted for name, levels in needed.items())):
                    keep.append((run, owner))
            if not keep:
                continue
            owners, data = [owner for _run, owner in keep], bytearray(original)
            for (offset, raw), _owner in keep:
                data[offset:offset + len(raw)] = raw
            patched = bytes(data)
            runs = changed_runs(original, patched)
        for owner in owners:
            for level in owner:
                if isinstance(level, int):
                    found.setdefault(level, set()).add(path)
        files.append(FilePatch(path, len(original), sha256(original), sha256(patched), runs))
        if path == EXECUTABLE:
            program = program_patches(original, patched)
    if not files or (wanted is not None and not found):
        raise ValueError("The edited files are the same as the original ones: there is nothing to patch.")
    if len(title) > MAX_TITLE:
        raise ValueError(f"Use a title of at most {MAX_TITLE} characters.")
    exe = original_files.get(EXECUTABLE)
    return Patch(title, tuple(files), _level_summary(context, found, moved, patched_files),
                 sha256(exe) if exe is not None else "", notes, program)


def combine(original_files: Mapping[str, bytes], patches: Iterable[Patch]) -> tuple[dict[str, bytes], tuple[dict, ...]]:
    """(path -> bytes with every patch laid over the original, the levels changed).

    A patch's file either starts from the original file (the patch was made on the original
    game: it is laid over the original on its own and merged byte by byte) or from the file as
    the patches listed before it left it (the patch was made on top of them, for example by the
    editor from an ISO built from those patches: it continues them, so it may change their
    levels and bytes). The executable a patch names is likewise the original one or the one the
    patches before it make (an edited ISO with a moved level has the track lookup in it).
    Identical patches count once. Raises PatchConflict when two patches made on the original
    change the same level, or the same byte to different values.
    """
    context = Context(original_files)
    unique: list[Patch] = []
    for patch in patches:
        if not any(patch.same_as(seen) for seen in unique):
            unique.append(patch)
    if not unique:
        raise ValueError("Choose at least one patch.")
    current: dict[str, bytes] = {}
    written: dict[str, dict[int, tuple[int, str]]] = {}
    claims: dict[int, str] = {}
    found: dict[int, set] = {}
    moved: dict[int, str] = {}
    for patch in unique:
        if patch.executable_sha256 and EXECUTABLE in original_files and patch.executable_sha256 not in {
                sha256(original_files[EXECUTABLE]), sha256(current.get(EXECUTABLE, original_files[EXECUTABLE]))}:
            raise ValueError(f"{patch.title}: made on a disc with another executable: another version of the "
                             "game, or an edited ISO (then add the patches of that ISO).")
        alone: set[int] = set()
        continued: set[int] = set()
        steps = []
        for item in patch.files:
            if item.path not in original_files:
                raise ValueError(f"{patch.title}: {item.path} is not on the original disc.")
            original = original_files[item.path]
            now = current.get(item.path, original)
            if len(original) == item.size and sha256(original) == item.original_sha256:
                base, on_top = original, False
            elif item.path in current and sha256(now) == item.original_sha256:
                base, on_top = now, True
            else:
                raise ValueError(f"{patch.title}: {item.path} is neither the original file nor the file the "
                                 "patches listed before it make (the patch was made on top of other edits: "
                                 "list their patches first).")
            patched = item.apply(base)
            for owner in context.owners(item.path, base, patched, item.runs):
                for level in owner:
                    if isinstance(level, int):
                        (continued if on_top else alone).add(level)
                        found.setdefault(level, set()).add(item.path)
            steps.append((item, now, base, on_top, patched))
        for level in sorted(alone - continued):
            if level in claims:
                raise PatchConflict(f"Level {level} ({context.title(level)}) is changed by both "
                                    f"{claims[level]} and {patch.title}: keep only one of them.")
        for item, now, base, on_top, patched in steps:
            data = bytearray(now)
            claimed = written.setdefault(item.path, {})
            for offset, raw in item.runs:
                for position, value in enumerate(raw, offset):
                    if value == base[position]:
                        continue   # an unchanged byte: another patch may change it
                    previous = claimed.get(position)
                    if not on_top and previous is not None and previous[0] != value:
                        raise PatchConflict(f"{item.path}: {previous[1]} and {patch.title} change the byte at "
                                            f"0x{position:X} differently.")
                    claimed[position] = (value, patch.title)
                    data[position] = value
            current[item.path] = bytes(data)
            if item.path == PRGDATA:
                moved.update(context.moved(patched))
        for level in alone | continued:
            claims[level] = patch.title
    result = {path: data for path, data in current.items() if data != original_files[path]}
    return result, _level_summary(context, found, moved, result)


# --- files -----------------------------------------------------------------------------------------

def patch_to_dict(patch: Patch) -> dict:
    return {
        "format": FORMAT, "version": VERSION,
        "game": {"serial": SERIAL, "executable_sha256": patch.executable_sha256},
        "title": patch.title, "notes": patch.notes, "levels": list(patch.levels), "program": list(patch.program),
        "files": [{"path": f.path, "size": f.size, "original_sha256": f.original_sha256,
                   "patched_sha256": f.patched_sha256,
                   "runs": [f"{offset:X}:{raw.hex()}" for offset, raw in f.runs]} for f in patch.files],
    }


def _hex64(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def patch_from_dict(data) -> Patch:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("This is not a Burnout 3 Crash editor level patch.")
    if data.get("version") != VERSION:
        raise ValueError("This patch was made by a newer version of the editor.")
    game = data.get("game")
    if not isinstance(game, dict) or game.get("serial") != SERIAL:
        raise ValueError(f"This patch is for another release of the game (this editor reads {SERIAL}).")
    exe = game.get("executable_sha256", "")
    title, notes = data.get("title"), data.get("notes", "")
    levels, program = data.get("levels", []), data.get("program", [])       # (no "program" before version 1.3)
    if (not isinstance(title, str) or not title.strip() or len(title) > MAX_TITLE or not isinstance(notes, str)
            or (exe and not _hex64(exe)) or not isinstance(levels, list)
            or not all(isinstance(item, dict) for item in levels)
            or not isinstance(program, list) or not all(isinstance(name, str) for name in program)):
        raise ValueError("The patch's title, notes or level list is invalid.")
    files, seen, total = [], set(), 0
    for item in data.get("files") or []:
        if not isinstance(item, dict):
            raise ValueError("Invalid file entry in the patch.")
        path, size, runs = item.get("path"), item.get("size"), item.get("runs")
        if (not isinstance(path, str) or not ISO_PATH.fullmatch(path) or ".." in path.split("/") or path in seen
                or type(size) is not int or size <= 0 or not isinstance(runs, list) or not runs
                or not _hex64(item.get("original_sha256")) or not _hex64(item.get("patched_sha256"))):
            raise ValueError(f"Invalid file entry in the patch: {path!r}.")
        seen.add(path)
        parsed, end = [], 0
        for run in runs:
            try:
                offset_text, raw_text = run.split(":")
                offset, raw = int(offset_text, 16), bytes.fromhex(raw_text)
            except (AttributeError, ValueError) as exc:
                raise ValueError(f"Invalid run in the patch's {path}.") from exc
            if not raw or offset < end or offset + len(raw) > size:
                raise ValueError(f"The runs of {path} overlap or go past the end of the file.")
            parsed.append((offset, raw))
            end = offset + len(raw)
        total += len(parsed)
        if total > MAX_RUNS:
            raise ValueError("The patch has too many changes for a level patch.")
        files.append(FilePatch(path, size, item["original_sha256"], item["patched_sha256"], tuple(parsed)))
    if not files:
        raise ValueError("The patch changes no file.")
    return Patch(title.strip(), tuple(files), tuple(levels), exe, notes, tuple(program))


def save_patch(patch: Patch, path: Path) -> Path:
    """Write ``patch`` to a new file (never replaces one) and read it back."""
    path = Path(path)
    if path.suffix.lower() != SUFFIX:
        raise ValueError(f"Choose a file name ending in {SUFFIX}.")
    text = json.dumps(patch_to_dict(patch), indent=1, ensure_ascii=False) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(text)
    if not load_patch(path).same_as(patch):
        raise OSError(f"Could not verify {path}.")
    return path


def load_patch(path: Path) -> Patch:
    path = Path(path)
    if path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError(f"{path.name} is too large for a level patch.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path.name} is not a level patch.") from exc
    return patch_from_dict(data)


GUARD_LINE = "The game's program: more than 64 vehicles can crash"


def moved_mark(item) -> str:
    """What the list of a patch's levels says of one that is on another track ("" for the rest)."""
    track = item.get("moved_to_track")
    if not track:
        return ""
    alone = "one player only, " if tt.one_player_only(str(track)) else ""
    return f"moved to {track}, {alone}NOT VALIDATED"


def level_line(item) -> str:
    """One line on a level of a patch's list: its number, its title and what is special about it."""
    marks = [moved_mark(item)] if moved_mark(item) else []
    if item.get("big_goals"):
        marks.append(f"goals above ${gt.MAX_GOAL:,}")
    if item.get("tour_car"):
        marks.append(f"World Tour car: {item['tour_car']}")
    times = item.get("times")
    if isinstance(times, (list, tuple)) and len(times) == 2:
        marks.append(f"own time: {times[0]} s to hit something, {times[1]} s after the crash")
    return f"{item.get('level', '?')}. {item.get('title', '')}" + (f" ({'; '.join(marks)})" if marks else "")


def describe(patch: Patch) -> str:
    """One line per level the patch changes (as recorded when it was made)."""
    lines = [level_line(item) for item in patch.levels]
    if SHARED_GUARD in patch.program:
        lines.append(GUARD_LINE)        # ASSUMPTION A-0006 (crash_guard.py)
    return "\n".join(lines) if lines else "No level (other changes only)."


# --- ISOs ------------------------------------------------------------------------------------------

def read_iso_files(iso: Path, names: Iterable[str]) -> dict[str, bytes]:
    """The named files of a Burnout 3 USA ISO (names that are not on it are left out)."""
    result = {}
    with Path(iso).open("rb") as stream:
        table = _files(stream)
        for name in names:
            if name not in table:
                continue
            start, size = table[name]
            stream.seek(start)
            data = stream.read(size)
            if len(data) != size:
                raise ValueError(f"The ISO ended inside {name}.")
            result[name] = data
    return result


def changed_files(original_iso: Path, edited_iso: Path, progress=None) -> list[str]:
    """Files whose bytes differ between two ISOs with the same layout (every byte is compared)."""
    with Path(original_iso).open("rb") as first, Path(edited_iso).open("rb") as second:
        table = _files(first)
        if _files(second) != table:
            raise ValueError("The two ISOs do not have the same files in the same places: the edited one "
                             "was not made by changing files in place, as the editor does.")
        size = first.seek(0, 2)
        if second.seek(0, 2) != size:
            raise ValueError("The two ISOs have different sizes.")
        first.seek(0)
        second.seek(0)
        extents = sorted((start, start + length, name) for name, (start, length) in table.items() if length)
        changed, outside, position = set(), [], 0
        while position < size:
            a, b = first.read(CHUNK), second.read(CHUNK)
            if a != b:
                for block in range(0, len(a), 2048):
                    if a[block:block + 2048] == b[block:block + 2048]:
                        continue
                    sector = position + block
                    names = [name for start, end, name in extents if start <= sector < end]
                    if names:
                        changed.update(names)
                    else:
                        outside.append(sector)
            position += len(a)
            if progress is not None:
                progress("comparing", position, size)
        if outside:
            raise ValueError("The edited ISO changed bytes outside its files (sector "
                             f"{outside[0] // 2048}); it cannot be made into a level patch.")
    return sorted(changed)


def patch_from_isos(original_iso: Path, edited_iso: Path, title: str | None = None, *,
                    levels: Iterable[int] | None = None, progress=None) -> Patch:
    """A patch with everything an edited ISO changed in the original one."""
    names = changed_files(original_iso, edited_iso, progress)
    if not names:
        raise ValueError("The two ISOs are identical.")
    originals = read_iso_files(original_iso, set(names) | set(CONTEXT))
    edited = read_iso_files(edited_iso, names)
    return make_patch(originals, edited, title or Path(edited_iso).stem, levels=levels)


def ordered(original_files: Mapping[str, bytes], patches: Iterable[Patch]) -> list[Patch]:
    """``patches`` with those made on the original game first, then those made on top of others
    (each group in the order given). A patch made on an edited ISO goes after them even when it
    changes only files that ISO left alone: it names that ISO's executable."""
    hashes = {path: sha256(data) for path, data in original_files.items()}
    exe = hashes.get(EXECUTABLE)
    patches = list(patches)
    first = [p for p in patches if all(f.original_sha256 == hashes.get(f.path) for f in p.files)
             and (not p.executable_sha256 or exe is None or p.executable_sha256 == exe)]
    return first + [p for p in patches if not any(p is q for q in first)]


def build_iso(original_iso: Path, patches: Iterable[Patch], destination: Path, progress=None) -> dict:
    """Lay ``patches`` over the original ISO and write a verified copy at ``destination``."""
    patches = list(patches)
    names = set(CONTEXT)
    for patch in patches:
        names.update(patch.paths())
    originals = read_iso_files(original_iso, names)
    merged, levels = combine(originals, ordered(originals, patches))
    changes = {path: (originals[path], data) for path, data in merged.items()}
    if not changes:
        raise ValueError("The patches change nothing.")
    result = export_iso(Path(original_iso), Path(destination), changes, progress=progress)
    program = program_patches(*changes[EXECUTABLE]) if EXECUTABLE in changes else ()
    return dict(result, levels=levels, program=program)
