# How many Crash levels the game holds

**100. A 101st level would need a large rewrite of the game's executable**, so the editor
does not add levels. What it does instead is turn any of the 100 levels into a new one: at
another junction, at a spot on a road or on another track, with new traffic, start,
pickups, ramps, cameras and goals.

Evidence: static analysis of the USA executable (`SLUS_210.50`) decompiled with Ghidra,
and the data files on the disc. Nothing on this page was run in the emulator. Addresses
are those of the program in memory.

## Where the game fixes the number

| Place | What it holds | Room for a 101st level |
| --- | --- | --- |
| Executable, table at `0x4CAF50` | The 100 level keys, 8 bytes each, read by level index. | None: it ends at `0x4CB270`, where another table starts. |
| Executable, table at `0x4CB2E0` | A 20-byte record per level (`FUN_003E8E00`). | None: fixed size, followed by other data. |
| Executable, at least 12 functions | Loops that stop at exactly 100: `FUN_003E8E00`, `FUN_003E92D0`, `FUN_003E93B0`, `FUN_003E94C0`, `FUN_003E9540`, `FUN_003E9580`, `FUN_00432160`, `FUN_00432AB0`, `FUN_00433250`, `FUN_00433C80`, `FUN_0039D900`, `FUN_0039EC90`. | Each bound is a constant in the code. |
| Level names | The level with index *i* (0–99) gets string 1474 + *i* (mixed case) or 1374 + *i* (upper case) of `DATA/GLOBALUS.BIN` (`FUN_003E9490`). The 200 Crash names fill strings 1374–1573, with other text on both sides. | For index 100 these give string 1574 ("COMPACT TYPE 1", a car) and string 1474 (level 1's name). |
| Player profile | One byte per level at `0x51C040` + *i* (`FUN_0013AD70`), packed between other arrays: the next one starts at `0x51C0A4`, used in 12 places. | A 101st byte would overwrite the next array. Growing the array moves the data after it, and with it, most likely, the memory card save (INFERRED). |
| Single Event and multiplayer lists | "Random", then the levels 1–100 that are unlocked (`FUN_00432AB0`, `FUN_0039D900`). Their arrays hold 102 entries. | The loops that fill them stop at 100. |
| `DATA/PRGDATA.BIN` | 5 Crash tiers of 20 entries. Each entry points to a record (track, level key, index 96–195, mode 6); event ids and prerequisites are single bytes. | The file stores its counts, but the code above keeps its own fixed copies. |
| `DATA/STAGEHED.BIN` | 377 rows of 0x3E0 bytes. | 168 bytes free: a new row would make the file larger. |

## What a 101st level would take

1. Move the key table, the per-level records and the profile array to free memory, then
   change every loop bound, the name arithmetic and the menu arrays in the executable.
2. Add the names to `GLOBALUS.BIN`, a row to `STAGEHED.BIN` and the entry to
   `PRGDATA.BIN`. Files that grow need an ISO rebuilt with new file positions; the editor
   only writes files at their original size, which keeps the disc layout.
3. Give the level a stage in a track file, and decide what happens to saves made by the
   original game.

Each step could be done in principle, but together they are a large and fragile change
to the game's code, so it is not planned ([roadmap](roadmap.md), step 8).

## What works today

Any of the 100 levels can become a new level with the disc editor
([native Crash events](native-crash-events.md)):

- **Move the whole level** to another junction, to a spot on any road, or (experimental)
  to another track (33 of the 36, with or without levels of their own; one moved level
  each);
- new traffic waves, models, start, pickups, ramps, intro and score cameras, medal goals
  and Crashbreaker count;
- several remade levels in one ISO, shared as small [level patches](level-patches.md).
