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
    is gone). Every stage from its stage select starts straight away, stage 1 too (the original sent it through
    the home console's MODE SELECT). What each option does: see [What the menus do](#what-the-menus-do).
  - **GAME MODE SELECT** - in a game, press Start (home console and arcade alike; the original used Select on the
    home console).
  - **B goes back a step** in every menu: from a sub-menu to its list, from TEST SELECT to the title, and out of
    GAME MODE SELECT. (B now waits to be let go, so one press backs out only one step, and going back leaves no
    pieces of the closed box on screen.) No white line flashes across the screen after a choice in these menus.
- **START GAME / DEVELOPER MENU.** Start on the title screen puts the two choices on the "PRESS 1P OR 2P START"
  line (any direction to switch, A or Start to choose, B to go back). START GAME carries on as the original does
  (MODE SELECT on the home console). Start during the VISCO logo or the attract demo goes to the title first, then the choice. On the
  arcade (MVS), going to the developer menu uses up the coin.

## What the menus do

Worked out from the game's code and checked in MAME.

### TEST SELECT (title screen: Start, then DEVELOPER MENU)

| Option | What it does |
|---|---|
| **GAME** | Stage select: starts a normal game at the stage you pick (1-8). |
| **MOVE** | Stage select for a test run: the chosen stage without its scrolling scenery or its colour set-up, so mostly one big enemy on its own. Stage 3 gives its final boss (the giant brain); others give other big enemies, not always the stage's boss (stage 2 gives a gun machine, not the wall). Colours can be wrong, and some picks (5, 8) showed nothing in 50 seconds. |
| **FIX** | The game's text graphics (the fix layer), 256 tiles at a time. Down and Up page through all 4,096; B leaves. |
| *(unnamed)* | Starts stage 2 at its end: straight into its final boss, the tall mechanical wall. |
| **ENDING** | The staff roll, ending on "PLEASE TRY THE NEXT STAGE !!", then a soft reset to the logo and title. |

### GAME MODE SELECT (in a game: Start)

| Option | What it does |
|---|---|
| **POWER LEVEL 1-7** | Sets both players' weapons: NORMAL to the level picked, FINTREL, HOMING and ROLLING to the same but no higher than 5. |
| **ENEMY LEVEL 1-F** | Sets both players' rank, the game's hidden difficulty score (below). |
| **SUB OPTION: MUTEKI** | Invincibility, on or off. |
| **SUB OPTION: ATARI** | Nothing. Nothing in the game reads it ("atari" means "hit"; probably a collision display that was taken out). |
| **SUB OPTION: SOUND RESET** | Restarts the sound system and the current music. |
| **SUB OPTION: PAUSE C.PAD** | Player 2's C button then freezes the game; press it again to carry on. |
| **SUB OPTION: DEMO WRITE!** | Records your play into the attract demo's data, which is in ROM: it only worked on Visco's development hardware. On a cart or in MAME nothing is saved. Shows "DEMO WRITE" on screen. |
| **GAME MODE** | Difficulty: EASY, NORMAL, HARD or VERY HARD! (the same setting as the home console's MODE SELECT). |
| **SOFT RESET** | Restarts the game. |
| **......** rows | Nothing. |

**Rank.** Each player's rank rises as they collect power-ups and by 2 for each stage cleared, and drops by 4 when
they die. The game turns it into an enemy level from 0 to 39: the higher player's rank halved, plus 4 on HARD or 8
on VERY HARD, at least twice the stages cleared (up to 7), capped at 39; EASY skips the "at least". In developer
mode the number at the top right of the screen during play is that enemy level.

## Where it is

All of it is in `049-p1.p1` only; see `PATCHES` and `CODE` in `tools/build.py` for the addresses, bytes and the
menus' code.

## Building

Put your MAME set in `roms/androdun.zip` (MAME's file names: `049-p1.p1` ...) and the BIOS files (`neogeo.zip`,
`aes.zip`) in `roms/`. Then:

```
./run.sh                         # build and play as the home console (AES) in MAME
./run.sh --mvs                   # as an arcade MVS
python3 tools/release.py         # dist/ad-devmenu-1.1/: patch kit, the patcher for this game, test packages
python3 tools/release.py --publish   # also write the live patcher's data (../neogeo-patcher)
```

The release uses the shared patcher in `../neogeo-patcher` (checked out next to this repo); test it with
`node tools/test.js ad-devmenu ../ad-devmenu/roms/androdun.zip ../ad-devmenu/dist/ad-devmenu-1.1` there.

Andro Dunos © 1992 Visco. This is an unofficial fan project by Loren Vanderbilt III, not affiliated with or
endorsed by Visco or SNK.
