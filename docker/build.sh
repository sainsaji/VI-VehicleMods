#!/bin/sh
# Builds everything this repo ships, in Docker, from public sources: no PS5 SDK or Rust on the PC.
# Run from the repo root (Git Bash on Windows, any shell on Linux/macOS), Docker running:
#   sh docker/build.sh            # the PS5 files: emulator, menu, car installer, small payloads
#   sh docker/build.sh --all      # also openrage-cli (the PC tool for building cars; ~10 min the first time)
# Output:
#   dist/build/     every built file
#   dist/release/   what a player needs: VehicleMods_Cars.elf, VehicleMods_Menu.elf, INSTALL_CARS.md, SHA256SUMS
# Nothing in bin/ or payload/ (the files the web UI uses) is replaced: copy from dist/build/ after testing.
set -e
export MSYS_NO_PATHCONV=1
ROOT="$(pwd)"
[ -f docker/ps5sdk.Dockerfile ] || { echo "run from the repo root"; exit 1; }
IMAGE=vimod-ps5sdk:0.42
OUT=/work/dist/build
run() { docker run --rm -v "$ROOT:/work" "$@"; }

echo "== SDK image $IMAGE"
docker image inspect $IMAGE >/dev/null 2>&1 || docker build -t $IMAGE -f docker/ps5sdk.Dockerfile docker
mkdir -p dist/build dist/release

echo "== AMPR emulator"
run -e AMPR_OUT=$OUT/libSceAmpr.sprx $IMAGE sh /work/tools/build-ampr-emu.sh

echo "== menu"
# a fresh build tree; include/natives.hpp is a committed file, so no `make clean` (it deletes it)
run -e MENU_OUT=$OUT/VehicleMods_Menu.elf $IMAGE \
  sh -c 'if [ -d /work/third_party/vice-mod-menu-ps5 ]; then rm -rf /work/third_party/vice-mod-menu-ps5/build; fi
         sh /work/tools/build-menu.sh'

echo "== car installer (bundles the emulator and the menu built above)"
run -e OUT=$OUT/VehicleMods_Cars -e "EXTRA=-DSPRX_PATH=\"$OUT/libSceAmpr.sprx\" -DMENU_PATH=\"$OUT/VehicleMods_Menu.elf\"" \
  -e "LIBS=-lSceSystemService -lSceUserService" $IMAGE sh /work/payload/build.sh carinstall

echo "== small payloads"
for p in closefix firstperson sigoff; do
  [ -f payload/$p/main.c ] && run -e OUT=$OUT/$p $IMAGE sh /work/payload/build.sh $p
done

if [ "$1" = "--all" ]; then
  echo "== openrage-cli"
  run -e OPENRAGE_OUT=$OUT/openrage-cli -v vi-target:/target -v vi-cargo:/usr/local/cargo/registry \
    -v vi-rustup:/usr/local/rustup rust:1-bookworm sh /work/tools/build-openrage.sh
fi

echo "== release"
cp dist/build/VehicleMods_Cars.elf dist/build/VehicleMods_Menu.elf docs/INSTALL_CARS.md dist/release/
(cd dist/release && sha256sum VehicleMods_Cars.elf VehicleMods_Menu.elf INSTALL_CARS.md > SHA256SUMS)
ls -la dist/build dist/release
