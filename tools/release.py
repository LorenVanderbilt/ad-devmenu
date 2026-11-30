#!/usr/bin/env python3
"""Make the release files from the last build: the web patcher, xdelta patches, and ready-to-copy packages.

    python3 tools/release.py [--name ad-devmenu-1.1] [--version "1.1"] [--publish]

Run tools/build.py first. Everything goes in dist/<name>/ (git-ignored):

    patcher/              the web patcher for this game alone (../neogeo-patcher's page with this release's data): a
                          player drops in their own androdun.zip (or Darksoft-style folder), picks a system and
                          downloads a ready package with its README. Patching happens in their browser.
    <name>_patch_kit.zip  the download for players (ngpatcher.kit): the patcher as one offline HTML file, a README,
                          and "patch by hand/": xdelta patches for the MAME set's files and a Darksoft-style folder's,
                          with how to apply them. No game data: shareable.
    private/<system>/     each package the patcher makes, ready-patched, for testing on your own devices only -
                          they hold game data. The same layout and README the patcher's download has.

The packages are defined once, in packages(): release.py builds private/ from that list and writes the same list
into patchdata.js for the patcher, so the two can't drift apart. Ported from The Irritating Maze Plus's release tool
(../tim-plus); the differences: two program ROM files (049-p1 + p2, end to end in the Darksoft-style prom - the
patcher's prom.files), one V ROM, the game's own drivers everywhere (nothing special about its cabinet).
"""
import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(ROOT), "neogeo-patcher", "tools"))
import ngpatcher    # the shared web patcher's repo, next to this one: its page, and where its data goes

GAME_ID = "ad-devmenu"               # the shared patcher's id for this game (games.js, ?game=)
NAME = "Andro Dunos Dev Menu"
ORIGINAL = os.path.join(ROOT, "roms", "androdun.zip")
BUILT = os.path.join(ROOT, "build", "aes", "androdun.zip")
BUILT_LIST = os.path.join(ROOT, "build", "aes", "neogeo.xml")   # MAME's software list entry for the built files
GAME_FILES = ["049-p1.p1", "049-p2.p2", "049-s1.s1", "049-m1.m1", "049-v1.v1", "049-c1.c1", "049-c2.c2"]
ORIGINAL_FILES = {  # the files the patches apply to (size, CRC32, SHA-1): MAME 0.289's androdun
    "049-p1.p1": (524288, "3b857da2", "4dd86c739944696c16c3cdd85935d6dfa9fdc276"),
    "049-p2.p2": (524288, "2f062209", "991cf3e3677929b2cc0b2787b0c7b6ad3700f618"),
    "049-s1.s1": (131072, "6349de5d", "bcc44b9576d7bedd9a39294530bb66f707690c72"),
    "049-m1.m1": (131072, "edd2acf4", "c4ee6ba834d54b9fc5a854dbc41a05877e090371"),
    "049-v1.v1": (1048576, "ce43cb89", "47f82e077abb6efc6b1b0490412ae147d5d2acef"),
    "049-c1.c1": (1048576, "7ace6db3", "c41cc9de8c0788dcc49ca494fd3bb3124062d9dd"),
    "049-c2.c2": (1048576, "b17024f7", "fcf7efae48fcdccaf5255c145de414fb246128f0"),
}
DARK = {            # the Darksoft-style folder's files from the MAME set's (the patcher reads this too)
    "prom": {"files": ["049-p1.p1", "049-p2.p2"], "swap": False},  # p1 + p2 end to end: the 1 MB the 68000 sees
    "srom": "049-s1.s1",
    "m1rom": "049-m1.m1",
    "crom": [["049-c1.c1", "049-c2.c2"]],                       # each pair interleaved a word at a time
    "vrom": [["049-v1.v1", 0]],                                  # ADPCM-A only
    "vromSize": 0x100000,
    "fpga": "13",   # as Blue's Journey's; the value's meaning isn't documented - unverified for this game
}
BACKBIT_FOLDER = NAME               # the cart's menu shows the folder's name
FBNEO_NAME = "addevmenu"            # the RomData set's zip and .dat
FBNEO_DRIVER = "androdun"           # the game's own FBNeo driver: a plain cartridge, the usual BIOS list
FBNEO_TYPES = {"049-p1.p1": "1, BRF_ESS, BRF_PRG", "049-p2.p2": "1, BRF_ESS, BRF_PRG", "049-s1.s1": "2, BRF_GRA",
               "049-c1.c1": "3, BRF_GRA", "049-c2.c2": "3, BRF_GRA", "049-m1.m1": "4, BRF_ESS, BRF_PRG",
               "049-v1.v1": "5, BRF_SND"}
                                    # each file's ROM type, in the driver's order (the RetroArch core's RomData
                                    # parser drops a line without one). 049-v1 is ADPCM-A (MAME: ymsnd:adpcma)
POCKET_FOLDER = "addevmenu"         # in Assets/ng/common/: its own name, so an original androdun folder stays
POCKET_JSON = {                     # Mazamars312's Neo Geo core: the same shape as The Irritating Maze Plus's (no
    "instance": {                   # ADPCM-B, so no memory writes - those only set the sound ROMs up). Not checked
        "magic": "APF_VER_1",       # against the core's own Andro Dunos instance file yet.
        "variant_select": {"id": 777, "select": False},
        "data_path": POCKET_FOLDER,
        "data_slots": [{"id": 3, "filename": "srom"}, {"id": 4, "filename": "prom"}, {"id": 5, "filename": "crom0"},
                       {"id": 6, "filename": "m1rom"}, {"id": 7, "filename": "vroma0"}],
        "memory_writes": [],
    }
}
MERGE_GAP = 32                      # patch runs closer than this are stored as one


MENUS = [   # what the developer menus do: the players' READMEs and the patch kit's (worked out from the code)
    "  On the title screen, press Start: START GAME plays the game as usual, DEVELOPER MENU opens",
    "  TEST SELECT. Left / right to pick, A or Start to choose, B to go back.",
    "",
    "  TEST SELECT (up / down to pick, A to choose, B to go back a step)",
    "    GAME          Stage select: starts a normal game at the stage you pick (1-8).",
    "    MOVE          Stage select for a test run: the chosen stage without its scrolling scenery,",
    "                  so mostly one big enemy on its own (stage 3: its boss, the brain). Not always",
    "                  the stage's boss; colours can be wrong, and some picks show nothing.",
    "    FIX           The game's text graphics, 256 tiles at a time. Down / Up page; B leaves.",
    "    (unnamed)     Starts stage 2 at its end: straight into its final boss.",
    "    ENDING        The staff roll, then a soft reset to the logo and title.",
    "",
    "  GAME MODE SELECT (in a game, press Start; B goes back a step, and closes it)",
    "    POWER LEVEL   Sets both players' weapons: NORMAL to the level picked (1-7), FINTREL, HOMING",
    "                  and ROLLING to the same but no higher than 5.",
    "    ENEMY LEVEL   Sets both players' rank, the game's hidden difficulty score (below).",
    "    SUB OPTION    MUTEKI: invincibility, on or off.",
    "                  ATARI: nothing (nothing in the game reads it).",
    "                  SOUND RESET: restarts the sound system and the current music.",
    "                  PAUSE C.PAD: player 2's C button then freezes the game; press it again to",
    "                  carry on.",
    "                  DEMO WRITE!: records your play into the attract demo's data, which is in ROM:",
    "                  it only worked on Visco's development hardware. Nothing is saved here.",
    "    GAME MODE     Difficulty: EASY, NORMAL, HARD or VERY HARD!.",
    "    SOFT RESET    Restarts the game.",
    "    ......        Nothing.",
    "",
    "  Rank rises as you collect power-ups and by 2 for each stage cleared, and drops by 4 when you",
    "  die. The game turns it into an enemy level from 0 to 39: the higher player's rank halved, plus 4",
    "  on HARD or 8 on VERY HARD, at least twice the stages cleared (up to 7), capped at 39 (EASY skips",
    "  the \"at least\"). The number at the top right of the screen during play is that enemy level.",
    "",
    "  Both work on the home console (AES) and the arcade (MVS). On the arcade, insert a coin before",
    "  Start on the title screen; going to the developer menu uses that credit."
]
CREDIT = ["  The developer mode was found by Sudden Desu (@suddendesu on x.com). I don't take credit for this",
          "  finding: I just wanted to make it accessible to everyone with this romhack."]


def readme(system, version, contents, steps, trouble, private=False):
    """A package's README.txt: what it is, what's in it, where it goes, what to do if it doesn't work."""
    rule = "=" * 70
    lines = ["%s - %s - %s" % (NAME, version, system), rule, "",
             "Andro Dunos Dev Menu switches on the developer menus left hidden in Andro Dunos (Visco, 1992), the",
             "Neo Geo shooter: a stage select, test modes, the ending, and options in the middle of a game. Press",
             "Start on the title screen (or during the attract demo) to choose between the game and the developer",
             "menu.",
             "",
             ("These files were patched for testing on your own devices. They contain the game's data: don't share"
              " them." if private else
              "This package was made from your own copy of the game, in your browser. It contains the game's data:"
              " please don't share it - point people to the patcher instead."), "",
             "CREDIT", ""] + CREDIT + ["", "WHAT'S IN IT", ""]
    lines += ["  %s" % c for c in contents]
    lines += ["", "HOW TO PLAY IT", ""]
    for i, step in enumerate(steps):                    # (a step's later lines: a command, a note, under it)
        first, *more = step.split("\n")
        lines += ["  %d. %s" % (i + 1, first)] + ["     " + m for m in more]
    lines += ["", "THE DEVELOPER MENUS", ""] + MENUS
    lines += ["", "IF SOMETHING'S WRONG", ""]
    lines += ["  - %s" % t for t in trouble]
    lines += ["", "Found a problem? Please report it on the %s page, with a screenshot if you can." % NAME, "",
              "Andro Dunos (c) 1992 Visco. %s is an unofficial fan project by Loren Vanderbilt III, not affiliated"
              " with or endorsed by Visco or SNK. The developer mode was found by Sudden Desu (@suddendesu on x.com)." % NAME,
              ""]
    return "\n".join(_wrap(l) for l in lines)


def _wrap(line, width=100):
    """Hard-wrap one README line, keeping its indent on the continuation lines."""
    if len(line) <= width:
        return line
    body = line.lstrip()
    indent = " " * (len(line) - len(body))
    lead = indent + ("   " if body[:2] in ("- ",) or body[:1].isdigit() else "")
    out, cur = [], indent
    for word in body.split(" "):
        if len(cur) + len(word) + 1 > width and cur.strip():
            out.append(cur.rstrip())
            cur = lead
        cur += word + " "
    out.append(cur.rstrip())
    return "\n".join(out)


def packages(version, private=False):
    """Every system's package: {id, label, note, download, entries: [[path, kind, arg]], next: [steps]}.
    kind "file": a MAME file (by its name); "darksoft": a Darksoft-style file (prom, crom0 ...); "zip": a zip of
    the MAME files named in arg; "text": arg itself; "list": MAME's software list entry; "dat": the FBNeo RomData file."""
    def pkg(id_, label, note, download, entries, system, contents, steps, trouble):
        entries = entries + [["README.txt", "text", readme(system, version, contents, steps, trouble, private)]]
        return {"id": id_, "label": label, "note": note, "download": download, "entries": entries, "next": steps}

    dark = ["prom", "srom", "m1rom", "crom0", "vroma0", "fpga"]
    fb = FBNEO_NAME
    return [
        pkg("retroarch", "RetroArch", "FinalBurn Neo core: Android, PC, Mac, handhelds",
            "AndroDunosDevMenu-RetroArch.zip",
            [["%s.zip" % fb, "zip", GAME_FILES], ["%s.dat" % fb, "dat", None]],
            "RetroArch (FinalBurn Neo)",
            ["%s.zip  the patched game" % fb,
             "%s.dat  tells FinalBurn Neo how to run it - keep it next to %s.zip" % (fb, fb),
             "README.txt     this file"],
            ["Copy %s.zip and %s.dat into the folder with your other Neo Geo games, side by side. The Neo Geo"
             " BIOS, neogeo.zip, needs to be in that folder or in RetroArch's system folder." % (fb, fb),
             "In RetroArch, choose Load Content, pick %s.zip and the core \"Arcade (FinalBurn Neo)\". It starts as"
             " an arcade MVS: insert a coin, then Start." % fb,
             "For the home console: Quick Menu > Core Options, set the BIOS to an AES BIOS, or a Universe BIOS with"
             " its mode on AES. Then Quick Menu > Restart."],
            ["\"Error loading bios!\" / \"Failed initializing driver\": the BIOS chosen in the core options isn't in"
             " your neogeo.zip. Choose another (RetroArch's log lists the ones it found).",
             "\"Romset is unknown\": %s.dat isn't in the same folder as %s.zip, or the FinalBurn Neo core is older"
             " than mid-2024. Update it with Online Updater > Update Installed Cores." % (fb, fb),
             "Tested on a Retroid Pocket (RetroArch, FinalBurn Neo)."]),
        pkg("mame", "MAME", "On a computer: Windows, Mac, Linux",
            "AndroDunosDevMenu-MAME.zip",
            [["addevmenu/androdun.zip", "zip", GAME_FILES], ["addevmenu/neogeo.xml", "list", None]],
            "MAME",
            ["addevmenu/androdun.zip  the patched game",
             "addevmenu/neogeo.xml    MAME's list entry for it, so MAME accepts the patched files",
             "README.txt              this file"],
            ["Put the addevmenu folder somewhere handy, for example next to your MAME roms folder.",
             "Open a terminal (Command Prompt on Windows) in the folder that holds addevmenu, and run MAME as the Neo"
             " Geo home console, giving the path of your roms folder (the one with your Neo Geo BIOS files: neogeo.zip,"
             " and aes.zip for the home console):\n"
             "  mame aes -hash addevmenu -rompath \"addevmenu;C:\\path\\to\\your\\roms\" -cart androdun\n"
             "On a Mac or Linux the path looks like \"addevmenu;/Users/you/mame/roms\".",
             "Or as an arcade MVS (coin with 5, start with 1):\n"
             "  mame ng_mv4f -hash addevmenu -rompath \"addevmenu;C:\\path\\to\\your\\roms\" -cart1 androdun"],
            ["\"mame androdun\" plays your original game, not this one: use the commands above.",
             "\"not found\" or wrong checksums: MAME isn't reading addevmenu/neogeo.xml. Check -hash points at the"
             " addevmenu folder.",
             "Tested with MAME 0.289."]),
        pkg("backbit", "BackBit Platinum", "A real Neo Geo, with the BackBit flash cart",
            "AndroDunosDevMenu-BackBit.zip",
            [["%s/%s" % (BACKBIT_FOLDER, n), "file", n] for n in GAME_FILES],
            "BackBit Platinum MVS",
            ["%s/  the game's files, ready for the cart" % BACKBIT_FOLDER,
             "README.txt  this file"],
            ["Copy the \"%s\" folder into the NeoGeo folder on the cart's SD card. Putting it inside a genre"
             " folder is fine." % BACKBIT_FOLDER,
             "In the cart's menu, set Arcade Mode to AES for the home console, or leave it on MVS for the arcade.",
             "Choose %s from the cart's menu." % BACKBIT_FOLDER],
            ["Copying from a Mac adds hidden \"._\" files the cart can pick up by mistake. Eject the card properly,"
             " or run dot_clean on the folder first.",
             "Tested on a BackBit Platinum MVS in AES mode."]),
        pkg("mister", "MiSTer", "The NeoGeo core, Darksoft-style folder",
            "AndroDunosDevMenu-MiSTer.zip",
            [["androdun/%s" % n, "darksoft", n] for n in dark],
            "MiSTer (NeoGeo core)",
            ["androdun/    the patched game in the Darksoft-style layout the NeoGeo core reads",
             "README.txt   this file"],
            ["If you already have Andro Dunos in games/NeoGeo/androdun, move it somewhere else first: this folder"
             " takes its place.",
             "Copy the androdun folder into games/NeoGeo/ on the MiSTer's SD card.",
             "Load it in the NeoGeo core and set the system type to AES in the core's menu (MVS works too)."],
            ["Not tested on a MiSTer yet: it should work, but please report how it goes."]),
        pkg("pocket", "Analogue Pocket", "Mazamars312's Neo Geo core",
            "AndroDunosDevMenu-AnaloguePocket.zip",
            [["Assets/ng/common/%s/%s" % (POCKET_FOLDER, n), "darksoft", n] for n in dark if n != "fpga"]
            + [["Assets/ng/Mazamars312.NeoGeo/%s.json" % NAME, "text", json.dumps(POCKET_JSON, indent=4) + "\n"]],
            "Analogue Pocket (Mazamars312's Neo Geo core)",
            ["Assets/ng/common/%s/  the patched game (Darksoft-style files)" % POCKET_FOLDER,
             "Assets/ng/Mazamars312.NeoGeo/%s.json  tells the core where the game is" % NAME,
             "README.txt  this file",
             "Your original Andro Dunos (Assets/ng/common/androdun) is left as it is."],
            ["Set up Mazamars312's Neo Geo core first if you haven't: its BIOS files go in Assets/ng/common/.",
             "Copy the Assets folder onto the root of the Pocket's SD card. It merges with the Assets folder"
             " already there.",
             "On the Pocket, open the Neo Geo core and choose %s." % NAME,
             "For the home console: press the Home button, then Core Settings > MVS/AES, and choose AES. The core"
             " restarts."],
            ["The game doesn't appear: check the .json file is in Assets/ng/Mazamars312.NeoGeo/ and the game's"
             " files in Assets/ng/common/%s/." % POCKET_FOLDER,
             "Not tested on a Pocket yet: it should work, but please report how it goes."]),
    ]


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def crc(data):
    return "%08x" % (zlib.crc32(data) & 0xFFFFFFFF)


def darksoft(files):
    """The Darksoft-style folder's files from a MAME set's (DARK): {name: bytes}."""
    def interleave(a, b):
        return b"".join(a[i:i + 2] + b[i:i + 2] for i in range(0, len(a), 2))
    p = b"".join(files[n] for n in DARK["prom"]["files"])
    if DARK["prom"]["swap"]:
        p = p[len(p) // 2:] + p[:len(p) // 2]
    vrom = bytearray(DARK["vromSize"])
    for name, at in DARK["vrom"]:
        vrom[at:at + len(files[name])] = files[name]
    return {
        "prom": p,
        "srom": files[DARK["srom"]],
        "m1rom": files[DARK["m1rom"]],
        "crom0": b"".join(interleave(files[a], files[b]) for a, b in DARK["crom"]),
        "vroma0": bytes(vrom),
        "fpga": DARK["fpga"].encode(),
    }


def xdelta(old, new, out, work):
    """Write an xdelta patch from old to new (bytes) at out, and check it applies."""
    a, b, back = (os.path.join(work, n) for n in ("old", "new", "back"))
    open(a, "wb").write(old)
    open(b, "wb").write(new)
    subprocess.run(["xdelta3", "-e", "-9", "-f", "-s", a, b, out], check=True)
    subprocess.run(["xdelta3", "-d", "-f", "-s", a, out, back], check=True)
    assert open(back, "rb").read() == new, "%s doesn't apply" % out


def write_zip(path, files):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)


def zip_bytes(files):
    path = os.path.join(ROOT, "dist", ".zip_tmp")
    write_zip(path, files)
    data = open(path, "rb").read()
    os.remove(path)
    return data


def fbneo_dat(files):
    """FBNeo's RomData file for the built files: run under FBNEO_DRIVER, from FBNEO_NAME.zip."""
    lines = ["// %s: Final Burn Neo RomData (load %s.zip, this file next to it)" % (NAME, FBNEO_NAME),
             "ZipName:  " + FBNEO_NAME, "DrvName:  " + FBNEO_DRIVER, "FullName: \"%s\"" % NAME]
    lines.append("")
    lines += ["%-12s 0x%06x, 0x%08x, %s" % (n + ",", len(files[n]), zlib.crc32(files[n]), FBNEO_TYPES[n])
              for n in FBNEO_TYPES]           # (in the driver's order)
    return "\n".join(lines) + "\n"


def runs(old, new):
    """Where new differs from old (or runs past its end), as [offset, length] runs merged across small gaps."""
    def same(a, b):
        return b <= len(old) and old[a:b] == new[a:b]
    out, i, n, step = [], 0, len(new), 64
    while i < n:
        j = min(i + step, n)
        if same(i, j):
            i = j
            continue
        s = i
        while s < len(old) and old[s] == new[s]:
            s += 1
        e = j
        while e < n and not same(e, min(e + step, n)):
            e = min(e + step, n)
        while e > s and e <= len(old) and old[e - 1] == new[e - 1]:
            e -= 1
        if out and s - (out[-1][0] + out[-1][1]) < MERGE_GAP:
            out[-1][1] = e - out[-1][0]
        else:
            out.append([s, e - s])
        i = max(e, j)
    return out


def patch_data(original, built, version, packages_list):
    """patchdata.js for the web patcher: the original files' checksums (MAME and Darksoft names), each patched
    file's runs (their bytes deflated together, from the file's "at" in that blob), the Darksoft layout, the texts
    the packages need, and the packages."""
    blob, files = bytearray(), {}
    for name in GAME_FILES:
        new, rs = built[name], runs(original[name], built[name])
        files[name] = {"size": len(new), "crc32": crc(new), "runs": rs, "at": len(blob)}
        for off, length in rs:
            blob += new[off:off + length]
        back = bytearray(original[name][:len(new)].ljust(len(new), b"\0"))     # (rebuilt the patcher's way)
        at = files[name]["at"]
        for off, length in rs:
            back[off:off + length] = blob[at:at + length]
            at += length
        assert bytes(back) == new, "runs of %s don't rebuild it" % name
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    packed = comp.compress(bytes(blob)) + comp.flush()
    data = {
        "version": version,
        "order": GAME_FILES,
        "source": {n: {"size": len(original[n]), "crc32": crc(original[n])} for n in GAME_FILES},
        "darksource": {n: {"size": len(d), "crc32": crc(d)} for n, d in darksoft(original).items()},
        "dark": DARK,
        "target": files,
        "blobSize": len(blob),
        "texts": {"dat": fbneo_dat(built), "list": open(BUILT_LIST).read()},
        "packages": packages_list,
        "blob": base64.b64encode(packed).decode(),
    }
    return ngpatcher.patchdata_js(GAME_ID, data)


def build_package(pkg, built, dark_built, texts):
    """The files a package holds: {path: bytes} (the same thing the web patcher builds)."""
    out = {}
    for path, kind, arg in pkg["entries"]:
        if kind == "file":
            out[path] = built[arg]
        elif kind == "darksoft":
            out[path] = dark_built[arg]
        elif kind == "zip":
            out[path] = zip_bytes({n: built[n] for n in arg})
        elif kind in ("dat", "list"):
            out[path] = texts[kind].encode()
        else:
            out[path] = arg.encode()
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--name", default="ad-devmenu-1.1")
    ap.add_argument("--version", default="1.1")
    ap.add_argument("--publish", action="store_true", help="also write this release's data into ../neogeo-patcher "
                    "(games/%s/patchdata.js), the live page's - only for a release going out" % GAME_ID)
    args = ap.parse_args()
    if not shutil.which("xdelta3"):
        sys.exit("xdelta3 not found (brew install xdelta)")
    original = {n: zipfile.ZipFile(ORIGINAL).read(n) for n in GAME_FILES}
    built = {n: zipfile.ZipFile(BUILT).read(n) for n in GAME_FILES}
    for name, (size, crc32, want) in ORIGINAL_FILES.items():
        if sha1(original[name]) != want or len(original[name]) != size or crc(original[name]) != crc32:
            sys.exit("roms/androdun.zip: %s isn't the expected file" % name)
    dark_original, dark_built = darksoft(original), darksoft(built)
    texts = {"dat": fbneo_dat(built), "list": open(BUILT_LIST).read()}

    out = os.path.join(ROOT, "dist", args.name)
    shutil.rmtree(out, ignore_errors=True)
    work = os.path.join(out, "_work")
    os.makedirs(work)

    patches, checksums = {}, ["MAME set (androdun.zip):"]
    for sets, folder in ((zip(GAME_FILES, (original[n] for n in GAME_FILES), (built[n] for n in GAME_FILES)), "mame"),
                         (((n, dark_original[n], dark_built[n]) for n in dark_original), "darksoft")):
        if folder == "darksoft":
            checksums.append("\nDarksoft-style folder (prom = 049-p1.p1 + 049-p2.p2):")
        for name, old, new in sets:
            checksums.append("  %-12s %8d bytes  crc32 %s  sha1 %s" % (name, len(old), crc(old), sha1(old)))
            if old != new:
                path = os.path.join(work, "patch")
                xdelta(old, new, path, work)
                patches["%s/%s.xdelta" % (folder, name)] = open(path, "rb").read()
    patches["fbneo/%s.dat" % FBNEO_NAME] = texts["dat"]
    patches["mame/neogeo.xml"] = texts["list"]
    patches["README.txt"] = XDELTA_README % {"version": args.version, "name": NAME, "fb": FBNEO_NAME}
    patches["CHECKSUMS.txt"] = "\n".join(checksums) + "\n"

    for pkg in packages(args.version, private=True):       # private/<system>/: unpacked, ready to copy
        for path, data in build_package(pkg, built, dark_built, texts).items():
            dest = os.path.join(out, "private", pkg["id"], path)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            open(dest, "wb").write(data)

    web = os.path.join(out, "patcher")
    js = patch_data(original, built, args.version, packages(args.version))
    ngpatcher.page_copy(GAME_ID, js, web)
    write_zip(os.path.join(out, "%s_patch_kit.zip" % args.name),
              ngpatcher.kit(GAME_ID, js, args.version, packages(args.version), patches,
                            ["CREDIT", ""] + CREDIT + ["", "THE DEVELOPER MENUS", ""] + MENUS + [""]))
    if args.publish:
        print("published: %s" % ngpatcher.publish(GAME_ID, js))
    shutil.rmtree(work)

    for path, _, names in sorted(os.walk(out)):
        for n in sorted(names):
            p = os.path.join(path, n)
            print("%9d  %s" % (os.path.getsize(p), os.path.relpath(p, ROOT)))


XDELTA_README = """%(name)s - %(version)s - patches
======================================================================

The easy way: the patcher, the .html file one folder up (or online, linked in that folder's README). Drop in
your androdun.zip, pick your system and download a ready package. These patches are for doing it by hand.

You need the MAME ROM set androdun (Andro Dunos, NGM-049 ~ NGH-049). Check your files match the checksums in
CHECKSUMS.txt before patching. Only the program ROM changes (049-p1.p1).

MAME set (MAME, RetroArch, most emulators)
  1. Unzip androdun.zip into a folder.
  2. Apply mame/049-p1.p1.xdelta to 049-p1.p1 with an xdelta patcher (Delta Patcher, or
     xdelta3 -d -s 049-p1.p1 049-p1.p1.xdelta 049-p1.p1.new and then replace the original with the .new file).
  3. Zip the files back up as androdun.zip.
  MAME: put the patched androdun.zip in a folder of its own (addevmenu) with mame/neogeo.xml from this zip, and
  run (with the folder's path) the home console:
      mame aes -hash addevmenu -rompath "addevmenu;roms" -cart androdun
  or an arcade MVS:
      mame ng_mv4f -hash addevmenu -rompath "addevmenu;roms" -cart1 androdun
  (roms being where your neogeo.zip / aes.zip BIOS files are).

RetroArch, Final Burn Neo core
  Patch the MAME set's files as above, but zip them as %(fb)s.zip instead, and put it in your ROMs folder with
  fbneo/%(fb)s.dat from this zip next to it (and neogeo.zip). Load %(fb)s.zip: it starts as an arcade MVS. For
  the home console, set the core options' BIOS to an AES BIOS (or a Universe BIOS, its mode AES) and restart.

Darksoft-style set (MiSTer, Analogue Pocket)
  If you have the game as a Darksoft-style folder (prom, srom, m1rom, crom0, vroma0, fpga), apply
  darksoft/prom.xdelta to prom the same way. The other files don't change.

BackBit Platinum MVS
  Patch the MAME set's files as above and put them (no zip, no BIOS files) in a folder of their own inside
  NeoGeo/ on the card. Arcade Mode AES for the home console, MVS for the arcade.
"""


if __name__ == "__main__":
    main()
