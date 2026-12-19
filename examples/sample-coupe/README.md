# Sample coupe

A simple two-door coupe made for this tool, so a first build needs no download. It is generated from
code by `tools/import/make_sample_car.py`, contains nothing from a game or another model, and is
released under CC0: use it however you like.

- `sample_coupe.glb`: 34 objects, about 1,600 triangles. One object per panel (body, roof, doors,
  bonnet, boot, windows, lamps, seats...), one material each, and four wheel-hub empties
  (`Wheel FL`, `Wheel FR`, `Wheel RL`, `Wheel RR`) with the tyres and rims as their children.
- Its model map: `tools/import/models/sample_coupe.json`.

In the web interface: **Setup → Open the sample coupe**, or **Import → Sample coupe**. On the command line:

```sh
python tools/import/import_car.py build examples/sample-coupe/sample_coupe.glb \
  --map tools/import/models/sample_coupe.json --name sample --donor coquette_hatch
```

It builds on the Coquette with all four opening parts and passes the offline checks.
