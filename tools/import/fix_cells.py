#!/usr/bin/env python3
"""Free new vertices from the damage cells of the donor's opening parts, in place.

transplant_groups.py gives each new vertex the channel-33 lanes (damage cell and its parameters) of the
nearest stock vertex. A body vertex near the donor's bonnet or boot then lands in a cell that belongs to
that part, and in game it is dragged along when the part opens: on the i8-on-Coquette the front of the
body rose with the bonnet and fans of slabs stood up with the boot (2026-12-17). A vertex in another
part's cell that is itself on that part is fine (test A, 2026-12-09: a cell does not stop a vertex
following its own bone).

Every vertex in cell form whose cell belongs, in the stock donor, to an opening part it is not on takes
the lanes of the nearest stock vertex in a body cell instead (a cell no opening part owns), so it still
crumples with the body. (The first version gave such vertices the bone form; crash damage then tore the
body into shards, since bone-form vertices do not follow the cells around them: 2026-12-17.)

Second pass (2026-12-17, evening): every vertex on a part that owns cells in the stock donor (bonnet,
boot, doors, bumpers, wings, ...) goes into one of that part's own cells, with its exact trilinear
coordinates. Stock does this for every part without exception, and the cells are an exact trilinear
lattice (tools/research/cell_fit.py fits each cell's 8 corners to 0.01 mm). Our builds' doors already
obeyed it and opened cleanly; the bonnet (half its vertices in bumper, wing and body cells) opened as
fanned sheets and the hatch (41% in body cells) as spikes. `--no-own` skips this pass. A vertex past its
part's lattice is clamped into the nearest own cell (stock never uses the bone form on such parts);
`--bone-form-outside` gives it the bone form instead, as the first version of this pass did.

    python tools/import/fix_cells.py <archive> <row start> <raw export of the built car>
        <raw export of the stock donor> [--no-own] [--bone-form-outside]
"""
import collections
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research"))
import vehfmt  # noqa: E402
from cell_fit import collect, fit, weights  # noqa: E402
from skin_census import vertex_bones  # noqa: E402

MOVING = ("bonnet", "boot", "door_", "window_", "windscreen", "hatch")  # parts that open, not ones that only break off


def part(name):
    """The opening part a bone belongs to (bonnet_mesh -> bonnet), or None for the body."""
    name = name.replace("doorcard_", "door_")
    for p in MOVING:
        if name.startswith(p):
            return name.replace("_mesh", "")
    return None


def cell_owners(car):
    """{cell: the bone most stock vertices in that cell are on}."""
    own = collections.defaultdict(collections.Counter)
    for m in car.models:
        if m.level:
            continue
        for g in m.geometries:
            c, vb = g.ch33(), vertex_bones(car, m, g)
            if c is None or vb is None or c.shape[1] != 4:
                continue
            for i in range(g.count):
                if not c[i, 0] & 0x8000:
                    for b in vb[i]:
                        own[int(c[i, 0])][car.bone_name(b)] += 1
    return {cell: cnt.most_common(1)[0][0] for cell, cnt in own.items()}


def body_cells(car, owners):
    """Stock vertices in cell form whose cell no opening part owns: (positions, their 4 lanes)."""
    pos, lanes = [], []
    for m in car.models:
        if m.level:
            continue
        for g in m.geometries:
            c = g.ch33()
            if c is None or c.shape[1] != 4:
                continue
            keep = np.array([not (int(x) & 0x8000) and owners.get(int(x)) is not None and part(owners[int(x)]) is None
                             for x in c[:, 0]])
            if keep.any():
                pos.append(g.positions()[keep])
                lanes.append(c[keep])
    return np.concatenate(pos), np.concatenate(lanes)


BONE_FORM_OUTSIDE = "--bone-form-outside" in sys.argv
OUTSIDE = 0.05  # m: reported; with --bone-form-outside a vertex this far outside takes the bone form
# Stock never gives a vertex of a cell-owning part the bone form (checked on coquette_hi); the build
# with 698 bonnet vertices in bone form showed the opened bonnet as fanned sheets. So by default a
# vertex outside its part's lattice goes into the nearest own cell, its parameters clamped to 0..1.
OWN_PARTS = MOVING + ("bumper_", "wing_")


def own_part(name):
    """The part a bone's vertices must keep their cells in (bonnet_mesh -> bonnet), or None."""
    name = name.replace("doorcard_", "door_")
    for p in OWN_PARTS:
        if name.startswith(p):
            return name.replace("_mesh", "")
    return None


def invert(corners, p, iters=12):
    """Trilinear coordinates (u, v, w) of point p in a cell with these 8 corners (cell_fit order), by
    Newton steps from the centre; returns (clamped uvw, distance from p to the clamped point)."""
    X = np.asarray(corners)
    u = np.full(3, 0.5)
    for _ in range(iters):
        q = weights(u[None])[0] @ X
        J = np.zeros((3, 3))
        for a in range(3):
            d = np.zeros(3); d[a] = 1e-4
            J[:, a] = (weights((u + d)[None])[0] @ X - q) / 1e-4
        try:
            u = u + np.linalg.solve(J, p - q)
        except np.linalg.LinAlgError:
            break
        u = np.clip(u, -0.5, 1.5)
    c = np.clip(u, 0, 1)
    return c, float(np.linalg.norm(weights(c[None])[0] @ X - p))


def own_cells(donor, owners):
    """{part: [(cell, corners)]} from the stock donor's fitted lattice."""
    lattice = fit(collect(donor))
    out = collections.defaultdict(list)
    for cell, owner in owners.items():
        prt = own_part(owner)
        if prt and "corners" in lattice.get(cell, {}):
            out[prt].append((cell, lattice[cell]["corners"]))
    return out


def nearest(points, ref, chunk=512):
    """Index of the nearest ref point for each point (|p|^2 - 2 p.r + |r|^2, float32, in chunks)."""
    ref = ref.astype(np.float32)
    rr = (ref * ref).sum(1)
    out = np.empty(len(points), np.int64)
    for i in range(0, len(points), chunk):
        p = points[i:i + chunk].astype(np.float32)
        out[i:i + chunk] = (rr[None, :] - 2 * p @ ref.T).argmin(1)
    return out


def main():
    archive, start, built_raw, donor_raw = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
    built, donor = vehfmt.load(built_raw), vehfmt.load(donor_raw)
    owners = cell_owners(donor)
    ref_pos, ref_lanes = body_cells(donor, owners)
    with open(archive, "rb") as f:
        f.seek(start + 0x10)
        assert f.read(len(built.v)) == built.v, "archive and export differ"
    phys = start + 0x10 + len(built.v)
    total = 0
    with open(archive, "r+b") as f:
        for m in built.models:
            if m.level:  # only level 0 holds our geometry; the mid model's level 1 is still stock
                continue
            for g in m.geometries:
                if 33 not in g.channels or g.channels[33].size != 8 or g.count < 10:
                    continue
                vb = vertex_bones(built, m, g)
                if vb is None:
                    continue
                c, P = g.ch33().copy(), g.positions()
                bad = []
                for i in range(g.count):
                    if c[i, 0] & 0x8000:
                        continue
                    owner = owners.get(int(c[i, 0]))
                    cell_part = part(owner) if owner else None
                    if cell_part and not any(part(built.bone_name(b)) == cell_part for b in vb[i]):
                        bad.append(i)
                if bad:
                    bad = np.array(bad)
                    c[bad] = ref_lanes[nearest(P[bad], ref_pos)]
                    f.seek(phys + g.data_at + g.channels[33].offset)
                    f.write(c.astype("<u2").tobytes())
                    print(f"M{m.index}g{g.index}: {len(bad)} of {g.count} vertices moved to body cells")
                    total += len(bad)
    print(f"cells: {total} vertices moved out of opening parts' cells")
    if "--no-own" not in sys.argv:
        own_pass(archive, phys, built, donor, owners)


def own_pass(archive, phys, built, donor, owners):
    parts = own_cells(donor, owners)
    total, far, nbone = 0, [], 0
    with open(archive, "r+b") as f:
        for m in built.models:
            if m.level:
                continue
            for g in m.geometries:
                if 33 not in g.channels or g.channels[33].size != 8 or g.count < 10:
                    continue
                vb = vertex_bones(built, m, g)
                if vb is None:
                    continue
                f.seek(phys + g.data_at + g.channels[33].offset)
                c = np.frombuffer(f.read(8 * g.count), "<u2").reshape(-1, 4).astype(np.int64).copy()
                P = g.positions()
                changed = 0
                for i in range(g.count):
                    if len(vb[i]) != 1:
                        continue
                    prt = own_part(built.bone_name(next(iter(vb[i]))))
                    if not prt or prt not in parts:
                        continue
                    best = None
                    for cell, X in parts[prt]:
                        uvw, dist = invert(X, P[i])
                        if best is None or dist < best[2]:
                            best = (cell, uvw, dist)
                            if dist < 1e-4:
                                break
                    if best[2] > OUTSIDE and BONE_FORM_OUTSIDE:  # rigid on its own bone (bone form)
                        b = next(iter(vb[i]))
                        lanes = [0x8000 | b, *np.clip(np.round(P[i] * 8192 + 32768), 0, 65535).astype(int)]
                        nbone += 1
                    else:
                        lanes = [best[0], *np.round(np.clip(best[1], 0, 1) * 65535).astype(int)]
                    if list(c[i]) != lanes:
                        c[i] = lanes
                        changed += 1
                    far.append(best[2])
                if changed:
                    f.seek(phys + g.data_at + g.channels[33].offset)
                    f.write(c.astype("<u2").tobytes())
                    print(f"M{m.index}g{g.index}: {changed} vertices put in their own part's cells")
                    total += changed
    far = np.array(far) if far else np.zeros(1)
    print(f"own cells: {total} vertices changed; outside their part's lattice: median {np.median(far)*1000:.0f} mm, "
          f"p95 {np.percentile(far, 95)*1000:.0f} mm, max {far.max()*1000:.0f} mm, over {OUTSIDE * 100:.0f} cm {(far > OUTSIDE).sum()} (bone form: {nbone})")


if __name__ == "__main__":
    main()
