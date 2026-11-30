#!/bin/sh
# Build Andro Dunos Dev Menu and play it in MAME - as the AES home console by default.
#   ./run.sh                     AES (home console)
#   ./run.sh --mvs               a standard arcade MVS (MV-4F) with the cartridge (coin = 5, start = 1)
#   ./run.sh --bios unibios40    a different BIOS (AES: asia (default), japan, unibios40 ...; MVS: euro, us ...)
#   ./run.sh --only devmode      just that patch (--skip NAME: all but that one; tools/build.py lists them)
#   ./run.sh [options] -- [MAME options]
# Controls: arrows = move, Z X C V = A B C D, 1 = Start, 5 = coin (MVS)
# (../neogeo-notes/tools/mame/neogeo-keys.cfg), Tab = MAME menu, Esc = quit.
# Dev mode: on the title screen press Start and pick DEVELOPER MENU for TEST SELECT; in a game press Start (1) for
# GAME MODE SELECT. B (X) goes back a step in the menus.
cd "$(dirname "$0")" || exit 1
mode=aes
bios=""
build_args=""
while [ $# -gt 0 ] && [ "$1" != "--" ]; do
    case "$1" in
        --mvs) mode=mvs ;;
        --aes) mode=aes ;;
        --bios) shift; bios="-bios $1" ;;
        *) build_args="$build_args $1" ;;
    esac
    shift
done
[ "$1" = "--" ] && shift
python3 tools/build.py $build_args || exit 1
keys="-ctrlrpath ../neogeo-notes/tools/mame -ctrlr neogeo-keys"
if [ "$mode" = aes ]; then
    exec mame aes -hash build/aes -rompath "build/aes;roms" -cart androdun $bios $keys -window -skip_gameinfo "$@"
fi
exec mame ng_mv4f -hash build/aes -rompath "build/aes;roms" -cart1 androdun $bios $keys -window -skip_gameinfo "$@"
