# VI Vehicle Mods

![VI Vehicle Mods: your own car models in GTA VI on a jailbroken PS5](docs/img/banner.svg)

**Put your own car model into GTA VI on a jailbroken PS5.** A `.glb` model (or a GTA V add-on car)
replaces a stock car's body, with opening doors, bonnet and boot, and a guided web interface takes you
from the model to driving it.

[Getting started](docs/GETTING_STARTED.md) · [Installing cars (players)](docs/INSTALL_CARS.md) · [Workspace tour](docs/WORKSPACE.md) · [Build](docs/BUILD.md) · [Architecture](docs/ARCHITECTURE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md)

Game: GTA VI `PPSA38500` version 01.002.001 (fpkg), with ShadowMount+ 1.7beta12 or newer.

![A BMW i8 in GTA VI, on the Coquette](docs/img/i8_coquette_ingame.jpg)

## Two sides

- **Players** need no PC tools: send one file, **`VehicleMods_Cars.elf`** (from the
  [latest release](https://github.com/sainsaji/VI-VehicleMods/releases/latest)), then add, remove and spawn cars from
  a web page on the phone or PC (`http://<console>:9050`). A car comes as a **car patch** (`.vmpatch`, a few MB:
  only the bytes the car changes); the console rebuilds the car from its own game files. Swapping and removing
  cars need no game restart. See [Installing cars](docs/INSTALL_CARS.md), or watch the
  [video tutorial](https://youtu.be/ncw50j_F0qU) (2:33).
- **Car makers** use the PC tools below to turn a model into a car and a car patch
  ([video tutorial](https://youtu.be/kJK4r1UxIlQ), 1:28). A GTA V add-on car (`dlc.rpf`) needs no mapping:
  [tutorial: a GTA V add-on in GTA VI](docs/TUTORIAL_GTA5_ADDON.md).

## Start (car makers)

On Windows, double-click **`start.cmd`** (or run `.\start.ps1`). It checks Python, Blender, Docker and
openrage-cli, says exactly what is missing, and opens the web interface at http://127.0.0.1:8765.
On Linux or macOS: `./start.sh`. Then follow [Getting started](docs/GETTING_STARTED.md): the bundled
**sample coupe** walks you through every step before you bring your own model.

## What works

| What | Status |
|---|---|
| Guided web interface: setup checks, console status, the six steps | Works |
| A detailed model (`.glb`, `.gltf`, `.blend`) in place of a stock car | Works: Lykan HyperSport and BMW i8 on the Coquette, i8 on the '72 Tulip |
| Model map editor with a 3D preview of the parts | Works |
| A GTA V add-on car (`dlc.rpf`, `.zip`, `.rar`, `.7z`) in place of a stock car | Works |
| Doors, bonnet and boot open | Works when the model has them as separate pieces |
| The car from 15 to 30 m | Works (written into the donor's mid model); past 30 m the donor's low model shows |
| Lamps glow at the new car's lamps | Works on the Coquette |
| Validate project, offline checks before install | Works |
| Install over FTP, back to the stock car | Works (ShadowMount+ backport and our AMPR emulator) |
| Car patches (`.vmpatch`): only the changed bytes, rebuilt on the console | Works (`tools/import/make_patch.py`, "Make car patch") |
| Player installer `VehicleMods_Cars.elf`: web page, install, remove, spawn, checklist | Works: brings the menu along, restarts the game itself when needed |
| Swap or remove a car without restarting the game | Works once a donor is in use; the first car on a donor restarts the game once |
| Spawn the car in game | Works: our menu (`payload/VehicleMods_Menu.elf`, L3 + R3) |
| The car's own textures, wheels, collision, handling | Not yet: they stay the donor's |
| A new car next to its donor, with its own name | Research ([findings](docs/findings.md)) |

## How it works

![Setup, Import, Map parts, Build and check on the PC; Install and Play on the PS5](docs/img/workflow.svg)

1. **Setup:** the checks, the console's address, and once per console **Fetch** and **Set up console**.
2. **Import:** a model or an add-on, and the stock car it replaces (the *donor*).
3. **Map parts:** which pieces are the doors, mirrors, bonnet, boot and seats, and what each material is,
   with the model in 3D.
4. **Build and check:** validate, cut the model in Blender, patch the donor's archive at its exact size,
   run the offline checks.
5. **Install:** upload over FTP; ShadowMount+ serves it in place of the game's own archive.
6. **Play:** payloads, send the menu, start the game, spawn the donor: it is your car.

![Map parts: the model coloured by part, with the part boxes](docs/img/ui_map.png)

<table><tr>
<td><img src="docs/img/ui_setup.png" alt="Setup: checks with fixes and the console panel"></td>
<td><img src="docs/img/ui_build.png" alt="Build and check: validate, build, offline checks"></td>
</tr></table>

## Architecture

![PC: launcher, web interface, importer, Blender, openrage-cli. PS5: ELF loader, ftpsrv, klogsrv, ShadowMount+, GTA VI](docs/img/architecture.svg)

Details in [Architecture](docs/ARCHITECTURE.md). Everything the web interface does is also a command
(`tools/import/import_car.py validate | fetch | setup | build | install | restore`).

## Examples

| Example | Model | Donor |
|---|---|---|
| `examples/sample-coupe` | an original coupe generated by `tools/import/make_sample_car.py` (CC0), map `models/sample_coupe.json` | any (default: Coquette) |
| `game/custom/lykan` | W Motors Lykan HyperSport `.glb`, map `models/lykan_hypersport.json` | Coquette |
| `game/custom/i8tulip` | BMW i8 by vecarz `.glb`, map `models/bmw_i8_vecarz.json` | '72 Tulip |

The last two need their models, which this repo cannot ship; their maps are here.

## Docs

- [Installing cars](docs/INSTALL_CARS.md): for players, the installer page and car patches.
- [Getting started](docs/GETTING_STARTED.md): from nothing to your first car.
- [Car packs](docs/CAR_PACKS.md): ready-made cars from a pack, for your own tests.
- [Workspace tour](docs/WORKSPACE.md): every screen and every model-map field.
- [Build](docs/BUILD.md): building openrage-cli, the AMPR emulator and the payloads; `sh docker/build.sh` does it all.
- [Architecture](docs/ARCHITECTURE.md): how the pieces fit, a build step by step, adding a donor.
- [Troubleshooting](docs/TROUBLESHOOTING.md): symptom, cause, fix.
- [Importing cars](docs/importing-cars.md) and [workflow](docs/workflow.md): the command-line reference.
- [Newcomer audit](docs/newcomer-audit.md): where people got stuck, and what changed.
- [Findings](docs/findings.md): the research log (not needed to use the tools).

## Support

VI Vehicle Mods is free and open source. If it is useful to you, you can support its development:

<a href="https://ko-fi.com/sainsaji"><img src="https://img.shields.io/badge/Ko--fi-Support-FF5E5B?style=for-the-badge&logo=kofi&logoColor=white" alt="Support on Ko-fi"></a>
<a href="https://paypal.me/sainsaji99"><img src="https://img.shields.io/badge/PayPal-Donate-00457C?style=for-the-badge&logo=paypal&logoColor=white" alt="Donate with PayPal"></a>

## Licences and sharing

Car models are other people's work: most ask for credit, many forbid redistribution. Every patched
archive contains Rockstar's data. Share the tools and your model maps, never the built archives. A car patch
holds only what a build changed, so it can be passed on when the model's licence allows it (never for pack cars
or other authors' models without permission). The
tools build on [openrage](https://github.com/ragetools/openrage), [ampr_emu](https://github.com/drakmor/ampr_emu),
[ShadowMount+](https://github.com/drakmor/ShadowMountPlus) and
[vice-mod-menu-ps5](https://github.com/Kuroosh/vice-mod-menu-ps5), with our patches in `tools/patches/`.
An independent project, not affiliated with Rockstar Games or Take-Two Interactive.
