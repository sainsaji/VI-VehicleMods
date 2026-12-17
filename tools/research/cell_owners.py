#!/usr/bin/env python3
"""For each moving part of a built car: how many of its cell-form vertices sit in cells its own part owns
(in the stock donor), in body cells, or in other parts' cells; plus bone-form counts.

    python tools/research/cell_owners.py <raw built> <raw stock donor>
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "import"))
import vehfmt  # noqa: E402
from skin_census import vertex_bones  # noqa: E402
from fix_cells import cell_owners, part  # noqa: E402


def census(car, owners):
    out = defaultdict(Counter)
    for m in car.models:
        if m.level:
            continue
        for g in m.geometries:
            c, vb = g.ch33(), vertex_bones(car, m, g)
            if c is None or vb is None or c.shape[1] != 4:
                continue
            for i in range(g.count):
                names = {car.bone_name(b) for b in vb[i]}
                mine = {part(n) for n in names} - {None}
                key = "/".join(sorted(mine)) or "body"
                if c[i, 0] & 0x8000:
                    out[key]["bone-form"] += 1
                    continue
                o = owners.get(int(c[i, 0]))
                op = part(o) if o else None
                if o is None:
                    out[key]["unknown cell"] += 1
                elif (op or "body") == key or (op and op in mine):
                    out[key]["own cells"] += 1
                elif op is None:
                    out[key]["body cells"] += 1
                else:
                    out[key][f"{op} cells"] += 1
    return out


def main():
    built, donor = vehfmt.load(sys.argv[1]), vehfmt.load(sys.argv[2])
    owners = cell_owners(donor)
    for name, car in (("stock", donor), ("built", built)):
        print(f"== {name}")
        for k, cnt in sorted(census(car, owners).items()):
            if k.startswith(("door", "bonnet", "boot", "windscreen", "window")):
                print(f"  {k:16s} {dict(cnt)}")


if __name__ == "__main__":
    main()
