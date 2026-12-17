#!/usr/bin/env python3
"""Fit each damage cell's 8 corners from stock vertices: channel 33 cell form gives (cell, u, v, w) with
u, v, w = lanes 1..3 / 65535, and the vertex's model-space position is known (channel 0). If a cell is a
trilinear box, position = sum over corners of weight(u,v,w) * corner, a linear least-squares problem with
24 unknowns per cell. The residual tells whether the params really are trilinear coordinates in a fixed
lattice, and the corners show the lattice's shape.

    python tools/research/cell_fit.py <raw export> [--cells 136-144] [--json out.json]
"""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vehfmt  # noqa: E402
from skin_census import vertex_bones  # noqa: E402

CORNERS = [(i, j, k) for k in (0, 1) for j in (0, 1) for i in (0, 1)]


def weights(uvw):
    u, v, w = uvw[:, 0], uvw[:, 1], uvw[:, 2]
    cols = []
    for i, j, k in CORNERS:
        cols.append((u if i else 1 - u) * (v if j else 1 - v) * (w if k else 1 - w))
    return np.stack(cols, 1)


def collect(car):
    per = defaultdict(lambda: [[], [], []])
    for m in car.models:
        if m.level:
            continue
        for g in m.geometries:
            c = g.ch33()
            if c is None or c.shape[1] != 4:
                continue
            vb = vertex_bones(car, m, g)
            P = g.positions()
            cf = (c[:, 0] & 0x8000) == 0
            for i in np.nonzero(cf)[0]:
                d = per[int(c[i, 0])]
                d[0].append(P[i]); d[1].append(c[i, 1:] / 65535.0)
                d[2].append(car.bone_name(min(vb[i])) if vb else f"word")
    return per


def fit(per):
    out = {}
    for cell, (P, U, B) in sorted(per.items()):
        P, U = np.array(P), np.array(U)
        if len(P) < 12:
            out[cell] = dict(n=len(P), bones=sorted(set(B)))
            continue
        W = weights(U)
        X, *_ = np.linalg.lstsq(W, P, rcond=None)
        res = np.linalg.norm(W @ X - P, axis=1)
        out[cell] = dict(n=len(P), rms=float(np.sqrt((res ** 2).mean())), max=float(res.max()),
                         corners=X.round(4).tolist(), bones=sorted(set(B)),
                         umin=U.min(0).round(3).tolist(), umax=U.max(0).round(3).tolist())
    return out


def main():
    car = vehfmt.load(sys.argv[1])
    lo, hi = 0, 1 << 15
    if "--cells" in sys.argv:
        a, b = sys.argv[sys.argv.index("--cells") + 1].split("-")
        lo, hi = int(a), int(b)
    res = fit(collect(car))
    for cell, r in res.items():
        if not lo <= cell <= hi:
            continue
        if "rms" in r:
            c = np.array(r["corners"])
            print(f"cell {cell:4d} n={r['n']:5d} rms={r['rms']*1000:7.2f} mm max={r['max']*1000:7.1f} mm "
                  f"box {c.min(0).round(2)}..{c.max(0).round(2)} u {r['umin']}..{r['umax']} {r['bones'][:4]}")
        else:
            print(f"cell {cell:4d} n={r['n']} (too few) {r['bones']}")
    if "--json" in sys.argv:
        json.dump(res, open(sys.argv[sys.argv.index("--json") + 1], "w"))


if __name__ == "__main__":
    main()
