#!/usr/bin/env python3
"""Guess roles: material rules for a model map from each material's look and place in the scan.

  python tools/import/guess_roles.py <car>              print the guesses
  python tools/import/guess_roles.py <car> --compare    against the car's map as it is
  python tools/import/guess_roles.py <car> --write      put the guesses into the car's map

The same steps as the m3-competition map made by hand (docs/findings.md):
  glass     alpha BLEND, see-through (base alpha under 0.9), not glowing
  lamp      glowing materials, mostly at the ends of the car; glowing ones in the cabin are interior
  paint     the biggest glossy material that wraps the car, and any material that looks the same
  drop      bits left at the wheel arches (brakes, tyre remnants)
  engine    materials under the bonnet; interior: materials in the cabin box
  black     everything else
Reads the map editor's scan (tools/blender/map_scan.py, pieces in the model's world frame) and the
glTF's own materials (colour, alpha, metallic, roughness, emission). Python standard library only.
Rules are written as "|<material>" (the key is "<object>|<material>", so the material starts after the
bar) and sorted longest first, since rules match by substring and the first match wins.
"""
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model_map  # noqa: E402

GLASS_ALPHA = 0.9     # BLEND with a base alpha under this is see-through
GLOW = 0.05           # emissiveFactor above this glows
END_SHARE = 0.2       # the front and rear fifth of the length are the "ends"
# words in a material's own name that say its role; they come before the look and the place
# (each pattern matches at the start of a word; CamelCase names are split into words first)
NAMED = [(r"paint|carpaint|bodycol", "paint"), (r"lens", "lens"), (r"glass|window|windscreen|windshield", "glass"),
         (r"light(?! (?:grey|gray|blue|green|brown|metal))|lamp", "lamp"), (r"interior|seat|dash|belt|steer|carpet|leather", "interior"),
         (r"engine|motor", "engine"), (r"chrome", "chrome"), (r"calip|callip|brake|rotor|disc|tyre|tire", "drop"),
         (r"underside|underbody|chassis|base", "underside"), (r"grill|carbon|badge|logo|manufacturer", "black"),
         (r"colou?red|accent|secondary", "accent")]


def _gltf_materials(source):
    """{material name: glTF material} or {} (.blend, unreadable file)."""
    try:
        import model_report
        return {m.get("name", ""): m for m in model_report._gltf_json(source).get("materials", [])}
    except Exception:
        return {}


def _look(m):
    pbr = (m or {}).get("pbrMetallicRoughness", {})
    col = pbr.get("baseColorFactor", [1, 1, 1, 1])
    emit = (m or {}).get("emissiveFactor", [0, 0, 0])
    strength = ((m or {}).get("extensions", {}).get("KHR_materials_emissive_strength", {})
                .get("emissiveStrength", 1))
    return {"known": bool(m), "col": [round(c, 3) for c in col[:3]], "alpha": col[3] if len(col) > 3 else 1,
            "blend": (m or {}).get("alphaMode") == "BLEND", "tex": "baseColorTexture" in pbr,
            "metal": pbr.get("metallicFactor", 1), "rough": pbr.get("roughnessFactor", 1),
            "glow": max(emit) * strength if emit else 0}


def _same_look(a, b):
    return (a["known"] and b["known"] and a["tex"] == b["tex"] and a["blend"] == b["blend"]
            and all(abs(x - y) <= 0.03 for x, y in zip(a["col"], b["col"]))
            and abs(a["rough"] - b["rough"]) <= 0.12 and abs(a["metal"] - b["metal"]) <= 0.15)


def _material_of(name, mats):
    """The glTF material behind a Blender material name (Blender adds .001 to names it already has)."""
    if name in mats:
        return mats[name]
    base = re.sub(r"\.\d{3}$", "", name)
    return mats.get(base)


def with_hubs(scan, d):
    """The map, with Prepare model's hub empties as its wheels when it has none yet (as the editor does)."""
    hubs = ["wheel_lf", "wheel_rf", "wheel_lr", "wheel_rr"]
    names = {o["name"] for o in scan["objects"] if o["type"] == "EMPTY"}
    if not [w for w in model_map.get(d, "wheels.empties", []) if w] and all(h in names for h in hubs):
        d = {**d, "wheels": {**d.get("wheels", {}), "empties": hubs, "drop_children": True}}
    return d


def car_frame(scan, d):
    """The car's size and wheel hubs, in the map's model frame, from the pieces the build keeps."""
    fr = model_map.frame(d)
    labels, _ = model_map.classify(scan, {**d, "materials": [["", "black"]]})
    boxes = [model_map.box_model(pc["lo"], pc["hi"], fr) + (pc,)
             for pc, lab in zip(scan["pieces"], labels) if lab]
    lo = [min(b[0][i] for b in boxes) for i in range(3)]
    hi = [max(b[1][i] for b in boxes) for i in range(3)]
    half_w = max(abs(lo[0]), abs(hi[0]))
    objs = {o["name"]: o for o in scan["objects"]}
    hubs = [model_map.to_model(objs[w]["pos"], fr) for w in model_map.get(d, "wheels.empties", []) if w in objs]
    length = hi[1] - lo[1]
    if len(hubs) < 2:  # no empties: hubs where most cars have them
        hubs = [(sx * (half_w - 0.15), y, 0.33) for sx in (-1, 1)
                for y in (hi[1] - 0.19 * length, lo[1] + 0.19 * length)]
    front = max(h[1] for h in hubs)
    rear = min(h[1] for h in hubs)
    radius = min(0.5, max(0.25, sum(h[2] for h in hubs) / len(hubs)))
    return {"fr": fr, "lo": lo, "hi": hi, "half_w": half_w, "length": length, "hubs": hubs, "front_hub": front,
            "rear_hub": rear, "radius": radius, "boxes": boxes, "labels": labels}


def _tops(scan, C, see_through):
    """Per piece, the share of its preview triangles that something opaque covers from above (a
    height map of the car's top on a 5 cm grid, from the scan's preview triangles)."""
    import array
    import base64
    buf = array.array("f")
    buf.frombytes(base64.b64decode(scan.get("preview", "")))
    if sys.byteorder != "little":
        buf.byteswap()
    fr = C["fr"]
    cells = []  # per kept piece: [(cell, z)] of its triangles' centres
    top = {}
    for lo, hi, pc in C["boxes"]:
        out = []
        for t in range(pc.get("first", 0), pc.get("first", 0) + pc.get("count", 0)):
            v = buf[t * 9:t * 9 + 9]
            x, y, z = model_map.to_model(((v[0] + v[3] + v[6]) / 3, (v[1] + v[4] + v[7]) / 3,
                                          (v[2] + v[5] + v[8]) / 3), fr)
            cell = (int(math.floor(x / 0.05)), int(math.floor(y / 0.05)))
            out.append((cell, z))
            if pc["mat"] not in see_through and z > top.get(cell, -9):
                top[cell] = z
        cells.append(out)
    return [sum(1 for cell, z in out if z < top.get(cell, -9) - 0.04) / len(out) if out else 0 for out in cells]


def _regions(lo, hi, C, covered=0.0):
    """Which places a piece's box lies in: arch, cabin, bay (under the bonnet), end."""
    c = [(lo[i] + hi[i]) / 2 for i in range(3)]
    size = max(hi[i] - lo[i] for i in range(3))
    W, r = C["half_w"], C["radius"]
    out = set()
    near = min(math.dist(c, h) for h in C["hubs"])
    if near < 1.2 * r and size < 2.4 * r and abs(c[0]) > 0.45 * W:
        out.add("arch")
    inside_x = abs(c[0]) < 0.8 * W
    roof = lo[2] >= C["hi"][2] - 0.25 and hi[2] >= C["hi"][2] - 0.08  # a slab at the top is the roof
    if (inside_x and not roof and C["rear_hub"] - 0.15 <= c[1] <= C["front_hub"] - 0.35
            and 0.15 <= c[2] <= C["hi"][2] - 0.05):
        out.add("cabin")
    elif (inside_x and C["front_hub"] - 0.45 <= c[1] <= C["hi"][1] - 0.1 * C["length"] and 0.25 <= c[2]
          and hi[2] <= 0.75 * C["hi"][2] and covered >= 0.5):  # below the bonnet line, with a top over it
        out.add("bay")
    if c[1] > C["hi"][1] - END_SHARE * C["length"] or c[1] < C["lo"][1] + END_SHARE * C["length"]:
        out.add("end")
    return out


def guess(scan, source, d):
    """[{mat, role, why, tris, pieces, look}] for every material the build keeps, biggest first."""
    mats = _gltf_materials(source)
    C = car_frame(scan, with_hubs(scan, d))
    looks = {}
    for _, _, pc in C["boxes"]:
        if pc["mat"] not in looks:
            looks[pc["mat"]] = _look(_material_of(pc["mat"], mats))
    see_through = {m for m, L in looks.items() if L["blend"] and L["alpha"] < GLASS_ALPHA}
    cover = _tops(scan, C, see_through)
    per = {}
    for (lo, hi, pc), cov in zip(C["boxes"], cover):
        g = per.setdefault(pc["mat"], {"mat": pc["mat"], "tris": 0, "pieces": 0, "lo": list(lo), "hi": list(hi),
                                       "where": {"arch": 0, "cabin": 0, "bay": 0, "end": 0}})
        g["tris"] += pc["tris"]
        g["pieces"] += 1
        for i in range(3):
            g["lo"][i] = min(g["lo"][i], lo[i])
            g["hi"][i] = max(g["hi"][i], hi[i])
        for k in _regions(lo, hi, C, cov):
            g["where"][k] += pc["tris"]
    rows = sorted(per.values(), key=lambda g: -g["tris"])
    for g in rows:
        g["look"] = looks[g["mat"]]
        g["share"] = {k: round(v / g["tris"], 2) for k, v in g["where"].items()} if g["tris"] else {}
        del g["where"]

    def wraps(g, k=0.85):
        return (g["hi"][1] - g["lo"][1] >= k * C["length"] and g["hi"][0] - g["lo"][0] >= k * 2 * C["half_w"]
                and g["hi"][2] >= k * C["hi"][2])

    # names first, then glass and glowing materials: none of these count as paint
    for g in rows:
        L = g["look"]
        word = re.sub(r"[^a-z]+", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", g["mat"]).lower())
        hit = next((m for pat, _ in NAMED for m in [re.search(r"\b(?:" + pat + ")", word)] if m), None)
        if hit:
            role = next(r for pat, r in NAMED if re.search(r"\b(?:" + pat + ")", word))
            g["role"], g["why"] = role, f"name says {hit.group(0)}"
        elif L["blend"] and L["alpha"] < GLASS_ALPHA and L["glow"] <= GLOW:
            g["role"], g["why"] = "glass", f"see-through (alpha BLEND, {L['alpha']:.2f})"
        elif L["glow"] > GLOW:
            s = g["share"]
            if s.get("cabin", 0) > s.get("end", 0):
                g["role"], g["why"] = "interior", f"glows, {s['cabin']:.0%} in the cabin"
            else:
                g["role"], g["why"] = "lamp", f"glows, {s.get('end', 0):.0%} at the ends"
    # paint: the biggest glossy material wrapping the car, then the ones that look the same
    cands = [] if any(g.get("role") == "paint" for g in rows) else [g for g in rows if "role" not in g and not g["look"]["blend"] and wraps(g)
             and (g["look"]["metal"] >= 0.3 or g["look"]["rough"] < 0.5)]
    paint = max(cands, key=lambda g: g["tris"]) if cands else None
    if paint:
        paint["role"], paint["why"] = "paint", "biggest glossy material wrapping the car"
        for g in rows:
            if "role" not in g and _same_look(g["look"], paint["look"]) and wraps(g, 0.5):
                g["role"], g["why"] = "paint", f"looks like {paint['mat']}"
    for g in rows:
        if "role" in g:
            continue
        s = g["share"]
        if s.get("arch", 0) >= 0.8 and not wraps(g, 0.5) or s.get("arch", 0) >= 0.95:
            g["role"], g["why"] = "drop", f"{s['arch']:.0%} at the wheel arches"
        elif s.get("bay", 0) >= 0.5 and s.get("bay", 0) > s.get("cabin", 0) and not wraps(g):
            g["role"], g["why"] = "engine", f"{s['bay']:.0%} under the bonnet"
        elif s.get("cabin", 0) >= 0.5 and s.get("end", 0) < 0.3 and not wraps(g):
            # trim all round the car, or with much of it at the ends, stays black
            g["role"], g["why"] = "interior", f"{s['cabin']:.0%} in the cabin"
        else:
            g["role"], g["why"] = "black", "none of the above"
    return rows, C


def rules(rows):
    """[["|<material>", role]], longest first (rules match by substring, first match wins)."""
    out = [["|" + g["mat"], g["role"]] for g in rows if g["mat"]]
    return sorted(out, key=lambda r: -len(r[0]))


def merged(d, new_rules):
    """The map's materials with the guesses in: object rules ("Obj|") stay first, then the guesses,
    then the general word rules ("paint", "glass", ..., "" -> black). Old "|<material>" rules go."""
    old = d.get("materials", [])
    objects = [r for r in old if "|" in r[0] and not r[0].startswith("|")]
    general = [r for r in old if "|" not in r[0]]
    return objects + new_rules + general


def current_roles(scan, d):
    """{material: role} as the map has it now (the role most of each material's triangles get)."""
    mats = d.get("materials", [])
    tally = {}
    for pc in scan["pieces"]:
        role = model_map.role_of(pc["obj"] + "|" + pc["mat"], mats)
        t = tally.setdefault(pc["mat"], {})
        t[role] = t.get(role, 0) + pc["tris"]
    return {m: max(t, key=t.get) for m, t in tally.items()}


def for_car(name):
    """(rows, frame, map dict, map path, scan) for a car with a scanned model and a map."""
    import project
    p = project.load(name)
    if not p or not p.get("source"):
        raise SystemExit(f"no car {name} with a model")
    f = project.scan_file(name, p["source"])
    if not f.exists():
        raise SystemExit(f"{name}: scan the model first (Map parts, Scan model)")
    scan = json.loads(f.read_text(encoding="utf-8"))
    mp = model_map.map_path(p.get("map") or name)
    d = json.loads(mp.read_text(encoding="utf-8")) if mp and mp.exists() else model_map.starter()
    rows, C = guess(scan, p["source"], d)
    return rows, C, d, mp, scan


def main():
    a = sys.argv[1:]
    if not a:
        raise SystemExit(__doc__)
    rows, C, d, mp, scan = for_car(a[0])
    now = current_roles(scan, d) if "--compare" in a else {}
    same = 0
    print(f"car {C['length']:.2f} m long, {2 * C['half_w']:.2f} m wide, {C['hi'][2]:.2f} m high; "
          f"hubs at y {C['front_hub']:+.2f} / {C['rear_hub']:+.2f}, tyre radius {C['radius']:.2f}")
    for g in rows:
        mark = ""
        if now:
            ok = now.get(g["mat"]) == g["role"]
            same += ok
            mark = "  ok" if ok else f"  MAP: {now.get(g['mat'])}"
        print(f"{g["mat"][-40:]:40s} {g['tris']:7d} {g['role']:9s} {g['why']}{mark}")
    if now:
        t = sum(g["tris"] for g in rows) or 1
        st = sum(g["tris"] for g in rows if now.get(g["mat"]) == g["role"])
        print(f"same as the map: {same} of {len(rows)} materials, {st / t:.1%} of the triangles")
    if "--write" in a:
        d = with_hubs(scan, d)
        d["materials"] = merged(d, rules(rows))
        mp.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {len(rows)} rules to {mp}")


if __name__ == "__main__":
    main()
