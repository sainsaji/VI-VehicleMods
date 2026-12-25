# Make a downloaded car .glb ready for Import -> Detailed model: hub empties, metres, fewer triangles.
#
#   blender -b --factory-startup --python tools/blender/prepare_glb.py -- <in.glb> <out.glb> \
#       [--length=4.79] [--front=auto|+y|-y|+x|-x] [--target-tris=300000] [--weld=0.0001]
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
front = opts.get("front", "auto")


def say(*a):
    print("PREP", " ".join(str(x) for x in a))


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
import re


def tris(o):
    return sum(len(p.vertices) - 2 for p in o.data.polygons)


def meshes_under(o):
    return [c for c in [o, *o.children_recursive] if c.type == "MESH"]


# The same car twice (a low-detail copy, "car" and "car.001"): keep the copy with the most triangles.
def base(name):
    n = re.sub(r"(_\d+)+$", "", name)
    return re.sub(r"\.\d{3}$", "", n), bool(re.search(r"\.\d{3}$", n))


# Helper shapes left in many exports (a light probe sphere, a ground plane, a cube): Blender's default
# primitive names with few triangles. They would set the ground and the size.
helpers = [o for o in bpy.context.scene.objects if o.type == "MESH" and tris(o) < 500
           and re.match(r"(icosphere|sphere|cube|plane|cylinder|circle|cone|torus|grid)(\.\d+)?(_\d+)*$", o.name, re.I)]
if helpers:
    say(f"dropped {len(helpers)} helper shapes: " + ", ".join(sorted({re.sub(r'[._].*', '', o.name) for o in helpers})))
    for o in helpers:
        bpy.data.objects.remove(o)


def span_y(objs):
    ys = [(o.matrix_world @ Vector(c)).y for o in objs for c in o.bound_box]
    return max(ys) - min(ys) if ys else 0.0


def box(objs):
    """World bounding box as (x0, y0, z0, x1, y1, z1); spans are judged against the car's length."""
    ps = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    if not ps:
        return (0.0,) * 6
    return tuple(min(p[i] for p in ps) for i in range(3)) + tuple(max(p[i] for p in ps) for i in range(3))


car_len = span_y([o for o in bpy.context.scene.objects if o.type == "MESH"])
for parent in [o for o in bpy.context.scene.objects if o.type != "MESH"] + [None]:
    # a copy of the car is a group (an empty with the car's objects under it), never a single mesh:
    # exports split one mesh into chunks named x.001, x.002 that each span the car
    kids = [c for c in bpy.context.scene.objects if c.parent == parent and c.type != "MESH"]
    groups = {}
    for c in kids:
        b_, dup = base(c.name)
        groups.setdefault(b_, []).append((c, dup))
    for b_, mem in groups.items():
        # only whole cars count: each member as long as most of the car
        mem = [m for m in mem if span_y(meshes_under(m[0])) > 0.6 * car_len]
        if len(mem) < 2 or not any(dup for _, dup in mem):
            continue
        mem = sorted(mem, key=lambda m: -sum(tris(x) for x in meshes_under(m[0])))
        keep_box, keep_tris = box(meshes_under(mem[0][0])), sum(tris(x) for x in meshes_under(mem[0][0]))
        for c, _ in mem[1:]:
            gone = meshes_under(c)
            # a copy is the same car again: about as many triangles, in about the same box. Groups that
            # only share a base name (the Uno's "Plan.006", "Plan.025": French for plane) are its parts
            n = sum(tris(x) for x in gone)
            b2 = box(gone)
            if n < 0.7 * keep_tris or max(abs(p - q) for p, q in zip(keep_box, b2)) > 0.1 * car_len:
                continue
            say(f"dropped a second copy of the car: {c.name} ({sum(tris(x) for x in gone)} triangles; kept {mem[0][0].name})")
            for x in gone:
                bpy.data.objects.remove(x)

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]

# Skinned models (GTA-style rigs: wheels and doors on bones): bake the rest pose into the meshes,
# so every part sits where it shows, then drop the bones.
skinned = 0
for o in meshes:
    for m in [m for m in o.modifiers if m.type == "ARMATURE"]:
        if o.data.shape_keys:
            o.shape_key_clear()
        if o.data.users > 1:
            o.data = o.data.copy()
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.modifier_apply(modifier=m.name)
        skinned += 1
if skinned:
    say(f"baked the bones into {skinned} skinned objects")

# Which way is the front? With --front=auto, named bones and empties decide (GTA-style rigs and many
# downloads have bumper_f, headlight_l, steeringwheel, wheel_lf...); without any, +Y.
if front == "auto":
    named = [(o.name, o.matrix_world.translation.copy()) for o in bpy.context.scene.objects if o.type == "EMPTY"]
    for arm in [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]:
        named += [(b.name, arm.matrix_world @ b.head_local) for b in arm.data.bones]
    fr = [v for n, v in named if re.search(r"bumper_f|headlight|steer|bonnet|hood|grille|wheel_[lr]f|hub_[lr]f", n, re.I)]
    rr = [v for n, v in named if re.search(r"bumper_r|taillight|boot|trunk|exhaust|wheel_[lr]r|hub_[lr]r", n, re.I)]
    front = "+y"
    if fr and rr:
        d = sum(fr, Vector()) / len(fr) - sum(rr, Vector()) / len(rr)
        front = ("+x" if d.x > 0 else "-x") if abs(d.x) > abs(d.y) else ("+y" if d.y > 0 else "-y")
        say(f"front faces {front} (from {len(fr)} front and {len(rr)} rear names such as bumper_f, wheel_lf)")
    else:
        front = "lamps"  # decided below from the tail lights, once the meshes are in place

# Apply every transform and drop the importer's empties, so each mesh is in world space.
for o in meshes:
    mw = o.matrix_world.copy()
    if o.data.users > 1:  # instanced meshes (a wheel used four times) get data of their own first
        o.data = o.data.copy()
    o.parent = None
    o.data.transform(mw)
    o.matrix_world.identity()
for o in [o for o in bpy.context.scene.objects if o.type != "MESH"]:
    bpy.data.objects.remove(o)

# No part names: red materials at one end of the car are tail lights, so that end is the rear.
if front == "lamps":
    def reddish(m):
        if not m or not m.use_nodes:
            return False
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if not bsdf:
            return False
        r, g, b, _ = bsdf.inputs["Base Color"].default_value
        return r > 0.35 and g < 0.4 * r and b < 0.4 * r

    allv = [o.matrix_world @ v.co for o in meshes for v in o.data.vertices]
    ys = [v.y for v in allv]
    xs_ = [v.x for v in allv]
    y0, y1, x0_, x1_ = min(ys), max(ys), min(xs_), max(xs_)
    ends = {"+y": 0.0, "-y": 0.0, "+x": 0.0, "-x": 0.0}
    long_y = (y1 - y0) >= (x1_ - x0_)
    lo_, hi_ = (y0, y1) if long_y else (x0_, x1_)
    cut = 0.2 * (hi_ - lo_)
    for o in meshes:
        reds = {i for i, sl in enumerate(o.material_slots) if reddish(sl.material)}
        if not reds:
            continue
        for poly in o.data.polygons:
            if poly.material_index in reds:
                c = poly.center
                t = c.y if long_y else c.x
                if t > hi_ - cut:
                    ends["+y" if long_y else "+x"] += poly.area
                elif t < lo_ + cut:
                    ends["-y" if long_y else "-x"] += poly.area
    rear = max(ends, key=ends.get)
    if ends[rear] > 0:
        front = {"+y": "-y", "-y": "+y", "+x": "-x", "-x": "+x"}[rear]
        say(f"front faces {front} (the red tail lights are at the {rear} end)")
    else:
        front = "+y"
        say("front: no part names or tail lights tell it, so +Y is taken "
            "(if the FRONT arrow in step 3 points at the back, prepare again with the other front)")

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
def tyre_like(p):
    dy, dz = p[3].y - p[2].y, p[3].z - p[2].z
    return p[2].z < 0.06 and 0.25 <= dy < 1.0 and dz >= 0.25 and abs(p[2].x + p[3].x) / 2 > 0.4 * half_w


ground = [p for p in pieces if tyre_like(p)]
hubs = {}
missing = []
for key, sx, sy in (("wheel_lf", -1, 1), ("wheel_rf", 1, 1), ("wheel_lr", -1, -1), ("wheel_rr", 1, -1)):
    grp = [p for p in ground if (p[2].x + p[3].x) * sx > 0 and (p[2].y + p[3].y) * sy > 0]
    if not grp:
        missing.append(key)
        continue
    a = Vector((min(p[2].x for p in grp), min(p[2].y for p in grp), min(p[2].z for p in grp)))
    b = Vector((max(p[3].x for p in grp), max(p[3].y for p in grp), max(p[3].z for p in grp)))
    hubs[key] = ((a + b) / 2, (b.z - a.z) / 2, a.x, b.x)
    c, r = hubs[key][0], hubs[key][1]
    say(f"{key}: hub ({c.x:.3f}, {c.y:.3f}, {c.z:.3f}) m, radius {r:.3f} m, width {b.x - a.x:.3f} m")
# GTA-style models carry the left wheels only (the game copies them to the right): a corner without a
# tyre takes the other side's hub, mirrored. The build uses the donor's wheels, so only the hub matters.
mirror = {"wheel_lf": "wheel_rf", "wheel_rf": "wheel_lf", "wheel_lr": "wheel_rr", "wheel_rr": "wheel_lr"}
for key in missing:
    other = hubs.get(mirror[key])
    if not other:
        for q in sorted(pieces, key=lambda q: q[2].z)[:15]:
            say(f"  low piece {q[0].name}: x {q[2].x:.2f}..{q[3].x:.2f} y {q[2].y:.2f}..{q[3].y:.2f} z {q[2].z:.2f}..{q[3].z:.2f}")
        sys.exit(f"PREP ERROR no tyre found at {key} nor on the other side: only cars with four wheels on the ground "
                 "are supported (is it upright?)")
    c, r, x0, x1 = other
    hubs[key] = (Vector((-c.x, c.y, c.z)), r, -x1, -x0)
    say(f"{key}: no tyre there, the hub of {mirror[key]} mirrored ({-c.x:.3f}, {c.y:.3f}, {c.z:.3f}) m")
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
