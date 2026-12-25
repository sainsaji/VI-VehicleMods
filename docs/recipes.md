# Car recipes

A car recipe tells the tool how to make one car from a model anyone can download, with no map editing.
It holds what took work to find out (the map, the Prepare settings, the donor) and the facts that prove a
download is the same file, and nothing that belongs to someone else.

Recipes live in [`recipes/`](../recipes), one `<id>.json` each. The web UI lists them under
**Car recipes**; `tools/import/recipes.py` reads, checks, cooks and writes them.

## Never in a recipe

- **A built archive** (`.rpf`, anything under `game/custom/<car>/out/`): it holds Rockstar's data.
- **The model file**: it belongs to its author under their licence. Each user downloads it from its page.

A recipe is our own work: a model map (which pieces are doors, which material is paint), settings and notes.

## Two pathways

**Beginner: make a car from a recipe** (Car recipes page)

1. Pick a recipe and open its download page. Download the model in the format the recipe names (on
   Sketchfab: *Download 3D model*, *glTF (.glb)*).
2. Drop the file in (or give its path). A file in `~/Downloads` with the right size and hash is found by
   itself.
3. The tool checks the file's SHA-256 against the recipe.
4. **Make the car**: one job makes the car folder, writes the map to `tools/import/models/<car>.json`,
   runs Prepare model with the recipe's settings, checks the prepared model has as many pieces as when the
   recipe was made, builds, and (when ticked) installs. About 10-15 minutes.

If the hash does not match (the author updated the model, or another format was downloaded), the
recipe's map may not fit. **Open in Map parts with this recipe's map** makes the car the same way but
stops after Prepare, so the developer pathway starts from the recipe's map instead of the starter.
If the hash matches but the prepared model has another number of pieces (another Blender or tool
version), the job stops before the build (exit code 3) and opens Map parts to check the parts.

**Developer: share a car that works** (Play page, *Works in game? Share it as a recipe*)

Writes `recipes/<car>.json` from the car: the download's hash, the Prepare settings it was made with,
the donor and its saved map. Say when and how it was seen working in game; leave that empty for a car
not tested yet.

## Command line

```
python tools/import/recipes.py list
python tools/import/recipes.py check <recipe> <model file>
python tools/import/recipes.py cook <recipe> <model file> [--name car] [--install] [--start-only]
python tools/import/recipes.py share <car> [--id name] [--title ...] [--tested "when, what worked"] [--notes ...]
python tools/import/recipes.py add <recipe.json | https:// link> [--id name] [--force]
```

`add` takes a recipe someone shared, from a file or an https link (a GitHub `/blob/` page is read as its raw
file), checks it (format version, SHA-256, size, a known donor, a map or the add-on's car name, an https page)
and saves it as `recipes/<id>.json` (the file's name, or `--id`). It refuses to replace a recipe of the same
name for another download unless `--force`. A `model.bundled` path is dropped (only for models in this repo).
The web UI's Car recipes page does the same in **Add a recipe** (drop the `.json`, or paste a link).

## Format (version 1)

```json
{
 "recipe": 1,
 "title": "BMW M3 Competition widebody (GTA-style rig)",
 "model": {
  "page": "https://sketchfab.com/3d-models/...",
  "title": "BMW M3 Competition",
  "author": "VTX (https://sketchfab.com/VTX_car)",
  "license": "CC-BY-NC-SA-4.0 (http://creativecommons.org/licenses/by-nc-sa/4.0/)",
  "file": "bmw_m3_competition.glb",
  "bytes": 45084604,
  "sha256": "9e595cf5...",
  "bundled": "examples/sample-coupe/sample_coupe.glb"
 },
 "prepare": {"front": "auto", "length": 4.794},
 "expect": {"pieces": 9944, "triangles": 350211},
 "donor": "coquette_hatch",
 "build": {"breakable_glass": false, "keep_seats": false},
 "tested": {"in_game": true, "when": "2026-12-19 15:56, recorded driving", "notes": "..."},
 "made": {"date": "2026-12-19", "from_car": "m3-competition", "tool": "eec4d45"},
 "map": { "about": "...", "import": {}, "wheels": {}, "materials": [], "parts": {} }
}
```

| Key | Meaning |
| --- | --- |
| `recipe` | Format version, 1. Files with another version are not listed. |
| `title` | What the recipe list shows. |
| `model.page` | The page to download the model from. |
| `model.title`, `author`, `license` | Credits; filled from the glTF's `asset.extras` (Sketchfab writes them) when the car has no credits. Written to the new car's `credits.json`. |
| `model.file`, `bytes` | The download's file name and size, to tell the user what to pick and to find it in Downloads. |
| `model.sha256` | SHA-256 of the exact file. A match means the map fits. |
| `model.bundled` | Only for a model that comes with this repo (tracked by git): its path. Nothing to download. |
| `prepare` | Prepare model's settings (`front`: auto, +y, -y, +x, -x; `length` in metres or null to keep the model's own when it is 3 to 6.5 m). `null`: the model is used as downloaded, and the map's `import` scale and turn place it. |
| `expect` | The prepared model's scan when the recipe was made: piece and triangle counts. Cooking stops before the build when the pieces differ. |
| `donor` | The stock car it replaces (a profile id in `tools/import/profiles/`). |
| `build` | Build options: breakable glass, keep the donor's seat height. |
| `tested.in_game` | `true` once the car was seen working in game; `when` says when and what worked, `notes` what did not. |
| `made` | When, from which car and at which commit of the tool the recipe was written. |
| `map` | The whole model map (see [importing-cars.md](importing-cars.md) and `tools/import/model_map.py`). Written as `tools/import/models/<car>.json` when cooked. |

Prepare model writes its settings to the car's `project.json` (`prepare`), so Share as recipe records
them. Cars prepared before that have to be told: a different `length` gives another model, whose
pieces no longer match the map's object names and boxes.

## GTA V add-on recipes (`"kind": "addon"`)

A car from a GTA V add-on (a `dlc.rpf`, or a `.zip`/`.rar`/`.7z` holding one) needs no map: the add-on
already names its parts with GTA bones and shaders. Its recipe holds:

| Field | Meaning |
|---|---|
| `kind` | `"addon"`. |
| `model.page`, `title`, `author`, `license` | Where to download it and its terms, as its page gives them. |
| `model.file`, `bytes`, `sha256` | The exact download (the archive as downloaded, not the `dlc.rpf` inside). |
| `model.car` | The car's name inside the add-on (`<car>_hi.yft`); also the car folder's name. |
| `donor`, `build` | As above; `build.no_mid` too. |
| `expect.groups` | Triangles in each group the build cut (`game/custom/<car>/groups/*.npz`). |

`cook` checks the hash, runs `import_car.py build <download> --name <car> --donor <donor>`, then compares
the groups. Every count equal: the user has the same car as the recipe's (same download, tool commit,
Blender version and game version). A difference is only a warning: another Blender may thin a little
differently.

`share <car>` on a car built from an add-on writes such a recipe; fill in `model.page`, `author` and
`license` if the car has no `credits.json`.

Respect the add-on's terms: a recipe points people to the author's own page (they download it there),
and never holds the add-on's files or a built archive. Where the author forbids edits, say so in
`model.license` and keep the built car private.
