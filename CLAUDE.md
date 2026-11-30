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
- What the developer menus' options do (checked in code and MAME, 2026-11-30):
  - TEST SELECT: GAME = stage select (table $B6F6 -> scene, jmp $F02). MOVE N = scene N run without the stage's
    set-up (jmp $F52: no scenery, palettes off): mostly one big enemy - 3 = its boss, 2 = a gun machine (not the wall),
    5 / 8 nothing seen. FIX = the S ROM's tiles 256 at a time (Down / Up page, B out). The unnamed 4th =
    stage 2 at its final boss, the wall (scene 2 then 9, scroll $570; matches a full stage 2 run). ENDING = the staff roll, then "PLEASE TRY THE NEXT STAGE !!".
  - GAME MODE SELECT: POWER sets both players' weapon levels (+16 = NORMAL 1-7, +17..19 = the others, capped at 5).
    ENEMY LEVEL sets both players' rank ($1001BA / BC) to 1-15. SUB OPTION: MUTEKI ($1001C8) invincible; ATARI
    ($1000C6) is read by nothing (does nothing); SOUND RESET restarts the sound driver and the music ($1000CA);
    PAUSE C.PAD ($1000D0) = P2's C button freezes / resumes ($1134); DEMO WRITE! ($1000E0) records your inputs into
    the demo area of program ROM ($30000+, $713E) - development hardware only, the writes go nowhere on a cart.
    GAME MODE = difficulty $100196 (EASY .. VERY HARD!, as MODE SELECT's GAME LEVEL). The "......" rows do nothing.
  - Rank: $17CA makes the enemy level $1001A4 = max player rank / 2, + 4 per difficulty step above NORMAL, at least
    2 x stages cleared (max 7) and $1000D6 (EASY skips those floors), capped at 39. Rank rises with pickups ($5BDA),
    +2 per stage clear ($B66A), -4 on a death ($5E04). In dev mode the number at the top right is $1001A4.
- Commit and push only after the user confirms. The user checks visuals: give them `./run.sh` commands.
