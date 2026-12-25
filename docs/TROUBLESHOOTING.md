# Troubleshooting

Find the symptom, then the fix. When a step fails, the web interface shows its most likely cause under
**Running step**; the full log is at the bottom of the page (**Save** it to attach to a bug report).

## Setting up

**start.cmd closes at once, or says Python is missing.** Install Python 3.12 from python.org and tick
*Add python.exe to PATH*. The `python` that opens the Microsoft Store does not count.

**"pip could not install the requirements".** The first start needs the internet to fetch numpy into
`.venv`. Behind a proxy, set `HTTPS_PROXY` before starting.

**Blender is installed but not found.** Put its path in the Setup page's Blender field (the file
`blender.exe`), or `BLENDER="C:/Program Files/Blender Foundation/Blender 4.2/blender.exe"` in `vimod.env`.

**"Docker Desktop, running" fails.** Start Docker Desktop and wait for *Engine running*. On Windows it
needs WSL 2; Docker's installer sets that up.

**openrage-cli, the AMPR emulator or the menu is missing.** They are built once: see [Build](BUILD.md).

## Connecting the console

**ftpsrv does not answer.** Send `ftpsrv.elf` to the ELF loader (port 9021) again; it stops when the PS5
sleeps. Check the IP address in Setup (the PS5's network settings show it).

**ShadowMount+ shows "not running".** Send ShadowMount+ to the ELF loader before starting the game. An
old ShadowMount+ without its web API shows as running only if its page answers on port 10101.

**Fetch: "sha256 ... is not the expected".** The game on the console is not version 01.002.001.

**Fetch stops half way.** Press Fetch again: it resumes. Stay at the loading screen while it runs.

**"the console has no .../ampr_emu.index".** Set up console was not done, or was done for another game
folder. Press **Set up console**, then restart the game.

## Mapping a model

**The 3D view stays empty after Scan model.** Look at the log: Blender may not read the file (a
`.blend` from a newer Blender, a `.gltf` whose `.bin` is missing). Export a `.glb`.

**The car is tiny, huge or lying on its side.** Change `scale` until the size note says about 4 to 5 m;
change `turn_z_deg` until it faces the FRONT arrow. A model whose up axis is not Z after import needs
fixing in Blender first.

**A door does not turn blue.** The door is not a separate piece, or the door box misses it. Click the
door in the 3D view: its box is shown. Widen `door.y` or `door.z` to include it, and check
`door.abs_x` against the box's x values. If the door is welded to the body, separate it in Blender
(Edit Mode, select the door, P, Selection).

**The seats or the dashboard go to a door.** Raise `door.inner_x_or_long`'s first number (pieces must
start further out), or add their object names to `door.not_objects`.

**"No piece of the model is paint".** Give the body's material the role `paint`.

**Guess roles leaves the body black (materials not in English).** Guess roles reads English names; a
French model's `Carrosserie` (body), `Phare`/`Cligno`/`Feu_Arr` (lamps), `Vitre` (glass), `Plak` (plate)
come out `black`. Set them by hand.

**Bumpers come out as shards or go missing.** The trim group was thinned too hard: everything black
shares one budget, and a model whose dashboard, seats and belts use the same black material as the
bumpers spends it in the cabin. Give those cabin objects the role `interior` with object rules
(`"Object_47|"`, the object name then a bar), so the bumpers keep their triangles. The build log's
`trim_b black@b.bodyshell  149562 -> 18282 tris` line shows how hard it was cut.

**Prepare model drops half the car ("dropped a second copy").** Fixed 2026-12-25: groups that only share
a base name (`Plan.006`, `Plan.025`) are no longer taken for copies. Also check its `front` guess against
where the headlights and steering wheel are; set `--front` when it is wrong.

## Building

**"validation found N error(s)".** The lines above it say what and how to fix it. The same list is in
Build and check → Validate.

**"has no rules for detailed models".** Pick the Coquette, the Akane or the '72 Tulip as the donor.

**"changed size: the game's index would need a new entry".** The car did not fit the donor's archive
at its size. Use a model with fewer triangles, or drop small details (`drop_objects`, role `drop`).

**Offline checks FAIL.**

- *open parts* (a part on two bones, or an edge over 0.8 m): a door or bonnet piece reaches into the body.
  Tighten that part's box.
- *triangle check*: the archive does not hold the triangles that were cut; build again without
  *Reuse the parts*.
- *lattice* warnings (vertices past 2 cm of the damage grid) do not block an install; the part may dent
  oddly.

**Interior colours are wrong.** The Coquette profile colours the cabin with material boxes made for the
BMW i8 (`tools/import/models/bmw_i8_vecarz_interior.json`); other models get those shades for now.

## In the game

**The stock car shows, not mine.** In order: the Console panel shows *Patched Coquette* with your car;
ShadowMount+ was running **before** the game started (after a console restart it is not); the game was
restarted after Install; you spawned the donor, not another car.

**The game crashes while loading.** Usually the emulator's index lists a file that is not on the console.
Press **Back to the stock car** (it removes the entry first), restart, and install again. Experimental
archives renamed to `.rpf.off` must not be in the index either.

**The menu does not open.** It cannot run next to VI-Patch: start the game without it. Send the menu
before starting the game (or with it running: it attaches at once), then press L3 + R3 about a minute
after the game starts. Web UI, Menu remote: "Connected" means it is attached.

**The car drives like the donor.** It does: handling, wheels and collision stay the donor's.

**The car turns into the donor far away.** Past 30 m the game draws the donor's low model; that is
known and not changed yet.

## The player installer (VehicleMods_Cars.elf)

**The page at `http://<console>:9050` does not open.** Same Wi-Fi? After a console restart it is gone: send
the ELF again. Sent again while it runs, it says "already running" (that is fine).

**Install says the game's archive is not the one the patch was made for.** The game version differs from the
one the patch was built for (01.002.001). Nothing was changed.

**Installed without a restart, but the old car still spawns.** The game still had that car loaded: get far
away from it (or leave and come back), then spawn again. A restart always works.

**Spawn in game says the menu does not answer.** The menu attaches about a minute after the game starts.
Wait, or press Restart GTA VI on the page (it starts the menu first).

**The checklist shows a ✗.** Each line says what to do; most are fixed by ShadowMount+ running before the
game, or by the first install (emulator and file index).

## New cars (their own name, such as vimod590)

- **The game crashes about 40 s after starting.** A new car's archives need the signature check off before every
  start: Play, Send the menu, then Signature check off (in that order: the menu ends other payloads), then start
  the game.
- **The new car is blocky (flat panels, hexagon wheels).** It has no BVH of its own; the menu lends it its donor's
  about a minute after the game starts. Spawn it again once the menu says it is active. Menu remote, New cars,
  shows whether it is done.
- **Far away it turns into the donor car.** Its distant models are still the donor's (open work).
