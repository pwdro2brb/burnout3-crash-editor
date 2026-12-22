# Roadmap for the Crash event editor

The **first playable milestone** is to enter Grand Slam from the menu, find the first
red car somewhere else on the same street and be able to crash into it. With the
[traffic waves](traffic-waves.md) decoded, the data that place that car are known and
editable; the user's play test of the waves test ISO confirmed the edits work (28/11/2026). [History and evidence](project-history.md)

## Eight steps

The GitHub issues hold the completion criteria and results as the research advances.

| Step | Deliverable | Status (12/12/2026) | How to recognize the result |
| ---: | --- | --- | --- |
| 1 | Identify the origin of the red car in Grand Slam. | **Found.** Wave 1, lane P21, 4th placed vehicle: `COMPCAR14` at distance 1486.08. | The path, direction and condition that bring the car onto the road are explained. [Issue #1](https://github.com/pwdro2brb/burnout3-crash-editor/issues/1) |
| 2 | Move a vehicle persistently on the ISO. | **Done.** The user played the waves test ISO and confirmed the edited waves work (28/11/2026). | An isolated edit changes where the car appears relative to a street landmark; re-entering from the menu brings it back to the chosen point, it follows the lane and takes part in the crash. [Issue #2](https://github.com/pwdro2brb/burnout3-crash-editor/issues/2) |
| 3 | Edit the position on the event map. | **Done.** The Traffic waves tab shows the roads (in 3D where they overlap), each lane's direction, the placed vehicles and the entries; a lane can be picked on the map and a vehicle's place is a distance along its lane, previewed before the export. Confirmed by the user in their levels (12/12/2026). | The author picks the target, tells lane, direction and overlapping roads apart, chooses the destination and repeats the edit without typing coordinates. [Issue #3](https://github.com/pwdro2brb/burnout3-crash-editor/issues/3) |
| 4 | Add and remove traffic in the native definition. | **Done** (vehicles, lanes and waves, within the free space of the event block); the user confirmed it works in every level they tried. | One variant gains a car and another loses the chosen vehicle; it also works for traffic that enters after the start. [Issue #4](https://github.com/pwdro2brb/burnout3-crash-editor/issues/4) |
| 5 | Tune behaviour and special vehicles. | **Done.** Lane speeds per wave (a lane at speed 10 crawled), oncoming and stopped traffic, buses and cabs with trailers, and models replaced or added from other events (the tuk-tuk); confirmed by the user in their levels (12/12/2026). The train is the only vehicle the editor does not edit. | Speed and spacing on a free road and in a queue; oncoming traffic, stopped vehicles, buses and cab-with-trailer keep their link while turning and crashing. [Issue #5](https://github.com/pwdro2brb/burnout3-crash-editor/issues/5) |
| 6 | Create a Crash at another junction of an existing track. | **Done.** **Move the whole level** puts a level at any junction or road spot of its track, and, as an experiment (NOT VALIDATED), on another track: 33 of the 36, with or without levels of their own ([new levels](#new-levels-next-steps)). Play-tested: levels 2, 4 and 26 at new junctions, level 76 at a road spot, T-boned on Continental Run and an ISO with eight edited levels (12/12/2026). | Inside an existing menu entry, the player starts, reaches the new junction, causes the crash and reaches the results screen; the round can be repeated. [Issue #6](https://github.com/pwdro2brb/burnout3-crash-editor/issues/6) |
| 7 | Reopen and share a native edit project. | **Done.** Every disc edit travels as a [level patch](level-patches.md) (`.b3patch`): Build ISO copy writes one, several go into one ISO when they change different levels, and **Open ISO…** reopens an edited ISO to keep editing it. The eight test ISOs built so far rebuild bit for bit from their patches, and seven of them (the eighth is an older version of the same two levels) merge into one ISO. The user played it on 12/12/2026 and reported that everything works, then built a new ISO on top of it with **Open ISO…**; that ISO's patch, laid after the merged ISO's, gives exactly its files. | Two people with identical extractions apply the same project and get the same files; two events sharing a track keep both edits. [Issue #7](https://github.com/pwdro2brb/burnout3-crash-editor/issues/7) |
| 8 | Investigate an own menu entry and progress. | **Answered by static analysis: not viable.** The executable keeps exactly 100 levels in fixed tables, loops, name arithmetic and the player profile ([level limit](level-limit.md)); any of the 100 can be remade instead. | If extending the catalogue is viable, an extra event appears next to the original 100, opens by name and keeps its medal after restarting the game. [Issue #8](https://github.com/pwdro2brb/burnout3-crash-editor/issues/8) |

## New levels (next steps)

1. **Start, pickups and ramps**: done in the **Start and pickups** tab (move the start
   along a road, place, add, remove or change pickups and ramps, copy another event's
   start grid). The moved start and the pickup and ramp edits worked in play tests. Pickups
   and ramps now go anywhere, at any height, and ramps turn on their spot
   ([event structure](event-structure.md#pickups-and-ramps)), as players of v1.4.0 asked.
   They also asked for parked cars anywhere: a vehicle of the game belongs to a lane, so this
   needs research.
2. **Levels at new places**: done. **Move the whole level** puts a level at any
   junction of its track, or at any spot of a road (**Road spot**: highways have few
   junctions), and recreates on another road the lanes with no counterpart there instead
   of leaving them out ([event structure](event-structure.md#road-spots-and-recreated-lanes)).
   Roads that run into the game's walls (the glowing barriers that close the roads a
   track does not use) are not used for the start or the drive
   ([the game's walls](event-structure.md#the-games-walls), ASSUMPTION A-0003); level 76
   at a road spot, unplayable behind a wall at first, worked in the user's play test with
   the wall-checked start. The first test ISO showed an empty map at the new places,
   because the start kept its old streaming section; with the section written, the
   second loaded the map but the game's red barrier stood before each junction, because
   the cars drove towards lower section numbers. The editor now brings the car in
   towards higher sections through consecutive ones, as in every original level, and
   the play test of `New places test 4 - levels 2, 4 and 26.iso` worked (U-0008 closed).
   After the mega test's play test the car also comes in the way the race route runs at
   its start (Tropical Drive's street that the race takes both ways), keeps away from the
   end of a track that does not loop, and each moved lane keeps its own speed
   ([event structure](event-structure.md#the-race-route-at-the-start)).
   The earlier "map glitch" was only the copied start and pickups (U-0005 closed).
   The level's intro and score cameras (`DATA/INTRO.KFS`, `DATA/AFTER.KFS`) now move with
   it too; before, they stayed at the old place. The author chooses how they go: along the
   car's road, by the level's own paths fitted to that road, or through points drawn on the
   map ([event cameras](event-cameras.md#choosing-how-the-cameras-go)). The move can also
   leave the level's vehicles, pickups and ramps behind, to build the place from zero.
   The user played these choices on 18/12/2026: the level built from zero and the fixes of
   the mega test worked; one level's cars stood far from the player and two cameras went
   where they should not. Since then a level moves by
   [the place it is built around](event-structure.md#the-place-a-level-is-built-around),
   its own camera paths follow the road, and the Cameras page warns about points far from
   the roads: the next test ISO, with six levels moved this way, worked (20/12/2026).
3. **Crash on a track without Crash events** (M and P tracks): works in the emulator as
   a research prototype (`scripts/resources/track_transfer.py`, U-0006 answered). The
   level takes the place of the track's online race stage, with a Crash traffic block
   built from the track's own race traffic, at a junction of the new track; its slot then
   names the new track. Single Event takes a level's track from its key, so the export
   also patches the executable's track lookup, keeping PCSX2's CRC (ASSUMPTION A-0002).
   T-boned on Continental Run (EU_P2_V1) played to the results in PCSX2 and in the user's
   play test; an earlier run without the patch had been misread as working
   ([event structure](event-structure.md#a-crash-level-on-a-race-only-track-research-prototype)).
   The editor offers it as an experiment (NOT VALIDATED, A-0001): the **Track** list of
   **Move level** has the 33 tracks whose online race stage can take a level, with or
   without levels of their own, one moved level per track, trams included. The World Tour,
   Team Crush and Double Impact load a moved level on its new track too, and the second
   player's car gets a place of its own on the road there
   ([event structure](event-structure.md#the-second-players-start-in-a-moved-level)). The M
   and P tracks are for one player only: they are
   [too big for split screen](event-structure.md#split-screen-has-less-room-for-a-track), and
   making them fit would take 2 MB from the streamed sections. Next: the other offline modes
   on such a track (U-0010).
4. **Resource 0 race gates** (`+0x1E0`, `+0x220`): the second pair uses the model
   `finish` and shows on a race's last lap; check whether either pair matters in a Crash.
5. **Results tally camera**: needs savestates taken during the tally.
6. **Model previews**: decode how the parts of a `.BTV` model are placed to draw each
   traffic model.
7. **The World Tour's car and a level's own time**: done, experimental, in **Goals, car and
   time**. A level gives any of the game's 67 cars on the World Tour or lets the player pick
   one, and has its own seconds to hit something and after the crash
   ([native events](native-crash-events.md#the-world-tours-car), ASSUMPTIONS A-0007 and
   A-0008). The user played it (21/12/2026). Next: a console.

## Testing the first persistent move

1. Boot `Grand Slam - waves test.iso` from scratch and enter Grand Slam from the menu
   (a savestate would bring back the old traffic).
2. On the two-way street after the bend (path P21), the red `COMPCAR14` at the back of
   the queue should start 40 units further back; about 3 s in, an extra bus joins that
   queue; the second wave comes at about 4 s instead of 9 s, and three more vehicles join
   its lane between 5 and 7 s.
3. Crash into the moved car and re-enter from the menu to confirm the edit persists.

## Toward a new junction (step 6)

Step 6 is done (see the table and [new levels](#new-levels-next-steps)); this section keeps the
research notes from before it.

To move the crash itself, the following event data still need to be decoded, all in
the same event block or its descriptor:

- **Resource 0 of the event descriptor** (loaded right before the event block). Its
  first transform is the player's start position (confirmed), and its point list at
  `+0x3E0` is the route of the preview fly-by camera (traced in PCSX2). The meaning of
  the point codes and of the entries at `+0x1E0` is open. See [event cameras](event-cameras.md);
- **the `+0x9C` list** of 4-byte points (0 to 24 per event). Every one of the 725
  points of the 100 events decodes as a valid (16-bit node, 16-bit path) position on
  a traffic path of its track, often the same node on neighbouring lanes, and 412 of
  them sit on lanes used by the waves. Grand Slam has (node 193, P20) and (node 322,
  P21). Their purpose (stop lines, crash zone or the results camera) is open;
- **the results camera.** After the crash the camera travels along a fixed route,
  showing each wrecked vehicle's value, and stops after the last wreck on the route
  or at the end of the route. Not observed yet; the next step is savestates taken
  during the tally (start, middle, stop) in an event where it shows every wreck and in
  one where it stops early ([event cameras](event-cameras.md));
- the traffic sources (`+0x3C`) that bind lanes to paths, and the per-wave lane speeds;
- the crash-zone and scoring rules (unknown location).

## Traffic models

- **Done (file side):** replace a model with one that another event uses in the same
  group, and add a model to events that load fewer than 12
  ([model replacement](model-replacement.md)). Play-tested with the tuk-tuk in Grand Slam
  (step 5 in the table).
- **Out of reach for now:** garage (player) cars as traffic, and loading a model that
  the event did not load while the event is running.

## Why only some traffic explodes (open question)

Players see that tanker trailers explode after a hard enough hit or a nearby
explosion, that the small `COMPCAR` cars explode when crushed hard against a bus or
truck, and that other traffic only explodes after falling off the track. What we know
so far:

- The explosion effects are named in the executable (`fxexplosionfire`,
  `fxexplosionflash`, `fxexplosionsmoke`, `fxfire`) and used through a table of effect
  definitions, not referenced directly by the traffic code we decoded.
- The traffic model files have no obvious "explosive" flag. Their header holds two
  sizes that match half the length and width of the vehicle (compact cars 2.4–3.4,
  bigger cars and vans 3.0–4.5, buses and trucks 5.1–7.5, trams 8.5–51) and a small
  option byte that does not single out the tanker.
- The rule therefore looks like it lives in the game code (vehicle class or type, for
  example the compact-car group, and the tanker model) rather than in the files.

Next step: savestates taken just before and after a compact car explodes against a bus
and a bigger car that does not, to compare the traffic objects' damage and state fields.

## Vehicle limits

- **The game.** The crash-physics manager holds a fixed table of 64 records of 9,264
  bytes (`0x2430`), embedded in a larger structure with other tables after it
  (initializer `0x001b9850`). The function that gives a crashed vehicle its record
  (`FUN_001b41d0`) does not check that one is free: the 65th overwrites the number of
  player cars, which fits the user's count of the game crashing at 64
  ([the table of 64 crashed vehicles](high-density-experiments.md#the-table-of-64-crashed-vehicles)).
  An experimental patch keeps the game alive past that number: when the table is full, the
  wreck farthest from the crash leaves the road, its money still counts and the new one takes
  its record
  ([the patch](high-density-experiments.md#the-patch-for-more-than-64-crashed-vehicles)).
  Raising the limit itself would mean moving that table to free memory and fixing every
  access to it: possible in principle, large and risky, not started.
- **The editors** do not cap the number of vehicles. They warn instead: above 50
  vehicles the game does not work properly (lost physics or rendering), and it has room
  for 64 crashed ones, trailers included. The Traffic waves tab and `scripts/waves.py`
  count the vehicles an event can put on the road and warn only when an edit puts more
  there than the original event (four original events already schedule 51 to 56 over the
  whole event).
  The live editor warns from the number of vehicles present.
- **The event block.** What does limit wave edits is the free space inside the
  event block (fixed by the sector layout of the track file). Growing a block means
  moving the following resources of the BGD and, in RAM, the resources loaded after
  it; not done yet.

## Dependencies that can change the plan

- **Room in the event block.** Wave edits stay inside the block, whose size is fixed by
  the sector layout of the track file. Growing a block would mean moving the following
  resources of the BGD and rebuilding the directory. About half of the events have room
  for 38 or more extra vehicles; eleven have room for fewer than ten.
- **Density and physics.** Record separately the vehicles present, the concentration at
  the junction and the vehicles converted for the crash. The failures seen with about
  61–65 involved come from the table of 64 crashed vehicles: it was watched overflowing in
  the running game, and with the experimental patch the crash goes on, also in the user's
  play test (20/12/2026).
  [High-density experiments](high-density-experiments.md)
- **Disc load path.** The release rule was confirmed on a savestate's RAM; the play test
  of the exported ISO closes the loop through the disc.
- **Progress.** The editor reads five groups of twenty events. An extra menu entry
  depends on understanding the name lookup in the executable, the progression indices
  and the memory-card save.
