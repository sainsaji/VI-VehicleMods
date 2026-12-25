# Workspace tour

The web interface (`start.cmd`, or `python tools/import/ui.py`) at http://127.0.0.1:8765.

## The frame

- **Header:** the car you are working on (each car is a *project*), **New car**, and **Help** (these docs).
- **Steps** on the left: Setup, Import, Map parts, Build and check, Install, Play. Each shows its state:
  a green tick when done, an orange ring when it needs you, grey when an earlier step must come first,
  dashed when it does not apply (an add-on needs no map). Under each title, one line of what is there.
- **The next action** at the top of each step, in a coloured bar: what is missing and what to press.
- **Console panel** on the right, refreshed every 5 seconds:

  | Row | Means | How it is checked |
  |---|---|---|
  | ELF loader | payloads can be sent | port 9021 answers |
  | ftpsrv (FTP) | files can go back and forth | port 2121 answers |
  | klogsrv (log) | the console's log can be read (optional) | port 3232 answers |
  | ShadowMount+ | it will serve your archive to the game | its web API on port 10101, with its version |
  | GTA VI | the game is running | its sandbox folder exists over FTP |
  | AMPR emulator, File index | Set up console was done | their files on the console, by size |
  | Patched *donor* | a build is on the console for this donor | the backport file, by size |

  These are single requests; the tool never walks the console's folders.
- **Running step:** one job runs at a time (a fetch, a scan, a build, an upload). It shows the stage it
  is at and, when it fails, a plain-language explanation of the most likely cause.
- **Log** at the bottom: everything the job printed. Search it, show only errors, copy it, save it to a
  file for a bug report.

## 1. Setup

The checks of `tools/doctor.py`: each line says what it found and, when something is missing, the
exact fix. *Needed to build* lines block building; *needed for the console* lines only block installing.
Below: the console's IP address and the Blender path (saved to `vimod.env`), and the two one-time console
steps, **Fetch** and **Set up console**, with what each needs.

## 2. Import

Make a project: a **Detailed model** (`.glb`, `.gltf`, `.blend`) or a **GTA V add-on** (`.zip`, `.rar`,
`.7z`, `dlc.rpf`). Drop the file on the page (it is copied into `game/custom/.incoming/`) or paste its
path. Then:

- **Car name:** the project's folder, `game/custom/<name>/`.
- **Replaces:** the donor car. For models, only donors with rules for detailed models are offered
  (the Coquette and the '72 Tulip today).
- **Model map:** a map from `tools/import/models/`, or a new one from the starter map.

**Your cars** lists every project with its donor, map, last build and whether it is on the console.

## 3. Map parts

The model map tells the build how to read the model. Left: the fields. Right: the model in 3D.

**The 3D view.** Press **Scan model** first: Blender lists the model's loose pieces (cached in
`game/custom/<car>/.cache/`). Drag to turn, scroll to zoom, right-drag (or Shift-drag) to move. **Parts**
colours each piece by the part it goes to; **Materials** by its role. The boxes are drawn as wire frames
(the focused group bright), the yellow and blue planes are the lamp and lens lines, and the red arrow
points to the front (+Y). **Click a piece** to see its object, material, triangle count and box, to
give its material a role, or to leave the object out.

**Import.** `scale` (the model's unit: 1 for metres, 100 for centimetres; the size note under it should
read about 4 to 5 m long), `turn_z_deg` (0, 90, 180 or 270 until the car faces the arrow) and
`drop_objects` (objects to leave out: a backdrop, a driver).

**Wheels.** The four empties at the hubs. Their children (the wheels) are left out; the build scales the
model so its wheelbase matches the donor's and puts the hubs on the donor's wheels.

**Materials.** Rules, first match wins. A rule's text is looked for in `object|material`; the last rule
with empty text catches the rest. Roles:

| Role | For |
|---|---|
| paint | the body colour |
| black, chrome, accent | trim |
| glass | windows (glass at the lamps becomes lens by position) |
| lens | lamp covers |
| lamp | lamp insides, which glow |
| interior | cabin: seats, dashboard, floor |
| engine, underside | engine bay, floor pan |
| badge | a badge with its own texture |
| drop | left out |

**In this model** lists each material with its triangle count and the role it gets now.

**Part boxes.** All in the model frame: metres, +Y to the front, Z up, ground at 0, before the fit to the
donor. `|x|` is the distance from the centre line, so one box covers both sides.

| Field | Meaning |
|---|---|
| door.abs_x | how far from the centre line a door piece lies |
| door.inner_x_or_long | a door piece starts past the first \|x\|, or is longer than the second |
| door.y, door.z | the doors' extent front to back and bottom to top |
| door.not_objects | object names that never belong to a door (seat belts) |
| mirror.abs_x_min | a mirror piece reaches past this \|x\| |
| mirror.centre_y, centre_z | where the mirror's centre may be |
| bonnet.roles | roles a bonnet piece can have; empty: no opening bonnet |
| bonnet.y_min, z_min, min_width, abs_centre_x_max | a bonnet piece starts ahead of y_min, above z_min, is wider than min_width and centred |
| boot.abs_x_max | a boot piece stays within this \|x\|; negative: no opening boot |
| boot.y, z_min, surface | the lid's extent; only pieces within `surface` m of the lid's top count |
| seats.abs_x, y, z | interior pieces in this box are seats |
| underside_z_max | trim below this height goes to the underside slot |
| lamp_y | lamps ahead of the first y are headlights, behind the second tail lights |
| lens_front_y_min, lens_rear_y_max | glass ahead / behind these is a lamp cover |
| floor_z_max | interior pieces below this are floor |

**Checks** at the bottom update as you type: missing fields, reversed ranges, no paint, no door piece,
a car of the wrong length. **Save map** writes `tools/import/models/<map>.json`.

The preview uses the build's own rules (`tools/import/model_map.py`, mirrored from
`model_car_groups.py`), except the boot's surface test, which needs the full triangles and runs at
build time.

## 4. Build and check

- **Validate** runs "Validate project" (`tools/import/project.py`): the source file, the donor and its
  archive, the tools, the map, and, with a scan, the wheels, doors and materials against the model.
  Errors stop a build; warnings do not. Every build runs it first.
- **Build** with options: breakable glass, keep the donor's seat height, and (models) reuse the parts
  cut last time when only colours or rules changed.
- **Offline checks** of the last build: PASS or FAIL, failing lines first. Opening parts on one bone
  with no stretched triangles; the archive's triangles equal to the cut parts'; every vertex of a
  dentable part within 2 cm of the stock damage grid (warnings past that do not block). Install refuses
  a FAIL.

## 5. Install

What must be true (a passing build, ftpsrv, the console set up, ShadowMount+), then **Install on the
console**: the archive goes to `/data/homebrew/backports/PPSA38500/...` and the emulator's file index
gets its entry. It replaces any other car on the same donor. **Back to the stock car** removes it.

**Or as a car patch** (for players, no PC tools): **Make car patch** writes
`game/custom/<car>/<car>.vmpatch`, only the bytes the build changed (a few MB, no game data). **Copy
patch to the console** puts it in `/data/vimod/cars`, and **Send car installer** sends
`VehicleMods_Cars.elf`, whose page (`http://<console>:9050`) installs it. The first car on a donor
needs one game restart; later swaps on that donor need none. See [Installing cars](INSTALL_CARS.md).

## 6. Play

The order: car installed, ELF loader, ftpsrv, klogsrv (optional), ShadowMount+, game started (restart
it after an install), **Send the menu** (waits about 15 s for its answer), then in game **L3 + R3** and
spawn the donor. The menu cannot run next to VI-Patch.

## Car library and Extras

**Car library:** every car on this computer, with renders, a 3D view (model-viewer, loaded from Google
the first time), credits (`credits.json`: original model, author, link, notes) and Delete. Press
<kbd>/</kbd> to search.

**Extras:** the donor's handling values (from the game's `data/vehiclehandling`), the close game fix
and first-person payloads, the game's video recordings (copied to `Videos/GTA6 mods`), recent steps,
and desktop notifications. *Signature check off* is there for research only; imports never need it.

## Where things are on disk

```
start.cmd, start.ps1, start.sh     the launcher
vimod.env                          console address, Blender path (git-ignored)
examples/sample-coupe/             the bundled sample model
tools/import/models/<map>.json     model maps
tools/import/profiles/<donor>.json donor cars
game/custom/<car>/                 a project (git-ignored)
  project.json                     kind, source, map, donor
  .cache/map_scan_*.json           the editor's scan of the model
  groups/, groups_mid/             the cut parts
  out/<donor>/<archive>            the build, with checks.txt
game/donor/<archive>/              the fetched donor archive and its export
```
