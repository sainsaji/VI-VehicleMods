#!/usr/bin/env python3
"""Give an existing car's definition a new name, in place, at the same size (Part 2, step 2).

  python tools/research/rename_car_inplace.py <vehicle_metadata.rpf> <list.json> <old> <new> <out.rpf>

On PS5 the car definitions sit in the `lights_and_vehicleinfo` pack (entry 0x6C515F365F7BDF08), which
is stored uncompressed: unlike the Xbox route (recompress the pack and pad it to its stored size) there is
no slack to add a car. What can change without touching the archive's signed table is the bytes of an
entry. So a car whose definition we can spare is renamed: every 64-bit name hash h64(old) and the
NUL-terminated name in the pack, and the name in the definition index (entry 0xFBDBCF412C1E487F:
InfoFiles, folder and lights lists). The 32-bit joaat(old) stays, so handling and audio stay the old
car's. Names must have the same length. `list.json` is `openrage-cli rpf9 list --json` of the archive.

Checks: the output has the input's size; every changed byte lies inside those two entries; the
counts of replaced values are printed. Nothing is written to the console.
"""
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gta6hash  # noqa: E402

PACK = "0x6c515f365f7bdf08"       # lights_and_vehicleinfo
INDEX = "0xfbdbcf412c1e487f"      # CDefinitionFileContent: InfoFiles, folders, lights lists


def spans(rows):
    """{hash: (start, end)} of each entry's bytes, end = the next entry's start."""
    starts = sorted({r["start"] for r in rows})
    nxt = {s: starts[i + 1] if i + 1 < len(starts) else None for i, s in enumerate(starts)}
    return {r["hash"].lower(): (r["start"], nxt[r["start"]]) for r in rows}


def replace_all(buf, old, new, boundary=False):
    """Replace every occurrence; with boundary, only where the byte before is not part of a name
    (the index's strings follow a flag byte such as 0x84, not a NUL)."""
    n, i = 0, buf.find(old)
    while i >= 0:
        prev = buf[i - 1:i]
        if not boundary or not (prev.isalnum() or prev == b"_"):
            buf[i:i + len(old)] = new
            n += 1
        i = buf.find(old, i + len(new))
    return n


def main():
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    src, listing, old, new, out = sys.argv[1:]
    if len(old) != len(new):
        sys.exit("the names must have the same length")
    data = bytearray(Path(src).read_bytes())
    rows = json.loads(Path(listing).read_text())
    sp = spans(rows)
    report = {}
    for key in (PACK, INDEX):
        a, b = sp[key]
        body = data[a:b]
        h_old, h_new = struct.pack("<Q", gta6hash.hash64(old)), struct.pack("<Q", gta6hash.hash64(new))
        if h_new in body:
            sys.exit(f"{new} is in entry {key} already")
        n_hash = replace_all(body, h_old, h_new)
        if key == PACK:
            n_str = replace_all(body, b"\0" + old.encode() + b"\0", b"\0" + new.encode() + b"\0")
        else:
            n_str = replace_all(body, old.encode() + b"\0", new.encode() + b"\0", boundary=True)
        # names in the index may also end a string list with another separator; count leftovers
        left = body.count(old.encode())
        data[a:b] = body
        report[key] = {"start": a, "end": b, "hash64": n_hash, "names": n_str, "other_mentions": left}
    orig = Path(src).read_bytes()
    assert len(orig) == len(data)
    diff = [i for i in range(0, len(data), 1 << 16) if orig[i:i + (1 << 16)] != data[i:i + (1 << 16)]]
    inside = all(any(a <= i < b or a <= i + (1 << 16) - 1 < b or (i <= a < i + (1 << 16)) for a, b in sp.values()
                     if (a, b) in [sp[PACK], sp[INDEX]]) for i in diff)
    first_entry = min(r["start"] for r in rows)
    print(json.dumps({"old": old, "new": new, "h64_old": hex(gta6hash.hash64(old)), "h64_new": hex(gta6hash.hash64(new)),
                      "entries": report, "table_untouched": orig[:first_entry] == bytes(data[:first_entry]),
                      "changed_blocks_inside_entries": inside, "size": len(data)}, indent=2))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_bytes(data)


if __name__ == "__main__":
    main()
