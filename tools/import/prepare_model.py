#!/usr/bin/env python3
"""Prepare a car's downloaded model for the map, then scan it: the web UI's "Prepare model".

  python tools/import/prepare_model.py <car> [--length 4.79] [--front auto|+y|-y|+x|-x]

Runs tools/blender/prepare_glb.py on the car's model (weld, metres, hub empties, thinning), writes
game/custom/<car>/<model>_ready.glb, makes it the car's model, and scans it for the map editor.
The downloaded file is not changed.
"""
import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import import_car as ic  # noqa: E402
import model_report  # noqa: E402
import project  # noqa: E402

ROOT = ic.ROOT
PREP = ROOT / "tools" / "blender" / "prepare_glb.py"
SCAN = ROOT / "tools" / "blender" / "map_scan.py"


def blender(args):
    cmd = [ic.blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1", *args]
    with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace", bufsize=1) as p:
        for line in p.stdout:
            line = line.rstrip("\n")
            # keep Blender's own chatter out; our scripts print PREP / SCAN lines and errors
            if line.startswith(("PREP", "map_scan")) or "Error" in line or "Traceback" in line or line.startswith("  File"):
                print(line.replace("PREP ERROR ", "error: "), flush=True)
        return p.wait()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("car")
    ap.add_argument("--length", type=float, help="the real car's length in metres, if known")
    ap.add_argument("--front", default="auto", choices=["auto", "+y", "-y", "+x", "-x"],
                    help="where the model's front points; auto reads part names or the tail lights")
    a = ap.parse_args()
    p = project.load(a.car)
    if not p or p.get("kind") != "model":
        sys.exit(f"error: {a.car} is not a car made from a model")
    # always start from the download, also when the car already uses a prepared copy
    src = Path(p.get("original") or p["source"])
    if not src.exists():
        sys.exit(f"error: the model {src} is gone")
    if src.suffix.lower() not in (".glb", ".gltf"):
        sys.exit("error: Prepare model works on .glb and .gltf files (export the .blend as .glb first)")
    out = project.folder(a.car) / (src.stem.removesuffix("_ready") + "_ready.glb")
    print(f"== Prepare {src.name}", flush=True)
    args = ["--python", str(PREP), "--", str(src), str(out)]
    if a.length:
        args.append(f"--length={a.length}")
    args.append(f"--front={a.front}")
    if blender(args) or not out.exists():
        sys.exit("error: Prepare model failed (see above). Only cars with four wheels on the ground are supported.")
    p["original"] = str(src)
    p["prepare"] = {"front": a.front, "length": a.length}  # kept for "Share as recipe"
    p["source"] = str(out)
    project.save(p)
    print(f"the car's model is now {out}", flush=True)
    for lv, msg, fix in model_report.report(out)["issues"]:
        print(f"{'warn ' if lv == 'warn' else 'ok   '} {msg}", flush=True)
    print(f"== Scan {out.name}", flush=True)
    if blender(["--python", str(SCAN), "--", str(out), str(project.scan_file(a.car, out))]):
        sys.exit("error: the scan failed (see above); press Scan model in step 3 to try again")
    print("done: open step 3 (Map parts)", flush=True)


if __name__ == "__main__":
    main()
