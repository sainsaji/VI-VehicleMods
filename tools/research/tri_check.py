#!/usr/bin/env python3
"""Offline triangle check of a built car: what the archive holds is the geometry the groups asked for.

    python tools/research/tri_check.py <built raw export> <groups dir> <profile.json> [--key model_transplant]

For every slot a `put=<m>.<p>:<group>` rule fills, the built primitive's triangles (decoded from the
raw sections by vehfmt, which reads the meshlets and quantised positions itself) must be the group's
triangles: each corner within 2 mm of a group corner (the position quantum is far below that), and
the same corners joined. A triangle the group does not hold, or one missing, fails the check: the transplant, the
packing or a pointer went wrong. Also fails on any edge over 0.8 m, and reports slivers (longest edge
over 0.3 m, under 2 mm wide) with how many of them the group itself already has (source detail).
Exit status 1 when a check fails.
"""
import json
import os
import sys

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vehfmt  # noqa: E402

MAX_EDGE = 0.8
TOL = 0.002


def unmatched(AP, AT, BP, BT, k=8):
    """How many triangles of A have no triangle of B with every corner within TOL of one of theirs."""
    A, B = AP[AT], BP[BT]                                # (n, 3, 3)
    _, cand = cKDTree(B.mean(1)).query(A.mean(1), k=min(k, len(B)))
    cand = cand.reshape(len(A), -1)
    C = B[cand]                                          # (n, k, 3, 3)
    d = np.linalg.norm(A[:, None, :, None, :] - C[:, :, None, :, :], axis=-1)   # (n, k, 3a, 3b)
    ok = (d.min(3) <= TOL).all(2) & (d.min(2) <= TOL).all(2)
    return int((~ok.any(1)).sum())


def slivers(P, T):
    a, b, c = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    e = np.stack([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)], 1)
    L = e.max(1)
    w = np.linalg.norm(np.cross(b - a, c - a), axis=1) / np.maximum(L, 1e-9)
    return L, (L > 0.3) & (w < 0.002)


def main():
    raw, groups, prof_path = sys.argv[1:4]
    key = sys.argv[sys.argv.index("--key") + 1] if "--key" in sys.argv else "model_transplant"
    prof = json.load(open(prof_path))
    rules = prof.get(key) or prof["transplant"]
    slots = {}
    for r in rules:
        if r.startswith("put="):
            where, grp = r[4:].split(":")
            slots[tuple(map(int, where.split(".")))] = grp
    car = vehfmt.load(raw)
    geos = {(m.index, g.index): g for m in car.models if m.level == 0 for g in m.geometries}
    fails = 0
    for (mi, pi), grp in sorted(slots.items()):
        g = geos.get((mi, pi))
        path = os.path.join(groups, grp + ".npz")
        if g is not None and not os.path.exists(path) and len(g.triangles) <= 1:
            # the car has nothing for this group (no badge, say): transplant_groups left the slot empty
            print(f"ok   {mi}.{pi} {grp}: no group, slot empty ({len(g.triangles)} triangles)")
            continue
        if g is None or not os.path.exists(path):
            print(f"FAIL {mi}.{pi} {grp}: {'no such geometry' if g is None else 'no group file'}")
            fails += 1
            continue
        d = np.load(path)
        GP, GT = d["pos"].astype(np.float64), d["idx"].astype(np.int64)
        BP, BT = g.positions(), g.triangles
        L, sl = slivers(BP, BT)
        _, gsl = slivers(GP, GT)
        far = int((cKDTree(GP).query(BP)[0] > TOL).sum())   # built corners no group corner explains
        extra, missing = unmatched(BP, BT, GP, GT), unmatched(GP, GT, BP, BT)
        allowed = 0
        bad = far > 0 or extra > allowed or missing > allowed or (L > MAX_EDGE).any()
        fails += bad
        print(f"{'FAIL' if bad else 'ok  '} {mi}.{pi} {grp}: {len(BT)} triangles (group {len(GT)}), "
              f"{far} corners off, {extra} not in the group, {missing} missing, longest edge {L.max():.2f} m, "
              f"slivers {int(sl.sum())} (group {int(gsl.sum())})")
    print("triangle check:", "PASS" if not fails else f"FAIL in {fails} slots")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
