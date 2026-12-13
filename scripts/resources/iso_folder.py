"""Open an ISO in the editor: copy the files the editor reads from it into a folder.

The editor reads an extracted game folder, and its ISO export checks that the files it changes
are, on the ISO chosen as the source, the ones it read. So to keep editing an ISO the editor
already changed (or one merged from level patches), the folder must come from that ISO. Instead
of the whole disc (2.7 GB), ``extract`` copies only what the editor reads, about 640 MB: the
executable, STAGEHED/PRGDATA/GLOBALUS, the two camera files, every track's GAMEDATA.BGD and
STREAMED.DAT, and the traffic models (PVEH). A note in the folder (``SOURCE_NOTE``) names the ISO,
so the editor can offer it as the source when it builds the next copy (``source_iso``); the ISO
itself is only read.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re

from resources.native_iso import _files

SOURCE_NOTE = "editor-source.json"
EDITOR_FILES = re.compile(
    r"SLUS_210\.50|SYSTEM\.CNF|DATA/(STAGEHED|PRGDATA|GLOBALUS)\.BIN|DATA/(INTRO|AFTER)\.KFS"
    r"|TRACKS/TLIST\.BIN|TRACKS/(US|EU|AS)/[CMP][0-9]+_V[0-9]+/(GAMEDATA\.BGD|STREAMED\.DAT)|PVEH/[A-Z0-9_./-]+")
CHUNK = 4 * 1024 * 1024


def _identity(iso: Path) -> dict:
    stat = Path(iso).stat()
    return dict(iso=str(Path(iso).resolve()), size=stat.st_size, mtime_ns=stat.st_mtime_ns)


def editor_files(iso: Path) -> dict[str, tuple[int, int]]:
    """name -> (byte offset, size) of the files the editor reads on a Burnout 3 USA ISO."""
    with Path(iso).open("rb") as stream:
        table = _files(stream)
    chosen = {name: extent for name, extent in table.items() if EDITOR_FILES.fullmatch(name)}
    for needed in ("DATA/STAGEHED.BIN", "DATA/PRGDATA.BIN", "DATA/GLOBALUS.BIN"):
        if needed not in chosen:
            raise ValueError(f"{needed} is missing from the ISO.")
    return chosen


def source_iso(folder: Path) -> Path | None:
    """The ISO ``folder`` was copied from, while that ISO is unchanged (same size and time)."""
    try:
        note = json.loads((Path(folder) / SOURCE_NOTE).read_text(encoding="utf-8"))
        iso = Path(note["iso"])
        if _identity(iso) == {key: note[key] for key in ("iso", "size", "mtime_ns")}:
            return iso
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def extract(iso: Path, folder: Path, progress=None) -> Path:
    """Copy the editor's files of ``iso`` into ``folder`` (new, or one made earlier from the same,
    unchanged ISO, which is reused as it is). ``progress(stage, done, total)`` gets byte counts."""
    iso, folder = Path(iso), Path(folder)
    existing = source_iso(folder)
    if existing is not None and existing.resolve() == iso.resolve():
        return folder
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"{folder} already holds other files: choose a new folder.")
    identity = _identity(iso)
    files = editor_files(iso)
    total = sum(size for _start, size in files.values())
    done = 0
    hashes = {}
    folder.mkdir(parents=True, exist_ok=True)
    with iso.open("rb") as stream:
        for name, (start, size) in sorted(files.items(), key=lambda item: item[1][0]):
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            stream.seek(start)
            with target.open("xb") as output:
                remaining = size
                while remaining:
                    block = stream.read(min(CHUNK, remaining))
                    if not block:
                        raise ValueError(f"The ISO ended inside {name}.")
                    output.write(block)
                    digest.update(block)
                    remaining -= len(block)
                    done += len(block)
                    if progress is not None:
                        progress("copying", done, total)
            hashes[name] = digest.hexdigest()
    if _identity(iso) != identity:
        raise ValueError("The ISO changed while its files were copied.")
    note = dict(identity, files=hashes)
    temporary = folder / (SOURCE_NOTE + ".partial")
    temporary.write_text(json.dumps(note, indent=1), encoding="utf-8")
    os.replace(temporary, folder / SOURCE_NOTE)
    return folder
