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
| `payload/VehicleMods_Cars.elf` | the car installer: puts car patches on the console ([INSTALL_CARS.md](INSTALL_CARS.md)) | players | seconds |
| `payload/<name>/<name>.elf` | small payloads: close game fix, first person, probes | optional | seconds |

## Everything at once: `docker/build.sh`

```sh
sh docker/build.sh          # emulator, menu, car installer, small payloads (about a minute)
sh docker/build.sh --all    # also openrage-cli
```

Public pieces only: it builds the image `vimod-ps5sdk:0.42` from [docker/ps5sdk.Dockerfile](../docker/ps5sdk.Dockerfile)
(Ubuntu 24.04, clang 18, ps5-payload-sdk v0.42, which has libc++), then every file into `dist/build/`, and
what a player needs into `dist/release/` (`VehicleMods_Cars.elf`, `VehicleMods_Menu.elf`, `INSTALL_CARS.md`,
`SHA256SUMS`). It does not touch `bin/` or `payload/`, the files the web UI uses: copy from `dist/build/` once
a build is tested. The sections below are the single steps.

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
payloads below has no libc++, so it cannot build them. `docker build -t vimod-ps5sdk:0.42 -f
docker/ps5sdk.Dockerfile docker` makes one (`docker/build.sh` does it for you).

```sh
# the AMPR emulator -> bin/libSceAmpr.sprx
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" vimod-ps5sdk:0.42 sh /work/tools/build-ampr-emu.sh
# the menu -> payload/VehicleMods_Menu.elf
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" vimod-ps5sdk:0.42 sh /work/tools/build-menu.sh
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
