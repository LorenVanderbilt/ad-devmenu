# Andro Dunos Dev Menu

A small fan patch for **Andro Dunos** (Visco, 1992; Neo Geo, MAME set `androdun`) that switches on the developer
menus left hidden in the game. Patch it in your browser with the
[Neo Geo patcher](https://lorenvanderbilt.github.io/neogeo-patcher/?game=ad-devmenu). This repo holds no game data.

## What it changes

- **Developer mode on.** The game clears its developer flag (`$1000C4`) at start-up and never sets it; the patch
  sets it to 1. Found by Sudden Desu ([@suddendesu](https://x.com/suddendesu) on x.com), whose MAME cheat does the
  same thing. I don't take credit for this finding: I just wanted to make it accessible to everyone with this
  romhack.
  - **TEST SELECT** - press Start on the title screen and choose DEVELOPER MENU (the original's hold-A shortcut
    is gone): GAME (stage select, 1-8; every stage starts straight away, stage 1 too - the original sent it through
    the home console's MODE SELECT), MOVE, FIX (the fix layer's pattern test), an unnamed option (straight
    into a boss fight), ENDING.
  - **GAME MODE SELECT** - in a game, press Start (home console and arcade alike; the original used Select on the
    home console): power level, enemy level, sub option, game mode, soft reset.
  - **B goes back a step** in every menu: from a sub-menu to its list, from TEST SELECT to the title, and out of
    GAME MODE SELECT. (B now waits to be let go, so one press backs out only one step, and going back leaves no
    pieces of the closed box on screen.)
- **START GAME / DEVELOPER MENU.** Start on the title screen puts the two choices on the "PRESS 1P OR 2P START"
  line (any direction to switch, A or Start to choose, B to go back). START GAME carries on as the original does
  (MODE SELECT on the home console). Start during the VISCO logo goes to the title first, then the choice. On the
  arcade (MVS), going to the developer menu uses up the coin.
- **No attract demo.** The Visco logo goes straight to the title screen (the demo call at `$AAC` is removed).

All of it is in `049-p1.p1` only; see `PATCHES` and `CODE` in `tools/build.py` for the addresses, bytes and the
menus' code.

## Building

Put your MAME set in `roms/androdun.zip` (MAME's file names: `049-p1.p1` ...) and the BIOS files (`neogeo.zip`,
`aes.zip`) in `roms/`. Then:

```
./run.sh                         # build and play as the home console (AES) in MAME
./run.sh --mvs                   # as an arcade MVS
python3 tools/release.py         # dist/ad-devmenu-1.0/: patch kit, the patcher for this game, test packages
python3 tools/release.py --publish   # also write the live patcher's data (../neogeo-patcher)
```

The release uses the shared patcher in `../neogeo-patcher` (checked out next to this repo); test it with
`node tools/test.js ad-devmenu ../ad-devmenu/roms/androdun.zip ../ad-devmenu/dist/ad-devmenu-1.0` there.

Andro Dunos © 1992 Visco. This is an unofficial fan project by Loren Vanderbilt III, not affiliated with or
endorsed by Visco or SNK.
