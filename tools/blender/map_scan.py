# List a detailed model's loose pieces for the model-map editor (tools/import/ui.py, step "Map parts").
#
#   blender -b --factory-startup --disable-autoexec --python tools/blender/map_scan.py -- <model> <out.json>
#
# Reads the model as tools/import/model_car_groups.py does (glTF importer or .blend), splits each mesh
# into loose pieces the same way (faces joined by edges), and writes, in Blender's world frame before
# the map's "import" scale and turn (the editor applies those, so the scan does not depend on the map):
#   objects:  every object: name, type, parent, material name, world position (empties)
#   pieces:   obj, mat, lo, hi, tris (count), first/count into the preview triangles
#   preview:  base64 float32 triangles (x, y, z per corner), thinned to about 250,000 in all
import base64
import json
import sys

import bmesh
import bpy
import numpy as np

args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[:2]
BUDGET = 250000  # triangles in the editor's 3D preview (the build always uses all)

bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith(".blend"):
    bpy.ops.wm.open_mainfile(filepath=src)
else:
    bpy.ops.import_scene.gltf(filepath=src)

objects = []
for ob in bpy.data.objects:
    mat = ob.data.materials[0].name if ob.type == "MESH" and ob.data.materials and ob.data.materials[0] else ""
    objects.append({"name": ob.name, "type": ob.type, "parent": ob.parent.name if ob.parent else "",
                    "mat": mat, "pos": [round(v, 5) for v in ob.matrix_world.translation]})

pieces, tri_sets = [], []
for ob in [o for o in bpy.data.objects if o.type == "MESH"]:
    mat = ob.data.materials[0].name if ob.data.materials and ob.data.materials[0] else ""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.transform(ob.matrix_world)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    seen = set()
    for f in bm.faces:
        if f in seen:
            continue
        stack, comp = [f], []
        seen.add(f)
        while stack:
            g = stack.pop()
            comp.append(g)
            for e in g.edges:
                for h in e.link_faces:
                    if h not in seen:
                        seen.add(h)
                        stack.append(h)
        tris = np.array([[tuple(v.co) for v in g.verts] for g in comp], np.float32)
        flat = tris.reshape(-1, 3)
        pieces.append({"obj": ob.name, "mat": mat, "lo": [round(float(v), 5) for v in flat.min(0)],
                       "hi": [round(float(v), 5) for v in flat.max(0)], "tris": len(tris)})
        tri_sets.append(tris)
    bm.free()

total = sum(len(t) for t in tri_sets) or 1
keep = min(1.0, BUDGET / total)
chunks, first = [], 0
for pc, tris in zip(pieces, tri_sets):
    n = len(tris)
    want = max(1, int(round(n * keep))) if n else 0
    if want < n:
        tris = tris[np.linspace(0, n - 1, want).astype(int)]
    pc["first"], pc["count"] = first, len(tris)
    first += len(tris)
    chunks.append(tris.reshape(-1))
buf = np.concatenate(chunks).astype("<f4") if chunks else np.zeros(0, "<f4")
json.dump({"model": src, "objects": objects, "pieces": pieces, "triangles": total, "kept": first,
           "preview": base64.b64encode(buf.tobytes()).decode()}, open(out, "w"))
print(f"map_scan: {len(objects)} objects, {len(pieces)} pieces, {total} triangles ({first} in the preview) -> {out}")
