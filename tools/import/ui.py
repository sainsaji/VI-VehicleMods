#!/usr/bin/env python3
"""A local web interface for tools/import/import_car.py.

  python tools/import/ui.py [--port 8765] [--no-browser]

Opens http://127.0.0.1:8765 in the browser. Only this computer can reach it. It shows whether
the console and the tools are ready, runs the setup steps, builds cars from an add-on you drop in,
and installs or removes them, with the live log of each step. Python standard library only.
"""
import argparse
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import import_car as ic  # noqa: E402  (also loads vimod.env through ps5)
import handling  # noqa: E402
import guess_roles  # noqa: E402
import model_map  # noqa: E402
import model_report  # noqa: E402
import project  # noqa: E402
import recipes  # noqa: E402
import pack_cars  # noqa: E402
sys.path.insert(0, str(HERE.parent))
import doctor  # noqa: E402

ps5 = ic.ps5
ROOT = ic.ROOT
CUSTOM = ROOT / "game" / "custom"
INCOMING = CUSTOM / ".incoming"
ENV_FILE = ROOT / "vimod.env"
PROFILES = HERE / "profiles"
PULL = ROOT / "tools" / "console" / "pull_recording.py"
VIDEOS = Path.home() / "Videos" / "GTA6 mods"
PS5 = ROOT / "tools" / "console" / "ps5.py"
SCAN = ROOT / "tools" / "blender" / "map_scan.py"
PREPARE = HERE / "prepare_model.py"
RECIPES_PY = HERE / "recipes.py"
PACK_PY = HERE / "pack_cars.py"
MAKE_PATCH = HERE / "make_patch.py"
PUT_VERIFY = ROOT / "tools" / "console" / "put_verify.py"
CARS_DIR = "/data/vimod/cars"  # where payload/carinstall reads car patches
PACK_DIR = pack_cars.DEFAULT_PACK
SAMPLE = ROOT / "examples" / "sample-coupe" / "sample_coupe.glb"
SMP_PORT = 10101  # ShadowMount+'s web API
MENU_PORT = 9045  # our menu's remote control (payload/VehicleMods_Menu.elf, third_party/.../src/remote.cpp)
MENU_CMD = re.compile(r"(state|newcars|up|down|left|right|select|back|home|open|close|pick \d{1,3}|set \d{1,3} (left|right)|spawn [A-Za-z0-9_]{1,30})")


def menu_command(cmd):
    """One command to the menu's remote control on the console; its JSON reply (the menu's state)."""
    if not ps5.HOST:
        return {"ok": False, "error": "set the console address in Setup"}
    try:
        with socket.create_connection((ps5.HOST, MENU_PORT), timeout=2.0) as c:
            c.settimeout(3.0)
            c.sendall(cmd.encode() + b"\n")
            data = b""
            while not data.endswith(b"\n"):
                chunk = c.recv(65536)
                if not chunk:
                    break
                data += chunk
        return json.loads(data.decode("utf-8", "replace"))
    except (OSError, ValueError) as e:
        return {"ok": False, "error": "the menu does not answer: send it from Play (it needs the game running)",
                "detail": str(e)}
# payloads the UI can send: id -> (file, title, seconds of output to wait for)
PAYLOADS = {
    "carlab": (ROOT / "payload" / "VehicleMods_Menu.elf", "VI Vehicle Mods menu", 15),
    "closefix": (ROOT / "payload" / "closefix" / "closefix.elf", "Close game fix", 15),
    "firstperson": (ROOT / "payload" / "firstperson" / "firstperson.elf", "First person (R3 + Right)", 15),
    "sigoff": (ROOT / "payload" / "sigoff" / "sigoff.elf", "Signature check off (new cars)", 5),
    "cars": (ROOT / "payload" / "VehicleMods_Cars.elf", "Car installer (VehicleMods_Cars)", 15),
}


def donors():
    """The donor cars there are profiles for: [{id, name, archive}]."""
    out = []
    for f in sorted(PROFILES.glob("*.json")):
        d = json.loads(f.read_text())
        # research and test profiles stay usable from the command line, but are not offered here
        if d.get("research") and f.stem != ic.DEFAULT_DONOR and not os.environ.get("VIMOD_SHOW_RESEARCH"):
            continue
        out.append({"id": f.stem, "name": d.get("name", f.stem), "archive": d["archive"]["name"]})
    return out


def packs_state():
    """The Car packs page: the pack's cars with title, class, donor, picture and stage (pack_cars.py)."""
    try:
        pack_cars.pack_files(PACK_DIR)
        has_files = True
    except SystemExit:
        has_files = False
    if not (PACK_DIR / "cars.json").exists():
        return {"ok": True, "pack": str(PACK_DIR), "has_files": has_files, "indexed": False, "cars": []}
    _, cars = pack_cars.load(PACK_DIR)
    st = pack_cars.status(PACK_DIR)
    inst = ic.installed()
    order = ["Super", "Sports", "Sports Classics", "Muscle", "Sedans", "Coupes & Sedans", "SUVs & Pickups", "Off-Road",
             "Motorcycles"]
    out = []
    for car, c in cars.items():
        s = st.get(car, {})
        out.append({"car": car, "name": s.get("name"), "stage": s.get("stage", "new"), "title": c.get("title") or car,
                    "make": c.get("make", ""), "category": c.get("category") or "Other", "real": c.get("real"),
                    "stock": c.get("stock"), "source": c.get("source"), "donor": c.get("donor"),
                    "thumb": pack_cars.thumb_path(PACK_DIR, car).exists(), "pickup": car.endswith("_pickup"),
                    "rough_fit": c.get("rough_fit", False)})
    out.sort(key=lambda x: (order.index(x["category"]) if x["category"] in order else 99, x["title"]))
    return {"ok": True, "pack": str(PACK_DIR), "has_files": has_files, "indexed": True, "cars": out,
            "installed": inst, "donors": [d for d in donors() if ic.load_profile(d["id"]).get("model_budgets")]}


def valid_donor(d):
    return d if d and re.fullmatch(r"[\w-]+", d) and (PROFILES / f"{d}.json").exists() else ic.DEFAULT_DONOR


# ---- one job at a time -------------------------------------------------------------------
class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.id = 0
        self.title = ""
        self.lines = []
        self.running = False
        self.code = None
        self.proc = None
        self.started = 0.0
        self.history = []  # finished steps, newest first: {title, code, started, seconds}

    def start(self, title, args, donor, script=None, exe=None):
        """Run import_car.py with `args` (and the donor), another tool `script` with `args` alone, or a
        program `exe` (Blender) with `args`."""
        with self.lock:
            if self.running:
                return False
            self.id += 1
            self.title, self.lines, self.running, self.code = title, [], True, None
            self.started = time.time()
        if exe:
            cmd = [exe, *args]
            self.lines.append(f"$ {Path(exe).name} " + " ".join(args))
        else:
            if script is None:
                script, args = HERE / "import_car.py", [*args, "--donor", donor]
            cmd = [sys.executable, "-u", str(script), *args]
            self.lines.append(f"$ python {Path(script).relative_to(ROOT).as_posix()} " + " ".join(args))
        self.proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1)
        threading.Thread(target=self._pump, daemon=True).start()
        return True

    def _pump(self):
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            # Blender and openrage print a lot of progress lines: keep the last of a run of them
            if self.lines and _is_progress(line) and _is_progress(self.lines[-1]):
                self.lines[-1] = line
            else:
                self.lines.append(line)
            if len(self.lines) > 4000:
                del self.lines[:1000]
        self.code = self.proc.wait()
        self.history.insert(0, {"title": self.title, "code": self.code,
                                "started": time.strftime("%Y-%m-%d %H:%M", time.localtime(self.started)),
                                "seconds": round(time.time() - self.started)})
        del self.history[20:]
        self.running = False

    def stop(self):
        if self.running and self.proc:
            self.proc.terminate()

    def state(self, since):
        return {"id": self.id, "title": self.title, "running": self.running, "code": self.code,
                "explain": explain(self.lines) if self.code not in (None, 0) else "",
                "lines": self.lines[since:], "total": len(self.lines),
                "elapsed": round(time.time() - self.started) if self.started else 0}


def _is_progress(line):
    return bool(re.match(r"\s*(writing|planning|comparing|reading) .* of \d+", line)
                or re.match(r"\s*\d+% \(", line) or re.match(r"\s*\d+% of \d+ bytes", line))


JOB = Job()


# ---- state -------------------------------------------------------------------------------
def port_open(port):
    if not ps5.HOST:
        return False
    try:
        socket.create_connection((ps5.HOST, port), timeout=1.0).close()
        return True
    except OSError:
        return False


_CONSOLE = {"t": 0, "v": None}


def console_state(force=False):
    """What runs on the console: the homebrew services by their ports, ShadowMount+ by its web API,
    the game by its sandbox folder (there only while it runs), and our files by their sizes over FTP
    (single SIZE commands, never a folder walk). Cached for 4 seconds."""
    if not force and _CONSOLE["v"] and time.time() - _CONSOLE["t"] < 4:
        return _CONSOLE["v"]
    ports = {"elfldr": ps5.ELF_PORT, "ftp": ps5.FTP_PORT, "klog": ps5.KLOG_PORT, "smp": SMP_PORT}
    out = {}
    threads = [threading.Thread(target=lambda k=k, p=p: out.__setitem__(k, port_open(p))) for k, p in ports.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    st = {"host": ps5.HOST, "ports": {k: {"port": ports[k], "open": out[k]} for k in ports},
          "smp_version": "", "game": None, "files": {}}
    if out["smp"]:
        try:
            import urllib.request
            r = urllib.request.Request(f"http://{ps5.HOST}:{SMP_PORT}/api/v1/version", data=b"{}",
                                       headers={"Content-Type": "application/json"})
            st["smp_version"] = json.loads(urllib.request.urlopen(r, timeout=2).read()).get("shadowmount_version", "?")
        except Exception:  # noqa: BLE001  (an old ShadowMount+ without the API still serves its page)
            st["smp_version"] = "running"
    if out["ftp"]:
        try:
            import ftplib
            prof = ic.load_profile(ic.DEFAULT_DONOR)
            tid = prof["game"]["title_id"]
            ftp = ftplib.FTP()
            ftp.connect(ps5.HOST, ps5.FTP_PORT, timeout=4)
            ftp.login()
            try:
                ftp.cwd(f"/mnt/sandbox/{tid}_000/app0")
                st["game"] = True
            except ftplib.all_errors:
                st["game"] = False
            want = {"ampr": "/data/shadowmount/fakelib/libSceAmpr.sprx",
                    "index": f"/data/homebrew/backports/{tid}/ampr_emu.index"}
            for d in donors():
                p = ic.load_profile(d["id"])
                want["backport:" + p["archive"]["name"]] = ic.backport_path(p)
            for k, path in want.items():
                try:
                    n = ftp.size(path)
                    st["files"][k] = n if n is not None and n < 1 << 62 else 0
                except ftplib.all_errors:
                    st["files"][k] = 0
            ftp.close()
        except Exception as e:  # noqa: BLE001
            st["ftp_error"] = str(e)
    _CONSOLE.update(t=time.time(), v=st)
    return st


def blender_path():
    try:
        return ic.blender_exe()
    except SystemExit:
        return ""


def setup_state(donor):
    prof = ic.load_profile(donor)
    short = prof.get("name", donor).split(" (")[0]
    arc, export = ic.donor_paths(prof)
    arc_ok = arc.exists() and arc.stat().st_size == prof["archive"]["size"]
    export_ok = (export / prof["archive"]["name"] / f"{prof['fragment']}.fragment").exists()
    docker = shutil.which("docker") is not None
    items = [
        ("settings", "Console address set", bool(ps5.HOST), "Fill in the console address below."),
        ("blender", "Blender found", bool(blender_path()), "Install Blender 4.2+, or set its path below."),
        ("docker", "Docker found", docker or sys.platform.startswith("linux"),
         "Install Docker Desktop: openrage-cli is a Linux program."),
        ("openrage", "openrage-cli built", (ROOT / "bin" / "openrage-cli").exists(),
         "Build it once with tools/build-openrage.sh (README, \"Build the tools\")."),
        ("ampr", "AMPR emulator built", (ROOT / "bin" / "libSceAmpr.sprx").exists(),
         "Build it once with tools/build-ampr-emu.sh (README, \"Build the tools\")."),
        ("exe", "Game executable downloaded", ic.EXE.exists(), "Run Fetch."),
        ("donor", f"{short} archive downloaded", arc_ok,
         "Run Fetch (game running; the first time, before the emulator is on the console)."),
        ("export", f"{short} models exported", export_ok, "Done by the first build."),
    ]
    return [{"key": k, "label": lbl, "ok": ok, "hint": hint} for k, lbl, ok, hint in items]


def cars_state(donor):
    on = ic.installed()
    names = {d["id"]: d["name"] for d in donors()}
    cars = []
    if CUSTOM.exists():
        for d in sorted(CUSTOM.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            pj = project.load(d.name) if d.is_dir() and not d.name.startswith(".") else None
            model_src = pj and pj.get("kind") == "model" and pj["source"].lower().endswith(".glb") and Path(pj["source"]).exists()
            if not pj or not ((d / f"{d.name}_hi.glb").exists() or model_src):
                continue
            builds = car_builds(d.name)
            out = builds.get(donor)
            shots = sorted(p.name for p in d.glob("render_*.png"))
            live = [names.get(v["donor"], v["donor"]) for v in on.values() if v.get("car") == d.name]
            cars.append({
                "name": d.name,
                "added": time.strftime("%Y-%m-%d", time.localtime(d.stat().st_mtime)),
                "size_mb": round(_folder_size(d) / 1048576),
                "credits": read_credits(d.name),
                "has_model": (d / f"{d.name}_hi.glb").exists() or bool(model_src),
                "kind": pj.get("kind", "addon"),
                "built": out is not None,
                "built_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(out.stat().st_mtime)) if out else "",
                "installed_as": live,
                "built_for": [names.get(b, b) for b in sorted(builds)],
                "source": _source_of(d),
                "images": shots,
            })
    return cars


def car_builds(car):
    """{donor id: patched archive} for each donor a car has been built for. Builds before donors
    were configurable left out/<archive>; those count for the donor in donor.txt."""
    out = {}
    for dn in donors():
        base = CUSTOM / car / "out"
        new, old = base / dn["id"] / dn["archive"], base / dn["archive"]
        if new.exists():
            out[dn["id"]] = new
        elif old.exists() and ic.donor_of(car) == dn["id"]:
            out[dn["id"]] = old
    return out


def _folder_size(d):
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())


CREDIT_KEYS = ("title", "author", "url", "notes")


def car_dir(name):
    """The folder of a car under game/custom, or None for a name that is not one."""
    if not re.fullmatch(r"[\w.-]+", name or "") or name.startswith("."):
        return None
    d = (CUSTOM / name).resolve()
    return d if d.parent == CUSTOM.resolve() and d.is_dir() else None


def read_credits(name):
    """Who made the original model and where it came from, kept with the car (credits.json)."""
    f = CUSTOM / name / "credits.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        d = {}
    return {k: str(d.get(k, "")) for k in CREDIT_KEYS}


def save_credits(name, data):
    d = car_dir(name)
    if not d:
        return False
    out = {k: str(data.get(k, "")).strip()[:2000] for k in CREDIT_KEYS}
    (d / "credits.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return True


def preview_glb(f):
    """The car's .glb for the 3D preview, without its vertex colours: GTA keeps other data in
    them (the browser would draw the car white). Returns (header + JSON chunk, BIN chunk)."""
    data = f.read_bytes()
    magic, version, _ = struct.unpack_from("<III", data, 0)
    jlen, jtype = struct.unpack_from("<II", data, 12)
    if magic != 0x46546C67 or jtype != 0x4E4F534A:
        return b"", data
    doc = json.loads(data[20:20 + jlen])
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            for k in [k for k in prim.get("attributes", {}) if k.startswith("COLOR_")]:
                del prim["attributes"][k]
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    rest = data[20 + jlen:]
    head = struct.pack("<III", magic, version, 12 + 8 + len(js) + len(rest)) + struct.pack("<II", len(js), jtype) + js
    return head, rest


def _source_of(d):
    f = d / "source.txt"
    return f.read_text().strip() if f.exists() else ""


def save_settings(host, blender):
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    want = {"PS5_HOST": host.strip(), "BLENDER": blender.strip()}
    seen = set()
    for i, line in enumerate(lines):
        k = line.split("=", 1)[0].strip()
        if k in want and not line.lstrip().startswith("#"):
            lines[i] = f'{k}="{want[k]}"' if want[k] else f"#{k}="
            seen.add(k)
    for k, v in want.items():
        if k not in seen and v:
            lines.append(f'{k}="{v}"')
    ENV_FILE.write_text("\n".join(lines) + "\n")
    for k, v in want.items():
        if v:
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    ps5.HOST = want["PS5_HOST"]


# ---- the guided flow ----------------------------------------------------------------------
_DOCTOR = {"t": 0, "v": None}


def doctor_state(force=False):
    if force or not _DOCTOR["v"] or time.time() - _DOCTOR["t"] > 60:
        items = doctor.checks(fast=False)
        _DOCTOR.update(t=time.time(), v={"checks": items, **doctor.summary(items)})
    return _DOCTOR["v"]


def build_result(p):
    """The build of a project for its donor: {archive, at, verdict (PASS/FAIL/""), stale}."""
    if not p.get("donor") or not (PROFILES / f"{p['donor']}.json").exists():
        return None
    prof = ic.load_profile(p["donor"])
    arc = ic.out_archive(p["name"], p["donor"], prof)
    if not arc.exists():
        return None
    verdict = arc.parent / "checks.txt"
    v = verdict.read_text().split("\n", 1)[0].strip() if verdict.exists() else ""
    newest = 0
    for src in (p.get("source"), str(model_map.map_path(p.get("map", "")) or "")):
        if src and Path(src).exists():
            newest = max(newest, Path(src).stat().st_mtime)
    return {"archive": arc.relative_to(ROOT).as_posix(), "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(arc.stat().st_mtime)),
            "verdict": v, "stale": newest > arc.stat().st_mtime, "size": arc.stat().st_size}


CHECK_HELP = [  # (pattern in a checks.txt line, what it means)
    (r"open_parts|one bone|edge over|long edge", "Opening parts: each door, the bonnet and the boot must sit on one bone, with no stretched triangles."),
    (r"tri_check|triangles", "Triangle count: the archive must hold exactly the triangles the parts were cut into."),
    (r"lattice|cell|within 2 cm", "Damage cells: every vertex of a part that dents must lie within 2 cm of that part's stock damage grid."),
]


def checks_report(p):
    b = build_result(p)
    if not b:
        return {"ok": False, "error": "not built yet"}
    f = ROOT / b["archive"]
    verdict = f.parent / "checks.txt"
    if not verdict.exists():
        return {"ok": True, "verdict": "", "lines": [], "note": "This build has no offline checks (GTA V add-ons skip them)."}
    lines = verdict.read_text().splitlines()
    rows = []
    for ln in lines[1:]:
        level = ("error" if re.search(r"\bFAIL", ln) else "warn" if re.search(r"\bWARN|past 2 cm", ln)
                 else "ok" if re.match(r"\s*ok\b", ln) or ln.rstrip().endswith("PASS") else "info")
        rows.append({"level": level, "text": ln})
    return {"ok": True, "verdict": lines[0] if lines else "", "lines": rows,
            "help": [h for _, h in CHECK_HELP]}


def flow_state(name):
    """Each step of the guided flow for a project: status (done, todo, blocked, skip, unknown), a one-line
    summary and the next action, in plain words."""
    doc = doctor_state()
    con = console_state()
    p = project.load(name) if name else None
    steps = {}
    req_missing = [c for c in doc["checks"] if c["level"] == "required" and not c["ok"]]
    donor = (p or {}).get("donor") or ic.DEFAULT_DONOR
    prof = ic.load_profile(valid_donor(donor))
    arc, _ = ic.donor_paths(prof)
    arc_ok = arc.exists() and arc.stat().st_size == prof["archive"]["size"]
    ftp = con["ports"]["ftp"]["open"]
    console_ready = ftp and con["files"].get("ampr") and con["files"].get("index")
    if req_missing:
        steps["setup"] = ("todo", f"{len(req_missing)} thing(s) missing on this PC", req_missing[0]["fix"])
    elif not arc_ok:
        steps["setup"] = ("todo", f"The {prof['name'].split(' (')[0]}'s archive is not downloaded",
                          "Start the game, stay at the loading screen, then press Fetch.")
    elif ftp and not console_ready:
        steps["setup"] = ("todo", "The console is not set up yet", "Press Set up console (once), then restart the game.")
    elif not ftp:
        steps["setup"] = ("done", "This PC is ready; the console is not reachable to check it", "Load ftpsrv on the console to check its setup.")
    else:
        steps["setup"] = ("done", "PC and console are ready", "")
    if not p:
        steps["import"] = ("todo", "No car picked", "Open the sample coupe, or pick a .glb model or a GTA V add-on.")
        for k in ("map", "build", "install", "play"):
            steps[k] = ("blocked", "Pick a car first", "")
        return {"project": None, "steps": steps}
    src_ok = bool(p.get("source")) and Path(p["source"]).exists()
    steps["import"] = ("done", f"{Path(p['source']).name} on the {prof['name'].split(' (')[0]}", "") if src_ok else \
        ("todo", "The source file is missing", "Pick the model or add-on again.")
    if p["kind"] != "model":
        steps["map"] = ("skip", "Not needed: GTA V add-ons name their parts", "")
    else:
        mp = model_map.map_path(p.get("map", ""))
        if not mp or not mp.exists():
            steps["map"] = ("todo", "No model map yet", "Start from the starter map, scan the model and fit the boxes.")
        else:
            try:
                errs = [m for lv, m, _ in model_map.check_map(json.loads(mp.read_text(encoding="utf-8"))) if lv == "error"]
            except ValueError:
                errs = ["not valid JSON"]
            scanned = src_ok and project.scan_file(p["name"], p["source"]).exists()
            steps["map"] = ("todo", errs[0], "Fix it in the editor.") if errs else \
                ("done", f"models/{mp.name}" + ("" if scanned else " (model not scanned)"), "" if scanned else "Scan the model to check the boxes.")
    b = build_result(p)
    if not b:
        steps["build"] = ("todo", "Not built yet", "Validate, then Build (a few minutes).")
    elif b["verdict"].startswith("FAIL"):
        steps["build"] = ("todo", "The last build failed its checks", "Read the checks below, fix the map, build again.")
    elif b["stale"]:
        steps["build"] = ("todo", f"Built {b['at']}, but the model or map changed since", "Build again.")
    else:
        steps["build"] = ("done", f"Built {b['at']}" + (" · checks passed" if b["verdict"] else ""), "")
    inst = ic.installed().get(prof["archive"]["name"], {})
    on_console = inst.get("car") == p["name"] and inst.get("donor") == p["donor"]
    if on_console:
        steps["install"] = ("done", f"On the console as the {prof['name'].split(' (')[0]}", "")
    elif not b:
        steps["install"] = ("blocked", "Build first", "")
    elif not ftp:
        steps["install"] = ("blocked", "The console's FTP server does not answer", "Load ftpsrv on the console.")
    else:
        other = f" (replaces {inst['car']})" if inst.get("car") else ""
        steps["install"] = ("todo", "Not on the console" + other, "Press Install.")
    if not on_console:
        steps["play"] = ("blocked", "Install first", "")
    elif con["game"]:
        steps["play"] = ("todo", "The game is running", "Spawn the car (Menu remote, or L3 + R3). No menu? Send it: it attaches at once.")
    elif con["ports"]["elfldr"]["open"]:
        steps["play"] = ("todo", "The game is not running", "Send the menu first, then start GTA VI: the close game fix and skip intro logos go in as it starts.")
    else:
        steps["play"] = ("todo", "The console does not answer", "Load the ELF loader and the payloads, then start the game.")
    return {"project": p, "steps": steps, "build": b}


EXPLAIN = [  # (pattern in a failed step's log, plain-language explanation)
    (r"cannot reach the console's FTP server|ftplib|Connection refused.*2121|WinError 10061",
     "The PC could not reach the console's FTP server. On the PS5, send ftpsrv to the ELF loader, and check the console address in Setup."),
    (r"timed out|No route to host|WinError 10060|Network is unreachable",
     "The console did not answer. Is it on, on the same network, and is the address in Setup right?"),
    (r"Cannot connect to the Docker daemon|error during connect|docker.*not found|dockerDesktopLinuxEngine",
     "Docker is not running. Start Docker Desktop, wait for \"Engine running\", then try again."),
    (r"Blender not found", "Blender was not found. Install Blender 4.2 or newer, or set its path in Setup."),
    (r"validation found", "The project checks found errors (listed above in plain words). Fix them, then build again."),
    (r"offline checks FAILED", "The build failed its offline checks, so it was not installed. Open Build and check to see which check failed."),
    (r"has no /data/homebrew/backports|run `import_car.py setup` first", "The console is not set up yet. Press Set up console in Setup (once)."),
    (r"is not the expected", "The archive on the console is not the one this tool knows: the game is another version than 01.002.001."),
    (r"more than one car in it", "The download holds several cars. Type the one you want in Car name and build again."),
    (r"changed size", "The new car does not fit the donor's archive at the same size. Try a model with fewer triangles."),
    (r"no \S*_hi\.yft", "The download has no GTA V car model (*_hi.yft) in it."),
    (r"bin/openrage-cli is missing", "openrage-cli is not built yet. See docs/BUILD.md."),
    (r"cannot unpack", "The download could not be unpacked. Install 7-Zip, or unpack it yourself and give the dlc.rpf."),
    (r"short read|cut short", "A download from the console stopped half way. Press the button again: it resumes."),
    (r"KeyError: '([^']+)'", "The model map is missing a key the build needs. Open Map parts: the checks there name it."),
    (r"bpy.data.objects\[|KeyError: 'bpy_prop_collection\[key\]: key \"([^\"]+)\" not found'",
     "The model has no object with one of the wheel names in the map. Pick the wheel empties again in Map parts."),
]


def explain(lines):
    text = "\n".join(lines[-80:])
    for pat, msg in EXPLAIN:
        if re.search(pat, text, re.I):
            return msg
    return ""


def start_scan(p):
    src = Path(p["source"])
    out = project.scan_file(p["name"], src)
    return JOB.start(f"Scan {src.name}", ["-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                                          "--python", str(SCAN), "--", str(src), str(out)], "", exe=blender_path())


# ---- HTTP --------------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _local_only(self):
        # Refuse requests a web page on another site makes through the browser
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        ok_host = host.split(":")[0] in ("127.0.0.1", "localhost")
        ok_origin = origin is None or re.match(r"^http://(127\.0\.0\.1|localhost)(:\d+)?$", origin)
        if not (ok_host and ok_origin):
            print(f"refused {self.command} {self.path}: Host {host!r}, Origin {origin!r}", flush=True)
            self.send_error(403)
            return False
        return True

    def do_GET(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path == "/":
            body = (HERE / "ui.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")  # a restart or an update shows at once
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/state":
            donor = valid_donor(q.get("donor", [""])[0])
            self._json({"donor": donor, "donors": donors(), "setup": setup_state(donor),
                        "cars": cars_state(donor), "blender": blender_path(), "job": JOB.state(10**9),
                        "history": JOB.history})
        elif u.path == "/api/handling":
            # the handling the imported car drives with: the donor's (or ?car=<model name>)
            car = q.get("car", [""])[0] or ic.load_profile(valid_donor(q.get("donor", [""])[0])).get("handling", "")
            car = car or valid_donor(q.get("donor", [""])[0])
            if not re.fullmatch(r"[\w-]{1,40}", car):
                return self._json({"ok": False, "error": "bad car name"}, 400)
            try:
                s = handling.summary(car)
            except FileNotFoundError as e:
                return self._json({"ok": False, "error": str(e)})
            self._json({"ok": bool(s), "car": car, **(s or {"error": f"no handling entry for {car}"})})
        elif u.path == "/api/console":
            self._json(console_state(force=q.get("force", [""])[0] == "1"))
        elif u.path == "/api/doctor":
            self._json(doctor_state(force=q.get("force", [""])[0] == "1"))
        elif u.path == "/api/flow":
            fl = flow_state(q.get("name", [""])[0])
            fl["menu_sent"] = next((h["started"] for h in JOB.history if h["title"].startswith("Send VI Vehicle Mods menu")
                                    and h["code"] == 0), "")
            # the menu answers on its remote port once it is attached to the running game
            fl["menu_live"] = False
            if ps5.HOST and console_state().get("game"):
                try:
                    socket.create_connection((ps5.HOST, MENU_PORT), timeout=0.4).close()
                    fl["menu_live"] = True
                except OSError:
                    pass
            self._json(fl)
        elif u.path == "/api/projects":
            out = []
            for p in project.list_all():
                b = build_result(p)
                inst = [v for v in ic.installed().values() if v.get("car") == p["name"]]
                out.append({**p, "built": b, "installed": bool(inst)})
            self._json({"projects": out, "donors": donors(), "default_donor": ic.DEFAULT_DONOR,
                        "model_donors": [d["id"] for d in donors() if ic.load_profile(d["id"]).get("model_budgets")]})
        elif u.path == "/api/menu":
            self._json(menu_command("state"))
        elif u.path == "/api/recipes":
            out = []
            for r in recipes.list_all():
                out.append({**recipes.summary(r), "found": recipes.find_download(r), "free_name": r["model"].get("car") if r.get("kind") == "addon" else recipes.free_name(r["id"])})
            self._json({"ok": True, "recipes": out})
        elif u.path == "/api/packs":
            self._json(packs_state())
        elif u.path == "/api/pack/thumb":
            car = q.get("car", [""])[0]
            f = pack_cars.thumb_path(PACK_DIR, car) if re.fullmatch(r"[\w]{1,40}", car) else None
            if not f or not f.is_file():
                return self.send_error(404)
            body = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=60")
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/maps":
            self._json({"maps": model_map.list_maps(), "roles": model_map.ROLES, "fields": model_map.FIELDS})
        elif u.path == "/api/map":
            mid = q.get("id", [""])[0]
            mp = model_map.map_path(mid)
            if mp and mp.exists():
                d = json.loads(mp.read_text(encoding="utf-8"))
                return self._json({"id": mid, "map": d, "new": False, "issues": model_map.check_map(d)})
            d = model_map.starter()
            self._json({"id": mid, "map": d, "new": True, "issues": model_map.check_map(d)})
        elif u.path == "/api/scan":
            p = project.load(q.get("name", [""])[0])
            if not p or not p.get("source") or not Path(p["source"]).exists():
                return self._json({"ok": False, "error": "this car has no model file"}, 404)
            f = project.scan_file(p["name"], p["source"])
            if not f.exists():
                return self._json({"ok": False, "error": "not scanned yet", "scan": False})
            body = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/report":
            # a car's model (name=), or a file not yet made into a car (path=, from Import)
            if q.get("path"):
                src = Path(q["path"][0].strip().strip('"'))
                if not src.is_file() or src.suffix.lower() not in project.MODEL_EXT:
                    return self._json({"ok": False, "error": "not a model file"}, 404)
            else:
                p = project.load(q.get("name", [""])[0])
                if not p or p.get("kind") != "model" or not Path(p.get("source", "")).exists():
                    return self._json({"ok": False, "error": "this car has no model file"}, 404)
                src = Path(p["source"])
            r = model_report.report(src)
            self._json({"ok": True, "source": src.name, "facts": r["facts"], "prepare": r["prepare"],
                        "issues": [{"level": lv, "message": m, "fix": f} for lv, m, f in r["issues"]]})
        elif u.path == "/api/checks":
            p = project.load(q.get("name", [""])[0])
            self._json(checks_report(p) if p else {"ok": False, "error": "no such car"})
        elif u.path == "/api/recordings":
            r = subprocess.run([sys.executable, str(PULL), "list", "8"], cwd=ROOT, capture_output=True,
                               text=True, timeout=60)
            rows = [json.loads(x) for x in r.stdout.splitlines() if x.startswith("{")]
            self._json({"ok": r.returncode == 0, "recordings": rows, "folder": str(VIDEOS),
                        "error": (r.stderr or r.stdout).strip()[-300:] if r.returncode else ""})
        elif u.path == "/api/job":
            self._json(JOB.state(int(q.get("since", ["0"])[0])))
        elif u.path.startswith("/model/"):
            # the car's model for the 3D preview: /model/<car>.glb
            m = re.fullmatch(r"/model/([\w.-]+)\.glb", u.path)
            d = car_dir(m.group(1)) if m else None
            f = d / f"{d.name}_hi.glb" if d else None
            if d and (not f or not f.is_file()):
                p = project.load(d.name)
                if p and p.get("kind") == "model" and p["source"].lower().endswith(".glb"):
                    f = Path(p["source"])
            if not f or not f.is_file():
                return self.send_error(404)
            head, rest = preview_glb(f)
            self.send_response(200)
            self.send_header("Content-Type", "model/gltf-binary")
            self.send_header("Content-Length", str(len(head) + len(rest)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(head)
            self.wfile.write(rest)
        elif re.fullmatch(r"/docs/[A-Za-z_-]+\.md", u.path) or re.fullmatch(r"/docs/img/[\w-]+\.(png|jpg|svg)", u.path):
            # the user docs, shown in the page's help dialog
            f = ROOT / u.path.lstrip("/")
            if not f.is_file():
                return self.send_error(404)
            data = f.read_bytes()
            ext = f.suffix.lower()
            self.send_response(200)
            self.send_header("Content-Type", {".md": "text/markdown; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
                                              ".svg": "image/svg+xml"}[ext])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif u.path.startswith("/img/"):
            parts = u.path.split("/")
            if len(parts) != 4 or not re.fullmatch(r"[\w.-]+", parts[2]) or not re.fullmatch(r"render_[\w-]+\.png", parts[3]):
                return self.send_error(404)
            f = CUSTOM / parts[2] / parts[3]
            if not f.is_file():
                return self.send_error(404)
            data = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._local_only():
            return
        u = urlparse(self.path)
        if u.path == "/api/upload":
            return self._upload()
        n = int(self.headers.get("Content-Length") or 0)
        data = json.loads(self.rfile.read(n) or b"{}")
        if u.path == "/api/settings":
            save_settings(data.get("host", ""), data.get("blender", ""))
            return self._json({"ok": True})
        if u.path == "/api/project":
            kind = data.get("kind")
            src = str(data.get("source", "")).strip().strip('"')
            if kind not in ("model", "addon"):
                return self._json({"ok": False, "error": "pick a model or an add-on"}, 400)
            if not src or not Path(src).exists():
                return self._json({"ok": False, "error": f"there is no file {src or '(none)'}"}, 400)
            name = str(data.get("name", "")).strip()
            if not re.fullmatch(project.NAME_RE, name):
                return self._json({"ok": False, "error": "a car name is letters, digits, - and _ (up to 40), starting with a letter or digit"}, 400)
            mp = str(data.get("map", "")).strip()
            if kind == "model" and mp and not model_map.map_path(mp):
                return self._json({"ok": False, "error": "a map name is letters, digits, - and _"}, 400)
            old = project.load(name) or {}
            same = old.get("source") and Path(old["source"]).resolve() == Path(src).resolve()
            p = project.save({"name": name, "kind": kind, "source": str(Path(src).resolve()), "map": mp if kind == "model" else "",
                              "donor": valid_donor(data.get("donor")),
                              **({k: old.get(k) for k in ("original", "prepare", "recipe")} if same else {})})
            return self._json({"ok": True, "project": p})
        if u.path == "/api/sample":
            if not SAMPLE.exists():
                return self._json({"ok": False, "error": "examples/sample-coupe/sample_coupe.glb is missing: run python tools/import/make_sample_car.py"}, 400)
            dn = ic.DEFAULT_DONOR if ic.load_profile(valid_donor(ic.DEFAULT_DONOR)).get("model_budgets") else "coquette_hatch"
            p = project.save({"name": "sample", "kind": "model", "source": str(SAMPLE), "map": "sample_coupe", "donor": dn})
            return self._json({"ok": True, "project": p})
        if u.path == "/api/map/save":
            mp = model_map.map_path(data.get("id", ""))
            if not mp:
                return self._json({"ok": False, "error": "a map name is letters, digits, - and _"}, 400)
            d = data.get("map")
            if not isinstance(d, dict):
                return self._json({"ok": False, "error": "no map"}, 400)
            mp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
            print(f"saved {mp}", flush=True)
            return self._json({"ok": True, "issues": model_map.check_map(d)})
        if u.path == "/api/menu":
            cmd = str(data.get("cmd", "")).strip()
            if not MENU_CMD.fullmatch(cmd):
                return self._json({"ok": False, "error": "unknown menu command"}, 400)
            return self._json(menu_command(cmd))
        if u.path == "/api/recipe/check":
            r = recipes.load(data.get("id", ""))
            src = Path(str(data.get("path", "")).strip().strip('"'))
            if not r:
                return self._json({"ok": False, "error": "no such recipe"}, 404)
            if not src.is_file():
                return self._json({"ok": False, "error": f"there is no file {src}"}, 400)
            return self._json({"ok": True, **recipes.check(r, src)})
        if u.path == "/api/recipe/add":
            # a recipe someone shared: from a link, or the text of a dropped .json file
            import tempfile
            try:
                if data.get("url"):
                    out, r = recipes.add(str(data["url"]))
                else:
                    name = Path(str(data.get("name") or "recipe.json")).name
                    if not name.lower().endswith(".json"):
                        name += ".json"
                    text = str(data.get("content", ""))
                    if len(text) > recipes.MAX_RECIPE:
                        return self._json({"ok": False, "error": "that is too big for a recipe"}, 400)
                    with tempfile.TemporaryDirectory() as td:
                        f = Path(td) / name
                        f.write_text(text, encoding="utf-8")
                        out, r = recipes.add(f)
            except SystemExit as e:
                return self._json({"ok": False, "error": str(e).removeprefix("error: ")}, 400)
            return self._json({"ok": True, "id": out.stem, "title": r.get("title", "")})
        if u.path == "/api/recipe/share":
            if JOB.running:
                return self._json({"ok": False, "error": "wait for the running step to finish"}, 409)
            try:
                out = recipes.share(data.get("name", ""), str(data.get("tested", "")).strip()[:300],
                                    str(data.get("notes", "")).strip()[:2000], data.get("id") or None)
            except SystemExit as e:
                return self._json({"ok": False, "error": str(e).removeprefix("error: ")}, 400)
            return self._json({"ok": True, "path": out.relative_to(ROOT).as_posix()})
        if u.path == "/api/guess":
            # Guess roles: material rules from each material's look and place, for the map being edited
            p = project.load(data.get("name", ""))
            if not p or not p.get("source") or not Path(p["source"]).exists():
                return self._json({"ok": False, "error": "this car has no model file"}, 404)
            f = project.scan_file(p["name"], p["source"])
            if not f.exists():
                return self._json({"ok": False, "error": "scan the model first"}, 400)
            d = data.get("map") if isinstance(data.get("map"), dict) else model_map.starter()
            try:
                rows, C = guess_roles.guess(json.loads(f.read_text(encoding="utf-8")), p["source"], d)
            except Exception as e:  # an unfinished field in the map being edited
                return self._json({"ok": False, "error": f"could not guess: {e}"}, 400)
            return self._json({"ok": True, "size": [round(2 * C["half_w"], 2), round(C["length"], 2), round(C["hi"][2], 2)],
                               "rows": [{k: g[k] for k in ("mat", "role", "why", "tris", "pieces")} for g in rows]})
        if u.path == "/api/validate":
            p = project.load(data.get("name", ""))
            if not p:
                return self._json({"ok": False, "error": "no such car"}, 404)
            return self._json({"ok": True, "issues": project.validate(p)})
        if u.path == "/api/credits":
            if not save_credits(data.get("name", ""), data):
                return self._json({"ok": False, "error": "no such car"}, 404)
            return self._json({"ok": True})
        if u.path == "/api/delete":
            name = data.get("name", "")
            d = car_dir(name)
            if not d:
                return self._json({"ok": False, "error": "no such car"}, 404)
            if JOB.running:
                return self._json({"ok": False, "error": "wait for the running step to finish"}, 409)
            if any(v.get("car") == name for v in ic.installed().values()):
                return self._json({"ok": False, "error": f"{name} is on the console: put the stock car back first"}, 409)
            shutil.rmtree(d)
            print(f"deleted {d}", flush=True)
            return self._json({"ok": True})
        if u.path == "/api/stop":
            JOB.stop()
            return self._json({"ok": True})
        if u.path == "/api/run":
            action = data.get("action")
            name = data.get("name", "")
            donor = valid_donor(data.get("donor"))
            dname = ic.load_profile(donor).get("name", donor)
            if action in ("fetch", "setup", "restore"):
                args, title = [action], f"{action.capitalize()} ({dname})"
            elif action == "install" and re.fullmatch(r"[\w.-]+", name):
                args, title = ["install", name], f"Install {name} as the {dname}"
            elif action == "build" and data.get("source"):
                src = Path(data["source"]).expanduser()
                if not src.exists():
                    return self._json({"ok": False, "error": f"{src} does not exist"}, 400)
                args, title = ["build", str(src)], f"Build {src.name} for the {dname}"
                if data.get("car"):
                    args += ["--name", data["car"]]
            elif action == "pull" and re.fullmatch(r"\w+/[\w.-]+\.webm", data.get("recording", "")):
                rec = data["recording"]
                if not JOB.start(f"Copy {rec.split('/')[-1]} to {VIDEOS}", ["get", rec, str(VIDEOS)], donor,
                                 script=PULL):
                    return self._json({"ok": False, "error": "another step is still running"}, 409)
                return self._json({"ok": True})
            elif action == "payload" and data.get("payload") in PAYLOADS:
                f, what, wait = PAYLOADS[data["payload"]]
                if not f.is_file():
                    return self._json({"ok": False, "error": f"{f.relative_to(ROOT).as_posix()} is not built: see the README, \"Build the tools\""}, 400)
                if not JOB.start(f"Send {what}", ["send", str(f), "--wait", str(wait)], donor, script=PS5):
                    return self._json({"ok": False, "error": "another step is still running"}, 409)
                return self._json({"ok": True})
            elif action == "scan":
                p = project.load(name)
                if not p or p.get("kind") != "model" or not Path(p.get("source", "")).exists():
                    return self._json({"ok": False, "error": "this car has no model file to scan"}, 400)
                if not blender_path():
                    return self._json({"ok": False, "error": "Blender was not found: see Setup"}, 400)
                if not start_scan(p):
                    return self._json({"ok": False, "error": "another step is still running"}, 409)
                return self._json({"ok": True})
            elif action == "prepare":
                p = project.load(name)
                if not p or p.get("kind") != "model" or not Path(p.get("source", "")).exists():
                    return self._json({"ok": False, "error": "this car has no model file to prepare"}, 400)
                if not blender_path():
                    return self._json({"ok": False, "error": "Blender was not found: see Setup"}, 400)
                args = [p["name"]]
                try:
                    length = float(data.get("length") or 0)
                except (TypeError, ValueError):
                    return self._json({"ok": False, "error": "the length is a number of metres, such as 4.79"}, 400)
                front = data.get("front") or "auto"
                if front not in ("auto", "+y", "-y", "+x", "-x"):
                    return self._json({"ok": False, "error": "unknown front"}, 400)
                args += [f"--front={front}"]  # one argument: "-y" alone reads as a flag
                if length:
                    if not 2.0 <= length <= 8.0:
                        return self._json({"ok": False, "error": "a car is 2 to 8 m long"}, 400)
                    args += ["--length", str(length)]
                if not JOB.start(f"Prepare {Path(p['source']).name}", args, "", script=PREPARE):
                    return self._json({"ok": False, "error": "another step is still running"}, 409)
                return self._json({"ok": True})
            elif action in ("pack_index", "pack_thumbs", "pack_prepare"):
                # Car packs (tools/import/pack_cars.py): read the pack, pictures, a car project with its map
                if action != "pack_index" and not blender_path():
                    return self._json({"ok": False, "error": "Blender was not found: see Setup"}, 400)
                args, title = [action[5:], "--pack", str(PACK_DIR)], {"pack_index": "Read the car pack",
                                                                      "pack_thumbs": "Pictures of the pack's cars"}.get(action, "")
                if action == "pack_prepare":
                    car = str(data.get("car", ""))
                    if not re.fullmatch(r"\w{1,40}", car):
                        return self._json({"ok": False, "error": "no such car"}, 400)
                    args += [car, "--donor", donor]
                    title = f"Prepare {car} for the {dname}"
                if not JOB.start(title, args, "", script=PACK_PY):
                    return self._json({"ok": False, "error": "another step is still running"}, 409)
                return self._json({"ok": True})
            elif action in ("make_patch", "put_patch"):
                # car patch (tools/import/make_patch.py): only the bytes the build changed; the console
                # rebuilds the archive from its own game files (payload/carinstall, docs/INSTALL_CARS.md)
                p = project.load(name)
                if not p:
                    return self._json({"ok": False, "error": "no such car"}, 404)
                donor = valid_donor(p.get("donor"))
                patch = ROOT / "game" / "custom" / p["name"] / f"{p['name']}.vmpatch"
                if action == "make_patch":
                    if not ic.out_archive(p["name"], donor, ic.load_profile(donor)).exists():
                        return self._json({"ok": False, "error": "build the car first"}, 400)
                    args, script, title = ["make", p["name"], "--donor", donor], MAKE_PATCH, f"Car patch of {p['name']}"
                else:
                    if not patch.exists():
                        return self._json({"ok": False, "error": "make the car patch first"}, 400)
                    args, script = [str(patch), f"{CARS_DIR}/{patch.name}"], PUT_VERIFY
                    title = f"Copy {patch.name} to {CARS_DIR}"
                if not JOB.start(title, args, "", script=script):
                    return self._json({"ok": False, "error": "another step is still running"}, 409)
                return self._json({"ok": True})
            elif action == "recipe":
                # the beginner pathway: hash check, car, map, Prepare, Build (and Install) in one job
                r = recipes.load(data.get("id", ""))
                src = Path(str(data.get("path", "")).strip().strip('"'))
                if not r:
                    return self._json({"ok": False, "error": "no such recipe"}, 404)
                if not src.is_file():
                    return self._json({"ok": False, "error": f"there is no file {src}"}, 400)
                if r.get("prepare") and not blender_path():
                    return self._json({"ok": False, "error": "Blender was not found: see Setup"}, 400)
                car = str(data.get("name", "")).strip()
                if car and not re.fullmatch(r"[A-Za-z0-9][\w-]{0,40}", car):
                    return self._json({"ok": False, "error": "a car name is letters, digits, - and _ (up to 40)"}, 400)
                args = ["cook", r["id"], str(src)] + (["--name", car] if car else [])
                args += ["--install"] if data.get("install") else []
                args += ["--start-only"] if data.get("start_only") else []
                if not JOB.start(f"Recipe {r.get('title', r['id'])}", args, "", script=RECIPES_PY):
                    return self._json({"ok": False, "error": "another step is still running"}, 409)
                return self._json({"ok": True})
            elif action == "build_project":
                p = project.load(name)
                if not p:
                    return self._json({"ok": False, "error": "no such car"}, 404)
                donor = valid_donor(p.get("donor"))
                dname = ic.load_profile(donor).get("name", donor)
                if p["kind"] == "model":
                    mp = model_map.map_path(p.get("map", ""))
                    args = ["build", p["source"], "--map", str(mp), "--name", p["name"]]
                else:
                    args = ["build", p["source"], "--name", p["name"]] if (CUSTOM / p["name"] / f"{p['name']}_hi.glb").exists() \
                        else ["build", p["source"]]
                title = f"Build {p['name']} for the {dname}"
                if data.get("reuse"):
                    args.append("--reuse-groups")
            elif action == "rebuild" and re.fullmatch(r"[\w.-]+", name):
                src = _source_of(CUSTOM / name)
                if not src or not Path(src).exists():
                    return self._json({"ok": False, "error": "the add-on this car came from is gone: drop it in again"}, 400)
                args, title = ["build", src, "--name", name], f"Build {name} for the {dname}"
            else:
                return self._json({"ok": False, "error": "unknown action"}, 400)
            if args[0] == "build":
                opts = data.get("options") or {}
                args += [f for f, on in (("--breakable-glass", opts.get("breakable_glass")),
                                         ("--keep-seats", opts.get("keep_seats"))) if on]
            if not JOB.start(title, args, donor):
                return self._json({"ok": False, "error": "another step is still running"}, 409)
            return self._json({"ok": True})
        self.send_error(404)

    def _refuse(self, msg):
        """Answer an upload with an error only after reading its body: a browser that is cut off
        while sending reports a network error and never shows the message."""
        left = int(self.headers.get("Content-Length") or 0)
        while left > 0:
            chunk = self.rfile.read(min(1 << 20, left))
            if not chunk:
                break
            left -= len(chunk)
        print(f"upload refused: {msg}", flush=True)
        return self._json({"ok": False, "error": msg}, 400)

    def _upload(self):
        name = Path(self.headers.get("X-Filename", "addon.rpf")).name
        if not re.fullmatch(r"[\w .()+-]+\.(rpf|yft|zip|rar|7z|glb|gltf|blend)", name, re.I):
            return self._refuse("drop a .glb model, or a GTA V add-on as downloaded (.zip, .rar, .7z) or its dlc.rpf")
        n = int(self.headers.get("Content-Length") or 0)
        if n > 4 << 30:
            return self._refuse("too big (over 4 GB)")
        folder = INCOMING / time.strftime("%Y%m%d_%H%M%S")
        folder.mkdir(parents=True, exist_ok=True)
        dst = folder / name
        left = n
        with open(dst, "wb") as f:
            while left:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left:
            print(f"upload of {name} cut short at {n - left} of {n} bytes", flush=True)
            return self._json({"ok": False, "error": "upload cut short"}, 400)
        print(f"uploaded {name} ({n:,} bytes) -> {dst}", flush=True)
        return self._json({"ok": True, "path": str(dst)})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    url = f"http://127.0.0.1:{a.port}/"
    print(f"VI-VehicleMods UI on {url}  (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
