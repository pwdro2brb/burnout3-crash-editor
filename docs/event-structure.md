# How a Crash event is put together (and what a new level needs)

This page collects what is known about the data that makes one Crash level, as a
base for creating new levels: at a place the game already uses, and at a place no
event uses. Research profile: Burnout 3 USA `SLUS-21050`. Evidence is kept in the
local ledger `.investigations/event-places/` (not published).

## Level numbers

The level number players use (Crash 1 to 100) is the event's position in the game's
progression order (`PRGDATA.BIN`). The editor's event list now shows it (**No.**),
and the header of an event reads, for example, *Level 8 · Grand Slam*.

## The four resources of an event

Every event has a descriptor (0x800 bytes, in `STAGEHED.BIN` and again in the track's
`GAMEDATA.BGD`) with the medal goals (`+0x3A0`), the Crashbreaker count (`+0x3AC`) and
four resources (size, offset pairs at `+0x3BC`). The event loader (`FUN_0014f050`, a
state machine) reads them in this order:

| Resource | Size (Grand Slam) | What it is | Shared? |
| --- | --- | --- | --- |
| 0 | 0x800 | **Start grid and preview camera.** Six transforms (the player's car starts on transform 0), four unknown 0x20-byte entries at `+0x1E0`, and the preview camera route at `+0x3E0` ([event cameras](event-cameras.md)). Relocated by `FUN_003a20e0`. | one per event |
| 1 | 0x2800 | **The event block**: traffic waves, lane speeds and model lists ([traffic waves](traffic-waves.md)). Loaded right after resource 0 and relocated by `FUN_00269fa0`. | one per event |
| 2 | 0x25800 | **The traffic paths.** After `FUN_00269f10` relocates it, the loader points every path descriptor (`0x52288C + i×0x4C`) at its 0x14-byte entries (count at `+8`). | **the whole track file** |
| 3 | 0x2F800 | **The corridors**: the area a car may drive in, as strips of cross sections with a kind per stretch; the game closes the stretches of kind 5 with its walls ([The game's walls](#the-games-walls)). Relocated by `FUN_00271920`; globals at `0x64D344…0x64D368`. | **the whole track file** |

In all 100 events, resources 2 and 3 are the same for every event of a track file:
the ten events of `US_C2_V1`, for example, all point at the same two. So the traffic
network covers the whole crash area of the track, and **any lane of the track can be
used by any of its events**. What makes one level different from another is the
descriptor, resource 0 and resource 1.

## Levels that share a place

Levels that happen "at the same place" start at the same spot. Grouping the 100 starts
gives **68 places**; starts on the same track are either within 36 units of each other
or at least 59 units apart. These levels share their start:

| Track | Levels |
| --- | --- |
| US_C2_V1 | 2 Cross Traffic, 44 Hold Tight, 62 Bus Blockade |
| US_C1_V2 | 3 Marina Mayhem, 43 Bay-side Blitz, 65 T-boned |
| US_C2_V1 | 5 Demolition, 25 Wrecks City, 82 Grid Locked |
| EU_C2_V1 | 9 Roadblock, 30 Don't Look Down |
| EU_C4_V1 | 10 Grapes of Wrath, 93 Gate Crasher |
| EU_C1_V1 | 11 Pump Up the Tram, 51 Winter Wipe-out, 73 Run for the Bus |
| EU_C3_V1 | 12 Get Bent, 49 Cliff Hanger |
| EU_C4_V2 | 14 Jack Knife City, 53 Haul A$$ |
| AS_C3_V2 | 16 Paradise Peril, 37 Tropical Storm, 99 Lost Luggage |
| AS_C3_V1 | 18 Ruined Holiday, 77 Steel Tsunami, 97 Tourist Trap |
| US_C3_V1 | 21 Showdown, 42 3 Ways to Fly, 64 Fear Factor |
| US_C1_V1 | 22 Leap of Faith, 63 Falling Down |
| EU_C3_V1 | 27 Riviera Rampage, 52 High Roller |
| EU_C1_V1 | 28 Riverside Wreck, 87 On Rampage |
| EU_C4_V2 | 29 Grape Fear, 48 Country Chaos |
| EU_C3_V1 | 31 Spin the Wheel, 71 Go for Broke |
| EU_C1_V1 | 33 Snow Joke, 68 Crash Landing |
| AS_C2_V1 | 36 Exit the Dragon, 96 The Crate Escape |
| US_C2_V1 | 41 Hate to be Late, 46 Traffic Jammed |
| US_C3_V2 | 45 Bridge Too Far, 81 Pick up the Pieces |
| EU_C2_V1 | 54 Lanes Lunacy, 94 Highway to Hell |
| AS_C1_V1 | 55 Road to Ruin, 80 Eastern Block |
| AS_C3_V1 | 58 Airstrike, 98 Pure Scores |
| US_C1_V2 | 66 Sunshine Smash, 86 Tram-Pulled |
| EU_C3_V1 | 89 Jumping Jam, 92 Ship Wrecked |

The event list shows the same information in the **Same start as** column.

## The start grid (resource 0)

| Offset | Content |
| --- | --- |
| `+0x000` | transform 0: the player's car. Four rows of 16 bytes: right, up, **at** (the way the car faces), position; then at `+0x40` the **streaming section** the car starts in (see [Streaming sections](#streaming-sections)) |
| `+0x050` … `+0x190` | transforms 1–5 (0x50 bytes each, each with its own section at `+0x40`); in every Crash event all five share one point, 5 to 29 units from the car (median 6.4; behind it in 43 events); probably the start slots of other modes |
| `+0x1E0`, `+0x200` | two 0x20-byte gates (point + a float of 13 to 20, then a direction), count at `+0x3EC` (2 everywhere); the loader sets them up without a model |
| `+0x220`, `+0x240` | two more gates, count at `+0x3F0` (2 everywhere), set up with the model `finish`; `FUN_0014e8c0` shows them on a race's last lap, so both pairs look like race gates |
| `+0x260` | room for 12 more entries, count at `+0x3F4` (0 in every event, and all 12 are zeros) |
| `+0x3C0` | the last of those 12 places, where the editor writes [a level's own time](native-crash-events.md#a-levels-own-time) |
| `+0x3E0` | offset of the **pickup list** (always `0x400`); count at `+0x3F8` (11 to 16) |
| `+0x3E4` | offset of the **ramp list**, right after the pickups; count at `+0x3FC` (0 to 3) |
| `+0x3E8` | 5 in every event; unknown |
| `+0x400` | pickups, 0x20 bytes each: position, a zero, then a code |
| after them | ramps, 0x50 bytes each: a transform (right, up, at, position) and a variant (0–3) |

`FUN_003a20e0` adds the load address to `+0x3E0` and `+0x3E4` only (in a Grand Slam
savestate both are exactly 0x1AD9080 higher than in the file, the address where resource
0 sits). Everything else is plain values, so resource 0 can be copied whole from one
event to another event of the same track.

### Pickups and ramps

The event loader (`FUN_0014f050`) reads both lists:

- **Pickups.** The low byte of a pickup's code picks its model from a table of nine
  names at `0x488080`: `pickup_boost`, `pickup_score01`, `pickup_score02`,
  `pickup_score03`, `pickup_multiplier_skull`, `pickup_multiplierx2`,
  `pickup_multiplierx4`, `pickup_gamebreaker`, `pickup_stealer` (kinds 0 to 8). The
  second byte is a mask of Crash modes: the loader creates the pickup in a normal Crash
  when bit 1 is set, and in two other modes (read from the game's mode object) when bit
  2 or bit 4 is set. In a normal Crash session of Grand Slam exactly its five pickups
  with bit 1 (boost, three cash, x2) had render data in RAM, and the replay after the
  crash showed the gold x2 sign where the list puts it. Most events have 8 pickups in a
  normal Crash (boost, three cash, skull, x2, x4, gamebreaker); most pickups float about
  1.8 units above the road, and 5 % hang 7 to 20 units over it, where a car flies off a
  ramp or a drop.
- **Ramps.** The second list is loaded with the model `ramp`. 55 events have one to
  three, 81 in all. They stand on the road (at most 0.7 units over or under it), tilted with
  its slope (−11° to +18°); most face along it, and some stand up to 13.2 units beside a lane
  or up to 42° off its direction. The variant gives a ramp its size, which `FUN_003a1eb0`
  sets when the level loads:

  | Variant | In the editor | Length × width | Height, left side | Height, right side |
  | --- | --- | --- | --- | --- |
  | 0 | Low | 8 × 6 | 1.2 | 1.2 |
  | 1 | Tall | 12 × 8 | 3.0 | 3.0 |
  | 2 | High right side | 14 × 5.1 | 1.0 | 3.2 |
  | 3 | High left side | 14 × 5.1 | 3.2 | 1.0 |

  Only the players' cars look for a ramp, the nearest one within 20 units (`FUN_003a1d10`):
  the traffic drives through them.
- **Limits.** The loader's state keeps 20 pickup objects and 5 ramp objects, and both
  lists must fit in the 0x800 bytes of resource 0.

The preview fly-by flies over the pickups: the "route" the camera research saw is this
list, so the preview follows moved pickups.

**Anywhere, at any height.** Neither list needs a lane. In a hidden PCSX2 (21/12/2026) pickups
1.8, 5 and 10 units over the road and one beside a lane showed, and ramps of the four kinds in
the middle of the road, one of them turned 45°, worked. A ramp 0.3 or 0.6 units over the road
still took the car up. The car drove under one raised 1, 2 or 4 units, but a car that comes
down on a raised ramp drives on it. A ramp sunk into the road is a smaller ramp. The tall
ramp took the car about 4 units up at 52 mph, and 4.5 to 6 at about 90. On a test ISO the editor
built, a car went off a tall ramp in the middle of the road at that speed and got a multiplier
hung 5 units over the road, 35 units past the ramp.

**Which way X goes.** The game's world is right-handed with Y up: seen from above with Z up, X
grows to the **left**. A map with X to the right, as the editor drew it up to v1.4.0, is a
mirror image of the level: a turn to the right in the game is a turn to the left on it. For the
same reason the row called *right* of a transform points to the driver's left.

The car faces the **at** row: in a recorded Grand Slam run the car moved off the start
exactly along it (dot product 1.000), and in all 100 events it follows the nearest road
(median |cos| 0.998; the other rows 0.03). The lane map draws it as a red **START** arrow.

**Runtime test** (isolated PCSX2, Grand Slam running, RAM edits only; the game restarts
the event on its own after the crash):

- transform 0 moved 30 units back along its road → after the restart the car stood
  there, with the same heading;
- transform 0 replaced by Get Bent's (same track, 415 units away) → after the restart
  the car stood exactly at Get Bent's start (0.26 units off, same heading), but in a
  second run it then fell through the ground. A restart does not load the track around
  a far new spot. A load from the menu did, with Get Bent's whole resource 0, whose
  transforms carry Get Bent's streaming section (see [Streaming sections](#streaming-sections)).

**Play test** (`Start test - levels 8 and 12.iso`, played from the menu): Get Bent
(level 12), with its start 30 units further back, worked. Grand Slam (level 8), with
Get Bent's whole resource 0, started the car at Get Bent's place with Grand Slam's
traffic and showed **Get Bent's pickups** (multipliers). That is exactly what the copy
does: only the player's position and the pickups change, everything else of the event
stays (the user confirmed this; no rendering problem was seen). The pickup and ramp test
that followed (an x2 and a new x4 in front of Grand Slam's start, a new ramp, Trailer
Trash's cash pickups turned into multipliers) also worked.

### Streaming sections

The game streams each track in sections. `STREAMED.DAT`, next to the track's
`GAMEDATA.BGD`, is a chain of records `(1, section, size, 0)`, two per section, each
holding the four corners of the section's area. The event loader (`FUN_0014f050`, case
0x17) keeps pointers to the six start transforms (`0x648510`); `FUN_00150be0` sets the
player's stream index (`0x64CE38`) from `+0x40` of the car's transform, and
`FUN_00302d20` streams the sections around that index. In all 100 events `+0x40` is a
section whose area holds the start (in 75 the lowest such number, in 25 the other of two
overlapping neighbours); in some events (Danger Zone) the back slots carry the
neighbouring section.

So a start moved into another section must take that section along. The first test ISO
of moved levels kept the old number, and at the new place the car fell through an empty
map with the traffic out of sight: this fits the game loading the area around the old
start. Copying a whole resource 0 from another event worked, and the section comes with
it. The play test of the corrected ISO confirmed it: with the new section the map loaded
at the new places (U-0007).

`resources/stream_sections.py` reads `STREAMED.DAT` and finds the section of a point.
`place_start` gives the start the section of its new spot (the nearest area when none
holds it), and writing a grid moves transforms 1–5 along with the car and writes the
section into all six. The sections are only written when the start's section changes,
so an event whose start does not leave its section keeps its back slots as they are.

### The red barrier behind the start

In every original event the car drives towards higher section numbers: just ahead of
the start lie its own section and the next ones, behind it the previous ones. Along the
drive from each start to its junction, and at every pickup of every mode, some section
from the start's onwards holds the point, in all 100 events
(`stream_sections.out_of_reach` finds none behind). The drive also goes through
consecutive sections (`stream_sections.skips` finds no jump in the 95 events whose start
lies on a traffic road; the other five start off the traffic roads). Behind the car the
game blocks the way back with a red barrier; hitting it starts the impact time. The
barrier is not part of Crash mode: it shows in races too.

The play test of `New places test 2` loaded the map at the new places, so the section
fix works, but all three moved levels drove towards *lower* section numbers. A red
barrier stood across the road about where the start's section ends (Twister: section 53
ends 40–50 units ahead of the car), between the car and the junction, so no crash with
the traffic could happen. Where the game draws the barrier was not found in the code
(U-0009); the rule below follows the 100 originals and that play test.

`relocate` now only uses roads from which the drive to the junction and the moved
pickups lie in the start's section or after it, and the drive goes through consecutive
sections, and refuses a junction where no road does. (Without the second condition
Danger Zone would have entered J2 on P49, from section 38 straight into section 46, a
jump no original level makes.) When a junction is chosen, the Start and pickups tab
names the road the car will take, or says why no road can be used. With the rule, the
three levels of `New places test 4` played at their new junctions.

#### The race route at the start

The section rule was not enough everywhere. In the play test of the mega test ISO, level 4
moved to Tropical Drive Eastbound (AS_M1_V1) had the barrier in front of the car although
its drive ran towards higher sections, and level 6 on the same street of Tropical Drive
Westbound did not. The race takes that street twice, once each way: two corridors of the
track's corridor table ([the game's walls](#the-games-walls)) share the same corners in
opposite order.

When a car has no stretch of a corridor yet, the game's tracking (`FUN_0014ca20`) calls
`FUN_00148a80` with the car's position: the car takes the stretch whose four corners'
centre is nearest, and the way its corridor runs. In all 100 original levels that stretch
runs the way the car faces. Every moved start a play test showed with the barrier in front
(levels 2, 4 and 26 of `New places test 2`, level 4 of the mega test) had it running the
other way, and every start that played well had it running the car's way. So the barrier
goes behind the car as the route runs (the code that draws it is still not found, U-0009).

On the shared street both passes are at the same distance, and the game's arithmetic
decides. `FUN_00148a80` works in single precision on the vector unit: the centre is
(((v0 + v1) + v2) + v3) × 0.25 with the corners in the order of the stretch's record, the
distance (dx² + dy²) + dz², every step rounded toward zero (the PS2's rounding and PCSX2's
default VU rounding mode), and only a strictly smaller distance replaces the best one, so
the corridor listed first keeps a tie. Summed in opposite order, the two centres come out
equal or one rounding step apart. That arithmetic gives the pass the play tests showed at
all three starts played on that street: level 4 (equal centres; the corridor listed first
runs against the car, and the barrier stood in front), level 6 (equal centres in this
rounding; the corridor listed first runs with the car) and Crash Fu moved there in the
merged ISO (centres one step apart; the nearer one runs with the car). Rounding to nearest
would have put the barrier in front of level 6's car, double precision in front of Crash
Fu's.

`track_walls.Walls.route_way` repeats that computation, and `relocate` only uses roads
from whose start the route runs the car's way, at the start and at points up to half a
unit around it (`ROUTE_JITTER`), so a start that rests on a rounding step is not used.
Turning the car around, as the user did on Tropical Drive, works for the same reason: the
barrier then stands behind it. At level 4's junction the editor now brings the car in on
P23 instead of P22, and in the user's play test (18/12/2026) the barrier stood behind it.

#### The end of a track that does not loop

Level 14 moved to Mountain Parkway Westbound (US_P2_V2) started in section 89 of 92, and
the ground stopped holding the car after a short drive. The streamer (`FUN_00302d20`)
loads two windows around the player's section, from 4 sections behind to 4 ahead and from
8 behind to 8 ahead, counting modulo the number of sections, and `FUN_00302160` only moves
them forward. On a point-to-point track (the eight P tracks: Mountain Parkway's last
section lies 9,195 units from its first) the windows of a start near the end take in the
far start of the track instead of what lies ahead. That fits ground that stops holding the
car. No original Crash level is on such a track, and every other level of the mega test
started at least 21 sections from the end. `stream_sections.loops` tells a loop (the last
section next to the first: all 28 C and M tracks) from a point-to-point track, and on the
latter `relocate` keeps the drive and the pickups `END_MARGIN` sections (8, ASSUMPTION
A-0004) away from the end. Moved to the same track with this rule (J5), level 14 worked
normally in the user's play test of 18/12/2026. The race gates it keeps from its own track
(resource 0 `+0x1E0`), the other explanation until then, came along in that test too.

`resources/start_grid.py` reads and writes the start, the pickups and the ramps, places
them on a road and copies a whole resource 0 from another event of the same track; the
**Start and pickups** tab of the editor uses it.

## Moving a level to another junction

`resources/junctions.py` finds the junctions of a track from its traffic paths: places
where two paths cross at the same height (within 4 units) at an angle of 25° or more,
merged within 40 units. A junction is *used* when an event's start or pickups are within
150 units of it. The 18 Crash track files have 159 junctions; 104 have no event nearby
(71 of them with three or more roads), for example US_C1_V1's J1 (9 roads, 837 units
from any level).

`resources/relocate.py` moves a whole level to one of them, keeping its design
([its own place](#the-place-a-level-is-built-around) goes to the new junction):

- the car starts as far before the new junction as it started before the old one, on
  the road leading into it (by default the longest one);
- the pickups keep their places around the junction, turned with the approach road, and their
  heights over the road. One that hung where only a drop of the old place takes a car goes to
  the usual 1.8 units, and one that would land far from every road goes to the nearest one;
- a ramp keeps its place beside its lane, its angle to it and its height over the road;
- every traffic road the waves use gets the road that plays the same part at the new
  junction: about the same angle to the car's approach (within 35°) and the same side,
  so a queue waiting on the car's right still waits on its right, as far from the
  junction; entry points, release times and lane speeds come along. Vehicles that would
  stand past the end of their new road are left out;
- a lane whose road has no such match is recreated on another road (see
  [Road spots and recreated lanes](#road-spots-and-recreated-lanes)) and is left out only
  when no road there can take it.

Results on the disc: Twister (level 4) to US_C1_V1 J1 kept 28 of its 28 vehicles,
Danger Zone (level 26) to J2 kept 44 of 44, Cross Traffic (level 2) to the top avenue
of US_C2_V1 (J8, a junction with a short side road) kept 19 of 45. The editor does this
with the **Move level** page of the Start and pickups tab, which also moves the
level's intro and score cameras ([event cameras](event-cameras.md#camera-paths-introkfs-and-afterkfs)).

The first test ISO (`New places test - levels 2, 4 and 26.iso`) kept each start's old
streaming section, so the map did not load at the new places and the car fell. The
relocation then gave the start the section of its new spot (Twister 23 → 53, Danger
Zone 22 → 50, Cross Traffic 17 → 29): in `New places test 2 - levels 2, 4 and 26.iso`
the map loaded, but the red barrier stood before each junction (see
[The red barrier behind the start](#the-red-barrier-behind-the-start)). In
`New places test 4 - levels 2, 4 and 26.iso` the cars come in towards higher sections
through consecutive ones: Twister on P49 (section 47), Danger Zone on P17 (section 43),
Cross Traffic on P6 (section 26). The user played it and everything worked (U-0008
closed); test 3 was built with the first half of the rule only and was never played.

Not moved: the event block's other tables (`+0x9C` points, the 0x48-byte per-wave
records, `+0xAC`) and resource 0's race gates at `+0x1E0`. The levels of test 4 played
with them left at the old place, so they do not stop a moved level from working; what
they do is still open.

### The place a level is built around

Until December 2026 a move took the junction nearest the pickups to the chosen one. In 22 of
the 100 levels that junction lies behind the car's start, and in others the crash happens on
a road after it, so the parts of the level came apart. In the user's play test of 18/12/2026,
the cars of Shut Up and Jump (level 6) moved to AS_M1_V2 J4 were very far from the player: its
queue stood 690 to 720 units from the car's start, and 205 to 234 in the original. The user
then played six levels moved by the rule below (3, 6, 11, 15, 18 and 19), and they worked
(20/12/2026).

`relocate.own_place` now picks the place: a junction, or the spot of a road
([`road_spot`](#road-spots-and-recreated-lanes)), that lies ahead of the car and within 300
units of the middle of the pickups. The share of the level's vehicles whose roads pass
there counts most, then how near the pickups are. It is not the junction nearest the pickups
in 56 of the 100 levels (a road spot in 53 of them). At the same junction, level 6's queue
now stands 204 to 234 units from the car.

Both rules on the same 1,175 moves (each level to up to 4 junctions of its track and of two
others):

| | Nearest junction | Own place |
| --- | --- | --- |
| Moves the rules allow | 464 | 521 |
| Vehicles kept (mean) | 52 % | 74 % |
| Change of the distance from the start to the crash area (mean) | 142 units | 19 units |
| Pickups that end up off the road | 56 % | 30 % |
| Levels that lost all their traffic in every move | 12 | 0 |

The 12 levels were 18, 19, 27, 54, 56, 61, 72, 77, 87, 94, 97 and 100; another 11 lost all of
it in at least half of their moves.

### The second player's start in a moved level

Team Crush and Double Impact start the second player's car at transform 1 of resource 0
(transforms 2 to 5 repeat it in all 100 levels). Single Event and the World Tour have one car
and do not use it. Up to v1.3.0 a move only kept its distance and side from the first car,
whatever was there: in Marina Mayhem moved to AS_C1_V2 J9 it stood on the other carriageway,
and the traffic hit it 2 seconds after the start (19/12/2026, hidden PCSX2).

In the 100 original levels the second car:

- stands beside the first one, 4.9 to 29.4 units away (6.3 or less in half of them), at most 6
  units behind it and 3.6 ahead, at its height and facing its way;
- is on a traffic lane in 95 of them: 51 on one that runs its way, 44 on one that runs the
  other way;
- is inside the roads the game leaves open, where the race route runs its way; 97 have 45 units
  of straight road ahead (the other three 34 to 36), and in 97 no wall stands between the cars;
- has no vehicle standing within 18 units, nor less than 27 ahead on its line, and the first
  one that drives through its place comes after 11 seconds.

`scripts/resources/second_start.py` now looks for such a place: the nearest lane beside the car
that keeps those rules, then the road beside it, and last the car's own lane, a little ahead.
Asked about the 100 originals without seeing their second car, it finds a place that keeps every
rule in all of them, within 3 units of the game's own in 75. The same 399 sampled moves:

| | Before | Now |
| --- | --- | --- |
| Second car outside the roads the game leaves open | 96 | 0 |
| More than 6 units from the middle of every lane | 103 | 0 |
| A vehicle standing within 12 units of it | 3 | 0 |
| Any of the rules above broken | not counted | 0 |

The test ISO of 20/12/2026 has ten levels moved by the editor, eight of them to C tracks. It
was driven in a hidden PCSX2 with two cars, each on its own pad (20/12/2026). In Team Crush the
eight levels on C tracks loaded. Both cars started within 0.05 units of their planned places, on
the road, and nothing hit either before it set off. Both drove into the junction, and the first
crash came 8.6 to 14.4 seconds after the start. Double Impact loaded and played the same way in
levels 3 and 36. In Marina Mayhem the second car now starts 6 units beside the first, on lane
P22 of the same carriageway, and nothing hits it.

The Start and pickups tab shows the second car with a hollow arrow (**2ND**) and places or
turns it like the first one. Moving the first car puts the second beside it again, and the tab
warns about a second car that breaks the rules.

### Split screen has less room for a track

Two players cannot play a level on the M and P tracks, the long race tracks without Crash
events: the game stops on the loading screen of Team Crush, and Double Impact lays out its memory
the same way.

The game lays out its memory in one of three ways (`FUN_00222650`; the one in use is the word at
`0x1D6E204`): 0 in the menus, 1 with one player and 2 in split screen (`FUN_0013cc70`, the only
caller that asks for it). Both put the track's scenery, `STATIC.DAT`, at `0x1015880`. With one
player it has `0x780000` bytes there, and in split screen only `0x580000`, with the buffers of
the streamed sections right after it. The game reads the file without looking at its size.

| Tracks | `STATIC.DAT` | In split screen |
| --- | --- | --- |
| the 20 C tracks, which hold all the Crash levels | `0x400000` to `0x560000` bytes | fits |
| the 16 M and P tracks | `0x6A0000` to `0x780000` bytes | too big |

Levels 7 (on US_M1_V2) and 34 (on EU_P2_V1) of that ISO stopped on the loading screen of Team
Crush, with the memory laid out for split screen (20/12/2026, hidden PCSX2). In level 7 the first
`0x580000` bytes of the scenery in memory matched the file at 96 %, and nothing past them did. In
levels 3 and 26, which loaded, 97 % matched, and their files end before that point. With one
player, Single Event loaded both: level 7's car started on its road and crashed at 10 seconds,
and level 34's drove 389 units along its road. The game's own menus agree. With the same profile,
Single Event > Race offers the M and P tracks (Lakeside Getaway, Kings of the Road, Frozen Peak,
Tropical Drive and others), while the Race of the Multiplayer menu offers only the 20 C tracks.
Party Crash plays one player at a time, on the whole screen; it was not tried with a moved level.

So the editor marks those tracks **one player only**: 14 of the 33 that it offers (all but
AS_C1_V2 of the ones without Crash events). Single Event and the World Tour have room for every
track. Making the M and P tracks fit would take 2 MB from the buffers of the streamed sections;
that was not tried.

### Road spots and recreated lanes

Long roads such as highways have few junctions, so a level can also go to any spot of a
road (`relocate.road_spot`, **Road spot** in the editor: click the road). The spot is the
nearest point of the nearest road, and the roads passing within 15 units of it are the
ones the car can drive in on.

Every level's traffic block has a traffic source for every road of its track, but its
lanes were made for its own place: 252 of the 3,005 vehicles of the 100 levels (84 lanes)
are on roads more than 45 units from it, background traffic that does not touch its roads
(943 vehicles from the junction nearest the pickups, which a move used before). A move used
to leave out every lane with no road playing its part at the new place. Now such a lane is
recreated, busiest first:

- a lane through the old junction goes onto a road through the new place, at any angle:
  one no lane uses yet first, then the one where fewer of its standing vehicles would
  fall off the road, then the one that turns least from the old road; never the car's
  own road;
- a lane away from the old junction goes where the level's turn and shift take it, onto
  the nearest road there (within 30 units) that runs the same way;
- two lanes share a road only when no wave lists both, and a lane is left out only when
  no road can take it or when the event block has no room for it (the editor gives the
  move the block's own check).

When the block has no room, each wave first keeps its list of lane speeds: the first wave
of every level lists a speed for every road of its track (29 to 311 entries), and a moved
list with other roads needs new space, which 12 levels do not have. Kept in place, the list gives each road the
speed of the road whose lane moved onto it, and the other roads keep theirs. Only then
are recreated lanes left out, the least busy first.

A lane's speed belongs to its traffic source and slot, not to its road: one road can
carry several sources at different speeds, and in 58 of the 626 roads with lanes in the
100 levels (32 levels) the speed in force for the road is not the one of the source its
lanes use. A moved lane now takes the speed of its own source and slot. Lanes recreated
on one road share that road's source, which has one speed at a time, so a lane that
stands still (speed 0) and one that drives never share a road. In the mega test, level
15's standing queue of the first wave had been recreated on the road that the second
wave's moving traffic took, and none of its vehicles moved (the user's play test); levels
11 and 16 had standing queues driving off. Redone with the editor, the mega test's moves
give every lane its own speed (level 15 keeps 21 of its 52 vehicles where it kept 27).
That is 17 of the 18 levels: the editor now refuses level 14's old place, too near the
[end of its track](#the-end-of-a-track-that-does-not-loop). The user played levels 11, 15 and
16 made this way on 18/12/2026: their traffic drove, at its normal speed.

The game's levels never have a standing vehicle within 12 units of the car's start in a
wave that starts with the event (none of 1,357), so a move leaves out any vehicle that
would stand there; before, 53 of the sampled moves below put one there. Since 20/12/2026 it
also leaves out one that would stand less than 27 units ahead of either player's car, on its
line: the game's levels have none there either.

`.investigations/event-places/artifacts/lane_recreation_check.py` compared this with the
previous rule on every level (up to 8 junctions and 4 road spots of its track each) and on
3 highway spots of each Continental Run direction for the 77 levels that can change track,
all moved by the junction nearest their pickups:

| Moves | Vehicles kept before | Now | Median share kept |
| --- | --- | --- | --- |
| 336 to junctions | 4,621 of 10,808 (43 %) | 6,206 (57 %) | 35 % → 59 % |
| 254 to road spots | 2,549 of 7,627 (33 %) | 4,011 (53 %) | 24 % → 53 % |
| 186 to Continental Run spots | 1,719 of 5,384 (32 %) | 2,853 (53 %) | 27 % → 58 % |

17 moves keep fewer vehicles than before, all because of the 12-unit rule. No move that
fitted its block before is refused now, and of the 51 sampled moves of 12 levels (9, 30,
33, 41, 43, 50, 54, 67, 73, 74, 88, 94) that the block refused before, 7 still are (levels
9, 30 and 67). Over every junction of those 12 levels, 46 moves were refused and all of
them fit with the original speed lists; with the room check 43 fit
(`speeds_room_probe.py`). Standing vehicles less than 10 units apart on one road in one
wave: 335 in the moves against 257 before, about 0.4 per move, against 71 in the 100
original levels (0.7 per level). What the game does with a speed left on a road the level
no longer uses is not known.

### The game's walls

Burnout 3 closes the roads a race or a level does not use with glowing barriers that show
only when a car is near them (players call them invisible walls). A level moved onto such a
road starts behind one, drives through one or faces one right after the start: the user
found level 76 unplayable after a move along its own track, and in the emulator the car,
driven straight, hit the barrier about 30 units after the start (0 vehicles totaled).

The barriers come from resource 3, the corridor table. In every track file the u32 at
`0x274` is its offset (all 377 stages of the 36 files point their resource 3 at it), and
`FUN_00271920` relocates it:

- a 9-word header: `+0x04` number of corridors, `+0x08` route nodes, `+0x0C` highest
  section, `+0x14` the corridor entries, `+0x18` a distance table, `+0x1C` an index table,
  `+0x20` the vertices (always `0xB0`: 16-byte x, y, z, 0 records);
- 16-byte corridor entries (a, b, c, flags), whose offsets count from the entry itself:
  n = (flags & 0xFFFF) + 1 cross sections, a closed loop when flags & 0x10000; at a, n
  pairs of u16 vertex indices (left edge, right edge); at b, a pair of floats per section
  (distance along, width); at c, a 10-byte record per stretch: route node, a kind word, the
  corridors beside it (0xFF: none) and the matching section in each;
- the low three bits of the kind word's high byte are the stretch's kind. Roads are kinds
  0 and 1 (44,136 and 42,543 stretches), verges kind 4 (113,058), closed areas kind 5
  (96,703: the wide bands beyond the verges, side-road mouths and the islands where a road
  forks off).

The game treats kind 5 as closed: its nearest-section search (`FUN_00148a80`) skips such
corridors, a look-ahead (`FUN_00148c20`) stops at them, and the drivers' scan around a car
(`FUN_0013df60`) marks kind-5 stretches beside and ahead of it as walls. All 100 original
starts lie in stretches of kind 0, 1, 3 or 4. In the emulator the car hit the barrier where
that open area ends: in one run on the edge between a kind-4 verge and a kind-5 band, in
another between 29 and 37 units after the start, where the edge lies 30 units ahead along
the car's heading. Working assumption **A-0003**: the walls stand on the edges of the area
covered by stretches whose kind is not 5.

`resources/track_walls.py` reads the table, and **Move the whole level** uses only roads
from which:

- the start and the drive, checked every 3 units with the car's width (2.5 units), stay in
  the open area up to 20 units before the junction (the original junctions lie on the
  edge of the open area, where the side roads close);
- the car, driven straight from its start, has 45 units before the first wall, or the
  whole drive when it is shorter (97 of the 100 original starts have 45; the lowest are 26,
  37.5 and 41).

Among those roads the longest is taken, as before. When none is left the move is refused
and the note under the junction list says why. Over the 448 junction moves the editor
allowed before (every level to every other junction of its track,
`wall_rule_sweep.py`), 121 put the start in a closed area; now 140 moves are refused, 293
keep their start and 15 take another road.

Level 76 at the same road spot now drives in on P44 instead of P0: 5 units further from the
barrier and turned 10° away from it, with 60 units of straight road ahead (40 before). In
the emulator, with that start written into the game's memory, the car driven straight
glanced off the barrier at about 59 units, reached the traffic and totaled 2 vehicles. At
the old start the car's heading turned about 11° towards the barrier while it waited at the
start screen; at the new one it did not turn. Why it turns is not known.


`DATA/STAGEHED.BIN` is the game's table of every stage: 377 records for 36 track
variants (100 Crash events with keys starting `1G`, 181 stages without a key, the rest
keys starting 00–03 and 0A–0E). Its `+0x3C0` is the record's own row. Every track's
`GAMEDATA.BGD`, with or without Crash events, has the same stage table at `+0x260` (count,
first descriptor at `0x3000`, end), descriptors of 0x800 bytes with the same four
resources, and version-8 event blocks with traffic; the race stages of a track share one
resource 0 without pickups. 18 variants have no Crash event: all M and P tracks,
EU_C1_V2 and AS_C1_V2.

So a Crash on such a track needs a Crash descriptor in its `GAMEDATA.BGD` (key, goals,
Crashbreaker count, its own resource 0 and event block, the track's resources 2 and 3)
and one of the 100 Crash slots (STAGEHED record and progression entry) pointed at it.
The files must keep their size in the ISO, so one race stage of the track has to become
the Crash event.

### How the game finds a stage

A Crash slot's progression record (`DATA/PRGDATA.BIN`) holds the pair (track, key), and
its STAGEHED row repeats it at `+0x390`. The World Tour takes the pair from the progression
record (`FUN_0030c560`), but Single Event's Crash menu (`FUN_003c9340`), the multiplayer
Crash setup (`FUN_0030be20`) and other menus ask `FUN_003e8fc0` for the track, and that
function makes it out of the key's own characters 7–12 (`1G0304USC1V2` → `US_C1_V2`). The
Crash menus also sort the levels into regions by those characters, so a key cannot be
renamed. The stage loader (`FUN_0014f050`, loader object
at `0x6481A0`) opens the track's `Gamedata.bgd`, scans the stage keys at the start of the
file (`+0x8`, count at `+0x260`) for the key, reads the descriptor at the matching pointer
(`+0x198`), then reads resources 0–3 one after another. Races go another way: they ask
for a generic key (the offline single race on Kings Of The Road Westbound asked for
`OFFSGRCF`) and take the racer table, car count and traffic block from tables in the
file's second header block (`+0x800`), by index. So a Crash slot can name any track whose
file has a stage with the slot's key.

### A Crash level on a race-only track (research prototype)

A race-only track has no free sectors, so the level takes the place of the **online
single race** stage (key `ONSGRCF`). On five US race-only tracks (M1_V1, M1_V2, P1_V1,
P1_V2, P2_V2) that stage's traffic block is its own: no other stage uses it and it is in
none of the race-traffic tables of the file header. The generic keys appear in no other
data file and not in the executable. The working assumption is that offline play never
loads that stage (A-0001). The offline single race on an edited track still asked for
`OFFSGRCF` and ran; Road Rage, Burning Lap, Eliminator and the two-player races were not tried
(U-0010).

`scripts/resources/track_transfer.py` builds the level there:

- the descriptor gets the level's racer table, goals, Crashbreaker count, cars and laps
  and the pair (track, key), and the level's key replaces `ONSGRCF` in the header;
- resource 1 becomes a Crash traffic block built from the track's race block: its
  traffic sources (flags cleared, as in every Crash event), the `+0x44` table, the
  `+0xAC` list and one wave that lists every source lane with the race speeds but no
  ambient traffic. The race-only tables are empty and the model lists are the level's,
  and so are the block header's special models (the five IDs at `+0x00` and the flags at
  `+0xB4`: the tram, or a train no wave uses, in 23 of the 100 levels), so trams go with
  the level (`level_header` accepts the headers of all 100 levels);
- resource 0 (start, pickups, ramps and race gates) goes in the last sector of the old
  traffic block's room;
- the level is then placed at a junction of the new track as **Move the whole level to**
  does (`relocate.py`, with the new track's roads and traffic sources), and its race gates
  and both camera paths ([intro and score](event-cameras.md#camera-paths-introkfs-and-afterkfs))
  move with it;
- the slot's pair in `PRGDATA.BIN` and `STAGEHED.BIN` names the new track;
- the executable (`SLUS_210.50`) gets a new `FUN_003e8fc0`, in the same 28 instructions:
  the track of the STAGEHED row whose key is asked for (the file loaded at boot, pointer at
  `0x51A86C`), else the original rule. In the original files every keyed row names the
  track its key gives, so only a moved level's answer changes (A-0002). PCSX2 knows a game
  by the XOR of its executable's 32-bit words (`BEBF8793` for this release) and finds
  patches, cheats and savestates by it, so the patch also sets the unused word at file
  offset `0xFC` (between the ELF program headers and the first segment) to keep that value.

Without the patch, Single Event loads the level's own track: the user's play test of
T-boned (level 65) moved to Continental Run showed the intro camera over empty space and
then the level at its old place. With the patch written into the game's memory in an
isolated PCSX2, Single Event > Crash > T-boned opened `tracks/EU/P2_V1/Gamedata.bgd` and the
level played on Continental Run. The test ISO the editor then built, with the patched
executable on the disc, did the same: T-boned loaded Continental Run and played to the
results (8 vehicles), and Heavy Hitter (moved within its own track) kept its track. The
World Tour works too: Marina Mayhem, moved from US_C1_V2 to AS_C1_V2, loaded the new track
from there and played to the crash (19/12/2026, hidden PCSX2); the World Tour's map still
shows the level at its old place. Team Crush loads the new track too, with
[both cars on its road](#the-second-players-start-in-a-moved-level), except on the M and P
tracks, which are [too big for split screen](#split-screen-has-less-room-for-a-track).

An earlier run, with the test ISO `Track transfer test 1 - levels 3 and 1` and no patch,
was read as Trailer Trash on US_P1_V1 and Marina Mayhem on US_M1_V1 reaching the results.
That run identified the tracks only by their scenery; by the code above it loaded the
levels' own tracks, so it says nothing about the transfer.

The editor offers this as an experiment: in the Start and pickups tab, the **Track** list
of **Move level** has the 33 tracks whose online race stage `track_transfer.find_host`
accepts, with their names from the executable's track table at `0x3CC560`/`0x3CC680`: first
the 15 without Crash events, then the 18 with Crash events, each with how many levels it has.
On those the track's own levels stay as they are and the moved level takes the online race
stage next to them; their junctions show as used. Three tracks are refused: on EU_M1_V1 and
US_P2_V1 the online race shares its traffic block with the offline battle race `OFFBTRCF`, and
EU_C1_V2 lists the online race twice with the same block, which would then belong to two
stages. On all 33 no other stage's resources overlap the host block and the block is in none
of the header's race-traffic entries (`+0x800`: sizes at `+0x2034`, offsets at `+0x2040`). A
track takes one moved level, so a track another level was already moved to is not offered.
After the move, the waves, models and start tabs edit the
level in that track's stage; **Undo all** brings it back to its own track. The export
writes the new track's `GAMEDATA.BGD`, `STAGEHED.BIN` and `PRGDATA.BIN`, and the default ISO
name ends in "moved to another track (NOT VALIDATED)" while A-0001 is open (U-0010).

## What a new level needs

The game has 100 event slots; a new level takes the place of an existing one (the
slot keeps its name in the menus). With what is known now:

- **New level at a place the game uses.** Pick an event on that track and change its
  traffic with the Traffic waves tab: every lane of the track is available, including
  the lanes other events use. Move the start along its road and place the pickups and
  ramps in the **Start and pickups** tab, or copy another event's start, pickups and
  ramps.
- **New level at a place no event uses.** **Move the whole level to** a free junction of
  the track (the intro and score cameras come along), then adjust the traffic, pickups
  and start there.
- **New level on another track**, with or without Crash events of its own: works in the
  emulator as a research prototype
  ([above](#a-crash-level-on-a-race-only-track-research-prototype)); the editor offers it as
  an experiment (NOT VALIDATED: the other offline modes on such a track are untested), and the
  M and P tracks are for one player only.
- **Still unknown** (open questions in the ledger): what the rest of resource 3 holds
  (its distance and index tables) and whether the walls are exactly the edges of the
  corridors that are not closed (A-0003); whether the four race gates at resource 0
  `+0x1E0` matter in a Crash (moving two of them in memory did not change the car's
  heading); why the car's heading turns at some starts while it waits; and how the results
  tally camera picks its route (probably the level's path in `DATA/AFTER.KFS`).

## The crash cameras

What was observed in an isolated PCSX2 (Grand Slam, no controller input) with the
camera block at `0x1E32A00` (in that session):

| Field | Meaning (observed) |
| --- | --- |
| `+0x50` | camera position |
| `+0x60` | a point 10 units below the camera |
| `+0x70`, `+0x78` | horizontal heading (x, z) |
| `+0x4C` | 10.0 most of the time, 13.8 once (a zoom value?) |

- Before GO the camera holds a still view behind the start grid.
- While driving it follows the car 12.1 units away.
- About two seconds before the car hit the queue, the camera **cut to a fixed spot
  beside the road** (about 22 units from the crash point and 11.6 units higher), then
  went back to following the car, and stayed 15.2 units from it once it stopped.
- None of these camera positions is stored as world coordinates anywhere in the track
  file, so the crash camera is placed by the game at run time from the situation, not
  from data in the event. A new level should therefore get its crash camera for free.
- Without input the game restarts the event about 14 seconds after the crash, so the
  results tally was not reached in these runs. Savestates taken during the tally (start,
  middle, the moment it stops) are still needed for that camera.

## Traffic model shapes

The traffic model files (`.BTV`) store their vertices in PS2 VIF `UNPACK V4-32` blocks
(command byte `0x6C`): about 4,200–4,800 points per model. Plotted from above and from
the side, the points already show recognisable shapes (the bus windows, the tuk-tuk),
but several parts (wheels, doors) are stored in their own local coordinates. Decoding
how the parts are placed would let the editor draw a real preview of every model.
