"""Car projects and "Validate project".

A project is a folder game/custom/<name>/ holding project.json:
  {"name", "kind": "model" | "addon", "source": the .glb/.gltf/.blend or the add-on download,
   "map": model map id (kind model), "donor": profile id}
Folders made before project.json existed are read from source.txt and donor.txt.

  python tools/import/project.py validate <name>     the checks a build runs first (exit 1 on errors)
  python tools/import/project.py list
"""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CUSTOM = ROOT / "game" / "custom"
PROFILES = HERE / "profiles"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools"))
import model_map  # noqa: E402

MODEL_EXT = (".glb", ".gltf", ".blend")
ADDON_EXT = (".zip", ".rar", ".7z", ".rpf", ".yft")
NAME_RE = r"[A-Za-z0-9][\w.-]{0,40}"


def folder(name):
    if not re.fullmatch(NAME_RE, name or ""):
        return None
    d = (CUSTOM / name).resolve()
    return d if d.parent == CUSTOM.resolve() else None


def load(name):
    d = folder(name)
    if not d or not d.is_dir():
        return None
    f = d / "project.json"
    if f.exists():
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
            p["name"] = name
            return p
        except ValueError:
            pass
    src = (d / "source.txt").read_text().strip().splitlines() if (d / "source.txt").exists() else []
    donor = (d / "donor.txt").read_text().strip() if (d / "donor.txt").exists() else ""
    p = {"name": name, "kind": "addon", "source": src[0] if src else "", "map": "", "donor": donor}
    if src and Path(src[0]).suffix.lower() in MODEL_EXT:
        p["kind"] = "model"
        p["map"] = Path(src[1]).stem if len(src) > 1 else ""
    return p


def save(p):
    d = folder(p["name"])
    if not d:
        raise ValueError("a car name is letters, digits, - _ and . (up to 40)")
    d.mkdir(parents=True, exist_ok=True)
    keep = {k: p.get(k, "") for k in ("name", "kind", "source", "map", "donor")}
    # the download a prepared model was made from, the Prepare model settings, the recipe it came from
    for k in ("original", "prepare", "recipe"):
        if p.get(k):
            keep[k] = p[k]
    keep["updated"] = time.strftime("%Y-%m-%d %H:%M")
    (d / "project.json").write_text(json.dumps(keep, indent=2) + "\n", encoding="utf-8")
    return keep


def list_all():
    out = []
    if not CUSTOM.exists():
        return out
    for d in sorted(CUSTOM.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if d.is_dir() and not d.name.startswith(".") and re.fullmatch(NAME_RE, d.name):
            p = load(d.name)
            if p and (p["source"] or (d / f"{d.name}_hi.glb").exists()):
                out.append(p)
    return out


def cache_dir(name):
    d = folder(name) / ".cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def scan_file(name, source):
    """Where the map editor's scan of a model is cached: keyed by the model's path, size and date."""
    s = Path(source)
    tag = hashlib.sha1(f"{s.resolve()}|{s.stat().st_size}|{int(s.stat().st_mtime)}".encode()).hexdigest()[:10]
    return cache_dir(name) / f"map_scan_{tag}.json"


# ---- validate ---------------------------------------------------------------------------------
def issue(level, msg, fix=""):
    return {"level": level, "message": msg, "fix": fix}


def validate(p, deep=True):
    """[{level: error|warn|ok, message, fix}] for a project dict. Errors stop a build."""
    import doctor
    out = []
    name = p.get("name", "")
    if not re.fullmatch(NAME_RE, name):
        out.append(issue("error", f"\"{name}\" is not a usable car name.", "Use letters, digits, - and _ (up to 40), starting with a letter or digit."))
    kind = p.get("kind")
    src = Path(p.get("source") or "")
    if not p.get("source"):
        out.append(issue("error", "No model or add-on is picked.", "Step 2 (Import): pick a .glb model or a GTA V add-on download."))
    elif not src.exists():
        out.append(issue("error", f"The source file is gone: {src}", "Pick the model again in step 2 (Import), or put the file back."))
    elif kind == "model" and src.suffix.lower() not in MODEL_EXT:
        out.append(issue("error", f"{src.name} is not a .glb, .gltf or .blend model.", "Pick a model file, or import it as a GTA V add-on."))
    elif kind == "addon" and src.suffix.lower() not in ADDON_EXT and not src.is_dir():
        out.append(issue("error", f"{src.name} is not an add-on download (.zip, .rar, .7z) or dlc.rpf.", ""))
    else:
        out.append(issue("ok", f"Source: {src.name} ({src.stat().st_size / 1048576:.1f} MB)" if src.is_file() else f"Source: {src}"))

    donor = p.get("donor") or ""
    prof = None
    pf = PROFILES / f"{donor}.json"
    if not donor or not pf.exists():
        out.append(issue("error", f"No donor car profile \"{donor}\".", "Pick the car to replace in step 2 (Import)."))
    else:
        prof = json.loads(pf.read_text())
        dname = prof.get("name", donor)
        if kind == "model" and not (prof.get("model_budgets") and prof.get("model_transplant")):
            out.append(issue("error", f"The {dname} profile has no rules for detailed models (model_budgets, model_transplant).",
                             "Pick the Coquette, the Akane or the '72 Tulip as the donor in step 2 (command line: --donor coquette_hatch, akane or tulip)."))
        else:
            out.append(issue("ok", f"Donor: {dname}"))
        if prof.get("research"):
            out.append(issue("warn", f"The {dname} profile is marked as research: it may not work as well as the Coquette.", ""))
        arc = ROOT / "game" / "donor" / Path(prof["archive"]["name"]).stem / prof["archive"]["name"]
        if not arc.exists():
            out.append(issue("error", f"The {dname}'s archive is not downloaded yet ({prof['archive']['size'] / 1048576:.0f} MB).",
                             "Step 1 (Setup): press Fetch with the game at its loading screen."))
        elif arc.stat().st_size != prof["archive"]["size"]:
            out.append(issue("error", f"The {dname}'s archive is incomplete ({arc.stat().st_size:,} of {prof['archive']['size']:,} bytes).",
                             "Step 1 (Setup): press Fetch again (it resumes), with the game at its loading screen."))
        else:
            out.append(issue("ok", f"{dname} archive downloaded"))
        if kind == "model" and donor == "coquette_hatch" and p.get("map") and "i8" not in p["map"]:
            out.append(issue("warn", "The Coquette profile colours the interior with boxes made for the BMW i8 (models/bmw_i8_vecarz_*.json): "
                             "seats and trim may get the wrong shade.", "Fine for a first build; see docs/TROUBLESHOOTING.md, \"Interior colours\"."))

    for c in doctor.checks(fast=True):
        if c["level"] == "required" and not c["ok"]:
            out.append(issue("error", f"{c['label']}: {c['detail']}.", c["fix"]))

    if kind == "model" and src.is_file() and src.suffix.lower() in (".glb", ".gltf"):
        import model_report
        for lv, m, f in model_report.report(src)["issues"]:
            if lv != "ok":
                out.append(issue("warn", "Model: " + m, f.replace("Prepare model", "Prepare model (step 3)")))

    if kind == "model":
        mp = Path(p["map_file"]) if p.get("map_file") else model_map.map_path(p.get("map", ""))
        if p.get("map_file") and not mp.exists():
            out.append(issue("error", f"The model map {mp} does not exist.", "Check the --map path, or make the map in step 3 (Map parts)."))
        elif not mp or not mp.exists():
            out.append(issue("error", "This model has no model map yet.", "Step 3 (Map parts): make one from the starter map and save it."))
        else:
            try:
                d = json.loads(mp.read_text(encoding="utf-8"))
            except ValueError as e:
                d = None
                out.append(issue("error", f"models/{mp.name} is not valid JSON: {e}.", "Open it in step 3 and save it again."))
            if d is not None:
                probs = model_map.check_map(d)
                out += [issue(lv, m, f) for lv, m, f in probs]
                if not any(lv == "error" for lv, _, _ in probs):
                    out.append(issue("ok", f"Model map models/{mp.name} is complete"))
                    if deep and src.is_file():
                        out += _scan_checks(p, src, d)
    return out


FACE_TURN = 0.7  # the share facing in past which the build turns a group (model_car_groups.face_out)


def facing_in(scan, d, labels):
    """{role: share of its area that faces into the car} for paint, glass and lamps, from the scan's
    preview triangles. Downloaded models are often marked double-sided, so faces pointing inward never
    showed to their authors; the game draws one side, and an inside-out body shows black."""
    import array
    import base64
    import math
    buf = array.array("f")
    buf.frombytes(base64.b64decode(scan.get("preview", "")))
    if sys.byteorder != "little":
        buf.byteswap()
    fr = model_map.frame(d)
    kept = [(pc, lb) for pc, lb in zip(scan["pieces"], labels) if lb]
    if not kept:
        return {}
    boxes = [model_map.box_model(pc["lo"], pc["hi"], fr) for pc, _ in kept]
    lo = [min(b[0][i] for b in boxes) for i in range(3)]
    hi = [max(b[1][i] for b in boxes) for i in range(3)]
    half_w = max(0.3, (hi[0] - lo[0]) / 2)
    zc = (lo[2] + hi[2]) / 2
    area_in, area = {}, {}
    for pc, (_, role) in kept:
        if role not in ("paint", "glass", "lamp", "lens"):
            continue
        key = "lamp" if role == "lens" else role
        for t in range(pc.get("first", 0), pc.get("first", 0) + pc.get("count", 0)):
            v = buf[t * 9:t * 9 + 9]
            a = model_map.to_model(v[0:3], fr)
            b = model_map.to_model(v[3:6], fr)
            c = model_map.to_model(v[6:9], fr)
            u = [b[i] - a[i] for i in range(3)]
            w = [c[i] - a[i] for i in range(3)]
            n = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
            m = (a[0] + b[0] + c[0]) / 3, (a[1] + b[1] + c[1]) / 3, (a[2] + b[2] + c[2]) / 3
            out = (m[0], m[1] - min(max(m[1], lo[1] + half_w), hi[1] - half_w), m[2] - zc)
            ar = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
            area[key] = area.get(key, 0) + ar
            if n[0] * out[0] + n[1] * out[1] + n[2] * out[2] < 0:
                area_in[key] = area_in.get(key, 0) + ar
    return {k: area_in.get(k, 0) / area[k] for k in area if area[k] > 0}


def _scan_checks(p, src, d):
    """Checks that need the model's pieces: run when the editor has scanned the model."""
    f = scan_file(p["name"], src)
    if not f.exists():
        return [issue("warn", "The model has not been scanned, so the map was not checked against it.",
                      "Step 3 (Map parts): press Scan model to see which pieces become which part.")]
    scan = json.loads(f.read_text())
    out = []
    labels, sm = model_map.classify(scan, d)
    missing = [w for w in model_map.get(d, "wheels.empties", []) if w not in sm["wheels_found"]]
    if missing:
        out.append(issue("error", "The model has no object named " + ", ".join(f"\"{w}\"" for w in missing) + ".",
                         "Step 3: pick the four wheel empties from the list the scan found."))
    parts = sm["parts"]
    for side, word in (("d", "driver's"), ("p", "passenger's")):
        if not parts.get("door_" + side):
            out.append(issue("warn", f"No piece falls in the {word} door box: that door will not open.",
                             "Step 3: widen the door box until the door turns blue in the preview."))
    if not parts.get("bonnet"):
        out.append(issue("warn", "No bonnet piece: the bonnet will not open (fine when the model's bonnet is not a separate piece).", ""))
    if not parts.get("boot"):
        out.append(issue("warn", "No boot piece: the boot will not open (fine when the model's boot is not a separate piece).", ""))
    if sm["unmatched"]:
        top = sorted(sm["unmatched"].items(), key=lambda x: -x[1])[:5]
        out.append(issue("warn", "Materials without a role of their own (they become dark trim): "
                         + ", ".join(f"{k} ({v:,} triangles)" for k, v in top) + ".",
                         "Step 3: give them a role in the Materials table."))
    kept = [lb for lb in labels if lb]
    if not any(r == "paint" for _, r in kept):
        out.append(issue("error", "No piece of the model is paint.", "Step 3: set the body's material to paint."))
    if not out:
        out.append(issue("ok", "Scan: doors, wheels and materials all found"))
    # faces turned inside out: the build turns such a group outward, past FACE_TURN
    word = {"paint": "paint", "glass": "glass", "lamp": "lamp"}
    inside = {k: v for k, v in facing_in(scan, d, labels).items() if v > FACE_TURN}
    if inside:
        out.append(issue("ok", "Faces pointing into the car (the model was exported inside out): "
                         + ", ".join(f"{word[k]} {v:.0%}" for k, v in inside.items())
                         + ". The build turns them outward; without that the body shows black in game.", ""))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["validate", "list"])
    ap.add_argument("name", nargs="?")
    a = ap.parse_args()
    if a.cmd == "list":
        for p in list_all():
            print(f"{p['name']:<14} {p['kind']:<6} {p['donor']:<16} {p.get('map') or '-':<20} {p['source']}")
        return 0
    p = load(a.name or "")
    if not p:
        sys.exit(f"no project {a.name} in game/custom")
    res = validate(p)
    mark = {"ok": "  ok ", "warn": "warn ", "error": "ERROR"}
    for r in res:
        print(f"{mark[r['level']]} {r['message']}")
        if r["fix"] and r["level"] != "ok":
            print(f"       -> {r['fix']}")
    bad = sum(r["level"] == "error" for r in res)
    print(f"\n{bad} error(s), {sum(r['level'] == 'warn' for r in res)} warning(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
