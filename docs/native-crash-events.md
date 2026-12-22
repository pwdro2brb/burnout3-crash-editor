# Editing an event in the game files

Open **Open Editor.cmd** and click **Waves & models (disc)…**. This window works with PCSX2
closed. Choose **Open game folder…** and pick the extracted Burnout 3 USA folder that
contains `DATA` and `TRACKS`. If the extraction sits next to the editor with its
default name, the window opens the catalogue automatically.

## Preparing an edit

1. Search the event by name, track or key. **Find session event** selects the last
   event identified when the session list was refreshed with PCSX2 paused.
2. In **Models**, hold **Ctrl** and select two models of the same group.
   Click **Swap two models of the same group**. The event keeps every model it
   loaded; this edits the order of the event's model list. The scripted traffic names
   its models directly, so the order probably does not change which vehicles appear
   (see [traffic waves](traffic-waves.md)).
3. In **Goals, car and time**, set the gold, silver and bronze dollar goals as whole numbers
   in decreasing order, at most $999,999 each: the game writes each goal into a 10-character
   text, so `$1,000,000` runs into the next medal's text (a gold of 1,400,000 showed as
   `$1,400,000$850,000`). **Experimental: allow goals above $999,999** takes goals up to
   $9,999,999 and patches that room in the executable (see
   [Goals above $999,999](#goals-above-999999)).
   **Wrecks to unlock the Crashbreaker** sets how many vehicles must crash to unlock
   the explosion; the editor accepts 6 to 15, the range used by the original events.
   The goals are read only in the two events where the game's own tables disagree.
   **World Tour car** chooses [the car the World Tour gives](#the-world-tours-car), and
   **Time** gives the level [a time of its own](#a-levels-own-time).
4. **Traffic waves** shows and edits when and where each vehicle enters the event:
   see [traffic-waves.md](traffic-waves.md).
5. **Track paths** shows the centre lines of the lanes from above. One track can host
   several events, and the drawing covers the whole track, including roads far from
   the junction.
6. **Build ISO copy…** asks for the image that matches the extraction and a new name
   for the output. Keep room for a whole second ISO. To work only with the resources,
   use **Export files…** and pick a destination; the editor creates a unique subfolder
   with the edited files. Each export includes the edits of the selected event.

The same operations are available from the command line for traffic waves:
`python scripts/waves.py --help`.

## The Grand Slam test

In the original USA version the gold goal is **$280,000**, silver **$200,000**,
bronze **$60,000**, and the Crashbreaker needs **10 wrecks**. An easy-to-spot test is
to change gold to **$310,000**, the Crashbreaker to **6**, and swap `COMPCAR14` with
`COMPCAR12` in the first group.

Start the new ISO in PCSX2 from boot and enter Grand Slam from the game menu (your
memory-card progress can be used to reach the event). An old savestate brings back
the round data already in RAM. Check the gold goal on the event screen and the
Crashbreaker counter at the start of the round.

That combination was exported and started on PCSX2 1.7.2521. A full comparison of the
images found ten different bytes in the two expected files. After boot, the table
loaded by the game held the Grand Slam key, the goals of $310,000, $200,000 and
$60,000 and the six-wreck counter; the order of the two models was checked in the
track file. The player started the test and confirmed the round worked. Which model
appeared where and the exact moment the Crashbreaker unlocked were not recorded.

## Goals above $999,999

Experimental. Tick **Experimental: allow goals above $999,999** in **Goals, car and time**; the
editor asks first, with a large warning. The highest gold of the 100 original levels is
$850,000 (T-boned), so a level with a higher one may be impossible to win. The user played
Trailer Trash with goals of $1,400,000, $850,000 and $550,000 and Cross Traffic with a gold of
$9,999,999 (18/12/2026): both worked (ASSUMPTION A-0005). In the World Tour, Cross Traffic
shows goals of $2,000,000, $1,200,000 and $600,000 right, and a crash of $2,077,689 earned
the gold medal (19/12/2026, hidden PCSX2).

The briefing before the round (`FUN_0039c570`) gives the text of each goal 10 characters,
gold, silver and bronze one after the other. `$999,999` and its end mark need 9.
`$1,400,000` needs 11: its end mark falls on the first character of the silver's text,
which the game writes afterwards, so the two read as one.

The export changes the number in one instruction of the executable (`addiu a1,zero,10` at
`0x39CA24`, file offset `0x29CB24`): each text gets 12 characters, enough for `$9,999,999`
and for the languages that write `9,999,999 $`. A word of the file's unused header bytes
(`0xF8`) keeps PCSX2's CRC, so its patches and cheats for the game still apply. The patch
shares no byte with the one of a level moved to another track, so both fit in one ISO.

The score needs no patch: the game compares it with the goals as whole numbers
(`FUN_0014e7e0`, `FUN_00155a40`, read in Ghidra; the gold medal above agrees).
`scripts/resources/goal_text.py` has the details.

A crash worth that much needs a lot of traffic, and the game freezes when more than 64
vehicles have crashed. **Experimental: let more than 64 vehicles crash**, in **Traffic waves**,
patches that too: see
[the patch for more than 64 crashed vehicles](high-density-experiments.md#the-patch-for-more-than-64-crashed-vehicles).

## The World Tour's car

In Single Event and with two players, the player picks the car. On the World Tour the level
brings one: the first entry of the racer table in its descriptor, a category and a model (two
8-byte names at `+0x00` and `+0x08`, such as `HEVY` and `CAR1`), the same in `STAGEHED.BIN` and
in the track's `GAMEDATA.BGD`. `FUN_0030ca10` gives it to the player when the level starts.
**World Tour car**, in **Goals, car and time**, writes another of the game's 67 cars in both
files. The program stays as it is, and the player does not need to have unlocked the car. The
names in the list are the game's own, read from `GLOBALUS.BIN`.

The races leave the model empty, and the World Tour then asks for the car on the car screen: one
series, or all of them when the category is empty too. For a Crash level it never opens that
screen. **Let the player pick any car** and **Let the player pick one of the … cars**
(experimental) leave the names empty and patch the executable in three places:

| Address | What it does there |
| --- | --- |
| `0x3C65F0` | A Crash level picked on the World Tour starts at once. One with no model now goes on to the car screen, as a race does. |
| `0x3C66EC` | The car screen takes any series it does not know for the compact one. The heavyweights, which only Crash levels show, get their own number. |
| `0x30C8E8` | The level starts with the car picked there when it has none of its own. |

Their routine (184 bytes at `0x2398E8`) takes the room of functions of the network library that
nothing calls, and the word `0xEC` of the file's header keeps PCSX2's CRC. The patch is the same
for every level, and a level with a car of its own starts at once as before.

ASSUMPTION A-0008. Seen in a hidden PCSX2 (21/12/2026): the whole garage and five of the seven
series, the choice of colour, Back, Retry, the results, the replay, and the next level with its
own car; then, from a test ISO the editor built, the whole garage, the super cars, the City Bus
and, on a level moved to another track, the Fire Truck. Single Event and Team Crush picked their
cars as always. The user then played that ISO (21/12/2026), and it all worked. Not tried on a
console. `scripts/resources/tour_car.py` has the details.

**A series can close the level.** The screen is the game's own, so a car the player has not
unlocked shows as a question mark with what unlocks it and cannot be picked. A player with no car
of the series cannot start the level, as the user saw with a profile that had no super car yet.
The editor and the level patches say so. The table at `0x4CD4D0` tells what unlocks each car
(`FUN_00137fe0`):

| Series | Its first cars |
| --- | --- |
| Compact | three from the start: a new profile has these and no other car |
| Muscle, coupe, sports, super | three at once, when the first race of the series opens on the World Tour: the super cars with the first race in the Far East |
| Heavyweight | one at $1,000,000 in Crash mode, all levels added up; the Fire Truck with every crash headline |
| Special | one for each long task, such as gold in every race |

## A level's own time

The game gives every level the same time: 30 seconds to hit something (`FUN_003933e0`) and 15
more from the crash until the score is counted, 17 with two players (`FUN_001af450`, in two
places). The numbers stand in its code, and the screen shows only the last five seconds.

**Time**, in **Goals, car and time** (experimental), gives a level its own, from 5 to 300 seconds
each. They go in 16 bytes of its [start grid](event-structure.md#the-start-grid-resource-0), at
`+0x3C0`, which are zeros in all 100 levels: the mark `TIME` and three 32-bit floats, the seconds
to hit something, after the crash, and after it with two players (2 more, as in the game). The
export also patches the executable so that the game looks for them there when it sets its two
clocks (`0x3933E8`, `0x1B0808` and `0x1B0DB0`, with the instruction after each that loads the
game's own number). A level without the mark keeps the game's times. The routine (176 bytes at
`0x2399A0`) is also in the room of functions that nothing calls, and the word `0xF0` of the
header keeps the CRC.

ASSUMPTION A-0007. Seen in a hidden PCSX2 (21/12/2026): a level with 12 seconds to hit something
ended after 12.0, levels with 6, 40 and 120 seconds after the crash ended when they were over,
Retry and the replay worked, and a level without its own times kept the 30 and 15. A test ISO the
editor built did the same from the disc: 60.0 seconds after the crash in a level with 60 (62.0 in
Team Crush), 40.0 in a moved level with 40, and the user played it. Not tried on a console. More
time lets more vehicles crash, and the game freezes past 64 of them without
[its patch](high-density-experiments.md#the-patch-for-more-than-64-crashed-vehicles).
`scripts/resources/crash_timer.py` has the details.

The editor's five patches of the executable (a moved level's track, the goals' text, more than 64
crashed vehicles, the World Tour's garage and the times) share no byte, so one ISO can hold them all.

## How the data were checked

- The 100 Crash records in `PRGDATA.BIN` identify event and track. The order of the
  100 keys matches the one the USA executable uses to look up titles in
  `GLOBALUS.BIN`. Grand Slam uses key `1G0007EUC3V1` and the file
  `TRACKS/EU/C3_V1/GAMEDATA.BGD`.
- The key links the `DATA/STAGEHED.BIN` record to the descriptor in the track's
  directory. The three goals are at `+0x3A0`, `+0x3A4` and `+0x3A8`; the event screen
  links them to the gold, silver and bronze texts. The field at `+0x3AC` feeds the
  wrecked-vehicle counter shown by the Crashbreaker.
- Each event block holds six model groups; a model can also be replaced with one that
  another event uses in the same group ([model replacement](model-replacement.md)).
  In all 100 events, swapping the order of
  the identifiers, re-reading and undoing the swap recovered the original files byte
  for byte. The export keeps the models' auxiliary fields and the file sizes.
- 2,572 paths were read from 36 track files. In Grand Slam, the 27 paths and 2,821
  point pairs match the capture of the event in memory. The V1 and V2 variants of the
  same track can share geometry; the event identifier tells which one was loaded.
- To export the ISO, the editor fully checks the source files, keeps their sectors and
  verifies the written copy by SHA-256 before making it available. The edit takes the
  place of the existing menu entry.
