# Importing a car into GTA VI (PS5)

This puts a GTA V add-on car (the kind sold or shared as `dlc.rpf` for FiveM and single player)
into GTA VI in place of the body of a stock car, the *donor*. The default donor is the Invetero
Coquette, a two-door sports car about the size of a BMW i8. The donor's wheels, handling, collision and
paint colour stay. Spawn a Coquette with our menu (Sports), or find one in traffic, and it shows the new car.
Other donors are listed in [Choosing the car to replace](#choosing-the-car-to-replace).

It has been tested with a 2015 BMW i8: as a GTA V add-on on the Tulip, and as a detailed model on the Coquette.

![The i8 in game, on the Coquette](img/i8_coquette_ingame.jpg)

## What you need

**Console**

- A jailbroken PS5 that runs payloads: an ELF loader on port 9021 and an FTP server
  (`ftpsrv`) on port 2121. klog (`klogsrv`, port 3232) helps when something goes wrong.
- GTA VI `PPSA38500` version **01.002.001**, installed as an fpkg. Another version has other
  archives, and `fetch` refuses them (the archive's checksum won't match).
- [ShadowMount+](https://github.com/drakmor/ShadowMountPlus) 1.7beta12 or newer, running. It
  serves our archive in place of the game's own ("backport") and loads the AMPR emulator.

**PC** (Windows, Linux or macOS)

- Python 3.10+ with numpy (`pip install -r requirements.txt`).
- Blender 4.2 or newer. Set `BLENDER` in `vimod.env` if it is not on PATH.
- Docker (on Windows and macOS, openrage-cli runs in a Linux container).
- About 5 GB free for the donor archive, its export and the output.

## The web interface

```sh
python tools/import/ui.py
```

This opens a page at http://127.0.0.1:8765 (only this computer can reach it) with:

- a checklist of what is ready (settings, Blender, Docker, the built tools, the donor's archive),
  with **Fetch** and **Set up console** buttons for the one-time steps below;
- the console's address and the Blender path, saved to `vimod.env`;
- your cars: drop a car's download (`.zip`, `.rar`, `.7z`) or its `dlc.rpf` to build one, then **Install** it, **Build again**, or go **Back to
  the stock car**;
- the live log of the step that is running, with how long it has run, and whether FTP, the ELF loader and klog answer.
  You can search the log, show only the errors, copy it, or save it as a text file to attach to a bug report;
- **Recordings**: the game's latest video recordings on the console, each with a button that copies
  it to `Videos/GTA6 mods` in your home folder (`tools/console/pull_recording.py`);
- **Payloads**: send our menu (spawner and Car Lab, `payload/VehicleMods_Menu.elf`, built from
  `tools/patches/vice-mod-menu/`; not next to VI-Patch) the close game fix or the first-person camera to the running game, and **Signature check off**
  before the game starts (only for new cars, see below);
- **Recent steps**: the last 20 steps, whether each one worked, and how long it took;
- an optional desktop notification when a step finishes while the tab is in the background.

The car library can be searched (press <kbd>/</kbd>), filtered (on the console, built, not built) and
sorted by date, name or size. **Details** on a car opens:

- its renders (use the arrow keys to move between them) and a **3D** view of its model (`<car>_hi.glb`) that you
  can turn and zoom, in grey clay (the model has no textures yet). The 3D viewer is [model-viewer](https://modelviewer.dev),
  loaded from Google the first time it opens. A link like `#car=i8&view=3d` after the page's address opens it directly;
- **credits**: the original mod, its author, a link and notes or known issues. They are saved in
  `game/custom/<car>/credits.json`, shown on the car's card and found by the search. Fill them in:
  most add-on cars are ports of someone else's model, and their licences ask you to credit them;
- **Delete car**, which removes `game/custom/<car>` from this computer. A car that is on the console cannot be
  deleted: put the stock car back first.

Each button runs the matching `import_car.py` command below, so this guide applies to both.

![The web interface](img/import_ui.png)

## One-time setup

1. Settings: copy `vimod.env.example` to `vimod.env` and set `PS5_HOST` to your console's address.
2. Build the two tools (once; see the README for the exact commands):
   - `bin/openrage-cli`, the archive and model tool, with our patches: `tools/build-openrage.sh`.
   - `bin/libSceAmpr.sprx`, the AMPR emulator, with our patch: `tools/build-ampr-emu.sh`.
3. Start GTA VI and wait for the main menu, **before** the emulator is on the console. Load
   ftpsrv. Then run:
   ```sh
   python tools/import/import_car.py fetch
   ```
   This downloads the game executable (openrage reads the archive keys from it) and the donor's
   archive (the Coquette's `vehicles_cars_sport.rpf`, 370 MB; the Tulip's is 825 MB, cut out of the 200 GB `levels_concat.rpf` in 32 MB pieces), and checks its
   checksum. An interrupted download picks up where it stopped.
   *Why before the emulator:* one long download while the emulator was running hung ftpsrv and
   then the whole console.
4. With the game still running:
   ```sh
   python tools/import/import_car.py setup
   ```
   This lists the game's files into `ampr_emu.index`, adds the donor's archive to it, and
   uploads the index and the emulator. Close the game; the emulator takes effect at the next start.

The emulator is needed because GTA VI reads its archives through the PS5's AMPR interface, which
only takes files from the game's own package. With the emulator, the game first looks for a loose
copy of each archive. ShadowMount+ supplies ours, and the game reads it instead of its own copy.
The index lists every file the emulator may serve; anything missing from it is "not found".

## Importing a car

```sh
python tools/import/import_car.py build "C:/Downloads/somecar.rar"
python tools/import/import_car.py install somecar
```

`build` takes the car as downloaded (`.zip`, `.rar` or `.7z`; 7-Zip is used when installed, else Windows' own `tar`), a `dlc.rpf`, an unpacked folder, or a `<car>_hi.yft` with its `<car>.ytd` next to
it. When an add-on holds more than one car, it lists them; pick one with `--name`. It works in
`game/custom/<car>/`:

| Step | Output |
|---|---|
| Unpack the add-on, nested archives included | `game/custom/.unpacked/...` |
| Convert `<car>_hi.yft` to glTF | `<car>_hi.glb` |
| Save the `clr` colour swatch from `<car>.ytd` (decides chrome, black or coloured trim) | `clr.png` |
| Export the donor's models, the first time only | `game/donor/<archive>/export/` |
| Cut the car into the donor's geometry slots by material and part, and thin each slot to fit (Blender) | `groups/` |
| Write the new geometry into the donor model | `from/` |
| Hide the donor's mod-shop parts (the Tulip has 337) (bonnets, spoilers, ...) so they don't sit on the new car | `from/` |
| Patch the archive | `out/vehicles_cars_muscle.rpf` |

Two last steps run in place in the patched archive (`tools/import/finish_car.py`):

- **Fixed glass** (default): the new window glass goes on the body bone. On the window bones the game's
  breakable-glass system drew huge cracked-glass sheets off the car after a door opened or a window
  broke. Fixed glass neither breaks nor rolls down. `--breakable-glass` (or the web page's "Breakable
  glass" box) leaves it on the window bones.
- **Seat height** (default): when the new car's roof is lower than the donor's, the seat bones go down
  by the difference, so the driver's head stays inside. `--keep-seats` turns it off.

A build takes a few minutes. `install` uploads the archive to
`/data/homebrew/backports/PPSA38500/data/levels/americas/vehicles/` and checks that the index
lists it. Then start the game (or drive far enough that the donor is unloaded) and spawn or find
the donor car. A saved donor car with mod-shop parts shows the new car without them.

To go back to the stock car: `python tools/import/import_car.py restore`, then restart the game.

## What to expect

- **The car is a body on the donor.** It drives and sounds like the donor, and sits on the
  donor's wheels. The body is scaled to the donor's wheelbase (the i8 on the Tulip: 1.06x).
- **It is thinner than the original.** Each donor geometry slot has a fixed size, so the car is cut
  down to fit: the i8 went from 352k to about 98k triangles. The paint is the most visible loss.
- **Paint and textures come from the donor.** Each part takes the look of the donor part it
  replaces: body paint, chrome, black trim, glass, lamps, interior. Lamps light up. The car's own
  textures are not used yet.
- **Doors and boot open** where the add-on has them on their own bones (doors, windows, handles, boot). The bonnet stays shut.
- **Distance.** The car is written into the donor's near model (to 15 m) and its mid model (15 to 30 m).
  Past 30 m the game still draws the donor's own low model. `--no-mid` leaves the mid model alone.
- **Handling is the donor's.** The web page's Handling panel shows it (`tools/import/handling.py coquette`).
- **Collision is the donor's.** A car much lower or longer than the donor clips into things.

## When something goes wrong

- **The game crashes at start, or right after a payload is sent.** Check that the emulator was
  built from this repo (`tools/build-ampr-emu.sh`). Upstream waits only 10 s for a stalled read and
  then aborts the game, which happens when a payload pauses the game. Our patch raises it to 120 s.
- **The car does not change.** Check that the donor's archive is in the index: `install` says so. Restart
  the game: an archive already loaded stays loaded.
- **`fetch` says the checksum does not match.** The game is another version; the profile only
  knows 01.002.001.
- **A step fails in the middle.** Each step's output is in `game/custom/<car>/`; run `build` again.

## Choosing the car to replace

| Profile | Car | Archive | Notes |
|---|---|---|---|
| `coquette_hatch` (default) | Invetero Coquette, two-door sports car | `vehicles_cars_sport.rpf` | Doors, bonnet and boot open; bonnet fitted to its damage cells; two-tone interior |
| `tulip` | Declasse '72 Tulip | `vehicles_cars_muscle.rpf` | The first donor; four doors |
| `tulip2` | Declasse Tulip 2, two-door | `vehicles_cars_muscle.rpf` | Same archive as the Tulip |
| `bogan` | Bravado Bogan | `vehicles_cars_sedan.rpf` | No door slots |
| `asterope2` | Karin Asterope GZ | `vehicles_cars_sedan.rpf` | Same archive as the Bogan |

Pick one in the web interface ("Replace" at the top), or give `--donor` on the command line:

```sh
python tools/import/import_car.py fetch --donor tulip        # once per donor archive
python tools/import/import_car.py build car.rar --donor tulip
python tools/import/import_car.py install <car>              # installs for the donor it was built for
```

A car can be built for several donors; each build goes to `game/custom/<car>/out/<donor>/`. Two
donors in the same archive cannot both be replaced at a time. `VIMOD_DONOR` in `vimod.env` changes the
default. Profiles marked `"research": true` (older or test cuts) work on the command line but are not
offered by the web page; set `VIMOD_SHOW_RESEARCH=1` to list them.

## Detailed models (.glb, .gltf, .blend)

A model from a 3D store (Sketchfab and similar) gives a better car than most GTA V add-ons: download
it as **GLB** (`.glb`). It needs a *model map*, `tools/import/models/<car>.json`, that says which of its
materials are paint, glass, lamps, trim and interior, and where its doors, bonnet and boot are (boxes in
the model's frame). [bmw_i8_vecarz.json](../tools/import/models/bmw_i8_vecarz.json) is a worked example.

```sh
python tools/import/import_car.py build "C:/Downloads/car.glb" --map tools/import/models/car.json --name car
python tools/import/import_car.py install car
```

This route is command line only. The build checks each part against the donor's damage cells
(`tools/research/lattice_check.py`), and on the Coquette tidies the bonnet: hidden paint under its top goes dark and its top faces up
(`tools/import/fit_parts.py`).

## A new car next to the stock ones (experimental)

The game checks a signature over each archive's tables, so an archive with new entries crashes it.
`payload/sigoff` turns that check off: close the game, send it (web page: **Signature check off**), then
start the game within 10 minutes. With it, a new car (`vimod590`, a copy of the Coquette with its own
models and its own entry in `vehicle_metadata.rpf`) spawns from the menu and drives, but so far only
its low model is drawn. The steps are in [findings.md](findings.md); they are not in the importer yet.

## Other donor cars

The donor is a profile: [tools/import/profiles/coquette_hatch.json](../tools/import/profiles/coquette_hatch.json).
It holds the archive's place in `levels_concat.rpf` and its checksum, the model, the vertex and
triangle budget of each group, which donor slot each group goes into, its axles, and the slot map of
its mid model. Another donor needs its own profile; [findings.md](findings.md) has how the Tulip's and
the Coquette's slots were mapped.

## Licences

Most add-on cars are converted from other games or paid models, and their authors rarely have the
right to share them. Use one for yourself; check its licence before you share a patched archive.
Patched archives also contain Rockstar's data: share the tools and the profile, not archives.
