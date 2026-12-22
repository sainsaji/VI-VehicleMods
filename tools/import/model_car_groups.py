# Cut a detailed car model (.glb / .gltf / .blend) into a donor's geometry-slot groups, by part.
#
#   blender -b --factory-startup --disable-autoexec --python tools/import/model_car_groups.py -- \
#       <model> <model map .json> <out dir> group=max_verts:max_tris ...
#
# The model map (tools/import/models/*.json) gives each material a role (paint, black, chrome, accent,
# glass, lens, lamp, interior, engine, underside, drop) and boxes for the moving parts (doors, mirrors,
# bonnet, boot). The model must be split by panel into loose pieces: a piece goes wholly to one part,
# nothing is cut through. Each part (part + bone + finish) is welded and thinned on its own, slivers
# made by the thinning are dropped, and each group is saved as <out>/<group>.npz (pos, nrm, uv, idx,
# tag, tags) for tools/import/transplant_groups.py, tags "<finish>@b.<bone>".
# Frame of the output: the donor's (X right, +Y front, Z up), wheel hubs on the donor's wheel bones
# (VIMOD_DONOR_AXLES = front y, rear y, hub z; half track unused), scaled uniformly to the wheelbase.
# Also writes <out>/hinges.json: where the doors' and the boot's hinges are on the new body.
import json
import re
import math
import os
import sys

import bmesh
import bpy
import mathutils
import numpy as np
from mathutils.bvhtree import BVHTree

args = sys.argv[sys.argv.index("--") + 1:]
src, map_path, out_dir = args[:3]
budgets = {k: tuple(int(x) for x in v.split(":")) for k, v in (a.split("=") for a in args[3:])}
CM = json.load(open(map_path))
P = CM["parts"]
AXLES = [float(x) for x in os.environ.get("VIMOD_DONOR_AXLES", "1.470,-1.476,-0.0525").split(",")]
os.makedirs(out_dir, exist_ok=True)

# ---- load and put in the model frame (metres, +Y front, Z up) --------------------------------------
bpy.ops.wm.read_factory_settings(use_empty=True)
if src.endswith(".blend"):
    bpy.ops.wm.open_mainfile(filepath=src)
else:
    bpy.ops.import_scene.gltf(filepath=src)
imp = CM.get("import", {})
M0 = mathutils.Matrix.Rotation(math.radians(imp.get("turn_z_deg", 0)), 4, "Z") @ mathutils.Matrix.Scale(imp.get("scale", 1), 4)

wheel_objs, hubs = set(), []
for name in CM["wheels"]["empties"]:
    e = bpy.data.objects[name]
    hubs.append(M0 @ e.matrix_world.translation)
    for c in e.children_recursive:
        wheel_objs.add(c.name)
front = [h for h in hubs if h.y > 0]
rear = [h for h in hubs if h.y < 0]
fy, ry = sum(h.y for h in front) / len(front), sum(h.y for h in rear) / len(rear)
hz = sum(h.z for h in hubs) / len(hubs)
SCALE = (AXLES[0] - AXLES[1]) / (fy - ry)
# model frame -> donor frame
FIT = (mathutils.Matrix.Translation((0, (AXLES[0] + AXLES[1]) / 2, AXLES[2])) @ mathutils.Matrix.Scale(SCALE, 4)
       @ mathutils.Matrix.Translation((0, -(fy + ry) / 2, -hz)))
print(f"wheelbase {fy - ry:.3f} m -> {AXLES[0] - AXLES[1]:.3f} m: scale {SCALE:.4f}; hub z {hz:.3f}")


def role_of(key):
    for pat, role in CM["materials"]:
        if pat in key:
            return role
    return "black"


# ---- loose pieces ----------------------------------------------------------------------------------
pieces = []  # dict(obj, role, tris (n,3,3) model frame, bbox)
BADGE = []   # (3 positions, 3 UVs) of each badge triangle, model frame
for ob in [o for o in bpy.data.objects if o.type == "MESH"]:
    if ob.name in imp.get("drop_objects", []) or ob.name in wheel_objs:
        continue
    mat = ob.data.materials[0].name if ob.data.materials else ""
    key = ob.name + "|" + mat
    role = role_of(key)
    if role == "drop":
        continue
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bm.transform(M0 @ ob.matrix_world)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    if role == "badge":
        # badges keep their own UVs (their atlas goes into the donor's badge texture): no thinning
        uvl = bm.loops.layers.uv.active
        for f in bm.faces:
            BADGE.append(([tuple(l.vert.co) for l in f.loops], [tuple(l[uvl].uv) for l in f.loops] if uvl else [(0, 0)] * 3))
        bm.free()
        continue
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
        tris = np.array([[tuple(v.co) for v in g.verts] for g in comp], np.float64)
        flat = tris.reshape(-1, 3)
        pieces.append({"obj": ob.name, "role": role, "tris": tris, "lo": flat.min(0), "hi": flat.max(0)})
    bm.free()
print(f"{len(pieces)} pieces, {sum(len(p['tris']) for p in pieces)} triangles")


def within(v, rng):
    return rng[0] <= v <= rng[1]


def part_of(pc):
    lo, hi, role = pc["lo"], pc["hi"], pc["role"]
    c = (lo + hi) / 2
    one_side = lo[0] * hi[0] >= 0 or min(abs(lo[0]), abs(hi[0])) < 0.02
    ax0, ax1 = sorted((abs(lo[0]), abs(hi[0])))
    side = "d" if c[0] < 0 else "p"
    # objects named as a part go to it whole (parts.by_object; model_map.part_of has the same rules)
    for prefix, part in (P.get("by_object") or {}).items():
        if pc["obj"].startswith(prefix):
            return part
    if any(pc["obj"] == o or pc["obj"].startswith(o + ".") for o in P["bonnet"].get("objects", [])):
        return "bonnet"
    m = P["mirror"]
    if one_side and ax1 > m["abs_x_min"] and within(c[1], m["centre_y"]) and within(c[2], m["centre_z"]):
        return "mirror_" + side
    d = P["door"]
    if (one_side and not any(s in pc["obj"] for s in d.get("not_objects", []))
            and ax0 >= d["abs_x"][0] and ax1 <= d["abs_x"][1]
            and (ax0 >= d["inner_x_or_long"][0] or hi[1] - lo[1] > d["inner_x_or_long"][1])
            and lo[1] >= d["y"][0] and hi[1] <= d["y"][1] and lo[2] >= d["z"][0] and hi[2] <= d["z"][1]):
        return "door_" + side
    b = P["boot"]
    if max(abs(lo[0]), abs(hi[0])) <= b["abs_x_max"] and lo[1] >= b["y"][0] and hi[1] <= b["y"][1] and lo[2] >= b["z_min"]:
        return "boot"
    n = P["bonnet"]
    if (role in n["roles"] and lo[1] >= n["y_min"] and lo[2] >= n["z_min"] and hi[0] - lo[0] > n["min_width"]
            and abs(c[0]) < n["abs_centre_x_max"]):
        return "bonnet"
    return "body"


for pc in pieces:
    pc["part"] = part_of(pc)

# boot: only pieces near the hatch's top surface (the luggage tub under a glass hatch stays)
cand = [pc for pc in pieces if pc["part"] == "boot"]
if cand:
    verts, polys = [], []
    for pc in cand:
        for t in pc["tris"]:
            polys.append([len(verts), len(verts) + 1, len(verts) + 2])
            verts += [mathutils.Vector(x) for x in t]
    tree = BVHTree.FromPolygons(verts, polys)
    for pc in cand:
        pts = np.unique(pc["tris"].reshape(-1, 3), axis=0)
        near = 0
        for x in pts:
            hit = tree.ray_cast(mathutils.Vector((x[0], x[1], 5.0)), mathutils.Vector((0, 0, -1)))
            near += hit[0] is None or x[2] >= hit[0].z - P["boot"]["surface"]
        if near < 0.7 * len(pts):
            pc["part"] = "body"

# ---- group, finish and bone of each piece ------------------------------------------------------------
LR = lambda x: "l" if x < 0 else "r"          # noqa: E731
DP = lambda x: "dside" if x < 0 else "pside"  # noqa: E731
TRIM = ("black", "chrome", "accent")


def place(pc):
    """(group, finish, bone) of a piece, or None to drop it."""
    role, part, lo, hi = pc["role"], pc["part"], pc["lo"], pc["hi"]
    c = (lo + hi) / 2
    if part.startswith(("door_", "mirror_")):
        bone = ("door_%s_f" % DP(c[0])) if part.startswith("door_") else ("mirror_" + LR(c[0]))
        if role == "paint":
            return "paintdoor", "paint", bone
        if role == "glass":
            # door windows: dark trim on the door bone. Glass-shader vertices on a door or boot bone make the
            # game's glass system throw fanned dark sheets when the part opens (2026-12-10). Mirror glass: chrome
            return ("trimdoor", "black", bone) if part.startswith("door_") else ("trimdoor", "chrome", bone)
        if role in ("lamp", "lens"):
            return "trimdoor", "chrome", bone
        return "trimdoor", role if role in TRIM else "black", bone
    if part in ("bonnet", "boot"):
        bone = part + "_mesh"
        if role == "paint":
            return "paint", "paint", bone
        if role == "glass":
            return "trim_b", "black", bone  # see the door windows above
        return "trim_b", role if role in TRIM else "black", bone
    if role == "paint":
        return "paint", "paint", "bodyshell"
    if role in TRIM:
        return ("trim_a" if hi[2] <= P["underside_z_max"] else "trim_b"), role, "bodyshell"
    if role == "underside":
        return "trim_a", "black", "chassis"
    if role == "engine":
        return "trim_a", "black", "chassis"
    if role == "lamp":
        if c[1] > P["lamp_y"][0]:
            return "lamps", "lamp", "headlight_" + LR(c[0])
        if c[1] < P["lamp_y"][1]:
            return "lamps", "lamp", "taillight_" + LR(c[0])
        return "int_a", "int", "Interior"   # cabin displays and lights
    if role in ("glass", "lens"):
        if c[1] > P["lens_front_y_min"]:
            return "lens_f", "lens", f"headlight_{LR(c[0])}_glass"
        if c[1] < P["lens_rear_y_max"]:
            return "lens_r", "lens", f"taillight_{LR(c[0])}_glass"
        return "glass", "glass", "bodyshell"
    if role == "interior":
        s = P["seats"]
        ax0, ax1 = sorted((abs(lo[0]), abs(hi[0])))
        in_seat = (lo[0] * hi[0] >= 0 and ax0 >= s["abs_x"][0] and ax1 <= s["abs_x"][1] and lo[1] >= s["y"][0]
                   and hi[1] <= s["y"][1] and lo[2] >= s["z"][0] and hi[2] <= s["z"][1])
        if in_seat:
            return "int_b", "int", "Interior"
        return ("int_c" if hi[2] <= P.get("floor_z_max", -1) else "int_a"), "int", "Interior"
    return "trim_b", "black", "bodyshell"


# a donor without a slot for a group takes it into the next one (tags keep each part on its own bone)
FALLBACK = {"int_c": "int_a", "int_b": "int_a", "paintdoor": "paint", "trimdoor": "trim_b", "lens_f": "lens_r",
            "lens_r": "lens_f", "trim_a": "trim_b"}
parts = {}  # group -> tag -> list of triangle arrays (donor frame)
FITN = np.array(FIT, np.float64)
for pc in pieces:
    pl = place(pc)
    if pl is None:
        continue
    grp, finish, bone = pl
    seen = set()
    while grp not in budgets and grp in FALLBACK and grp not in seen:
        seen.add(grp)
        grp = FALLBACK[grp]
    t = pc["tris"].reshape(-1, 3)
    t = (np.c_[t, np.ones(len(t))] @ FITN.T)[:, :3].reshape(-1, 3, 3)
    parts.setdefault(grp, {}).setdefault(f"{finish}@b.{bone}", []).append(t)

# hinges on the new body (donor frame): the doors' front edge, the boot's front top edge
hinges = {}
for grp in ("paintdoor",):
    for tag, ts in parts.get(grp, {}).items():
        bone = tag.split("@b.")[1]
        if bone.startswith("door_"):
            a = np.concatenate(ts).reshape(-1, 3)
            mid = a[(a[:, 2] > np.percentile(a[:, 2], 30)) & (a[:, 2] < np.percentile(a[:, 2], 70))]
            if not len(mid):  # a low-poly door (the sample coupe's) has no points between top and bottom
                mid = a
            front = mid[mid[:, 1] > mid[:, 1].max() - 0.05]
            hinges[bone] = [float(front[:, 0].mean()), float(mid[:, 1].max()), None]
boot = [np.concatenate(ts).reshape(-1, 3) for g in parts.values() for tag, ts in g.items() if tag.endswith("@b.boot_mesh")]
if boot:
    a = np.concatenate(boot)
    fr = a[a[:, 1] > a[:, 1].max() - 0.05]
    hinges["boot"] = [0.0, float(a[:, 1].max()), float(fr[:, 2].max())]
bonnet = [np.concatenate(ts).reshape(-1, 3) for g in parts.values() for tag, ts in g.items() if tag.endswith("@b.bonnet_mesh")]
if bonnet:
    a = np.concatenate(bonnet)
    rear = a[a[:, 1] < a[:, 1].min() + 0.05]
    hinges["bonnet"] = [0.0, float(a[:, 1].min()), float(rear[:, 2].max())]
json.dump({"scale": SCALE, "hinges": hinges}, open(os.path.join(out_dir, "hinges.json"), "w"), indent=1)
print("hinges", hinges)

# ---- the donor's own bone names ---------------------------------------------------------------------
# The rules above speak the Tulip's names. Another donor may spell a bone otherwise ("interior"), lack a
# _mesh child (the Coquette's hatch is on "boot" itself), or need a bone moved (profile alias).
ALIAS = dict(x.split("=") for x in os.environ.get("VIMOD_BONE_ALIAS", "").split(",") if "=" in x)
donor_gltf = os.environ.get("VIMOD_TULIP_GLTF")
if donor_gltf:
    _d = json.load(open(donor_gltf))
    DONOR = {_d["nodes"][j]["name"] for j in _d["skins"][0]["joints"]}
    LOWER = {b.lower(): b for b in DONOR}

    def donor_bone(b):
        b = ALIAS.get(b, b)
        if b in DONOR:
            return b
        m = re.fullmatch(r"(.+)_([lr])_glass", b)
        for alt in (LOWER.get(b.lower()), b[:-5] if b.endswith("_mesh") else None,
                    f"{m.group(1)}_glass_{m.group(2)}" if m else None):
            if alt in DONOR:
                return alt
        return "bodyshell"

    renamed, new_parts = {}, {}
    for grp, tags in parts.items():
        for tag, ts in tags.items():
            fin, b = tag.split("@b.")
            nb = donor_bone(b)
            if nb != b:
                renamed[b] = nb
            new_parts.setdefault(grp, {}).setdefault(f"{fin}@b.{nb}", []).extend(ts)
    parts = new_parts
    print("donor bones:", renamed)

# ---- thin each part on its own ------------------------------------------------------------------------


# Interior and door-card groups: loose pieces smaller than this (bounding-box diagonal, m) are dropped
# before thinning (screws, clips, tiny buttons), so the budget goes to what shows.
MIN_PIECE = float(os.environ.get("VIMOD_MIN_PIECE", "0.02"))
PRUNED = {}


def drop_small_pieces(bm, name):
    seen, small = set(), []
    for f0 in bm.faces:
        if f0.index in seen:
            continue
        island, stack = [], [f0]
        seen.add(f0.index)
        while stack:
            f = stack.pop()
            island.append(f)
            for e in f.edges:
                for g in e.link_faces:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        co = np.array([v.co for f in island for v in f.verts])
        if np.linalg.norm(co.max(0) - co.min(0)) < MIN_PIECE:
            small += island
    if small:
        bmesh.ops.delete(bm, geom=small, context="FACES")
        PRUNED[name] = len(small)


def part_mesh(ts, name):
    bm = bmesh.new()
    for t in np.concatenate(ts):
        vs = [bm.verts.new(p) for p in t]
        try:
            bm.faces.new(vs)
        except ValueError:
            pass
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)   # weld inside this part only
    if MIN_PIECE > 0 and name.startswith(("int_", "trimdoor")):
        bm.faces.ensure_lookup_table()
        bm.faces.index_update()
        drop_small_pieces(bm, name)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.set_sharp_from_angle(angle=sharp_angle(name))
    for poly in me.polygons:
        poly.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


# Hard-edge angle: a vertex is split on a sharper edge. Interior parts use a wider angle: fewer split
# vertices, so more triangles fit the slot's vertex count (interior slots ran out of vertices first).
SHARP_DEG = 35.0
SHARP_DEG_INTERIOR = float(os.environ.get("VIMOD_SHARP_INTERIOR", "60"))


def sharp_angle(name):
    return math.radians(SHARP_DEG_INTERIOR if name.startswith("int_") else SHARP_DEG)


def corners(ob):
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    me.set_sharp_from_angle(angle=sharp_angle(ob.name))
    me.calc_loop_triangles()
    cn = me.corner_normals
    key_index, pos, nrm, out = {}, [], [], []
    for lt in me.loop_triangles:
        tri = []
        for li in lt.loops:
            v = me.vertices[me.loops[li].vertex_index].co
            nn = cn[li].vector
            k = (round(v.x, 5), round(v.y, 5), round(v.z, 5), round(nn.x, 3), round(nn.y, 3), round(nn.z, 3))
            i = key_index.get(k)
            if i is None:
                i = key_index[k] = len(pos)
                pos.append((v.x, v.y, v.z))
                nrm.append((nn.x, nn.y, nn.z))
            tri.append(i)
        out.append(tri)
    ev.to_mesh_clear()
    return np.array(pos, np.float64).reshape(-1, 3), np.array(nrm, np.float64).reshape(-1, 3), np.array(out, np.int64).reshape(-1, 3)


SLIVER_EDGE = 0.8


def slivers(pos, idx):
    e = np.stack([np.linalg.norm(pos[idx[:, a]] - pos[idx[:, b]], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 1)
    longest = e.max(1)
    area = 0.5 * np.linalg.norm(np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]]), axis=1)
    return (longest > SLIVER_EDGE) & (2 * area / np.maximum(longest, 1e-9) < longest / 15)


def split_long(pos, nrm, idx):
    """Halve every triangle with an edge over SLIVER_EDGE at its longest edge's midpoint until none is
    left (wide flat panels: underbody, floor). Slivers are dropped before this, so only wide ones remain."""
    pos, nrm, idx = list(map(tuple, pos)), list(map(tuple, nrm)), [tuple(t) for t in idx]
    out, mids = [], {}
    while idx:
        t = idx.pop()
        e = [np.linalg.norm(np.subtract(pos[t[k]], pos[t[(k + 1) % 3]])) for k in range(3)]
        k = int(np.argmax(e))
        if e[k] <= SLIVER_EDGE:
            out.append(t)
            continue
        a, b, c = t[k], t[(k + 1) % 3], t[(k + 2) % 3]
        key = (min(a, b), max(a, b))
        if key not in mids:
            mids[key] = len(pos)
            pos.append(tuple((np.add(pos[a], pos[b])) / 2))
            n = np.add(nrm[a], nrm[b])
            nrm.append(tuple(n / (np.linalg.norm(n) + 1e-9)))
        m = mids[key]
        idx += [(a, m, c), (m, b, c)]
    return np.array(pos).reshape(-1, 3), np.array(nrm).reshape(-1, 3), np.array(out, np.int64).reshape(-1, 3)


def thin(ob, vb, tb):
    mod = ob.modifiers.new("dec", "DECIMATE")
    ratio = 1.0
    for _ in range(24):
        mod.ratio = ratio
        pos, nrm, idx = corners(ob)
        if len(pos) <= vb and len(idx) <= tb:
            break
        ratio *= max(0.2, min(0.97, min(vb / max(len(pos), 1), tb / max(len(idx), 1)) * 0.98))
    return pos, nrm, idx, ratio


def face_out(pos, nrm, idx, car_lo, car_hi, per_piece=True):
    """Turn every loose piece so its faces look away from the car. Downloaded models are often marked
    double-sided, so their authors' face directions were never seen; the game draws one side and lights
    by the normal, and a body whose faces point inward shows black whatever its paint (the Mustang GT3,
    77% of its paint inward, 2026-12-19). Outward is measured from the car's centre line (its ends
    rounded off), area-weighted over each piece; winding and normals flip together. per_piece=False
    turns the whole group, and only when most of it faces in: trim and glass have inward faces on
    purpose (arch liners, intake insides, the inner sheet of two-layer glass). Returns the arrays and
    the share of the area turned."""
    n = len(pos)
    if not len(idx):
        return pos, nrm, idx, 0.0
    e = np.concatenate([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]])
    comp = np.arange(n)
    while True:
        m = np.minimum(comp[e[:, 0]], comp[e[:, 1]])
        new = comp.copy()
        np.minimum.at(new, e[:, 0], m)
        np.minimum.at(new, e[:, 1], m)
        new = new[new]
        if np.array_equal(new, comp):
            break
        comp = new
    _, comp = np.unique(comp, return_inverse=True)
    tri_comp = comp[idx[:, 0]]
    a, b, c = pos[idx[:, 0]], pos[idx[:, 1]], pos[idx[:, 2]]
    fn = np.cross(b - a, c - a)                      # length = 2 x area
    fc = (a + b + c) / 3
    lo, hi = car_lo, car_hi  # the whole car's extent: a group alone (a tail lamp) has no outside of its own
    half_w = max(0.3, (hi[0] - lo[0]) / 2)
    ref = np.column_stack([np.zeros(len(fc)), np.clip(fc[:, 1], lo[1] + half_w, hi[1] - half_w),
                           np.full(len(fc), (lo[2] + hi[2]) / 2)])
    out = fc - ref
    out /= np.linalg.norm(out, axis=1, keepdims=True) + 1e-9
    score = np.bincount(tri_comp, np.sum(fn * out, 1), comp.max() + 1)
    if per_piece:
        flip_c = score < 0
    else:  # the whole group, when clearly most of its area faces in (two-sheet glass is about half and half)
        c_area = np.bincount(tri_comp, np.linalg.norm(fn, axis=1), comp.max() + 1)
        flip_c = np.full(len(score), c_area[score < 0].sum() > 0.7 * c_area.sum())
    flip_t = flip_c[tri_comp]
    idx = idx.copy()
    idx[flip_t] = idx[flip_t][:, [0, 2, 1]]
    nrm = np.where(flip_c[comp][:, None], -nrm, nrm)
    area = np.linalg.norm(fn, axis=1)
    return pos, nrm, idx, float(area[flip_t].sum() / max(area.sum(), 1e-12))


def drop_smallest(pos, nrm, idx, tag, vb, tb):
    """When thinning cannot reach a budget (a part made of many tiny loose bits: bolts, badges, trim edges;
    each keeps at least one triangle), leave out the smallest bits by area until the group fits."""
    n = len(pos)
    e = np.concatenate([idx[:, [0, 1]], idx[:, [1, 2]], idx[:, [2, 0]]])
    # connected pieces with numpy only (Blender's Python has no scipy): spread the lowest label
    # along the edges, with pointer jumping, until nothing changes
    comp = np.arange(n)
    while True:
        m = np.minimum(comp[e[:, 0]], comp[e[:, 1]])
        new = comp.copy()
        np.minimum.at(new, e[:, 0], m)
        np.minimum.at(new, e[:, 1], m)
        new = new[new]
        if np.array_equal(new, comp):
            break
        comp = new
    _, comp = np.unique(comp, return_inverse=True)
    tri_comp = comp[idx[:, 0]]
    area = 0.5 * np.linalg.norm(np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]]), axis=1)
    c_area = np.bincount(tri_comp, area, comp.max() + 1)
    c_verts = np.bincount(comp, minlength=comp.max() + 1)
    c_tris = np.bincount(tri_comp, minlength=comp.max() + 1)
    drop, nv, nt = set(), n, len(idx)
    for c in np.argsort(c_area):
        if nv <= vb and nt <= tb:
            break
        drop.add(int(c)); nv -= c_verts[c]; nt -= c_tris[c]
    keep_t = ~np.isin(tri_comp, list(drop))
    idx = idx[keep_t]
    used = np.unique(idx)
    remap = np.full(n, -1)
    remap[used] = np.arange(len(used))
    return pos[used], nrm[used], remap[idx], tag[used], len(drop), float(c_area[list(drop)].sum()) if drop else 0.0


report = []
for grp, (vb, tb) in budgets.items():
    tags = list(parts.get(grp, {}))
    if not tags:
        print(f"group {grp}: empty")
        continue
    obs = {t: part_mesh(parts[grp][t], f"{grp}:{t}") for t in tags}
    full = {t: corners(obs[t]) for t in tags}
    nv = sum(len(f[0]) for f in full.values())
    nt = sum(len(f[2]) for f in full.values())
    # each part gets the share of the budget its size asks for; small parts are left whole when they can be
    # vertex and triangle shares apart: one shared factor held whichever count had room back to the other
    kv, kt = min(1.0, 0.98 * vb / nv), min(1.0, 0.98 * tb / nt)  # 2% left for splitting wide triangles
    P_, N_, I_, T_ = [], [], [], []
    at = 0
    for ti, t in enumerate(tags):
        fv, ft = len(full[t][0]), len(full[t][2])
        pos, nrm, idx, ratio = thin(obs[t], max(3, int(fv * kv)), max(1, int(ft * kt)))
        bad = slivers(pos, idx)
        idx = idx[~bad]
        n_before = len(idx)
        pos, nrm, idx = split_long(pos, nrm, idx)
        split = len(idx) - n_before
        used = np.unique(idx)
        remap = np.full(len(pos), -1)
        remap[used] = np.arange(len(used))
        P_.append(pos[used]); N_.append(nrm[used]); I_.append(remap[idx] + at); T_.append(np.full(len(used), ti))
        at += len(used)
        report.append(f"  {grp:9s} {t:34s} {ft:6d} -> {len(idx):6d} tris (ratio {ratio:.2f}, {int(bad.sum())} slivers dropped"
                      + (f", {split} triangles added splitting wide ones" if split else "") + ")")
    pos, nrm, idx, tag = np.concatenate(P_), np.concatenate(N_), np.concatenate(I_), np.concatenate(T_)
    # the budget is shared out by rounding down, so this fits unless thinning stopped short
    if len(pos) > vb or len(idx) > tb:
        pos, nrm, idx, tag, nd, ad = drop_smallest(pos, nrm, idx, tag, vb, tb)
        report.append(f"  {grp:9s} thinning stopped short of the budget: left out the {nd} smallest bits ({ad:.3f} m2)")
    assert len(pos) <= vb and len(idx) <= tb, (grp, len(pos), len(idx))
    np.savez(os.path.join(out_dir, grp + ".npz"), pos=pos.astype(np.float32), nrm=nrm.astype(np.float32),
             uv=np.zeros((len(pos), 2), np.float32), idx=idx.astype(np.uint32), tag=tag.astype(np.uint8), tags=np.array(tags))
    print(f"group {grp}: {nt} -> {len(idx)} tris, {nv} -> {len(pos)} verts (budget {vb}:{tb})")
# Faces that point into the car: paint, glass and lamp groups turn as a whole group when clearly most
# of their area faces in (a model exported inside out). Some pieces face in on purpose (arch insides,
# the inner glass sheet), so not piece by piece; not the cabin, door cards or trim. Done after all
# groups are written, in their own (donor) frame, which gives the car's extent.
_saved = {g: dict(np.load(os.path.join(out_dir, g + ".npz"))) for g in budgets
          if os.path.exists(os.path.join(out_dir, g + ".npz"))}
if _saved:
    _all = np.concatenate([d["pos"] for d in _saved.values()])
    for g, d in _saved.items():
        if not g.startswith(("paint", "glass", "lamps", "lens")) or not len(d["idx"]):
            continue
        p, n_, i_, turned = face_out(d["pos"], d["nrm"], d["idx"].reshape(-1, 3).astype(np.int64),
                                     _all.min(0), _all.max(0), per_piece=False)
        if turned > 0.01:
            d.update(nrm=n_.astype(np.float32), idx=i_.astype(np.uint32).reshape(d["idx"].shape))
            np.savez(os.path.join(out_dir, g + ".npz"), **d)
            report.append(f"  {g:9s} turned {turned:.0%} of the area to face outward (the model's faces pointed in)")
print("\n".join(report))
if PRUNED:
    print(f"small pieces dropped (< {MIN_PIECE * 100:.0f} cm):", PRUNED)

# ---- badges: their own group, own UVs, roundels first ----------------------------------------------
if BADGE and "badge" in budgets:
    vb, tb = budgets["badge"]
    T = np.array([b[0] for b in BADGE], np.float64)
    T = (np.c_[T.reshape(-1, 3), np.ones(len(T) * 3)] @ FITN.T)[:, :3].reshape(-1, 3, 3)
    U = np.array([b[1] for b in BADGE], np.float64)
    # glTF frame (v down) for the choice: the roundel is the top-left quarter of the vecarz badge atlas
    cu, cv = U[:, :, 0].mean(1) % 1, (1 - U[:, :, 1].mean(1)) % 1
    # only the roundels (the other badges are cut-outs on quads, and the donor's badge texture is opaque),
    # not the wheel centre caps (same mesh; the donor's wheels stay, |x| past the body side). The vecarz
    # roundel is the disc centred at (0.25, 0.75) of its atlas, in the glTF frame of the image embedded in
    # the .glb (the loose PNGs that came with it are upside down)
    rc = CM.get("badge", {}).get("roundel", [0.25, 0.75, 0.26])
    order = np.nonzero(((cu - rc[0]) ** 2 + (cv - rc[1]) ** 2 < rc[2] ** 2) & (np.abs(T[:, :, 0].mean(1)) < 0.6))[0]
    key_of, pos, uv, idx = {}, [], [], []
    kept = 0
    for i in order:
        tri = []
        for k in range(3):
            key = (tuple(np.round(T[i, k], 5)), tuple(np.round(U[i, k], 5)))
            if key not in key_of:
                key_of[key] = len(pos)
                pos.append(T[i, k]); uv.append(U[i, k])
            tri.append(key_of[key])
        if len(pos) > vb or len(idx) + 1 > tb:
            break
        idx.append(tri)
        kept += 1
    used = sorted({v for t in idx for v in t})
    remap = {v: n for n, v in enumerate(used)}
    pos, uv = np.array([pos[v] for v in used]), np.array([uv[v] for v in used])
    idx = np.array([[remap[v] for v in t] for t in idx])
    nrm = np.zeros_like(pos)
    for a, b, c in idx:
        nn = np.cross(pos[b] - pos[a], pos[c] - pos[a])
        nrm[[a, b, c]] += nn
    # the badge's bone: the part its centre lies on (the front roundel is on the bonnet)
    bone = "bodyshell"
    bones = np.array(["bonnet_mesh" if p_[1] > P["bonnet"]["y_min"] - 0.2
                      else "steeringwheel" if -1.0 < p_[1] < 1.2 else "bodyshell" for p_ in pos])
    tags = sorted(set(bones))
    if donor_gltf:
        tags_d = [donor_bone(t) for t in tags]
    else:
        tags_d = tags
    tag = np.array([tags.index(b) for b in bones])
    np.savez(os.path.join(out_dir, "badge.npz"), pos=pos.astype(np.float32), nrm=nrm.astype(np.float32),
             uv=uv.astype(np.float32), idx=idx.astype(np.uint32), tag=tag.astype(np.uint8),
             tags=np.array([f"badge@b.{t}" for t in tags_d]))
    print(f"group badge: {len(BADGE)} -> {kept} tris (roundels only), {len(pos)} verts (budget {vb}:{tb})")

unbudgeted = set(parts) - set(budgets)
if unbudgeted:
    print("no budget (dropped):", {g: sum(len(np.concatenate(v)) for v in parts[g].values()) for g in unbudgeted})
