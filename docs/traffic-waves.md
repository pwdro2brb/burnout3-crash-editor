# Traffic waves: how a Crash event releases its traffic

In many Crash events most of the traffic is already on the road when the event
starts, and a smaller batch shows up a few seconds later. This page explains
the mechanism, where the data lives on the disc, and how to edit it.

Research profile: Burnout 3: Takedown USA (`SLUS-21050`, CRC `BEBF8793`),
executable SHA-256 `e118dba952bf9fde6a04ee284bb1f06fa0bb49c9e04bbe762af1039dcc443c66`,
PCSX2 1.7.2521. Other regions or versions need their own validation.

## The short version

Crash traffic is **scripted**, not random. Each event stores a list of
**waves**:

- **Wave 1** loads when the event starts.
- **Wave 2, 3, …** load when the event clock reaches their start time
  (seconds). The 100 original events use 1 to 5 waves, starting between 1 s and 21 s.

Each wave contains **lanes**. A lane belongs to one road path of the track and
lists **vehicles** in order:

- The first vehicles of a lane are **placed**: they appear immediately at their
  own distance along the path when their wave loads. This is the "big batch".
- The remaining vehicles are **timed**: each one enters at the lane's
  **entry distance** when the event clock reaches its time. They enter one at a
  time, in list order.
- When a later wave has a lane for the same road slot, it **replaces** the old
  lane: vehicles of the old lane that had not entered yet are dropped.

Across the 100 events, wave 1 places 1,357 vehicles at the start and releases
300 more by time; later waves place 727 and release 621.

### Example: Grand Slam

| Wave | Starts | Lane (path) | Placed vehicles | Timed vehicles |
| --- | --- | --- | --- | --- |
| 1 | event start | P20, entry 537.1 | COMPCAR14, HEVYCAR33, COMPCAR12, COMPCAR13, HEVYCAR35 at 638 → 578 (15 units apart) | truck HEVYCAR22 + HEVYCAR27 at 0.53 s |
| 1 | event start | P21, entry 1305.0 | truck HEVYCAR22 + HEVYCAR27, COMPCAR13, COMPCAR12, COMPCAR14 at 1531 → 1486 | — |
| 2 | 9 s | P20, entry 537.1 | HEVYCAR20 (bus), COMPCAR14, COMPCAR13, COMPCAR12, HEVYCAR20, HEVYCAR35 at 638 → 543 | COMPCAR14 at 9.34 s |

The "first red car" investigated in earlier milestones (object 9 on path 21) is
the fourth placed vehicle of wave 1 on P21: `COMPCAR14`, colour 0, at distance
1486.08. To move it, change that distance.

Run `python scripts/waves.py show "Grand Slam" --game-root <extracted game>` to
print the same listing for any event.

## Editing waves

### In the editor window

**Waves & models (disc)…** (top-right button of the editor) opens the events on the
disc. The **Traffic waves** tab has the areas below; drag the gaps between them to make
any of them bigger. Under the list, **Duplicate** adds a copy of the selected wave 5 s
after the last one, and **Copy** / **Paste** take a wave (lanes, vehicles, lane speeds)
to another event of the same track: its lanes go to the same roads, since each event
numbers its traffic sources differently, and models the other event does not load are
replaced by a loaded model of the same type.

- A **timeline**: one bar per wave from the moment it loads (with how many cars it puts
  on the road), and one row per lane with a dot for every car that drives in later.
  Click a bar to select that wave.
- A **map** of the track: the lanes of the selected wave with their direction (arrow),
  their cars on the road (dots) and where late cars enter (triangles). It frames the
  selected wave or lane; use the **mouse wheel to zoom**, **drag** to move, and
  **Whole track** / **Fit** (or double-click) to reframe it.
- The **list** (wave → lane → vehicle). Cars that drive in later are blue.
- A **panel** that shows only what applies to the selected row:
  - a **wave**: when it loads (wave 1 always at 0), **Remove wave**, the lane speeds it
    changes, and **+ Add lane**. The lanes it can use are listed by road
    (`P21 · used in wave 1 · 2,641 units long`), the chosen one is drawn dashed on the
    map, and **Pick on map** lets you click the road instead (free roads turn blue).
    A new lane starts with one car 50 units after its entry;
  - a **lane**: its **speed** (the game's unit, about miles per hour; the panel shows
    km/h), where its late cars enter, **Remove lane**, and **Add several**: N cars *on
    the road*, every X units behind the last one, or N cars that *drive in* from T
    seconds, one every S seconds. Before you click **+ Add**, the panel lists the exact
    positions or times, and the map and timeline show them as hollow circles;
  - a **vehicle**: model, trailer (trucks only), colour variant 0–7, and either
    **On the road at** a distance or **Drives in at** a time; **Duplicate** copies it
    15 units behind (on the road) or 1 s later (drives in); **Front/Back** reorder the
    queue.
- The model lists show **every traffic model**: the ones the event loads first, then
  the models of other events marked *not loaded yet*. Choosing one adds it to the
  event's models after a confirmation (see [model replacement](model-replacement.md));
  when the event cannot load more, the editor says why.

The map has a **3D** switch: the roads are drawn with their heights (stretched ×2)
so slopes, bridges and roads on top of each other are easier to read; right-drag turns
the view. A red arrow marked **START** shows where the player's car starts and the way
it faces, and a hollow one marked **2ND** the second player's, when the map is near enough
to tell them apart; **Fit** frames a whole wave together with the start. The event list shows
each event's level number and the levels that start at the same spot.

**+ Add wave** appends an empty wave 5 s after the last one. **Export / Import waves
JSON…** save or load the event's waves as a shareable file. Every change is checked
against the rules below and the free space before it is accepted. **Build ISO copy…**
shows the copy being written and verified, then reminds you how to test it: **boot the
new ISO** in PCSX2 and enter the event from the menu (a savestate made with the
original ISO brings the old event back). When several events have edits that are not
exported yet, the editor offers to put all of them in the same ISO.

### Lane speeds

Each wave can set the speed of road lanes. Wave 1 lists every lane of the event (in
the originals: 0 to 120, 30 in most lanes); later waves list only the lanes they
change (Grand Slam raises P21 from 30 to 50 when wave 2 loads at 9 s). The game reads
a lane's speed when it **places or releases** each car, so a new speed applies to the
cars that appear after that wave loads; cars already driving keep theirs. In the
editor, a lane's speed is the one set by the latest wave so far; changing it in a later
wave adds an entry to that wave (or removes it again if it matches the inherited
speed). Speeds go from 0 to 240.

### As a JSON file

```powershell
python scripts/waves.py export "Grand Slam" grand-slam.waves.json --game-root "<extracted game>"
```

```json
{
 "format": "burnout3-crash-waves",
 "version": 1,
 "event": "1G0007EUC3V1",
 "title": "Grand Slam",
 "waves": [
  {
   "start_s": 0.0,
   "lanes": [
    {"source": 36, "slot": 0, "path": 21, "entry_distance": 1305.004,
     "vehicles": [
      {"model": "HEVYCAR22", "trailer": "HEVYCAR27", "colour": 0, "placed_at": 1531.0778},
      {"model": "COMPCAR14", "colour": 0, "placed_at": 1486.0778},
      {"model": "HEVYCAR20", "colour": 0, "enters_at_s": 3.0}
     ]}
   ]
  }
 ]
}
```

`source` and `slot` select the road slot (`path` is informative and checked).
A vehicle has either `placed_at` (distance) or `enters_at_s` (time). Each wave also
has `lane_speeds` (`source`, `slot`, `path`, `speed`); files written before speeds
were editable have none and keep the event's speeds. Edit the
file, then build a new ISO or the edited resource files:

```powershell
python scripts/waves.py build grand-slam.waves.json --game-root "<extracted game>" --iso "<original.iso>" --out "Grand Slam - edited.iso"
```

`build` accepts several files at once, including two events that share the
same track file; both edits are kept. Use `--files-out <folder>` instead of
`--iso/--out` to get only the edited `GAMEDATA.BGD`. The original game files
and ISO are never modified, and every write is read back and verified.

### How many vehicles

The tab, `waves.py list` and `waves.py show` report how many vehicles the event can
put on the road (a truck with its trailer counts once; timed vehicles of a lane that a
later wave replaces before their time are not counted; vehicles that drive away are
not subtracted). Nothing blocks a large number: above **50** the editor warns that
the game does not work properly. The game has room for **64** crashed vehicles, and a
truck with its trailer takes the room of two: when the vehicles and their trailers are
more than that, the editor warns that the game freezes if they all crash. The warnings
appear only when an edit puts more vehicles on the road than the original event, because
four original events (Neon Nightmare, Fear Factor, Sunshine Smash, Gate Crasher) already
schedule 51 to 56.

**Experimental: let more than 64 vehicles crash**, under the warnings, patches the game's
program so that the crash goes on: the wreck farthest from it leaves the road instead, and
its money still counts
([how it works](high-density-experiments.md#the-patch-for-more-than-64-crashed-vehicles)).
Every ISO built while it is ticked has the patch, also with no other edit: such an ISO takes
the vehicles added with the live editor as well. A game folder or ISO that already has the
patch shows it ticked.

### Rules the game relies on

The editor enforces these; the JSON importer and the CLI apply the same checks.

- Wave start times increase from one wave to the next; wave 1 starts at 0.
- A wave uses each road slot (source + slot) at most once.
- Timed vehicles of a lane are in non-decreasing time order (the game releases
  them strictly in list order).
- Models must already be loaded by the event: cars, vans, buses and truck cabs
  from the event's model groups, trailers from its trailer group. A truck needs
  a trailer; other vehicles cannot have one. A tram (type 8) is the model
  `TSPCCAR3`, which the event header must load: 13 events do, and **Models and
  goals** can add it to any event with a free slot
  ([trams-and-trains.md](trams-and-trains.md)). Use **Models and goals** to see
  what an event loads.
- Colour variants are 0–7 (the exact colour per model is not mapped yet).
- A wave sets each lane speed at most once, from 0 to 240.
- Everything must fit inside the event block. Wave data is rewritten inside the
  block, reusing the old wave area and the zero padding at its end; the track
  file never changes size. Half of the original events have room for about 38
  or more extra vehicles (up to 63), but eleven have room for fewer than 10, and
  *Don't Look Down* for just one. Adding a wave also needs space for the wave
  table; *Don't Look Down*, *Out Of Control* and *Highway to Hell* are too full
  for that. Removing vehicles frees space. `python scripts/waves.py list`
  shows the room left in every event.

### Space in each level

The traffic of a level is stored in its **event block**, one of the four resources
the event descriptor points to inside the track file (`GAMEDATA.BGD`). The block has a
fixed size (6 to 36 KB) and other data follows it, and the ISO keeps every file at
its original size, so an edit can only reuse space the block already has: the bytes
of the old waves and the zero padding at its end. In numbers:

| What | Space |
| --- | --- |
| a vehicle | 32 bytes |
| a lane of a wave | 12 bytes (the lane list of a wave is padded to 16) |
| a new wave | 88 bytes for its table entry, plus its lanes and vehicles |
| an added model | 24 bytes for every model of the event (the lists are copied) |
| a new set of lane speeds | 6 bytes per lane, each array padded to 16 |

Across the 100 events the free space goes from 48 bytes (*Don't Look Down*: one more
vehicle) to 2,032 bytes (*Chilly Crash*: 63 more); the median is 1,208 bytes (about 37
vehicles) and eleven levels have room for fewer than 10. The waves tab shows it under
the summary: **Traffic space: used of total bytes**, with a bar that turns amber below
10 vehicles of room and red when the level is full. An edit that does not fit is
refused with the number of bytes it needs; removing vehicles or lanes elsewhere in the
same level, or an added model, makes room.

### Testing every level at once

`python scripts/smoke_iso.py --game-root <extracted game> --iso <original.iso> --out
<new.iso>` builds an ISO in which every Crash event gets two buses (two placed behind
the longest queue of its first wave with a queue, or two that drive in 1 s and 3 s
after that wave starts), through the same code as the editor. An event without a bus
model gets `HEVYCAR20` when a model slot is free, otherwise two of its own heaviest
vehicles; when the block has no room for two more records (*Don't Look Down*), the last
two cars of a queue become buses. A Markdown report next to the ISO lists what changed
in each level. `--dry-run` only plans and checks the edits.

### Practical tips

- Distances grow in the direction of travel. In a queue, the first vehicle has
  the largest distance; original queues keep about 15 units between cars and
  more for buses and trucks.
- The entry distance of most lanes is behind the placed queue, so timed
  vehicles join from behind.
- Many vehicles at once can still overload the game (see
  [high-density experiments](high-density-experiments.md)); the pool limits are
  shared by all waves.

## Where the data is

All offsets are relative to the event block: resource 1 of the event's
descriptor in the track's `GAMEDATA.BGD` (`event_offset` in
`resources/crash_events.py`; Grand Slam: `TRACKS/EU/C3_V1/GAMEDATA.BGD` +0x66000,
0x2800 bytes). The block is version 8 (`+0x28`). Offsets inside the block are
relative to its start and are relocated by the game when it loads the block.

| Location | Content |
| --- | --- |
| block `+0x3C` / `+0x40` | traffic sources: 16 bytes each — offset of a `u32` path list, offset of a `u32` start-node list, lane count, two flag bytes |
| block `+0x4C` / `+0x50` | **waves**: 0x58 bytes each |
| wave `+0x00…+0x34` | fourteen table offsets (lane speeds, density tables, lane maps); counts at `+0x40`, `+0x44`, `+0x48`, `+0x53…+0x55` |
| wave `+0x04` / `+0x08` / `+0x0C`, count `+0x40` | **lane speeds**: `f32` speed, `u8` source, `u8` slot per entry |
| wave `+0x38` / `+0x3C` | offset and count of the **lane headers** |
| wave `+0x4C` | `f32` start time in seconds |
| lane header (12 bytes) | `+0x0` offset of the vehicle records · `+0x4` `f32` entry distance · `+0x8` total vehicles · `+0x9` placed vehicles · `+0xA` source index · `+0xB` slot within the source |
| vehicle record (32 bytes) | `+0x00` `u64` model ID (base 40) · `+0x08` `u64` trailer ID or 0 · `+0x10` `f32` distance (placed) · `+0x14` `f32` time (timed) · `+0x18` type · `+0x19` colour variant · `+0x1A…+0x1F` zero in all originals (preserved) |

Vehicle types seen in the originals: 1 car, 2 van, 3 van (second van group),
4 truck cab with trailer, 5 bus, 8 tram. Model group *g* of the event maps to
type 1, 2, 5, 3, 4 for *g* = 0…4; group 5 holds trailers.

Waves after the first also change lane speeds (the speed tables of the wave),
for example Grand Slam raises one lane of P21 from 30 to 50 when wave 2 loads.
`FUN_00163700` (case 2) points each source slot of the traffic manager at its
speed entry; `FUN_002662e0` (placed cars) and `FUN_00267ec0` (cars released later)
pass that value to the vehicle creator, so it only affects cars created after the
wave loads. The editor edits these speeds; the other tables of a wave (density,
spacing per vehicle type) are kept unchanged.

## How this was established

The investigation followed the project's evidence ledger (kept locally in
`.investigations/traffic-waves/`, not published). In summary:

1. **Code (static analysis, Ghidra).** `FUN_002662e0` places the first
   `header+9` records of a lane at `record+0x10` along the path.
   `FUN_00267ec0` releases the next record when `record+0x14 <= clock`, using
   the entry distance `header+4`, and advances a per-lane cursor.
   `FUN_00163700` installs a wave (`event+0x4C`, stride 0x58) and stores the
   next wave's start time; `FUN_00166160` compares it with the event clock
   (`0x00522680`, seconds). `FUN_00269fa0`/`FUN_00269d20` relocate the block by
   walking these same counts, so a writer can move arrays inside the block.
2. **Savestate RAM.** The loaded block in RAM equals the disc bytes except the
   305 relocated offsets. Across 75 savestate snapshots of several events, wave
   index and lane cursors match the clock: e.g. one event shows wave 2 pending
   at 6.8 s (start 8.0) and loaded at 8.35 s with new lane lists.
3. **Controlled mutation in an isolated PCSX2 copy.** From the same Grand Slam
   savestate (clock 5.67 s), the control run loaded wave 2 at ≈9.1 s (+6
   vehicles at once) and released the timed car at 9.37 s. In a copy where
   only that car's 4-byte time was changed from 9.34 to 12.0, wave 2 loaded the
   same way and the car entered at 12.05 s.
4. **Placement check.** In the Grand Slam intro savestate, all nine wave-1
   placed vehicles sit within 0.5–2.5 units of the position predicted from
   their distance on the path's own distance table.
5. **All 100 events.** Every event parses; writing an unchanged schedule (or
   one exported to JSON and imported back) reproduces the track file byte for
   byte; adding a vehicle works in all 100 events.

A full-disc comparison of the first test ISO (Grand Slam, built with
`scripts/waves.py`) found 232 changed bytes, all inside the Grand Slam event
block, and the waves read back from the ISO equal the requested file.

## Known limits and open questions

- **Disc path: confirmed by the user, not traced.** The controlled test changed the
  block in a savestate's RAM. On 28/11/2026 the user played an edited ISO from the
  game menu and reported that the edited traffic waves work; no savestate of that
  run was taken, so the exact moments were not measured by the tools.
- The clock starts with the event; whether it counts from the moment the
  event loads or from "GO" was not measured separately.
- The flag at `0x00665ea0` is the **preview fly-by** shown before the countdown: while
  it is set, every vehicle due before 45 s is released at once and later waves load
  0.1 s apart, so the preview shows the whole traffic (observed in an isolated PCSX2;
  see [event cameras](event-cameras.md)). Normal play runs with it at 0.
- Not named yet: the source flags, the per-wave density and 0x48/0x10-byte
  tables, the `+0x9C` point list and the upper bits of the event flags at
  `+0xB4`. They are preserved byte for byte.
- The six model groups decide which models are loaded; the wave records name
  model IDs directly. Reordering models inside a group (the earlier Grand Slam
  ISO test) therefore probably does not change which models the waves spawn.
  This is an inference, not an observation.

## Play test: Grand Slam waves test ISO

Status: **played by the user, who reported that the edited waves work (28/11/2026).**

`outputs/Grand Slam - waves test.iso` (local, not in the repository) was built
from the original ISO with `outputs/waves/grand-slam-test.waves.json`. Only
traffic changed; goals and the Crashbreaker are original.

1. Boot the ISO from scratch in PCSX2 and enter **Grand Slam** from the menu
   (a savestate would bring back the old traffic).
2. On the two-way street after the bend (path P21), the red `COMPCAR14` at the
   back of the queue should start **40 units further back** than in the
   original.
3. About **3 s** after the start, an extra **bus** enters behind that queue.
4. The second wave arrives at about **4 s** instead of 9 s.
5. Between **5 and 7 s**, three extra vehicles (two cars and a van, colour 2)
   join the second-wave lane on P20.
