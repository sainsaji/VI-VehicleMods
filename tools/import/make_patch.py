#!/usr/bin/env python3
"""Car patch (.vmpatch): only the bytes a build changed in its donor archive.

  python tools/import/make_patch.py make  <car> [--donor coquette_hatch] [--out <file>]
  python tools/import/make_patch.py make  --build <built.rpf> --stock <stock.rpf> --donor <profile> --car <name> [--out <file>]
  python tools/import/make_patch.py apply <patch> <stock.rpf> <out.rpf>
  python tools/import/make_patch.py info  <patch>

A built archive holds Rockstar data and is never shared. A car patch holds only the changed byte
ranges, so the console rebuilds the archive from the user's own game files (payload/carinstall,
VehicleMods_Cars.elf). Our builds are in-place: same size, tables unchanged, only body bytes differ.

Format, version 1 (little-endian):
  0   8  magic "VIMODPT1"
  8   4  format version (1)
  12  4  flags (0)
  16  8  stock size              24  8  result size (the same for in-place builds)
  32 32  stock sha256            64 32  result sha256
  96  8  offset of the stock archive in its container (levels_concat.rpf)
  104 4  range count
  108 2 x 6  lengths of app0_path, container, car, donor, title id, game version
  120    those six strings (UTF-8, no terminator)
  then per range: u64 offset, u32 length, u32 stored, `stored` bytes (zlib stream if stored < length,
  else the raw bytes): the build's bytes. Changed runs closer than 16 bytes (about a range header)
  are merged, so few stock bytes ride along. A range is at most 1 MiB; ranges are sorted and do not
  overlap.
"""
import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MAGIC = b"VIMODPT1"
VERSION = 1
HEAD = struct.Struct("<8sIIQQ32s32sQIHHHHHH")
RANGE = struct.Struct("<QII")
MAX_RANGE = 1 << 20
GAP = 16           # changed runs closer than this become one range
CHUNK = 1 << 24


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(CHUNK):
            h.update(b)
    return h.digest()


def changed_runs(a_path, b_path):
    """[(start, end)] of differing bytes, runs closer than GAP merged."""
    runs = []
    with open(a_path, "rb") as fa, open(b_path, "rb") as fb:
        pos = 0
        while True:
            a, b = fa.read(CHUNK), fb.read(CHUNK)
            if not a:
                break
            d = np.flatnonzero(np.frombuffer(a, np.uint8) != np.frombuffer(b, np.uint8))
            if d.size:
                cut = np.flatnonzero(np.diff(d) > GAP)
                starts = np.concatenate(([d[0]], d[cut + 1]))
                ends = np.concatenate((d[cut], [d[-1]])) + 1
                for s, e in zip(starts + pos, ends + pos):
                    if runs and s - runs[-1][1] <= GAP:
                        runs[-1] = (runs[-1][0], int(e))
                    else:
                        runs.append((int(s), int(e)))
            pos += len(a)
    out = []
    for s, e in runs:
        while e - s > MAX_RANGE:
            out.append((s, s + MAX_RANGE))
            s += MAX_RANGE
        out.append((s, e))
    return out


def make(build, stock, prof, car, donor, out):
    a = prof["archive"]
    size = Path(stock).stat().st_size
    if Path(build).stat().st_size != size:
        sys.exit(f"{build} is {Path(build).stat().st_size:,} bytes, the stock archive {size:,}: "
                 "only in-place builds (same size) can be patched")
    if size != a["size"]:
        sys.exit(f"stock archive is {size:,} bytes, the profile says {a['size']:,}")
    stock_sha = sha256(stock)
    if stock_sha.hex() != a["sha256"]:
        sys.exit(f"stock archive sha256 {stock_sha.hex()} is not the profile's {a['sha256']}")
    result_sha = sha256(build)
    runs = changed_runs(stock, build)
    strings = [s.encode() for s in (a["app0_path"], a["container"], car, donor,
                                    prof["game"]["title_id"], prof["game"]["version"])]
    body = bytearray()
    raw = 0
    with open(build, "rb") as f:
        for s, e in runs:
            f.seek(s)
            data = f.read(e - s)
            z = zlib.compress(data, 9)
            stored = z if len(z) < len(data) else data
            body += RANGE.pack(s, len(data), len(stored)) + stored
            raw += len(data)
    head = HEAD.pack(MAGIC, VERSION, 0, size, size, stock_sha, result_sha, a["offset"], len(runs),
                     *[len(s) for s in strings])
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_bytes(head + b"".join(strings) + body)
    print(f"{len(runs):,} ranges, {raw:,} changed bytes ({raw / size:.1%} of {size:,}) -> "
          f"{out} ({Path(out).stat().st_size:,} bytes)")


def read(patch):
    data = Path(patch).read_bytes()
    if len(data) < HEAD.size:
        sys.exit("not a car patch (too short)")
    magic, ver, flags, ssize, rsize, ssha, rsha, offset, count, *lens = HEAD.unpack_from(data, 0)
    if magic != MAGIC or ver != VERSION:
        sys.exit(f"not a version {VERSION} car patch: {magic!r} v{ver}")
    pos, strings = HEAD.size, []
    for n in lens:
        strings.append(data[pos:pos + n].decode())
        pos += n
    ranges = []
    for _ in range(count):
        off, length, stored = RANGE.unpack_from(data, pos)
        pos += RANGE.size
        ranges.append((off, length, data[pos:pos + stored]))
        pos += stored
    if pos != len(data):
        sys.exit(f"car patch has {len(data) - pos} bytes past its last range")
    meta = dict(stock_size=ssize, result_size=rsize, stock_sha256=ssha.hex(), result_sha256=rsha.hex(),
                offset=offset, app0_path=strings[0], container=strings[1], car=strings[2], donor=strings[3],
                title_id=strings[4], game_version=strings[5])
    return meta, ranges


def apply(patch, stock, out):
    meta, ranges = read(patch)
    if Path(stock).stat().st_size != meta["stock_size"]:
        sys.exit("stock archive has the wrong size")
    if sha256(stock).hex() != meta["stock_sha256"]:
        sys.exit("stock archive sha256 does not match the patch")
    tmp = Path(str(out) + ".tmp")
    with open(stock, "rb") as src, open(tmp, "wb") as dst:
        while b := src.read(CHUNK):
            dst.write(b)
        dst.truncate(meta["result_size"])
        last = 0
        for off, length, stored in ranges:
            if off < last or off + length > meta["result_size"]:
                sys.exit(f"bad range {off:,} +{length:,}")
            data = zlib.decompress(stored) if len(stored) < length else stored
            if len(data) != length:
                sys.exit(f"range {off:,}: {len(data)} bytes, expected {length}")
            dst.seek(off)
            dst.write(data)
            last = off + length
    if sha256(tmp).hex() != meta["result_sha256"]:
        tmp.unlink()
        sys.exit("result sha256 does not match the patch: nothing written")
    tmp.replace(out)
    print(f"applied {len(ranges):,} ranges -> {out}: result sha256 matches")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["make", "apply", "info"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--donor", default="coquette_hatch")
    ap.add_argument("--build")
    ap.add_argument("--stock")
    ap.add_argument("--car")
    ap.add_argument("--out")
    a = ap.parse_args()
    if a.cmd == "make":
        prof = json.loads((ROOT / "tools/import/profiles" / f"{a.donor}.json").read_text(encoding="utf-8"))
        name = prof["archive"]["name"]
        car = a.car or (a.args[0] if a.args else None)
        if not car:
            sys.exit("make: give the car name")
        build = a.build or ROOT / "game/custom" / car / "out" / a.donor / name
        stock = a.stock or ROOT / "game/donor" / Path(name).stem / name
        out = a.out or ROOT / "game/custom" / car / f"{car}.vmpatch"
        make(build, stock, prof, car, a.donor, out)
    elif a.cmd == "apply":
        if len(a.args) != 3:
            sys.exit("apply <patch> <stock.rpf> <out.rpf>")
        apply(*a.args)
    else:
        meta, ranges = read(a.args[0])
        print(json.dumps(meta, indent=2))
        print(f"{len(ranges):,} ranges, {sum(r[1] for r in ranges):,} bytes")


if __name__ == "__main__":
    main()
