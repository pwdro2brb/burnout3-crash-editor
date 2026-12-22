# Burnout 3 Crash Editor

Research tools and an editor for the **Crash Mode** events of *Burnout 3: Takedown*
(PlayStation 2, USA release `SLUS-21050`). The goal is to let anyone build new Crash
events: choose the traffic, where and when every vehicle enters, the medal goals and
the Crashbreaker, and test the result on PCSX2.

[![Video: the Burnout 3 Crash Mode editor in action](https://img.youtube.com/vi/ES9NQLmoz2c/hqdefault.jpg)](https://youtu.be/ES9NQLmoz2c)

**[Watch the video](https://youtu.be/ES9NQLmoz2c)** (14 minutes): the editor and the levels made with it.

> **Status: experimental.** Everything here was reverse engineered and is tested on one
> game version and one emulator version. Keep backups of your saves and never edit your
> only copy of the game.

**No game files are included.** You need your own copy of the game. The repository
contains only original code and documentation: no ISO, ELF, BIOS, game resources,
saves, dumps, decompiled code or analysis exports. This project is not affiliated
with or endorsed by Electronic Arts or Criterion Games.

## For players

To play levels that others made, you need no Python, only the Windows program and your
own ISO of the game:

1. Download `Burnout3CrashEditor-…-windows-x64.zip` from the
   [latest release](https://github.com/pwdro2brb/burnout3-crash-editor/releases/latest),
   unzip it to a folder you can write to and open **Burnout3CrashEditor.exe**. Windows may
   say that the publisher is unknown (the program is not signed): choose **More info**,
   then **Run anyway**.
2. Click **Waves & models (disc)…**, then **Level patches…** →
   **Build an ISO from patches…**.
3. Choose the `.b3patch` files you received, then your unmodified ISO (USA,
   `SLUS-21050`), then a name for the new ISO.
4. Boot the new ISO in PCSX2 and start the levels from the game's Crash menu. A save
   state made with another ISO brings back the old levels, so don't load one.

The same program makes levels too: see the illustrated [user guide](docs/user-guide.md) or
[Quick start](#quick-start).

## What you can do

| Tool | What it does | Needs |
| --- | --- | --- |
| **Events on the disc** (button **Waves & models (disc)…**) | Browse the 100 Crash events and edit them: the **traffic waves** (when and where every vehicle appears, lane speeds, a timeline, a zoomable map and "add several" with a preview), **replace or add traffic models from other events** (a tuk-tuk in Grand Slam, a minibus…), **trams** in any level with a free model slot, the medal goals and the Crashbreaker wreck count. Then build a new ISO (with a progress window). | The extracted game folder (and the ISO to build a copy). The emulator can be closed. |
| **`scripts/waves.py`**, **`scripts/models.py`** | The same wave editing (shareable `.waves.json` files) and model replacement from the command line. | The extracted game folder. |
| **Level patches** (buttons **Open ISO…** and **Level patches…**, `scripts/patches.py`) | Share edited levels as small `.b3patch` files instead of ISOs, put several in one ISO, and keep editing an ISO the editor built. | The original ISO. |
| **Current-event editor** | Live edits of the event running in PCSX2: list vehicles, move them across the lane, add batches of cars or trucks **behind one or many vehicles at once** (including far and oncoming traffic that has no physics yet), change their speed, save and repeat scenes. | PCSX2 1.7.2521 with PINE enabled. |

### How Crash traffic works

Crash traffic is scripted, not random. Each event has **waves**: wave 1 places most of
the vehicles on the road as soon as the event starts; later waves load at fixed times
(1 to 21 seconds in the original events). Inside a wave, each lane lists vehicles that
are either **on the road** at a distance along the road when the wave loads, or
**drive in later**, one by one at the lane's entry point at a given time. That is why
many levels start with a big group of cars and get a smaller batch a few seconds later.

Each event loads at most 12 traffic models, listed in six groups (cars, big cars and
vans, buses, type-3 vans, truck cabs, trailers). The model files are global
(`PVEH/COMP`, `PVEH/HEVY`), so a model used by any event can replace one of the same
group in another event; see [model replacement](docs/model-replacement.md). The tram
(`TSPCCAR3`) can be added to any event with a free slot, and then any wave vehicle can be
a tram; the trains run outside the playable area and are not offered (see
[trams and trains](docs/trams-and-trains.md)).

Read [docs/traffic-waves.md](docs/traffic-waves.md) for the full explanation, the data
format and the evidence behind it.

## Requirements

- **Python 3.10 or later**, standard library only (not needed with the Windows release,
  see [For players](#for-players)). The graphical editor needs Tcl/Tk, which the Windows
  Python installer includes by default.
- **Burnout 3: Takedown USA** (`SLUS-21050`, CRC `BEBF8793`), extracted to a folder with
  `DATA` and `TRACKS` (any ISO9660 extractor works). Keep the matching ISO to build
  edited copies.
- For live editing: **PCSX2 1.7.2521** with PINE enabled (`EnablePINE=enabled` in the
  `[EmuCore]` section of `inis/PCSX2_vm.ini`). Use a separate test installation. Newer
  PCSX2 versions have it under **Tools → Show Advanced Settings**, then **Settings →
  Advanced → PINE Settings → Enable** (slot 28011); the editor was not tried with them.
  Editing the disc needs no emulator.
- Optional, for research only: Ghidra with the Emotion Engine Reloaded extension
  (`r5900:LE:32:default`). The research used Ghidra 12.2, JDK 25 and extension v2.1.39.

Other game regions, versions or emulator builds need their own validation: see
[other versions](docs/other-versions.md).

## Quick start

New to the editor? The [user guide](docs/user-guide.md) walks through every window with
pictures, and the **Help** button of each window opens it.

### Open the editor

Open **Burnout3CrashEditor.exe** from the [Windows release](#for-players), or double-click
**Open Editor.cmd**, or run from the project folder:

```powershell
python -B scripts/editor/run_editor.py
```

### Make a new version of a Crash event

1. In the editor, click **Waves & models (disc)…** (top right) and choose your extracted
   game folder (it opens automatically if the folder sits next to this one with its
   default name, `Burnout 3 - Takedown (USA)`).
2. Pick an event, for example **Grand Slam**.
3. In **Traffic waves**, the timeline shows when each wave loads and when late cars drive
   in. Select a wave, a lane or a vehicle in the list, or click a vehicle or a road on
   the map, and the panel shows only what can be changed there: a wave's start time and
   the road lanes it can add (also pickable on the map), a lane's **speed**, entry point
   and **Add several** (a queue on the road or a stream of cars that drive in later,
   previewed on the map), or one vehicle's model, colour and position/time. Any traffic
   model can be chosen; one the event does not load
   yet is added to it. In **Models**, replace or add models. In **Goals, car and time**, change
   the goals (at most $999,999 each: the game's medal text has room for 10 characters; an
   experimental mode makes room for goals up to $9,999,999), the Crashbreaker count,
   [the car the World Tour gives](docs/native-crash-events.md#the-world-tours-car) (or,
   as an experiment, let the player pick it) and, also as an experiment,
   [how long the level lasts](docs/native-crash-events.md#a-levels-own-time).
   In **Start and pickups**, move the car's start along a road, and place, add, remove or
   change the bonus pickups (boost, cash, x2, x4…) and the ramps, on a lane or anywhere, at
   any height;
   pickups shown in grey only appear in other Crash modes. **Move level** puts the whole
   level (start, pickups, ramps, traffic and the intro and score cameras) at another
   junction of the track, including junctions no level uses (click a ring on the map), or
   at any spot of a road (**Road spot**, then click the road: highways have few
   junctions). It asks whether to remove the level's vehicles, pickups and ramps, to
   build the place from zero, and how the cameras go: along the car's road there
   (automatic), by the level's own paths fitted to that road, or through the points you draw
   on the map (the **Cameras** page does the same for a level that did not move). Traffic
   lanes whose road has no counterpart at the new place are recreated on another road there
   instead of being left out. The car always drives in
   towards the track's higher streaming sections, through consecutive ones, and the way
   the race route runs where it starts (on a street the race takes both ways, the way the
   game's own arithmetic picks), as in the original levels, so the game's red barrier
   stays behind it; on a track that does not loop it keeps away from the end. It starts
   and drives inside the roads the game leaves open, with room ahead before the glowing
   walls that close the other roads (the note under the list names the road it takes, or
   says why no road can be used).
   **Experimental:** the game freezes when more than 64 vehicles have crashed,
   trailers included. **Let more than 64 vehicles crash**, in **Traffic waves**, patches its
   program so that the crash goes on: the wreck farthest from it leaves the road, and its
   money still counts
   ([how it works](docs/high-density-experiments.md#the-patch-for-more-than-64-crashed-vehicles)).
   **Experimental, not validated:** the **track** list also offers 32 other tracks: first
   the 15 without Crash events (the M and P tracks but EU_M1_V1 and US_P2_V1, and
   AS_C1_V2), then the 18 with levels of their own, which stay as they are.
   The M and P tracks are for one player only: the game has
   [no room for them in split screen](docs/event-structure.md#split-screen-has-less-room-for-a-track).
   A track takes one moved level, trams included; the level takes that track's online
   single-race stage and leaves its own track, and the export patches the game's executable
   so that Single Event loads the new track (PCSX2 still recognises the game, so its patches
   and cheats apply). Only the offline single race on such a track was checked; Road Rage,
   Burning Lap, Eliminator and the two-player races there were not, and the ISO name says
   NOT VALIDATED. In the waves tab, **Duplicate**, **Copy**
   and **Paste** copy a wave within an event or to another event of the same track.
4. Click **Build ISO copy…**, choose the original ISO and a new file name. If you edited
   several events, one ISO can hold all of them. Next to the ISO it writes a
   [level patch](docs/level-patches.md) (`.b3patch`, a few kilobytes) with only your
   changes: share that instead of the ISO.
5. Boot the **new ISO** in PCSX2 and enter the event from the game menu. A savestate made
   with the original ISO brings back the old event data, so don't load one to test.
6. To keep editing that ISO later, click **Open ISO…** and choose it: the editor copies the
   files it reads from the ISO, and the next **Build ISO copy** starts from it.

### Share levels

Send the `.b3patch` files instead of ISOs. **Level patches… → Build an ISO from patches**
makes one ISO from the original and any number of patches that change different levels;
**Make a patch from an edited ISO** turns an ISO built earlier into a patch. A patch written
for an ISO built from an opened edited ISO holds only the new edits: send it with that
ISO's patches, or make one patch of the new ISO with **Make a patch from an edited ISO**.
From the command line: `python scripts/patches.py info|make|build` ([level patches](docs/level-patches.md)).
The game holds 100 Crash levels and no more ([why](docs/level-limit.md)), but any of them
can be remade.

### Same thing from the command line

```powershell
python scripts/waves.py --game-root "C:\Games\Burnout 3 - Takedown (USA)" list
python scripts/waves.py --game-root "C:\Games\Burnout 3 - Takedown (USA)" show "Grand Slam"
python scripts/waves.py --game-root "C:\Games\Burnout 3 - Takedown (USA)" export "Grand Slam" grand-slam.waves.json
python scripts/waves.py --game-root "C:\Games\Burnout 3 - Takedown (USA)" build grand-slam.waves.json --iso "C:\Games\Burnout 3.iso" --out "Grand Slam - edited.iso"
```

Edit the JSON between `export` and `build`. Several files (several events) can be
built into one ISO. The original files and ISO are never modified, and every output is
read back and verified.

```powershell
python scripts/models.py --game-root "C:\Games\Burnout 3 - Takedown (USA)" show "Grand Slam"
python scripts/models.py --game-root "C:\Games\Burnout 3 - Takedown (USA)" build "Grand Slam" --swap COMPCAR12=COMPCAR18 --iso "C:\Games\Burnout 3.iso" --out "Grand Slam - tuk-tuk.iso"
```

### Live editing in PCSX2

See the [first-use guide](docs/editor-quickstart.md). In short: load the event in the
PCSX2 test installation, click **Connect**, pause with **Pause PCSX2**, edit, then
**Resume**. Select several vehicles (or **Last car of each lane**) to add the same set
behind each of them. Far vehicles, such as oncoming traffic at the start, show as
*Far (no physics)*: you can add behind them, and the game gives the new vehicles physics
when you get close. Live edits are lost when the event restarts; save a scene in the
**Project** tab to repeat it.

## Documentation

| Topic | Document |
| --- | --- |
| Using the editor, window by window, with pictures | [user-guide.md](docs/user-guide.md) |
| How Crash traffic is scheduled and how to edit it | [traffic-waves.md](docs/traffic-waves.md) |
| Editing events on the disc (goals, Crashbreaker, models, ISO export) | [native-crash-events.md](docs/native-crash-events.md) |
| Sharing levels as patches, opening an edited ISO | [level-patches.md](docs/level-patches.md) |
| Why the game has 100 Crash levels and no 101st | [level-limit.md](docs/level-limit.md) |
| Other releases of the game and other emulator versions | [other-versions.md](docs/other-versions.md) |
| Using models from other events (and why not garage cars) | [model-replacement.md](docs/model-replacement.md) |
| Trams in any level, and why the trains are not offered | [trams-and-trains.md](docs/trams-and-trains.md) |
| Live editor: first use | [editor-quickstart.md](docs/editor-quickstart.md) |
| Live editor: status, catalogue and evidence | [editor-status.md](docs/editor-status.md) |
| Scene projects and slots | [custom-event-projects.md](docs/custom-event-projects.md), [slots-and-mixed-traffic.md](docs/slots-and-mixed-traffic.md) |
| Batches, trucks, pause and saving | [batches-trucks-and-pause.md](docs/batches-trucks-and-pause.md) |
| Paths and speed | [routes-and-speed.md](docs/routes-and-speed.md) |
| Capacity, trucks and late traffic | [traffic-capacity-and-trucks.md](docs/traffic-capacity-and-trucks.md) |
| Dense scenes and the VIF assert | [high-density-experiments.md](docs/high-density-experiments.md) |
| Preview fly-by and results cameras | [event-cameras.md](docs/event-cameras.md) |
| How an event is put together, places shared by levels, the start grid, pickups and ramps, the crash camera | [event-structure.md](docs/event-structure.md) |
| Research history and early findings | [project-history.md](docs/project-history.md), [findings.md](docs/findings.md) |
| Milestones | [repositioning](docs/repositioning-milestone.md), [moving traffic](docs/moving-traffic-reference.md), [vehicle creation](docs/vehicle-creation-milestone.md) |
| What comes next | [roadmap.md](docs/roadmap.md) |

## Repository layout

```text
Open Editor.cmd            Windows launcher for the editor
config.example.json        Template for local paths (copy to config.local.json)
scripts/
  waves.py                 Command-line traffic-wave tool
  models.py                Command-line model replacement tool
  patches.py               Level patches: make, check and build ISOs from .b3patch files
  disc_report.py           A disc's serial, CRC and file hashes, to compare game releases
  build_release.py         Builds the Windows release (PyInstaller)
  common.py                Shared path/config handling for the research scripts
  editor/                  Tkinter editor, PINE client, live-session profile and tests
  resources/               Readers/writers for the game files (events, paths, waves, ISO)
  runtime/                 Save-state readers and the repositioning prototype
  ghidra/                  Ghidra headless launcher and export scripts
docs/                      Guides and research notes
```

## Local paths for the research scripts

Copy `config.example.json` to `config.local.json` (ignored by Git) and fill in your own
paths, or use arguments or environment variables:

| Variable | Use |
| --- | --- |
| `B3_GAME_ROOT` | Extracted folder that contains `SLUS_210.50`, `DATA` and `TRACKS` |
| `B3_OUTPUT_ROOT` | Separate folder for reports, projects and logs |
| `B3_GHIDRA_DIR` | Root of a local Ghidra installation |
| `B3_JAVA_HOME` | Root of the JDK used by Ghidra |

Priority: explicit argument, then environment variable, then the JSON config. Without an
output path, `outputs/` (ignored by Git) is used. Game and output folders must not
overlap, and the resource scripts refuse to overwrite existing reports.

```powershell
python scripts/resources/index_binary.py --config config.local.json
python scripts/resources/survey_resources.py --config config.local.json
python scripts/resources/parse_stagehed.py --config config.local.json
./scripts/ghidra/Invoke-Ghidra.ps1 -Config config.local.json -Mode Import
```

The Ghidra import creates a separate analysis project and never modifies the ELF;
`-Mode Process` queries an existing project read-only. Exports must stay out of Git.

To inspect a save state you supplied:

```powershell
python scripts/runtime/inspect_savestate.py <state.p2s> --output-root <output folder> --output traffic.json
```

It reads the RAM in memory, never extracts or rewrites the save, and writes reports
that contain local paths and RAM samples: keep them private.

## Running the tests

```powershell
python -B -m unittest discover -s scripts/editor -p "test_*.py"
```

The tests use generated data only (no game files) and should all pass; a few subcases
are skipped when Windows does not allow creating symbolic links.

## Building the Windows release

On 64-bit Windows with Python 3.10 or later, install PyInstaller in a separate
environment and run the build script:

```powershell
python -m venv build-env
build-env\Scripts\python -m pip install pyinstaller==6.22.3
build-env\Scripts\python scripts\build_release.py --version 1.0.0
```

It writes the program folder and `Burnout3CrashEditor-v1.0.0-windows-x64.zip`, with its
SHA-256, to `outputs/release`. The zip holds only the editor's code, the Python runtime
with Tcl/Tk, a read-me and the licenses; the program keeps its files in `outputs` next to
`Burnout3CrashEditor.exe`.

## Contributing

Contributions are welcome: research notes, support for other regions, editor features
and tests. Read [CONTRIBUTING.md](CONTRIBUTING.md) first. The most important rule:
**never commit game data** (ISO, ELF, BIOS, `.BGD`/`.BIN` resources, save states, dumps
or decompiled code). The `.gitignore` uses an allowlist to help with that.

## License

The code and documentation are released under the [MIT License](LICENSE).
*Burnout* and *Burnout 3: Takedown* are trademarks of their respective owners; this is
an unofficial fan research project.
