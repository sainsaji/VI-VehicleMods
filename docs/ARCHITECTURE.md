# Architecture

![Components](img/architecture.svg)

## The idea

GTA VI keeps each car's models in big archives (`vehicles_cars_sport.rpf` holds the Coquette). We do not
add a car; we rewrite one stock car's body (the **donor**) inside its archive, at exactly the same file
size, so the game's own index and its signature check still accept it. The donor's wheels, handling,
collision, sounds and name stay.

ShadowMount+ can serve a file from `/data/homebrew/backports/PPSA38500/` in place of the game's own
(a *backport*). The game reads these archives through AMPR, which a backport alone does not cover, so
ShadowMount+ also loads our build of the **AMPR emulator** (`libSceAmpr.sprx`) with a file index
(`ampr_emu.index`) that must list our archive. That is what **Set up console** and **Install** arrange.

## The pieces

| Piece | Where | Does |
|---|---|---|
| Launcher | `start.ps1`, `start.cmd`, `start.sh` | `.venv` with numpy and scipy, the checks, then the web interface |
| Checks | `tools/doctor.py` | Python, numpy, Blender, Docker, openrage-cli, settings; one list with fixes |
| Web interface | `tools/import/ui.py`, `ui.html` | standard-library HTTP server on 127.0.0.1; one job at a time; the guided steps |
| Projects | `tools/import/project.py` | `game/custom/<car>/project.json`; "Validate project" |
| Model maps | `tools/import/model_map.py`, `models/*.json` | schema, starter map, checks, the piece-to-part rules for the preview |
| Importer | `tools/import/import_car.py` | validate, fetch, setup, build, install, restore |
| Blender steps | `tools/blender/map_scan.py`, `tools/import/model_car_groups.py`, `gta5_car_groups.py` | read the model, cut it into the donor's slot groups |
| Archive steps | `transplant_groups.py`, `finish_car.py`, `fit_parts.py`, `coronas.py`, `move_hinges.py` | write the groups into the donor's model, fix glass, seats, lamps and hinges |
| openrage-cli | `bin/openrage-cli` (built, patched) | export and import RPF9 archives and their models |
| Console | `tools/console/ps5.py` | send payloads, klog, FTP get and put |
| Donor profiles | `tools/import/profiles/*.json` | the donor's archive, fragment, slots, budgets and transplant rules |
| Car patches | `tools/import/make_patch.py` | a build minus its stock archive: `<car>.vmpatch` (format `VIMODPT1`: header, changed byte ranges, zlib) |
| Player installer | `payload/carinstall/` (`VehicleMods_Cars.elf`) | on the console: web page on port 9050, applies patches from the game's own files, the index entry, the emulator, the bundled menu, game restarts |
| Docker build | `docker/ps5sdk.Dockerfile`, `docker/build.sh` | every shipped file from public pieces, into `dist/` |

## A model build, step by step

`import_car.py build model.glb --map models/<map>.json --name <car>`:

1. **Validate** the project (`project.py`): source, donor rules, donor archive, tools, map, scan.
2. **Export the donor** once: the archive's models to glTF (`game/donor/<archive>/export/`).
3. **Cut** (Blender, `model_car_groups.py`): import the model, apply the map's scale and turn, split it
   into loose pieces, give each piece a role (materials) and a part (boxes), fit it to the donor's
   wheelbase, and thin each part to the donor's slot budget. Writes `groups/*.npz` and `hinges.json`.
4. **Fit** the bonnet and boot to the donor's damage cells (`fit_parts.py`).
5. **Transplant** the groups into the donor's hi model (`transplant_groups.py`), then again, thinner,
   into its mid model (drawn from 15 to 30 m).
6. **Lamps:** move the donor's glow points and registry box to the new body (`coronas.py`).
7. **Patch** the archive (`openrage-cli rpf9 import`); it must keep its size.
8. **Finish:** fixed glass and seat height (`finish_car.py`); move the door, bonnet and boot hinges to
   the new body (`move_hinges.py`).
9. **Offline checks:** `open_parts_check.py`, `tri_check.py`, `lattice_check.py`. The verdict goes to
   `out/<donor>/checks.txt`; `install` refuses a FAIL.

A GTA V add-on skips the map: `gta5_car_groups.py` reads the part names its model already has.

## Install and play

`install` fetches `ampr_emu.index` from the console, adds the archive's `/app0` path and size if
missing, uploads the archive as a backport, and records it in `game/custom/.installed.json`.
`restore` drops the index entry first (a listed file that is missing crashes the game), then the file.
The menu payload (`payload/VehicleMods_Menu.elf`, a patched vice-mod-menu) spawns the donor by name.

## The web interface

`ui.py` is a `ThreadingHTTPServer` bound to 127.0.0.1 that refuses requests whose Host or Origin is not
local. Long work runs as a child process (`import_car.py`, Blender, `ps5.py`), one at a time; its output
is the log, and on failure a table of patterns turns the log into a one-line explanation. The console
panel probes ports, ShadowMount+'s API (`POST /api/v1/version` on 10101) and a few files by FTP `SIZE`,
cached for 4 seconds. The map editor draws the scan with plain WebGL (no library) and classifies pieces
in the browser with the same rules as the build.

## Adding a donor

A profile in `tools/import/profiles/` names the archive (its container, offset, size and SHA-256 in the
game's files), the fragment of the hi and mid models, the slot budgets, and the transplant rules that
map groups to slots. Detailed models need `model_budgets` and `model_transplant` too. The Coquette
(`coquette_hatch.json`) is the reference; how its rules were found is in [findings](findings.md).

## Research

[findings.md](findings.md) is the research log: what was tried, what the game does, with dates. It is
not needed to use the tools.

## Car patches and the player installer

A built archive holds Rockstar's data, so players get a **car patch** instead: `make_patch.py make <car>`
compares the build with the stock archive and keeps only the changed byte ranges (the C7: 3.99 MB of a
370 MB archive). On the console, `VehicleMods_Cars.elf` reads the stock archive from the game's own
`levels_concat.rpf` (at the offset the patch names; the game's files are mounted only while it runs), checks
its sha256, applies the patch, checks the result's sha256 and lists the file in `ampr_emu.index`.

Restarts: the emulator reads its index at game start and then streams a listed file as the game asks. So the
first car on a donor needs one restart (the installer does it: closes the game, starts the bundled menu, starts
the game); after that the installer writes cars, and the stock car, into the served file in place (only the
changed 1 MiB blocks), and the next spawn shows them without a restart.
