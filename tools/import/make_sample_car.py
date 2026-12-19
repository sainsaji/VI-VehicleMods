#!/usr/bin/env python3
"""Make the bundled sample car: an original, simple two-door coupe as a .glb, built from code.

  python tools/import/make_sample_car.py [examples/sample-coupe/sample_coupe.glb]

It is laid out the way the importer expects a detailed model: one object per panel (body, doors,
bonnet, boot, windows, lamps, seats...), one material each, and four wheel-hub empties with the
wheels as their children. Its model map is tools/import/models/sample_coupe.json. Nothing in it
comes from a game or another model, so it can be shared freely (CC0). numpy only.
"""
import json
import math
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]

MATERIALS = {  # name: base colour
    "Paint": (0.72, 0.18, 0.08, 1), "Glass": (0.10, 0.13, 0.16, 0.6), "Lamp": (0.95, 0.93, 0.85, 1),
    "LampLens": (0.85, 0.85, 0.9, 0.5), "TailLens": (0.75, 0.05, 0.05, 0.7), "Interior": (0.12, 0.12, 0.12, 1),
    "Seat": (0.30, 0.20, 0.14, 1), "Trim": (0.05, 0.05, 0.05, 1), "Underbody": (0.08, 0.08, 0.08, 1),
    "Tyre": (0.03, 0.03, 0.03, 1), "Rim": (0.6, 0.6, 0.62, 1),
}


# ---- shapes, in the car's frame: metres, x right, +y front, z up, ground at 0 -------------------------
def box(lo, hi):
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    f = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return np.array(v, float), np.array(f)


def loft(sections):
    """A closed tube through rings [(y, [(x, z), ...]), ...], rings ordered back to front, same size."""
    n = len(sections[0][1])
    v = [(x, y, z) for y, ring in sections for x, z in ring]
    f = []
    for s in range(len(sections) - 1):
        for i in range(n):
            a, b = s * n + i, s * n + (i + 1) % n
            c, d = a + n, b + n
            f += [(a, b, d), (a, d, c)]
    # caps: a fan round each end ring's centre
    for s, flip in ((0, True), (len(sections) - 1, False)):
        y, ring = sections[s]
        cx, cz = sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n
        c = len(v)
        v.append((cx, y, cz))
        for i in range(n):
            a, b = s * n + i, s * n + (i + 1) % n
            f.append((c, b, a) if flip else (c, a, b))
    return np.array(v, float), np.array(f)


def ring(half_w, z0, z1, round_=0.12, steps=3):
    """A rounded box cross-section, counter-clockwise seen from the front."""
    pts = []
    r = min(round_, half_w * 0.5, (z1 - z0) * 0.5)
    corners = [(half_w - r, z0 + r, -90), (half_w - r, z1 - r, 0), (-half_w + r, z1 - r, 90), (-half_w + r, z0 + r, 180)]
    for cx, cz, a0 in corners:
        for k in range(steps + 1):
            a = math.radians(a0 + 90 * k / steps)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def cylinder_x(cx, cy, cz, radius, width, seg=24):
    v, f = [], []
    for side in (-1, 1):
        for k in range(seg):
            a = 2 * math.pi * k / seg
            v.append((cx + side * width / 2, cy + radius * math.cos(a), cz + radius * math.sin(a)))
    for k in range(seg):
        a, b = k, (k + 1) % seg
        f += [(a, b, b + seg), (a, b + seg, a + seg)]
    for side, base in ((0, 0), (1, seg)):
        c = len(v)
        v.append((cx + (-1 if side == 0 else 1) * width / 2, cy, cz))
        for k in range(seg):
            a, b = base + k, base + (k + 1) % seg
            f.append((c, b, a) if side == 0 else (c, a, b))
    return np.array(v, float), np.array(f)


def mirror_x(shape):
    v, f = shape
    v = v * np.array([-1, 1, 1])
    return v, f[:, ::-1]


def quad(p0, p1, p2, p3, t=0.01):
    """A thin panel through four corners (a closed slab of thickness t, pushed along its normal)."""
    p = np.array([p0, p1, p2, p3], float)
    n = np.cross(p[1] - p[0], p[3] - p[0])
    n = n / np.linalg.norm(n) * t / 2
    v = np.vstack([p - n, p + n])
    f = np.array([(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
                  (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)])
    return v, f


# ---- the car ------------------------------------------------------------------------------------------
WB_Y, TRACK_X, HUB_Z, R = 1.40, 0.80, 0.33, 0.33


def car():
    objs = []  # (name, material, (verts, faces), parent)

    def add(name, mat, shape, parent=None):
        objs.append((name, mat, shape, parent))

    # lower body: half width and top line along the car, back to front
    prof = [(-2.20, 0.80, 0.78), (-2.05, 0.88, 0.84), (-1.40, 0.92, 0.86), (-0.60, 0.92, 0.84), (0.60, 0.92, 0.80),
            (1.40, 0.91, 0.76), (1.95, 0.86, 0.70), (2.20, 0.74, 0.62)]
    add("Body", "Paint", loft([(y, ring(w, 0.24, top)) for y, w, top in prof]))
    # cabin: pillars and roof
    cab = [(-1.05, 0.70, 0.86, 1.05), (-0.80, 0.72, 0.86, 1.18), (-0.20, 0.74, 0.86, 1.24), (0.40, 0.74, 0.84, 1.21),
           (0.80, 0.72, 0.82, 0.98)]
    add("Roof", "Paint", loft([(y, ring(w, z0, z1, 0.14)) for y, w, z0, z1 in cab]))
    # opening panels sit on the body
    add("Bonnet", "Paint", quad((-0.74, 1.05, 0.81), (0.74, 1.05, 0.81), (0.66, 2.02, 0.71), (-0.66, 2.02, 0.71), 0.02))
    add("Boot", "Paint", quad((-0.72, -2.08, 0.86), (0.72, -2.08, 0.86), (0.76, -1.38, 0.88), (-0.76, -1.38, 0.88), 0.02))
    for side, tag in ((1, "R"), (-1, "L")):
        sx = lambda s: s if side > 0 else mirror_x(s)  # noqa: E731
        add(f"Door{tag}", "Paint", sx(quad((0.94, -0.50, 0.30), (0.94, 0.78, 0.30), (0.94, 0.78, 0.84), (0.94, -0.50, 0.84), 0.03)))
        add(f"DoorWindow{tag}", "Glass", sx(quad((0.80, -0.45, 0.88), (0.80, 0.62, 0.88), (0.79, 0.62, 1.12), (0.79, -0.40, 1.17), 0.008)))
        add(f"Mirror{tag}", "Trim", sx(box((0.95, 0.56, 0.86), (1.10, 0.70, 0.98))))
        add(f"Headlight{tag}", "Lamp", sx(box((0.42, 2.05, 0.52), (0.72, 2.14, 0.62))))
        add(f"HeadlightCover{tag}", "LampLens", sx(quad((0.40, 2.16, 0.51), (0.74, 2.12, 0.51), (0.74, 2.12, 0.63), (0.40, 2.16, 0.63), 0.006)))
        add(f"Taillight{tag}", "Lamp", sx(box((0.45, -2.20, 0.66), (0.78, -2.14, 0.76))))
        add(f"TaillightCover{tag}", "TailLens", sx(quad((0.44, -2.22, 0.65), (0.79, -2.20, 0.65), (0.79, -2.20, 0.77), (0.44, -2.22, 0.77), 0.006)))
        add(f"Seat{tag}", "Seat", sx(loft([(y, ring(0.2, z0, z1, 0.06)) for y, z0, z1 in
                                             ((-0.55, 0.30, 1.00), (-0.40, 0.30, 0.98), (-0.30, 0.30, 0.52), (0.15, 0.30, 0.50))])))
    # seats sit at x = +-0.35
    objs[:] = [(n, m, ((s[0] + np.array([0.35 if n.endswith("R") else -0.35, 0, 0])) if n.startswith("Seat") else s[0], s[1]), p)
               for n, m, s, p in objs]
    add("Windscreen", "Glass", quad((-0.70, 0.80, 0.87), (0.70, 0.80, 0.87), (0.66, 0.42, 1.20), (-0.66, 0.42, 1.20), 0.008))
    add("RearWindow", "Glass", quad((-0.66, -0.80, 1.17), (0.66, -0.80, 1.17), (0.68, -1.06, 1.02), (-0.68, -1.06, 1.02), 0.008))
    add("Dashboard", "Interior", box((-0.76, 0.48, 0.62), (0.76, 0.78, 0.82)))
    add("Carpet", "Interior", box((-0.78, -0.95, 0.26), (0.78, 0.60, 0.31)))
    add("Grille", "Trim", box((-0.36, 2.15, 0.36), (0.36, 2.21, 0.50)))
    add("Underbody", "Underbody", box((-0.88, -2.10, 0.20), (0.88, 2.10, 0.24)))
    # wheels: an empty at each hub, the tyre and rim as its children (left out by the importer)
    empties = []
    for name, x, y in (("Wheel FL", -TRACK_X, WB_Y), ("Wheel FR", TRACK_X, WB_Y), ("Wheel RL", -TRACK_X, -WB_Y), ("Wheel RR", TRACK_X, -WB_Y)):
        empties.append((name, (x, y, HUB_Z)))
        add(name + " Tyre", "Tyre", cylinder_x(0, 0, 0, R, 0.24), name)
        add(name + " Rim", "Rim", cylinder_x(0, 0, 0, R * 0.62, 0.25, 16), name)
    return objs, empties


# ---- glTF writer -------------------------------------------------------------------------------------
def to_gltf(v):
    """Car frame (z up, +y front) to glTF's (y up); Blender's importer turns it back."""
    return np.c_[v[:, 0], v[:, 2], -v[:, 1]].astype("<f4")


def write_glb(path, objs, empties):
    mats = list(MATERIALS)
    doc = {"asset": {"version": "2.0", "generator": "VI-VehicleMods make_sample_car.py"},
           "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "accessors": [], "bufferViews": [],
           "buffers": [], "materials": [{"name": m, "pbrMetallicRoughness": {"baseColorFactor": list(MATERIALS[m]),
                                                                              "metallicFactor": 0.1 if m != "Rim" else 0.9,
                                                                              "roughnessFactor": 0.4}, "doubleSided": True,
                                         **({"alphaMode": "BLEND"} if MATERIALS[m][3] < 1 else {})} for m in mats]}
    blob = bytearray()

    def view(data, target):
        while len(blob) % 4:
            blob.append(0)
        doc["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
        blob.extend(data)
        return len(doc["bufferViews"]) - 1

    hub = {}
    for name, pos in empties:
        doc["nodes"].append({"name": name, "translation": [float(c) for c in to_gltf(np.array([pos]))[0]], "children": []})
        hub[name] = len(doc["nodes"]) - 1
        doc["scenes"][0]["nodes"].append(hub[name])
    for name, mat, (v, f), parent in objs:
        p = to_gltf(v)
        iv = view(p.tobytes(), 34962)
        doc["accessors"].append({"bufferView": iv, "componentType": 5126, "count": len(p), "type": "VEC3",
                                 "min": p.min(0).tolist(), "max": p.max(0).tolist()})
        ii = view(np.asarray(f, "<u4").tobytes(), 34963)
        doc["accessors"].append({"bufferView": ii, "componentType": 5125, "count": int(np.size(f)), "type": "SCALAR"})
        doc["meshes"].append({"name": name, "primitives": [{"attributes": {"POSITION": len(doc["accessors"]) - 2},
                                                             "indices": len(doc["accessors"]) - 1, "material": mats.index(mat)}]})
        doc["nodes"].append({"name": name, "mesh": len(doc["meshes"]) - 1})
        n = len(doc["nodes"]) - 1
        if parent:
            doc["nodes"][hub[parent]]["children"].append(n)
        else:
            doc["scenes"][0]["nodes"].append(n)
    while len(blob) % 4:
        blob.append(0)
    doc["buffers"].append({"byteLength": len(blob)})
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob))
    out += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(out)
    print(f"{path}: {len(objs)} objects, {sum(len(s[1]) for _, _, s, _ in objs)} triangles, {len(out):,} bytes")


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "examples" / "sample-coupe" / "sample_coupe.glb"
    write_glb(out, *car())
