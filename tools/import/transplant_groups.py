#!/usr/bin/env python3
"""Put new geometry into an openrage glTF export of a GTA VI car, for `rpf9 import`.

  python tools/import/transplant_groups.py <src_dir> <stem> <groups_dir> <out_dir> <bone> \
      put=<mesh>.<prim>:<group> ... empty=<mesh>.<prim>[,<mesh>.<prim>...]

put:   the primitive's vertices and triangles become the group's (groups_dir/<group>.npz from
       tools/research/suzuki_groups.py: pos, nrm, uv, idx), every vertex bound wholly to <bone>. Each
       attribute keeps its accessor's format; tangents are made from the normals, every UV set
       takes the group's UVs, and each colour set takes the primitive's most common colour.
style: style=<mesh>.<prim>:<src_mesh>.<src_prim>:<z> (z as "<0.5" or ">0.95") gives a put primitive's every vertex
       the UVs and colours most common among the source primitive's vertices below zmax.
tag:   tag=<tag>:<src_mesh>.<src_prim>:<selector>[:<bone>] gives the vertices of one finish tag
       (tools/research/suzuki_groups.py writes one per vertex) the UVs and colours of the selected source
       vertices, and optionally binds them to another bone. Selectors: "<z", ">z", "bone:NAME".
bonestyle: bonestyle=<finish>:<src_mesh>.<src_prim> gives vertices tagged "<finish>@b.<bone>" the look of
       the source vertices bound to that same bone (a lamp gets that lamp's look), when there are any.
       A tag's part "b.<bone>" (tools/import/gta5_car_groups.py) binds its vertices to that bone.
partbone: partbone=<part>:<bone> binds the vertices tagged "<finish>@<part>" (an opening panel
       cut by tools/research/suzuki_groups.py: door_df, door_pf, door_dr, door_pr, bonnet, boot) to a bone.
ownuv: ownuv=<mesh>.<prim>:<su>,<sv>,<ou>,<ov> keeps the group's own UV (wrapped into 0..1) in TEXCOORD_0,
       scaled and offset into a box of the slot's texture, after any style.
matid: matid=<mesh>.<prim>:swatch:<axis>:<id>,<id>,... or matid=<mesh>.<prim>:@<rules.json> sets the
       material index (COLOR_0 lane 3 = channel 24 lane 3, x255) per vertex: in strips along x, y or z
       across the group (a swatch test), or by boxes in the model frame, [{"id": 186, "box": [[x0,y0,z0],
       [x1,y1,z1]], "nz": [lo, hi]}, ...], later rules winning; "nz" limits by the normal's z.
empty: the primitive keeps only one tiny triangle (its first three vertices, 1 mm apart at the
       bone's origin), so the part disappears.
The geometry must stay within the old vertex and triangle counts to be patched in place.
"""
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

src_dir, stem, groups_dir, out_dir, bone = sys.argv[1:6]
puts, empties, styles, tag_rules, part_bones, bone_styles, own_uv, mat_ids = {}, set(), {}, {}, {}, {}, {}, {}
for a in sys.argv[6:]:
    if a.startswith("put="):
        where, grp = a[4:].split(":")
        m, p = map(int, where.split("."))
        puts[(m, p)] = grp
    elif a.startswith("style="):
        where, src, selector = a[6:].split(":", 2)
        m, p = map(int, where.split("."))
        sm, sp = map(int, src.split("."))
        styles[(m, p)] = (sm, sp, selector)
    elif a.startswith("tag="):
        # tag=<tag>:<src_mesh>.<src_prim>:<selector>[:<bone>] for vertices of that finish tag
        parts = a[4:].split(":")
        sm, sp = map(int, parts[1].split("."))
        selector = parts[2] if parts[2] != "bone" else parts[2] + ":" + parts[3]
        rest = parts[4:] if parts[2] == "bone" else parts[3:]
        tag_rules[parts[0]] = (sm, sp, selector, rest[0] if rest else None)
    elif a.startswith("bonestyle="):
        finish, src = a[10:].split(":")
        bone_styles[finish] = tuple(map(int, src.split(".")))
    elif a.startswith("partbone="):
        # partbone=<part>:<bone> binds every vertex tagged "<finish>@<part>" to that bone
        part, b = a[9:].split(":")
        part_bones[part] = b
    elif a.startswith("ownuv="):
        # ownuv=<mesh>.<prim>:<scale u>,<scale v>,<offset u>,<offset v>: TEXCOORD_0 is the group's own UV
        # (glTF frame) times scale plus offset, after any style: a badge keeps its place in its own atlas,
        # pasted into a box of the donor's badge texture (2026-12-17)
        where, xf = a[6:].split(":")
        m, p = map(int, where.split("."))
        own_uv[(m, p)] = tuple(float(x) for x in xf.split(","))
    elif a.startswith("matid="):
        where, spec = a[6:].split(":", 1)
        m, p = map(int, where.split("."))
        mat_ids[(m, p)] = spec
    elif a.startswith("empty="):
        for w in a[6:].split(","):
            m, p = map(int, w.split("."))
            empties.add((m, p))

g = json.load(open(f"{src_dir}/{stem}.gltf"))
buf = bytearray(open(f"{src_dir}/{stem}.bin", "rb").read())
DT = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32, 5120: np.int8, 5122: np.int16}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}

joints = [g["nodes"][j].get("name") for j in g["skins"][0]["joints"]]
# styles are read from the car as it was, not from slots this run has already replaced
orig_meshes = json.loads(json.dumps(g["meshes"]))
bone_index = joints.index(bone)


def model_bones():
    """The bones each model's original vertices are bound to. With the `modelbones` argument,
    every new vertex is bound to a bone its model already has, so no model's palette grows."""
    out = {}
    for mi, mesh in enumerate(orig_meshes):
        have = set()
        for prim in mesh["primitives"]:
            a = prim["attributes"]
            jo, wt = read(a["JOINTS_0"]), read(a["WEIGHTS_0"])
            for k in range(jo.shape[1]):
                have |= set(jo[wt[:, k] > 0, k].astype(int).tolist())
        out[mi] = have
    return out


def in_model(mi, bones):
    """Each bone in `bones` (joint indices), or the nearest bone model `mi` already has:
    <bone>_mesh (boot -> boot_mesh), then bodyshell, then chassis, then the model's commonest."""
    have = MODEL_BONES[mi]
    out = np.array(bones, dtype=np.int64).copy()
    for b in set(out.tolist()):
        if b in have:
            continue
        name = joints[b]
        for alt in (name + "_mesh", "bodyshell", "chassis"):
            if alt in joints and joints.index(alt) in have:
                out[out == b] = joints.index(alt)
                MOVED[(mi, name)] = alt
                break
        else:
            out[out == b] = sorted(have)[0]
            MOVED[(mi, name)] = joints[sorted(have)[0]]
    return out


MOVED = {}
# Off by default: tried against the M3's flickering triangles (2026-12-09) and it did not fix them.
MODEL_BONES_ONLY = "modelbones" in sys.argv[6:]


def read(ai):
    a = g["accessors"][ai]
    v = g["bufferViews"][a["bufferView"]]
    dt, nc = DT[a["componentType"]], NC[a["type"]]
    esz = np.dtype(dt).itemsize * nc
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride") or esz
    idx = start + np.arange(a["count"])[:, None] * stride + np.arange(esz)[None, :]
    return np.frombuffer(bytes(np.frombuffer(buf, np.uint8)[idx].reshape(-1)), dt).reshape(a["count"], nc)


MODEL_BONES = None  # set below, once read() exists


def first_use_order(grp):
    """The group with its triangles grouped by tag (part and bone) and its vertices renumbered in
    the order the triangles first use them. Every stock GTA VI geometry stores its vertices in
    first-use order (all slots of the Tulip and the Bogan); new geometry in any other order had
    vertices take the wrong bone in game (parts left behind, triangles stretched, 2026-12-09)."""
    idx = grp["idx"].astype(np.int64)
    if "tag" in grp:
        idx = idx[np.argsort(grp["tag"][idx[:, 0]], kind="stable")]
    flat = idx.reshape(-1)
    _, first = np.unique(flat, return_index=True)
    order = np.unique(flat)[np.argsort(first)]  # used vertices, by first use
    unused = np.setdiff1d(np.arange(len(grp["pos"])), order)
    order = np.concatenate([order, unused])
    new_of = np.empty(len(order), np.int64)
    new_of[order] = np.arange(len(order))
    out = dict(grp)
    for k in ("pos", "nrm", "uv", "tag"):
        if k in out:
            out[k] = out[k][order]
    out["idx"] = new_of[idx].astype(grp["idx"].dtype)
    return out


def write(ai_template, arr, target="ARRAY_BUFFER"):
    a = dict(g["accessors"][ai_template])
    dt = DT[a["componentType"]]
    data = np.ascontiguousarray(arr.astype(dt)).tobytes()
    while len(buf) % 4:
        buf.append(0)
    g["bufferViews"].append({"buffer": 0, "byteOffset": len(buf), "byteLength": len(data)})
    buf.extend(data)
    a.pop("byteOffset", None)
    a.pop("sparse", None)
    a["bufferView"] = len(g["bufferViews"]) - 1
    a["count"] = int(arr.shape[0])
    if a["type"] == "VEC3" and a["componentType"] == 5126:
        a["min"] = arr.min(0).astype(float).tolist()
        a["max"] = arr.max(0).astype(float).tolist()
    else:
        a.pop("min", None)
        a.pop("max", None)
    g["accessors"].append(a)
    return len(g["accessors"]) - 1


def select(src, selector):
    """Vertices of a source primitive: "<z" below a height, ">z" above it, "bone:NAME" bound
    mostly to that bone."""
    if selector.startswith("bone:"):
        j = joints.index(selector[5:])
        return read(src["JOINTS_0"])[:, 0] == j
    z = read(src["POSITION"])[:, 2]
    return z < float(selector[1:]) if selector[0] == "<" else z > float(selector[1:])


def style_values(sm, sp, selector):
    """Every TEXCOORD_n and COLOR_n of the most common such tuple among the selected vertices of a
    source primitive: a part of that look (e.g. the matte underbody of a shader that is chrome
    elsewhere)."""
    src = orig_meshes[sm]["primitives"][sp]["attributes"]
    keys = sorted(k for k in src if k.startswith(("TEXCOORD_", "COLOR_")))
    sel = select(src, selector)
    if not sel.any():
        sys.exit(f"style {sm}.{sp} {selector}: no vertex selected")
    cols = [read(src[k])[sel] for k in keys]
    rows = Counter(tuple(np.round(np.concatenate([c[i] for c in cols]), 4)) for i in range(int(sel.sum())))
    best = np.array(rows.most_common(1)[0][0])
    out, at = {}, 0
    for k, c in zip(keys, cols):
        out[k] = best[at:at + c.shape[1]]
        at += c.shape[1]
    return out


def material_ids(spec, pos, nrm, idx=None):
    """Per vertex material index from a matid spec, -1 where it leaves the vertex alone."""
    ids = np.full(len(pos), -1)
    if spec.startswith("swatch:"):
        _, axis, lst = spec.split(":")
        vals = [int(x) for x in lst.split(",")]
        c = pos[:, "xyz".index(axis)]
        k = ((c - c.min()) / (c.max() - c.min() + 1e-9) * len(vals)).astype(int).clip(0, len(vals) - 1)
        return np.array(vals)[k]
    nz = nrm[:, 2] / (np.linalg.norm(nrm, axis=1) + 1e-9)
    piece = None
    for r in json.load(open(spec.lstrip("@"))):
        sel = np.ones(len(pos), bool)
        if "box" in r:
            lo, hi = np.array(r["box"][0]), np.array(r["box"][1])
            if r.get("piece"):
                # whole connected pieces whose centre is in the box: the index is blended across a
                # triangle, so a triangle must not span two materials (2026-12-17 swatch test)
                if piece is None:
                    piece = pieces(pos, idx)
                cen = np.array([np.bincount(piece, pos[:, a]) / np.bincount(piece) for a in range(3)]).T
                inside = ((cen >= lo) & (cen <= hi)).all(1)
                sel &= inside[piece]
            else:
                sel &= ((pos >= lo) & (pos <= hi)).all(1)
        if "nz" in r:
            sel &= (nz >= r["nz"][0]) & (nz <= r["nz"][1])
        ids[sel] = r["id"]
    return ids


def pieces(pos, idx):
    """Connected piece number per vertex, corners at one position joined."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, weld = np.unique(np.round(pos, 5), axis=0, return_inverse=True)
    weld = weld.ravel()
    t = weld[idx]
    n = weld.max() + 1
    a = coo_matrix((np.ones(2 * len(t)), (np.r_[t[:, 0], t[:, 1]], np.r_[t[:, 1], t[:, 2]])), shape=(n, n))
    _, lab = connected_components(a, directed=False)
    return lab[weld]


def tangents(n):
    up = np.where(np.abs(n[:, 2:3]) < 0.9, [[0, 0, 1]], [[1, 0, 0]])
    t = np.cross(up, n)
    t /= np.linalg.norm(t, axis=1, keepdims=True) + 1e-9
    return np.hstack([t, np.ones((len(n), 1))])


def joints_weights(a_j, a_w, n, bones=None, mi=None):
    jt = np.zeros((n, NC[g["accessors"][a_j]["type"]]))
    jt[:, 0] = bone_index if bones is None else bones
    if mi is not None and MODEL_BONES_ONLY:
        jt[:, 0] = in_model(mi, jt[:, 0].astype(np.int64))
    w = np.zeros((n, NC[g["accessors"][a_w]["type"]]))
    w[:, 0] = 255 if g["accessors"][a_w]["componentType"] == 5121 else (65535 if g["accessors"][a_w]["componentType"] == 5123 else 1.0)
    return jt, w


# a group the car has nothing for (no lamp lenses, say) leaves its slot empty
MODEL_BONES = model_bones()
for key, grp_name in list(puts.items()):
    if not (Path(groups_dir) / f"{grp_name}.npz").exists():
        print(f"no group {grp_name}: slot {key[0]}.{key[1]} left empty")
        del puts[key]
        empties.add(key)

for mi, mesh in enumerate(g["meshes"]):
    for pi, prim in enumerate(mesh["primitives"]):
        key = (mi, pi)
        attrs = prim["attributes"]
        old_n = g["accessors"][attrs["POSITION"]]["count"]
        old_t = g["accessors"][prim["indices"]]["count"] // 3
        if key in puts:
            grp = first_use_order(dict(np.load(Path(groups_dir) / f"{puts[key]}.npz")))
            pos, nrm, uv, idx = grp["pos"], grp["nrm"], grp["uv"], grp["idx"]
            n = len(pos)
            # A slot may now take more than the donor held: openrage moves a grown buffer into room
            # other slots gave up (the model's total size is fixed by the archive table). Past that
            # room the import refuses the row. A geometry holds at most 65,536 vertices.
            if n > 65536:
                sys.exit(f"{mi}.{pi} {puts[key]}: {n} verts > 65,536")
            if n > old_n or len(idx) > old_t:
                print(f"{mi}.{pi} {puts[key]}: grows past the donor's {old_n} verts / {old_t} tris to {n} / {len(idx)}")
            new = {}
            style = style_values(*styles[key]) if key in styles else {}
            # per-finish overrides: (vertex mask, style values, bone index)
            overrides, bones = [], np.full(n, bone_index)
            if "tag" in grp:
                for ti, tname in enumerate(grp["tags"]):
                    tname = str(tname)
                    finish, _, part = tname.partition("@")
                    rule = tag_rules.get(tname) or tag_rules.get(finish)
                    bone_name = ((rule[3] if rule and rule[3] else None) or part_bones.get(part)
                                 or (part[2:] if part.startswith("b.") else None))
                    mask = grp["tag"] == ti
                    if rule:
                        overrides.append((mask, style_values(*rule[:3])))
                    elif finish in bone_styles and bone_name:
                        sm, sp = bone_styles[finish]
                        src = orig_meshes[sm]["primitives"][sp]["attributes"]
                        if select(src, "bone:" + bone_name).any():
                            overrides.append((mask, style_values(sm, sp, "bone:" + bone_name)))
                            rule = (sm, sp, "bone:" + bone_name, None)
                    if bone_name:
                        bones[mask] = joints.index(bone_name)
                    if rule or bone_name:
                        print(f"      {tname}: {int(mask.sum())} verts"
                              + (f" <- {rule[0]}.{rule[1]} {rule[2]}" if rule else "")
                              + (f", bone {bone_name}" if bone_name else ""))
            for name, ai in attrs.items():
                if name in style:
                    arr = np.tile(style[name], (n, 1))
                elif name == "POSITION":
                    arr = pos
                elif name == "NORMAL":
                    arr = nrm / (np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-9)
                elif name == "TANGENT":
                    arr = tangents(nrm)
                elif name.startswith("TEXCOORD_"):
                    arr = np.column_stack([uv[:, 0], 1.0 - uv[:, 1]])  # Blender UV origin is bottom-left
                    arr = np.where(np.abs(arr) > 3.9, arr - np.floor(arr), arr)  # the game stores -4..4
                elif name.startswith("COLOR_"):
                    old = read(ai)
                    common = Counter(map(tuple, old.tolist())).most_common(1)[0][0]
                    arr = np.tile(np.array(common), (n, 1))
                elif name == "JOINTS_0":
                    arr = joints_weights(ai, attrs["WEIGHTS_0"], n, bones, mi=mi)[0]
                elif name == "WEIGHTS_0":
                    arr = joints_weights(attrs["JOINTS_0"], ai, n)[1]
                else:
                    sys.exit(f"{mi}.{pi}: no rule for attribute {name}")
                arr = np.array(arr, dtype=np.float64)
                for mask, values in overrides:
                    if name in values:
                        arr[mask] = values[name]
                if name == "COLOR_0" and key in mat_ids:
                    ids = material_ids(mat_ids[key], pos, nrm, idx)
                    sel = ids >= 0
                    arr[sel, 3] = ids[sel] / 255.0
                    print(f"      material index: {int(sel.sum())} verts, "
                          + ", ".join(f"{i}x{c}" for i, c in sorted(Counter(ids[sel].tolist()).items())))
                if name == "TEXCOORD_0" and key in own_uv:
                    su, sv, ou, ov = own_uv[key]
                    u, v = uv[:, 0] - np.floor(uv[:, 0]), (1.0 - uv[:, 1]) - np.floor(1.0 - uv[:, 1])
                    arr = np.column_stack([u * su + ou, v * sv + ov])
                new[name] = write(ai, arr)
            prim["attributes"] = new
            prim["indices"] = write(prim["indices"], idx.reshape(-1, 1))
            print(f"put   {mi}.{pi:<2} {puts[key]:<6} {n:6d} verts {len(idx):6d} tris (was {old_n} / {old_t})")
        elif key in empties:
            new = {}
            for name, ai in attrs.items():
                arr = read(ai)[:3].astype(np.float64)
                if name == "POSITION":
                    arr = np.array([[0, 0, 0], [0.001, 0, 0], [0, 0.001, 0]], np.float64)
                elif name in ("JOINTS_0", "WEIGHTS_0"):
                    jt, w = joints_weights(attrs["JOINTS_0"], attrs["WEIGHTS_0"], 3, mi=mi)
                    arr = jt if name == "JOINTS_0" else w
                new[name] = write(ai, arr)
            prim["attributes"] = new
            prim["indices"] = write(prim["indices"], np.array([[0], [1], [2]]))
            print(f"empty {mi}.{pi:<2} (was {old_n} / {old_t})")

for (mi, name), alt in sorted(MOVED.items()):
    print(f"model {mi}: {name} is not one of its bones, bound to {alt} instead")
g["buffers"][0]["byteLength"] = len(buf)
Path(out_dir).mkdir(parents=True, exist_ok=True)
g["buffers"][0]["uri"] = f"{stem}.bin"
open(f"{out_dir}/{stem}.bin", "wb").write(bytes(buf))
json.dump(g, open(f"{out_dir}/{stem}.gltf", "w"))
print("written", f"{out_dir}/{stem}.gltf")
