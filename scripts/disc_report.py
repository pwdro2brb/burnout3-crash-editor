"""Identify a Burnout 3 disc and list the SHA-256 of each of its files, to compare game versions.

    python scripts/disc_report.py report "Burnout 3 - Takedown (Europe).iso" --out europe.json
    python scripts/disc_report.py compare usa.json europe.json

A report holds file names, sizes and hashes only, no game data, so it can be shared. Comparing
the report of another version with the USA one shows which files the editor reads are the same
there and which differ (docs/other-versions.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from resources import native_iso, track_transfer as tt  # noqa: E402
from resources.iso_folder import EDITOR_FILES  # noqa: E402

FORMAT = "burnout3-crash-editor disc report"
VERSION = 1
CHUNK = 4 * 1024 * 1024
SUPPORTED = "SLUS-21050"
# Serials and PCSX2 CRCs of the releases, as community patch sites list them (not checked here).
KNOWN = {
    "SLUS-21050": ("USA", "BEBF8793"),
    "SLES-52584": ("Europe", "75BECC18"),
    "SLES-52585": ("Europe", "CE49B0DE"),
    "SLPM-65719": ("Japan", "BB2E845F"),
    "SLKA-25206": ("Korea", "5F060991"),
}
BOOT = re.compile(rb"BOOT2\s*=\s*cdrom0:\\?([A-Za-z0-9_.]+?)(?:;1)?\s*$", re.M)
EXECUTABLE = re.compile(r"([A-Z]{4})_(\d{3})\.(\d{2})")


def report(iso: Path, progress=None) -> dict:
    """The disc's identity (volume name, boot executable, serial, PCSX2 CRC) and each file's size
    and SHA-256. ``progress(done, total)`` is called with bytes read."""
    iso = Path(iso)
    with iso.open("rb") as stream:
        files = native_iso._files(stream, volume=None)
        stream.seek(16 * native_iso.SECTOR + 40)
        volume = stream.read(32).rstrip(b" ").decode("ascii", "replace")

        def read(path):
            start, size = files[path]
            stream.seek(start)
            data = stream.read(size)
            if len(data) != size:
                raise ValueError(f"{path} goes beyond the end of the ISO.")
            return data

        boot = BOOT.search(read("SYSTEM.CNF")) if "SYSTEM.CNF" in files else None
        executable = boot.group(1).decode("ascii").upper() if boot else None
        shape = EXECUTABLE.fullmatch(executable or "")
        serial = f"{shape[1]}-{shape[2]}{shape[3]}" if shape else None
        identity = {"volume": volume, "executable": executable, "serial": serial,
                    "known_as": None, "executable_sha256": None, "pcsx2_crc": None}
        if serial in KNOWN:
            identity["known_as"] = f"Burnout 3: Takedown {KNOWN[serial][0]}"
        if executable in files:
            exe = read(executable)
            identity["executable_sha256"] = hashlib.sha256(exe).hexdigest()
            identity["pcsx2_crc"] = f"{tt.elf_crc(exe):08X}"
        listed = {}
        total = sum(size for _start, size in files.values())
        done = 0
        for path in sorted(files):
            start, size = files[path]
            stream.seek(start)
            digest = hashlib.sha256()
            left = size
            while left:
                block = stream.read(min(CHUNK, left))
                if not block:
                    raise ValueError(f"{path} goes beyond the end of the ISO.")
                digest.update(block)
                left -= len(block)
                done += len(block)
                if progress:
                    progress(done, total)
            listed[path] = {"size": size, "sha256": digest.hexdigest()}
    return {"format": FORMAT, "version": VERSION, "iso_size": iso.stat().st_size,
            "identity": identity, "files": listed}


def load(path: Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("version") != VERSION \
            or not isinstance(data.get("files"), dict) or not isinstance(data.get("identity"), dict):
        raise ValueError(f"{path} is not a disc report of this editor.")
    return data


def compare(first: dict, second: dict) -> dict:
    """For the files the editor reads and for the others: the same, different and missing ones."""
    a, b = first["files"], second["files"]
    result = {}
    for group, wanted in (("editor", True), ("other", False)):
        names = {path for path in a.keys() | b.keys() if bool(EDITOR_FILES.fullmatch(path)) == wanted}
        result[group] = {
            "same": sorted(p for p in names if p in a and p in b and a[p] == b[p]),
            "different": sorted(p for p in names if p in a and p in b and a[p] != b[p]),
            "only_first": sorted(p for p in names if p not in b),
            "only_second": sorted(p for p in names if p not in a),
        }
    return result


def describe(data: dict) -> str:
    who = data["identity"]
    name = who.get("known_as") or "unknown disc"
    crc = who.get("pcsx2_crc") or "?"
    supported = "supported by the editor" if who.get("serial") == SUPPORTED else "not supported by the editor yet"
    return (f"{name} ({who.get('serial') or who.get('volume') or 'no serial'}), PCSX2 CRC {crc}, "
            f"{len(data['files'])} files: {supported}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("report", help="list a disc's identity and file hashes")
    make.add_argument("iso", type=Path)
    make.add_argument("--out", type=Path, help="write the report here (a new file)")
    match = commands.add_parser("compare", help="compare two reports")
    match.add_argument("first", type=Path)
    match.add_argument("second", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "report":
            shown = [-1]

            def progress(done, total):
                share = done * 20 // max(total, 1)
                if share != shown[0]:
                    shown[0] = share
                    print(f"\rReading the disc: {share * 5}%", end="", file=sys.stderr, flush=True)

            data = report(args.iso, progress)
            print(file=sys.stderr)
            if args.out:
                with args.out.open("x", encoding="utf-8", newline="\n") as stream:
                    json.dump(data, stream, indent=1, sort_keys=True)
                    stream.write("\n")
                print(f"Written: {args.out}")
            print(describe(data))
            return 0
        first, second = load(args.first), load(args.second)
        print(f"First:  {describe(first)}")
        print(f"Second: {describe(second)}")
        for group, title in (("editor", "Files the editor reads"), ("other", "Other files")):
            parts = compare(first, second)[group]
            print(f"\n{title}: {len(parts['same'])} same, {len(parts['different'])} different, "
                  f"{len(parts['only_first'])} only on the first disc, {len(parts['only_second'])} only on the second.")
            if group == "editor":
                for key, label in (("different", "different"), ("only_first", "only on the first"),
                                   ("only_second", "only on the second")):
                    for path in parts[key]:
                        print(f"  {label}: {path}")
        return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
