# Make a downloaded car .glb ready for Import -> Detailed model: hub empties, metres, fewer triangles.
#
#   blender -b --factory-startup --python tools/blender/prepare_glb.py -- <in.glb> <out.glb> \
#       [--length=4.79] [--front=+y] [--target-tris=300000] [--weld=0.0001]
#
# What it does, without merging objects (the map needs each panel as its own loose piece):
# - scales the model uniformly so it is --length metres long (default: keep it if it is 3 to 6.5 m
#   already, else 4.6 m), and turns it so the front faces +Y;
# - welds vertices closer than --weld metres: many downloads store every triangle on vertices of its
#   own, which the map would see as one piece per triangle;
# - finds the four wheels: loose pieces that touch the ground, one group per corner; each corner's
#   hub is the middle of that group, and every loose piece inside that wheel's circle goes with it;
# - makes an empty per hub (wheel_lf, wheel_rf, wheel_lr, wheel_rr; left = -X) with the wheel pieces as
#   its children, so the build leaves them out and keeps the donor's wheels;
# - thins the body: first merges flat areas (Decimate, planar), then collapses the big opaque
#   objects by one ratio until they are near --target-tris. Glass (see-through materials) and small
#   objects keep every triangle: collapse turns double-layered glass into a mottle, and the build fits
#   glass to the donor's glass slot anyway. Materials and UVs stay;
# - writes <out.glb> and prints one PREP line per finding.
import sys

import bmesh
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
src, dst = argv[0], argv[1]
opts = dict(a[2:].split("=", 1) for a in argv[2:] if a.startswith("--"))
target = int(opts.get("target-tris", "300000"))
front = opts.get("front", "+y")


def say(*a):
    print("PREP", " ".join(str(x) for x in a))


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]

# Apply every transform and drop the importer's empties, so each mesh is in world space.
for o in meshes:
    mw = o.matrix_world.copy()
    o.parent = None
    o.data.transform(mw)
    o.matrix_world.identity()
for o in [o for o in bpy.context.scene.objects if o.type != "MESH"]:
    bpy.data.objects.remove(o)

# Turn so the front faces +Y.
turn = {"+y": None, "-y": (180, "Z"), "+x": (90, "Z"), "-x": (-90, "Z")}[front]
if turn:
    import math
    from mathutils import Matrix
    r = Matrix.Rotation(math.radians(turn[0]), 4, turn[1])
    for o in meshes:
        o.data.transform(r)


def bbox(vs):
    xs, ys, zs = zip(*vs)
    return Vector((min(xs), min(ys), min(zs))), Vector((max(xs), max(ys), max(zs)))


allv = [v.co.copy() for o in meshes for v in o.data.vertices]
mn, mx = bbox(allv)
length_now = mx.y - mn.y
length = float(opts["length"]) if "length" in opts else (length_now if 3.0 <= length_now <= 6.5 else 4.6)
s = length / length_now
centre = Vector(((mn.x + mx.x) / 2, (mn.y + mx.y) / 2, mn.z))
from mathutils import Matrix
m = Matrix.Scale(s, 4) @ Matrix.Translation(-centre)
for o in meshes:
    o.data.transform(m)
say(f"length {length_now:.3f} -> {length:.3f} m (scale {s:.5f}); ground at z 0")

# Weld: many exports store every triangle on vertices of its own, so nothing is joined by edges and
# the map would see one piece per triangle. 0.1 mm joins split normals, not panels with a gap.
weld = float(opts.get("weld", "0.0001"))
before = sum(len(o.data.vertices) for o in meshes)
for o in meshes:
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld)
    bm.to_mesh(o.data)
    bm.free()
say(f"welded vertices within {weld * 1000:.2f} mm: {before} -> {sum(len(o.data.vertices) for o in meshes)}")

# Loose pieces of every object: (object, face indices, bbox min, bbox max).
pieces = []
for o in meshes:
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.faces.ensure_lookup_table()
    seen = set()
    for f in bm.faces:
        if f.index in seen:
            continue
        stack, faces = [f], []
        seen.add(f.index)
        while stack:
            g = stack.pop()
            faces.append(g.index)
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in seen:
                        seen.add(h.index)
                        stack.append(h)
        vs = {v.co.copy().freeze() for i in faces for v in bm.faces[i].verts}
        a, b = bbox(vs)
        pieces.append((o, faces, a, b))
    bm.free()
say(f"{len(meshes)} objects, {len(pieces)} loose pieces")

# Tyres: pieces that touch the ground, not wider than a wheel, grouped by corner.
_, gmx = bbox([v.co for o in meshes for v in o.data.vertices])
half_w = gmx.x
ground = [p for p in pieces if p[2].z < 0.04 and (p[3].y - p[2].y) < 1.0 and abs(p[2].x + p[3].x) / 2 > 0.4 * half_w]
hubs = {}
for key, sx, sy in (("wheel_lf", -1, 1), ("wheel_rf", 1, 1), ("wheel_lr", -1, -1), ("wheel_rr", 1, -1)):
    grp = [p for p in ground if (p[2].x + p[3].x) * sx > 0 and (p[2].y + p[3].y) * sy > 0]
    if not grp:
        sys.exit(f"PREP ERROR no tyre found at {key}: is the model upright with its wheels on the ground?")
    a = Vector((min(p[2].x for p in grp), min(p[2].y for p in grp), min(p[2].z for p in grp)))
    b = Vector((max(p[3].x for p in grp), max(p[3].y for p in grp), max(p[3].z for p in grp)))
    hubs[key] = ((a + b) / 2, (b.z - a.z) / 2, a.x, b.x)
    c, r = hubs[key][0], hubs[key][1]
    say(f"{key}: hub ({c.x:.3f}, {c.y:.3f}, {c.z:.3f}) m, radius {r:.3f} m, width {b.x - a.x:.3f} m")
wb = (hubs["wheel_lf"][0].y + hubs["wheel_rf"][0].y - hubs["wheel_lr"][0].y - hubs["wheel_rr"][0].y) / 2
say(f"wheelbase {wb:.3f} m")


def wheel_of(p):
    for key, (c, r, x0, x1) in hubs.items():
        tol = 0.03
        if (p[2].x >= x0 - tol and p[3].x <= x1 + tol and abs(p[2].y - c.y) <= r + tol and abs(p[3].y - c.y) <= r + tol
                and p[2].z >= c.z - r - tol and p[3].z <= c.z + r + tol):
            return key
    return None


# Move each wheel's pieces into an object of its own under that wheel's empty.
by_obj = {}
for p in pieces:
    k = wheel_of(p)
    if k:
        by_obj.setdefault(p[0], {}).setdefault(k, []).extend(p[1])
empties = {}
for key, (c, *_ ) in hubs.items():
    e = bpy.data.objects.new(key, None)
    e.empty_display_type = "SPHERE"
    e.empty_display_size = 0.3
    e.location = c
    bpy.context.scene.collection.objects.link(e)
    empties[key] = e
moved = {k: 0 for k in hubs}
for o, per in by_obj.items():
    for key, faces in per.items():
        keep = set(faces)
        part = o.copy()
        part.data = o.data.copy()
        part.name = f"{key}_{o.name}"
        bpy.context.scene.collection.objects.link(part)
        bmp = bmesh.new()
        bmp.from_mesh(part.data)
        bmp.faces.ensure_lookup_table()
        bmesh.ops.delete(bmp, geom=[f for f in bmp.faces if f.index not in keep], context="FACES")
        bmp.to_mesh(part.data)
        bmp.free()
        part.data.transform(Matrix.Translation(-empties[key].location))
        part.parent = empties[key]
        moved[key] += len(faces)
    gone = {i for faces in per.values() for i in faces}
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in gone], context="FACES")
    bm.to_mesh(o.data)
    bm.free()
for key, n in moved.items():
    say(f"{key}: {n} faces moved under the empty")
for o in [o for o in meshes if len(o.data.polygons) == 0]:
    bpy.data.objects.remove(o)

# Thin the body (wheels are left out by the build, so they are thinned hard).
body = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.parent is None]
wheels = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.parent is not None]


def tris(o):
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


def apply_decimate(o, **kw):
    mod = o.modifiers.new("thin", "DECIMATE")
    for k, v in kw.items():
        setattr(mod, k, v)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=mod.name)


def triangulate(o):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()


total0 = sum(tris(o) for o in body)
# First merge flat areas (glass, flat panels keep their exact shape), then collapse what is left.
if total0 > target:
    for o in body:
        apply_decimate(o, decimate_type="DISSOLVE", angle_limit=0.0087, delimit={"MATERIAL", "SEAM", "SHARP", "UV"})
        triangulate(o)
    say(f"flat areas merged: {total0} -> {sum(tris(o) for o in body)} triangles")
total = sum(tris(o) for o in body)
# Small objects (glass, lamps, badges) keep every triangle; the big ones share what is left.
def see_through(o):
    ms = [sl.material for sl in o.material_slots if sl.material]
    return bool(ms) and all(getattr(m, "surface_render_method", "") == "BLENDED" or getattr(m, "blend_method", "OPAQUE") == "BLEND" for m in ms)


# Small objects (badges, lamps) and see-through ones (glass, often two close layers that collapse
# breaks into a mottle) keep every triangle; the big ones share what is left.
# Glass is not counted against the target: the build fits it to the donor's glass slot itself.
glass = [o for o in body if see_through(o)]
small = [o for o in body if tris(o) < 4000 and o not in glass]
say(f"kept whole: {len(glass)} see-through objects ({sum(tris(o) for o in glass)} triangles, not counted), "
    f"{len(small)} small objects ({sum(tris(o) for o in small)} triangles)")
big = [o for o in body if o not in glass and o not in small]
big_total = sum(tris(o) for o in big)
ratio = max(0.05, min(1.0, (target - sum(tris(o) for o in small)) / max(big_total, 1)))
for o, rr in [(o, ratio) for o in big] + [(o, 0.1) for o in wheels]:
    if rr >= 1.0:
        continue
    apply_decimate(o, ratio=rr, use_collapse_triangulate=True)
after = sum(tris(o) for o in body)
say(f"body triangles {total0} -> {after}, {after - sum(tris(o) for o in glass)} without glass (ratio {ratio:.3f}); wheels {sum(tris(o) for o in wheels)}")

bpy.ops.export_scene.gltf(filepath=dst, export_format="GLB", export_apply=True)
say(f"wrote {dst}")
