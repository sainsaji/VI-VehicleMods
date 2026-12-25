#!/usr/bin/env python3
"""Import a GTA V add-on car into GTA VI on PS5, in place of a donor car's body.

  python tools/import/import_car.py setup   [--donor coquette_hatch]
      Once per console: upload bin/libSceAmpr.sprx as ShadowMount+'s fakelib and build ampr_emu's
      file index (game running, see docs/importing-cars.md).
  python tools/import/import_car.py fetch   [--donor coquette_hatch]
      Download the donor car's archive from the console (game running, see docs/importing-cars.md).
  python tools/import/import_car.py build   <dlc.rpf | folder | car_hi.yft> [--name NAME] [--donor coquette_hatch]
                                            [--breakable-glass] [--keep-seats] [--no-mid]
      Make the patched archive: game/custom/<name>/out/<archive>. The car goes into the donor's hi
      model (to 15 m) and its mid model (15 to 30 m); the low model past 30 m stays the donor's.
  python tools/import/import_car.py install <name> [--donor coquette_hatch]
      Upload the patched archive as a ShadowMount+ backport and make sure ampr_emu's index lists it.
  python tools/import/import_car.py restore [--donor coquette_hatch]
      Remove the backport again, so the game uses its own car.
  python tools/import/import_car.py validate <add-on or model> [--map ...] [--name NAME] [--donor ...]
      The checks every build runs first ("Validate project"), without building.

Run from anywhere; paths are taken relative to the repo. Needs bin/openrage-cli (see
tools/build-openrage.sh), game/eboot.self.bin, Blender 4.2 or newer, Python with numpy, and Docker
on Windows and macOS (openrage-cli is a Linux binary). Settings: vimod.env (copy vimod.env.example).
"""
import argparse
import ftplib
import glob
import hashlib
import json
import time
import os
import platform
import re
import shutil
import struct
import subprocess

import numpy as np
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS / "console"))
import ps5  # noqa: E402  (reads vimod.env)

EXE = ROOT / "game" / "eboot.self.bin"
# What this PC last installed, per archive: {archive: {"car": name, "donor": profile}}
INSTALLED = ROOT / "game" / "custom" / ".installed.json"
OPTIONS = {}  # build options from the command line (main)
DEFAULT_DONOR = os.environ.get("VIMOD_DONOR", "coquette_hatch")
PROFILE_NAME = DEFAULT_DONOR


def installed():
    try:
        return json.loads(INSTALLED.read_text())
    except (OSError, ValueError):
        return {}


def set_installed(archive, car, donor):
    data = installed()
    if car:
        old = data.get(archive) or {}
        prev = ({"car": old["car"], "donor": old.get("donor")} if old.get("car") and old["car"] != car
                else old.get("previous"))
        data[archive] = {"car": car, "donor": donor, **({"previous": prev} if prev else {})}
    else:
        data.pop(archive, None)
    INSTALLED.write_text(json.dumps(data, indent=2))


def donor_of(car):
    """The donor profile a car was last built for (game/custom/<car>/donor.txt)."""
    f = ROOT / "game" / "custom" / car / "donor.txt"
    return f.read_text().strip() if f.exists() else None


def out_archive(car, prof_name, prof):
    """Where a car's patched archive for one donor is: out/<donor>/<archive> (older builds: out/<archive>)."""
    base = ROOT / "game" / "custom" / car / "out"
    new = base / prof_name / prof["archive"]["name"]
    old = base / prof["archive"]["name"]
    if not new.exists() and old.exists() and donor_of(car) == prof_name:
        return old
    return new
DOCKER_IMAGE = os.environ.get("VIMOD_OPENRAGE_IMAGE", "debian:trixie")


def step(msg):
    print(f"\n== {msg}", flush=True)


def rel(p):
    """Repo-relative POSIX path (what openrage sees inside Docker)."""
    return Path(p).resolve().relative_to(ROOT).as_posix()


def load_profile(name):
    f = TOOLS / "import" / "profiles" / f"{name}.json"
    if not f.exists():
        sys.exit(f"no profile {f}")
    return json.loads(f.read_text())


def donor_paths(prof):
    base = ROOT / "game" / "donor" / Path(prof["archive"]["name"]).stem
    return base / prof["archive"]["name"], base / "export"


# ---- external programs -------------------------------------------------------------------
def openrage(*args, quiet=False, tool_env=None):
    """Run openrage-cli on repo-relative paths: natively on Linux, else in Docker. `tool_env`: extra
    environment variables for openrage itself (VIMOD_RAW=1 for raw sections)."""
    tool_env = tool_env or {}
    exe = os.environ.get("OPENRAGE")
    if not exe and platform.system() == "Linux":
        exe = str(ROOT / "bin" / "openrage-cli")
    if exe:
        cmd, cwd, env = [exe, *args], ROOT, dict(os.environ, **tool_env)
    else:
        if not (ROOT / "bin" / "openrage-cli").exists():
            sys.exit("bin/openrage-cli is missing: build it with tools/build-openrage.sh (see README)")
        extra = [x for k, v in tool_env.items() for x in ("-e", f"{k}={v}")]
        cmd = ["docker", "run", "--rm", *extra, "-v", f"{ROOT}:/work", "-w", "/work", DOCKER_IMAGE,
               "bin/openrage-cli", *args]
        cwd, env = ROOT, dict(os.environ, MSYS_NO_PATHCONV="1")
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    out = (r.stdout + r.stderr).strip().splitlines()
    shown = [line for line in out if "names_cache" not in line and not line.startswith(("writing ", "planning ", "comparing "))
             and "fits in place" not in line]
    if r.returncode or not quiet:
        print("\n".join(shown[-12:]))
    if r.returncode:
        sys.exit(f"openrage-cli {args[0]} failed ({r.returncode})")
    return out


def blender_exe():
    b = os.environ.get("BLENDER") or shutil.which("blender")
    if not b:
        # newest version by number ("Blender 10.0" after "Blender 4.2"), not by text
        found = sorted(glob.glob("C:/Program Files/Blender Foundation/Blender */blender.exe"),
                       key=lambda p: [int(x) for x in re.findall(r"\d+", Path(p).parent.name)] or [0]) + \
            sorted(glob.glob("/Applications/Blender.app/Contents/MacOS/Blender"))
        b = found[-1] if found else None
    if not b:
        sys.exit("Blender not found: put it on PATH or set BLENDER in vimod.env")
    return b


def run(cmd, env=None):
    r = subprocess.run([str(c) for c in cmd], cwd=ROOT, env=env)
    if r.returncode:
        sys.exit(f"{Path(str(cmd[0])).name} failed ({r.returncode})")


# ---- fetch -------------------------------------------------------------------------------
def fetch(prof):
    app0 = f"/mnt/sandbox/{prof['game']['title_id']}_000/app0"
    if not EXE.exists():
        step("downloading the game executable (openrage reads the archive keys from it)")
        EXE.parent.mkdir(parents=True, exist_ok=True)
        ps5.get(f"{app0}/eboot.bin", str(EXE), site_self=True)
    a = prof["archive"]
    out, _ = donor_paths(prof)
    if out.exists() and out.stat().st_size == a["size"]:
        print(f"{rel(out)} is already there")
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        src = f"{app0}/{a['container']}"
        step(f"downloading {a['name']} ({a['size']:,} bytes) from {src}")
        ps5.get_range(src, a["offset"], a["size"], out)
    step("checking it")
    h = hashlib.sha256()
    with open(out, "rb") as f:
        while b := f.read(1 << 24):
            h.update(b)
    if not a.get("sha256"):
        f = TOOLS / "import" / "profiles" / f"{PROFILE_NAME}.json"
        data = json.loads(f.read_text())
        data["archive"]["sha256"] = h.hexdigest()
        f.write_text(json.dumps(data, indent=2) + "\n")
        print(f"first download for this profile: sha256 {h.hexdigest()} saved to {f.name}")
        return
    if h.hexdigest() != a["sha256"]:
        sys.exit(f"{rel(out)}: sha256 {h.hexdigest()} is not the expected {a['sha256']} "
                 f"(other game version {prof['game']['version']}?)")
    print("sha256 matches")


def ensure_export(prof):
    arc, export = donor_paths(prof)
    gltf = export / prof["archive"]["name"] / f"{prof['fragment']}.fragment" / f"{prof['fragment']}.gltf"
    if gltf.exists():
        return export
    if not arc.exists():
        sys.exit(f"{rel(arc)} is missing: run `import_car.py fetch` first")
    if not EXE.exists():
        sys.exit("game/eboot.self.bin is missing: run `import_car.py fetch` first")
    step(f"exporting the donor archive's models once (about 3,500 entries) -> {rel(export)}")
    openrage("rpf9", "export", rel(arc), "--out", rel(export), "--kind", "fragment", "--exe", rel(EXE), quiet=True)
    if not gltf.exists():
        sys.exit(f"the export has no {gltf.name}")
    return export


# ---- build -------------------------------------------------------------------------------
ARCHIVES = (".zip", ".rar", ".7z")


def extract_download(src, out):
    """Unpack a downloaded .zip/.rar/.7z: zip with Python, the others with bsdtar (libarchive),
    which Windows 10 and later ship as tar.exe; on Linux and macOS, bsdtar or 7z."""
    out.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".zip":
        import zipfile
        with zipfile.ZipFile(src) as z:
            for m in z.infolist():  # refuse paths that leave the folder
                if m.filename.startswith(("/", "\\")) or ".." in Path(m.filename).parts:
                    sys.exit(f"{src.name}: unsafe path {m.filename}")
            z.extractall(out)
        return
    tools = []
    seven = shutil.which("7z") or shutil.which("7zz")
    for c in ("C:/Program Files/7-Zip/7z.exe", "C:/Program Files (x86)/7-Zip/7z.exe"):
        if not seven and Path(c).exists():
            seven = c
    if seven:
        tools.append([seven, "x", "-y", f"-o{out}", src])
    if os.name == "nt":
        tools.append([os.path.join(os.environ.get("SystemRoot", "C:/Windows"), "System32", "tar.exe"), "-xf", src, "-C", out])
    if shutil.which("bsdtar"):
        tools.append(["bsdtar", "-xf", src, "-C", out])
    for cmd in tools:
        if not Path(cmd[0]).exists() and not shutil.which(cmd[0]):
            continue
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace")
        # a readme with an odd file name makes the tool report an error; the car may still be out
        if r.returncode == 0 or any(out.rglob("*.rpf")) or any(out.rglob("*_hi.yft")):
            if r.returncode:
                print(f"{Path(cmd[0]).name}: some files could not be unpacked; the car's files are there")
            return
        print((r.stdout + r.stderr).strip()[-500:])
    sys.exit(f"cannot unpack {src.name}: install 7-Zip (7z) or bsdtar, or unpack it yourself and give the dlc.rpf")


def unpack(src):
    """Unpack the add-on under game/custom/.unpacked/ (openrage in Docker only sees the repo)."""
    src = Path(src).resolve()
    # add-ons are nearly all called dlc.rpf: name the folder after the file's size and first bytes
    with open(src if src.is_file() else next(src.rglob("*_hi.yft"), src / "x"), "rb") as f:
        tag = hashlib.sha1(f.read(1 << 20)).hexdigest()[:10]
    top = ROOT / "game" / "custom" / ".unpacked" / f"{src.parent.name if src.stem == 'dlc' else src.stem}_{tag}"
    if src.suffix.lower() in ARCHIVES:
        if not top.exists():
            step(f"unpacking {src.name}")
            top.mkdir(parents=True)
            extract_download(src, top / "_download")
    elif src.suffix.lower() != ".rpf":
        if not top.exists():  # a folder or a .yft: copy it (with its .ytd) into the repo
            top.mkdir(parents=True)
            if src.is_dir():
                shutil.copytree(src, top, dirs_exist_ok=True)
            else:
                for f in src.parent.glob(src.name.lower().replace("_hi.yft", "") + "*"):
                    shutil.copy(f, top)
        return top
    elif not top.exists():
        step(f"unpacking {src.name}")
        top.mkdir(parents=True)
        shutil.copy(src, top / "_addon.rpf")
        openrage("rpf", "extract", rel(top / "_addon.rpf"), rel(top / "_addon"), quiet=True)
        (top / "_addon.rpf").unlink()
    done = set()
    while True:  # nested archives (dlc.rpf -> x64/vehicles.rpf)
        nested = [p for p in top.rglob("*.rpf") if p not in done]
        if not nested:
            return top
        for p in nested:
            x = p.with_name(p.name + "_x")
            if not x.exists():
                openrage("rpf", "extract", rel(p), rel(x), quiet=True)
            done.add(p)


def find_car(top, name, hint=None):
    """<name>_hi.yft and <name>.ytd in an unpacked add-on: (name, hi, ytd or None)."""
    his = sorted(top.rglob("*_hi.yft"))
    if name:
        his = [p for p in his if p.name.lower() == f"{name.lower()}_hi.yft"]
    if not his:
        sys.exit(f"no {name + '_hi' if name else '*_hi'}.yft in {top}")
    names = sorted({p.name[:-7].lower() for p in his})
    if len(names) > 1:
        # Downloads often hold one car several times: an Add-On (dlc.rpf), a FiveM copy, and a
        # "Replace" copy named after the GTA V car it replaces. Prefer the name in the download's
        # own file name, then the one that comes in a dlc.rpf.
        label = re.sub(r"[^a-z0-9]", "", (hint or "").lower())
        pick = [n for n in names if re.sub(r"[^a-z0-9]", "", n) in label]
        if len(pick) != 1:
            pick = sorted({p.name[:-7].lower() for p in his if "dlc.rpf_x" in p.as_posix().lower()})
        if len(pick) != 1:
            sys.exit("more than one car in it, pick one with --name: " + ", ".join(names))
        print(f"found {', '.join(names)}: taking {pick[0]} (pick another with --name)")
        his = [p for p in his if p.name[:-7].lower() == pick[0]]
    # the same car can be there twice (a dlc.rpf and loose "replace" files): take one with its .ytd
    his.sort(key=lambda p: not any(q.stem.lower() == p.name[:-7].lower() for q in p.parent.glob("*.ytd")))
    hi = his[0]
    name = hi.name[:-len("_hi.yft")]
    ytds = [p for p in hi.parent.glob("*.ytd") if p.stem.lower() == name.lower()]
    return name, hi, ytds[0] if ytds else None


def validate_first(kind, src, name, map_path=None):
    """Run "Validate project" (tools/import/project.py) and stop on its errors, in plain words."""
    import project
    p = {"name": name or Path(src).stem.split(".")[0][:40], "kind": kind, "source": str(Path(src).resolve()),
         "donor": PROFILE_NAME, "map": Path(map_path).stem if map_path else "",
         "map_file": str(Path(map_path).resolve()) if map_path else ""}
    step("validating the project")
    res = project.validate(p)
    for r in res:
        if r["level"] != "ok":
            print(f"{'ERROR' if r['level'] == 'error' else 'warn '} {r['message']}" + (f"\n       -> {r['fix']}" if r["fix"] else ""))
    errors = [r for r in res if r["level"] == "error"]
    if errors:
        sys.exit(f"validation found {len(errors)} error(s): fix them and build again (or --skip-validate)")
    print(f"ok ({sum(r['level'] == 'warn' for r in res)} warning(s))")
    if OPTIONS.get("validate_only"):
        sys.exit(0)
    if name and project.folder(name):
        project.save({k: p[k] for k in ("name", "kind", "source", "map", "donor")})


def build(prof, src, name):
    if not OPTIONS.get("skip_validate"):
        validate_first("addon", src, name)
    name, hi, ytd = find_car(unpack(src), name, Path(src).name)
    work = ROOT / "game" / "custom" / name
    work.mkdir(parents=True, exist_ok=True)
    (work / "source.txt").write_text(str(Path(src).resolve()))
    (work / "donor.txt").write_text(PROFILE_NAME)
    print(f"car: {name} ({rel(hi)})")

    glb = work / f"{name}_hi.glb"
    if not glb.exists():
        step("converting the model to glTF")
        openrage("mesh", "export", rel(hi), rel(glb), quiet=True)

    swatch = "-"
    if ytd:
        raw = work / f"{name}_ytd.raw"
        if not raw.exists():
            openrage("deflate", rel(ytd), rel(raw), quiet=True)
        png = work / "clr.png"
        r = subprocess.run([sys.executable, TOOLS / "import" / "ytd_texture.py", raw, "clr", png],
                           capture_output=True, text=True)
        if r.returncode == 0:
            swatch = str(png)
        else:
            print("no `clr` swatch texture: all trim comes out black")

    export = ensure_export(prof)
    arc_name, frag = prof["archive"]["name"], prof["fragment"]
    tulip_dir = export / arc_name / f"{frag}.fragment"

    # A profile with model budgets has its physical section packed (findings 2026-12-17), so a GTA V
    # add-on gets the same larger slots: the 65% budgets cut a detailed add-on (the TurboMFiat Uno,
    # 224k triangles) into shards. Same groups; slots the add-on rules do not fill are left out.
    budgets = {k: v for k, v in prof.get("model_budgets", prof["budgets"]).items() if k in prof["budgets"]}
    step("cutting the car into the donor's geometry slots (Blender)")
    groups = work / "groups"
    shutil.rmtree(groups, ignore_errors=True)
    env = dict(os.environ, VIMOD_TULIP_GLTF=str(tulip_dir / f"{frag}.gltf"))
    if prof.get("bone_alias"):
        env["VIMOD_BONE_ALIAS"] = ",".join(f"{k}={v}" for k, v in prof["bone_alias"].items())
    if prof.get("axles"):
        env["VIMOD_DONOR_AXLES"] = ",".join(str(v) for v in prof["axles"])
    run([blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "--python",
         TOOLS / "import" / "gta5_car_groups.py", "--", glb, swatch, groups,
         *[f"{k}={v}" for k, v in budgets.items()]], env=env)

    step("writing the new geometry into the donor model")
    frm = work / "from"
    shutil.rmtree(frm, ignore_errors=True)
    run([sys.executable, TOOLS / "import" / "transplant_groups.py", tulip_dir, frag, groups,
         frm / arc_name / f"{frag}.fragment", prof["bone"], *prof["transplant"]])

    def cut_mid(out_groups, budgets):
        run([blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "--python",
             TOOLS / "import" / "gta5_car_groups.py", "--", glb, swatch, out_groups,
             *[f"{k}={v}" for k, v in budgets.items()]], env=env)
    write_mid(prof, work, export, frm, budgets, prof["transplant"], cut_mid)

    bp = prof.get("blank_parts")
    if bp:
        step("removing the donor's mod-shop parts")
        run([sys.executable, TOOLS / "import" / "blank_parts.py", export / arc_name, frm / arc_name,
             bp["regex"], "--except", ",".join(bp.get("except", []))])

    step("patching the archive")
    out = work / "out" / PROFILE_NAME
    shutil.rmtree(out, ignore_errors=True)
    arc, _ = donor_paths(prof)
    openrage("rpf9", "import", rel(arc), "--from", rel(frm), "--out", rel(out), "--exe", rel(EXE))
    result = out / arc_name
    if result.stat().st_size != prof["archive"]["size"]:
        sys.exit(f"{rel(result)} changed size: the game's index would need a new entry")
    finish(prof, work, result, arc)
    raw_export(result, frag, work / "raw")  # finish() changed the archive since its export
    offline_checks(work, result)
    print(f"\ndone: {rel(result)}\nnext: python tools/import/import_car.py install {name}")


MODELS = (".glb", ".gltf", ".blend")


# ---- the mid model (<car>_mid, drawn from about 15 to 30 m) -----------------------------------
MID_MARGIN = 0.95  # the hi budgets fit their rows; scaled down, keep a little more room


def slot_sizes(frag_dir):
    """{(model, primitive): (vertices, triangles)} of an openrage glTF export."""
    g = json.loads(next(Path(frag_dir).glob("*.gltf")).read_text())
    out = {}
    for mi, m in enumerate(g["meshes"]):
        for pi, p in enumerate(m["primitives"]):
            out[(mi, pi)] = (g["accessors"][p["attributes"]["POSITION"]]["count"],
                             g["accessors"][p["indices"]]["count"] // 3)
    return out


def put_slots(transplant):
    """{group: (model, primitive)} from a transplant's put=<m>.<p>:<group> rules."""
    slot = {}
    for rule in transplant:
        if rule.startswith("put="):
            where, grp = rule[4:].split(":")
            slot[grp] = tuple(map(int, where.split(".")))
    return slot


def mid_budgets(hi_dir, mid_dir, budgets, transplant, mid_transplant=None):
    """The hi budgets scaled per slot by how much smaller the donor's mid slot is than its hi slot.
    Groups are matched to slots by the put rules: the hi transplant's, and the mid model's own where
    its slots are in another order (the Coquette's)."""
    hi, mid = slot_sizes(hi_dir), slot_sizes(mid_dir)
    slot, mslot = put_slots(transplant), put_slots(mid_transplant or transplant)
    out = {}
    for grp, b in budgets.items():
        s, ms = slot.get(grp), mslot.get(grp)
        if s not in hi or ms not in mid:
            raise SystemExit(f"mid model: group {grp} has no slot in both models")
        v, t = map(int, b.split(":"))
        rv, rt = mid[ms][0] / hi[s][0], mid[ms][1] / hi[s][1]
        out[grp] = f"{max(3, int(v * min(rv, 1) * MID_MARGIN))}:{max(1, int(t * min(rt, 1) * MID_MARGIN))}"
    return out


def write_mid(prof, work, export, frm, budgets, transplant, cut, key="transplant"):
    """Write the car into the donor's mid model too. Without it the game draws the donor's own mid
    model from 15 to 30 m (or nothing, when blank_parts took it): the car seems to turn back into the
    donor, or to vanish, as it drives away (findings 2026-12-15)."""
    mid = prof.get("mid")
    if not mid or OPTIONS.get("no_mid"):
        return
    arc_name = prof["archive"]["name"]
    hi_transplant = transplant
    hi_dir = export / arc_name / f"{prof['fragment']}.fragment"
    mid_dir = export / arc_name / f"{mid['fragment']}.fragment"
    if not mid_dir.exists():
        print(f"mid model: {rel(mid_dir)} not exported; left as it is")
        return
    step("cutting the car again, thinner, for the mid model (Blender)")
    groups = work / "groups_mid"
    if mid.get(key):
        transplant = mid[key]
    if OPTIONS.get("reuse_groups") and any(groups.glob("*.npz")):
        print(f"reusing the cut parts in {rel(groups)} (--reuse-groups)")
    else:
        shutil.rmtree(groups, ignore_errors=True)
        cut(groups, mid.get("budgets") or mid_budgets(hi_dir, mid_dir, budgets, hi_transplant, transplant))
    fit_parts(prof, groups)
    step("writing the mid model")
    # a slot the mid model lacks (the Tulip 2's mid has two fewer in model 2) cannot be emptied
    have = slot_sizes(mid_dir)
    rules = []
    for r in transplant:
        if r.startswith("empty="):
            keep = [w for w in r[6:].split(",") if tuple(map(int, w.split("."))) in have]
            r = "empty=" + ",".join(keep) if keep else None
        if r:
            rules.append(r)
    run([sys.executable, TOOLS / "import" / "transplant_groups.py", mid_dir, mid["fragment"], groups,
         frm / arc_name / f"{mid['fragment']}.fragment", prof["bone"], *rules])


def build_model(prof, src, map_path, name):
    """A detailed model (.glb, .gltf, .blend) cut into the donor's parts by a model map
    (tools/import/models/*.json): doors, bonnet and boot on their bones, hinges moved to the new body."""
    if not map_path:
        sys.exit("a model needs --map tools/import/models/<car>.json (materials and part boxes)")
    src, map_path = Path(src).resolve(), Path(map_path).resolve()
    name = name or Path(map_path).stem
    if not OPTIONS.get("skip_validate"):
        validate_first("model", src, name, map_path)
    work = ROOT / "game" / "custom" / name
    work.mkdir(parents=True, exist_ok=True)
    (work / "source.txt").write_text(f"{src}\n{map_path}")
    (work / "donor.txt").write_text(PROFILE_NAME)
    print(f"car: {name} ({src.name}, map {map_path.name})")
    export = ensure_export(prof)
    arc_name, frag = prof["archive"]["name"], prof["fragment"]
    tulip_dir = export / arc_name / f"{frag}.fragment"

    step("cutting the model into the donor's parts and slots (Blender)")
    groups = work / "groups"
    reuse = bool(OPTIONS.get("reuse_groups")) and (groups / "hinges.json").exists()
    if not reuse:
        shutil.rmtree(groups, ignore_errors=True)
    env = dict(os.environ, VIMOD_TULIP_GLTF=str(tulip_dir / f"{frag}.gltf"))
    alias = prof.get("model_bone_alias", prof.get("bone_alias"))
    if alias:
        env["VIMOD_BONE_ALIAS"] = ",".join(f"{k}={v}" for k, v in alias.items())
    if prof.get("axles"):
        env["VIMOD_DONOR_AXLES"] = ",".join(str(v) for v in prof["axles"][:3])
    if reuse:
        print(f"reusing the cut parts in {rel(groups)} (--reuse-groups)")
    else:
        run([blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "--python",
             TOOLS / "import" / "model_car_groups.py", "--", src, map_path, groups,
             *[f"{k}={v}" for k, v in prof["model_budgets"].items()]], env=env)
    fit_parts(prof, groups)

    step("writing the new geometry into the donor model")
    frm = work / "from"
    shutil.rmtree(frm, ignore_errors=True)
    run([sys.executable, TOOLS / "import" / "transplant_groups.py", tulip_dir, frag, groups,
         frm / arc_name / f"{frag}.fragment", prof["bone"], *prof["model_transplant"]])

    def cut_mid(out_groups, budgets):
        run([blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", "--python",
             TOOLS / "import" / "model_car_groups.py", "--", src, map_path, out_groups,
             *[f"{k}={v}" for k, v in budgets.items()]], env=env)
    write_mid(prof, work, export, frm, prof["model_budgets"], prof["model_transplant"], cut_mid, "model_transplant")
    bp = prof.get("blank_parts")
    if bp:
        step("removing the donor's mod-shop parts")
        run([sys.executable, TOOLS / "import" / "blank_parts.py", export / arc_name, frm / arc_name,
             bp["regex"], "--except", ",".join(bp.get("except", []))])

    move_coronas(prof, work, groups, frm)

    step("patching the archive")
    out = work / "out" / PROFILE_NAME
    shutil.rmtree(out, ignore_errors=True)
    arc, _ = donor_paths(prof)
    openrage("rpf9", "import", rel(arc), "--from", rel(frm), "--out", rel(out), "--exe", rel(EXE))
    result = out / arc_name
    if result.stat().st_size != prof["archive"]["size"]:
        sys.exit(f"{rel(result)} changed size: the game's index would need a new entry")
    finish(prof, work, result, arc)

    hinges = json.loads((groups / "hinges.json").read_text())["hinges"]
    moves = []
    for part, bone in prof.get("hinge_bones", {}).items():
        if part in hinges:
            moves.append(bone + "=" + ",".join("-" if x is None else f"{x:.4f}" for x in hinges[part]))
    if moves and not OPTIONS.get("keep_hinges"):
        step("moving the hinges to the new body")
        raw_export(result, frag, work / "raw")  # finish() changed the archive since its export
        run([sys.executable, TOOLS / "import" / "move_hinges.py", result, row_start(result, frag),
             work / "raw", *moves])
        raw_export(result, frag, work / "raw")
    else:
        raw_export(result, frag, work / "raw")
    offline_checks(work, result)
    print(f"\ndone: {rel(result)}\nnext: python tools/import/import_car.py install {name}")


def fit_parts(prof, groups):
    """Profile "fit_bonnet": trim the cut bonnet and boot to the donor's cell lattices and move the bonnet's
    inner faces to the trim slot (fit_parts.py; idempotent, so it also runs on reused groups)."""
    if not prof.get("fit_bonnet"):
        return
    step(f"fitting the bonnet to the donor's cells ({rel(groups)})")
    donor_raw = ROOT / "game" / "donor" / Path(prof["archive"]["name"]).stem / f"raw_{prof['fragment']}"
    if not list(donor_raw.glob("**/*.virtual")):
        arc, _ = donor_paths(prof)
        raw_export(arc, prof["fragment"], donor_raw)
    run([sys.executable, TOOLS / "import" / "fit_parts.py", groups, donor_raw])


def offline_checks(work, result):
    """The checks a build must pass before it goes to the console: opening parts on one bone and no
    edge over 0.8 m (open_parts_check), the archive's triangles equal to the groups' (tri_check), and
    every vertex of a cell-owning part within 2 cm of its part's stock lattice (lattice_check). The verdict goes next to the archive; `install` refuses a build without PASS."""
    step("offline checks")
    verdict = result.parent / "checks.txt"
    verdict.unlink(missing_ok=True)
    prof_path = ROOT / "tools" / "import" / "profiles" / f"{PROFILE_NAME}.json"
    prof = json.loads(prof_path.read_text())
    frag_dir = next((work / "raw").glob(f"**/{prof['fragment']}.fragment"))
    donor_raw = ROOT / "game" / "donor" / Path(prof["archive"]["name"]).stem / f"raw_{prof['fragment']}"
    lines, ok = [], True
    for cmd in ([sys.executable, TOOLS / "research" / "open_parts_check.py", work / "raw", work / "open.obj"],
                [sys.executable, TOOLS / "research" / "tri_check.py", work / "raw", work / "groups", prof_path],
                [sys.executable, TOOLS / "research" / "lattice_check.py", frag_dir, donor_raw]):
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip().splitlines()
        lines += out
        print("\n".join(x for x in out if not x.startswith("ok ")))
        ok &= r.returncode == 0
    verdict.write_text(("PASS" if ok else "FAIL") + "\n" + "\n".join(lines) + "\n")
    if not ok:
        sys.exit(f"offline checks FAILED ({rel(verdict)}): not installing this build")


def move_coronas(prof, work, groups, frm):
    """The donor's lamp glow points and registry box moved to the new body (tools/import/coronas.py):
    the archive's registry resource, exported once as XML, edited into the import's folder."""
    lamps = groups / "lamps.npz"
    if not lamps.exists() or prof.get("keep_coronas"):
        return
    arc, _ = donor_paths(prof)
    reg_dir = ROOT / "game" / "donor" / Path(prof["archive"]["name"]).stem / "registry"
    if not list(reg_dir.glob("**/*.resource.xml")):
        step("exporting the donor archive's registry once")
        openrage("rpf9", "export", rel(arc), "--out", rel(reg_dir), "--kind", "resource", "--exe", rel(EXE),
                 quiet=True)
    xml = next(reg_dir.glob("**/*.resource.xml"))
    stock_raw = ROOT / "game" / "donor" / Path(prof["archive"]["name"]).stem / f"raw_{prof['fragment']}"
    if not list(stock_raw.glob("**/*.virtual")):
        raw_export(arc, prof["fragment"], stock_raw)
    pos = np.vstack([np.load(f)["pos"] for f in groups.glob("*.npz")])
    lo, hi = pos.min(0), pos.max(0)
    step("moving the lamp glow points and the registry box to the new body")
    dest = frm / prof["archive"]["name"] / xml.name
    run([sys.executable, TOOLS / "import" / "coronas.py", xml, prof["fragment"], stock_raw, lamps,
         ",".join(f"{v:.4f}" for v in lo), ",".join(f"{v:.4f}" for v in hi), dest])


def raw_export(archive, frag, dest):
    """The fragment's raw sections and fragment print (VIMOD_RAW, openrage patch 0003)."""
    # On Windows a just-written folder can outlive rmtree (a handle still open); openrage then skips
    # the fragment "as already there" and leaves it empty. Retry, and refuse an empty export.
    for _ in range(10):
        shutil.rmtree(dest, ignore_errors=True)
        if not dest.exists():
            break
        time.sleep(0.5)
    openrage("rpf9", "export", rel(archive), "--out", rel(dest), "--kind", "fragment", "--under",
             f"{Path(archive).name}/{frag}.fragment", "--exe", rel(EXE), quiet=True, tool_env={"VIMOD_RAW": "1"})
    if not list(Path(dest).glob("**/*.virtual")):
        sys.exit(f"exporting {frag} from {rel(archive)} wrote no files into {rel(dest)}: openrage could not "
                 "read the fragment (often a moved bone with a physics part: add it to the profile's keep_bones)")
    return dest


def row_start(archive, frag):
    out = openrage("rpf9", "list", rel(archive), "--json", "--exe", rel(EXE), quiet=True)
    text = "\n".join(out)
    rows = json.loads(text[text.index("["):text.rindex("]") + 1])
    want = "0x" + frag.split("_", 1)[1]
    return next(r["start"] for r in rows if r["hash"] == want)


def finish(prof, work, result, stock):
    """Fixed glass and seat height, in place (tools/import/finish_car.py), on the hi model and, when the
    build wrote one, the mid model."""
    step("fixed glass and seat height")
    flags = [f for f, on in (("--breakable-glass", OPTIONS.get("breakable_glass")),
                             ("--keep-seats", OPTIONS.get("keep_seats"))) if on]
    frags = [(prof["fragment"], "raw", work / "groups")]
    if prof.get("mid") and (work / "groups_mid").exists() and not OPTIONS.get("no_mid"):
        frags.append((prof["mid"]["fragment"], "raw_mid", work / "groups_mid"))
    for frag, sub, groups in frags:
        # one folder per fragment: two donors share an archive (the Tulip and the Tulip 2)
        donor_raw = ROOT / "game" / "donor" / Path(prof["archive"]["name"]).stem / f"raw_{frag}"
        if not list(donor_raw.glob("**/*.virtual")):
            raw_export(stock, frag, donor_raw)
        built_raw = raw_export(result, frag, work / sub)
        anchors = groups / "anchors.json"
        run([sys.executable, TOOLS / "import" / "finish_car.py", result, row_start(result, frag), built_raw,
             donor_raw, *flags, *(["--anchors", anchors] if anchors.exists() else []),
             *(["--keep-bones", ",".join(prof["keep_bones"])] if prof.get("keep_bones") else [])])


# ---- install / restore -------------------------------------------------------------------
def backport_path(prof):
    return f"/data/homebrew/backports/{prof['game']['title_id']}/{prof['archive']['app0_path']}"


def install(prof, name):
    arc = out_archive(name, PROFILE_NAME, prof)
    if not arc.exists():
        sys.exit(f"{rel(arc)} is missing: run `import_car.py build` first")
    verdict = arc.parent / "checks.txt"
    if verdict.exists() and not verdict.read_text().startswith("PASS"):
        sys.exit(f"{rel(verdict)} says the build failed its offline checks: not uploading it")
    ensure_index(prof)
    step(f"uploading to {backport_path(prof)}")
    ps5.put(str(arc), backport_path(prof))
    # a stopped upload can leave a full-size file with an unwritten end: read ranges back
    step("reading the upload back")
    import put_verify
    if not put_verify.verify(str(arc), backport_path(prof), 6):
        sys.exit("the upload does not read back as the file: upload it again (the game may use a broken archive)")
    set_installed(prof["archive"]["name"], name, PROFILE_NAME)
    print(f"\nRestart the game (or drive away until the car is unloaded) and find a {prof.get('name', PROFILE_NAME)}.")


def setup(prof):
    lib = ROOT / "bin" / "libSceAmpr.sprx"
    if not lib.exists():
        sys.exit("bin/libSceAmpr.sprx is missing: build it with tools/build-ampr-emu.sh (see README)")
    tid = prof["game"]["title_id"]
    local = ROOT / "game" / "ampr_emu.index"
    step("listing the game's files for ampr_emu's index (a minute or two)")
    run([sys.executable, TOOLS / "console" / "build_ampr_index_ftp.py", "-", "-",
         f"/mnt/sandbox/{tid}_000/app0", local])
    ps5.put(str(local), f"/data/homebrew/backports/{tid}/ampr_emu.index")
    # The donor's archive goes into the index with the car (install -> ensure_index), not here: a listed
    # file must exist, and with no car yet the game crashed about 50 s after a restart (findings 2026-12-25).
    remote = "/data/shadowmount/fakelib/libSceAmpr.sprx"
    ftp = ps5.connect()
    try:
        have = ftp.size(remote)
    except Exception:
        have = None
    if have is not None and not 0 < have < 1 << 40:
        have = None  # ftpsrv answers SIZE for a missing file with 2**64 - 1, not an error
    if have:
        # ShadowMount+ (update_emulators) keeps its own emulator here, and the game's loader takes it. A copy
        # written over FTP was refused at launch even byte-identical (findings 2026-12-24): keep the one there.
        print(f"the AMPR emulator is already installed ({have:,} bytes): kept")
        ftp.quit()
    else:
        ftp.quit()
        step("installing the AMPR emulator")
        ps5.put(str(lib), remote)
        ftp = ps5.connect()
        try:
            ftp.sendcmd(f"SITE CHMOD 777 {remote}")  # the loader refuses a library without the execute bit
        except Exception as e:
            print(f"could not make it executable ({e}): the game may refuse it")
        ftp.quit()
    print("\nClose the game and start it again: ShadowMount+ loads the emulator at launch.")


def index_sizes(path):
    """{/app0 path: size} of an AMPRIDX3 ampr_emu.index."""
    data = Path(path).read_bytes()
    magic, _, size, count, _ = struct.unpack_from("<8sIIQQ", data, 0)
    if magic != b"AMPRIDX3" or size != 24:
        return {}
    paths, out = 0x30 + count * 24, {}
    for i in range(count):
        off, length, fsize, _ = struct.unpack_from("<IIQQ", data, 0x30 + i * 24)
        out[data[paths + off:paths + off + length].decode()] = fsize
    return out


def ensure_index(prof):
    """ampr_emu answers 'not found' for /app0 paths missing from its index: add ours if needed."""
    remote = f"/data/homebrew/backports/{prof['game']['title_id']}/ampr_emu.index"
    local = ROOT / "game" / "ampr_emu.index"
    try:
        ps5.get(remote, str(local))
    except ftplib.error_perm as e:  # connection problems exit in ps5.connect with their own message
        sys.exit(f"the console has no {remote} ({e}): run `import_car.py setup` first (docs/importing-cars.md)")
    entry = f"/app0/{prof['archive']['app0_path']}"
    listed = index_sizes(local).get(entry)
    if listed == prof["archive"]["size"]:
        print(f"ampr_emu.index already lists {entry}")
        return
    # a size from a test archive (a grown one) would make the emulator read past our file's end
    step(f"{'setting the size of' if listed else 'adding'} {entry} in ampr_emu.index"
         + (f" ({listed:,} -> {prof['archive']['size']:,} bytes)" if listed else ""))
    new = local.with_suffix(".new")
    run([sys.executable, TOOLS / "console" / "add_ampr_index_entry.py", local, new,
         f"{entry}={prof['archive']['size']}"])
    ps5.put(str(new), remote)


def drop_index_entry(prof):
    """Every /app0 file in ampr_emu's index must exist: a listed file that is gone crashes the game
    (indexed-path-missing, then SIGBUS while loading). Drop ours before the file goes."""
    remote = f"/data/homebrew/backports/{prof['game']['title_id']}/ampr_emu.index"
    local = ROOT / "game" / "ampr_emu.index"
    ps5.get(remote, str(local))
    entry = f"/app0/{prof['archive']['app0_path']}"
    if entry.encode() not in local.read_bytes():
        return
    step(f"removing {entry} from ampr_emu.index")
    new = local.with_suffix(".new")
    run([sys.executable, TOOLS / "console" / "add_ampr_index_entry.py", local, new, f"-{entry}"])
    ps5.put(str(new), remote)


def restore(prof):
    drop_index_entry(prof)
    ftp = ps5.connect()
    folder, name = backport_path(prof).rsplit("/", 1)
    try:
        ftp.cwd(folder)
        ftp.delete(name)
    except Exception as e:  # noqa: BLE001  (ftpsrv answers 226, which ftplib reports as an error)
        if not str(e).startswith("226"):
            sys.exit(f"could not delete {backport_path(prof)}: {e}")
    set_installed(prof["archive"]["name"], None, None)
    print(f"removed {backport_path(prof)}; restart the game")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["setup", "fetch", "build", "install", "restore", "validate"])
    p.add_argument("source", nargs="?", help="build: the add-on (dlc.rpf, folder or _hi.yft); install: car name")
    p.add_argument("--name", help="build: which car, when the add-on holds more than one")
    p.add_argument("--profile", "--donor", dest="profile",
                   help="donor car profile in tools/import/profiles/ (install: the one the car was "
                        f"built for; else VIMOD_DONOR or coquette_hatch, now {DEFAULT_DONOR})")
    p.add_argument("--breakable-glass", action="store_true",
                   help="build: leave the new glass on the window bones (breaks and rolls down, but the game "
                        "drew cracked-glass sheets off the car)")
    p.add_argument("--map", help="build: the model map of a .glb/.gltf/.blend car (tools/import/models/)")
    p.add_argument("--keep-hinges", action="store_true",
                   help="build (model): leave the donor's door and boot hinges where they are")
    p.add_argument("--keep-seats", action="store_true",
                   help="build: keep the donor's seat height even when the new roof is lower")
    p.add_argument("--reuse-groups", action="store_true",
                   help="build (model): keep the parts Blender cut last time, when only transplant rules, "
                        "colours or glow points changed (minutes faster)")
    p.add_argument("--no-mid", action="store_true",
                   help="build: leave the donor's mid model (15-30 m) as it is instead of writing the car into it")
    p.add_argument("--skip-validate", action="store_true", help="build: do not run the project checks first")
    a = p.parse_args()
    if a.cmd == "validate":
        a.cmd, a.skip_validate = "build", False
        OPTIONS["validate_only"] = True
    OPTIONS["skip_validate"] = a.skip_validate
    OPTIONS.update(reuse_groups=a.reuse_groups, breakable_glass=a.breakable_glass, keep_seats=a.keep_seats, keep_hinges=a.keep_hinges,
                   no_mid=a.no_mid)
    if not a.profile and a.cmd == "install" and a.source:
        a.profile = donor_of(a.source)
        if a.profile:
            print(f"{a.source} was built for {a.profile}")
    a.profile = a.profile or DEFAULT_DONOR
    global PROFILE_NAME
    PROFILE_NAME = a.profile
    prof = load_profile(a.profile)
    if a.cmd != "build" and not ps5.HOST:
        sys.exit("PS5_HOST is not set: copy vimod.env.example to vimod.env and fill it in")
    if a.cmd in ("build", "install") and not a.source:
        p.error(f"{a.cmd} needs a source")
    if a.cmd == "setup":
        setup(prof)
    elif a.cmd == "fetch":
        fetch(prof)
    elif a.cmd == "build" and Path(a.source).suffix.lower() in MODELS:
        build_model(prof, a.source, a.map, a.name)
    elif a.cmd == "build":
        build(prof, a.source, a.name)
    elif a.cmd == "install":
        install(prof, a.source)
    else:
        restore(prof)


if __name__ == "__main__":
    main()
