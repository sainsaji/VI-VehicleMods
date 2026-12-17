#!/usr/bin/env python3
"""Move a donor car's lamp glow points (coronas) and registry box to a new body.

  python tools/import/coronas.py <registry.resource.xml> <hi fragment hash> <stock raw> <lamps.npz> \
      <drawable min x,y,z> <drawable max x,y,z> <out.xml> [--report]

The archive's registry (`rpf9 export --kind resource`) holds, per renderable, `coronaPositions`
(model space; w is a phase or size, kept) and `coronaLUT` (lamp bone hash -> count << 16 | first, plus
flags above bit 32). Each corona keeps its order and count (the LUT stays as it is):

- front lamps (headlight_*, drlight_*, indicator_*f) of one side: the box of the stock front lamp
  geometry of that side maps onto the box of the new lamps' front vertices of that side;
- rear lamps (taillight, brakelight, reversinglight, indicator_*r, and the middle ones: bootlight_m,
  brakelight_m) likewise with the rear box, the middle ones with both sides' box;
- then each point goes to the nearest new lamp vertex of its end and side (on the emitter);
- plate and interior lights stay.

`boundingBox` becomes the new drawable box with the stock margins (registry box minus stock drawable
box: the wheels) kept. Writes the whole XML with only that renderable changed.
"""
import re
import sys
import xml.etree.ElementTree as ET

import numpy as np

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "research"))
import vehfmt  # noqa: E402

FRONT = ("headlight", "drlight", "indicator_lf", "indicator_rf")
REAR = ("taillight", "brakelight", "reversinglight", "indicator_lr", "indicator_rr", "bootlight")


def end_of(name):
    if name.startswith(FRONT):
        return "f"
    if name.startswith(REAR):
        return "r"
    return None


def side_of(name, x):
    if name.endswith(("_m", "_m_glass")):
        return "m"
    return "l" if x < 0 else "r"


def main():
    xml_in, frag, stock_raw, lamps, dmin, dmax, out = sys.argv[1:8]
    dmin, dmax = np.array([float(v) for v in dmin.split(",")]), np.array([float(v) for v in dmax.split(",")])
    frag_dec = str(int(frag.replace("hash_", ""), 16))
    text = open(xml_in, encoding="utf-8").read()
    root = ET.fromstring(text.encode())
    item = next(i for i in root.iter("Item") if i.get("type") == "CVehicleModResourceData"
                and frag_dec in [x.get("value") for x in i.find("renderable/lods")])

    stock = vehfmt.load(stock_raw)
    by_hash = {b.hash: b.name for b in stock.bones}
    names = [b.name for b in stock.bones]
    # stock lamp geometry per (end, side)
    sp = {}
    for m in stock.models:
        for g in m.geometries:
            j = g.joints()
            if j is None or g.count < 4:
                continue
            P = g.positions()
            for b in set(j[:, 0].tolist()):
                e = end_of(names[b])
                if e:
                    Q = P[j[:, 0] == b]
                    sp.setdefault((e, side_of(names[b], Q[:, 0].mean())), []).append(Q)
    sp = {k: np.vstack(v) for k, v in sp.items()}
    for e in "fr":
        sp[(e, "m")] = np.vstack([sp[k] for k in ((e, "l"), (e, "r"), (e, "m")) if k in sp])

    # new lamp vertices per (end, side), from the lamp group's bone tags
    d = np.load(lamps)
    pos, tag, tags = d["pos"].astype(np.float64), d["tag"], [str(t) for t in d["tags"]]
    npts = {}
    for ti, t in enumerate(tags):
        bone = t.partition("@b.")[2]
        e = end_of(bone)
        if not e:
            continue
        Q = pos[tag == ti]
        for s in ("l", "r"):
            sel = Q[:, 0] < 0 if s == "l" else Q[:, 0] >= 0
            if sel.any():
                npts.setdefault((e, s), []).append(Q[sel])
    npts = {k: np.vstack(v) for k, v in npts.items()}
    for e in "fr":
        both = [npts[k] for k in ((e, "l"), (e, "r")) if k in npts]
        if both:
            npts[(e, "m")] = np.vstack(both)

    cp = item.find("coronaPositions")
    pts = np.array([[float(x.get(k)) for k in "xyz"] for x in cp])
    lut = list(item.find("coronaLUT"))
    moved = 0
    for k, v in zip(lut[0::2], lut[1::2]):
        bone = by_hash.get(int(k.text[5:], 16), k.text)
        val = int(v.get("value"))
        first, cnt = val & 0xFFFF, (val >> 16) & 0xFFFF
        e = end_of(bone)
        if not e:
            print(f"  {bone:20s} {cnt:3d} kept")
            continue
        s = side_of(bone, pts[first:first + cnt, 0].mean())
        if (e, s) not in sp or (e, s) not in npts:
            print(f"  {bone:20s} {cnt:3d} kept (no lamp at {e}{s})")
            continue
        a, b = sp[(e, s)], npts[(e, s)]
        alo, ahi, blo, bhi = a.min(0), a.max(0), b.min(0), b.max(0)
        p = pts[first:first + cnt]
        q = blo + (p - alo) / np.maximum(ahi - alo, 1e-6) * (bhi - blo)
        near = b[np.argmin(((q[:, None, :] - b[None, :, :]) ** 2).sum(-1), axis=1)]
        print(f"  {bone:20s} {cnt:3d} {p.mean(0).round(2)} -> {near.mean(0).round(2)}")
        pts[first:first + cnt] = near
        moved += cnt

    bb = item.find("boundingBox")
    smin = np.array([float(bb.find("min").get(k)) for k in "xyz"])
    smax = np.array([float(bb.find("max").get(k)) for k in "xyz"])
    nmin = dmin + (smin - np.array(stock.box[0]))
    nmax = dmax + (smax - np.array(stock.box[1]))
    print(f"  boundingBox {smin.round(3)}..{smax.round(3)} -> {nmin.round(3)}..{nmax.round(3)}")

    # write back into the original text: only this item's numbers change, the rest stays byte for byte
    start = text.index(f'<Item value="{frag_dec}"/>')
    a = text.rindex('<Item type="CVehicleModResourceData">', 0, start)
    b = text.index("</coronaLUT>", start)
    seg = text[a:b]
    it = iter(pts)

    def corona(mm):
        x, y, z = map(float, next(it))
        return f'<Item x="{x!r}" y="{y!r}" z="{z!r}" w="{mm.group(1)}"/>'

    cs, ce = seg.index("<coronaPositions>"), seg.index("</coronaPositions>")
    body = re.sub(r'<Item x="[^"]*" y="[^"]*" z="[^"]*" w="([^"]*)"/>', corona, seg[cs:ce])
    seg = seg[:cs] + body + seg[ce:]
    for tagname, vals in (("min", nmin), ("max", nmax)):
        seg = re.sub(rf'<{tagname} x="[^"]*" y="[^"]*" z="[^"]*"',
                     f'<{tagname} x="{float(vals[0])!r}" y="{float(vals[1])!r}" z="{float(vals[2])!r}"', seg, count=1)
    open(out, "w", encoding="utf-8", newline="").write(text[:a] + seg + text[b:])
    print(f"{moved} of {len(pts)} coronas moved -> {out}")


if __name__ == "__main__":
    main()
