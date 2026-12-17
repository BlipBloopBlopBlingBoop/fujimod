#!/usr/bin/env python3
"""Vector icons (GVFF) for the new film simulations and the XPan image sizes, built from
the stock Q menu icons so they match the camera's style exactly.

Stock design (80 x 48, y up, view box 0..80 x -48..0):
  path 0  frame (stroke)
  path ... canister: one path, fill = key colour (foreground), black outline; the big
           letter and the sprocket holes are clockwise sub-paths (holes, non-zero rule)
  N_H / N_S: the canister has a notch at the lower right and the small suffix letter is
           a separate path (foreground fill, black outline) inside the notch.

New icons:
  CLASSIC CHROME  0x749 (N_H) base, big 'C' instead of 'N', small 'c' instead of 'H'
  CLASSIC Neg.    0x749 (N_H) base, 'N' kept, small 'c' instead of 'H'
  ACROS           0x744 (S) base, big 'A' instead of 'S'   ('A' widened from SEPIA)
  ETERNA          0x744 (S) base, big 'E' instead of 'S'   ('E' widened from SEPIA)

usage: icons.py OUT.c PREVIEW.png
"""
import copy
import math
import sys

import os  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import gvff  # noqa: E402
import xp1paths  # noqa: E402

RAM = str(xp1paths.RAM)
K = 0.5523  # cubic quarter-circle factor


def split(path):
    """Sub-paths of a path as {'segs', 'coords'} (each starts with a move)."""
    segs, c = path["segs"], path["coords"]
    k, subs, cur = 0, [], None
    for s in segs:
        n = gvff.SEG_COORDS[s & ~1]
        a = c[k:k + n]
        k += n
        if s & ~1 == 2:
            if cur:
                subs.append(cur)
            cur = {"segs": [s], "coords": list(a)}
        else:
            cur["segs"].append(s)
            cur["coords"] += list(a)
    if cur:
        subs.append(cur)
    return subs


def join(subs):
    segs, coords = [], []
    for sp in subs:
        segs += sp["segs"]
        coords += sp["coords"]
    return segs, coords


def bbox(sp):
    xs, ys = sp["coords"][0::2], sp["coords"][1::2]
    return min(xs), max(xs), min(ys), max(ys)


def area(sp):
    pts = list(zip(sp["coords"][0::2], sp["coords"][1::2]))
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))


def transform(sp, fx, fy):
    out = copy.deepcopy(sp)
    c = out["coords"]
    for i in range(0, len(c), 2):
        c[i], c[i + 1] = fx(c[i]), fy(c[i + 1])
    return out


def outline(points):
    """Closed outline from a list of ('L', x, y) and ('Q', cx, cy, x, y) items: L = line to
    (x, y); Q = rounded corner through corner point (cx, cy) ending at (x, y), as a cubic."""
    x, y = points[0][1], points[0][2]
    segs, coords = [2], [x, y]
    for item in points[1:]:
        if item[0] == "L":
            x, y = item[1], item[2]
            segs.append(4)
            coords += [x, y]
        else:
            cx, cy, ex, ey = item[1:]
            c1 = (x + K * (cx - x), y + K * (cy - y))
            c2 = (ex + K * (cx - ex), ey + K * (cy - ey))
            segs.append(12)
            coords += [c1[0], c1[1], c2[0], c2[1], ex, ey]
            x, y = ex, ey
    segs.append(0)
    return {"segs": segs, "coords": coords}


def letter_c(x0, x1, ytop, ybot, t, h, r, ri):
    """Block 'C': stroke t (vertical), arm thickness h, outer radius r, inner radius ri."""
    pts = [("L", x1, ytop), ("L", x0 + r, ytop), ("Q", x0, ytop, x0, ytop - r),
           ("L", x0, ybot + r), ("Q", x0, ybot, x0 + r, ybot), ("L", x1, ybot),
           ("L", x1, ybot + h), ("L", x0 + t + ri, ybot + h),
           ("Q", x0 + t, ybot + h, x0 + t, ybot + h + ri), ("L", x0 + t, ytop - h - ri),
           ("Q", x0 + t, ytop - h, x0 + t + ri, ytop - h), ("L", x1, ytop - h)]
    return outline(pts)


def oriented(sp, negative):
    """Reverse a polyline/cubic sub-path if its winding does not match."""
    if (area(sp) < 0) == negative:
        return sp
    # rebuild from the flattened anchor points in reverse (anchors only; curves become
    # their reversed cubic control points)
    segs, c = sp["segs"], sp["coords"]
    nodes, k = [], 0
    for s in segs:
        n = gvff.SEG_COORDS[s & ~1]
        nodes.append((s, c[k:k + n]))
        k += n
    # list of (start point, segment) to reverse
    pts, items = [], []
    cur = None
    for s, a in nodes:
        if s == 2:
            cur = (a[0], a[1])
            start = cur
        elif s == 4:
            items.append(("L", cur, (a[0], a[1])))
            cur = (a[0], a[1])
        elif s == 12:
            items.append(("C", cur, (a[0], a[1]), (a[2], a[3]), (a[4], a[5])))
            cur = (a[4], a[5])
    if cur != start:
        items.append(("L", cur, start))
    out_s, out_c = [2], [start[0], start[1]]
    for it in reversed(items):
        if it[0] == "L":
            out_s.append(4)
            out_c += [it[1][0], it[1][1]]
        else:
            out_s.append(12)
            out_c += [it[3][0], it[3][1], it[2][0], it[2][1], it[1][0], it[1][1]]
    out_s.append(0)
    return {"segs": out_s, "coords": out_c}


def set_path(path, subs):
    segs, coords = join(subs)
    path["segs"], path["coords"] = segs, coords
    path.pop("pad", None)


def build():
    ram = open(RAM, "rb").read()
    nh, _ = gvff.load(ram, 0x749)
    s_icon, _ = gvff.load(ram, 0x744)
    sepia, _ = gvff.load(ram, 0x74B)
    sep_subs = split(sepia.paths[3])
    # letters with their counters: every sub-path inside the letter's box
    sep_a = [sp for sp in sep_subs if bbox(sp)[0] > 52.5 and bbox(sp)[1] < 65.5]   # x 53..65
    sep_e = [sp for sp in sep_subs if bbox(sp)[0] > 19.5 and bbox(sp)[1] < 31.5]   # x 20..31
    big = (12.0, 30.0)                                              # big letter box x

    def widen(parts):
        """Scale a letter (outline + counters) to the big letter box; the outline is the
        sub-path with the largest |area| and becomes a hole, counters stay filled."""
        outer = max(parts, key=lambda sp: abs(area(sp)))
        x0, x1, _, _ = bbox(outer)
        fx = lambda x: big[0] + (x - x0) * (big[1] - big[0]) / (x1 - x0)  # noqa: E731
        out = []
        for sp in parts:
            t = transform(sp, fx, lambda y: y)
            out.append(oriented(t, sp is outer))
        return out

    icons = {}
    # counters of SEPIA's P and A are separate filled rectangles drawn over the holes
    a_box = bbox(max(sep_a, key=lambda sp: abs(area(sp))))
    a_counters = [p for p in sepia.paths[1:3]
                  if a_box[0] <= bbox({"coords": p["coords"]})[0] <= a_box[1]]
    ax0, ax1 = a_box[0], a_box[1]
    fx_a = lambda x: big[0] + (x - ax0) * (big[1] - big[0]) / (ax1 - ax0)  # noqa: E731
    extra = {"acros": [], "eterna": []}
    for p in a_counters:
        q = copy.deepcopy(p)
        sp = transform({"segs": q["segs"], "coords": q["coords"]}, fx_a, lambda y: y)
        q["coords"] = sp["coords"]
        q.pop("pad", None)
        extra["acros"].append(q)
    # ACROS / ETERNA: S canister, replace the big 'S' (x 12..30)
    for name, letter in (("acros", widen(sep_a)), ("eterna", widen(sep_e))):
        g = copy.deepcopy(s_icon)
        subs = split(g.paths[1])
        subs = [sp for sp in subs if not (bbox(sp)[0] >= 11.9 and bbox(sp)[1] <= 30.1)]
        for sp in letter:
            subs.insert(len(subs) - 1, sp)
        set_path(g.paths[1], subs)
        g.paths += extra[name]
        icons[name] = g
    # small 'c' in the notch of N_H (H box x 53..73.9, y -46..-28)
    hb = bbox({"coords": nh.paths[1]["coords"]})
    cx0, cx1 = hb[0] + 2.5, hb[1] - 2.5
    small_c = letter_c(cx0, cx1, hb[3], hb[2], t=4.6, h=4.2, r=4.0, ri=1.0)
    for name, big_letter in (("cc", "C"), ("cneg", "N")):
        g = copy.deepcopy(nh)
        set_path(g.paths[1], [oriented(small_c, False)])
        if big_letter == "C":
            subs = split(g.paths[2])
            subs = [sp for sp in subs if not (bbox(sp)[0] > 10 and bbox(sp)[1] < 32
                                              and bbox(sp)[3] > -15)]
            c = letter_c(12.0, 30.0, -14.0, -38.0, t=6.0, h=5.8, r=6.0, ri=1.5)
            subs.insert(len(subs) - 1, oriented(c, True))
            set_path(g.paths[2], subs)
        icons[name] = g
    return icons


def build60():
    """60 x 48 versions for the shooting info display (stock: S 0x363, NH 0x364,
    SEPIA 0x366; y up 0..48). Winding: holes have the opposite sign of the canister
    outline, islands the same sign."""
    ram = open(RAM, "rb").read()
    nh, _ = gvff.load(ram, 0x364)
    s_icon, _ = gvff.load(ram, 0x363)
    sepia, _ = gvff.load(ram, 0x366)
    icons = {}
    sep_subs = split(sepia.paths[3])
    sbox = (11.0, 27.0, 8.0, 36.0)                       # big 'S' box in 0x363

    def to_box(sp, src, dst):
        fx = lambda x: dst[0] + (x - src[0]) * (dst[1] - dst[0]) / (src[1] - src[0])  # noqa: E731
        fy = lambda y: dst[2] + (y - src[2]) * (dst[3] - dst[2]) / (src[3] - src[2])  # noqa: E731
        return transform(sp, fx, fy)

    outer_s = max(split(s_icon.paths[1]), key=lambda sp: abs(area(sp)))
    hole_neg = area(outer_s) > 0                         # holes are negative in 0x363
    for name, xr in (("acros60", (41.0, 49.0)), ("eterna60", (16.0, 24.0))):
        letter = [sp for sp in sep_subs if bbox(sp)[0] >= xr[0] - 0.1 and bbox(sp)[1] <= xr[1] + 0.1]
        lb = bbox(letter[0])
        g = copy.deepcopy(s_icon)
        subs = [sp for sp in split(g.paths[1])
                if not (bbox(sp)[0] >= sbox[0] - 0.1 and bbox(sp)[1] <= sbox[1] + 0.1
                        and bbox(sp)[2] >= sbox[2] - 0.1)]
        subs.append(oriented(to_box(letter[0], lb, sbox), hole_neg))
        set_path(g.paths[1], subs)
        if name == "acros60":                            # A counter: SEPIA path 2
            q = copy.deepcopy(sepia.paths[2])
            sp = to_box({"segs": q["segs"], "coords": q["coords"]}, lb, sbox)
            q["coords"] = sp["coords"]
            q.pop("pad", None)
            g.paths.append(q)
        icons[name] = g
    # N_H 60: big letter box (9.7..28.9 x 7.9..35.8) is a hole, H is an island
    nsubs = split(nh.paths[1])
    outer_n = max(nsubs, key=lambda sp: abs(area(sp)))
    neg_outer = area(outer_n) < 0
    nbox = (9.7, 28.9, 7.9, 35.8)
    hbox = (38.9, 56.8, 3.0, 20.9)
    small_c = letter_c(hbox[0] + 2.0, hbox[1] - 2.0, hbox[3], hbox[2], t=4.4, h=4.0, r=3.8, ri=1.0)
    for name, big_c in (("cc60", True), ("cneg60", False)):
        g = copy.deepcopy(nh)
        subs = []
        for sp in split(g.paths[1]):
            b = bbox(sp)
            if abs(b[0] - hbox[0]) < 0.3 and abs(b[2] - hbox[2]) < 0.3:
                continue                                 # drop the 'H' island
            if big_c and abs(b[0] - nbox[0]) < 0.3 and abs(b[3] - nbox[3]) < 0.3:
                continue                                 # drop the 'N' hole
            subs.append(sp)
        subs.append(oriented(small_c, neg_outer))       # island: same sign as outline
        if big_c:
            c = letter_c(nbox[0] + 0.3, nbox[1], nbox[3], nbox[2], t=6.0, h=6.2, r=6.0, ri=1.5)
            subs.append(oriented(c, not neg_outer))     # hole: opposite sign
        set_path(g.paths[1], subs)
        icons[name] = g
    return icons


def build_xpan():
    """XPan (65:24) image size icons for the Q menu, 80 x 48 like the stock size icons:
    the stock capsule with its letter (L 0x77B, M 0x780, S 0x785) and "65:24" assembled
    from the stock digit outlines ('6' from L 16:9 0x77A, ':' and '2' from L 3:2 0x77B,
    '4' from M 4:3 0x781, '5' from ISO 500 0x769), narrowed to fit x 38.6..78.6."""
    ram = open(RAM, "rb").read()

    def pick(rid, x0, x1, y0=-48.0, y1=0.0):
        g, _ = gvff.load(ram, rid)
        return [sp for sp in split(g.paths[1])
                if bbox(sp)[0] >= x0 - 0.1 and bbox(sp)[1] <= x1 + 0.1
                and bbox(sp)[2] >= y0 - 0.1 and bbox(sp)[3] <= y1 + 0.1]

    def place(parts, x0, x1, y0=-40.0, y1=-8.0):
        bs = [bbox(p) for p in parts]
        sx0, sx1 = min(b[0] for b in bs), max(b[1] for b in bs)
        sy0, sy1 = min(b[2] for b in bs), max(b[3] for b in bs)
        fx = lambda x: x0 + (x - sx0) * (x1 - x0) / (sx1 - sx0)  # noqa: E731
        fy = lambda y: y0 + (y - sy0) * (y1 - y0) / (sy1 - sy0)  # noqa: E731
        return [transform(p, fx, fy) for p in parts]

    six, five = pick(0x77A, 46, 58), pick(0x769, 8, 28, -46, -18)
    colon, two, four = pick(0x77B, 58, 61), pick(0x77B, 64, 78), pick(0x781, 41, 55)
    icons = {}
    for name, base in (("xpanL", 0x77B), ("xpanM", 0x780), ("xpanS", 0x785)):
        g, _ = gvff.load(ram, base)
        g = copy.deepcopy(g)
        out = [sp for sp in split(g.paths[1]) if bbox(sp)[1] <= 36.1]   # capsule + letter
        x, gap = 38.6, 1.2
        for parts, w in ((six, 7.6), (five, 7.6), (None, 2.8), (two, 8.6), (four, 8.6)):
            if parts is None:                                          # colon, kept size
                cb = [bbox(p) for p in colon]
                cx0, cx1 = min(b[0] for b in cb), max(b[1] for b in cb)
                dx = x + (w - (cx1 - cx0)) / 2 - cx0
                out += [transform(p, lambda v, dx=dx: v + dx, lambda y: y) for p in colon]
            else:
                out += place(parts, x, x + w)
            x += w + gap
        set_path(g.paths[1], out)
        icons[name] = g
    return icons


def build_tab6():
    """Shooting menu page 6 tab icons (session 21): the stock page 5 tabs of each tab
    variant (selected / normal / dimmed) with the digit path re-filled by the '6'
    outline of the stock digit image 0x54D, mapped onto the '5' bounding box. The digit
    path is the one lying in x 45..72 (right of the camera glyph)."""
    ram = open(RAM, "rb").read()
    g6, _ = gvff.load(ram, 0x54D)
    six = split(g6.paths[1])
    sb = [bbox(sp) for sp in six]
    sx0, sx1 = min(b[0] for b in sb), max(b[1] for b in sb)
    sy0, sy1 = min(b[2] for b in sb), max(b[3] for b in sb)
    icons = {}
    for name, base in (("tab6sel", 0x22A), ("tab6", 0x1F4), ("tab6dim", 0x1F9),
                       ("tab6sel1", 0x225), ("tab6n1", 0x1DD), ("tab6dim1", 0x1E2),
                       ("tab6sel2", 0x22F), ("tab6n2", 0x208)):
        g, _ = gvff.load(ram, base)
        g = copy.deepcopy(g)
        dpath = None
        for k, path in enumerate(g.paths):
            bs = [bbox(sp) for sp in split(path)]
            if (min(b[0] for b in bs) > 45 and max(b[1] for b in bs) < 72
                    and max(b[3] for b in bs) - min(b[2] for b in bs) > 20):
                dpath = k
        five = split(g.paths[dpath])
        fb = [bbox(sp) for sp in five]
        x0, x1 = min(b[0] for b in fb), max(b[1] for b in fb)
        y0, y1 = min(b[2] for b in fb), max(b[3] for b in fb)
        fx = lambda x, x0=x0, x1=x1: x0 + (x - sx0) * (x1 - x0) / (sx1 - sx0)  # noqa: E731
        fy = lambda y, y0=y0, y1=y1: y0 + (y - sy0) * (y1 - y0) / (sy1 - sy0)  # noqa: E731
        set_path(g.paths[dpath], [transform(sp, fx, fy) for sp in six])
        icons[name] = g
    return icons


def main(out_c, preview):
    from PIL import Image, ImageDraw
    icons = build()
    icons.update(build60())
    icons.update(build_xpan())
    icons.update(build_tab6())
    lines = ["/* Generated by mod/icons.py. Do not edit. GVFF vector icons (80 x 48 for the",
             " * Q menu, 60 x 48 for the shooting info display). */",
             '#include "fw.h"', ""]
    order = ["cc", "acros", "eterna", "cneg", "cc60", "acros60", "eterna60", "cneg60",
             "xpanL", "xpanM", "xpanS", "tab6sel", "tab6", "tab6dim", "tab6sel1", "tab6n1",
             "tab6dim1", "tab6sel2", "tab6n2"]
    for name in order:
        data = icons[name].encode()
        gvff.Gvff(data)  # re-parse check
        lines.append("__attribute__((section(\".s2data\"), aligned(4)))")
        lines.append("const u8 icon_%s[%d] = {" % (name, len(data)))
        for i in range(0, len(data), 16):
            lines.append("  " + ", ".join("0x%02X" % b for b in data[i:i + 16]) + ",")
        lines.append("};")
        print(name, len(data), "bytes")
    open(out_c, "w").write("\n".join(lines) + "\n")
    cols = {(1.0, 0.0, 0.0, 1.0): (0.85, 0.85, 0.85, 1), (0.0, 0.0, 0.0, 1.0): (0.1, 0.1, 0.1, 1),
            (1.0, 1.0, 1.0, 1.0): (0.4, 0.4, 0.4, 1)}
    ram = open(RAM, "rb").read()
    stock = [gvff.load(ram, n)[0] for n in (0x74C, 0x74D, 0x744, 0x749, 0x74A, 0x748, 0x74B,
                                             0x363, 0x364, 0x366)]
    tiles = [gvff.render(g, 4, cols) for g in stock] + [gvff.render(icons[n], 4, cols)
                                                        for n in order]
    w, h = tiles[0].size
    sheet = Image.new("RGBA", (6 * (w + 8), 7 * (h + 8)), (40, 40, 40, 255))
    for k, t in enumerate(tiles):
        sheet.alpha_composite(t, ((k % 6) * (w + 8), (k // 6) * (h + 8)))
    sheet.save(preview)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
