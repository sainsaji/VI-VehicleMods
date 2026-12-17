#!/usr/bin/env python3
"""Fit the new bonnet and boot to the donor's cells and give the bonnet's underside the trim slot, in the
cut groups.

1. Trim to the donor's outline. The game deforms an opening part by its own damage-cell lattice, which
   comes from the game's data, not from our fragment (vehicle-format.md, section 6). The i8's bonnet
   reaches 21 cm past the front of the Coquette's (y 2.33 against 2.12); fix_cells.py clamped those ~700
   vertices into the nearest bonnet cell, and in game the opened bonnet's tip tore into spikes and its
   front twisted (shots 20261217_123744/_123748), while the offline open render is clean. A triangle with
   a corner more than OUTSIDE from the bonnet lattice now stays on the body (bodyshell, same group).
   The boot gets the same trim (14 hatch vertices were up to 17 cm past its lattice).
2. Underside dark (and 3., below, the top skin turned to face up). The source bonnet is one closed shell in the paint group, so its inner face drew in
   paint (light grey from below). Stock Coquette puts the bonnet's underside in the trim slot (1.1, 882 of
   1,187 bonnet vertices face down there). A paint triangle of the bonnet with bonnet skin above it (a
   vertical ray from its centre hits another bonnet paint triangle more than 3 mm higher) moves to trim_b
   as black@b.bonnet_mesh.

Idempotent: run again on its own output, it changes nothing. Writes the groups in place.

    python tools/import/fit_parts.py <groups dir> <stock donor raw export> [--trim] [--dry]
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research"))
import fix_cells  # noqa: E402
import vehfmt  # noqa: E402
from lattice_check import lattice_distance  # noqa: E402

PARTS = {"bonnet_mesh": "bonnet", "boot_mesh": "boot", "boot": "boot"}  # bone -> lattice part (the Coquette's hatch is on boot)
BONE = "bonnet_mesh"  # the part whose inner faces go to trim_b
OUTSIDE = 0.02  # m from the bonnet lattice (stock: 0.01 mm; 1-2 cm is thinning noise along the edges)
TRIM = "--trim" in sys.argv  # step 1 is off by default: in game (20261217_130631) it left a third of the
# bonnet top and a notch of the hatch on the body, since the i8's top sits over 2 cm off the Coquette's cells
ABOVE = 0.003   # m: skin above a triangle's centre that makes it an inner face


def covered_from_above(c, tris, chunk=256):
    """For each point c, whether some triangle of tris lies over it, more than ABOVE higher."""
    a, b, d = tris[:, 0], tris[:, 1], tris[:, 2]
    v0, v1 = b[:, :2] - a[:, :2], d[:, :2] - a[:, :2]
    den = v0[:, 0] * v1[:, 1] - v0[:, 1] * v1[:, 0]
    ok = np.abs(den) > 1e-12
    out = np.zeros(len(c), bool)
    for s in range(0, len(c), chunk):
        p = c[s:s + chunk, None, :]
        w = p[..., :2] - a[None, :, :2]
        with np.errstate(divide="ignore", invalid="ignore"):
            l1 = (w[..., 0] * v1[None, :, 1] - w[..., 1] * v1[None, :, 0]) / den
            l2 = (v0[None, :, 0] * w[..., 1] - v0[None, :, 1] * w[..., 0]) / den
        inside = ok & (l1 >= 0) & (l2 >= 0) & (l1 + l2 <= 1)
        z = a[None, :, 2] + l1 * (b[None, :, 2] - a[None, :, 2]) + l2 * (d[None, :, 2] - a[None, :, 2])
        out[s:s + chunk] = (inside & (z > p[..., 2] + ABOVE)).any(1)
    return out


def load(path):
    d = np.load(path, allow_pickle=True)
    return {k: d[k] for k in d.files}


def rebuild(g, tri_tag):
    """A group from its own vertices with a new tag name per triangle (corners are copied per tag)."""
    tags = sorted(set(tri_tag))
    pos, nrm, uv, tag, idx = [], [], [], [], []
    base = 0
    for k, name in enumerate(tags):
        sel = np.array([t == name for t in tri_tag])
        if not sel.any():
            continue
        t = g["idx"][sel]
        used, inv = np.unique(t.reshape(-1), return_inverse=True)
        pos.append(g["pos"][used]); nrm.append(g["nrm"][used]); uv.append(g["uv"][used])
        tag.append(np.full(len(used), k, np.uint8)); idx.append(inv.reshape(-1, 3) + base)
        base += len(used)
    return dict(pos=np.concatenate(pos), nrm=np.concatenate(nrm), uv=np.concatenate(uv),
                idx=np.concatenate(idx).astype(np.uint32), tag=np.concatenate(tag), tags=np.array(tags))


def append(g, add):
    """Append group add's triangles (with their tags) to group g."""
    names = list(map(str, g["tags"]))
    remap = []
    for n in map(str, add["tags"]):
        if n not in names:
            names.append(n)
        remap.append(names.index(n))
    n0 = len(g["pos"])
    return dict(pos=np.concatenate([g["pos"], add["pos"]]), nrm=np.concatenate([g["nrm"], add["nrm"]]),
                uv=np.concatenate([g["uv"], add["uv"]]),
                idx=np.concatenate([g["idx"], add["idx"] + n0]).astype(np.uint32),
                tag=np.concatenate([g["tag"], np.array(remap, np.uint8)[add["tag"]]]).astype(np.uint8),
                tags=np.array(names))


def main():
    gdir, donor_raw = Path(sys.argv[1]), sys.argv[2]
    dry = "--dry" in sys.argv
    donor = vehfmt.load(donor_raw)
    lattices = fix_cells.own_cells(donor, fix_cells.cell_owners(donor))
    groups = {p.stem: load(p) for p in sorted(gdir.glob("*.npz"))}
    changed, under = set(), None
    for name, g in groups.items():
        tags = list(map(str, g["tags"]))
        tri_tag = [tags[g["tag"][t[0]]] for t in g["idx"]]
        bone = np.array([t.split("@b.")[1] for t in tri_tag])
        out = np.zeros(len(tri_tag), bool)
        for b, prt in (PARTS.items() if TRIM else ()):
            on = bone == b
            if not on.any() or prt not in lattices:
                continue
            vid = np.unique(g["idx"][on].reshape(-1))
            dist = np.zeros(len(g["pos"]))
            dist[vid] = lattice_distance(g["pos"][vid], lattices[prt])
            past = on & (dist[g["idx"]] > OUTSIDE).any(1)
            out |= past
            print(f"{name}: {b} triangles {on.sum()}, past the {prt} lattice {past.sum()} "
                  f"(vertex distance max {dist.max() * 100:.1f} cm) -> bodyshell")
        for i in np.nonzero(out)[0]:
            tri_tag[i] = tri_tag[i].split("@b.")[0] + "@b.bodyshell"
        inner, flip = np.zeros(len(tri_tag), bool), []
        keep = (bone == BONE) & ~out
        if name == "paint" and keep.any():
            tris = g["pos"].astype(np.float64)[g["idx"][keep]]
            inner[np.nonzero(keep)[0]] = covered_from_above(tris.mean(1), tris)
            print(f"{name}: {BONE} inner faces {inner.sum()} -> trim_b")
            # 3. the middle of the top skin faces down in the source (0.74 m2 down against 0.45 up): drawn
            # dark when shut (recordings 20261217_1036*: dark centre, grey sides) and light when open. A top
            # triangle (no bonnet paint above it) that faces down is turned over, on its own corner copies.
            top = np.nonzero(keep & ~inner)[0]
            tp = g["pos"].astype(np.float64)[g["idx"][top]]
            gn = np.cross(tp[:, 1] - tp[:, 0], tp[:, 2] - tp[:, 0])
            gn /= np.linalg.norm(gn, axis=1, keepdims=True) + 1e-12
            flip = top[gn[:, 2] < -0.3]
            if len(flip):
                g = dict(g)
                n0 = len(g["pos"])
                corners = g["idx"][flip].reshape(-1)
                g["pos"] = np.concatenate([g["pos"], g["pos"][corners]])
                g["nrm"] = np.concatenate([g["nrm"], -g["nrm"][corners]])
                g["uv"] = np.concatenate([g["uv"], g["uv"][corners]])
                g["tag"] = np.concatenate([g["tag"], g["tag"][corners]])
                new = (n0 + np.arange(len(corners))).reshape(-1, 3)
                g["idx"] = g["idx"].copy()
                g["idx"][flip] = new[:, [0, 2, 1]]
            print(f"{name}: {BONE} top faces turned up {len(flip)}")
        if out.any() or inner.any() or len(flip):
            if inner.any():
                sub = dict(g); sub["idx"] = g["idx"][inner]
                under = rebuild(sub, ["black@b." + BONE] * int(inner.sum()))
                g = dict(g); g["idx"] = g["idx"][~inner]
                tri_tag = [t for t, x in zip(tri_tag, inner) if not x]
            groups[name] = rebuild(g, tri_tag)
            changed.add(name)
    if under is not None:
        groups["trim_b"] = append(groups["trim_b"], under)
        changed.add("trim_b")
    if dry:
        print("dry run: nothing written")
        return
    for name in sorted(changed):
        np.savez(gdir / f"{name}.npz", **groups[name])
        print(f"wrote {gdir / name}.npz: {len(groups[name]['pos'])} vertices, {len(groups[name]['idx'])} triangles")


if __name__ == "__main__":
    main()
