#!/usr/bin/env python3
"""Compare how one moving part is stored in two fragments (stock donor vs our build).

For every level-0 geometry holding vertices of the part's bones: the blend-index form, weights (how many
vertices carry more than one bone), channel-33 forms and cells, the meshlet bone words, and the
triangles that join a part vertex to a non-part vertex.

    python tools/research/part_compare.py <raw A> <raw B> [part prefix, default boot]
"""
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vehfmt  # noqa: E402
from skin_census import FORMS, vertex_bones  # noqa: E402


def report(car, prefix):
    part = {b.index for b in car.bones if b.name.startswith(prefix)}
    print(f"== {car.name} [{car.path[-40:]}]  part bones: {sorted(car.bone_name(b) for b in part)}")
    for m in car.models:
        if m.level:
            continue
        for g in m.geometries:
            vb = vertex_bones(car, m, g)
            words = [ml.bone_word for ml in g.meshlets]
            if vb is None:
                hit = [ml for ml in g.meshlets if ml.bone_word in part]
                if hit:
                    print(f"  M{m.index}g{g.index} {g.shader_hash:08X}: no ch20, {len(hit)} meshlets by word")
                continue
            inpart = np.array([bool(s & part) for s in vb])
            if not inpart.any():
                continue
            mixed = np.array([bool(s & part) and bool(s - part) for s in vb])
            multi = np.array([len(s) > 1 for s in vb])
            c = g.channels[20]
            form = FORMS.get((c.code, c.size), f"{c.code:#x}/{c.size}")
            w = g.weights(16)
            c33 = g.ch33()
            line = (f"  M{m.index}g{g.index} {g.shader_hash:08X} {form:6s} n={g.count} part={int(inpart.sum())}"
                    f" multi-bone={int(multi[inpart].sum())} part+other={int(mixed.sum())}")
            if w is not None:
                pw = w[inpart]
                partial = int(((pw > 0) & (pw < 255)).any(1).sum())
                line += f" partial-weights={partial}"
            print(line)
            if c33 is not None and c33.shape[1] == 4:
                cp = c33[inpart]
                boneform = cp[:, 0] & 0x8000 != 0
                cells = Counter(int(x) for x in cp[~boneform, 0])
                print(f"     ch33: bone-form {int(boneform.sum())}, cell-form {int((~boneform).sum())}, "
                      f"cells {sorted(cells)[:30]}{'...' if len(cells) > 30 else ''}")
            # meshlets touching the part
            vbone = [s for s in vb]
            wc = Counter()
            for ml in g.meshlets:
                bs = set().union(*(vbone[v] for v in ml.vertices))
                if bs & part:
                    kind = ("one" if len(bs) == 1 else "mixed")
                    wd = ml.bone_word
                    wn = "none" if wd is None else ("FFFF" if wd == 0xFFFF else car.bone_name(wd))
                    wc[(kind, wn)] += 1
            print(f"     meshlets: {dict(wc)}")
            # triangles joining part and non-part
            t = g.triangles
            ip = inpart[t]
            cross = int((ip.any(1) & ~ip.all(1)).sum())
            print(f"     triangles: part {int(ip.all(1).sum())}, crossing {cross}")


def main():
    prefix = sys.argv[3] if len(sys.argv) > 3 else "boot"
    for r in sys.argv[1:3]:
        report(vehfmt.load(r), prefix)


if __name__ == "__main__":
    main()
