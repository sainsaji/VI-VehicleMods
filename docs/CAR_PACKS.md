# Car packs: a ready-made car on your PS5

A *car pack* holds cars that someone already converted for GTA VI. The tool reads an **OpenSix Lite** pack
(made for the Xbox build), turns one of its cars into a model, and builds it onto a donor car on your
PS5: the Coquette for super, sports and sports-classic cars, the Tulip for the rest. The car replaces the
donor, so every Coquette (or Tulip) you spawn or meet is that car.

The models in such packs are other authors' work. Use them for your own tests only, and don't share
anything you make from them.

## What you need

- The usual setup: the **Setup** page all green, the console set up once, the donor fetched once.
- The pack's files in `game/packs/real-vehicles/` (any folder under it works):
  - `levels.o6tail`: the two release parts joined (`copy /b levels.o6tail.part1 + levels.o6tail.part2 levels.o6tail`);
  - `pack-extras.zip` unzipped there. It holds `mods/opensix-lite.txt`, which lists where each car is.
- Nothing from the pack is ever run. The tool only reads these two files.

## Push one car

Open the web interface and click **Car packs** in the left column.

1. **Read the pack** (once, a minute or two). The tool finds every car's model in the pack and lists them
   with their class and donor. **Make the missing pictures** adds a picture to each card (about 15 s a car,
   optional).
2. Find the car: search by make, model or the pack's name for it (`coquette`), or pick a class.
   **On:** shows the donor it will replace. Change it if you like. "rough fit" means the car is bigger than
   its donor and gets scaled to the donor's wheelbase.
3. **Prepare** (about 20 s). The tool exports the car's model, names its materials (paint, glass, lamps,
   interior), finds the doors, bonnet and boot from the car's own skeleton, and writes its map. The card
   then says *prepared*.
4. **Build** (about 5 minutes). The tool cuts the model into the donor's slots and patches the donor's
   archive. It ends with the offline checks. The card then says *built*, or *build failed*: the log at the
   bottom says why.
5. **Upload** (about a minute). The archive goes to the console and is read back in six places. The card
   then says *on the console*. Uploading while the game runs is fine.
6. **Play**: send the menu (the **Play** page, or **Menu remote**), start GTA VI, wait for *menu active*,
   then spawn the donor (Menu remote → Spawn a car → Coquette). If the game was already running,
   restart it, or drive far away until the donor unloads.

**Map** on a prepared card opens the car in **Map parts**, if a part is wrong (say, a panel that should open
with the door).

## Undo

The **On the console now** box shows what each donor is right now:

- **Put the stock car back**: removes our archive, so the game uses its own (about 5 s).
- **Put <car> back**: uploads the car that was on that donor before (about a minute, read back).

From the command line, the same:

```sh
python tools/import/import_car.py restore --donor coquette_hatch           # stock Coquette
python tools/import/import_car.py install <car> --donor coquette_hatch     # an earlier car of yours
```

Restart the game afterwards.

## What carries over, and what doesn't

| From the pack car | In game |
|---|---|
| Body shape, doors, bonnet, boot, mirrors, badges | Yes, in the donor's hi and mid models (up to 30 m) |
| Paint | The donor's paint colours, one colour (liveries are lost) |
| Glass, lamps, lenses, interior | Yes, by the shader each piece uses |
| Wheels, tyres | No: the donor's (GTA VI keeps wheels as separate models) |
| Textures, handling, sounds, collision | No: the donor's |
| Past 30 m | The donor's own low model |
| Motorcycles | Not offered (no bike donor yet) |

## Command line

```sh
python tools/import/pack_cars.py index                 # read the pack (cars.json, index.json)
python tools/import/pack_cars.py list                  # every car with its class and donor
python tools/import/pack_cars.py prepare coquette      # car pk_coquette with its map
python tools/import/import_car.py build game/custom/pk_coquette/coquette_ready.glb \
    --map tools/import/models/pk_coquette.json --name pk_coquette --donor coquette_hatch
python tools/import/import_car.py install pk_coquette --donor coquette_hatch
```

How the pack is read, and what was found on the way, is in [findings](findings.md) ("Real Vehicles Pack").
