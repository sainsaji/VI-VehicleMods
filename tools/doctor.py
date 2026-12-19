#!/usr/bin/env python3
"""Check this computer for what VI-VehicleMods needs, and say exactly what is missing.

  python tools/doctor.py          a table of checks; exit code 1 when a required one fails
  python tools/doctor.py --json   the same as JSON (the web interface and start.ps1 use it)

Each check has a level: "required" (nothing builds without it), "console" (needed to install and
play, not to build) or "optional". Standard library only, so it runs before `pip install`.
"""
import argparse
import glob
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / "vimod.env"


def env():
    """vimod.env values, the environment winning (as tools/console/ps5.py reads them)."""
    out = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"')
    out.update({k: v for k, v in os.environ.items() if k in ("PS5_HOST", "BLENDER", "OPENRAGE")})
    return out


def find_blender(e):
    b = e.get("BLENDER") or shutil.which("blender")
    if not b:
        found = sorted(glob.glob("C:/Program Files/Blender Foundation/Blender */blender.exe"),
                       key=lambda p: [int(x) for x in re.findall(r"\d+", Path(p).parent.name)] or [0]) + \
            sorted(glob.glob("/Applications/Blender.app/Contents/MacOS/Blender"))
        b = found[-1] if found else None
    return b


def _run(cmd, timeout=20):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as ex:
        return -1, str(ex)


def check(key, label, level, ok, detail, fix):
    return {"key": key, "label": label, "level": level, "ok": bool(ok), "detail": detail, "fix": "" if ok else fix}


def checks(fast=False):
    """All checks. fast=True skips the slow program launches (Blender, Docker) and reports them by path."""
    e = env()
    out = []
    win = os.name == "nt"

    v = sys.version_info
    out.append(check("python", "Python 3.10 or newer", "required", v >= (3, 10), f"{platform.python_version()} at {sys.executable}",
                     "Install Python 3.12 from https://www.python.org/downloads/ (tick \"Add python.exe to PATH\")."))
    try:
        import numpy  # noqa: F401
        out.append(check("numpy", "numpy (Python package)", "required", True, numpy.__version__, ""))
    except ImportError:
        out.append(check("numpy", "numpy (Python package)", "required", False, "not installed",
                         f"Run: \"{sys.executable}\" -m pip install -r requirements.txt"))
    try:
        import scipy  # noqa: F401  (transplant_groups.py: pieces of a mesh)
        out.append(check("scipy", "scipy (Python package)", "required", True, scipy.__version__, ""))
    except ImportError:
        out.append(check("scipy", "scipy (Python package)", "required", False, "not installed",
                         f"Run: \"{sys.executable}\" -m pip install -r requirements.txt"))

    b = find_blender(e)
    if not b or not (Path(b).exists() or shutil.which(b)):
        out.append(check("blender", "Blender 4.2 or newer", "required", False, "not found",
                         "Install Blender from https://www.blender.org/download/ , or set BLENDER=\"<path to blender.exe>\" in vimod.env."))
    elif fast:
        out.append(check("blender", "Blender 4.2 or newer", "required", True, b, ""))
    else:
        code, text = _run([b, "--version"], 60)
        m = re.search(r"Blender (\d+)\.(\d+)", text)
        ver = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
        out.append(check("blender", "Blender 4.2 or newer", "required", ver >= (4, 2),
                         f"{m.group(0) if m else 'unknown version'} at {b}",
                         f"{b} is too old or does not start: install Blender 4.2 or newer and set BLENDER in vimod.env."))

    linux = platform.system() == "Linux"
    if linux or e.get("OPENRAGE"):
        out.append(check("docker", "Docker (not needed here)", "optional", True,
                         "openrage-cli runs natively" if linux else f"OPENRAGE={e['OPENRAGE']}", ""))
    else:
        d = shutil.which("docker")
        if not d:
            out.append(check("docker", "Docker Desktop", "required", False, "not installed",
                             "Install Docker Desktop from https://www.docker.com/products/docker-desktop/ "
                             "(openrage-cli is a Linux program and runs in a container)."))
        elif fast:
            out.append(check("docker", "Docker Desktop", "required", True, d, ""))
        else:
            code, text = _run(["docker", "info", "--format", "{{.ServerVersion}}"], 30)
            out.append(check("docker", "Docker Desktop, running", "required", code == 0,
                             f"engine {text}" if code == 0 else "installed, but the engine does not answer",
                             "Start Docker Desktop and wait until it says \"Engine running\", then check again."))

    ora = ROOT / "bin" / "openrage-cli"
    out.append(check("openrage", "openrage-cli built (bin/openrage-cli)", "required", ora.exists(),
                     f"{ora.stat().st_size:,} bytes" if ora.exists() else "missing",
                     "Build it once: see docs/BUILD.md, \"openrage-cli\" (one docker command, about 10 minutes)."))

    if win:
        seven = shutil.which("7z") or next((c for c in ("C:/Program Files/7-Zip/7z.exe", "C:/Program Files (x86)/7-Zip/7z.exe")
                                            if Path(c).exists()), None)
        tar = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32" / "tar.exe"
        out.append(check("unpack", "Unpacking .rar and .7z downloads", "optional", seven or tar.exists(),
                         seven or str(tar), "Install 7-Zip from https://www.7-zip.org/ (or unpack downloads yourself)."))

    host = e.get("PS5_HOST", "")
    out.append(check("host", "Console address (PS5_HOST)", "console", bool(host), host or "not set",
                     "Enter the PS5's IP address on the Setup page, or set PS5_HOST in vimod.env (copy vimod.env.example)."))
    amp = ROOT / "bin" / "libSceAmpr.sprx"
    out.append(check("ampr", "AMPR emulator built (bin/libSceAmpr.sprx)", "console", amp.exists(),
                     "built" if amp.exists() else "missing",
                     "Build it once: see docs/BUILD.md, \"AMPR emulator\" (needs a PS5 payload SDK image)."))
    menu = ROOT / "payload" / "VehicleMods_Menu.elf"
    out.append(check("menu", "Menu payload (payload/VehicleMods_Menu.elf)", "console", menu.exists(),
                     "built" if menu.exists() else "missing",
                     "Build it once: see docs/BUILD.md, \"The menu\". Without it, find the car in traffic instead."))
    exe = ROOT / "game" / "eboot.self.bin"
    out.append(check("exe", "Game executable fetched (game/eboot.self.bin)", "console", exe.exists(),
                     "fetched" if exe.exists() else "missing",
                     "Setup page: Fetch, with the game at its main menu (openrage reads the archive keys from it)."))
    return out


def summary(items):
    req = [c for c in items if c["level"] == "required" and not c["ok"]]
    con = [c for c in items if c["level"] == "console" and not c["ok"]]
    return {"ready_to_build": not req, "ready_for_console": not req and not con,
            "missing_required": [c["key"] for c in req], "missing_console": [c["key"] for c in con]}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true")
    p.add_argument("--fast", action="store_true", help="do not start Blender and Docker to check them")
    a = p.parse_args()
    items = checks(a.fast)
    s = summary(items)
    if a.json:
        print(json.dumps({"checks": items, **s}, indent=2))
        return 0 if s["ready_to_build"] else 1
    color = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    mark = {True: "\033[32m  ok \033[0m" if color else "  ok ", False: "\033[31mMISS \033[0m" if color else "MISS "}
    warn = "\033[33m  -- \033[0m" if color else "  -- "
    for c in items:
        m = mark[True] if c["ok"] else (mark[False] if c["level"] == "required" else warn)
        print(f"{m} {c['label']:<46} {c['detail']}")
        if not c["ok"]:
            print(f"       -> {c['fix']}")
    print()
    if not s["ready_to_build"]:
        print("Not ready to build: fix the MISS lines above, then run this again.")
    elif not s["ready_for_console"]:
        print("Ready to build cars. The -- lines are needed later, to install and play on the console.")
    else:
        print("Everything is in place.")
    return 0 if s["ready_to_build"] else 1


if __name__ == "__main__":
    sys.exit(main())
