# Build

The tools this repo builds once, from upstream sources plus our patches in `tools/patches/`. Each script
clones its upstream into `third_party/` at the commit the patches are made against. Run the commands
from the repo root in **Git Bash** on Windows (or any shell on Linux and macOS), with Docker Desktop
running. `tools/doctor.py` and the Setup page show which ones are still missing.

| Output | What it is | Needed for | Time |
|---|---|---|---|
| `bin/openrage-cli` | reads and writes the game's RPF9 archives and models | every build | about 10 min the first time |
| `bin/libSceAmpr.sprx` | the AMPR emulator ShadowMount+ loads, so the game reads our archive | Set up console | a minute |
| `payload/VehicleMods_Menu.elf` | the in-game menu: spawner, Car Lab | spawning the car (else find it in traffic) | a minute |
| `payload/<name>/<name>.elf` | small payloads: close game fix, first person, probes | optional | seconds |

## openrage-cli

```sh
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -v vi-target:/target \
  -v vi-cargo:/usr/local/cargo/registry -v vi-rustup:/usr/local/rustup \
  rust:1-bookworm sh /work/tools/build-openrage.sh
```

The named volumes keep Rust's caches, so a rebuild takes a minute. On Windows and macOS the build runs
openrage-cli in a `debian:trixie` container; on Linux it runs natively. Set `OPENRAGE=/path/to/openrage-cli`
in `vimod.env` to use another build.

## The AMPR emulator and the menu

Both need a **PS5 payload SDK image with C++ headers**: clang/LLVM 18, libc++, and
[ps5-payload-sdk](https://github.com/ps5-payload-dev/sdk) 0.42. The plain SDK setup used for the small
payloads below has no libc++, so it cannot build them. No public image is published yet (see
[newcomer audit](newcomer-audit.md), item 6); build one with those three pieces, or use one you have.

```sh
# the AMPR emulator -> bin/libSceAmpr.sprx
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" <ps5 sdk image> sh /work/tools/build-ampr-emu.sh
# the menu -> payload/VehicleMods_Menu.elf
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" <ps5 sdk image> sh /work/tools/build-menu.sh
```

To check an image: `docker run --rm <image> sh -c 'ls $PS5_PAYLOAD_SDK/toolchain/prospero.mk && echo "#include <vector>" | clang++ -x c++ -fsyntax-only -'`.

## Small payloads

```sh
for p in closefix firstperson; do
  MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -v vi-ps5sdk:/opt/sdk debian:trixie \
    sh /work/payload/build.sh $p
done
```

The SDK is downloaded once into the `vi-ps5sdk` volume.

## The sample coupe

`examples/sample-coupe/sample_coupe.glb` is generated from code and committed. To make it again:

```sh
python tools/import/make_sample_car.py
```

## Checking a change

There is no test suite; these exercise the whole chain without a console:

```sh
python tools/doctor.py
python tools/import/project.py validate sample
python tools/import/import_car.py build examples/sample-coupe/sample_coupe.glb \
  --map tools/import/models/sample_coupe.json --name sample --donor coquette_hatch
```

The build must end with `checks: PASS` and `triangle check: PASS`.
