#!/usr/bin/env python3
"""Car packs: GTA VI cars someone else already converted (an OpenSix Lite overlay for the Xbox build),
read for local tests through our pipeline.

An OpenSix Lite pack (e.g. the Real Vehicles Pack) is three things:
  mods/opensix-lite.txt   one line per archive row it redirects or adds: the row's 20-byte resource
                          record (sizes, stored length, offset) and its chunk words
  mods/levels.o6tail      the rows' bodies, zlib chunks, back to back (each after a 16-byte zero slot)
  vehicles_captured.txt   make|model||title=... per car (the Kerosene list)
A record's offset is relative to the start of its nested archive inside the Xbox levels.rpf, which we
do not have; `index` finds each archive's base from the bodies' marks in the tail. Each body is a GTA VI
fragment in the same layout as the PS5's, and names itself (`coquette_hi.#ft`).

  python tools/import/pack_cars.py index  [--pack game/packs/real-vehicles]
      -> <pack>/index.json (every body: car, lod, sizes, where) and <pack>/cars.json (one entry a car)
  python tools/import/pack_cars.py export <car> [--lod hi|mid|low] [--pack ...]
      -> <pack>/cars/<car>/<car>_<lod>.gltf (+ .bin, textures), through openrage's fragment export
  python tools/import/pack_cars.py list   [--pack ...]
  python tools/import/pack_cars.py prepare <car> [--name pk_<car>] [--donor ...]
      export, tools/blender/pack_car_glb.py (skin baked, metres, hub empties, materials by shader, objects by
      part bone), car project game/custom/pk_<car>, scan, map (parts.by_object from the bones, roles from
      Guess roles): then build it like any car (import_car.py build ... --map tools/import/models/pk_<car>.json)
  python tools/import/pack_cars.py status
  python tools/import/pack_cars.py thumb <car> | thumbs      a picture of one car / of every car without one

Nothing from the pack is run; its files are only read. Built for one person's local tests: the cars
are other authors' models, so nothing made from them is shared or committed (game/ is git-ignored).
"""
import argparse
import collections
import json
import re
import shutil
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
DEFAULT_PACK = ROOT / "game" / "packs" / "real-vehicles"
# A tiny stock archive the export adds one row to (any RPF9 works; small = quick)
CARRIER = ROOT / "game" / "donor" / "textures" / "vehicle_common.rpf"
LODS = {"low": "", "mid": "_mid", "hi": "_hi"}

# Donor per pack category, among the donors with model budgets (profiles/*.json "model_budgets": the
# Coquette, the Tulip and the Akane so far). Class decides; a car much bigger than its donor is scaled to its wheelbase.
DONOR_BY_CLASS = {
    "super": "coquette_hatch", "sports": "coquette_hatch", "sports classics": "coquette_hatch", "compacts": "akane",
    "muscle": "tulip", "sedans": "tulip", "coupes & sedans": "tulip",
    "suvs & pickups": "tulip", "off-road": "tulip", "motorcycles": None,
}
# Classes whose cars fit their donor only roughly (taller, longer or a pickup bed): said on the page
ROUGH_FIT = {"sedans", "coupes & sedans", "suvs & pickups", "off-road"}


# ---- the pack's files ---------------------------------------------------------------------
def pack_files(pack):
    pack = Path(pack)
    meta = next(iter(pack.glob("**/mods/opensix-lite.txt")), None)
    tail = next(iter(pack.glob("**/levels.o6tail")), None)
    if not meta or not tail:
        sys.exit(f"{pack}: needs mods/opensix-lite.txt (from pack-extras.zip) and levels.o6tail")
    return meta, tail


def parse_rows(meta):
    """Every redirect/add line: archive id, record fields and chunk words."""
    rows, pack = [], None
    for line in meta.read_text(encoding="utf-8").splitlines():
        t = line.split()
        if not t:
            continue
        if t[0] == "#":
            if len(t) > 2 and t[1] == "pack":
                pack = t[2]
            continue
        if t[0] == "redirect":
            arc, rec, chunks = t[1], bytes.fromhex(t[4]), (t[6] if len(t) > 6 else "")
        elif t[0] == "add":
            cols = dict(x.split("=") for x in t[4:])
            arc, rec, chunks = t[1], bytes.fromhex(cols["BA180AFB232D1B4B"]), t[3]
        else:
            continue
        rows.append(dict(pack=pack, op=t[0], arc=arc,
                         sys=struct.unpack_from("<I", rec, 0)[0] & 0x7FFFFFF0,
                         virt=struct.unpack_from("<I", rec, 4)[0] & 0xFFFFFFF0,
                         stored=struct.unpack_from("<I", rec, 8)[0] * 16,
                         off=struct.unpack_from("<I", rec, 12)[0] * 16,
                         type=rec[16], chunks=chunks))
    return rows


def body_marks(tail, step=64 << 20):
    """Tail offsets where a stored body starts: 16 zero bytes, then a zlib header, 16-aligned."""
    pat = re.compile(rb"\x00{16}\x78[\xda\x9c\x01\x5e]")
    marks, pos, prev = [], 0, b""
    with open(tail, "rb") as f:
        while True:
            b = f.read(step)
            if not b:
                break
            buf, base = prev + b, pos - len(prev)
            for m in pat.finditer(buf):
                p = base + m.start()
                if p % 16 == 0 and (not marks or marks[-1] != p):
                    marks.append(p)
            prev, pos = buf[-32:], pos + len(b)
    return marks


def solve_bases(rows, marks):
    """Per archive id, the base K with record offset - K = tail offset for most of its rows."""
    by, ms, bases = collections.defaultdict(list), set(marks), {}
    for r in rows:
        if r["off"]:
            by[r["arc"]].append(r)
    for arc, rs in by.items():
        votes = collections.Counter(r["off"] - m for r in rs for m in marks)
        k, _ = votes.most_common(1)[0]
        bases[arc] = k
        hits = sum(1 for r in rs if r["off"] - k in ms)
        print(f"  archive {arc}: {len(rs)} rows, {hits} found in the tail")
    return bases


def read_body(tail_f, r, base, limit=None):
    """A row's body: its chunks inflated (chunk word format 2, as in RPF9 chunk tables)."""
    tail_f.seek(r["off"] - base)
    raw = tail_f.read(r["stored"])
    words, at, out = bytes.fromhex(r["chunks"]), 16, bytearray()
    for j in range(0, len(words), 8):
        w = struct.unpack_from("<Q", words, j)[0]
        padded = (w >> 28) & 0xFFFFFF0
        size = padded - ((w >> 58) & 15)
        seg = raw[at:at + size]
        out += zlib.decompress(seg) if (w >> 62) & 3 else seg
        at += padded
        if limit and len(out) >= limit:
            break
    return bytes(out)


# ---- index ----------------------------------------------------------------------------------
def titles(pack):
    """vehicles_captured.txt: model -> (make, title); VEHICLES.md: model -> category, author link."""
    out = {}
    for f in Path(pack).glob("**/vehicles_captured.txt"):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            p = line.split("|")
            if len(p) >= 4 and p[1]:
                out[p[1]] = {"make": p[0], "title": p[3].split("=", 1)[-1]}
    for f in Path(pack).glob("**/VEHICLES.md"):
        cat = None
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"## (.+?) \(\d+\)", line)
            if m:
                cat = re.sub(r"\s*\(.*\)$", "", m.group(1)).strip()
                continue
            m = re.match(r"\| ([^|]+) \| `([^`]+)` \| ([^|]+) \| (.*) \|", line)
            if m:
                src = re.search(r"\((https?://[^)]+)\)", m.group(4))
                out.setdefault(m.group(2), {}).update(
                    category=cat, stock=m.group(1).strip(), real=m.group(3).strip(),
                    source=src.group(1) if src else None)
    return out


def index(pack):
    meta, tail = pack_files(pack)
    rows = parse_rows(meta)
    print(f"{len(rows)} rows in {meta.name}; finding bodies in {tail.name} ...")
    bases = solve_bases(rows, body_marks(tail))
    entries = []
    with open(tail, "rb") as f:
        for i, r in enumerate(rows):
            e = {k: r[k] for k in ("pack", "op", "arc", "sys", "virt", "stored", "off", "type", "chunks")}
            e["i"], e["base"] = i, bases.get(r["arc"])
            if r["off"] and r["type"] == 3 and e["base"] is not None:
                head = read_body(f, r, e["base"], r["sys"])[:r["sys"]]
                m = re.search(rb"([A-Za-z0-9_]{2,40})\.#ft", head)
                if m:
                    name = m.group(1).decode()
                    lod = "hi" if name.endswith("_hi") else "mid" if name.endswith("_mid") else "low"
                    e["name"], e["lod"], e["car"] = name, lod, re.sub(r"_(hi|mid)$", "", name)
            entries.append(e)
    Path(pack, "index.json").write_text(json.dumps(entries, indent=0), encoding="utf-8")
    info, cars = titles(pack), {}
    for e in entries:
        if "car" not in e:
            continue
        c = cars.setdefault(e["car"], {"car": e["car"], "pack": e["pack"], "lods": {}})
        c["lods"][e["lod"]] = {"i": e["i"], "sys": e["sys"], "virt": e["virt"]}
    for car, c in cars.items():
        base = car.replace("_pickup", "")
        c.update({k: v for k, v in info.get(car, info.get(base, {})).items()})
        cls = (c.get("category") or "").lower()
        c["donor"] = DONOR_BY_CLASS.get(cls)
        c["rough_fit"] = cls in ROUGH_FIT
        c["same_slot"] = car in ("coquette", "coquette_hatch", "tulip", "tulip2", "bogan", "akane")
    Path(pack, "cars.json").write_text(json.dumps(cars, indent=1), encoding="utf-8")
    print(f"{len(cars)} cars ({sum(1 for e in entries if 'car' in e)} bodies) -> {pack}/cars.json")


def load(pack):
    try:
        return (json.loads(Path(pack, "index.json").read_text(encoding="utf-8")),
                json.loads(Path(pack, "cars.json").read_text(encoding="utf-8")))
    except OSError:
        sys.exit(f"no index in {pack}: run  pack_cars.py index  first")


# ---- export ---------------------------------------------------------------------------------
def export(pack, car, lod="hi"):
    """One car's model as glTF with its textures: <pack>/cars/<car>/<car>_<lod>.gltf."""
    import import_car  # openrage runner (Docker on Windows)
    entries, cars = load(pack)
    if car not in cars or lod not in cars[car]["lods"]:
        sys.exit(f"{car}: no {lod} model in the pack")
    e = entries[cars[car]["lods"][lod]["i"]]
    _, tail = pack_files(pack)
    work = Path(pack, "cars", car)
    tmp = work / "tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with open(tail, "rb") as f:
        body = read_body(f, e, e["base"])
    if len(body) != e["sys"] + e["virt"]:
        sys.exit(f"{car}_{lod}: body is {len(body)} bytes, the record says {e['sys'] + e['virt']}")
    # VIMODSEC: our openrage patch 0005's loose form (virtual and physical section lengths, then both)
    sec = tmp / f"{car}{LODS[lod]}.vimodsec"
    sec.write_bytes(b"VIMODSEC" + struct.pack("<QQ", e["sys"], e["virt"]) + body)
    name = f"pk_{car}{LODS[lod]}"
    arc = tmp / "carrier.rpf"
    keys = ["--keys", "game/keys.snapshot"] if (ROOT / "game" / "keys.snapshot").exists() else []
    import_car.openrage("rpf9", "add", import_car.rel(CARRIER), "--name", name, "--with", import_car.rel(sec),
                        "--type", "3", "--out", import_car.rel(arc), "--names", "game/names", *keys,
                        quiet=True, tool_env={"OPENRAGE_GTA6_EXE": "game/eboot.self.bin"})
    out = tmp / "open"
    # VIMOD_PACK_BODIES (openrage patch 0009): the pack's meshlet lists leave out the per-meshlet words
    import_car.openrage("rpf9", "export", import_car.rel(arc), "--out", import_car.rel(out), "--kind", "fragment",
                        "--exe", "game/eboot.self.bin", "--names", "game/names", quiet=True,
                        tool_env={"VIMOD_PACK_BODIES": "1"})
    found = [p for p in out.rglob("*.gltf")]
    if len(found) != 1:
        sys.exit(f"export gave {len(found)} glTF files, expected 1")
    src = found[0].parent
    stem = f"{car}_{lod}"
    for p in src.iterdir():
        dst = work / (stem + p.suffix if p.stem == found[0].stem else p.name)
        shutil.move(str(p), dst)
    g = json.loads((work / f"{stem}.gltf").read_text(encoding="utf-8"))
    for b in g.get("buffers", []):
        if b.get("uri") == found[0].stem + ".bin":
            b["uri"] = stem + ".bin"
    (work / f"{stem}.gltf").write_text(json.dumps(g), encoding="utf-8")
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"{car}_{lod}: {len(g.get('meshes', []))} meshes, {len(g.get('materials', []))} materials, "
          f"{len(g.get('images', []))} images -> {work / (stem + '.gltf')}")
    return work / f"{stem}.gltf"


def thumb_path(pack, car):
    return Path(pack, "cars", car, "thumb.png")


def thumb(pack, car):
    """A front three-quarter picture of the car (tools/blender/render_model.py), for the Car packs page."""
    import subprocess
    import import_car
    gltf = Path(pack, "cars", car, f"{car}_hi.gltf")
    if not gltf.exists():
        export(pack, car, "hi")
    prefix = Path(pack, "cars", car, "view")
    r = subprocess.run([import_car.blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                        "--python", str(ROOT / "tools" / "blender" / "render_model.py"), "--", str(gltf), str(prefix)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    # render_model.py's views assume glTF's +Y-up front; the export keeps GTA's frame, so its "rear34" is the front
    shot = Path(f"{prefix}_rear34.png")
    if r.returncode or not shot.exists():
        print(r.stdout[-1500:] + r.stderr[-1500:])
        sys.exit(f"{car}: no picture")
    shutil.move(str(shot), thumb_path(pack, car))
    for v in ("side", "front34"):
        Path(f"{prefix}_{v}.png").unlink(missing_ok=True)
    print(f"{car}: {thumb_path(pack, car)}")


# ---- prepare: a car project with its map, ready to build ----------------------------------------------
PARTS = ("door_d", "door_p", "bonnet", "boot", "mirror_d", "mirror_p")
# Boxes that pick nothing, for parts the bones already found (the boxes would add body pieces to them)
NO_BOX = {"door": {"abs_x": [9.0, 9.5]}, "mirror": {"abs_x_min": 9.0}, "bonnet": {"roles": []},
          "boot": {"abs_x_max": -1}}


def car_name(car):
    return f"pk_{car}"


def prepare(pack, car, name=None, donor=None):
    """Export, make ready (tools/blender/pack_car_glb.py), car project, scan, map: the car is ready to build."""
    import subprocess
    import import_car
    import model_map
    import project
    _, cars = load(pack)
    if car not in cars:
        sys.exit(f"{car}: not in the pack (pack_cars.py list)")
    info = cars[car]
    name = name or car_name(car)
    donor = donor or info.get("donor") or "coquette_hatch"
    gltf = Path(pack, "cars", car, f"{car}_hi.gltf")
    if not gltf.exists():
        export(pack, car, "hi")
    d = project.folder(name)
    d.mkdir(parents=True, exist_ok=True)
    ready = d / f"{car}_ready.glb"
    print(f"\n== making {car} ready for the map (Blender)", flush=True)
    r = subprocess.run([import_car.blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                        "--python", str(ROOT / "tools" / "blender" / "pack_car_glb.py"), "--", str(gltf), str(ready)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    lines = [x[5:] for x in r.stdout.splitlines() if x.startswith("PACK ")]
    print("\n".join(lines))
    if r.returncode or not ready.exists():
        print(r.stdout[-2000:] + r.stderr[-2000:])
        sys.exit("pack_car_glb.py failed")
    found = set()
    for x in lines:
        if x.startswith("parts from bones:"):
            found = {p.split()[0] for p in x.split(":", 1)[1].split(",")} & set(PARTS)
    p = project.save({"name": name, "kind": "model", "source": str(ready.resolve()), "map": name, "donor": donor})
    (d / "pack.json").write_text(json.dumps({"pack": str(Path(pack).resolve()), "car": car, "title": info.get("title"),
                                             "make": info.get("make"), "source": info.get("source"),
                                             "category": info.get("category"), "parts_from_bones": sorted(found)},
                                            indent=1), encoding="utf-8")
    print(f"\n== scanning the model", flush=True)
    scan = project.scan_file(name, ready)
    r = subprocess.run([import_car.blender_exe(), "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                        "--python", str(ROOT / "tools" / "blender" / "map_scan.py"), "--", str(ready), str(scan)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        print(r.stdout[-2000:] + r.stderr[-2000:])
        sys.exit("map_scan.py failed")
    # the map: starter, parts from the bones, roles from Guess roles
    m = model_map.starter(f"{info.get('title') or car} from the car pack ({car}_hi), parts from its bones")
    m["wheels"]["empties"] = ["wheel_lf", "wheel_rf", "wheel_lr", "wheel_rr"]
    m["parts"]["by_object"] = {f"{part}__": part for part in sorted(found)}
    for key, box in NO_BOX.items():
        if any(part.startswith(key) for part in found):
            m["parts"][key].update(box)
    mp = model_map.map_path(name)
    mp.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
    print(f"\n== guessing material roles", flush=True)
    r = subprocess.run([sys.executable, str(HERE / "guess_roles.py"), name, "--write"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    print(r.stdout[-3000:])
    if r.returncode:
        print(r.stderr[-2000:])
        sys.exit("guess_roles.py failed")
    print(f"\nready to build: {name} on {donor} (map {mp.name})")
    return name


def status(pack):
    """Per car: prepared / built / installed, from the car folders (game/custom/pk_<car>)."""
    import import_car
    _, cars = load(pack)
    inst = import_car.installed()
    on = {v.get("car"): k for k, v in inst.items()}
    out = {}
    for car in cars:
        name = car_name(car)
        d = ROOT / "game" / "custom" / name
        st = {"name": name, "stage": "new"}
        if (d / "pack.json").exists():
            st["stage"] = "prepared"
        checks = list(d.glob("out/*/checks.txt"))
        if checks:
            text = checks[0].read_text(encoding="utf-8", errors="replace")
            st["stage"] = "built" if "PASS" in text and "FAIL" not in text else "build failed"
        if name in on:
            st["stage"], st["archive"] = "installed", on[name]
        out[car] = st
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["index", "export", "list", "prepare", "status", "thumb", "thumbs"])
    ap.add_argument("car", nargs="?")
    ap.add_argument("--lod", default="hi", choices=list(LODS))
    ap.add_argument("--pack", default=str(DEFAULT_PACK))
    ap.add_argument("--name", help="car project name (default pk_<car>)")
    ap.add_argument("--donor", help="donor profile (default: by the car's class)")
    a = ap.parse_args()
    if a.cmd == "index":
        index(a.pack)
    elif a.cmd == "export":
        if not a.car:
            sys.exit("export needs a car (pack_cars.py list)")
        export(a.pack, a.car, a.lod)
    elif a.cmd == "prepare":
        if not a.car:
            sys.exit("prepare needs a car (pack_cars.py list)")
        prepare(a.pack, a.car, a.name, a.donor)
    elif a.cmd == "thumb":
        thumb(a.pack, a.car)
    elif a.cmd == "thumbs":
        # every car without a picture yet (about 15 s each: export, then a render)
        _, cars = load(a.pack)
        todo = [c for c in cars if not thumb_path(a.pack, c).exists()]
        for k, car in enumerate(todo, 1):
            print(f"[{k}/{len(todo)}] {car}", flush=True)
            try:
                thumb(a.pack, car)
            except SystemExit as e:
                print(f"  skipped: {e}", flush=True)
    elif a.cmd == "status":
        print(json.dumps(status(a.pack), indent=1))
    else:
        _, cars = load(a.pack)
        for c in cars.values():
            print(f"{c['car']:22} {c.get('category') or '?':16} {c.get('donor') or '-':16} "
                  f"{c.get('make', '')} {c.get('title', '')}")


if __name__ == "__main__":
    main()
