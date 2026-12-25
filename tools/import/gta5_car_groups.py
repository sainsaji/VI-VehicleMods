# Cut a GTA V vehicle (openrage `mesh export` .glb of its _hi .yft) into groups for the Tulip's
# geometry slots, thin each to a budget and save them as .npz for tools/import/transplant_groups.py.
#
#   blender -b --factory-startup --disable-autoexec --python tools/import/gta5_car_groups.py -- \
#       <car.glb> <swatch.png|-> <out_dir> group=max_verts:max_tris ...
#
# Each triangle gets a group, a finish and a Tulip bone:
# - group from the GTA V shader (paint, glass, lamps, trim, interior) and the source bone;
# - finish of `clr`-textured trim from the colour swatch its UVs sit on (black / chrome / accent);
# - bone: the source bone's Tulip namesake (doors, windows, lamps, steering wheel), else bodyshell.
# Tags are "<finish>@b.<tulip bone>". Groups with more than one slot (paint, trim, int) are split
# into <group>_a/_b/... by the names given on the command line; see SPLITS below.
# Frame: the car is scaled uniformly so its wheelbase matches the Tulip's and moved so its axles
# sit on the Tulip's (front +Y, Z up), so the body sits over the Tulip's own wheels.
import json
import re, math, os, struct, sys
from collections import Counter
import bpy, bmesh
import numpy as np
from mathutils import Matrix

args = sys.argv[sys.argv.index("--") + 1:]
glb, swatch_png, out_dir = args[:3]
budgets = {k: tuple(int(x) for x in v.split(":")) for k, v in (a.split("=") for a in args[3:])}
os.makedirs(out_dir, exist_ok=True)

# The donor car's axles (front y, rear y, height): the Tulip's unless VIMOD_DONOR_AXLES gives
# another donor's ("front,rear,z", from its profile). "TULIP" below means the donor car.
TULIP_FRONT, TULIP_REAR, TULIP_AXLE_Z = 1.470, -1.476, -0.0525
if os.environ.get("VIMOD_DONOR_AXLES"):
    TULIP_FRONT, TULIP_REAR, TULIP_AXLE_Z = (float(x) for x in os.environ["VIMOD_DONOR_AXLES"].split(","))
# Donor bones to use instead of others (profile "bone_alias"): the Coquette's taillight bones are
# numbered past 255 and its lamp slot stores bones in one byte, so taillights go on its brake lights.
BONE_ALIAS = dict(x.split("=") for x in os.environ.get("VIMOD_BONE_ALIAS", "").split(",") if "=" in x)
TULIP_BONES = None  # filled from the donor's export if VIMOD_TULIP_GLTF is set
tg = os.environ.get("VIMOD_TULIP_GLTF")
if tg:
    t = json.load(open(tg))
    TULIP_BONES = {t["nodes"][j]["name"] for j in t["skins"][0]["joints"]}
    BONE_CASE = {b.lower(): b for b in TULIP_BONES}  # the Asterope says "interior", the Tulip "Interior"

# ---- read the glb -------------------------------------------------------------------------
raw = open(glb, "rb").read()
n = struct.unpack("<I", raw[12:16])[0]
g = json.loads(raw[20:20 + n])
binary = raw[20 + n + 8:]
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def acc(i):
    a = g["accessors"][i]
    v = g["bufferViews"][a["bufferView"]]
    dt, nc = np.dtype(CT[a["componentType"]]), NCOMP[a["type"]]
    off = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    st = v.get("byteStride", dt.itemsize * nc)
    idx = off + np.arange(a["count"])[:, None] * st + np.arange(dt.itemsize * nc)[None, :]
    out = np.frombuffer(np.frombuffer(binary, np.uint8)[idx].tobytes(), dt).reshape(a["count"], nc)
    if a.get("normalized"):
        out = out / np.iinfo(dt).max
    return out


skin = g["skins"][0]
jnames = [g["nodes"][k]["name"] for k in skin["joints"]]
ibm = acc(skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)  # column-major
jpos = np.array([np.linalg.inv(m)[:3, 3] for m in ibm])
J = {nm: jpos[i] for i, nm in enumerate(jnames)}

# ---- frame -----------------------------------------------------------------------------------
front = (J["wheel_lf"] + J["wheel_rf"]) / 2
rear = (J["wheel_lr"] + J["wheel_rr"]) / 2
if front[1] < rear[1]:
    sys.exit("front wheels are not at +Y")
scale = (TULIP_FRONT - TULIP_REAR) / (front[1] - rear[1])
src_c = (front + rear) / 2
dst_c = np.array([0.0, (TULIP_FRONT + TULIP_REAR) / 2, TULIP_AXLE_Z])
print(f"wheelbase {front[1]-rear[1]:.3f} -> {TULIP_FRONT-TULIP_REAR:.3f}, scale {scale:.4f}, "
      f"track {abs(J['wheel_lf'][0])*scale:.3f}")


def to_tulip(p):
    return (p - src_c) * scale + dst_c


# ---- colour swatches of `clr` ----------------------------------------------------------------
swatch = None
if swatch_png != "-":
    im = bpy.data.images.load(swatch_png)
    w, h = im.size
    swatch = np.array(im.pixels[:]).reshape(h, w, 4)[::-1]  # top row first, like UV v


def swatch_finish(u, v):
    if swatch is None:
        return "black"
    h, w = swatch.shape[:2]
    r, gg, b = swatch[int((v % 1.0) * h) % h, int((u % 1.0) * w) % w, :3]
    if b > 0.12 and b > r * 1.5:
        return "accent"  # i8 blue
    if r > 0.5 and gg < 0.3:
        return "accent"  # red
    if min(r, gg, b) > 0.7:
        return "chrome"  # white / silver
    return "black"


def joaat(name):
    h = 0
    for c in name.lower().encode():
        h = (h + c) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    return (h + (h << 15)) & 0xFFFFFFFF


# GTA V vehicle shaders by name; openrage names a material "shader_<joaat hash>". Unknown -> mesh.
SHADER_NAMES = {
    "paint": [f"vehicle_paint{i}{s}" for i in range(1, 10) for s in ("", "_enveff", "_lvr", "_emissive")],
    "glass": ["vehicle_vehglass", "vehicle_vehglass_crack"],
    "skip": ["vehicle_vehglass_inner"],  # the inside copy of each window: the outer one is enough
    "lightsem": ["vehicle_lightsemissive", "vehicle_lightsemissive_siren", "vehicle_lights",
                 "vehicle_emissive_opaque", "vehicle_emissive_alpha", "vehicle_mesh_emissive"],
    "mesh": ["vehicle_mesh", "vehicle_mesh_enveff", "vehicle_mesh2_enveff", "vehicle_shuts", "vehicle_basic",
             "vehicle_cutout", "vehicle_decal", "vehicle_decal2"],
    "detail": ["vehicle_detail", "vehicle_detail2"],
    "badge": ["vehicle_badges"],
    "interior": ["vehicle_interior", "vehicle_interior2", "vehicle_dash_emissive",
                 "vehicle_dash_emissive_opaque", "vehicle_cloth", "vehicle_cloth2"],
    "tire": ["vehicle_tire", "vehicle_tire_emissive"],
    "plate": ["vehicle_licenseplate"],
}
SHADERS = {f"{joaat(n):08X}": kind for kind, names in SHADER_NAMES.items() for n in names}
for _h, _k in {"E029BF8E": "paint", "F9FB7331": "paint", "7C98D207": "glass", "E515A6E7": "lightsem",
               "D963B58B": "mesh", "1FA3ECEE": "detail", "FFE6FBEA": "badge", "2A92AEE4": "interior",
               "0F8BD089": "interior", "1D5F09CE": "tire", "8A7A2BEF": "plate"}.items():
    assert SHADERS.get(_h) == _k, (_h, _k)  # the hashes the i8 was built with
LAMPS = {"headlight_l": "headlight_l", "headlight_r": "headlight_r",
         "daylight_l": "headlight_l", "daylight_r": "headlight_r",
         "indicator_lf.001": "headlight_l", "indicator_rf.001": "headlight_r",
         "indicator_lf": "indicator_lf", "indicator_rf": "indicator_rf",
         "taillight_l": "taillight_l", "taillight_r": "taillight_r",
         "indicator_lr": "taillight_l", "indicator_rr": "taillight_r",
         "reversinglight_l": "reversinglight_l", "reversinglight_r": "reversinglight_r",
         "platelight": "platelight"}
INSIDE = {"Interior", "seat_dside_f", "seat_pside_f", "steeringwheel", "dials", "dashglow", "interiorlight"}
DOORS = {"door_dside_f": "door_dside_f", "handle_dside_f": "handle_dside_f", "doorlight_lf": "door_dside_f",
         "window_lf": "window_lf", "door_pside_f": "door_pside_f", "handle_pside_f": "handle_pside_f",
         "doorlight_rf": "door_pside_f", "window_rf": "window_rf", "boot": "boot",
         "windscreen": "windscreen", "windscreen_r": "windscreen_r", "window_lr": "window_lr",
         "window_rr": "window_rr", "steeringwheel": "steeringwheel", "dials": "dials",
         "Interior": "Interior", "seat_dside_f": "seat_base_lf", "seat_pside_f": "seat_base_rf",
         "door_dside_r": "door_dside_r", "handle_dside_r": "handle_dside_r",
         "door_pside_r": "door_pside_r", "handle_pside_r": "handle_pside_r",
         # the bonnet, like the boot, on the donor's hinge bone (the i8's stayed shut on the body)
         "bonnet": "bonnet"}
DOOR_SIDE = {"door_dside_f", "handle_dside_f", "window_lf", "door_pside_f", "handle_pside_f", "window_rf",
             "door_dside_r", "handle_dside_r", "door_pside_r", "handle_pside_r"}
# GTA V mod-kit parts (mod_a .. mod_z bones) are hidden until that mod is fitted. Imported, they lay
# a second skin over the car: the M3 G80's mod_w covered its doors and stayed when they opened
# (findings 2026-12-10). VIMOD_KEEP_MOD=1 keeps them.
KEEP_MOD = os.environ.get("VIMOD_KEEP_MOD") == "1"


def lamp_bone(src, x):
    if src == "brakelight_m":
        return "brakelight_l" if x < 0 else "brakelight_r"
    return LAMPS.get(src)


WINDOWS = {"windscreen", "windscreen_r", "window_lf", "window_rf", "window_lr", "window_rr"}


def window_for(c, nrm):
    """The Tulip window bone for a piece of glass on no window bone of its own (the M3 G80 has
    its glass on the chassis). Glass must be on a window bone: glass on the body flickered out to
    the camera in game (2026-12-09), as if the glass shader moves each window by its bone.
    By the face's direction: forward or back -> windscreen / windscreen_r, sideways -> the
    side window in front of or behind the B-pillar (the front seat's back)."""
    seat_y = J["seat_dside_f"][1] if "seat_dside_f" in J else 0.0
    if abs(nrm[1]) >= abs(nrm[0]) or abs(nrm[2]) > 0.8:
        return "windscreen" if c[1] > seat_y else "windscreen_r"
    side = "l" if c[0] < 0 else "r"
    return f"window_{side}f" if c[1] > seat_y - 0.45 else f"window_{side}r"


def other_glass(c, nrm):
    """Glass on no window bone (the M3 G80: mirror glass and lamp covers on misc_* bones).
    Window bones move (side windows roll down), so only window glass may go on them:
    - outside the side-window line: mirror glass, as chrome trim on the body;
    - below the windscreens: a lamp cover, a lens on that side's lamp glass bone;
    - else (a sunroof): the nearest window, by window_for."""
    side_x = max((abs(J[k][0]) for k in J if k.startswith("window_")), default=0.7)
    screen_z = min((J[k][2] for k in ("windscreen", "windscreen_r") if k in J), default=0.75)
    lr = "l" if c[0] < 0 else "r"
    seat_y = J["seat_dside_f"][1] if "seat_dside_f" in J else 0.0
    # mirrors stand by the front side windows; fixed rear quarter glass on a misc_* bone (the
    # TurboMFiat Uno's misc_c, 0.69 m out) is window glass, not a mirror
    if abs(c[0]) > side_x + 0.12 and c[2] > screen_z - 0.3 and c[1] > seat_y - 0.45:
        return "trim", "chrome", "bodyshell"
    if c[2] < screen_z - 0.15:
        if c[1] > 0:
            return "lens_f", "lens", f"headlight_{lr}_glass"
        return "lens_r", "lens", f"taillight_{lr}_glass"
    return "glass", "glass", window_for(c, nrm)


def classify(shader, tex, src, c, uv, nrm):
    """(group, finish, tulip bone) for one triangle, or None to drop it."""
    if src.startswith(("wheel", "hub")) or shader == "tire":
        return None
    if src.startswith("mod_") and not KEEP_MOD:
        return None
    x = c[0]
    lamp = lamp_bone(src, x)
    door = DOORS.get(src)
    if shader == "plate":
        return None
    if shader == "glass":
        if lamp:
            return ("lens_f" if lamp.startswith(("headlight", "indicator_")) else "lens_r", "lens",
                    lamp + "_glass")
        if door in WINDOWS:
            return "glass", "glass", door
        return other_glass(c, nrm)
    if shader in ("lightsem", "badge") and lamp:
        # only the faces that look out of the car light up; the housings go with the trim
        out = np.array([c[0], c[1] - src_c[1], 0.0])
        out /= np.linalg.norm(out) + 1e-9
        if float(np.dot(nrm, out)) > 0.35:
            return "lamps", "lamp", lamp
        return "trim", "chrome", lamp
    if shader == "paint":
        if src in DOOR_SIDE or src in ("boot", "bonnet"):
            return "paintdoor" if src not in ("boot", "bonnet") else "paint", "paint", door
        return "paint", "paint", "bodyshell"
    inside_tex = tex in ("interior", "interior_b", "cloth_grey", "carpet_grey", "script_rt_dials_digital")
    in_cabin = CABIN is not None and all(CABIN[0][k] <= c[k] <= CABIN[1][k] for k in range(3))
    always_inside = src in ("steeringwheel", "seat_dside_f", "seat_pside_f", "dials", "dashglow")
    if always_inside or (in_cabin and (shader == "interior" or src in INSIDE or inside_tex
                                       or (src in ("chassis", "misc_g") and shader in ("detail", "mesh", "lightsem")))):
        part = "int_b" if src in ("steeringwheel", "seat_dside_f", "seat_pside_f") or src in DOOR_SIDE else "int_a"
        return part, "int", door or "Interior"
    finish = "black"
    if tex == "clr":
        finish = swatch_finish(*uv)
    elif tex in ("logo", "i8_sign_1", "redg"):
        finish = "accent"
    if src in DOOR_SIDE:
        return "trimdoor", finish, door
    return "trim", finish, door or "bodyshell"


# ---- triangles ---------------------------------------------------------------------------------
tris = []  # (group, tag, p0, p1, p2)
prims = g["meshes"][0]["primitives"]
CABIN = None
# the cabin: from behind the seats to in front of the steering wheel, inside the doors
if "seat_dside_f" in J and "steeringwheel" in J:
    seat, wheel = J["seat_dside_f"], J["steeringwheel"]
    CABIN = (np.array([-abs(seat[0]) - 0.32, seat[1] - 0.75, seat[2] - 0.35]),
             np.array([abs(seat[0]) + 0.32, wheel[1] + 0.55, 2.0]))
    print("cabin", np.round(CABIN[0], 2), np.round(CABIN[1], 2))

# A donor without a slot for a group (the Bogan has no door slots) takes it into the next
# group: door paint with the body paint, and so on. Tags keep each part on its own bone.
FALLBACK = {"paintdoor": "paint", "trimdoor": "trim", "lens_f": "lens_r", "lens_r": "lens_f",
            "int_b": "int", "int_a": "int"}


def has_budget(name):
    return name in budgets or any(k.startswith(name + "_") for k in budgets)


def slot_group(name):
    seen = set()
    while not has_budget(name) and name in FALLBACK and name not in seen:
        seen.add(name)
        name = FALLBACK[name]
    return name


counts = Counter()
unknown_shaders = Counter()
PLATE_PTS = []  # the add-on's licence plate faces, in the donor's frame (dropped from the groups)
for p in prims:
    a = p["attributes"]
    mat = g["materials"][p["material"]]
    shader = SHADERS.get(mat["name"][7:].upper(), "mesh")
    if mat["name"][7:].upper() not in SHADERS:
        unknown_shaders[mat["name"]] += 1
    tex = next((t["texture"].lower() for t in mat["extras"]["rage"]["textures"] if t["parameter"] == "DiffuseSampler"), "")
    pos = acc(a["POSITION"])
    uv = acc(a["TEXCOORD_0"]) if "TEXCOORD_0" in a else np.zeros((len(pos), 2))
    jo, wt = acc(a["JOINTS_0"]), acc(a["WEIGHTS_0"])
    dom = jo[np.arange(len(jo)), wt.argmax(1)]
    idx = acc(p["indices"]).reshape(-1, 3)
    tp = to_tulip(pos)
    if shader == "plate":
        PLATE_PTS.append(tp[idx.ravel()])
    if shader == "skip":
        counts["dropped"] += len(idx)
        continue
    for t in idx:
        src = Counter(jnames[dom[k]] for k in t).most_common(1)[0][0]
        c = pos[t].mean(0)
        nn = np.cross(pos[t[1]] - pos[t[0]], pos[t[2]] - pos[t[0]])
        nn = nn / (np.linalg.norm(nn) + 1e-12)
        r = classify(shader, tex, src, c, uv[t].mean(0), nn)
        if r is None:
            counts["dropped"] += 1
            continue
        grp, finish, bone = r
        if TULIP_BONES is not None and bone not in TULIP_BONES:
            # a handle the donor lacks goes with its door
            m = re.fullmatch(r"(.+)_([lr]|[lr][fr])_glass", bone)
            if bone.startswith("handle_") and bone.replace("handle_", "door_") in TULIP_BONES:
                bone = bone.replace("handle_", "door_")
            elif m and f"{m.group(1)}_glass_{m.group(2)}" in TULIP_BONES:
                # the Tulip says taillight_l_glass, the Tulip 2 taillight_glass_l
                bone = f"{m.group(1)}_glass_{m.group(2)}"
            else:
                bone = BONE_CASE.get(bone.lower(), "bodyshell")
        grp = slot_group(grp)
        bone = BONE_ALIAS.get(bone, bone)
        tris.append((grp, f"{finish}@b.{bone}", tp[t[0]], tp[t[1]], tp[t[2]]))
        counts[grp] += 1
print("triangles by group", dict(counts))
# Where the car's own plates are: the donor's plate bones (and the boot storage behind them) are
# moved there afterwards (tools/import/finish_car.py), or they float behind a shorter car.
anchors = {}
if PLATE_PTS:
    pp = np.concatenate(PLATE_PTS)
    for side, sel in (("plate_r", pp[:, 1] < 0), ("plate_f", pp[:, 1] > 0)):
        if sel.any():
            q = pp[sel]
            anchors[side] = [float(np.median(q[:, 0])), float(q[:, 1].min() if side == "plate_r" else q[:, 1].max()),
                             float(np.median(q[:, 2]))]
anchors["body_rear_y"] = float(min(t[2][1] for t in tris)) if tris else None
json.dump(anchors, open(os.path.join(out_dir, "anchors.json"), "w"), indent=1)
print("anchors", anchors)
if unknown_shaders:
    print("unknown shaders, treated as trim:", dict(unknown_shaders))

# Groups that fill more than one slot: split by y (front to back) in proportion to the budgets.
SPLITS = {}
for name in budgets:
    base = name.rsplit("_", 1)[0] if name.rsplit("_", 1)[-1] in ("a", "b", "c", "d") and name not in ("int_a", "int_b") else name
    if base != name:
        SPLITS.setdefault(base, []).append(name)
for base, names in SPLITS.items():
    mine = [i for i, t in enumerate(tris) if t[0] == base]
    mine.sort(key=lambda i: -(tris[i][2][1] + tris[i][3][1] + tris[i][4][1]))
    total = sum(budgets[nm][1] for nm in names)
    at = 0
    for k, nm in enumerate(sorted(names)):
        take = len(mine) - at if k == len(names) - 1 else round(len(mine) * budgets[nm][1] / total)
        for i in mine[at:at + take]:
            tris[i] = (nm,) + tris[i][1:]
        at += take
        print(f"split {base} -> {nm}: {take} triangles")

# ---- build, thin and save each group ------------------------------------------------------------


def build(grp):
    tags = []
    bm = bmesh.new()
    for (gname, tag, a, b, c) in tris:
        if gname != grp:
            continue
        if tag not in tags:
            tags.append(tag)
        vs = [bm.verts.new(p) for p in (a, b, c)]
        try:
            f = bm.faces.new(vs)
            f.material_index = tags.index(tag)
        except ValueError:
            pass
    # Weld within each part only: welding a door's trim to the body's let the decimator collapse
    # edges across the border, which left dark wedges on the M3 G80's door (findings 2026-12-10).
    bm.faces.ensure_lookup_table()
    bm.verts.index_update()
    for k in range(len(tags)):
        # in index order: a set of BMVerts iterates by memory address, so the weld (and then the
        # decimator) differed between runs of the same file, and recipes could not match
        vs = sorted({v for f in bm.faces if f.material_index == k for v in f.verts}, key=lambda v: v.index)
        bmesh.ops.remove_doubles(bm, verts=vs, dist=1e-5)
    me = bpy.data.meshes.new(grp)
    bm.to_mesh(me)
    bm.free()
    for t in tags:
        me.materials.append(bpy.data.materials.get(t) or bpy.data.materials.new(t))
    ob = bpy.data.objects.new(grp, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob, tags


def corners(ob):
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    me = ev.to_mesh()
    me.set_sharp_from_angle(angle=math.radians(35.0))
    me.calc_loop_triangles()
    cn = me.corner_normals
    key_index, pos, nrm, tag, out = {}, [], [], [], []
    for lt in me.loop_triangles:
        tri = []
        for li in lt.loops:
            v = me.vertices[me.loops[li].vertex_index].co
            nn = cn[li].vector
            k = (round(v.x, 5), round(v.y, 5), round(v.z, 5), round(nn.x, 3), round(nn.y, 3), round(nn.z, 3), lt.material_index)
            i = key_index.get(k)
            if i is None:
                i = key_index[k] = len(pos)
                pos.append((v.x, v.y, v.z)); nrm.append((nn.x, nn.y, nn.z)); tag.append(lt.material_index)
            tri.append(i)
        out.append(tri)
    ev.to_mesh_clear()
    return (np.array(pos, np.float32).reshape(-1, 3), np.array(nrm, np.float32).reshape(-1, 3),
            np.array(out, np.uint32).reshape(-1, 3), np.array(tag, np.uint8))


def keep_largest(pos, nrm, idx, tag, budget, tri_budget):
    """Keep whole connected pieces, largest area first, while they fit the budgets."""
    parent = np.arange(len(pos))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # pieces by shared position (corners split by normals share a position)
    _, pid = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
    pid = pid.reshape(-1)
    for a, b, c in pid[idx]:
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra
        parent[find(rc)] = ra
    comp = np.array([find(p) for p in pid[idx[:, 0]]])
    area = 0.5 * np.linalg.norm(np.cross(pos[idx[:, 1]] - pos[idx[:, 0]], pos[idx[:, 2]] - pos[idx[:, 0]]), axis=1)
    order = sorted(set(comp.tolist()), key=lambda k: -area[comp == k].sum())
    keep_tris, used_v, used_t, dropped = [], set(), 0, 0
    for k in order:
        tris = np.nonzero(comp == k)[0]
        verts = set(idx[tris].reshape(-1).tolist())
        if len(used_v) + len(verts) <= budget and used_t + len(tris) <= tri_budget:
            keep_tris.extend(tris.tolist())
            used_v |= verts
            used_t += len(tris)
        else:
            dropped += 1
    kept = idx[np.array(sorted(keep_tris), dtype=np.int64)] if keep_tris else np.zeros((0, 3), np.uint32)
    vs = np.unique(kept.reshape(-1))
    remap = np.full(len(pos), -1, np.int64)
    remap[vs] = np.arange(len(vs))
    return pos[vs], nrm[vs], remap[kept].astype(np.uint32), tag[vs], dropped


# Decimation leaves long thin slivers that cut across the car: the M3 G80's groups had 178
# triangles with an edge over 0.8 m (up to 2.2 m), its source 26 and none of them thin. In game they
# showed as streaks and a red fan in the cabin (findings 2026-12-10). Real thin strips (chrome trim)
# stay well under 0.8 m in the sources measured.
SLIVER_EDGE = 0.8


def long_source_tris(ob):
    """The source's own triangles with an edge over SLIVER_EDGE (big flat panels), by rounded corners."""
    me = ob.data
    me.calc_loop_triangles()
    out = set()
    for lt in me.loop_triangles:
        vs = [me.vertices[v].co for v in lt.vertices]
        if max((vs[a] - vs[b]).length for a, b in ((0, 1), (1, 2), (2, 0))) > SLIVER_EDGE:
            out.add(frozenset((round(v.x, 4), round(v.y, 4), round(v.z, 4)) for v in vs))
    return out


def drop_slivers(pos, nrm, idx, tag, source_long=frozenset()):
    """Triangles with an edge over SLIVER_EDGE: the source's own (flat panels) are split at the longest
    edge's middle until every edge is short enough; the rest were made by the thinning (slivers, and on
    the TurboMFiat Uno tents from the antenna to the roof and sheets under the floor) and are dropped.
    Returns the kept geometry, the number dropped and the number split."""
    p = pos.astype(np.float64)
    i = idx.astype(np.int64)
    e = np.stack([np.linalg.norm(p[i[:, a]] - p[i[:, b]], axis=1) for a, b in ((0, 1), (1, 2), (2, 0))], 1)
    longest = e.max(axis=1)
    long_ = np.nonzero(longest > SLIVER_EDGE)[0]
    if not len(long_):
        return pos, nrm, idx, tag, 0, 0
    key = lambda t: frozenset(tuple(round(float(x), 4) for x in p[v]) for v in i[t])
    own = [t for t in long_ if key(t) in source_long]
    pos_l, nrm_l, tag_l = list(map(tuple, pos)), list(map(tuple, nrm)), list(tag)
    extra = []

    def mid(a, b):
        pos_l.append(tuple((np.asarray(pos_l[a]) + np.asarray(pos_l[b])) / 2))
        n = np.asarray(nrm_l[a]) + np.asarray(nrm_l[b])
        nrm_l.append(tuple(n / max(np.linalg.norm(n), 1e-9)))
        tag_l.append(tag_l[a])
        return len(pos_l) - 1

    def split(tri):
        a, b, c = tri
        P = lambda k: np.asarray(pos_l[k])
        ed = [(np.linalg.norm(P(a) - P(b)), 0), (np.linalg.norm(P(b) - P(c)), 1), (np.linalg.norm(P(c) - P(a)), 2)]
        L, k = max(ed)
        if L <= SLIVER_EDGE:
            extra.append((a, b, c)); return
        if k == 1: a, b, c = b, c, a
        elif k == 2: a, b, c = c, a, b
        m = mid(a, b)
        split((a, m, c)); split((m, b, c))

    for t in own:
        split(tuple(int(v) for v in i[t]))
    keep = np.ones(len(i), bool); keep[long_] = False
    kept = np.concatenate([i[keep], np.array(extra, np.int64).reshape(-1, 3)])
    allpos, allnrm, alltag = np.array(pos_l, np.float32), np.array(nrm_l, np.float32), np.array(tag_l, np.uint8)
    vs = np.unique(kept.reshape(-1))
    remap = np.full(len(allpos), -1, np.int64)
    remap[vs] = np.arange(len(vs))
    return allpos[vs], allnrm[vs], remap[kept].astype(np.uint32), alltag[vs], len(long_) - len(own), len(own)


for grp, (budget, tri_budget) in budgets.items():
    ob, tags = build(grp)
    if not ob.data.polygons:
        print(f"group {grp}: empty")
        continue
    ob.data.set_sharp_from_angle(angle=math.radians(35.0))
    for poly in ob.data.polygons:
        poly.use_smooth = True
    source_long = long_source_tris(ob)
    mod = ob.modifiers.new("dec", "DECIMATE")
    ratio, result = 1.0, None
    for _ in range(18):
        mod.ratio = ratio
        result = corners(ob)
        if len(result[0]) <= budget and len(result[2]) <= tri_budget:
            break
        ratio *= max(0.2, min(0.97, min(budget / len(result[0]), tri_budget / len(result[2])) * 0.98))
    pos, nrm, idx, tag = result
    if len(pos) > budget or len(idx) > tri_budget:
        # many small separate pieces (glass, badges) stop the decimator: keep the biggest pieces
        pos, nrm, idx, tag, dropped = keep_largest(pos, nrm, idx, tag, budget, tri_budget)
        print(f"group {grp}: still over budget after thinning, dropped {dropped} smallest pieces")
    pos, nrm, idx, tag, slivers, split_n = drop_slivers(pos, nrm, idx, tag, source_long)
    if slivers or split_n:
        print(f"group {grp}: dropped {slivers} long triangles the thinning made, split {split_n} of the "
              f"source's own (edge > {SLIVER_EDGE} m)")
    uv = np.zeros((len(pos), 2), np.float32)
    np.savez(os.path.join(out_dir, grp + ".npz"), pos=pos, nrm=nrm, uv=uv, idx=idx, tag=tag, tags=np.array(tags))
    print(f"group {grp}: ratio {ratio:.3f} verts {len(pos)} (budget {budget}) tris {len(idx)} (budget {tri_budget}) "
          f"x[{pos[:,0].min():.2f} {pos[:,0].max():.2f}] y[{pos[:,1].min():.2f} {pos[:,1].max():.2f}] z[{pos[:,2].min():.2f} {pos[:,2].max():.2f}]")
    print("  tags", {t: int((tag == i).sum()) for i, t in enumerate(tags)})
