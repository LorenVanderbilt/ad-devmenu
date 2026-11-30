# Andro Dunos Dev Menu - working notes for Claude

A two-patch hack of Andro Dunos (Visco 1992, MAME `androdun`) for release on itch.io through the shared web patcher
(`../neogeo-patcher`, game id `ad-devmenu`). Read `../neogeo-notes/findings.md` before working (shared Neo Geo
lessons; add to it when something new is learned, never commit it).

- `tools/build.py`: PATCHES (68000 addresses, expected bytes, new bytes, why) -> `build/aes/` (zip + softlist entry).
  `./run.sh` builds and plays. `tools/release.py`: ported from `../tim-plus` - packages for RetroArch, MAME, BackBit,
  MiSTer, Pocket, and the patcher's data (`--publish` writes it into ../neogeo-patcher).
- The program ROM files are stored byte-swapped. p1 + p2 = 1 MB, linear (no banking); the Darksoft prom is p1 + p2.
- New code goes in the zeros at $33064-$33FF1 (unread: checked with read taps over boot, title and play on AES and
  MVS); `CODE` in build.py, assembled with ngdevkit's m68k-neogeo-elf-as. The title menu is at $33400, the menus' helpers from $33600.
- Known RAM: `$1000C4` developer flag; `$1000D8` credits (continues); `$1000FC` / `$100000` has played / in play
  (set by the game's start at $682; a credit is taken only when has-played is already set); `$100190` scene / mode; `$10FD82` BIOS: 0 = AES. Menu code: in-game menu
  `$71CE`, title check `$B5AA` -> TEST SELECT `$75D4`, its options' handlers `$7648`; stage table `$B6F6`.
- Commit and push only after the user confirms. The user checks visuals: give them `./run.sh` commands.
