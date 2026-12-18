# Trams and trains

Burnout 3 has six special vehicles, `PVEH/TSPC/CAR1.BTV` to `CAR6.BTV` (model IDs
`TSPCCAR1` to `TSPCCAR6`). The editor can load the **tram** in any Crash level that has a
free model slot and make any wave vehicle a tram. It does not offer the **trains**: the
game runs them on rails outside the playable area, and a play test found that they do
not work as traffic on a road. This page gives the evidence.

## What the editor does

- **Models and goals → Add a model to the event → `TSPCCAR3 · Tram · Event header`**
  loads the tram in the level. It takes one of the 12 model slots, like any model, and
  appears in the models list as an *Event header* row (an added tram can be removed
  there while no vehicle uses it).
- **Traffic waves:** choose `TSPCCAR3 · Tram` as a vehicle's model, or in *Add several*,
  and the vehicle becomes a tram (type 8). If the level does not load the tram yet, the
  editor offers to add it.
- **13 levels already load the tram:** 7, 11, 13, 28, 33, 50, 51, 66, 68, 73, 86, 87 and
  91. Seven of them use it in their waves (11, 33, 51, 66, 68, 73 and 86); the editor now
  lets the other six use it too.
- **56 more levels have a free slot for it.** In the other 31, all 12 slots are in use; a
  replacement keeps the count, so the tram cannot be added there yet.
- Level patches carry the tram with the rest of the level: its bytes are in the level's
  traffic block.
- A level moved to **another track** takes its header models with it (the tram, or a train
  no wave uses), and the tram can be added to it there as on its own track (experimental,
  like every move to another track).

## The six special vehicles

| Model | Where the game uses it | Where it runs in races | Cars |
| --- | --- | --- | ---: |
| `TSPCCAR1` | US city 2 (`US_C2`): elevated train | rails about 10 units above the streets | 3 |
| `TSPCCAR2` | Asian city 1 (`AS_C1`, `AS_M1`): elevated train | rails about 20 units above the streets | 2 |
| `TSPCCAR3` | European city 1 (`EU_C1`, `EU_M1`, `EU_P1`) and US city 1 (`US_C1`, `US_M1`): the tram | on the roads | 2 |
| `TSPCCAR5` | Asian city 3 (`AS_C3`) | a path that climbs from 95 to 555 units | 1 |
| `TSPCCAR6` | European city 1 (`EU_C1`): train | rails beside the roads, at street level | 3 |
| `TSPCCAR4` | nowhere | – | – |

The heights and car counts come from the race traffic of each track (the path heights and
the vehicle type of each special traffic source). What each model looks like was seen
only in the play test below.

## How the game loads and creates them

Addresses are in the USA executable (SLUS-21050).

- **Loading.** `FUN_00166f50` loads the event's six model groups into 12 slots of 256 KB,
  then the model ID stored at block `+0x00`, `+0x08`, `+0x10`, `+0x18` or `+0x20` when bit
  `0x01`, `0x02`, `0x04`, `0x08` or `0x10` of block `+0xB5` is set. Byte `+0xB6` counts
  these header models: `FUN_00165df0` maps `model count − [+0xB6]` group models, so the
  count must match. It matches in all 100 Crash events, and no event keeps an ID in a slot
  whose bit is clear.
- **Race traffic.** Only the ambient spawners `FUN_00267800` and `FUN_00266ae0` read the
  header IDs, for a traffic source whose byte `+0xC` has bit 2. Byte `+0xD` then picks the
  slot and the vehicle type: `0x01` → `+0x00`, type 6; `0x02` → `+0x08`, type 7; `0x04` →
  `+0x10`, type 8; `0x08` → `+0x18`, type 9; `0x10` → `+0x20`, type 10. Every Crash event
  keeps those sources with their flags cleared, and all its ambient traffic rates are zero.
- **Waves.** The scripted spawners (`FUN_00267ec0` for vehicles that drive in later,
  `FUN_002662e0` for vehicles on the road when the wave loads) pass the wave record's model
  and type byte straight to the creator `FUN_00164a50`. The type decides the vehicle: 7
  builds three linked cars, 8 and 9 two, 6 and 10 one. Only type 8 is also registered with
  `FUN_001b85f0(0x55ef70, …)`, a list that receives the model's bounding box (probably the
  collision list; not proven).
- **The tram's slot.** Every Crash event that loads the tram keeps it at `+0x10` with bit
  `0x04`, the slot the race traffic turns into type 8. The editor writes it there and adds
  one to `+0xB6`. Nothing else in the file changes, and the waves then accept vehicles of
  model `TSPCCAR3` and type 8.

So in Crash levels a header model appears only when a wave names it. 16 levels load a
train or the tram that no wave uses: `TSPCCAR1` in levels 5, 23, 25, 41, 46 and 82,
`TSPCCAR2` in 19, 20, 38 and 76, and `TSPCCAR3` in 7, 13, 28, 50, 87 and 91. No other
reader of the header IDs was found in the executable, so these models take a slot and
are most likely never shown.

## The play test (13/12/2026)

A test ISO built by a research script put the special vehicles in five levels. The user
played each level from the game menu:

| Level | Change | What the user saw |
| --- | --- | --- |
| 5 Demolition (`US_C2`) | three-car trains (`TSPCCAR1`, type 7) placed and released on the race rails beside the start | trains on the rails where they run in races (on the bridge or in the tunnel), out of reach |
| 20 Handle with Care (`AS_C1`) | two-car trains (`TSPCCAR2`, type 9) on the race rails | the same |
| 13 Corner Chaos (`EU_C1`) | `TSPCCAR6` added to the header (12 of 12 slots); three-car trains on its rails | the level loaded; the same |
| 2 Cross Traffic (`US_C2`) | `TSPCCAR1` added to the header; on the player's road, 110 units ahead, a three-car train (type 7) and a two-car train (type 8), both with lane speed 0 | one train had no collision; the other was solid but did not deform, parts of it had no collision, and it did not count for the Crashbreaker or the score (neither moved: the speed was 0 on purpose) |
| 8 Grand Slam (`EU_C3`, a track without trams) | the tram added to the header; the truck in front of the player, a van and the two buses of wave 2 turned into trams | the level worked normally and the trams had normal physics |

The user did not say which train in Cross Traffic had no collision; the code points to the
three-car one, since type 7 is not registered in the list above.

The editor's own export of Grand Slam with the same waves writes exactly the track file of
that test (SHA-256 `a926769c0c0268c63f81e771c8bb2ed60870731b9ade7249a16676c508527114`), so
the play test covers what the editor writes.

## Why the trains are not offered

On their own rails the trains run outside the playable area, where no car can reach
them. On a road lane a three-car train has no collision, and a train of type 8 is a
rigid block that does not deform or score. The same type 8 works for the tram, so the
difference lies in the models and their data, which the editor does not change.
`TSPCCAR4` and `TSPCCAR5` were not tested and are not offered either.

The trains that 10 levels load without using them (`TSPCCAR1` and `TSPCCAR2` above) still
take a model slot. Removing them would free it; that is not done yet.
