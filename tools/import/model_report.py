#!/usr/bin/env python3
"""A quick check of a downloaded car model, before any mapping: is it ready for the build?

  python tools/import/model_report.py <model.glb | .gltf>

Reads only the glTF's JSON (no Blender, well under a second): triangles, length, whether its
vertices are welded, and whether it has an empty at each wheel hub. Each finding says whether
"Prepare model" (tools/blender/prepare_glb.py) fixes it. Python standard library only.
"""
import json
import math
import re
import struct
import sys
from pathlib import Path

TRIS_OK = 300_000        # the build thins every part to the donor's ~105k anyway; past this it shows
LENGTH_OK = (3.0, 6.5)   # metres: a car, in metres
HUB_NAMES = ("wheel", "whl", "tyre", "tire", "hub")


def _gltf_json(path):
    p = Path(path)
    if p.suffix.lower() == ".gltf":
        return json.loads(p.read_text(encoding="utf-8"))
    with open(p, "rb") as f:
        head = f.read(20)
        if head[:4] != b"glTF":
            raise ValueError("not a binary glTF (.glb) file")
        n = struct.unpack_from("<I", head, 12)[0]
        return json.loads(f.read(n))


def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _local(node):
    if "matrix" in node:
        m = node["matrix"]  # column-major
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    tx, ty, tz = node.get("translation", (0, 0, 0))
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = node.get("scale", (1, 1, 1))
    r = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [[r[0][0] * sx, r[0][1] * sy, r[0][2] * sz, tx],
            [r[1][0] * sx, r[1][1] * sy, r[1][2] * sz, ty],
            [r[2][0] * sx, r[2][1] * sy, r[2][2] * sz, tz],
            [0, 0, 0, 1]]


def facts(path):
    """Numbers about the model: triangles, vertices, size (glTF is Y up), objects, wheel empties."""
    j = _gltf_json(path)
    nodes, meshes, acc = j.get("nodes", []), j.get("meshes", []), j.get("accessors", [])
    eye = [[float(i == k) for k in range(4)] for i in range(4)]
    world, in_wheel = {}, set()

    def is_hub(n):
        # an empty with the wheel under it, or one named for a corner (Prepare model mirrors a hub
        # for a side the model has no wheels on, as GTA-style models carry the left wheels only)
        name = n.get("name", "").lower()
        return "mesh" not in n and ((n.get("children") and any(k in name for k in HUB_NAMES))
                                    or re.fullmatch(r"(wheel|hub)_[lr][fr]", name) is not None)

    def walk(i, parent, wheel=False):
        world[i] = _mul(parent, _local(nodes[i]))
        wheel = wheel or is_hub(nodes[i])
        if wheel:
            in_wheel.add(i)
        for c in nodes[i].get("children", []):
            walk(c, world[i], wheel)

    scene = j.get("scenes", [{}])[j.get("scene", 0)] if j.get("scenes") else {"nodes": list(range(len(nodes)))}
    for i in scene.get("nodes", []):
        walk(i, eye)
    lo, hi = [math.inf] * 3, [-math.inf] * 3
    node_box = {}  # mesh node -> (lo, hi) in world space
    see_through = {i for i, m in enumerate(j.get("materials", [])) if m.get("alphaMode") == "BLEND"}
    tris = verts = objects = glass = wheels = 0
    for i, m in world.items():
        n = nodes[i]
        if "mesh" not in n:
            continue
        objects += 1
        for p in meshes[n["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            pa = acc[p["attributes"]["POSITION"]]
            verts += pa["count"]
            t = (acc[p["indices"]]["count"] if "indices" in p else pa["count"]) // 3
            tris += t
            if i in in_wheel:
                wheels += t
            elif p.get("material") in see_through:
                glass += t
            if "min" in pa and "max" in pa:
                for cx in (pa["min"][0], pa["max"][0]):
                    for cy in (pa["min"][1], pa["max"][1]):
                        for cz in (pa["min"][2], pa["max"][2]):
                            v = [sum(m[r][k] * c for k, c in enumerate((cx, cy, cz, 1))) for r in range(3)]
                            lo = [min(a, b) for a, b in zip(lo, v)]
                            hi = [max(a, b) for a, b in zip(hi, v)]
                            nb = node_box.setdefault(i, ([math.inf] * 3, [-math.inf] * 3))
                            node_box[i] = ([min(a, b) for a, b in zip(nb[0], v)], [max(a, b) for a, b in zip(nb[1], v)])
    size = [h - l for l, h in zip(lo, hi)] if objects and lo[0] != math.inf else [0, 0, 0]
    hubs = [nodes[i].get("name", "") for i in world if is_hub(nodes[i])]
    # Real hub empties sit at the four corners; named groups at the origin (some exports) do not count.
    cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
    corners = set()
    for i in world:
        if is_hub(nodes[i]):
            x, z = world[i][0][3], world[i][2][3]
            if abs(x - cx) > 0.2 * size[0] / 2 and abs(z - cz) > 0.2 * size[2] / 2:
                corners.add((x > cx, z > cz))
    hubs_ok = len(corners) == 4

    # The car more than once: sibling groups "car" and "car.001", each about as long as the car.
    def sub_len(i):
        pts = []
        stack = [i]
        while stack:
            k = stack.pop()
            if k in node_box:
                pts += [node_box[k][0], node_box[k][1]]
            stack += nodes[k].get("children", [])
        if not pts:
            return 0.0
        return max(max(p[0] for p in pts) - min(p[0] for p in pts), max(p[2] for p in pts) - min(p[2] for p in pts))

    car_len = max(size[0], size[2])
    copies = []
    for i in world:
        groups = {}
        for c in nodes[i].get("children", []):
            if "mesh" in nodes[c]:
                continue
            n = re.sub(r"(_\d+)+$", "", nodes[c].get("name", ""))
            groups.setdefault(re.sub(r"\.\d{3}$", "", n), []).append((c, bool(re.search(r"\.\d{3}$", n))))
        for mem in groups.values():
            full = [c for c, _ in mem if sub_len(c) > 0.6 * car_len]
            if len(full) >= 2 and any(d for c, d in mem if c in full):
                copies += [nodes[c].get("name", "") for c in full]
    return {"triangles": tris, "glass_triangles": glass, "wheel_triangles": wheels, "hubs_at_corners": hubs_ok, "copies": copies, "vertices": verts, "objects": objects, "materials": len(j.get("materials", [])),
            # glTF is Y up: length is the longer of X and Z, height is Y
            "length": round(max(size[0], size[2]), 3), "width": round(min(size[0], size[2]), 3),
            "height": round(size[1], 3), "wheel_empties": hubs}


def report(path):
    """{facts, issues: [(level, message, fix)], prepare: bool}. level: ok, warn or error."""
    p = Path(path)
    if p.suffix.lower() == ".blend":
        return {"facts": {}, "prepare": False,
                "issues": [("warn", "A .blend file can only be checked by scanning it (step 3).", "")]}
    try:
        f = facts(p)
    except (ValueError, KeyError, IndexError, OSError) as e:
        return {"facts": {}, "prepare": False, "issues": [("error", f"{p.name} could not be read as glTF: {e}.", "Export it again as .glb.")]}
    out, prep = [], False
    t, g, ln = f["triangles"], f["glass_triangles"], f["length"]
    # glass is fitted to the donor's glass slot by the build, and the wheels are left out: not counted
    body = t - g - f["wheel_triangles"]
    glass_note = f" (and {g:,} of glass)" if g else ""
    if body > TRIS_OK:
        prep = True
        out.append(("warn", f"{body:,} triangles{glass_note}: heavy (up to {TRIS_OK:,} works well).",
                    "Prepare model thins it, keeping glass and small parts whole."))
    else:
        out.append(("ok", f"{body:,} triangles{glass_note}", ""))
    if not LENGTH_OK[0] <= ln <= LENGTH_OK[1]:
        prep = True
        out.append(("warn", f"{ln:g} units long: not metres (a car is {LENGTH_OK[0]:g} to {LENGTH_OK[1]:g} m).",
                    "Prepare model scales it to a car's length (give the real length if you know it), "
                    "or set scale in step 3."))
    else:
        out.append(("ok", f"{ln:.2f} m long, {f['width']:.2f} m wide, {f['height']:.2f} m high", ""))
    if t and f["vertices"] >= 2.5 * t:
        prep = True
        out.append(("warn", "Its triangles are not joined to each other (every triangle has vertices of its own), "
                    "so the map cannot tell a door from the body.", "Prepare model welds them."))
    if f["copies"]:
        prep = True
        out.append(("warn", f"The car is in the file more than once ({', '.join(f['copies'][:3])}): the copies would overlap.",
                    "Prepare model keeps the most detailed copy."))
    if not f["hubs_at_corners"]:
        prep = True
        found = f" (found {', '.join(f['wheel_empties'])})" if f["wheel_empties"] else ""
        out.append(("warn", f"No empty at each wheel hub{found}: the build needs four.",
                    "Prepare model finds the wheels and adds wheel_lf, wheel_rf, wheel_lr and wheel_rr."))
    else:
        out.append(("ok", f"Wheel empties: {', '.join(f['wheel_empties'][:6])}", ""))
    return {"facts": f, "issues": out, "prepare": prep}


if __name__ == "__main__":
    r = report(sys.argv[1])
    print(json.dumps(r["facts"]))
    for lv, msg, fix in r["issues"]:
        print(f"{lv:5} {msg}" + (f"\n      -> {fix}" if fix else ""))
    print("Prepare model would help." if r["prepare"] else "Ready to map.")
