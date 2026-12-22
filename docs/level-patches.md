# Sharing levels: level patches

A **level patch** (`.b3patch`) holds only what an edit changed: a few kilobytes instead of
a 2.87 GB ISO. Anyone with the original USA ISO builds the edited ISO from it. Several
patches go into one ISO when they change different levels, and a patch can be made from
any edited ISO, also from ISOs built by earlier versions of the editor.

A patch holds the bytes the edit changed and nothing else of the game. Some of those bytes
can be game data that moved (a level moved to another track carries its own blocks there),
so the person who receives the patch needs their own original ISO.

## Make a patch

- **Build ISO copy** writes `<ISO name>.b3patch` next to every ISO it builds.
- For an ISO built earlier: **Level patches… → Make a patch from an edited ISO**, then
  choose the original ISO, the edited ISO and where to save the patch. From the command
  line:

  ```powershell
  python scripts/patches.py make --original "Burnout 3 - Takedown (USA).iso" --edited "Grand Slam - edited.iso" --out "Grand Slam.b3patch"
  ```

  `--level 97` (one or more level numbers) keeps only those levels of an ISO that changed
  several. It refuses when a changed byte belongs to no level at all, since any level could
  need it.

## Build an ISO from patches

- **Level patches… → Build an ISO from patches**: choose one or more patches and the
  original ISO. The new ISO is verified on disk like any other copy. The Windows release
  ([for players](../README.md#for-players)) has the same window and needs no Python.
- From the command line:

  ```powershell
  python scripts/patches.py info "Grand Slam.b3patch" "Trailer Trash.b3patch" --original "Burnout 3 - Takedown (USA).iso"
  python scripts/patches.py build --original "Burnout 3 - Takedown (USA).iso" --out "Two levels.iso" "Grand Slam.b3patch" "Trailer Trash.b3patch"
  ```

  `info` lists the levels of each patch and, with `--original`, checks that they go
  together.

## Several patches in one ISO

- Patches made on the original game go together when they change different levels, even
  in the same files: they are merged byte by byte.
- Two patches that change the **same level**, or the same byte to different values, are
  refused. Keep one of them.
- Levels moved to other tracks share one change of the executable (the track lookup), so
  several moved levels can go together. So do levels with goals above $999,999 (the
  [room for the goals' text](native-crash-events.md#goals-above-999999)), levels with
  [a time of their own](native-crash-events.md#a-levels-own-time), levels whose
  [World Tour car](native-crash-events.md#the-world-tours-car) the player picks, and levels built
  with the patch that lets
  [more than 64 vehicles crash](high-density-experiments.md#the-patch-for-more-than-64-crashed-vehicles).
  The five changes have no byte in common, so an ISO can hold them all.
- The patch for more than 64 crashed vehicles works for the whole game. Every level of an
  edit made with it takes it along, also when `--level` keeps only one of them, and an ISO
  built from several level patches has it as soon as one of them does.
- A patch made **on top of an edited ISO** (see below) continues that ISO's edits and may
  change the same levels again. It needs the patches of that ISO, even when it changes
  other files, since it names that ISO's executable; the editor and `patches.py` put them
  before it. Its notes name that ISO.
- An ISO that holds a level moved to another track is named NOT VALIDATED, as when the editor
  builds it directly.

## Keep editing an edited ISO

**Open ISO…** (next to **Open game folder…**) takes the original ISO or one the editor
built. It copies the files the editor reads (about 640 MB) into
`outputs/opened ISOs/<ISO name>` and opens that folder; opening the same unchanged ISO
again reuses the copy. **Build ISO copy** then offers that ISO as the source, so the new
edits go on top of the ones it holds, and the level patch it writes says so.

## File format

A level patch is UTF-8 JSON:

| Field | Meaning |
| --- | --- |
| `format`, `version` | `"burnout3-crash-editor level patch"`, `1`. |
| `game` | `serial` (`SLUS-21050`) and `executable_sha256`, the SHA-256 of the executable on the disc the patch was made on: the original game's, or the edited ISO's it continues. |
| `title`, `notes` | Free text (the title is at most 200 characters). |
| `levels` | For each level changed: `level` (1–100), `title`, `track`, the `files` that hold its changes, `moved_to_track` when the level moved to another track, `big_goals` (`true`) when it has a goal above $999,999, `tour_car` (text) when the World Tour gives another car and `times` (seconds to hit something, seconds after the crash) when it has its own. |
| `program` | The editor's patches of the executable that the file holds: `track lookup`, `goal text`, `crash guard` (more than 64 crashed vehicles), `crash timer` and `World Tour garage`. |
| `files` | For each file changed: `path` on the disc, `size`, `original_sha256`, `patched_sha256` and `runs`. |
| `runs` | Changed bytes as `"OFFSET:BYTES"` strings in hexadecimal, in file order, for example `"1A2B0:0000fa45"`. |

Reading a patch checks the format, the paths (only files of the disc), the runs (in order,
not overlapping, inside the file) and the size (at most 64 MB). Applying it checks each file's size and
SHA-256 before and after. `scripts/resources/level_patch.py` has the details, including
how each changed byte is matched to its level.
