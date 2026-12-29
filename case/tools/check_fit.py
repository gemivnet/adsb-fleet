#!/usr/bin/env python3
"""Check that nothing in the assembled node occupies the same space.

    check_fit.py MESH_DIR     MESH_DIR holds one STL per part (see build.sh)

Every pair of parts and every cable is intersected. Pairs in JOINED touch on
purpose (a plug in its socket, a lead in its own plug); anything else fails.
"""
import itertools
import pathlib
import sys

import numpy as np
import trimesh

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import gen_cables  # noqa: E402

LIMIT = 1.0     # mm3
JOINED = {      # pair: largest overlap allowed, mm3
    ("filter", "pigtail978"): 260, ("filter", "stick978"): 260, ("pigtail1090", "stick1090"): 260,
    ("stick1090", "usb1090"): 70, ("stick978", "usb978"): 70,
    ("hardware", "body"): 6,            # the 0.2 mm skin over the Pi nut pockets
    ("hardware", "microusb"): 40,       # screws through the ears
    ("microusb", "w_power"): 90, ("pigtail1090", "w_sma1090"): 40, ("pigtail978", "w_sma978"): 40,
    ("usb1090", "w_usb1090"): 120, ("usb978", "w_usb978"): 120, ("usbfan", "w_fan"): 40, ("fan", "w_fan"): 40}


def lead(points, dia):
    c = points[::2] if len(points) % 2 else np.vstack([points[::2], points[-1:]])
    parts = []
    for p, q in zip(c[:-1], c[1:]):
        h = np.linalg.norm(q - p)
        m = trimesh.creation.capsule(h, dia / 2, count=[8, 8])
        m.apply_transform(trimesh.geometry.align_vectors([0, 0, 1], (q - p) / h))
        m.apply_translation(p)
        parts.append(m)
    return trimesh.boolean.union(parts, engine="manifold")


def main(folder):
    parts = {f.stem.removeprefix("raw_").removeprefix("c_"): trimesh.load(f)
             for f in sorted(pathlib.Path(folder).glob("*.stl"))}
    for name, (c, _k, dia, _bend, _want) in gen_cables.build().items():
        parts["w_" + name] = lead(c, dia)
    bad = tested = 0
    for a, b in itertools.combinations(parts, 2):
        A, B = parts[a], parts[b]
        tested += 1
        if (A.bounds[0] > B.bounds[1]).any() or (B.bounds[0] > A.bounds[1]).any():
            continue
        hit = trimesh.boolean.intersection([A, B], engine="manifold")
        vol = abs(hit.volume) if len(hit.faces) else 0
        allowed = JOINED.get((a, b), JOINED.get((b, a), LIMIT))
        if vol > allowed:
            bad += 1
            print("CLASH %s / %s: %.0f mm3 at %s" % (a, b, vol, hit.bounds.round(0).tolist()))
    print("%d parts, %d pairs checked, %d clashes" % (len(parts), tested, bad))
    return bad


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1]) else 0)
