#!/usr/bin/env python3
"""Build Andro Dunos Dev Menu from the original game: roms/androdun.zip -> build/aes/.

    python3 tools/build.py [--only NAME] [--skip NAME]

Reads the original set (any file names - each file is found by its checksum), applies PATCHES to the program ROM
and writes:
    build/aes/androdun.zip   the whole set, MAME's file names, the program ROM patched
    build/aes/neogeo.xml     MAME's software-list entry for it (the installed MAME's, with the new checksums), so
                             `mame aes -hash build/aes -rompath "build/aes;roms" -cart androdun` accepts it

Each patch names the bytes it expects to find, so a different version of the game fails loudly instead of being
patched wrong. Addresses and bytes are as the 68000 sees them (the file itself is stored byte-swapped).
"""
import argparse
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ORIGINAL = os.path.join(ROOT, "roms", "androdun.zip")
OUT = os.path.join(ROOT, "build", "aes")
GAME = "androdun"
FILES = {   # MAME's name: (size, crc32) of the original - MAME 0.289's androdun / softlist entry
    "049-p1.p1": (0x80000, "3b857da2"),
    "049-p2.p2": (0x80000, "2f062209"),
    "049-s1.s1": (0x20000, "6349de5d"),
    "049-m1.m1": (0x20000, "edd2acf4"),
    "049-v1.v1": (0x100000, "ce43cb89"),
    "049-c1.c1": (0x100000, "7ace6db3"),
    "049-c2.c2": (0x100000, "b17024f7"),
}

START_MENU, TEST_BACK, B_RELEASE, MODE_REDRAW, CLEAR_RECT, MODE_OPEN, STAGE1_DIRECT, ENDING_TITLE, A_RELEASE = \
    0x33400, 0x33600, 0x33640, 0x33680, 0x33780, 0x337C0, 0x337D0, 0x337E0, 0x337F0      # the new code (CODE)

# The patches: (name, address, expected bytes, new bytes, why). All in 049-p1.p1 (0x000000-0x07FFFF).
PATCHES = [
    ("devmode", 0x6F10, "33FC 0000 0010 00C4", "33FC 0001 0010 00C4",
     "Developer mode on. At start-up the game clears its developer flag (word $1000C4) and nothing ever sets it; "
     "this sets it to 1 instead. Unlocks TEST SELECT (GAME = stage select 1-8, MOVE, FIX = fix-layer pattern test, "
     "an unnamed option, ENDING; originally held A on the title, now DEVELOPER MENU in start-menu) and GAME MODE "
     "SELECT in a game (originally Select on the AES and Start on the MVS; now Start on both, start-pause). "
     "The same as Sudden Desu's MAME cheat (2026), which found it."),
    ("start-menu", 0xB566, "33FC 0005 0010 0190", "4EB9 %08X 4E71" % START_MENU,
     "Start on the title screen offers START GAME / DEVELOPER MENU. Every way the title starts a game (1P or 2P "
     "Start, the BIOS's start on the MVS) ends at $B566: move.w #5,$100190 (the game's first mode) then jmp $F02. "
     "That move becomes a call to the menu in CODE below, which does the move itself for START GAME."),
    ("no-hold-a", 0xB5B0, "6700 FF52", "6000 FF52",
     "Holding A on the title no longer opens TEST SELECT (DEVELOPER MENU in start-menu is the way in): the title "
     "loop's beq past the A check (developer flag clear) becomes bra."),
    ("start-pause", 0x18DA, "4A39 0010 FD82 6700 0008", "4E71 4E71 4E71 4E71 4E71",
     "P1 Start in a game opens GAME MODE SELECT on the AES too. The game's start handler ($1894, each frame of "
     "play) opens it ($71E4) on Start once any join is dealt with, but only on the MVS: this test of $10FD82 "
     "(0 = AES) goes."),
    ("start-pause-2p", 0x1918, "4A39 0010 FD82 6700 0008", "4E71 4E71 4E71 4E71 4E71",
     "The same for P2 Start."),
    ("no-select", 0x71CE, "0839 0001 0038 0000", "4E75 4E71 4E71 4E71",
     "Select no longer opens GAME MODE SELECT on the AES (Start does, start-pause): its check, called from the "
     "game loop at $1114, returns at once."),
    ("menu-b-release", 0x37AA, "4EB9 0000 3B6E", "4EB9 %08X" % B_RELEASE,
     "B in the developer menus waits for B to be let go (as A already does): the menu routine ($36EA) returned on "
     "B at once, so the menu it went back to saw B still held and backed out too. Its sound call becomes a call to "
     "b-release in CODE."),
    ("menu-a-release", 0x37D2, "4EB9 0000 39EA", "4EB9 %08X" % A_RELEASE,
     "No white line across the screen after a choice in the developer menus (seen on a real Neo Geo, e.g. picking a "
     "stage). The menu routine ($36EA) waits with interrupts off, so a vblank interrupt comes due while you choose; "
     "the next code to turn interrupts on (the game start's $2732) then took it in the middle of the picture, and the "
     "vblank handler's colour copy streaked the screen. The menu's wait for A to be let go becomes a-release in "
     "CODE, which also drops that stale interrupt (b-release does the same for B)."),
    ("test-back", 0x763C, "4EB9 0000 7648", "4EB9 %08X" % TEST_BACK,
     "B in a TEST SELECT sub-menu (stage select, MOVE, FIX) goes back to TEST SELECT, not to the title (ENDING ends "
     "with a soft reset to the logo and title): the call to the option's handler becomes test-back in CODE."),
    ("mode-redraw", 0x7212, "41F9 0000 745A", "4EB9 %08X" % MODE_REDRAW,
     "B in a GAME MODE SELECT sub-menu (POWER, ENEMY, OPTION, GAME) goes back to the main list, which the game "
     "redrew over the sub-menu's box, leaving its right side on screen. The main list's first instruction (lea of "
     "its box) becomes mode-redraw in CODE, which repairs the main list instead of drawing it again (the game's box "
     "drawing is slow, about 0.3 scanlines a tile: a redraw showed an empty box for a frame)."),
    ("mode-open", 0x71FA, "41F9 0000 7418", "4EB9 %08X" % MODE_OPEN,
     "Opening GAME MODE SELECT: d1 = 0, so mode-redraw can tell the first drawing of the main list (d1 = 0) from a "
     "return from a sub-menu on B (the menu routine leaves d1 = -1). The first instruction (lea of the help box) "
     "becomes mode-open in CODE."),
    ("stage1-direct", 0x7F5E, "4EB9 0000 C5BC", "4EB9 %08X" % STAGE1_DIRECT,
     "Stage 1 from TEST SELECT's stage select starts stage 1, not the home console's MODE SELECT. Stage select "
     "sets the mode from its table at $B6F6, and stage 1's is 5, the same as a normal start; the game start "
     "($7F50) then calls MODE SELECT ($C5BC, AES only) for mode 5. The call becomes stage1-direct in CODE, which "
     "skips it when no player is in play ($100000 / $100001: set by a Start on the title, left clear by stage "
     "select)."),
    ("logo-start", 0xB4B6, "6700 00AE", "6700 FF84",
     "Start during the VISCO logo or the attract demo shows the title before the START GAME / DEVELOPER MENU choice. "
     "The game sends that "
     "Start ($B12A) to $B48E, which went straight to the game start at $B566 (without drawing the title) when "
     "$10FDDA is 0; it now branches to the title ($B43C) instead, whose loop sees the Start and opens the menu."),
]

# New code: (name, address, assembly, why). Each goes into a run of zeros in 049-p1.p1 that nothing reads ($33064-
# $33FF1, after a data block that ends at $33063). Read taps over boot, the title and play, on the AES and the MVS,
# saw no reads there.
FRAME_WAIT = 0x26B4     # the game's wait for the next vblank (title loop, menus)
PRINT = 0x3954          # print a list of strings: (palette, column, row, text, 0) ... 0xFF; tile = char + ($100122)
PUT_CHAR = 0x398C       # one character d0 at fix address ($100100) (column * 32 + row), palette ($100102)
SOUND = 0x3B6E          # play sound d0; $60 is the menus' cursor move
WAIT_AB_UP = 0x39EA     # wait until A and B are released
CLEAR_FIX = 0x37FC      # clear the fix layer
IRQ_ACK, IRQ_VBLANK = 0x3C000C, 4   # LSPC interrupt acknowledge: bit 2 clears a pending vblank interrupt
TITLE = 0xB43C          # the title screen (resets the stack)
TEST_SELECT = 0x75D4    # the developer menu (holding A on the title opened it in the original)
MENU_ROW = 19           # the row of "PRESS 1P OR 2P START" (columns 9-28), which the menu replaces
MENU_COLS = (6, 20)     # each option's cursor column; its text follows. Columns 6-34, centred like the title's text
CREDITS_ROW = 26        # "CREDITS nn" (columns 3-12), shown once a game is starting; TEST SELECT prints over it
CODE = [
    ("start-menu", START_MENU, f"""
        lea     menu_text(%pc),%a0
        bsr.w   print
        clr.w   -(%sp)                  | (sp): 0 = START GAME, 1 = DEVELOPER MENU
draw:   move.w  #0xA000,0x100102
        move.w  #{MENU_COLS[0] * 32 + MENU_ROW:#x},0x100100
        moveq   #0x5C,%d0               | the cursor (TEST SELECT's)
        tst.w   (%sp)
        beq.s   1f
        moveq   #0x20,%d0
1:      jsr     {PUT_CHAR:#x}
        move.w  #{MENU_COLS[1] * 32 + MENU_ROW:#x},0x100100
        moveq   #0x20,%d0
        tst.w   (%sp)
        beq.s   2f
        moveq   #0x5C,%d0
2:      jsr     {PUT_CHAR:#x}
wait:   jsr     {FRAME_WAIT:#x}         | (its credits display changes the font base: set again in print / draw)
        move.w  #0x4E0,0x100122
        move.b  0x10FD97,%d0            | P1's new presses: bits 0-3 up / down / left / right, 4 A
        moveq   #0x0F,%d1
        and.b   %d0,%d1
        beq.s   3f
        eori.w  #1,(%sp)                | any direction: the other option
        move.w  #0x60,%d0
        jsr     {SOUND:#x}
        bra.s   draw
3:      btst    #4,%d0
        bne.s   chosen
        btst    #5,%d0                  | B: back to "PRESS 1P OR 2P START"
        bne.s   back
        move.b  0x10FDAD,%d1            | Start / Select changes: bit 0 P1 Start, bit 2 P2 Start
        andi.b  #5,%d1
        beq.s   wait
chosen: lea     blank_text(%pc),%a0
        bsr.w   print
        tst.w   (%sp)+
        bne.s   dev
        move.w  #5,0x100190             | START GAME: what the hook replaced; on to jmp $F02
        rts
dev:    bsr.s   untitle
        jsr     {WAIT_AB_UP:#x}         | TEST SELECT takes a held A as a choice
        jmp     {TEST_SELECT:#x}        | (resets the stack itself)
back:   lea     blank_text(%pc),%a0
        bsr.s   print
        bsr.s   untitle
        jmp     {TITLE:#x}

untitle:                                | back to the title's state from the start that opened the menu, so
        move.b  #1,0x10FDAF             | leaving TEST SELECT returns to the title, not into a game
        clr.b   0x10FDB6
        clr.b   0x10FDB7
        clr.w   0x100000                | and undo what the game's start ($682) set: in play (P1, P2) and has
        clr.w   0x1000FC                | played, or the next Start would take a credit (CREDITS 03 -> 02)
        rts

print:  move.w  #0x4E0,0x100122         | the title's font (as the title loop sets it)
        jmp     {PRINT:#x}

menu_text:
        .byte   0x0A, {MENU_COLS[0]}, {MENU_ROW}
        .ascii  "{' ' * 29}"
        .byte   0, 0x0A, {MENU_COLS[0] + 1}, {MENU_ROW}
        .ascii  "START GAME"
        .byte   0, 0x0A, {MENU_COLS[1] + 1}, {MENU_ROW}
        .ascii  "DEVELOPER MENU"
        .byte   0, 0xFF
blank_text:
        .byte   0x0A, {MENU_COLS[0]}, {MENU_ROW}
        .ascii  "{' ' * 29}"
        .byte   0, 0x0A, 2, {CREDITS_ROW}
        .ascii  "{' ' * 12}"
        .byte   0, 0xFF
""", "the title's START GAME / DEVELOPER MENU choice (called from the start-menu hook)"),
    ("test-back", TEST_BACK, f"""
        move.w  %d0,-(%sp)              | the option: 1 GAME, 2 MOVE, 3 FIX, 5 ENDING
        jsr     0x7648                  | the chosen TEST SELECT option: returns on B, or when FIX / ENDING ends
        move.w  (%sp)+,%d0
        cmpi.w  #5,%d0
        bne.s   2f
        jmp     {ENDING_TITLE:#x}       | ENDING: a soft reset, to the title
2:      cmpi.w  #3,%d0
        bne.s   1f
        jsr     {CLEAR_FIX:#x}          | FIX: its pattern fills the screen
        bra.s   3f
1:      move.w  #{23 * 32 + 13:#x},%d0       | GAME / MOVE: only the part of their box (columns 16-31, rows 13-23)
        moveq   #23 - 13,%d2            | outside TEST SELECT's (7-22 x 11-18), which is drawn again over the
        moveq   #31 - 23,%d3            | rest; clearing the whole fix layer blanked the screen for a frame
        jsr     {CLEAR_RECT:#x}
        move.w  #{7 * 32 + 19:#x},%d0         | and below TEST SELECT's box from column 7: the box broke the title's
        moveq   #23 - 19,%d2            | VISCO GAMES (fix text, rows 20-22), so none of it stays
        moveq   #22 - 7,%d3
        jsr     {CLEAR_RECT:#x}
3:      jmp     {TEST_SELECT:#x}
""", "TEST SELECT again after one of its options returns (called from the test-back hook)"),
    ("b-release", B_RELEASE, f"""
        jsr     {SOUND:#x}              | what the hook replaced (d0 is saved around it)
        jsr     {WAIT_AB_UP:#x}
        move.w  #{IRQ_VBLANK:#x},{IRQ_ACK:#x}   | drop the vblank interrupt that came due while the menu waited
        rts                             | (see menu-a-release)
""", "B in the developer menus waits for its release (called from the menu-b-release hook)"),
    ("a-release", A_RELEASE, f"""
        jsr     {WAIT_AB_UP:#x}         | what the hook replaced: wait for A to be let go
        move.w  #{IRQ_VBLANK:#x},{IRQ_ACK:#x}   | then drop the vblank interrupt that came due while the menu waited,
        rts                             | so it isn't taken mid-picture when interrupts come back on
""", "A in the developer menus: no stale vblank afterwards (called from the menu-a-release hook)"),
    ("mode-redraw", MODE_REDRAW, f"""
        cmpi.w  #-1,%d1                 | back from a sub-menu on B?
        beq.s   back
        lea     0x745A,%a0              | no: what the hook replaced (the main list's box, drawn on return)
        rts
back:   move.w  #{21 * 32 + 9:#x},%d0        | clear the part of the sub-menus' boxes outside the main list's (5-20 x
        moveq   #22 - 9,%d2             | 8-19): POWER, ENEMY and GAME are columns 18-29 x rows 9-20 or 9-18,
        moveq   #30 - 21,%d3            | OPTION 15-30 x 9-22
        jsr     {CLEAR_RECT:#x}
        move.w  #{15 * 32 + 20:#x},%d0
        moveq   #22 - 20,%d2
        moveq   #20 - 15,%d3
        jsr     {CLEAR_RECT:#x}
        lea     main_tiles(%pc),%a1     | and put back the part of the main list they covered (columns 15-20 x
        move.w  #{0x7002 + 15 * 32 + 9:#x},%d0  | rows 9-19): its tiles never change, the cursor being in column 7
        moveq   #20 - 15,%d3
1:      move.w  %d0,%d1
        moveq   #19 - 9,%d2
2:      move.w  %d1,0x3C0000
        move.w  (%a1)+,0x3C0002
        addq.w  #1,%d1
        dbf     %d2,2b
        add.w   #32,%d0
        dbf     %d3,1b
        move.w  #{0x7002 + 7 * 32 + 10:#x},%d0  | the old cursor (column 7, rows 10-16): blank
        moveq   #16 - 10,%d2
3:      move.w  %d0,0x3C0000
        move.w  #0xF420,0x3C0002
        addq.w  #1,%d0
        dbf     %d2,3b
        lea     0x745A,%a0              | the menu routine's state for the main list (what $34E2 sets up before
        jsr     0x3480                  | drawing)
        addq.l  #4,%sp
        jmp     0x722A                  | on to the main list's choice, without drawing it again

main_tiles:                             | the main list's columns 15-20, rows 9-19 (read from VRAM)
        .word   0xD443,0xF445,0xF445,0xF449,0xF444,0xF420,0xF420,0xF453,0xF420,0xF420,0xF467
        .word   0xD454,0xF456,0xF456,0xF44F,0xF445,0xF420,0xF420,0xF445,0xF420,0xF420,0xF467
        .word   0xF420,0xF445,0xF445,0xF44E,0xF420,0xF420,0xF420,0xF454,0xF420,0xF420,0xF467
        .word   0xF420,0xF44C,0xF44C,0xF420,0xF420,0xF420,0xF420,0xF420,0xF420,0xF420,0xF467
        .word   0xF420,0xF420,0xF420,0xF420,0xF420,0xF420,0xF420,0xF420,0xF420,0xF420,0xF467
        .word   0xF465,0xF465,0xF465,0xF465,0xF465,0xF465,0xF465,0xF465,0xF465,0xF465,0xF468
""", "GAME MODE SELECT's main list, repaired on a return from a sub-menu (called from the mode-redraw hook)"),
    ("mode-open", MODE_OPEN, """
        moveq   #0,%d1                  | not a return from a sub-menu (see mode-redraw)
        lea     0x7418,%a0              | what the hook replaced: the help box
        rts
""", "GAME MODE SELECT opening (called from the mode-open hook)"),
    ("stage1-direct", STAGE1_DIRECT, """
        tst.w   0x100000                | P1 / P2 in play: started from the title
        bne.s   1f
        rts                             | no: stage select's stage 1, so no MODE SELECT
1:      jmp     0xC5BC                  | what the hook replaced
""", "MODE SELECT only for a game started from the title (called from the stage1-direct hook)"),
    ("ending-title", ENDING_TITLE, f"""
        jmp     0x1B70                  | the game's soft reset (GAME MODE SELECT's SOFT RESET): VISCO logo, then
                                        | the title. Going straight to the title ($B43C), as the original did,
                                        | left the ending's white backdrop ($0FFF) and a column of its sprites
""", "after TEST SELECT's ENDING, a soft reset (called from test-back)"),
    ("clear-rect", CLEAR_RECT, """
        movem.l %d0-%d3,-(%sp)          | blank fix tiles ($00FF) in a rectangle: d0 = top left (column * 32 + row,
                                        | the game's text coordinates: a box ($34E2) x0, y0, x1, y1 covers columns
                                        | x0 to x1 - 1 and rows y0 to y1 - 1),
1:      move.w  %d0,%d1                 | d2 = rows - 1, d3 = columns - 1
        add.w   #0x7002,%d1             | (the fix map, as the game's text routine at $398C addresses it)
        move.w  %d2,-(%sp)
2:      move.w  %d1,0x3C0000
        move.w  #0x00FF,0x3C0002
        addq.w  #1,%d1
        dbf     %d2,2b
        move.w  (%sp)+,%d2
        add.w   #32,%d0
        dbf     %d3,1b
        movem.l (%sp)+,%d0-%d3
        rts
""", "clear a rectangle of the fix layer"),
]
AS, LD, OBJCOPY = "m68k-neogeo-elf-as", "m68k-neogeo-elf-ld", "m68k-neogeo-elf-objcopy"


def crc(data):
    return "%08x" % (zlib.crc32(data) & 0xFFFFFFFF)


def swap(data):
    """The 68000's view of a byte-swapped program ROM file (and back: swapping is its own inverse)."""
    b = bytearray(data)
    b[0::2], b[1::2] = b[1::2], b[0::2]
    return bytes(b)


def read_original():
    if not os.path.exists(ORIGINAL):
        sys.exit("%s is missing: put your Andro Dunos MAME set (androdun.zip) there" % ORIGINAL)
    by_crc = {}
    with zipfile.ZipFile(ORIGINAL) as z:
        for n in z.namelist():
            d = z.read(n)
            by_crc[crc(d)] = d
    files = {}
    for name, (size, want) in FILES.items():
        if want not in by_crc:
            sys.exit("%s: no file matches %s (crc32 %s) - a different version of the game?" % (ORIGINAL, name, want))
        files[name] = by_crc[want]
    return files


def assemble(source, origin):
    """68000 assembly -> bytes, linked to run at origin."""
    with tempfile.TemporaryDirectory() as d:
        s, o, e, b = (os.path.join(d, n) for n in ("a.s", "a.o", "a.elf", "a.bin"))
        open(s, "w").write(source + "\n")
        subprocess.run([AS, "-m68000", "-o", o, s], check=True)
        subprocess.run([LD, "-e", "0", "-Ttext=0x%X" % origin, "-o", e, o], check=True)
        subprocess.run([OBJCOPY, "-O", "binary", "-j", ".text", e, b], check=True)
        return open(b, "rb").read()


def apply(prog, only=None, skip=()):
    p = bytearray(swap(prog))
    for name, addr, source, why in CODE:
        if (only and name != only) or name in skip:
            continue
        code = assemble(source, addr)
        if any(p[addr:addr + len(code)]) or not 0x33064 <= addr <= addr + len(code) <= 0x33FF2:
            sys.exit("code %s: $%06X-$%06X isn't in the free zeros" % (name, addr, addr + len(code)))
        p[addr:addr + len(code)] = code
        print("  %-10s $%06X  %d bytes: %s" % (name, addr, len(code), why))
    for name, addr, old, new, why in PATCHES:
        if (only and name != only) or name in skip:
            continue
        old, new = bytes.fromhex(old.replace(" ", "")), bytes.fromhex(new.replace(" ", ""))
        assert len(old) == len(new), name
        if p[addr:addr + len(old)] != old:
            sys.exit("patch %s: expected %s at $%06X, found %s" % (name, old.hex(), addr, p[addr:addr + len(old)].hex()))
        p[addr:addr + len(new)] = new
        print("  %-10s $%06X  %s" % (name, addr, why.split(".")[0]))
    return swap(p)


def softlist_entry(files):
    """MAME's software-list entry for androdun, from the installed MAME's hash/neogeo.xml, with the new checksums."""
    candidates = glob.glob("/opt/homebrew/share/mame/hash/neogeo.xml") + \
        glob.glob("/opt/homebrew/Cellar/mame/*/share/mame/hash/neogeo.xml") + \
        glob.glob("/usr/share/games/mame/hash/neogeo.xml") + glob.glob("/usr/local/share/mame/hash/neogeo.xml")
    if not candidates:
        sys.exit("MAME's hash/neogeo.xml not found")
    xml = open(candidates[0], encoding="utf-8").read()
    m = re.search(r'\t<software name="%s">.*?</software>' % GAME, xml, re.S)
    entry = m.group(0)
    entry = re.sub(r"<description>(.*?)</description>", r"<description>\1 (Dev Menu hack)</description>", entry)
    for name, data in files.items():
        entry, n = re.subn(r'(name="%s"[^>]*crc=")[0-9a-f]+(" sha1=")[0-9a-f]+' % re.escape(name),
                           lambda m: m.group(1) + crc(data) + m.group(2) + hashlib.sha1(data).hexdigest(), entry)
        assert n == 1, name
    return ('<?xml version="1.0"?>\n<!DOCTYPE softwarelist SYSTEM "softwarelist.dtd">\n'
            '<softwarelist name="neogeo" description="Neo-Geo cartridges">\n%s\n</softwarelist>\n' % entry)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only", help="just this patch")
    ap.add_argument("--skip", action="append", default=[], help="leave this patch out (repeatable)")
    args = ap.parse_args()
    files = read_original()
    files["049-p1.p1"] = apply(files["049-p1.p1"], args.only, args.skip)
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    with zipfile.ZipFile(os.path.join(OUT, GAME + ".zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for name in FILES:
            z.writestr(name, files[name])
    open(os.path.join(OUT, "neogeo.xml"), "w", encoding="utf-8").write(softlist_entry(files))
    print("Built build/aes/%s.zip (049-p1.p1 crc32 %s)" % (GAME, crc(files["049-p1.p1"])))


if __name__ == "__main__":
    main()
