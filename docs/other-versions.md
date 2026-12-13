# Other game versions and emulators

The editor is made for **Burnout 3: Takedown USA** (`SLUS-21050`, PCSX2 CRC `BEBF8793`)
and was tested with **PCSX2 1.7.2521**. This page says what depends on each, which other
releases exist, and how support for them could be added.

## Emulators

**ISOs built by the editor** need no emulator to make. They keep the original disc's layout
(every file at its place and size) and the executable's PCSX2 CRC, so an emulator that
runs the original should run them the same way, and PCSX2's patches and cheats for the
game still apply. INFERRED: the play tests used PCSX2 1.7.2521; PCSX2 2.x, other emulators
and a real PS2 with OPL were not tried.

**The current-event editor** (live editing) talks to PCSX2 through PINE. Compared with the
current PCSX2 source:

| Part | PCSX2 1.7.2521 (tested) | PCSX2 2.x | Needed for 2.x |
| --- | --- | --- | --- |
| PINE commands | opcodes 0–15 (read, write, version, savestates, title, id, status) | the same opcodes and replies | nothing |
| Version check | the editor requires `1.7.2521` in the version string | the version string is `PCSX2 <git revision>` | accept 2.x versions once tested (`editor/controller.py`) |
| Turning PINE on | `EnablePINE` in `[EmuCore]` of `inis/PCSX2_vm.ini` | `EnablePINE` (off by default) and `PINESlot` (default 28011) | explain the new setting |
| Pause button | a menu command of the old wx window (`editor/emulator_control.py`) | the Qt window has other menus | pause another way, or let the user pause |
| Savestates (`.p2s`) | zip archive, deflate | zip archive, Zstandard by default; deflate and uncompressed can be chosen in the advanced settings | read Zstandard (Python 3.14's `zipfile` can; older Pythons need the `backports.zstd` package) or ask for deflate |
| Connection | TCP on 127.0.0.1:28011 (Windows) | TCP on Windows; a Unix socket (`pcsx2.sock`) on Linux and macOS | add the Unix socket |
| Game memory addresses | those of the USA executable | the same: they belong to the game, not the emulator | nothing |

PCSX2 does not load savestates across savestate format versions, so saved scenes and
project states would have to be made again in the new version.

## Releases of the game

| Serial | Release | PCSX2 CRC | Editor |
| --- | --- | --- | --- |
| `SLUS-21050` | USA | `BEBF8793` | supported |
| `SLES-52584` | Europe | `75BECC18` | not yet |
| `SLES-52585` | Europe | `CE49B0DE` | not yet |
| `SLPM-65719` | Japan | `BB2E845F` | not yet |
| `SLKA-25206` | Korea | `5F060991` | not yet |

The serials and CRCs are those listed by community patch projects for the game; only the
USA values were checked here (`scripts/disc_report.py` computes `BEBF8793` from the USA
disc).

What surely differs is the executable: another build puts code and data at other
addresses, so the executable patch of the export (a level moved to another track) and the
live editor's memory addresses do not apply as they are. The USA disc holds only
`DATA/GLOBALUS.BIN` for text, while its executable also names `GlobalEn`, `GlobalDu` and
`GlobalSp`, probably the text files of the European releases (INFERRED). Whether the level
files (`STAGEHED.BIN`, `PRGDATA.BIN`, the tracks' `GAMEDATA.BGD`, `INTRO.KFS`, `AFTER.KFS`)
are the same in other releases is UNKNOWN until one is compared.

Until then the editor refuses other discs and names them ("This disc is SLES_52585, not
Burnout 3 USA…"), and level patches, which record the game's serial and executable hash,
are refused on another release.

## Adding a release

1. **Disc report.** Someone with that disc runs

   ```powershell
   python scripts/disc_report.py report "Burnout 3 - Takedown (Europe).iso" --out europe.json
   ```

   The report holds the disc's serial, its executable's SHA-256 and PCSX2 CRC, and the
   name, size and SHA-256 of each file: no game data, so it can be shared, for example in
   a GitHub issue. `python scripts/disc_report.py compare usa.json europe.json` then lists
   the files the editor reads that are the same, different or missing.
2. **Files that are the same** work as they are. For those that differ, check that the
   editor's readers still understand them (100 levels, waves, cameras, goals).
3. **Executable.** Find the track lookup and the CRC word in that build (the same code at
   other addresses: search for the USA instructions, then confirm in Ghidra) and give the
   release its own table of addresses.
4. **A profile per release**, chosen from the serial in `SYSTEM.CNF` and the executable's
   SHA-256, instead of the fixed USA values. Unknown builds stay refused.
5. **Play test** in the emulator, as for any new feature.
