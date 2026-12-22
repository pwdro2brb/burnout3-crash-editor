# Current-event editor: implementation status and model identification

This page records what the live-session editor implements, what was observed in
real runs, and where its limits are. The how-to is in the
[first-use guide](editor-quickstart.md).

## Slots and mixed batches

The **Project** tab can archive a chosen slot with verified copies, batches can
use an independent sequence of models and alternating visual parameters, and
references standing still (zero progress) are admitted. There is no filter on
the player's direction; the path, native orientation and physics admitted by
the profile are still required. The reason for a blocked action shows in the
details.

Archiving verifies the copies and the identity of the files before freeing the
slot's names; other saves are kept. The manager needs a pause and no pending
creation, re-checks the pause during the operation, and stops if something
changes outside; copies and remaining files are kept. It is not atomic with
external emulator actions.

Mixed batches validate each model, type, trailer and variant and reserve
objects for the whole sequence before the first group. Recipes record the items
one by one and regroup them on replay. Recovering temporary code still needs a
matching journal and canonical payload.

Static analysis and preserved captures show the primary visual argument at
object byte `+0xC9`, with natural indices 0–7. The link to the colour palette is
not closed: these values are not presented as eight proven colours per model.
Trailers have a separate visual argument, preserved by the editor. Details in
[slots-and-mixed-traffic.md](slots-and-mixed-traffic.md).

## Test history

| Revision | Automated tests | Notes |
| --- | --- | --- |
| 13/11/2026 (trucks, guards) | 157 distributable + 40 private | first truck pairs |
| 14/11/2026 (paths, speed) | 241 + 45 private | offline path/speed checks on preserved memory |
| 15/11/2026 (finalization, group speed) | 271 + 47 private | the user later confirmed **"Everything is working!"** |
| 15/11/2026 (event projects v1) | 331 + 49 private | offline only; in-game restore pending |
| 15/11/2026 (slots, mixed batches) | 380 + 50 private | three real-link subcases skipped by Windows permissions |
| 19/11/2026 (native editing, Grand Slam ISO) | 424 distributable | the user confirmed the edited ISO worked |
| 26/11/2026 (traffic waves, English) | 444 distributable | waves module, CLI and tab; full English UI |
| 27/11/2026 (waves button, warnings) | 448 distributable | Traffic waves… button, 50/64 vehicle warnings, physics range on the map |
| 28/11/2026 (far references, sets, models, new look) | 492 distributable | far/oncoming references, "add behind each selected", model replacement, redesigned windows |
| 28/11/2026 (lane speeds, added models, map) | 495 distributable | user confirmed the waves ISO; lane speeds, adding models, readable lanes and pick on map, zoomable map, add-several preview, ISO progress window |
| 28/11/2026 (one ISO for several events, 3D map, levels) | 505 distributable | user confirmed lane speed and added model in game; several events per ISO, 3D lane map, level numbers and shared starts |
| 29/11/2026 (model slots, traffic space, player start) | 524 distributable (3 skipped) | level 91 diagnosed: a 13th model (header models now counted); traffic space meter; START arrow on the map; two-bus ISO for all 100 levels and a start-grid test ISO built |
| 05/12/2026 (start, pickups and ramps) | 545 distributable (3 skipped) | user confirmed the two-bus ISO (level 91 fixed) and the moved start; pickups and ramps decoded; Start and pickups tab |
| 05/12/2026 (levels at new places) | 556 distributable (3 skipped) | user confirmed pickups and ramps; Move the whole level to another junction; wave duplicate, copy and paste; resizable panes; warning for 7-digit goals |
| 05/12/2026 (map at new places) | 561 distributable (3 skipped) | user saw an empty map at the new places and the gold text running into silver; the moved start now carries its streaming section (STREAMED.DAT) and the back slots move with it; goals above 999,999 are refused |
| 05/12/2026 (barrier at new places) | 565 distributable (3 skipped) | user confirmed the map loads at the new places and found the red barrier before the junction; moved levels now drive in towards higher section numbers through consecutive sections, as in the originals; the Start tab names the road in |
| 05/12/2026 (new places played) | 565 distributable (3 skipped) | user played the fourth test ISO and everything worked; the red barrier also shows in races, so it is not part of Crash mode |
| 07/12/2026 (Crash on race-only tracks) | 576 distributable (3 skipped) | research module, not in the editor yet: a level takes a race-only track's online race stage; Trailer Trash (US_P1_V1) and Marina Mayhem (US_M1_V1) played to the results in PCSX2 and an offline race on the edited track still ran |
| 09/12/2026 (cameras follow a moved level) | 580 distributable (3 skipped) | the user's Corner Chaos ISO (moved J6 → J4) left the intro and score cameras at the old place; **Move the whole level to** now moves both camera paths (INTRO.KFS, AFTER.KFS) and the export writes them; the move stays in the event's draft, so Undo all also works after switching events; level 100's camera paths are read too; the user played the camera test ISO: both cameras followed the level, but depending on the level the copied path looks wrong at the new place, since it repeats the original movement |
| 10/12/2026 (cameras turn with a moved level) | 583 distributable (3 skipped) | the game's code reads a camera keyframe as time, point, packed rotation, flags and field of view ([event-cameras.md](event-cameras.md)); a moved level now turns each intro and score keyframe's rotation too (before, after a move that turns the level the intro camera looked off by the move's angle: 31° in the Corner Chaos test); the score camera uses only its path's points and looks along the path; the game's paths stay over the roads of their place (96–97 % of the points within 10 units of a road), but after a move only 38–43 % do, which is why a moved camera can look wrong; not played yet |
| 11/12/2026 (road cameras for a moved level) | 593 distributable (3 skipped) | the user found that after a move to a new place the cameras showed empty space or the ground from below; **Move the whole level to** now lays both camera paths along the car's road at the new place instead of moving the old ones: the intro flies from behind the car to the junction, 5 to 8 units over the road, looking ahead, and the score camera runs along the road through the junction, 7 units over it, lower under bridges ([event-cameras.md](event-cameras.md#road-cameras-for-a-moved-level)); on 327 sampled moves every keyframe is over its road and none inside a bridge or under the ground (the moved paths: 38–43 % near a road); in the user's Cliff Hanger edit (J0 → J3) none of the moved keyframes was near a road, all road-camera keyframes are over it; the user played the road camera test and both cameras worked; a moved level with a tram keeps its tram, which runs at the new place without rails |
| 11/12/2026 (road spots, recreated lanes, other tracks) | 607 distributable (3 skipped) | the user asked for any road point as the crash place (highways have few junctions), for traffic lanes that do not fit to be recreated, and for "move to another track": **Move the whole level** now goes to a junction or to a road spot (**Road spot**, then click the road), and lanes with no road playing their part are recreated on another road instead of being left out (vehicles kept on 776 sampled moves: 43 → 57 % at junctions, 33 → 53 % at road spots, 32 → 53 % at Continental Run spots); no vehicle of a wave released at 0 s stands within 12 units of the car's start any more (the 100 levels have none; moves had put 53 there); when the event block is full each wave keeps its list of lane speeds in place, so 12 levels that could not move to most places now can (7 of 51 sampled moves still do not fit); experimental and NOT VALIDATED (A-0001): the **track** list offers the 15 tracks without Crash events, where the level takes the online single-race stage and leaves its own track, and the ISO name says so; test ISO with Heavy Hitter (level 76) at a road spot of AS_C1_V1 and T-boned (level 65) on a highway spot of Continental Run Eastbound built through the editor and checked file by file; not played yet |
| 12/12/2026 (walls, other tracks in Single Event) | 622 distributable (3 skipped) | the user found level 76 unplayable at its road spot (an invisible wall) and level 65 loading its own track from Single Event after the move to Continental Run; the walls are the edges of the track's corridors that are not of the closed kind (resource 3 decoded, ASSUMPTION A-0003), and **Move the whole level** now uses only roads where the start and the drive stay inside the open roads with 45 units ahead before a wall (140 of 448 sampled junction moves refused, 15 take another road); in the emulator level 76's new start reached the traffic driven straight (2 vehicles) where the old one hit the wall (0); Single Event and the other Crash menus make a level's track out of its key, so a move to another track now also patches the executable's track lookup (ASSUMPTION A-0002), keeping PCSX2's CRC; checked in the emulator, first in memory and then with the editor's own test ISO (level 65 loaded Continental Run and played: $32,253, 8 vehicles; level 76 from its new start: 2 vehicles); the user's play test of that ISO worked; the multiplayer Crash setup and the World Tour not run |
| 13/12/2026 (the tram in any level) | 660 distributable (3 skipped) | the user asked to edit the train, the only vehicle the editor left out; the game loads the special vehicles (`PVEH/TSPC`) from the event header and the waves give them their type ([trams-and-trains.md](trams-and-trains.md)); in the user's play test the trains ran on their rails outside the playable area (on a road one was a ghost, the other a rigid block that scored nothing) while the tram added to Grand Slam drove and crashed like traffic; the editor now loads the tram in any event with a free model slot (56 besides the 13 that already load it) and lets any wave vehicle be a tram, and its export of the played Grand Slam edit is the same file, byte for byte |
| 17/12/2026 (a level on any track, PINE note) | 673 distributable (3 skipped) | the user asked for a visible PINE notice (only live editing needs it; the disc editing works with any PCSX2) and for **Move the whole level** to reach the tracks that have Crash levels as well; the start window now says how to turn PINE on until Connect works (PCSX2 1.7.2521: `EnablePINE=enabled` in `inis/PCSX2_vm.ini`; newer PCSX2: Tools → Show Advanced Settings, then Settings → Advanced → PINE Settings, read from PCSX2's source and not tried), and the **track** list offers 33 tracks, the 15 without Crash events first, then the 18 with levels of their own, where the level takes the online race stage next to them (that stage loads the same track resources as their own levels); a moved level takes its header models, so the 23 levels that load a tram or a train can move too; EU_C1_V2 stays refused with EU_M1_V1 and US_P2_V1; mega test ISO built through the editor's own export: levels 1-15 each on one of the 15 tracks without levels (373 of their 431 vehicles kept; 9 levels keep all, the others 52-91 %), levels 16, 17 and 20 on tracks with levels (US_C1_V1 next to its own level 22, edited in the same export; EU_C4_V1; EU_C1_V1 at a junction six of its levels use), one vehicle changed and one added in each, the ISO checked file by file against the original; levels 18 and 19 keep almost none of their traffic on any other track (their lanes pass through another junction than the crash one, and such lanes need a road at the same spot of the new place); in the user's play test level 4 on Tropical Drive Eastbound starts facing the game's red barrier (level 6 on Tropical Drive Westbound does not), level 14 on Mountain Parkway Westbound loses the ground's collision after a short drive and level 15's vehicles on Continental Run Westbound do not move: all three on tracks without levels, which the editor offered before this change, and being looked into |
| 17/12/2026 (fixes from the mega test's play test) | 681 distributable (3 skipped) | level 4's barrier: the race takes a street of Tropical Drive both ways, through two corridors with the same corners, and the game takes the car's way from the stretch its single-precision search finds (`FUN_00148a80`, rounding toward zero; the corridor listed first keeps a tie), which runs the car's way in all 100 levels; that arithmetic gives the pass the play tests showed at all three starts played on that street (levels 4 and 6, and Crash Fu in the merged ISO), and **Move the whole level** now only uses roads where the route runs the car's way, so level 4 comes in on P23; level 14 started 2 sections from the end of a track that does not loop, where the game's streaming windows take in the far start of the track (inferred, not validated): moves on the eight P tracks now keep 8 sections from the end (ASSUMPTION A-0004); level 15: a standing queue had been recreated on the road of later moving traffic, and lanes took the speed of their road's first source instead of their own (levels 11 and 16 also had standing queues driving off): each lane now keeps its own speed, and a standing lane and a moving one never share a road; the editor's redone moves of the mega levels give every lane its own speed (level 14's old place is now refused); not played yet |
| 18/12/2026 (big goals, clearing a level, drawn cameras, clicks on the map) | 725 distributable (3 skipped) | the user asked for an experimental mode with goals above $999,999 behind a very large warning, for a choice to remove or keep a level's vehicles and pickups when it moves, for choosing how the cameras pass through the new place or leaving it to the editor, for selecting a vehicle or a road on the small map, and for the place in the game's code that makes it crash at 64 crashed vehicles; goals now go up to $9,999,999 when the mode is on, with a patch that gives the briefing's texts 12 characters instead of 10 (ASSUMPTION A-0005, [native events](native-crash-events.md#goals-above-999999)); **Move level** asks what to remove and how the cameras go, and **Remove all vehicles, pickups…** empties a level where it is (tried on the waves of the 100 levels: the other levels of each track keep theirs); the **Cameras** page takes the automatic path, the level's own or one drawn on the map ([event cameras](event-cameras.md#choosing-how-the-cameras-go)); a click on the Traffic waves map selects a vehicle, a lane or a free road, where **+ Add lane** then puts the first car, and one on the Start and pickups map chooses a junction; the game keeps 64 records for crashed vehicles and does not check that one is free, so the 65th overwrites the number of player cars ([the table of 64 crashed vehicles](high-density-experiments.md#the-table-of-64-crashed-vehicles); read in the code and run on that function alone, not seen in the running game); test ISO with levels 1, 2, 3, 4, 6, 11, 14, 15 and 16, for the fixes above and the new options, built through the editor's own export and checked file by file, its level patch included; not played yet |
| 19/12/2026 (more than 64 crashed vehicles, moves by a level's own place) | 787 distributable (3 skipped) | the user played the test ISO of 18/12/2026: the big goals, the level built from zero, the red barrier behind the car, the lane speeds and levels 14 and 15 worked; level 6 had its cars very far from the player and a drawn camera that began outside the map, and level 3's own cameras went through a building and the ground. **Move the whole level** now takes the place a level is built around instead of the junction nearest its pickups, so its parts stay together and no level loses all its traffic any more ([event structure](event-structure.md#the-place-a-level-is-built-around)); the level's own camera paths are fitted to the new road, and the **Cameras** page names the drawn points from which the map's edge may show ([event cameras](event-cameras.md#the-levels-own-paths-at-a-new-place)); **Experimental: let more than 64 vehicles crash** patches the executable (ASSUMPTION A-0006, [the patch](high-density-experiments.md#the-patch-for-more-than-64-crashed-vehicles)): the same crowded level failed in three runs out of three without it and reached the results in three out of three with it; **Remove wave** refused every level with more than one wave, also in v1.2.0, and works again; new test ISO with levels 2, 3, 6, 11, 15, 18 and 19, built through the editor's own export, checked file by file with its level patch, and driven in a hidden PCSX2: level 2 with 97 vehicles in Single Event, after Retry, in the World Tour (gold medal above $2,000,000), in Team Crush and in Double Impact, the other six to their crash; a moved level loads in the World Tour and in Team Crush, where its second car can start in a bad place ([known problem](event-structure.md#the-second-players-start-in-a-moved-level)); not played by the user yet |
| 20/12/2026 (the second player's start, one-player tracks) | 802 distributable (3 skipped) | the user played the test ISO of 19/12/2026 and reported that all of it worked, so the patch for more than 64 crashed vehicles is confirmed in PCSX2 (ASSUMPTION A-0006) and loses its NOT VALIDATED label; it stays experimental and was not tried on a console. In Team Crush and Double Impact a moved level now gives the second player's car a place of its own, by the rules the 100 original levels keep ([event structure](event-structure.md#the-second-players-start-in-a-moved-level)): of 399 sampled moves, 96 put it outside the roads the game leaves open, and none now; a move no longer leaves a vehicle standing less than 27 units ahead of either car; the **Start and pickups** tab shows, places and turns the second car and warns about a bad place; the M and P tracks are too big for the game's split screen, so the editor marks them **one player only** ([split screen](event-structure.md#split-screen-has-less-room-for-a-track)); new test ISO with ten moved levels, built through the editor's own export, checked file by file with its level patch and driven in a hidden PCSX2: the eight levels on C tracks with two cars in Team Crush, two of them also in Double Impact, both cars starting where the editor placed them and driving into the crash; levels 7 and 34, on the long tracks, with one player in Single Event (with two they stop on the loading screen, as expected); not played by the user yet |
| 21/12/2026 (what the first players asked for) | 865 distributable (3 skipped) | after the release on Reddit, players asked for ramps and pickups anywhere on the road and at any height, for more time before the count, and said that the maps were mirrored; the user asked to choose the car a level gives on the World Tour, or to open the garage there. The maps now show the road as the driver sees it ([which way X goes](event-structure.md#pickups-and-ramps)); **Start and pickups** puts pickups and ramps anywhere, at any height, and turns the ramps; **Goals, car and time** gives a level [its World Tour car](native-crash-events.md#the-world-tours-car) (ASSUMPTION A-0008) and [its own time](native-crash-events.md#a-levels-own-time) (ASSUMPTION A-0007); a moved level keeps its pickups' heights and its ramps' place beside the lane, angle and height; new test ISO with levels 1 to 5, built through the editor's own export, checked file by file with its level patch (which v1.4.0 applies too) and driven in a hidden PCSX2: on the World Tour level 1 opened the whole garage, and its car took the ramp in the middle of the road, the multiplier in the air after it and the pickup beside the road; level 2 gave the City Bus and ended 60.0 seconds after the crash (62.0 in Team Crush); level 3 asked for one of the super cars and ended after its 12 seconds with nobody driving; level 4, moved on its track, kept its ramps and the game's times; level 5, moved to Lakeside Getaway, gave the Fire Truck and ended 40.0 seconds after the crash; the user played it and all of it worked; a profile with no super car could not start level 3, so the editor now warns of a level for one series only (a new profile has three compact cars and no other), and the level patches say it too |

"Private" tests use local captures of game memory and are not distributed.

### 15/11/2026: finalization and group speed

The user reported that creating several cars worked, but the editor kept
waiting for physics/PCSX2 and blocked new edits. The flow had an unbounded wait
for actors whose physics did not yet allow confirming the alignment. The
revision limits that step to five seconds after the first paused check with all
records finished, a recognized payload, the original hook and the completion
token of the matching generation. On timeout it cleans only the admitted
temporary code, keeps the native vehicles, cancels the queue and leaves the
batch out of the recipe. Identity and completion are checked again before the
cleanup. **Finish pending request** ends that wait at once; incomplete
execution or unknown code stays blocked.

**Ctrl/Shift** selects several records and **Select speed-eligible** gathers the
enabled ones. One action applies the same nominal target to the whole selection
after validating every record; a blocked target stops the action instead of
being skipped. Only each node's desired control is changed; progress and physics
stay computed by the game. Select the cab rather than the trailer.

An actor seen after the initial reference can be edited if it passes the
profile, even without a confirmed creation in the recipe. A recipe that depends
on it cannot be saved as JSON; a `.p2s` keeps the session, or a new connection
can adopt the current scene as the reference.

### Event projects, first version

The **Project** tab organizes the name, the original base and the versions of
the edited scene. **Test scene** saves before resuming; **Back to start**
restores the last saved scene. Opening a project or restoring the base starts a
new editing session without rebuilding the old JSON recipe.

Automatic loading needs restore evidence, besides the PINE ACK, and a valid
profile read before enabling writes. It uses a free slot without replacing
saves. There is a manual alternative with a `.p2s` saved/loaded from the menu,
followed by a check of memory regions. That check compares the selected traffic
data, paths, player and temporary code; it is not a full comparison of the PS2
state. An ambiguous failure blocks edits without repeating the request. States
stay local and the manifest ties hashes to internal files. See
[custom-event-projects.md](custom-event-projects.md).

## What the catalogue identifies

The car used in the first creation was **COMPCAR14**, labelled **Car** by the
game's label table. The identifier names the game resource; it does not
establish a real manufacturer or model.

The 64-bit IDs encode names of up to 12 characters in **base 40**, alphabet
` -/0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_`, padded with spaces on the right.
Encoding and decoding the names reproduced exactly the 40 values of the USA
executable's traffic table, so categories do not depend on guessing.

The local check compared three sources: the 40 IDs in the ELF table, the
parallel label-index table resolved through `GLOBALUS.BIN`, and the existence
of the matching resources. All 40 IDs, indices and resource paths agreed and all
40 names survived the codec round trip.

| Model | Game category | Label index | Association seen in the examined state |
| --- | --- | --- | --- |
| `COMPCAR14` | Car | 1897 | independent objects of type 1, including the created one |
| `HEVYCAR33` | Van | 1925 | independent object of type 2 |
| `HEVYCAR35` | Van | 1927 | independent object of type 2 |
| `HEVYCAR17/18` | Van | 1909/1910 | consistent native type-3 association |
| `HEVYCAR19/21` | Bus | 1911/1913 | consistent native type-5 association |
| `HEVYCAR20` | Bus | 1912 | loaded, no active independent instance; creation blocked |

To reproduce the static association: the 40-ID table starts at `0x004cdc00` and
the index table at `0x004cdd40`. `COMPCAR14` is ordinal 3 (from zero) and its ID
is `0x5b55839b95f21600`. The metadata are in `scripts/editor/catalog.py`; dumps
and local reports are not part of the repository.

Knowing the category does not prove that creating the model works. The first
profile only offered loaded models with an observed association to independent
types 1 or 2. Later versions also admit type-4 cabs with type-11 trailers, only in
native, loaded combinations (an eligible trailer shows as **Available with
truck**, never on its own), and independent types 3 and 5 when the capture holds
a consistent native association (`HEVYCAR17/18` vans, `HEVYCAR19/21` buses).
`HEVYCAR20` that is only loaded stays ineligible; eligibility is never inferred
from the category name. Special types 6 to 10 stay blocked; a real bus-creation
test is pending. Types 1/2/3/5 need two initialized, non-degenerate physics
points, an admitted path and coherence with render and collider.

## Real integration observed

In the isolated PCSX2 copy the interface connected, read the vehicles and
applied the lateral control to object 9. The catalogue and the top view were
checked in the real window, including the player reference.

A controller test created the van **HEVYCAR33** (object 13 / node 11) behind car
12 of that reference. The final check confirmed type 2, model, path 21,
initialized physics points and 85% lateral. The original hook and the 4,096
temporary bytes were left clean. The game also created natural traffic during
the interval, so the whole pool change is not attributed to the editor.

In the first interface test the object returned by the creation was no longer
in the active list at finalization; the editor refused to align or clean a
request it could not confirm any more. Pause soon after the creation notice;
letting the simulation run can invalidate the reference before the finish.

In another interface round at the start of Grand Slam, the user confirmed the
van's presence and collision. The local log shows `HEVYCAR33` prepared behind
object 9 at 10 units, then the request cancelled after a state reload restored
the original hook. Reported presence/collision and a logged finish are different
pieces of evidence.

### Finishing after the manual test

The user again confirmed that the vehicle was added and worked, while the
interface still asked to resume or pause. The window showed **Car created** with
**Game running**: the request had returned from the allocator and was waiting
for the core pause. When the right copy was paused, validation no longer
recognized the original instance. The controller now ends that case with a
warning: after validating the pause, the identity and every immutable byte of
its own request, it restores only the hook and the temporary area, cancels the
queue, and neither aligns vehicles nor records the creation in the recipe.

A local recovery validated the last `HEVYCAR35` request against its recorded
nonce and the canonical bytes of the routine and removed only the temporary
code; hashes of the whole object/node/matrix region were identical before and
after.

## Available implementation

- External Tkinter interface, opened by `Open Editor.cmd`.
- Local PINE connection validated for PCSX2 1.7.2521 and Burnout 3 USA
  `SLUS-21050` / CRC `BEBF8793`.
- Identification of the vehicles present and of the loaded models.
- The connection is kept with an invalid profile once the game identity is
  confirmed, keeping **Finish pending request** available and editing blocked.
- Top view of X/Z positions and of the researched traffic-path geometry (edges,
  centre, direction arrows, highlighted lane). **Show lanes**, **Path**,
  **Fit**, wheel and right-drag navigate. Candidates with no associated vehicle
  are marked `P?`.
- Nominal km/h target and follow values; only the target is edited, on one
  vehicle or a selection. Zero can be applied and changed later; cab and
  trailer never get separate speed writes.
- Scrollable right panel for short windows.
- Lateral repositioning of independent vehicles with initialized physics, and a
  candidate edit of the cab/trailer set protected by the native link.
- Normal mode: batches of 1 to 8 using the game's own routine in one resume/pause
  cycle; distance 8–50 units for independents and 30–50 for trucks, composite
  references and type-5 buses.
- Explicit experimental mode with a persistent warning, positive distances
  without the 50 ceiling and larger requests limited by real resources, queued in
  groups of up to eight; **Cancel queue** drops only what was not prepared yet.
- Counts of active and initialized objects, free objects/nodes and queue.
- **Pause PCSX2** and **Resume** buttons when the Windows installation behind the
  PINE connection and its compatible menu are identified.
- JSON recipes to reapply the actions on exactly the same initial state.
- **Save state…** export to `.p2s` (confirmed by the user; restoring the exported
  file is still untested).

With all ten Burnout 3 slots taken, the PINE export is refused to protect the
existing files. **System → Save state → File…** to a new destination produced a
control copy validated as a ZIP with 32 MiB of EE memory. The INI reader accepts
NUL padding only at the end of the examined UTF-8 INI without BOM.

The emulator must be paused to list and edit. Controller actions go through a
single interface worker, and a pending creation blocks new edits. Ambiguous write
failures are never repeated automatically. Pause checks and read-backs do not make
an operation a transaction: resuming the emulator during a write can interrupt it.

## Batches and cab/trailer sets

The user explicitly confirmed that the car batch and the truck with a trailer
appeared and worked. The local log includes `batch_finished` for eight `COMPCAR14`
and for a `HEVYCAR22` + `HEVYCAR27` pair, and three later `batch_not_finalized`
records after an instance or identity change; those were not aligned as if the old
reference were still valid.

The composite move is a candidate implementation: it prepares eleven protected
values to move cab/trailer without breaking the link. Creating the set does not
prove movement and collision after that move. A fourth tanker and its explosion
effects remain unvalidated. See [batches-trucks-and-pause.md](batches-trucks-and-pause.md).

A later revision restores the hook in the last stub and publishes completion only
to a fixed twelve-byte landing that the cleanup preserves, protecting the EE resume
if the pause happens while it is still leaving that code. After reopening the
editor with that builder the user confirmed **"Batch and export worked"**.

Later log reads show eight `HEVYCAR33` vans finished on path 53 and two
`HEVYCAR22` + `HEVYCAR27` pairs on each of paths 34 and 53. A later read refused
the profile because the traffic structures failed the check, leaving a pending
request; that refusal does not establish a freeze or a general failure.

## Explicit recovery of restored requests

An old pending request was traced to reloading a state saved before the cleanup:
the temporary routine came back with that state. **Finish pending request**
recognizes only canonical v1/v2 landing-based payloads with a matching local log
and proof that the batch returned control to the game. A real recovery changed only
the 4 KiB temporary area; the object, node and matrix regions stayed byte-identical.
The v2 format ties the completion to a per-generation token so a publication from
another batch cannot complete the current one.

A type-5 bus batch in v2 format was prepared; its finish was not confirmed, so bus
movement, presence and collision in a run remain unconfirmed.

## Experimental density and creation at a point

The user reported lost physics and a freeze / VIF assert in scenes with more than
fifty added cars and many involved in the same crash. `FQC = 0 on VIF FIFO READ!`
is an emulator FIFO read with a zero count; it is not a car counter and does not
prove a general limit of fifty. See [high-density-experiments.md](high-density-experiments.md).

Experimental mode lifts the editor's own limits; it does not enlarge the game's
fixed structures. Each request accepts at most 253 (the known pool) and must fit
the real object, node and collision reserves; a cab/trailer set uses two objects.
Requests above eight run as successive groups of up to eight.

**Add at point** creates one vehicle or set per action. X/Z come from the target
in the top view or the manual fields; the point is snapped to the best loaded path
with valid references. Normal mode limits the lateral offset to the admitted width
and refuses far requests; experimental mode allows a wider lateral offset, still
without terrain search or Y. It is not exact placement on any surface, loading new
scenery, or teleporting an existing body.

## Paths and nominal speed

The drawn network includes lanes with an observed reference and candidates found
through recognized descriptors and geometry; reads are budgeted and incomplete data
is skipped with a partial-view notice. Edges and centre represent traffic
following, not the visual mesh or the road collision. Arrows always show geometric
progression; a traffic direction is only corroborated when the moving reference
and its orientation pass the checks. The desired-control field and the follow
progress are separate; the km/h conversion is nominal. See
[routes-and-speed.md](routes-and-speed.md).

An offline check on a preserved reference produced a preview of 27 admitted paths
with P21 highlighted, leaving the supplied memory bytes untouched.

## Limits

The live editor uses the models and paths already loaded by the game. Changes stay
in the current session; they do not write ISO resources. **Restart**, changing
event or loading another state can recreate the traffic. A JSON preset stores a
recipe; it does not replace a save state.

Persistent edits are now possible through the disc: model order, goals and the
Crashbreaker count ([native events](native-crash-events.md)) and the traffic
waves themselves ([traffic waves](traffic-waves.md)).

Automated tests cover the protocol, profile, creation routine, interface flow and
simulated window/export control. They do not prove impact behaviour, long-term
stability or every model and level.

Later user tests, the diagnosis of blocked vehicles and the cab/trailer research
are in [traffic-capacity-and-trucks.md](traffic-capacity-and-trucks.md).
