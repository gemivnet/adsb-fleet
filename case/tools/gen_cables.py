#!/usr/bin/env python3
"""Route the cables: writes ../cables.scad with one smooth centre line per lead.

Each route has a slack parameter that is solved so the drawn lead is as long as
the real one. Prints length and tightest bend, and fails on a bend a real lead
would not take. Coordinates are those of node_case.scad.
"""
import pathlib
import sys

import numpy as np
from scipy.interpolate import make_interp_spline
from scipy.optimize import brentq

USB_F_L = 36        # moulded female end of the USB extension
SY, SZ = 50, 34     # stick centre line
UX = 98 + 95 - 1 + USB_F_L
JY, JZ = 30, 17     # panel jacks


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
    return [(187, 27.5, 12), (188, 37, 12), (202, 47, 12), (220, 40, 10), (228, 30 - k, 13),
            (229, 21 - k, 28), (229, 28 - k * .7, 43), (236, 38, 47), (238, 47, 40), (UX + 3, SY, SZ), (UX, SY, SZ)]


def usb1090(k):
    return [(187, -7.5, 20), (187, -17, 21), (190, -29, 17), (202, -40, 12), (216, -38 + k * .4, 10),
            (222, -28 + k, 17), (222, -23 + k, 30), (226, -30 + k * .7, 45), (235, -40, 48), (238, -48, 40),
            (UX + 3, -SY, SZ), (UX, -SY, SZ)]


def sma978(k):
    return [(15, SY, SZ), (11, SY, SZ), (6, SY - 5, SZ + 8), (16, SY - 12, SZ + 17), (32 + k * .5, SY - 17, SZ + 10),
            (40 + k, 31, 27), (34 + k * .5, JY, JZ + 1), (22, JY, JZ), (17, JY, JZ)]


def sma1090(k):
    return [(87, -SY, SZ), (80, -SY, SZ), (64, -SY + k * .3, SZ + k * .3), (50, -44 + k * .5, 32 + k * .2),
            (40, -36 + k * .2, 20 - k * .2), (24, -JY, JZ), (17, -JY, JZ)]


def power(k):
    return [(17, 0, 44), (26, 0, 44), (48, 6, 40), (62, 12 + k, 28), (54, 16 + k, 12), (38, 8, 7),
            (44, -14, 7), (62, -36, 8), (82, -54, 9), (95, -57.5, 9.2), (100.6, -50, 9.2)]


def fan(k):
    return [(211, 19, 20), (217, 19, 20), (222, 10 - k * .5, 26), (212, -5 - k, 40), (200, 5 - k * .4, 52), (188, 30, 54), (184, 35, 54)]


LEADS = {   # name: (route, wire length without the moulded ends, wire diameter, tightest bend allowed)
    "usb978": (usb978, 145, 5, 7), "usb1090": (usb1090, 145, 5, 7),
    "sma978": (sma978, 110, 2.5, 6),
    "sma1090": (sma1090, 110, 2.5, 6), "power": (power, 190, 4, 5), "fan": (fan, 85, 3, 4)}


# Space the leads must stay out of: (x0, x1, y0, y1, z0, z1)
BLOCKS = [
    (90, 178, -28, 28, 0, 24),                                      # Pi
    (101, 182.5, -41, 41, 33, 58),                                   # fan
    (177, 212, 11, 27, 16, 24), (177, 198, 10, 28, 8, 16), (177, 198, -8, 10, 16, 24),   # USB plugs
    (177, 212, -24.5, -11, 8, 17), (212, 246, -21, -14.5, 9.5, 16),   # Ethernet plug and lead
    (98, 229, -57, -43, 18, 50), (98, 229, 43, 57, 18, 50),         # sticks and their USB plugs
    (33, 99, 40, 60, 24, 44),                                       # filter
    (0, 10, -53, -43, 0, 58), (0, 10, 53, 63, 0, 58), (236, 246, -63, -53, 0, 58), (236, 246, 53, 63, 0, 58),
    (0, 10, 19, 41, 6, 28), (0, 10, -41, -19, 6, 28),               # panel jacks
    (124, 132, -60, -40, 0, 32), (124, 132, 40, 60, 0, 32)]         # nearest stick supports
BOX = np.array([[0, -63, 0], [246, 63, 58]], float)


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


def build():
    out = {}
    for name, (route, want, dia, bend) in LEADS.items():
        ks = np.linspace(-15, 60, 76)
        ls = np.array([length(curve(route(k))) - want for k in ks])
        i = [j for j in range(75) if ls[j] <= 0 < ls[j + 1]]
        k = brentq(lambda q: length(curve(route(q))) - want, ks[i[0]], ks[i[0] + 1]) if i else ks[np.abs(ls).argmin()]
        out[name] = (relax(curve(route(k)), want, dia), k, dia, bend, want)
    return out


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
