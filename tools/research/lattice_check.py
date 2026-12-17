#!/usr/bin/env python3
"""Offline check: every vertex of an opening part that owns damage cells in the stock donor (bonnet, boot,
doors, ...) lies within LIMIT of that part's own cell lattice (fitted from the donor by cell_fit.py).

The lattice is the game's, not ours (vehicle-format.md section 6): a vertex past it can only be clamped
into a cell, and the bonnet whose front reached 22 cm past the Coquette's tore and twisted when opened
in game (20261217_123744/_123748). Prints per part the count past LIMIT and the worst distance.

    python tools/research/lattice_check.py <built raw export> <stock donor raw export> [--limit 0.02] [--strict]
Report only (WARN); with --strict, exit status 1 when a part has a vertex past the limit."""
import collections
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "import"))
import fix_cells  # noqa: E402
import vehfmt  # noqa: E402
from cell_fit import weights  # noqa: E402
from skin_census import vertex_bones  # noqa: E402

LIMIT = 0.02


def invert_many(X, P, iters=10):
    """fix_cells.invert for many points at once: distance from each point to the cell (clamped uvw)."""
    X = np.asarray(X, np.float64)
    u = np.full((len(P), 3), 0.5)
    for _ in range(iters):
        q = weights(u) @ X
        J = np.empty((len(P), 3, 3))
        for a in range(3):
            d = np.zeros(3); d[a] = 1e-4
            J[:, :, a] = (weights(u + d) @ X - q) / 1e-4
        ok = np.abs(np.linalg.det(J)) > 1e-12
        step = np.zeros_like(u)
        step[ok] = np.linalg.solve(J[ok], (P - q)[ok][..., None])[..., 0]
        u = np.clip(u + step, -0.5, 1.5)
    c = np.clip(u, 0, 1)
    return np.linalg.norm(weights(c) @ X - P, axis=1)


def lattice_distance(P, cells):
    P = np.asarray(P, np.float64)
    best = np.full(len(P), np.inf)
    for _, X in cells:
        best = np.minimum(best, invert_many(X, P))
    return best


def main():
    built, donor = vehfmt.load(sys.argv[1]), vehfmt.load(sys.argv[2])
    limit = float(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else LIMIT
    parts = fix_cells.own_cells(donor, fix_cells.cell_owners(donor))
    pts = collections.defaultdict(list)
    for m in built.models:
        if m.level:
            continue
        for g in m.geometries:
            vb = vertex_bones(built, m, g)
            if vb is None:
                continue
            P = g.positions()
            for i in range(g.count):
                if len(vb[i]) == 1:
                    prt = fix_cells.own_part(built.bone_name(next(iter(vb[i]))))
                    if prt in parts:
                        pts[prt].append(P[i])
    fails = 0
    for prt in sorted(pts):
        d = lattice_distance(np.array(pts[prt]), parts[prt])
        n = int((d > limit).sum())
        fails += n > 0
        print(f"{'over' if n else 'ok  '} lattice {prt}: {len(d)} vertices, {n} past {limit * 100:.0f} cm "
              f"(max {d.max() * 100:.1f} cm)")
    strict = "--strict" in sys.argv
    print("lattice:", "PASS" if not fails else f"{'FAIL' if strict else 'WARN'} in {fails} parts")
    sys.exit(1 if fails and strict else 0)


if __name__ == "__main__":
    main()
