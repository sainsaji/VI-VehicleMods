# Tutorial: a GTA V add-on car (.rpf) in GTA VI

This takes a GTA V add-on car, the kind shared as a `dlc.rpf` for single player and FiveM, and puts it
in GTA VI on PS5 in place of a stock car's body. The add-on already names its parts with GTA's own bones
and shaders, so there is **no map to draw**: download, build, install, drive.

The example is the Fiat Uno Turbo i.e. on the **Akane** (a small hatchback), the recipe
[`recipes/fiat-uno-turbo.json`](../recipes/fiat-uno-turbo.json).

![The Fiat Uno add-on built for the Akane (offline render of the built model)](img/uno_addon_render_side.png)

**How long it takes** (measured on the recipe, PC and console on one network):

| Step | Time |
|---|---|
| Fetch the donor's archive (once per donor, game at its loading screen) | seconds to a minute (Akane: 74 MB) |
| Set up console: emulator and file index (once) | a few seconds |
| Build | about 6 minutes (the first build on a donor also exports the donor) |
| Install | a few seconds |
| Restart the game into the world | 1-2 minutes, with a black screen of about half a minute after the intro: normal with the emulator, just wait |

New to the tool? Do [Getting started](GETTING_STARTED.md) once first: it sets up the PC, connects the
console and makes the sample coupe. This tutorial starts from there.

## 1. Pick an add-on

- **Look for:** an *Add-On* car (not only *Replace*) that ships a `dlc.rpf` (often in an `SP` folder).
  FiveM-only folders (`stream/` with `.yft`/`.ytd`) work too.
- **Size:** pick a donor of about the same size. Small cars (Uno, Maruti 800, Mini) go on the Akane
  (`akane`, wheelbase 2.55 m), sports cars on the Coquette (`coquette_hatch`), big cars on the Tulip.
  The body is scaled to the donor's wheelbase.
- **Terms:** read the mod page. A conversion for your own console is one thing; sharing the result is
  another. Many authors say "do not edit" or "do not reupload". The tool never shares the author's files,
  but a **car patch** or a recipe points others at that car, so respect what the author asks.

Download the archive as it is (`.zip`, `.rar` or `.7z`) into your Downloads folder. Don't unpack it.

## 2a. The easy way: a recipe

**What a recipe is:** a small `.json` file, one per car, that someone wrote from a car that works. It holds
the download's page and its exact SHA-256 (a fingerprint that proves you have the same file), the stock car
it replaces and the build settings. It never holds the car itself or any game files, so it is safe to share.

**Where recipes live:** the tool's [`recipes/`](../recipes) folder (`recipes/<name>.json`). The web UI's
**Car recipes** page lists every file there. The Fiat Uno's comes with the tool:
[`recipes/fiat-uno-turbo.json`](../recipes/fiat-uno-turbo.json).

**A recipe from someone else (a friend, a forum, GitHub):** web UI → **Car recipes** → **Add a recipe**:
drop the `.json` file, or paste a link to it (a GitHub file page works). It is checked (format, fingerprint,
a donor this tool knows), then saved to `recipes/` and listed. Or:

```sh
python tools/import/recipes.py add "C:/Users/you/Downloads/some-car.json"
python tools/import/recipes.py add https://github.com/<user>/<repo>/blob/main/recipes/some-car.json
```

**Using it:** Web UI: **Car recipes** → pick the car → the tool finds the download in Downloads and checks
it → keep **Install on the console when it is built** ticked → **Make the car**. Or:

```sh
python tools/import/recipes.py cook fiat-uno-turbo "C:/Users/you/Downloads/c8bf72-TurboMFiat.rar" --install
```

At the end it compares the triangle count of every part with the recipe's car. `every group has the
triangles the recipe's car had`: you have the same car (same download, tool version, Blender version and
game version). A difference is only a warning.

In the web UI's **Setup**, pick the stock car your car replaces (for the Uno: Akane) before **Fetch** and
**Set up console**, with the game at its loading screen.

## 2b. Your own add-on

Web UI: **Import** → **GTA V add-on** → pick the archive and the donor → **Build and check**. Or:

```sh
python tools/import/import_car.py build "C:/Users/you/Downloads/somecar.rar" --donor akane
```

- The car folder takes the car's name from inside the add-on (`tmfiatunot` for the Uno, from
  `tmfiatunot_hi.yft`). An add-on with several cars lists them: pick one with `--name`.
- A build takes about 5 minutes. It cuts the car into the donor's parts (paint, trim, glass, lamps,
  interior...), thins each part to the donor's budget, writes it into the donor's near (to 15 m) and mid
  (15-30 m) models, and patches the archive.
- It ends with the **offline checks**. `install` refuses a build without `checks: PASS`. A `lattice: WARN`
  is normal (the new body is longer or shorter than the donor's damage cells).

### Look before you install

Render the built model and compare it with the add-on:

```sh
blender -b --factory-startup --python tools/blender/render_model.py -- game/custom/<car>/raw/<archive>/<hi fragment>.fragment/<hi fragment>.gltf game/custom/<car>/check
blender -b --factory-startup --python tools/blender/render_model.py -- game/custom/<car>/<car>_hi.glb game/custom/<car>/source
```

`check_front34.png`, `_side.png`, `_rear34.png` against `source_*`. Look at the bumpers, the glass, the
wheel arches, the roof and under the sills. Faults seen and fixed while making this tutorial:

| What you see | Cause | Now |
|---|---|---|
| Sheets under the floor, a tent at the antenna | thinning made long triangles | dropped unless the add-on has them |
| Shards in the cabin, torn arches, banding on paint | budgets too small for a detailed add-on | add-ons use the donor's larger model budgets |
| A rear side window missing | fixed quarter glass taken for mirror glass | mirrors only by the front windows |
| Build stops: "openrage could not read the fragment" | a moved bone with a physics part | profile `keep_bones` |

## 3. Install and drive

Order matters on the console: **car first, then the menu, then play.**

1. Install (web UI: **Install**; uploads while the game runs are fine):
   ```sh
   python tools/import/import_car.py install tmfiatunot --donor akane
   ```
   It uploads the archive and reads it back (`read-back: PASS`).
2. Restart the game (the emulator loads at start). After the intro the screen stays **black for about half a
   minute**: that is normal with the emulator running. Wait until you are in the world.
3. **Then** send the menu (web UI: **Play** → Send the menu, or the `VehicleMods_Menu.elf` payload) and wait for
   `VI Vehicle Mods menu active: L3 + R3`. Sent while the game is still loading, it can attach too early and
   spawns do nothing: send it again.
4. Spawn the donor: menu → Vehicle Spawner → Compacts → **Akane**, or the web UI's Spawn. The first time
   on a donor, restart the game (or drive far enough that the stock car is unloaded).

To go back to the stock car: `python tools/import/import_car.py restore --donor akane`, then restart.

## 4. Share it

- **As a recipe** (others download the add-on from its page and build the same car): web UI → Play →
  **Works in game? Share it as a recipe**, or
  `python tools/import/recipes.py share <car> --id <name> --tested "when, what you saw"`. Fill in the
  page, author and terms in `recipes/<name>.json`. See [recipes.md](recipes.md).
- **As a car patch** for players who don't build: `python tools/import/make_patch.py make <car> --donor akane`
  ([Installing cars](INSTALL_CARS.md)). A patch carries the converted car, so only make one where the
  author allows it.

## What to expect

- The car is a **body on the donor**: the donor's wheels, handling, sound, collision and paint colour.
- Parts take the **donor's look**: body paint, chrome, black trim, glass, lamps (they light up), interior.
  The add-on's own textures are not used yet.
- Glass is fixed (doesn't roll down or break) unless you build with `--breakable-glass`.
- Doors, bonnet and boot open where the add-on has them on their own bones.

More: [importing-cars.md](importing-cars.md) (the reference) and [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
