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

ps5 = ic.ps5
ROOT = ic.ROOT
CUSTOM = ROOT / "game" / "custom"
INCOMING = CUSTOM / ".incoming"
ENV_FILE = ROOT / "vimod.env"
PROFILES = HERE / "profiles"
PULL = ROOT / "tools" / "console" / "pull_recording.py"
VIDEOS = Path.home() / "Videos" / "GTA6 mods"
PS5 = ROOT / "tools" / "console" / "ps5.py"
# payloads the UI can send: id -> (file, title, seconds of output to wait for)
PAYLOADS = {
    "carlab": (ROOT / "payload" / "VehicleMods_Menu.elf", "VI Vehicle Mods menu", 15),
    "closefix": (ROOT / "payload" / "closefix" / "closefix.elf", "Close game fix", 15),
    "firstperson": (ROOT / "payload" / "firstperson" / "firstperson.elf", "First person (R3 + Right)", 15),
    "sigoff": (ROOT / "payload" / "sigoff" / "sigoff.elf", "Archive signature check off", 5),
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

    def start(self, title, args, donor, script=None):
        """Run import_car.py with `args` (and the donor), or another tool `script` with `args` alone."""
        with self.lock:
            if self.running:
                return False
            self.id += 1
            self.title, self.lines, self.running, self.code = title, [], True, None
            self.started = time.time()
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


def console_state():
    ports = {"elfldr": ps5.ELF_PORT, "ftp": ps5.FTP_PORT, "klog": ps5.KLOG_PORT}
    out = {}
    threads = [threading.Thread(target=lambda k=k, p=p: out.__setitem__(k, port_open(p))) for k, p in ports.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return {"host": ps5.HOST, "ports": {k: {"port": ports[k], "open": out[k]} for k in ports}}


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
            if not d.is_dir() or d.name.startswith(".") or not (d / f"{d.name}_hi.glb").exists():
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
                "has_model": (d / f"{d.name}_hi.glb").exists(),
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
            self._json(console_state())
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
        if not re.fullmatch(r"[\w .()+-]+\.(rpf|yft|zip|rar|7z)", name, re.I):
            return self._refuse("drop the car's download (.zip, .rar or .7z) or its dlc.rpf")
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
