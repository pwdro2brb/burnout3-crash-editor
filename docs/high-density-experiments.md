# Many vehicles and experimental tests

Investigation started on 13/11/2026 and updated on 14/11/2026, for Burnout 3 USA
on PCSX2 1.7.2521. In December 2026 the code gave the reason for the limit of 64 crashed
vehicles ([the table](#the-table-of-64-crashed-vehicles)), the failure was watched in the
running game, and an experimental patch now keeps the game going past that number
([the patch](#the-patch-for-more-than-64-crashed-vehicles)).

## What the error says

The user reported failures after adding more than fifty vehicles to the original
traffic: some lose their physics, and a crash with many vehicles involved can
freeze or end in the assert `FQC = 0 on VIF FIFO READ!`. This is what the user
observed in some events; it does not establish a general maximum of fifty added
vehicles.

In this PCSX2 version, `ReadFIFO_VIF1` requires a non-zero FIFO count before
reading. On the transfer path to memory the routine waits for the GS, takes the
data and reduces the remaining amount. The assert means the emulator received a
read with a zero count. It does not measure cars, physics bodies or free space in
the game's pools, and on its own it cannot separate an invalid game state from an
emulation behaviour or an earlier cause.
[Official FiFo.cpp](https://github.com/PCSX2/pcsx2/blob/v1.7.2521/pcsx2/FiFo.cpp#L42).

`FQC` is the amount of data in the FIFO and `FDR` its transfer direction in that
version's register model. Disabling the check would not show that a transfer's
data are correct nor fix the lost physics. This work did not change the emulator
or its asserts.
[Official VIF registers](https://github.com/PCSX2/pcsx2/blob/v1.7.2521/pcsx2/Vif.h#L112).

## There are several finite resources

In later tests the user narrowed the instant failure down to about **61–65
vehicles already involved in the crash**. Outside that state the user could keep
more vehicles on screen, and also saw scenery geometry and nearby vehicles shrink
or disappear when more than fifty cars were concentrated in one place. These are
separate observations of crash physics and rendering, with no instrumented capture
yet of which resource ran out. Cabs, trailers, the player and other bodies are not
assumed to use a single slot per visually counted vehicle.

That range comes from the [table of 64 crashed vehicles](#the-table-of-64-crashed-vehicles),
which has no case for being full.

The traffic pool is only part of the problem. The executable has separate
structures, shared with other scene objects:

| Resource | Limit or observed behaviour | What it does not prove |
| --- | --- | --- |
| Traffic objects and path nodes | 254 entries in each pool; truck parts also use objects | that 254 cars can take part in a crash |
| Collision descriptors | the researched region holds 1,224 records | that all can be processed at once with full physics |
| Spatial-sort endpoints | 2,448 per axis, two per descriptor | that other stages have free resources |
| Candidate collision pairs | the examined routine only adds pairs while its counter is below 256 | a 256-vehicle limit or the exact cause of the VIF assert |

The pair limit is explicit in function `0x001b8f00`: the test at `0x001b9198`
compares the counter with `0x100`, and the following branch skips the insertion
when the list is full. Each record is `0x30` bytes. Admitted pairs are sent to
`0x001b7220` for collision handling.

In a cluster of vehicles the number of possible pairs grows faster than the number
of cars: 24 objects already make 276 pairs. The game filters which boxes really
overlap before recording pairs, so a contact queue can be under pressure without
exhausting the traffic pool. This does not show that the user's round hit that
queue nor which contacts would be dropped.

A set of 64 larger records, initialized at `0x001b9850` with size `0x2430` and
constructor `0x002513f0`, holds the crashed vehicles (next section). It limits the
vehicles in the crash, not those on the road.

The value `0x001b93bc` in the stack text matches an instruction right after the
pair-handling call in the USA executable. The stack shown does not include the
guest register context needed to attribute it to the game's PC; the match is a
lead, not a diagnosis.

## The table of 64 crashed vehicles

The user counted that the game crashes when the 64th vehicle has crashed, with more on
screen. This is what the code does (USA executable, read in Ghidra, December 2026).

When a traffic vehicle crashes, `FUN_001b41d0` makes a crash body for it:

1. It looks for a free record among 64, of `0x2430` bytes each, which start `0x32D00` bytes
   into the collision manager at `0x55EF70` (loop `0x1B4220`–`0x1B4254`; the test against 64
   is at `0x1B424C`).
2. It goes on at `0x1B4258` whether it found one or not. **It has no case for a full
   table**, and none of the six places that call it checks the count.
3. It writes the record's address in a list of 64 entries (`0x1B429C`) and adds one to the
   count of crashed vehicles at `0x64517C`.

The number of player cars (`0x645170`) is kept right after the last entry of that list. So
64 crashed vehicles fit, and the next one writes an address over that number. Run on its
own, outside the game, for one vehicle after another, the function did exactly that: at
vehicle 65 the number of player cars went from 1 to 6,432,880 (`0x622870`). The collision
step (`FUN_001b8f00`) then repeats its work for that many player cars, and after 1,562 of
them it is past the end of the console's 32 MB of memory.

A truck with its trailer takes two records, one for the cab and one for the trailer. The
player's car takes none. The tables next to this one do handle being full: they use one of
their entries again (`FUN_001b4530`, `FUN_001b86a0`).

The running game fails the same way (19/12/2026). Cross Traffic was given 97 vehicles, 48 of
them trucks with trailers (145 records), and played three times in a hidden PCSX2 that read
`0x64517C` and `0x645170` during the crash:

- first run: at 66 crashed vehicles the number of player cars read 6,432,880, the number the
  function had written on its own. The game stood still from then on (clock 14.23 s), and the
  emulator could not write or load a save state any more;
- second run: the emulator closed by itself right after 64 (clock 13.99 s);
- third run, on the ISO with the patch below and the game's own instructions written back in
  memory: the emulator closed by itself again, just after a reading of 60 (clock 13.92 s).

Drawing has a limit of its own: `FUN_003078f0` draws at most 32 crashed and 32 other traffic
vehicles at a time, which may be why vehicles disappear in a crowd (inferred).

## The patch for more than 64 crashed vehicles

Experimental (ASSUMPTION A-0006, `scripts/resources/crash_guard.py`). **Let more than 64
vehicles crash**, in the editor's **Traffic waves** tab, adds a case for the full table to the
game's executable. The table keeps its 64 records. When a vehicle crashes and none is free:

1. The patch takes the wreck that is farthest from the new one and from the players' cars. It
   never takes one of the eight newest wrecks, one that touches the new vehicle, or the one
   that is blowing up at that moment.
2. That wreck and the parts that came off it leave the road, in the steps the game itself
   uses to give a record back (`FUN_001b7f30`, `FUN_001b4530`).
3. Its money and the vehicle still count, for the score, the vehicles totaled and the wrecks
   left until the Crashbreaker. They go to two words of the score object that nothing reads
   and that the game clears when an event starts; three small changes make the game's own
   sums take them in.
4. The new vehicle takes the record.

Until 64 vehicles have crashed, the game does what it always did.

The routine is written over two functions of the network library that nothing in the game
calls (`0x239BC8`), and the search for a free record jumps to it. In all it changes 1,279
bytes of the executable. PCSX2 still recognises the game, so its patches and cheats apply,
and the patch goes with the other two of the executable
([moved levels](event-structure.md#a-crash-level-on-a-race-only-track-research-prototype),
[goals above $999,999](native-crash-events.md#goals-above-999999)) in one ISO.

Tested on 19/12/2026 in a hidden PCSX2 1.7.2521, with Cross Traffic's 97 vehicles above:

| Test | Without the patch | With the patch |
| --- | --- | --- |
| The game's own functions, run outside the game with 250 vehicles (`scripts/editor/test_crash_guard.py`) | the 65th vehicle overwrites the number of player cars | never more than 64 records in use, 186 wrecks taken away, every vehicle and its money counted |
| Single Event, one player | three runs, all failed at about 64 | three runs, all played to the results: 102, 101 and 99 vehicles crashed, for $2,281,502, $1,857,291 and $2,223,109 |
| **Retry**, and a second crash | | 102 vehicles crashed |
| World Tour, with goals of $2,000,000, $1,200,000 and $600,000 | | 99 vehicles crashed, $2,077,689 and the gold medal |
| Team Crush, two players | | played to the results; the combined score is the sum of the two players' |
| Double Impact, two players | | played to the results; each player's money adds up |
| The replay, and another level right after | | as usual |

In the first two of the three patched runs the patch was written into memory; in the rest it
came from an ISO the editor built. The third run of each column started from the same save
state and took the same road, so only the patch differs between them. None of the codes in
the cheat files at hand (42 in the user's, 82 in PCSX2's widescreen one) writes where the
patch does.

What it does not do:

- It does not raise the number of wrecks on the road at once, which stays at 64.
- A wreck that is taken away disappears at once. It is the farthest one, but a player can
  see it go when the wrecks are spread along the road.
- The other limits stay: 254 traffic objects, 256 contacts in a step and the 32 + 32 vehicles
  drawn at a time. Two of the patched runs reached 256 contacts and went on: the game leaves
  out of that step the ones that do not fit.
- The money of the wrecks taken away fits up to $16.7 million for each player.

The user played that level in their own PCSX2, from the same test ISO, and it worked
(20/12/2026), so A-0006 is confirmed there. Still untried: a real console, Party Crash and
other crowded levels.

## What experimental mode can unlock

The user also reported that spacing below eight units for cars and thirty for
buses/trucks works in their trials: the vehicles start overlapped and queue until
they can pull away. The 8/30 values are conservative choices of the editor's
normal mode, not proven engine minimums; experimental mode already accepts
smaller positive distances. Congestion matters when reading speeds: the desired
speed and the current progress can differ, down to zero progress.

The editor can relax its own per-request amount, distance and proximity limits to
try denser scenes. That does not enlarge the engine's fixed structures or load
missing models, and the mode must be clearly flagged: **there is a high chance of
a crash, freeze or lost physics**.

A loaded compatible model, a recognized path, finite values, a core pause for
writes and checks of the temporary code are still required, and the editor refuses
to go beyond known memory regions and capacities. An "unlimited" option cannot turn
an address outside the pool into a valid record.

Creating more cars and raising the capacity of a crash are different tasks. Real
capacity growth needs every consumer of each structure identified, storage and
indices adjusted, and conversion, contacts, drawing and effects validated. This
research did not implement that. The patch above does not add records either: it uses the
64 again.

## Validation still missing

The freeze at 64 crashed vehicles is explained; the lost physics and the vehicles that
disappear in a crowd are not. To isolate them, the next instrumented trial should keep a
reference of the same event and raise density in steps, comparing scattered traffic,
clustered vehicles without impact, and the crash. Counts of objects, pairs,
converted bodies and collisions need to be observed before the failure. An assert
without that capture does not prove which resource ran out.

No private capture or decompiled code is distributed here.

With [traffic waves](traffic-waves.md) the density of an event can now also be
changed on the disc (more placed or timed vehicles per wave). The same limits
apply: waves share the pools above.
