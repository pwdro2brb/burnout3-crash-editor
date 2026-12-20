"""Level patches from the command line (Burnout 3 USA, SLUS-21050).

  python scripts/patches.py make  --original <original.iso> --edited <edited.iso> --out <name.b3patch>
                                  [--title "My level"] [--level 42 --level 13]
  python scripts/patches.py info  <patch.b3patch> [more.b3patch ...] [--original <original.iso>]
  python scripts/patches.py build --original <original.iso> --out <new.iso> <patch.b3patch> [more ...]

A level patch (``.b3patch``) holds only the bytes an edited ISO changed, a few kilobytes instead
of a 2.87 GB ISO, and no unchanged byte of the game. ``make`` compares an edited ISO with the
original one (an ISO made by any version of the editor works) and can keep only some levels;
``build`` lays one or more patches over the original ISO and writes a verified copy, refusing
patches that change the same level; ``info`` lists what patches change and, with
``--original``, checks that they go together. The original ISO is only read.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from resources import level_patch as lp  # noqa: E402


def _progress():
    last = [0.0]

    def report(stage, done, total):
        now = time.monotonic()
        if now - last[0] >= 5 or done == total:
            last[0] = now
            print(f"  {stage}: {done / total:.0%}", flush=True)
    return report


def _show(patch: lp.Patch, path: Path | None = None) -> None:
    size = f" ({path.stat().st_size:,} bytes)" if path is not None else ""
    print(f"{patch.title}{size}")
    for line in lp.describe(patch).splitlines():
        print("   ", line)
    print("    files:", ", ".join(patch.paths()))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("make", help="Make a patch from an edited ISO and the original one")
    make.add_argument("--original", type=Path, required=True)
    make.add_argument("--edited", type=Path, required=True)
    make.add_argument("--out", type=Path, required=True)
    make.add_argument("--title")
    make.add_argument("--level", type=int, action="append", help="Keep only this level (repeat for more)")
    info = sub.add_parser("info", help="Show what patches change")
    info.add_argument("patches", type=Path, nargs="+")
    info.add_argument("--original", type=Path, help="Also check that the patches go together on this ISO")
    build = sub.add_parser("build", help="Build an ISO from the original one and patches")
    build.add_argument("--original", type=Path, required=True)
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("patches", type=Path, nargs="+")
    args = parser.parse_args(argv)
    try:
        if args.command == "make":
            if args.out.exists():
                raise SystemExit(f"{args.out} already exists: choose a new name.")
            print("Comparing the two ISOs…", flush=True)
            patch = lp.patch_from_isos(args.original, args.edited, args.title, levels=args.level,
                                       progress=_progress())
            lp.save_patch(patch, args.out)
            _show(patch, args.out)
        elif args.command == "info":
            patches = [lp.load_patch(path) for path in args.patches]
            for patch, path in zip(patches, args.patches):
                _show(patch, path)
            if args.original is not None:
                names = set(lp.CONTEXT).union(*(p.paths() for p in patches))
                originals = lp.read_iso_files(args.original, names)
                _merged, levels = lp.combine(originals, lp.ordered(originals, patches))
                print(f"They go together: {len(levels)} level(s) changed.")
        else:
            patches = [lp.load_patch(path) for path in args.patches]
            print("Building the ISO…", flush=True)
            result = lp.build_iso(args.original, patches, args.out, progress=_progress())
            print(f"{args.out}: verified copy, SHA-256 {result['sha256']}")
            for item in result["levels"]:
                moved = f" (moved to {item['moved_to_track']}, NOT VALIDATED)" if item.get("moved_to_track") else ""
                print(f"    {item['level']}. {item['title']}{moved}")
            if lp.SHARED_GUARD in result["program"]:
                print(f"    {lp.GUARD_LINE}")
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
