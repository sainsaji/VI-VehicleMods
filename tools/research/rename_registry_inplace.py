#!/usr/bin/env python3
"""Rename a car in a vehicle archive's registry, in place (same size, table untouched).

The registry (`hash_9191815442ab1459`, CVehicleResourceData + CVehicleModResourceData per car) is stored
uncompressed in the PS5 vehicle archives (stored == real), so the car's 64-bit name hash can be swapped
inside the entry's bytes without changing its size or the signed table. LOD names (fragments such as
`italirsx_hi`) are separate hashes and stay, so the renamed car keeps the old car's models.

  python tools/research/rename_registry_inplace.py <in.rpf> <list.json> <out.rpf> italirsx vimod590

list.json is `openrage rpf9 list --json` of a stock copy of the same archive (entry starts and sizes).
"""
import json
import shutil
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gta6hash import hash64  # noqa: E402

REGISTRY = "0x9191815442ab1459"

src, listing, dst, old, new = sys.argv[1:6]
rows = [r for r in json.load(open(listing, encoding="utf-8")) if r["hash"] == REGISTRY]
if len(rows) != 1 or rows[0]["stored"] != rows[0]["real"]:
    sys.exit(f"registry entry not found once, or stored compressed: {rows}")
start, size = rows[0]["start"], rows[0]["stored"]
data = bytearray(Path(src).read_bytes())
body = bytes(data[start:start + size])
po, pn = struct.pack("<Q", hash64(old)), struct.pack("<Q", hash64(new))
if pn in body:
    sys.exit(f"{new} is already in the registry")
n = body.count(po)
if n == 0:
    sys.exit(f"{old} (0x{hash64(old):016X}) is not in the registry")
data[start:start + size] = body.replace(po, pn)
if Path(dst).resolve() != Path(src).resolve():
    shutil.copyfile(src, dst)
with open(dst, "r+b") as f:
    f.seek(start)
    f.write(data[start:start + size])
print(f"{old} 0x{hash64(old):016X} -> {new} 0x{hash64(new):016X}: {n} uses in the registry "
      f"(entry at {start:,}, {size:,} bytes); {dst} {len(data):,} bytes")
