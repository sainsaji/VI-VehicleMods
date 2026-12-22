# A car pack model (openrage's glTF export of a GTA VI _hi fragment, tools/import/pack_cars.py export) made
# ready for Map parts: one .glb in metres, front +Y, Z up, ground at 0, hub empties, materials named by role.
#
#   blender -b --factory-startup --python tools/blender/pack_car_glb.py -- <car_hi.gltf> <out.glb>
#
# - The skin is baked (rest pose) and the armature dropped; empties wheel_lf/rf/lr/rr go where the wheel
#   bones are (the car's own wheels are separate models in GTA VI and the build keeps the donor's anyway).
# - Ground: the hubs' height minus the wheel radius (the Coquette's 0.34 m, or --radius).
# - Materials by the GTA VI shader the export names in each material's extras:
#     FA9CC069 vehicle_vehglass -> "glass";  03B27476 lamp housings and emitters -> "lamp";
#     389206D1 lamp glass -> "lens";  4AA38282, the shared vehicle shader, split per face by the material
#     index in COLOR_0.w (measured 2026-12-17: paint 0-3, 61, 62; cabin 40-57, 173-206) -> "paint",
#     "interior" or "trim_4aa_<index>";  any other shader -> "trim_<hash>" (Guess roles decides by place).
# Prints PACK lines: what it found.
import json
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[0], args[1]
opts = dict(a[2:].split("=", 1) for a in args[2:] if a.startswith("--") and "=" in a)
RADIUS = float(opts.get("radius", 0.34))


def say(msg):
    print("PACK", msg, flush=True)


gl = json.load(open(src, encoding="utf-8"))
SHADER = {m["name"]: m.get("extras", {}).get("rage", {}).get("shader", "").replace("hash_", "")
          for m in gl.get("materials", [])}

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
scene = bpy.context.scene

arms = [o for o in scene.objects if o.type == "ARMATURE"]
if not arms:
    sys.exit("no skeleton in the export: is this a vehicle fragment?")
arm = arms[0]
bones = {b.name: arm.matrix_world @ b.head_local for b in arm.data.bones}
missing = [k for k in ("wheel_lf", "wheel_rf", "wheel_lr", "wheel_rr") if k not in bones]
if missing:
    sys.exit(f"no wheel bones {missing}: not a car")

# Which opening part each face belongs to, from its vertices' bones and their ancestors (a door's
# window and door card hang under the door bone). Stored as a face attribute before the skin is baked.
PART_BONES = {"door_dside_f": 1, "door_pside_f": 2, "bonnet": 3, "boot": 4, "mirror_l": 5, "mirror_r": 6}
PART_NAMES = {0: "body", 1: "door_d", 2: "door_p", 3: "bonnet", 4: "boot", 5: "mirror_d", 6: "mirror_p"}


def bone_part(b):
    while b is not None:
        if b.name in PART_BONES:
            return PART_BONES[b.name]
        b = b.parent
    return 0


PART_OF_BONE = {b.name: bone_part(b) for b in arm.data.bones}
part_faces = {}
meshes = [o for o in scene.objects if o.type == "MESH"]
for o in meshes:
    me = o.data
    names = {g.index: g.name for g in o.vertex_groups}
    vpart = []
    for v in me.vertices:
        best = max(v.groups, key=lambda e: e.weight, default=None)
        vpart.append(PART_OF_BONE.get(names.get(best.group), 0) if best else 0)
    attr = me.attributes.new("vimod_part", "INT", "FACE")
    for p in me.polygons:
        votes = [vpart[i] for i in p.vertices]
        part = max(set(votes), key=votes.count)
        attr.data[p.index].value = part
        part_faces[part] = part_faces.get(part, 0) + 1
say("parts from bones: " + ", ".join(f"{PART_NAMES[k]} {n}" for k, n in sorted(part_faces.items())))

# Bake the skin into the meshes, in world space.
for o in meshes:
    bpy.context.view_layer.objects.active = o
    for m in list(o.modifiers):
        if m.type == "ARMATURE":
            bpy.ops.object.modifier_apply(modifier=m.name)
    mw = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = mw
    o.data.transform(o.matrix_world)
    o.matrix_world = Matrix.Identity(4)
    o.vertex_groups.clear()

# The frame: GTA cars face +Y with +X to the right already. Ground at the hubs less the wheel radius.
hub_z = sum(bones[k].z for k in ("wheel_lf", "wheel_rf", "wheel_lr", "wheel_rr")) / 4
front_y = (bones["wheel_lf"].y + bones["wheel_rf"].y) / 2
rear_y = (bones["wheel_lr"].y + bones["wheel_rr"].y) / 2
flip = front_y < rear_y
shift = Vector((0, 0, -(hub_z - RADIUS)))
turn = Matrix.Rotation(3.14159265, 4, "Z") if flip else Matrix.Identity(4)
move = Matrix.Translation(shift) @ turn
for o in meshes:
    o.data.transform(move)
say(f"wheelbase {abs(front_y - rear_y):.3f} m, hubs at z {hub_z:.3f}, ground moved by {shift.z:+.3f}"
    + (", turned 180 (front was -Y)" if flip else ""))

# Materials by role.
PAINT = set(range(0, 4)) | {61, 62}
CABIN = set(range(40, 58)) | set(range(173, 207))
FIXED = {"FA9CC069": "glass", "03B27476": "lamp", "389206D1": "lens"}
mats = {}


def material(name, like=None):
    if name not in mats:
        m = (like.copy() if like else bpy.data.materials.new(name))
        m.name = name
        mats[name] = m
    return mats[name]


counts = {}
for o in meshes:
    me = o.data
    col = me.color_attributes.get("Color") or (me.color_attributes[0] if len(me.color_attributes) else None)
    bm = bmesh.new()
    bm.from_mesh(me)
    layer = None
    if col is not None:
        dom = col.domain
        layers = bm.loops.layers if dom == "CORNER" else bm.verts.layers
        layer = (layers.float_color.get(col.name) or layers.color.get(col.name))
    slots = [s.material for s in o.material_slots]
    new_slots, slot_of = [], {}
    for f in bm.faces:
        src_mat = slots[f.material_index] if f.material_index < len(slots) else None
        base = src_mat.name.split(".")[0] if src_mat else ""
        sh = SHADER.get(base, "")
        role = FIXED.get(sh)
        if role is None and sh == "4AA38282":
            idx = None
            if layer is not None:
                if col.domain == "CORNER":
                    a = sum(l[layer][3] for l in f.loops) / len(f.loops)
                else:
                    a = sum(v[layer][3] for v in f.verts) / len(f.verts)
                idx = round(a * 255)
            role = "paint" if idx in PAINT else "interior" if idx in CABIN else f"trim_4aa_{idx}"
        elif role is None:
            role = f"trim_{sh.lower() or 'none'}"
        if role not in slot_of:
            slot_of[role] = len(new_slots)
            new_slots.append(material(role, src_mat))
        f.material_index = slot_of[role]
        counts[role] = counts.get(role, 0) + 1
    # slots first: clearing them after writing the faces would reset every face's index
    me.materials.clear()
    for m in new_slots:
        me.materials.append(m)
    bm.to_mesh(me)
    bm.free()
for role, n in sorted(counts.items(), key=lambda x: -x[1]):
    say(f"material {role}: {n} faces")

# One material per object, as the map scan and the build read a model (an object's first material).
for o in meshes:
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.separate(type="MATERIAL")
    bpy.ops.object.mode_set(mode="OBJECT")
meshes = [o for o in scene.objects if o.type == "MESH"]
for o in meshes:
    used = {p.material_index for p in o.data.polygons}
    if len(used) == 1:
        m = o.data.materials[used.pop()]
        o.data.materials.clear()
        o.data.materials.append(m)
        o.name = f"{m.name}_obj"
# ... and one opening part per object, named "<part>__<material>": the map's parts.by_object sends
# such objects to their part whole (pack_cars.py writes it).
for o in list(meshes):
    attr = o.data.attributes.get("vimod_part")
    parts = sorted({d.value for d in attr.data}) if attr else []
    for part in parts:
        if part == 0:
            continue
        bpy.ops.object.select_all(action="DESELECT")
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        for p in o.data.polygons:
            p.select = attr.data[p.index].value == part
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_mode(type="FACE")
        bpy.ops.object.mode_set(mode="OBJECT")
        for p in o.data.polygons:
            p.select = o.data.attributes["vimod_part"].data[p.index].value == part
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.separate(type="SELECTED")
        bpy.ops.object.mode_set(mode="OBJECT")
        new = [x for x in bpy.context.selected_objects if x is not o]
        for x in new:
            x.name = f"{PART_NAMES[part]}__{x.data.materials[0].name if x.data.materials else 'none'}"
        attr = o.data.attributes.get("vimod_part")
meshes = [o for o in scene.objects if o.type == "MESH" and len(o.data.polygons)]
for o in [o for o in scene.objects if o.type == "MESH" and not len(o.data.polygons)]:
    bpy.data.objects.remove(o, do_unlink=True)
say(f"{len(meshes)} objects, one material and one part each")

# Weld each object's vertices closer than WELD: GTA meshes repeat a vertex along every UV and normal seam,
# which spends the donor's vertex budgets and lets thinning pull the two sides of a seam apart (cracks).
WELD = float(opts.get("weld", 0.0001))
before = sum(len(o.data.vertices) for o in meshes)
for o in meshes:
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=WELD)
    bm.to_mesh(o.data)
    bm.free()
say(f"welded at {WELD * 1000:.1f} mm: {before} -> {sum(len(o.data.vertices) for o in meshes)} vertices")

# Drop the skeleton and any other empties; add the hub empties.
for o in list(scene.objects):
    if o.type != "MESH":
        bpy.data.objects.remove(o, do_unlink=True)
for key in ("wheel_lf", "wheel_rf", "wheel_lr", "wheel_rr"):
    e = bpy.data.objects.new(key, None)
    e.empty_display_type = "SPHERE"
    e.empty_display_size = 0.3
    e.location = move @ bones[key]
    scene.collection.objects.link(e)
    say(f"{key} at ({e.location.x:+.3f}, {e.location.y:+.3f}, {e.location.z:+.3f})")

lo = Vector((min(v.co[i] for o in meshes for v in o.data.vertices) for i in range(3)))
hi = Vector((max(v.co[i] for o in meshes for v in o.data.vertices) for i in range(3)))
say(f"size {hi.x - lo.x:.2f} x {hi.y - lo.y:.2f} x {hi.z - lo.z:.2f} m (width x length x height), "
    f"lowest point z {lo.z:+.3f}")
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB", export_apply=True, export_yup=True,
                          export_skins=False, export_morph=False, export_animations=False)
say(f"wrote {out}")
