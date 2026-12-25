#!/usr/bin/env python3
"""Car recipes: how to make a car from a model anyone can download, without the map editor.

A recipe (recipes/<id>.json, format in docs/recipes.md) holds the model's download page, the SHA-256 of
the exact file, the Prepare model settings, the donor, the build options, the finished model map and
notes ("tested in game"). A GTA V add-on recipe ("kind": "addon": a dlc.rpf, or a .zip/.rar/.7z holding
one) needs no map: the download, the car inside it, the donor, the build options and the triangle count
of each group the build cut, so a user can see they got the same car. It never holds a built archive (Rockstar's data) or the model file (its
author's licence): each user downloads the model from its page.

  python tools/import/recipes.py list
  python tools/import/recipes.py check <recipe> <model file>
  python tools/import/recipes.py cook <recipe> <model file> [--name car] [--install] [--start-only]
      hash check, then a car, its map, Prepare model, Build (and Install), in one go. --start-only
      stops after Prepare (the developer pathway: open Map parts with the recipe's map as the start);
      it also works when the file is not the recipe's
  python tools/import/recipes.py add <recipe.json | https://... link> [--id name] [--force]
      add a recipe someone shared (a file, or a link to one: GitHub file pages work): checked, then saved
      as recipes/<id>.json, where the web UI's Car recipes page lists it
  python tools/import/recipes.py share <car> [--tested "2026-12-19 15:56, seen driving"] [--notes ...]
      write recipes/<car>.json from a car that works
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RECIPES = ROOT / "recipes"
sys.path.insert(0, str(HERE))
import model_map  # noqa: E402
import project  # noqa: E402

FORMAT = 1
NEEDS_CHECK = 3  # cook's exit code when it stops before the build for a person to check the map
ID_RE = r"[A-Za-z0-9][\w-]{0,40}"


def sha256(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                return h.hexdigest()
            h.update(b)


def path_of(rid):
    return RECIPES / f"{rid}.json" if re.fullmatch(ID_RE, rid or "") else None


def load(rid):
    f = path_of(rid)
    if not f or not f.is_file():
        return None
    r = json.loads(f.read_text(encoding="utf-8"))
    r["id"] = rid
    return r


def list_all():
    out = []
    for f in sorted(RECIPES.glob("*.json")) if RECIPES.exists() else []:
        try:
            r = load(f.stem)
        except ValueError:
            continue
        if r and r.get("recipe") == FORMAT:
            out.append(r)
    # tested in game first, then by title
    return sorted(out, key=lambda r: (not r.get("tested", {}).get("in_game"), r.get("title", r["id"]).lower()))


def summary(r):
    """What the web UI lists: everything but the map."""
    return {k: v for k, v in r.items() if k != "map"}


def model_file(r):
    """The model a bundled recipe comes with (examples/...), else None."""
    b = r.get("model", {}).get("bundled")
    return ROOT / b if b else None


def check(r, path):
    """{match, sha256, expected, bytes, name}: is this the file the recipe was made from?"""
    p = Path(path)
    got = sha256(p)
    want = r.get("model", {}).get("sha256", "").lower()
    return {"match": got == want, "sha256": got, "expected": want, "bytes": p.stat().st_size, "name": p.name}


def find_download(r):
    """A file in the user's Downloads (or the bundled one) that is the recipe's model: path or ""."""
    b = model_file(r)
    if b and b.is_file():
        return str(b)
    m = r.get("model", {})
    folder = Path.home() / "Downloads"
    if not folder.is_dir():
        return ""
    for f in folder.iterdir():
        try:
            if f.is_file() and f.stat().st_size == m.get("bytes") and sha256(f) == m.get("sha256"):
                return str(f)
        except OSError:
            continue
    return ""


def free_name(base):
    """A car name not taken by another car folder or map file: base, base-2, base-3, ..."""
    for i in range(1, 100):
        n = base if i == 1 else f"{base}-{i}"
        if not (project.CUSTOM / n).exists() and not model_map.map_path(n).exists():
            return n
    raise SystemExit("error: no free car name")


def gltf_credits(path):
    """title, author, url, licence from a Sketchfab-style glTF's asset.extras ({} if none)."""
    try:
        import model_report
        ex = model_report._gltf_json(path).get("asset", {}).get("extras", {}) or {}
    except Exception:
        return {}
    out = {}
    for k in ("title", "author", "license"):
        if ex.get(k):
            out[k] = str(ex[k])
    if ex.get("source"):
        out["page"] = str(ex["source"])
    return out


# ---- cook: the beginner pathway --------------------------------------------------------------
def run(cmd):
    print("$ " + " ".join(Path(c).name if i < 2 else c for i, c in enumerate(cmd)), flush=True)
    with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace", bufsize=1) as p:
        for line in p.stdout:
            print(line.rstrip("\n"), flush=True)
        return p.wait()


def group_counts(name):
    """Triangles per group of a built car (game/custom/<car>/groups/*.npz): what a recipe expects."""
    import numpy as np
    d = project.folder(name) / "groups"
    return {f.stem: int(len(np.load(f)["idx"])) for f in sorted(d.glob("*.npz"))} if d.is_dir() else {}


def cook_addon(r, path, install=False):
    """A GTA V add-on recipe: hash check, build the recipe's car on its donor, compare the groups."""
    m, b = r.get("model", {}), r.get("build", {})
    name, donor = m.get("car"), r.get("donor") or "coquette_hatch"
    if not name or not re.fullmatch(project.NAME_RE, name):
        raise SystemExit("error: the recipe does not name the car inside the add-on (model.car)")
    old = project.load(name)
    if old and old.get("recipe") not in (None, "", r["id"]) and old.get("source") != str(path):
        raise SystemExit(f"error: there is already a car {name} not made from this recipe")
    args = [sys.executable, "-u", str(HERE / "import_car.py"), "build", str(path), "--name", name, "--donor", donor]
    args += [f for f, on in (("--breakable-glass", b.get("breakable_glass")), ("--keep-seats", b.get("keep_seats")),
                             ("--no-mid", b.get("no_mid"))) if on]
    if run(args):
        raise SystemExit("error: the build failed (see above)")
    project.save({"name": name, "kind": "addon", "source": str(path), "map": "", "donor": donor, "recipe": r["id"]})
    (project.folder(name) / "credits.json").write_text(json.dumps(
        {"title": m.get("title", ""), "author": m.get("author", ""), "url": m.get("page", ""),
         "notes": f"Licence: {m.get('license', 'see the page')}. Made from the recipe {r['id']}."}, indent=2) + "\n",
        encoding="utf-8")
    want, got = r.get("expect", {}).get("groups", {}), group_counts(name)
    diff = {k: (want.get(k), got.get(k)) for k in sorted(set(want) | set(got)) if want.get(k) != got.get(k)}
    if want and not diff:
        print(f"ok    every group has the triangles the recipe's car had ({sum(got.values()):,}): the same car", flush=True)
    elif want:
        print("warn  the groups differ from the recipe's car (another tool or Blender version?): "
              + ", ".join(f"{k} {a} -> {c}" for k, (a, c) in diff.items()), flush=True)
    if install:
        if run([sys.executable, "-u", str(HERE / "import_car.py"), "install", name, "--donor", donor]):
            raise SystemExit("error: the install failed (see above)")
        print(f"done: {name} is on the console as the {donor}; restart the game, then Play", flush=True)
    else:
        print(f"done: {name} is built; Install puts it on the console", flush=True)
    return name


def cook(r, path, name=None, install=False, start_only=False):
    path = Path(path).resolve()
    if not path.is_file():
        raise SystemExit(f"error: there is no file {path}")
    print(f"== Recipe {r['id']}: {r.get('title', '')}", flush=True)
    c = check(r, path)
    if r.get("kind") == "addon":
        if not c["match"]:
            raise SystemExit(f"error: {path.name} is not the file this recipe was made from (SHA-256 "
                             f"{c['sha256'][:16]}..., the recipe has {c['expected'][:16]}...). Download it from "
                             f"{r['model'].get('page') or 'the recipe page'}.")
        print(f"ok    {path.name} is the recipe's file (SHA-256 {c['sha256'][:16]}...)", flush=True)
        return cook_addon(r, path, install)
    if c["match"]:
        print(f"ok    {path.name} is the recipe's file (SHA-256 {c['sha256'][:16]}...)", flush=True)
    elif start_only:
        print(f"warn  {path.name} is not the recipe's file (SHA-256 {c['sha256'][:16]}..., the recipe has "
              f"{c['expected'][:16]}...): its map is only a start, check every box in Map parts", flush=True)
    else:
        raise SystemExit(f"error: {path.name} is not the file this recipe was made from (SHA-256 {c['sha256'][:16]}..., "
                         f"the recipe has {c['expected'][:16]}...). Another version of the model needs its own map: "
                         "use \"Open in Map parts\" to start from this recipe's map.")
    name = name or free_name(r["id"])
    if not re.fullmatch(project.NAME_RE, name):
        raise SystemExit("error: a car name is letters, digits, - and _ (up to 40)")
    mp = model_map.map_path(name)
    if not mp:
        raise SystemExit("error: a car name for a map is letters, digits, - and _")
    old = project.load(name)
    if old and old.get("recipe") != r["id"]:
        raise SystemExit(f"error: there is already a car {name} not made from this recipe: pick another name")
    mp.write_text(json.dumps(r["map"], indent=2) + "\n", encoding="utf-8")
    print(f"map   tools/import/models/{mp.name}", flush=True)
    p = project.save({"name": name, "kind": "model", "source": str(path), "map": name,
                      "donor": r.get("donor") or "coquette_hatch", "recipe": r["id"]})
    m = r.get("model", {})
    (project.folder(name) / "credits.json").write_text(json.dumps(
        {"title": m.get("title", ""), "author": m.get("author", ""), "url": m.get("page", ""),
         "notes": f"Licence: {m.get('license', 'see the page')}. Made from the recipe {r['id']}."}, indent=2) + "\n",
        encoding="utf-8")
    print(f"car   game/custom/{name} (donor {p['donor']})", flush=True)
    prep = r.get("prepare")
    if prep:
        args = [sys.executable, "-u", str(HERE / "prepare_model.py"), name, f"--front={prep.get('front') or 'auto'}"]
        if prep.get("length"):
            args += ["--length", str(prep["length"])]
        if run(args):
            raise SystemExit("error: Prepare model failed (see above)")
        p = project.load(name)
        want = r.get("expect", {})
        f = project.scan_file(name, p["source"])
        if want.get("pieces") and f.exists():
            got = len(json.loads(f.read_text(encoding="utf-8"))["pieces"])
            if got != want["pieces"] and not start_only:
                # same file, another result: another Blender or tool version. The map's boxes may still fit,
                # but a person should look before a car goes on the console.
                print(f"stop  the prepared model has {got:,} pieces, the recipe's had {want['pieces']:,} (another Blender "
                      "or tool version?). Check the parts in Map parts, then Build.", flush=True)
                sys.exit(NEEDS_CHECK)
            else:
                print(f"ok    {got:,} pieces, as when the recipe was made", flush=True)
    if start_only:
        print("done: open step 3 (Map parts); the recipe's map is loaded as the start", flush=True)
        return name
    b = r.get("build", {})
    args = [sys.executable, "-u", str(HERE / "import_car.py"), "build", p["source"], "--map", str(mp), "--name", name,
            "--donor", p["donor"]]
    args += [f for f, on in (("--breakable-glass", b.get("breakable_glass")), ("--keep-seats", b.get("keep_seats"))) if on]
    if run(args):
        raise SystemExit("error: the build failed (see above)")
    if install:
        if run([sys.executable, "-u", str(HERE / "import_car.py"), "install", name, "--donor", p["donor"]]):
            raise SystemExit("error: the install failed (see above)")
        print(f"done: {name} is on the console as the {p['donor']}; restart the game, then Play", flush=True)
    else:
        print(f"done: {name} is built; Install puts it on the console", flush=True)
    return name


# ---- share: the developer pathway ------------------------------------------------------------
def share(name, tested="", notes="", rid=None, title=None, page=None):
    """Write recipes/<rid>.json from a car that works. Returns the path."""
    p = project.load(name)
    if p and p.get("kind") == "addon":
        return share_addon(p, tested, notes, rid, title, page)
    if not p or p.get("kind") != "model":
        raise SystemExit(f"error: {name} is not a car made from a model")
    orig = Path(p.get("original") or p["source"])
    if not orig.is_file():
        raise SystemExit(f"error: the downloaded model {orig} is gone")
    mp = model_map.map_path(p.get("map") or name)
    if not mp or not mp.exists():
        raise SystemExit(f"error: {name} has no saved map")
    cred = {}
    cf = project.folder(name) / "credits.json"
    if cf.exists():
        try:
            cred = json.loads(cf.read_text(encoding="utf-8"))
        except ValueError:
            cred = {}
    g = gltf_credits(orig)
    model = {"page": page or cred.get("url") or g.get("page", ""), "title": cred.get("title") or g.get("title", ""),
             "author": cred.get("author") or g.get("author", ""), "license": g.get("license", ""),
             "file": orig.name, "bytes": orig.stat().st_size, "sha256": sha256(orig)}
    try:  # a model that comes with this repo (the sample coupe): tracked by git
        rel = orig.resolve().relative_to(ROOT).as_posix()
        if subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=ROOT, capture_output=True).returncode == 0:
            model["bundled"] = rel
            model["author"] = model["author"] or "this repo (made from code)"
            model["license"] = model["license"] or "the repo's licence"
    except ValueError:
        pass
    r = {"recipe": FORMAT, "title": title or model["title"] or name, "model": model}
    if p.get("original"):  # made with Prepare model: its settings, and what its scan found
        r["prepare"] = p.get("prepare") or {"front": "auto", "length": None}
        f = project.scan_file(name, p["source"])
        if f.exists():
            s = json.loads(f.read_text(encoding="utf-8"))
            r["expect"] = {"pieces": len(s["pieces"]), "triangles": s["triangles"]}
    else:
        r["prepare"] = None
    r["donor"] = p.get("donor") or "coquette_hatch"
    r["build"] = {"breakable_glass": False, "keep_seats": False}
    r["tested"] = {"in_game": bool(tested), "when": tested, "notes": notes}
    r["made"] = {"date": time.strftime("%Y-%m-%d"), "from_car": name, "tool": _commit()}
    r["map"] = json.loads(mp.read_text(encoding="utf-8"))
    rid = rid or name
    out = path_of(rid)
    if not out:
        raise SystemExit("error: a recipe name is letters, digits, - and _")
    RECIPES.mkdir(exist_ok=True)
    out.write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    return out


def share_addon(p, tested="", notes="", rid=None, title=None, page=None):
    """recipes/<rid>.json for a car built from a GTA V add-on: no map, the groups' triangle counts."""
    name = p["name"]
    src = Path(p.get("source", ""))
    if not src.is_file():
        raise SystemExit(f"error: the downloaded add-on {src} is gone")
    cred = {}
    cf = project.folder(name) / "credits.json"
    if cf.exists():
        try:
            cred = json.loads(cf.read_text(encoding="utf-8"))
        except ValueError:
            cred = {}
    counts = group_counts(name)
    if not counts:
        raise SystemExit(f"error: {name} has not been built (no groups)")
    model = {"page": page or cred.get("url", ""), "title": cred.get("title", ""), "author": cred.get("author", ""),
             "license": cred.get("license", ""), "file": src.name, "bytes": src.stat().st_size,
             "sha256": sha256(src), "car": name}
    r = {"recipe": FORMAT, "kind": "addon", "title": title or model["title"] or name, "model": model,
         "prepare": None, "donor": p.get("donor") or "coquette_hatch",
         "build": {"breakable_glass": False, "keep_seats": False, "no_mid": False},
         "expect": {"groups": counts},
         "tested": {"in_game": bool(tested), "when": tested, "notes": notes},
         "made": {"date": time.strftime("%Y-%m-%d"), "from_car": name, "tool": _commit()}}
    out = path_of(rid or name)
    if not out:
        raise SystemExit("error: a recipe name is letters, digits, - and _")
    RECIPES.mkdir(exist_ok=True)
    out.write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    return out


# ---- add: a recipe someone shared --------------------------------------------------------------
MAX_RECIPE = 4 << 20  # a recipe with a big model map is a few hundred KB


def fetch_text(src):
    """The recipe's text from a path or an https link (a GitHub file page is read as its raw file)."""
    src = str(src).strip().strip('"')
    if re.match(r"https?://", src, re.I):
        if not src.lower().startswith("https://"):
            raise SystemExit("error: use an https:// link")
        m = re.match(r"https://github\.com/([^/]+)/([^/]+)/blob/(.+)", src)
        if m:
            src = f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}"
        import urllib.request
        req = urllib.request.Request(src, headers={"User-Agent": "VI-VehicleMods recipes"})
        try:
            with urllib.request.urlopen(req, timeout=30) as f:
                data = f.read(MAX_RECIPE + 1)
        except Exception as e:
            raise SystemExit(f"error: could not download the recipe ({e})")
        name = src.rstrip("/").rsplit("/", 1)[-1].split("?")[0]
    else:
        f = Path(src)
        if not f.is_file():
            raise SystemExit(f"error: there is no file {f}")
        data, name = f.read_bytes()[:MAX_RECIPE + 1], f.name
    if len(data) > MAX_RECIPE:
        raise SystemExit("error: that is too big for a recipe")
    return data.decode("utf-8-sig", "replace"), name


def validate(r):
    """Problems that stop a recipe from being used (empty list: fine)."""
    bad = []
    if not isinstance(r, dict) or r.get("recipe") != FORMAT:
        return [f"not a car recipe (needs \"recipe\": {FORMAT})"]
    m = r.get("model")
    if not isinstance(m, dict):
        return ["no \"model\" section"]
    if not re.fullmatch(r"[0-9a-f]{64}", str(m.get("sha256", "")).lower()):
        bad.append("model.sha256 is not a SHA-256")
    if not isinstance(m.get("bytes"), int) or m["bytes"] <= 0:
        bad.append("model.bytes is missing")
    if not m.get("file"):
        bad.append("model.file is missing")
    donor = r.get("donor") or "coquette_hatch"
    if not re.fullmatch(r"[\w-]+", donor) or not (HERE / "profiles" / f"{donor}.json").exists():
        bad.append(f"donor {donor} is not one this tool knows (tools/import/profiles/)")
    kind = r.get("kind", "model")
    if kind == "addon":
        if not re.fullmatch(project.NAME_RE, str(m.get("car", ""))):
            bad.append("model.car (the car's name inside the add-on) is missing")
    elif kind == "model":
        if not isinstance(r.get("map"), dict):
            bad.append("no model map (\"map\")")
    else:
        bad.append(f"unknown kind {kind}")
    if m.get("page") and not str(m["page"]).lower().startswith("https://"):
        bad.append("model.page is not an https:// link")
    return bad


def add(src, rid=None, force=False):
    """Check a shared recipe and save it as recipes/<id>.json. Returns (path, recipe)."""
    text, name = fetch_text(src)
    try:
        r = json.loads(text)
    except ValueError as e:
        raise SystemExit(f"error: {name} is not JSON ({e})")
    bad = validate(r)
    if bad:
        raise SystemExit("error: " + "; ".join(bad))
    r.pop("id", None)
    r["model"].pop("bundled", None)  # only for models that come with this repo
    r["model"]["sha256"] = r["model"]["sha256"].lower()
    base = Path(name).stem if name.lower().endswith(".json") else ""
    rid = rid or base or re.sub(r"[^\w-]+", "-", r.get("title", "recipe").lower()).strip("-")[:40] or "recipe"
    out = path_of(rid)
    if not out:
        raise SystemExit("error: a recipe name is letters, digits, - and _ (use --id)")
    if out.exists() and not force:
        old = json.loads(out.read_text(encoding="utf-8"))
        if old.get("model", {}).get("sha256") != r["model"]["sha256"]:
            raise SystemExit(f"error: there is already a recipe {rid} for another download: pick another name (--id)")
    RECIPES.mkdir(exist_ok=True)
    out.write_text(json.dumps(r, indent=1) + "\n", encoding="utf-8")
    return out, r


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip()
    except Exception:
        return ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "check", "cook", "share", "add"])
    ap.add_argument("what", nargs="?", help="recipe (check, cook), car (share), or a recipe file or link (add)")
    ap.add_argument("file", nargs="?", help="the downloaded model (check, cook)")
    ap.add_argument("--name", help="cook: the car's name (default: the recipe's, or a free one)")
    ap.add_argument("--install", action="store_true", help="cook: install on the console after the build")
    ap.add_argument("--start-only", action="store_true", help="cook: stop after Prepare, to open Map parts")
    ap.add_argument("--tested", default="", help="share: when and how it was seen working in game")
    ap.add_argument("--notes", default="")
    ap.add_argument("--id", help="share: the recipe's name (default: the car's)")
    ap.add_argument("--title")
    ap.add_argument("--page", help="share: the model's download page (default: from credits or the glTF)")
    ap.add_argument("--force", action="store_true", help="add: replace a recipe of the same name")
    a = ap.parse_args()
    if a.cmd == "list":
        for r in list_all():
            t = r.get("tested", {})
            print(f"{r['id']:20s} {'tested' if t.get('in_game') else '      '} {r.get('title', '')}  ({r['model'].get('page', '')})")
        return
    if a.cmd == "add":
        out, r = add(a.what, a.id, a.force)
        m = r["model"]
        print(f"added {out.relative_to(ROOT).as_posix()}: {r.get('title', '')}\n"
              f"  download {m.get('file')} ({m.get('bytes', 0) / 1048576:.1f} MB) from {m.get('page') or 'its page'}\n"
              f"  then: python tools/import/recipes.py cook {out.stem} <the download>")
        return
    if a.cmd == "share":
        print(f"wrote {share(a.what, a.tested, a.notes, a.id, a.title, a.page)}")
        return
    r = load(a.what)
    if not r:
        sys.exit(f"error: no recipe {a.what} in recipes/")
    if a.cmd == "check":
        c = check(r, a.file)
        print(json.dumps(c, indent=1))
        sys.exit(0 if c["match"] else 1)
    cook(r, a.file, a.name, a.install, a.start_only)


if __name__ == "__main__":
    main()
