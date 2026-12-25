#!/usr/bin/env python3
"""Last steps of a build, in place in the patched archive (same size):

- fixed glass: the new window glass on the body bone, so the game's breakable-glass system leaves it
  alone (on window bones it drew huge cracked-glass sheets off the car; findings 2026-12-10);
- damage cells: vertices in a cell of an opening part they are not on get the bone form, so they are
  not dragged along when the bonnet or boot opens (tools/import/fix_cells.py, 2026-12-17);
- seat height: when the new car's roof is lower than the donor's, the seat bones go down by the
  difference, so the driver's head stays inside (no geometry is on those bones);
- rear plate and boot: the donor's plate and the boot's attach points (where the game puts the plate and
  the things carried in the boot) move to the new car's own rear plate (`--anchors <groups>/anchors.json`
  from gta5_car_groups.py), so they do not float behind a shorter car (2026-12-16).

    python tools/import/finish_car.py <archive> <row start> <raw export of the built car>
        <raw export of the donor> [--breakable-glass] [--keep-seats] [--anchors <anchors.json>]
        [--keep-bones a,b,...]
Raw exports: `VIMOD_RAW=1 openrage-cli rpf9 export ...` (our patch 0003).
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "research"))
import vehfmt  # noqa: E402

SEATS = ("seat_dside_f", "seat_pside_f", "seat_dside_r", "seat_pside_r")
MIN_DROP = 0.03   # metres: a roof within 3 cm of the donor's keeps its seats
# Bones at the back that carry no geometry of ours: the plate, its lamps, the boot's lock and the
# boot storage the game fills with props. They move with the plate.
REAR = ("plate_r", "platelight", "platelight_glass", "platelight1", "platelight1_glass", "miscwobble_1")
FRONT = ("plate_f",)
# these follow the plate forward only, at their own height (props carried in the boot stay inside)
REAR_Y = ("boot_lock", "body_storage", "cargo_volume", "fuel_cap", "slipstream_l", "slipstream_r")
MIN_MOVE = 0.03


def world_pos(car, b):
    """A bone's position in the car's frame."""
    import numpy as np
    def rot(q):
        x, y, z, w = q
        return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    chain = []
    while b is not None:
        chain.append(b)
        b = car.bones[b.parent] if b.parent >= 0 else None
    r, t = np.eye(3), np.zeros(3)
    for bb in reversed(chain):
        t = r @ np.array(bb.translation) + t
        r = r @ rot(bb.rotation)
    return t


def plate_moves(built, anchors, keep=()):
    """name=dx,dy,dz moves taking the donor's plate bones to the new car's plates. Bones in `keep` stay:
    bones with a physics part (the Akane's plates and cargo_volume) cannot move, as the part's composite
    matrix would no longer match the bone and openrage refuses the fragment (findings 2026-12-25)."""
    import json
    a = json.load(open(anchors))
    moves = []
    for plate, group in (("plate_r", REAR), ("plate_f", FRONT)):
        if plate not in a or plate not in built.bone_by_name:
            continue
        d = [a[plate][i] - world_pos(built, built.bone_by_name[plate])[i] for i in range(3)]
        d[0] = 0.0  # keep the plate centred
        if max(abs(x) for x in d) < MIN_MOVE:
            continue
        print(f"{plate}: moving by ({d[0]:.3f}, {d[1]:.3f}, {d[2]:.3f}) m to the car's own plate")
        # move only the top of each chain: a child moves with its parent
        names = [n for n in group if n in built.bone_by_name]
        tops = [n for n in names if built.bones[built.bone_by_name[n].parent].name not in names]
        moves += [f"{n}={d[0]:.4f},{d[1]:.4f},{d[2]:.4f}" for n in tops if n not in keep]
        if plate == "plate_r":
            moves += [f"{n}=0,{d[1]:.4f},0" for n in REAR_Y if n in built.bone_by_name and n not in keep]
    return moves


def main():
    anchors = sys.argv[sys.argv.index("--anchors") + 1] if "--anchors" in sys.argv else None
    keep = sys.argv[sys.argv.index("--keep-bones") + 1] if "--keep-bones" in sys.argv else None
    argv = [a for i, a in enumerate(sys.argv) if not (anchors and (a == "--anchors" or a == anchors))
            and not (keep and (a == "--keep-bones" or a == keep))]
    args = [a for a in argv[1:] if not a.startswith("--")]
    archive, start, built_raw, donor_raw = args[0], args[1], args[2], args[3]
    built, donor = vehfmt.load(built_raw), vehfmt.load(donor_raw)
    # before the bone moves: fix_cells checks the archive against this export
    subprocess.run([sys.executable, str(HERE / "fix_cells.py"), archive, start, built_raw, donor_raw], check=True)
    if "--breakable-glass" not in sys.argv:
        subprocess.run([sys.executable, str(HERE / "glass_to_body.py"), archive, archive, start, built_raw],
                       check=True)
    else:
        print("glass: left on the window bones (--breakable-glass)")
    drop = built.box[1][2] - donor.box[1][2]
    print(f"roof: {built.box[1][2]:.3f} m, donor {donor.box[1][2]:.3f} m")
    kept = keep.split(",") if keep else []
    if kept:
        print(f"bones kept in place: {', '.join(kept)}")
    moves = plate_moves(built, anchors, kept) if anchors else []
    if "--keep-seats" in sys.argv or drop > -MIN_DROP:
        print("seats: kept")
    else:
        moves += [f"{b}:{drop:.3f}" for b in SEATS if b in built.bone_by_name]
    if moves:
        subprocess.run([sys.executable, str(HERE / "move_bones.py"), archive, archive, start, built_raw,
                        *moves], check=True)


if __name__ == "__main__":
    main()
