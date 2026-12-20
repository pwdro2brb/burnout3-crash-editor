# Event cameras: the preview fly-by and the results tally

Every Crash event uses two scripted cameras:

1. **The preview fly-by**, before the countdown: the camera leaves the player's car,
   flies down the road to the junction and shows the traffic.
2. **The results tally**, after the crash: the camera travels along a route and shows
   the value of each wrecked vehicle. It stops after the last wrecked vehicle on its
   route or at the end of the route, so in several events it stops before showing every
   wreck.

Placing an event in a new location needs both. This page records what is known so far
(Grand Slam, USA `SLUS-21050`, PCSX2 1.7.2521). Research is ongoing.

## Resource 0 of the event

Each event descriptor in the track's `GAMEDATA.BGD` has four resources. Resource 0
(0x800 bytes in Grand Slam) is loaded right before the event block, and the game
relocates its two offsets at `+0x3E0` and `+0x3E4` (`FUN_003a20e0`).

| Offset | Content in Grand Slam | Status |
| --- | --- | --- |
| `+0x000…+0x1DF` | six 0x50-byte transforms (3×4 rotation, position, value `0x25`) | **Start grid.** The player's car sits exactly on transform 0 (-2680.9, -27.5, 754.9) before GO. |
| `+0x1E0…+0x25F` | four 0x20-byte entries: position, a float (13–20), a direction; one pair next to the start, one near the queue of lane P20 | unknown |
| `+0x3E0` → list | 13 entries of 0x20 bytes: position, then a code such as `0x700…0x703`, `0x604…0x607`, `0x204…0x206`, `0x408`, `0x200` (count at `+0x3F8`) | **The pickups** ([event structure](event-structure.md#pickups-and-ramps)): low byte = kind, second byte = Crash modes |
| `+0x3E4` → list | empty in Grand Slam (count at `+0x3FC`) | **The ramps** |

## The preview fly-by

Observed in an isolated PCSX2 copy, sampling the camera position 20 times per second:

- While the preview plays, the game sets the flag at `0x00665ea0`. The event clock
  starts again from zero and the traffic schedule is fast-forwarded: every timed
  vehicle due before 45 s is released at once and later waves load 0.1 s apart (Grand
  Slam had both waves loaded by 4.1 s instead of 9 s). This is how the preview shows
  the whole traffic of the event.
- The camera (a position vector at `0x01E32A50` in that session) holds behind the car
  for about 4 s, then flies to the junction. It passes 12–14 units above the points of
  the resource-0 list, in order — `0x700`, `0x200`/`0x204`, `0x701`, `0x604`/`0x705`,
  `0x702`/`0x205`, `0x703`, `0x606` — slowing down or pausing near several of them, and
  ends above `0x606` at about 12 s.
- The flag then returns to 0 and the camera waits, static, behind the car on the start
  grid: the screen before the countdown.

So the preview camera tours the pickups of the list at `+0x3E0`. That list turned out
to be the event's **pickups** (the low byte of each code is the kind, the high byte the
Crash modes that show it; see [event structure](event-structure.md#pickups-and-ramps)),
so moving pickups also changes where the preview flies.

## The crash (impact) camera

Traced in an isolated PCSX2 (see [event structure](event-structure.md#the-crash-cameras)):
about two seconds before the car hit the traffic queue, the camera cut to a fixed spot
beside the road, then followed the wreck. Its position is not stored as world
coordinates in the track file, so the game places it at run time.

## The results tally

Not observed yet: the unattended test run ended without wrecked vehicles, so no tally
was shown. The working hypothesis is that the tally camera follows a stored route too,
probably the same resource-0 list or the event block's `+0x9C` list of (node, path)
points (725 valid points across the 100 events), and stops after the last wreck it
passes. That would explain why wrecks away from the route are not shown.

To test it, the next step is a few savestates taken during the tally (start, middle,
the moment it stops) in an event where the camera shows every wreck and in one where
it stops early. The camera vector can then be traced the same way and compared with
both lists.

Update (December 2026): `DATA/AFTER.KFS` holds one camera path per level that passes over
the level's place (below). When two levels were moved to other tracks with their
`AFTER.KFS` paths, the score camera after the crash showed the wrecks at the new places.
The game's code builds the score camera from that path's points (below; read in Ghidra,
the camera was not traced). It runs only over the stretch of the path near the crashed
cars, to 16 units past the last, which fits the early stop described above.

## Camera paths: INTRO.KFS and AFTER.KFS

Two files in `DATA` hold scripted camera paths, in the same layout:

- `INTRO.KFS`: one path per event, found by the event key, with 5 to 14 keyframes. A
  level moved with its path showed its loading intro over the new place.
- `AFTER.KFS`: 100 paths found by the level number (1–100) written as a 12-digit
  identifier (`000000000001`, …), with 6 to 29 keyframes. Each passes within 63 units
  (median 24) of its level's pickups. This is probably the score camera's route (see
  above).

A file starts with its path count, then 16-byte entries (8-byte key, size, offset); a
path's data is at `0x800 + offset`. A path is `(1, frames, frames × 0x20, x)` followed by
0x20-byte keyframes; `x` is 0, or 20.0 for levels 23, 41 and 46 in `AFTER.KFS`. The last
path of each file (level 100's) declares a whole 0x800-byte sector, but the file ends
right after its keyframes.

The game's code (SLUS_210.50, read in Ghidra) reads a keyframe as:

| Offset | Field |
| --- | --- |
| `+0x00` | time: the camera reaches the keyframe at this time. In `INTRO.KFS` it is 0 at the first keyframe and 9 to 18 at the last, like seconds (Corner Chaos: 0, 4, 5, 7, 8, 9, 10, 12); in `AFTER.KFS` it often repeats over runs of keyframes |
| `+0x04` | camera point (x, y, z) |
| `+0x10` | camera rotation, a quaternion packed in one word (below) |
| `+0x14` | flags: bit 31 marks a keyframe; bits 0–3 what it is placed in (0 the world, 1 and 2 an object); bits 4–7 how the camera goes on (0 holds, then cuts to the next keyframe; 1 and 2 move to it over the time between them); bits 8–9 and 10–11 signal the game (`INTRO.KFS` sets 2 in bits 10–11 of each last keyframe) |
| `+0x18` | object (byte; 0 in every keyframe) |
| `+0x19` | field of view (byte; degrees = byte × 120 / 255, most often 190 = 89°) |

Every keyframe of both files is placed in the world, so none is tied to a car. The
rotation word (`FUN_00446a90`): bits 14–31 are a point n of an octant of the sphere, ring
k = ⌊√n⌋ with θ = 90° × k / 511 and φ = 90° × (n − k²) / 2k; bits 0–9 are |w| × 1023;
with r = √(1 − w²), x = r sin φ and y = r cos θ, and z is what the unit length leaves;
bits 10–13 negate x, y, z and w. The game builds the camera matrix (rows right, up, at,
position) from it, and the camera looks along *at*. On the game's data, the *at* axis of
the intro keyframes points at the player's start or at the pickups (median 17° off the
nearer of the two); the other axes do not.

The intro camera plays these keyframes. The score camera (`FUN_00446300`) uses only the
points of its `AFTER.KFS` path: it runs along them as a curve and looks at the point 40
units further on, 4 units lower. The stretch it runs goes from 40 units before to 16 after
the part of the curve nearest a list of cars, read as the cars of the crash
(`FUN_00353780`). The time, rotation and field of view of its keyframes are not read.

`scripts/resources/camera_paths.py` reads, moves and makes these paths.

## Road cameras for a moved level

**Move the whole level** in the editor (to a junction or a road spot, of the level's track
or of another track) lays both paths of the level along the car's
road at the new place (`follow_rail`), from the camera rail that comes with the move
(`resources/relocate.camera_rail`). This is the automatic way; the author can
[choose another one](#choosing-how-the-cameras-go).

- **The rail** is the car's road from 40 units behind its start to 150 units past the
  junction, a point every 5 units. Where the car's road ends less than 60 units past the
  junction, the rail goes on along the road out of the junction that turns least (32 of
  327 sampled moves). It also records where another road passes at least 4 units over it
  (a bridge or an upper level).
- **The intro** keeps its number of keyframes and their times. It flies along the rail
  from 20 units behind the car to 25 units before the junction at an even speed (at most
  45 units a second: from a far start it begins nearer the junction), rising from 5 to 8
  units over the road. Each keyframe looks 40 units ahead along the road, the last ones at
  the junction, without roll. Every keyframe but the last blends into the next (flags
  `0x80000020`, the game's most common), the last keeps its flags, which end the intro, and
  all take the field of view the level's intro used most.
- **The score camera's** keyframes are spread along the rail from 160 units before the
  junction to 100 units past it, 7 units over the road; the game chooses the stretch near
  the wrecks itself. Time, flags and field of view stay.
- **Under a bridge** both fly lower: 2.5 units under the bridge's road, and at least 1.5
  over their own.

On the 327 sampled moves, every keyframe is over its road, 4.2 to 8.1 units above it
(intro) and 4.9 to 7.1 (score camera). None is inside a bridge deck or under a road with
no road below it; for the moved paths, 17 moves (intro) and 48 (score camera) had such a
point. The camera's up axis stays up and it looks between 17° down and 11° up (the
game's intros: 18° down to 6° up for 90 % of the keyframes). In the user's Cliff Hanger
moved from J0 to J3 of EU_C3_V1, none of the moved keyframes (0 of 6 intro, 0 of 16 score)
was within 10 units of a road; all the road-camera keyframes are over it. Not checked:
buildings, trees and tunnel ceilings over the road, since the track's roads are all the
editor knows of the scenery. The user played the Cliff Hanger test ISO and both cameras
worked.

Before road cameras, the editor moved both paths with the level as one block: each point moved
and each rotation turned with it (the packing keeps the turn within about 2°). The
first version (PR #20) moved only the points, so after a move that turns the level the
intro camera looked off by the move's angle (31° in the Corner Chaos test). A moved path
keeps the shape it had at the old place, and the game's paths are made for their place.
At their own place, 96 % of the intro points and 97 % of the score points are over a road
or within 10 units of one, and low: a median of 3.7 and 6 units above the road. After the
moves the Move button would make (327 sampled), only 38 % and 43 % are, so a moved path
often runs through buildings, walls or trees (Marina Mayhem's intro goes through palm
leaves), empty space or the ground. In the user's play tests both cameras followed the
level but looked wrong at the new place: in Corner Chaos moved from J6 to J4 of EU_C1_V1,
12 of the score camera's 20 points are away from the roads there, and at other new places
the cameras showed empty space or the ground from below. Levels moved with the editor
before December 2026 kept both cameras at the old place.

## The level's own paths at a new place

The author can also keep the level's own paths. Moved as one block (above), the intro of Marina
Mayhem (level 3 at AS_C1_V2 J9) went through a building and the ground in the user's play test
of 18/12/2026. `move_camera` now fits both paths to the car's road there, from 400 units before
its start to 400 past the crash place:

- a keyframe keeps its distance along the road, how far beside it and how high over it it is,
  and where it looks, seen from the road;
- when the street there has its other lanes on the car's other side, the whole path changes
  sides, as in a mirror;
- what would still fly more than 3.5 units past the street's outermost lanes is drawn in to
  that line, unless the path was as far past them at the old place. Nothing is under the road,
  and under a bridge both cameras fly lower, as the road cameras do.

In 21 of the 100 levels the car leaves its road before the crash (it turns or jumps onto
another), so there is no such road to follow: their paths still move as one block, and the
editor warns about it.

158 moves of the other 79 levels, with "by a road" for a point within 20 units of a road and
0.3 to 22 units over it:

| Camera | Paths | Points by a road | Under the ground | Paths by a road all the way |
| --- | --- | --- | --- | --- |
| Intro | the game's, at their own place | 99.4 % | 0 % | 97 % |
| | moved as one block | 43.1 % | 16.6 % | 8 % |
| | fitted | 94.9 % | 0.2 % | 83 % |
| Score | the game's, at their own place | 98.2 % | 0.2 % | 86 % |
| | moved as one block | 48.5 % | 15.0 % | 6 % |
| | fitted | 82.1 % | 2.0 % | 26 % |

The score camera's paths are long, and the game shows only the stretch near the wrecks. In
PCSX2, Marina Mayhem's fitted intro shows the car, the avenue and the traffic at that junction,
and goes through nothing, written into memory and then from an ISO the editor built (the path
of the play test went through grass, scaffolding and the ground). The user then played that ISO,
and the cameras worked (20/12/2026). A fitted path can still pass through a building: the editor
knows only the roads.

## Choosing how the cameras go

The **Cameras** page of the Start and pickups tab offers three ways, and the window that
**Move level** opens asks for one of them:

- **Along the car's road**: the road cameras above, the automatic way of a moved level.
- **The level's own paths**: the only automatic way of a level that did not move. In a moved
  level both paths are [fitted to the road there](#the-levels-own-paths-at-a-new-place).
- **Drawn on the map**: the author clicks the points where the intro, the score camera or
  both fly (`draw_path`). A camera without a drawn path goes the automatic way.

A drawn path keeps the number of keyframes of the level's own path (5 to 14 in the intro, 6
to 29 in the score camera), so it takes from 2 points up to that number. Every drawn point
is a keyframe, and the others go where the line between two points is longest. A new point
is 8 units over the road in the intro and 7 in the score camera, or as high as the point
before it, and the author can change it.

- **The intro** flies at an even speed from the time of the first keyframe to that of the
  last, so it takes as long as the original (9.1 to 18.2 seconds in the 100 levels). At
  each point it looks ahead along the path (40 units further on, 4 lower), at the middle of
  the crash area or at the player's car; between two points the look turns the shorter way
  round. The flags and the field of view are the road intro's.
- **The score camera** only takes the points, since the game reads nothing else of its path:
  it looks ahead by itself and runs only the stretch near the wrecks. A path that does not
  pass through the crash area is mostly not shown.

The user played two drawn paths (Shut Up and Jump at AS_M1_V2 J4, 18/12/2026). The game flew
them as drawn, but the intro began at a point 91 units from the nearest road and 43 over it,
and from there it showed the edge of the map before it reached the car. The game's map is made
to be seen from its roads: in 95 % of the levels the own intro stays within 38 units of a road,
and none is more than 21.4 over it. The page now names the points of a drawn path that are
more than 40 units from a road or 22 over it. The same flight drawn over the road showed the
whole street in PCSX2. The editor knows only the roads of a track, so it cannot tell whether a
path goes through a building.
