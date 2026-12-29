#!/usr/bin/env python3
"""Route the cables: writes ../cables.scad with one smooth centre line per lead.

Each route has a slack parameter that is solved so the drawn lead is as long as
the real one. Prints length and tightest bend, and fails on a bend a real lead
would not take. Coordinates are those of node_case.scad.
"""
import multiprocessing
import pathlib
import sys

import numpy as np
from scipy.interpolate import make_interp_spline
from scipy.optimize import brentq

USB_F_L = 36        # moulded female end of the USB extension
SZ = 16             # stick centre line, height
X9, Y9 = 100, 48.4   # 978 stick: antenna end, centre line
X1, Y1 = 94.5, -50.4
U9, U1 = X9 + 94 + USB_F_L, X1 + 94 + USB_F_L   # where the USB leads leave their sockets
L, W2, H = 245.5, 58.7, 40.5
PX, PY, PZ = 87, 4, 5.6                         # Pi: board edge, offset, top of board
FX, FY = 112, -1.9                              # fan centre
JY, JZ = 25, 10.6   # panel jacks
IZ = 30.9           # power inlet


def curve(pts, n=90):
    p = np.array(pts, float)
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1) ** 0.5)]
    d0, d1 = p[1] - p[0], p[-1] - p[-2]
    s = make_interp_spline(t, p, k=3, bc_type=(
        [(1, d0 / (t[1] - t[0]))], [(1, d1 / (t[-1] - t[-2]))]))
    return s(np.linspace(0, t[-1], n))


def length(c):
    return np.linalg.norm(np.diff(c, axis=0), axis=1).sum()


def min_radius(c):
    a, b = c[1:-1] - c[:-2], c[2:] - c[1:-1]
    la, lb = np.linalg.norm(a, axis=1), np.linalg.norm(b, axis=1)
    ang = np.arccos(np.clip((a * b).sum(1) / la / lb, -1, 1))
    return (((la + lb) / 2) / np.maximum(ang, 1e-9)).min()


def usb978(k):
    return [(184, 13.5, 10), (184, 19, 10), (189, 30, 7), (205, 34, 4), (221, 24 - k * .4, 5), (231, 12 - k * .5, 14),
            (236, 12 - k * .5, 28), (237, 28, 33), (237, 42, 26), (U9 + 3, Y9, SZ), (U9, Y9, SZ)]


def usb1090(k):
    return [(184, -3.5, 17.7), (184, -10, 18), (191, -28, 14), (205, -36 + k * .3, 8), (221, -26 + k * .5, 8),
            (229, -14 + k * .5, 18), (233, -20 + k * .4, 30), (236, -38, 32), (236, -48, 24), (U1 + 4, Y1, SZ), (U1, Y1, SZ)]


def sma978(k):
    return [(17, Y9, SZ), (13, Y9, SZ), (6, 38, 20), (12, 26, 28), (28 + k * .5, 18, 30), (42 + k, 20, 22),
            (44 + k, 22, 12), (34, JY, 9), (24, JY, JZ), (17, JY, JZ)]


def sma1090(k):
    return [(83.5, Y1, SZ), (77, Y1, SZ), (63, Y1 + k * .3, SZ + k * .2), (51, -42 + k * .5, SZ + k * .3),
            (39, -30 + k * .2, 12), (24, -JY, JZ), (17, -JY, JZ)]


def power(k):
    return [(17, 0, IZ), (24, 0, IZ), (51, 6 + k * .5, 28), (63, 12 + k, 16), (53, 14 + k, 5), (41, 2, 4), (47, -22, 4),
            (63, -44, 5), (81, -54, 7), (93, -55.5, 7), (97.6, -46, 7.1)]


def fan(k):
    return [(208, 23, 17.7), (214, 23, 17.7), (221 + k * .3, 18 - k * .3, 24), (211, 12 - k * .3, 32), (191, 18, 35), (169, 30, 35), (154, 33, 35)]


LEADS = {   # name: (route, wire length without the moulded ends, wire diameter, tightest bend allowed)
    "usb978": (usb978, 145, 5, 8.5), "usb1090": (usb1090, 145, 5, 8.5),
    "sma978": (sma978, 110, 2.5, 12),
    "sma1090": (sma1090, 110, 2.5, 13), "power": (power, 190, 4, 5), "fan": (fan, 85, 3, 4)}


# Space the leads must stay out of: (x0, x1, y0, y1, z0, z1)
BLOCKS = [
    (PX, 174, PY - 28, PY + 28, 0, 15), (156, 175, PY - 28, PY + 28, 0, 22),      # Pi, its sockets
    (FX - 40.5, FX + 40.5, FY - 40, FY + 40, 12, H),                             # fan
    (174, 209, 15, 31, 13.5, 22), (174, 195, -4, 14, 5.6, 22),   # USB plugs
    (104, 172, -57, -43.5, 0, 33), (172, 189, -53, -47.8, 9, 23), (188, U1, -55.2, -45.6, 6.5, 25.5), (83, 105, -55, -45.8, 11.4, 21),                 # 1090 stick, its antenna plug
    (109, 178, 41.5, 55, 0, 33), (177, 195, 45.8, 51, 9, 23), (193, U9, 43.6, 53.2, 6.5, 25.5), (33, 110, 38.4, 58.4, 6, 26), (17, 35, 43.8, 53, 11.4, 21),    # 978 stick, filter, plug
    (0, 10, JY - 11, JY + 11, 0, 21.5), (0, 10, -JY - 11, -JY + 11, 0, 21.5),    # panel jacks
    (0, 18, -5.2, 5.2, 27, 35), (0, 5, -13, 13, 27, 35), (0, 9, 19, 27, 27, 35), (0, 9, -27, -19, 27, 35),   # power inlet
    (46, 58, 48, W2, 32.5, H), (189, 201, 48, W2, 32.5, H), (46, 58, -W2, -48, 32.5, H), (189, 201, -W2, -48, 32.5, H),   # lid blocks
    (107, 123, -43.5, -40, 0, 13), (153, 169, -43.5, -40, 0, 13), (111, 127, 38, 41.5, 0, 13), (157, 173, 38, 41.5, 0, 13)]   # stick supports
BOX = np.array([[0, -W2, 0], [L, W2, H]], float)


def resample(c, n):
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    t = np.linspace(0, d[-1], n)
    return np.stack([np.interp(t, d, c[:, i]) for i in range(3)], 1)


def relax(c, want, dia):
    """Let the lead spring open: straighten bends, keep length, stay out of parts.
    Coarse to fine, so that long bends settle as well as short ones."""
    ta, tb = c[1] - c[0], c[-1] - c[-2]
    ta, tb = ta / np.linalg.norm(ta), tb / np.linalg.norm(tb)
    start, end, pad = c[0].copy(), c[-1].copy(), dia / 2 + 0.4
    for spacing, steps in ((6, 1500), (4, 1500), (2.5, 3000)):
        c = settle(c, start, end, ta, tb, pad, want, spacing, steps)
    return c


def settle(c, start, end, ta, tb, pad, want, spacing, steps):
    n = int(want / spacing) + 1
    seg, p = want / (n - 1), resample(c, n)
    hold = 2
    for _step in range(steps):
        lap = np.zeros_like(p)
        lap[1:-1] = (p[:-2] + p[2:]) / 2 - p[1:-1]
        p[1:-1] += 0.35 * (lap[1:-1] - (lap[:-2] + lap[2:]) / 2)
        for _ in range(12):
            for odd in (0, 1):
                d = p[odd + 1::2] - p[odd:-1:2]
                ln = np.linalg.norm(d, axis=1, keepdims=True)
                m = d * (1 - seg / ln) / 2
                p[odd:-1:2] += m
                p[odd + 1::2] -= m
            for q in range(hold):
                p[q], p[-1 - q] = start + ta * seg * q, end - tb * seg * q
        q = p[hold:-hold]
        np.clip(q, BOX[0] + pad, BOX[1] - pad, out=q)
        for b in BLOCKS:
            lo, hi = np.array(b[::2]) - pad, np.array(b[1::2]) + pad
            for i in np.where(((q > lo) & (q < hi)).all(1))[0]:
                gap = np.r_[q[i] - lo, hi - q[i]]
                a = gap.argmin()
                q[i, a % 3] += -gap[a] if a < 3 else gap[a]
    return p


def solve(name):
    route, want, dia, bend = LEADS[name]
    ks = np.linspace(-15, 60, 76)
    ls = np.array([length(curve(route(k))) - want for k in ks])
    i = [j for j in range(75) if ls[j] <= 0 < ls[j + 1]]
    k = brentq(lambda q: length(curve(route(q))) - want, ks[i[0]], ks[i[0] + 1]) if i else ks[np.abs(ls).argmin()]
    return relax(curve(route(k)), want, dia), k, dia, bend, want


def build():
    with multiprocessing.Pool(min(len(LEADS), 6)) as pool:
        return dict(zip(LEADS, pool.map(solve, LEADS)))


if __name__ == "__main__":
    text, bad = "// Generated by tools/gen_cables.py. Do not edit.\nusb_f_l = %d;\n" % USB_F_L, False
    for name, (c, k, dia, bend, want) in build().items():
        r = min_radius(c)
        ok = abs(length(c) - want) < 3 and r >= bend
        bad |= not ok
        print("%-8s length %5.0f mm (want %d)  tightest bend %4.1f mm (limit %g)  %s" %
              (name, length(c), want, r, bend, "" if ok else "<-- BAD"))
        text += "cable_%s = [%s];\n" % (name, ", ".join("[%.1f,%.1f,%.1f]" % tuple(p) for p in c))
    (pathlib.Path(__file__).resolve().parent.parent / "cables.scad").write_text(text)
    sys.exit(bad)
