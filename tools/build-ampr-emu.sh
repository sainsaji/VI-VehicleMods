#!/bin/sh
# Builds ampr_emu (libSceAmpr.sprx, the AMPR emulator that ShadowMount+ loads as a fakelib) with our
# patches from tools/patches/ampr_emu, inside a PS5 payload SDK image that has C++ headers
# (llvm 18, ps5-payload-sdk 0.42). Run from the repo root (Git Bash):
#   MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" <sdk image> sh /work/tools/build-ampr-emu.sh
# Output: bin/libSceAmpr.sprx
set -e
AMPR_EMU_COMMIT=cfa85df379f6eeeb165d7badf9b648e266fe77b7   # 0.4.2.1
if [ ! -d /work/third_party/ampr_emu ]; then
  git clone https://github.com/drakmor/ampr_emu /work/third_party/ampr_emu
  git -C /work/third_party/ampr_emu checkout -q $AMPR_EMU_COMMIT
fi
cd /work/third_party/ampr_emu
for p in /work/tools/patches/ampr_emu/*.patch; do
  if git apply --check "$p" 2>/dev/null; then git apply "$p"; echo "applied $(basename "$p")"; fi
done
# Debug log on (it explains failures in klog) but no waiting on log flushes: /app0 is read-only,
# and a critical line that waits for its flush slows the game to a crawl.
make -B AMPR_DEBUG_LOG=1 \
  'LOG_DEFINES=-DAMPR_EMU_DEBUG_LOG=1 -DAMPR_EMU_COMMAND_LOG=0 -DAMPR_EMU_DEBUG_LOG_CRITICAL_SYNC_FSYNC=0'
DEST="${AMPR_OUT:-/work/bin/libSceAmpr.sprx}"   # docker/build.sh sets it to dist/
mkdir -p "$(dirname "$DEST")"
cp out/payload-sdk/libSceAmpr.sprx "$DEST"
ls -la "$DEST"
