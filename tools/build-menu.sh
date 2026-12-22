#!/bin/sh
# Builds our in-game menu (spawner, Car Lab, Game page): Kuroosh's vice-mod-menu-ps5 with our patches
# from tools/patches/vice-mod-menu, inside a PS5 payload SDK image that has C++ headers (llvm 18,
# ps5-payload-sdk 0.42; the same image as tools/build-ampr-emu.sh). Run from the repo root (Git Bash):
#   MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" <sdk image> sh /work/tools/build-menu.sh
# Output: payload/VehicleMods_Menu.elf (the web interface's "VI Vehicle Mods menu" button sends it)
set -e
MENU_COMMIT=ae6d9e1   # "Fixed FW 13.60", the commit our patches are made against
SRC=/work/third_party/vice-mod-menu-ps5
if [ ! -d "$SRC" ]; then
  git clone https://github.com/Kuroosh/vice-mod-menu-ps5 "$SRC"
  git -C "$SRC" checkout -q $MENU_COMMIT
fi
cd "$SRC"
# Our commits on top of upstream; skipped when already applied
for p in /work/tools/patches/vice-mod-menu/*.patch; do
  if git apply --check "$p" 2>/dev/null; then
    git -c user.name=vimod -c user.email=vimod@localhost am -q "$p" 2>/dev/null || git apply "$p"
    echo "applied $(basename "$p")"
  fi
done
# include/natives.hpp is committed upstream; -o keeps make from regenerating it (needs the natives dump)
make -o include/natives.hpp
DEST="${MENU_OUT:-/work/payload/VehicleMods_Menu.elf}"   # docker/build.sh sets it to dist/
mkdir -p "$(dirname "$DEST")"
cp Vice_Mod_Menu.elf "$DEST"
ls -la "$DEST"
