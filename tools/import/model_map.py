"""Model maps (tools/import/models/<car>.json): what each key means, a starter map, checks, and the same
piece-to-part rules as tools/import/model_car_groups.py (for the editor's preview and for validate.py).

A model map tells the build how to read a detailed model (.glb, .gltf, .blend):
  import     scale and turn that put the model in metres, +Y to the front, Z up, wheels on the ground
  wheels     the four empties at the wheel hubs (their children are the wheels, which are left out)
  materials  [substring, role] pairs, first match wins, matched against "<object name>|<material name>"
  parts      boxes, in that model frame, that pick the doors, mirrors, bonnet, boot and seats out of
             the model's loose pieces (a piece goes wholly to one part)
Keep this file free of Blender imports: ui.py and validate.py run with plain Python.
"""
import copy
import json
import re
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent / "models"

ROLES = {
    "paint": "body paint (the car's colour)",
    "black": "dark trim, grilles, tyres' surroundings",
    "chrome": "chrome trim",
    "accent": "second colour trim",
    "glass": "windows (lamp covers go by position: lens)",
    "lens": "lamp covers",
    "lamp": "lamp insides (they glow); cabin lights by position",
    "interior": "cabin: seats, dashboard, floor",
    "engine": "engine bay",
    "underside": "floor pan and underbody",
    "badge": "badge with its own texture",
    "drop": "left out of the build",
}

# parts.by_object: {"<object name prefix>": part}, objects that go to a part whole, before any box
BY_OBJECT_PARTS = ("door_d", "door_p", "mirror_d", "mirror_p", "bonnet", "boot", "body")

# (key path, kind, help) - kind: range (two numbers, low to high), num, list (of strings)
FIELDS = [
    ("door.abs_x", "range", "how far from the centre line a door piece lies (|x|, m)"),
    ("door.inner_x_or_long", "range", "a door piece starts past the first |x|, or is longer (along y) than the second"),
    ("door.y", "range", "front to back extent of the doors (m, +y is the front)"),
    ("door.z", "range", "bottom to top of the doors (m above the ground)"),
    ("door.not_objects", "list", "object names that are never door pieces (seat belts, say)"),
    ("mirror.abs_x_min", "num", "a mirror piece reaches past this |x|"),
    ("mirror.centre_y", "range", "the mirror's centre, front to back"),
    ("mirror.centre_z", "range", "the mirror's centre, height"),
    ("bonnet.roles", "list", "material roles a bonnet piece can have (empty: no opening bonnet)"),
    ("bonnet.objects", "list", "objects that are the bonnet, whole (for a bonnet cut into strips, with its vents)"),
    ("bonnet.y_min", "num", "a bonnet piece starts in front of this y"),
    ("bonnet.z_min", "num", "and above this height"),
    ("bonnet.min_width", "num", "and is wider than this"),
    ("bonnet.abs_centre_x_max", "num", "and its centre is this close to the centre line"),
    ("boot.abs_x_max", "num", "a boot piece stays within this |x| (negative: no opening boot)"),
    ("boot.y", "range", "front to back extent of the boot lid"),
    ("boot.z_min", "num", "a boot piece starts above this height"),
    ("boot.surface", "num", "keep only pieces within this depth of the lid's top surface (m)"),
    ("seats.abs_x", "range", "the seats' |x|"),
    ("seats.y", "range", "the seats, front to back"),
    ("seats.z", "range", "the seats, bottom to top"),
    ("underside_z_max", "num", "trim below this height goes to the underside slot"),
    ("lamp_y", "range2", "lamps in front of the first y are headlights, behind the second are tail lights"),
    ("lens_front_y_min", "num", "glass in front of this y is a headlight cover"),
    ("lens_rear_y_max", "num", "glass behind this y is a tail light cover"),
    ("floor_z_max", "num", "interior pieces below this height are the floor (-1: none)"),
]

STARTER = {
    "about": "",
    "import": {"scale": 1, "turn_z_deg": 0, "drop_objects": []},
    "wheels": {"empties": [], "drop_children": True},
    "materials": [["paint", "paint"], ["glass", "glass"], ["window", "glass"], ["light", "lamp"],
                  ["interior", "interior"], ["seat", "interior"], ["", "black"]],
    "parts": {
        "door": {"abs_x": [0.55, 1.0], "inner_x_or_long": [0.65, 0.8], "y": [-0.9, 1.0], "z": [0.1, 1.15],
                 "not_objects": []},
        "mirror": {"abs_x_min": 0.95, "centre_y": [0.3, 0.9], "centre_z": [0.75, 1.05]},
        "bonnet": {"roles": ["paint"], "objects": [], "y_min": 0.9, "z_min": 0.6, "min_width": 0.6, "abs_centre_x_max": 0.2},
        "boot": {"abs_x_max": 0.85, "y": [-2.4, -1.2], "z_min": 0.7, "surface": 0.08},
        "seats": {"abs_x": [0.05, 0.62], "y": [-0.6, 0.4], "z": [0.1, 1.05]},
        "underside_z_max": 0.3,
        "lamp_y": [1.3, -1.3],
        "lens_front_y_min": 1.5,
        "lens_rear_y_max": -1.5,
        "floor_z_max": 0.4,
    },
}


def starter(about=""):
    d = copy.deepcopy(STARTER)
    d["about"] = about
    return d


def get(d, path, default=None):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def is_map(d):
    return isinstance(d, dict) and isinstance(d.get("parts"), dict) and "materials" in d


def list_maps():
    out = []
    for f in sorted(MODELS_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if is_map(d):
            out.append({"id": f.stem, "about": d.get("about", "")[:200]})
    return out


def map_path(name):
    if not re.fullmatch(r"[\w-]{1,60}", name or ""):
        return None
    return MODELS_DIR / f"{name}.json"


# ---- checks ---------------------------------------------------------------------------------
def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_map(d):
    """[(level, message, fix)] for a model map; level is error or warn."""
    out = []
    if not isinstance(d, dict):
        return [("error", "The model map is not a JSON object.", "Start again from the starter map.")]
    imp = d.get("import", {})
    if not _num(imp.get("scale", 1)) or imp.get("scale", 1) <= 0:
        out.append(("error", "import.scale must be a number above 0.", "Use 1 for a model in metres, 100 for one in centimetres... "
                    "whatever makes the car about 4.5 m long in the preview."))
    if not _num(imp.get("turn_z_deg", 0)):
        out.append(("error", "import.turn_z_deg must be a number of degrees.", "0 or 180 make the car face +y in most models."))
    emp = get(d, "wheels.empties", [])
    if not isinstance(emp, list) or len(emp) != 4:
        out.append(("error", f"wheels.empties lists {len(emp) if isinstance(emp, list) else 0} wheels, not 4.",
                    "Pick the four wheel-hub empties in the Wheels box (the model needs one empty per wheel)."))
    mats = d.get("materials")
    if not isinstance(mats, list) or not mats:
        out.append(("error", "No materials: every piece would be dark trim.", "Give each material a role in the Materials table."))
    else:
        for i, m in enumerate(mats):
            if not (isinstance(m, list) and len(m) == 2 and isinstance(m[0], str) and m[1] in ROLES):
                out.append(("error", f"materials[{i}] is {json.dumps(m)}: it must be [\"name part\", role], role one of "
                            + ", ".join(ROLES) + ".", "Fix that row in the Materials table."))
        if not any(isinstance(m, list) and m and m[1] == "paint" for m in mats):
            out.append(("warn", "No material is paint: the car will have no body colour.", "Set the body's material to paint."))
    parts = d.get("parts")
    if not isinstance(parts, dict):
        return out + [("error", "No parts section.", "Start from the starter map.")]
    for path, kind, help_ in FIELDS:
        v = get(parts, path)
        if v is None:
            if path in ("floor_z_max", "door.not_objects", "bonnet.objects"):  # optional (maps made before them)
                continue
            out.append(("error", f"parts.{path} is missing ({help_}).", "Fill it in the Parts boxes."))
        elif kind == "num" and not _num(v):
            out.append(("error", f"parts.{path} must be a number.", ""))
        elif kind in ("range", "range2") and not (isinstance(v, list) and len(v) == 2 and all(map(_num, v))):
            out.append(("error", f"parts.{path} must be two numbers, like [0.5, 0.9].", ""))
        elif kind == "range" and v[0] > v[1]:
            out.append(("error", f"parts.{path} goes from {v[0]} down to {v[1]}: the first number must be the lower one.",
                        "Swap the two numbers."))
        elif kind == "list" and not isinstance(v, list):
            out.append(("error", f"parts.{path} must be a list.", ""))
    bo = parts.get("by_object", {})
    if not isinstance(bo, dict) or any(not isinstance(k, str) or not k or v not in BY_OBJECT_PARTS for k, v in bo.items()):
        out.append(("error", "parts.by_object must map object name prefixes to a part: " + ", ".join(BY_OBJECT_PARTS) + ".", ""))
    if isinstance(get(parts, "lamp_y"), list) and len(parts["lamp_y"]) == 2 and all(map(_num, parts["lamp_y"])) \
            and parts["lamp_y"][0] < parts["lamp_y"][1]:
        out.append(("warn", "parts.lamp_y: the headlight line is behind the tail light line.", "The first number is the front one."))
    return out


# ---- the build's rules, on scanned pieces ------------------------------------------------------
def frame(d):
    """(cos, sin, scale) of the map's import transform: model frame = turn_z(scale * world)."""
    import math
    imp = d.get("import", {})
    a = math.radians(imp.get("turn_z_deg", 0) or 0)
    return math.cos(a), math.sin(a), imp.get("scale", 1) or 1


def to_model(p, fr):
    c, s, k = fr
    x, y, z = p[0] * k, p[1] * k, p[2] * k
    return (c * x - s * y, s * x + c * y, z)


def box_model(lo, hi, fr):
    pts = [to_model((x, y, z), fr) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    return [min(p[i] for p in pts) for i in range(3)], [max(p[i] for p in pts) for i in range(3)]


def role_of(key, mats):
    for pat, role in mats:
        if pat in key:
            return role
    return "black"


def _within(v, r):
    return r[0] <= v <= r[1]


def part_of(lo, hi, role, obj, P):
    """model_car_groups.part_of, before its boot surface test (that one needs the triangles)."""
    c = [(lo[i] + hi[i]) / 2 for i in range(3)]
    one_side = lo[0] * hi[0] >= 0 or min(abs(lo[0]), abs(hi[0])) < 0.02
    ax0, ax1 = sorted((abs(lo[0]), abs(hi[0])))
    side = "d" if c[0] < 0 else "p"
    # objects named as a part go to it whole: parts.by_object {"<object name prefix>": part} (a rigged
    # model's pieces by bone, tools/blender/pack_car_glb.py), then bonnet.objects (a bonnet in strips)
    for prefix, part in (P.get("by_object") or {}).items():
        if obj.startswith(prefix):
            return part
    if any(obj == o or obj.startswith(o + ".") for o in P["bonnet"].get("objects", [])):
        return "bonnet"
    m = P["mirror"]
    if one_side and ax1 > m["abs_x_min"] and _within(c[1], m["centre_y"]) and _within(c[2], m["centre_z"]):
        return "mirror_" + side
    d = P["door"]
    if (one_side and not any(s in obj for s in d.get("not_objects", []))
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


def classify(scan, d):
    """Per scanned piece: (part, role) or None when the build leaves it out. Returns (labels, summary)."""
    fr = frame(d)
    mats = d.get("materials", [])
    P = d["parts"]
    objs = {o["name"]: o for o in scan["objects"]}
    wheel_kids = set()
    want = set(get(d, "wheels.empties", []))
    for o in scan["objects"]:  # descendants of the wheel empties
        p = o["parent"]
        while p:
            if p in want:
                wheel_kids.add(o["name"])
                break
            p = objs.get(p, {}).get("parent", "")
    drop = set(get(d, "import.drop_objects", []))
    labels, counts, unmatched = [], {}, {}
    for pc in scan["pieces"]:
        if pc["obj"] in drop or pc["obj"] in wheel_kids:
            labels.append(None)
            continue
        key = pc["obj"] + "|" + pc["mat"]
        role = role_of(key, mats)
        if role == "drop":
            labels.append(None)
            continue
        if not any(pat and pat in key for pat, _ in mats):
            unmatched[pc["mat"] or pc["obj"]] = unmatched.get(pc["mat"] or pc["obj"], 0) + pc["tris"]
        lo, hi = box_model(pc["lo"], pc["hi"], fr)
        part = "badge" if role == "badge" else part_of(lo, hi, role, pc["obj"], P)
        labels.append((part, role))
        counts[part] = counts.get(part, 0) + 1
    return labels, {"parts": counts, "unmatched": unmatched, "wheels_found": [w for w in want if w in objs]}
