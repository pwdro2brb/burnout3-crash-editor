# Many vehicles and experimental tests

Investigation started on 13/11/2026 and updated on 14/11/2026, for Burnout 3 USA
on PCSX2 1.7.2521. In December 2026 the code gave the reason for the limit of 64 crashed
vehicles: [the table of 64 crashed vehicles](#the-table-of-64-crashed-vehicles).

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

That range fits the [table of 64 crashed vehicles](#the-table-of-64-crashed-vehicles),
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

Not shown yet: the failure in the running game. No save state at hand holds crashed
vehicles, so another system could still fail first at about the same number. Reading
`0x64517C` and `0x645170` while a level with more than 64 crashed vehicles plays would
settle it.

Drawing has a limit of its own: `FUN_003078f0` draws at most 32 crashed and 32 other traffic
vehicles at a time, which may be why vehicles disappear in a crowd (inferred).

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
research did not implement that.

## Validation still missing

To isolate the lost physics, the next instrumented trial should keep a reference
of the same event and raise density in steps, comparing scattered traffic,
clustered vehicles without impact, and the crash. Counts of objects, pairs,
converted bodies and collisions need to be observed before the failure. An assert
without that capture does not prove which resource ran out.

This pass read official sources and preserved static exports; two more functions
were exported with Ghidra in read-only mode. No crash was triggered, no input was
sent to the game and no private capture or decompiled code is distributed here.

With [traffic waves](traffic-waves.md) the density of an event can now also be
changed on the disc (more placed or timed vehicles per wave). The same limits
apply: waves share the pools above.
