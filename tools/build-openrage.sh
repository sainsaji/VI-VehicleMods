#!/bin/sh
# Builds openrage-cli (Linux binary) inside a rust container.
# Run from the repo root (Git Bash):
#   MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -v vi-target:/target \
#     -v vi-cargo:/usr/local/cargo/registry -v vi-rustup:/usr/local/rustup \
#     rust:1-bookworm sh /work/tools/build-openrage.sh
# Output: bin/openrage-cli
set -e
# The commit our patches are made against
OPENRAGE_COMMIT=37d357b954c128e85c2051c4828a5ed047779102
if [ ! -d /work/third_party/openrage ]; then
  git clone https://github.com/ragetools/openrage /work/third_party/openrage
  git -C /work/third_party/openrage checkout -q $OPENRAGE_COMMIT
fi
cd /work/third_party/openrage
# Our fixes on top of upstream (tools/patches/openrage); skipped when already applied
for p in /work/tools/patches/openrage/*.patch; do
  if git apply --check "$p" 2>/dev/null; then git apply "$p"; echo "applied $(basename "$p")"; fi
done
apt-get update -qq >/dev/null && apt-get install -y -qq pkg-config libssl-dev cmake clang libasound2-dev libudev-dev >/dev/null 2>&1 || true
rustup show active-toolchain || rustup toolchain install
export CARGO_TARGET_DIR=/target
cargo build --release --bin openrage-cli 2>&1 | grep -E "^error|Finished|could not compile" | head -40
DEST="${OPENRAGE_OUT:-/work/bin/openrage-cli}"   # docker/build.sh sets it to dist/
mkdir -p "$(dirname "$DEST")"
cp /target/release/openrage-cli "$DEST"
ls -la "$DEST"
