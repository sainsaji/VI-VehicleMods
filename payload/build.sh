#!/bin/sh
# Builds a payload with ps5-payload-sdk inside a Debian container.
# Run from the repo root (Git Bash):
#   MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -v vi-ps5sdk:/opt/sdk \
#     debian:trixie sh /work/payload/build.sh probe
# Output: payload/<name>/<name>.elf
set -e
NAME="${1:?payload name}"
if [ -z "$PS5_PAYLOAD_SDK" ]; then   # plain debian: fetch the tools (the vimod-ps5sdk image has them)
  apt-get update -qq >/dev/null
  apt-get install -y -qq clang lld make wget unzip >/dev/null 2>&1
  if [ ! -f /opt/sdk/ps5-payload-sdk/toolchain/prospero.mk ]; then
    wget -q -O /tmp/sdk.zip https://github.com/ps5-payload-dev/sdk/releases/latest/download/ps5-payload-sdk.zip
    unzip -q -o /tmp/sdk.zip -d /opt/sdk
  fi
  export PS5_PAYLOAD_SDK=/opt/sdk/ps5-payload-sdk
fi
cd "/work/payload/$NAME"
CC="$PS5_PAYLOAD_SDK/bin/prospero-clang"
# optional: OUT=<file name without .elf>, EXTRA=<extra compiler flags>, LIBS=<extra -l libraries>
OUT="${OUT:-$NAME}"
"$CC" -Wall -O2 $EXTRA -o "$OUT.elf" main.c -lkernel_sys $LIBS   # LIBS: extra SDK libraries
ls -la "$OUT.elf"
