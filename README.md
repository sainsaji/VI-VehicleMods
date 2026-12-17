# VI-VehicleMods

Custom cars in GTA VI on a jailbroken PS5: tools that take a GTA V add-on car (or a detailed 3D model)
and put it into the game in place of a stock car's body. The default donor is the Invetero Coquette,
a two-door sports car; the '72 Tulip, the Tulip 2, the Bravado Bogan and the Karin Asterope GZ also
have profiles.

![A BMW i8 in GTA VI, on the Coquette](docs/img/i8_coquette_ingame.jpg)

Game: GTA VI `PPSA38500` version 01.002.001 (fpkg), on a jailbroken PS5 with ShadowMount+.

**To import a car, read [docs/importing-cars.md](docs/importing-cars.md).**

## Quick start

1. On the PC: Python 3.10+, Blender 4.2+, Docker. `pip install -r requirements.txt`.
2. `cp vimod.env.example vimod.env` and set `PS5_HOST` to the console's address.
3. Build the tools once (see [Build the tools](#build-the-tools)): `bin/openrage-cli`,
   `bin/libSceAmpr.sprx`, and the payloads you want (the menu, the close game fix).
4. Start the web interface and follow its checklist:

```sh
python tools/import/ui.py        # opens http://127.0.0.1:8765, reachable from this computer only
```

Everything it does can also be done from the command line:

```sh
python tools/import/import_car.py fetch                # once, game at the main menu: the donor's archive and the keys
python tools/import/import_car.py setup                # once: AMPR emulator and its file index
python tools/import/import_car.py build path/to/car.rar
python tools/import/import_car.py install <car>
```

Then restart the game, send the menu (L3+R3) and spawn a Coquette (Sports), or find one in traffic.

## The web interface

`python tools/import/ui.py` (add `--port N` for another port, `--no-browser` to not open a tab).

![The web interface: setup checklist, car library and console status](docs/img/import_ui.png)

- **Setup checklist:** what is still missing (console address, Blender, Docker, the built tools, the
  donor's archive), with **Fetch** and **Set up console** buttons for the one-time steps.
- **Drop a car in:** drag a GTA V add-on's download (`.zip`, `.rar`, `.7z`) or its `dlc.rpf` onto the
  page and it builds. Pick the car to replace at the top ("Replace"), then **Install** it on the console, or go back to the stock car.
- **Car library:** search it (press <kbd>/</kbd>), filter it (on the console, built, not built), sort it by date, name or size.
- **Console status:** whether FTP, the ELF loader and klog answer, refreshed every 5 seconds.
- **Live log** of the running step, with its running time: search it, show only the errors, copy it,
  or save it as a text file. **Recent steps** lists the last 20 with result and duration, and a desktop
  notification can tell you when a long build finishes.
- **Recordings:** copy the game's video recordings from the console to `Videos/GTA6 mods`.
- **Payloads:** send our menu (spawner, Car Lab, Game page), the close game fix or the first-person
  camera to the running game, and **Signature check off** before the game starts (see below).
- **Handling:** the donor car's handling values, read from the game's data.

**Details** on a car opens its renders, a 3D view, and its credits:

![A car's details: renders, build info and credits](docs/img/import_details.png)

The **3D** tab shows the car's model, which you can turn and zoom. It is drawn in grey clay because the
GTA V textures are not in it yet. It uses [model-viewer](https://modelviewer.dev), downloaded from Google the first time.

![The 3D view of the i8 and the M3](docs/img/import_3d.png)

Fill in the **credits** for each car (the original mod, its author, a link, notes and known issues):
most add-on cars are ports of someone else's model, and their licences ask for credit. They are kept in
`game/custom/<car>/credits.json` and shown on the car's card. A link like
`http://127.0.0.1:8765/#car=i8&view=3d` opens a car's details straight away.

## What works

| What | Status |
|---|---|
| Read the game's archives, export car models to glTF | Works (openrage, with our patches) |
| Game loads a changed archive | Works: AMPR emulator + ShadowMount+ backport |
| Import a GTA V add-on car onto a donor | Works: `import_car.py build`, the web page |
| A detailed model (.blend, .glb) with a model map | Works: the BMW i8 on the Coquette (`--map tools/import/models/<car>.json`, command line only) |
| Doors, bonnet and boot open | Works on the Coquette when the model has them as separate parts |
| A model bigger than the donor's slots | Works: the model grows past the donor (patch 0004) |
| The car seen from 15 to 30 m | Works: written into the donor's mid model; past 30 m the donor's low model shows |
| Interior colours (seats, trim) | Works by material index boxes in the profile; the shades are the donor's |
| The car's badge | Works: pasted into the donor's badge texture |
| Spawn a car in game | Works: our menu (`payload/VehicleMods_Menu.elf`, L3+R3) |
| Handling, read and edit | Read: `tools/import/handling.py`, web page; edit in the running game: `payload/carmass` |
| Archive signature check off | Works: `payload/sigoff` (send before the game starts) |
| A new car next to the stock ones | Experimental: `vimod590` spawns and drives, but draws only its low model so far ([findings](docs/findings.md)) |
| The car's own textures, collision, wheels | Not yet: they stay the donor's |

## Build the tools

Run from the repo root in Git Bash (Windows), or any shell on Linux and macOS. Each script clones its
upstream into `third_party/` at the commit our patches in `tools/patches/` are made against.

```sh
# openrage-cli (archives and models) -> bin/openrage-cli
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -v vi-target:/target \
  -v vi-cargo:/usr/local/cargo/registry -v vi-rustup:/usr/local/rustup \
  rust:1-bookworm sh /work/tools/build-openrage.sh

# The next two need a PS5 payload SDK image with C++ headers (llvm 18, ps5-payload-sdk 0.42);
# the plain SDK image has no libc++.
# the AMPR emulator -> bin/libSceAmpr.sprx
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" <ps5 sdk image> sh /work/tools/build-ampr-emu.sh
# our menu (spawner, Car Lab) -> payload/VehicleMods_Menu.elf
MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" <ps5 sdk image> sh /work/tools/build-menu.sh

# the small C payloads -> payload/<name>/<name>.elf (the SDK is downloaded once into a volume)
for p in closefix firstperson sigoff; do
  MSYS_NO_PATHCONV=1 docker run --rm -v "$PWD:/work" -v vi-ps5sdk:/opt/sdk debian:trixie \
    sh /work/payload/build.sh $p
done
```

## Signature check off

The game checks a signature over each archive's tables. Changing an archive's entries in place passes;
adding, renaming or moving entries does not, and the game crashes while loading it. `payload/sigoff`
patches that check in the game's memory. Close the game, send it (web page: **Signature check off**, or
`python tools/console/ps5.py send payload/sigoff/sigoff.elf --wait 5`), then start the game within 10
minutes. It is undone when the game closes. Normal imports do not need it; adding a new car does.

## Layout

```
tools/import/              import a car: import_car.py runs the whole chain
  import_car.py              setup, fetch, build, install, restore
  ui.py, ui.html             the same in a local web page (python tools/import/ui.py)
  profiles/*.json            the donor cars: archive, slots, budgets (coquette_hatch is the default;
                             profiles marked "research" are hidden from the web page)
  models/*.json              model maps for detailed models (materials, part boxes, interior colours)
  gta5_car_groups.py         cut a GTA V car into slot groups (Blender)
  model_car_groups.py        cut a detailed model into slot groups by its model map (Blender)
  transplant_groups.py       write groups into an exported GTA VI model
  fit_parts.py               fit the bonnet and boot to the donor's damage cells
  fix_cells.py, finish_car.py  damage cells, fixed glass, seat height
  blank_parts.py             hide a car's mod-shop parts
  badge_texture.py, ytd_texture.py  badge and GTA V textures
  handling.py                a car's handling from data/vehiclehandling
tools/console/             talk to the PS5
  ps5.py                     send a payload, read klog, FTP get and put, port check
  build_ampr_index_ftp.py    ampr_emu's file index of the game, over FTP
  add_ampr_index_entry.py    add files to that index
  ps5_hdr_shot.py            PS5 HDR screenshot (.jxr) to PNG
  pull_recording.py          copy a game recording from the console
tools/blender/             headless Blender: renders, inspection, making a car game-ready
tools/research/            tools from experiments (lattice_check.py is used by the build checks)
tools/patches/             our patches to openrage, ampr_emu, the menu and pldmgr
tools/build-*.sh           build openrage-cli, the AMPR emulator and the menu
payload/                   PS5 payloads: sigoff, closefix, firstperson, carmass (handling), probes
docs/importing-cars.md     the guide to importing a car
docs/findings.md           everything found so far, with the details
docs/workflow.md           commands for the lower-level steps
game/                      game files and work folders (git-ignored, never commit)
third_party/, bin/         upstream sources and built tools (git-ignored)
```

## Next steps

1. A new car next to the stock ones: get its detailed models drawn, then fold the steps into the importer.
2. Use the car's own textures, not the donor's.
3. Interior colours of the car's own choosing, and the trunk and bonnet details on the Coquette.
4. Collision and wheels of the car's own.

Car models are other people's work and Rockstar's data is in every patched archive: share the
tools, not the archives. See the licence note in [docs/importing-cars.md](docs/importing-cars.md).
