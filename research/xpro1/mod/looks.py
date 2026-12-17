#!/usr/bin/env python3
"""Film simulation looks for the X-Pro1 mod.

Each new simulation runs on the camera's own pipeline with the stock calculators, and the
mod then transforms their output:
  matrix  M' = A . M      A: 3x3, rows sum to 1 (neutrals stay neutral), applied to the
                          stock 3x3 colour matrix (linear RGB, 1/1024 units)
  curve   C'(x) = T(C(x)) T: monotone 1-D map on the 28 output values of the stock tone
                          curve (0..0x3FFF), so HIGHLIGHT/SHADOW TONE still act first
The base pipeline is PROVIA (internal value 2) for colour looks and MONOCHROME (internal
value 4) for ACROS, so COLOR, TONE, SHARPNESS and NR settings keep working.

A is fitted by least squares to target hue and saturation shifts at six anchor hues.
T comes from monotone cubic interpolation through a few control points.

usage:
  looks.py header OUT.h        write the C tables used by the mod
  looks.py preview OUTDIR      render preview sheets (sample photos treated as PROVIA)
"""
import json
import math
import os
import sys

import numpy as np
from scipy.interpolate import PchipInterpolator

# Stock data from the reader's own firmware, captured in the emulator by
# probes/capture_stock_film.py into work/filmsims_stock.json (never committed): the PROVIA
# colour matrix and 28-point tone curve, and the MONOCHROME +Ye filter matrix.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import xp1paths  # noqa: E402

# input positions of the 28 points of a tone curve table (0..768)
XGRID = np.array([0, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 160, 192, 224, 256,
                  288, 320, 352, 384, 448, 512, 576, 640, 704, 768], float)


def _stock():
    rows = {r["nibble"]: r for r in json.load(open(xp1paths.FILMSIMS))}
    provia, ye = rows[0], rows[4]          # film nibbles: 0 PROVIA, 4 MONOCHROME +Ye
    return (np.array(provia["curve"], float),
            np.array(provia["matrix"]).reshape(3, 3) / 1024.0,
            np.array(ye["matrix"]).reshape(3, 3) / 1024.0)


PROVIA_CURVE, PROVIA_M, MONO_YE_M = _stock()
LUMA = np.array([0.2126, 0.7152, 0.0722])

ANCHORS = ["red", "yellow", "green", "cyan", "blue", "magenta"]
ANCHOR_RGB = {"red": (1, 0, 0), "yellow": (1, 1, 0), "green": (0, 1, 0),
              "cyan": (0, 1, 1), "blue": (0, 0, 1), "magenta": (1, 0, 1)}

# Look definitions. hue: degrees of rotation at each anchor (positive = towards the next
# anchor in the order red, yellow, green, cyan, blue, magenta). sat: saturation scale at
# each anchor, times "global". curve: (input, output) control points on 0..1 output values.
LOOKS = {
    "classic_chrome": {
        "nibble": 8, "internal": 2, "label": "CLASSIC CHROME",
        "global": 0.78,
        "hue": {"red": 4, "yellow": 0, "green": -7, "cyan": 0, "blue": -8, "magenta": 0},
        "sat": {"red": 0.92, "yellow": 0.85, "green": 0.80, "cyan": 0.95, "blue": 0.95,
                "magenta": 0.90},
        "curve": [(0, 0), (0.05, 0.036), (0.15, 0.123), (0.30, 0.276), (0.50, 0.497),
                  (0.70, 0.708), (0.85, 0.848), (0.95, 0.944), (1, 1)],
    },
    "acros": {
        "nibble": 9, "internal": 4, "label": "ACROS",
        "mono_filter": 0.5,          # half of the stock yellow filter
        "curve": [(0, 0), (0.05, 0.030), (0.15, 0.118), (0.30, 0.278), (0.50, 0.517),
                  (0.70, 0.737), (0.85, 0.868), (0.95, 0.954), (1, 1)],
    },
    "eterna": {
        "nibble": 10, "internal": 2, "label": "ETERNA",
        "global": 0.62,
        "hue": {"red": 0, "yellow": 3, "green": 7, "cyan": 0, "blue": -3, "magenta": 0},
        "sat": {"red": 0.88, "yellow": 0.85, "green": 0.92, "cyan": 1.0, "blue": 0.92,
                "magenta": 0.9},
        "curve": [(0, 0), (0.03, 0.050), (0.10, 0.128), (0.25, 0.268), (0.50, 0.493),
                  (0.75, 0.718), (0.90, 0.857), (0.97, 0.940), (1, 1)],
    },
    "classic_neg": {
        "nibble": 13, "internal": 2, "label": "CLASSIC NEG.",
        "global": 0.84,
        "hue": {"red": -5, "yellow": 6, "green": 12, "cyan": 0, "blue": -4, "magenta": 0},
        "sat": {"red": 1.06, "yellow": 0.85, "green": 0.86, "cyan": 1.0, "blue": 1.0,
                "magenta": 0.95},
        "curve": [(0, 0), (0.05, 0.028), (0.15, 0.106), (0.30, 0.268), (0.50, 0.512),
                  (0.70, 0.738), (0.85, 0.862), (0.95, 0.946), (1, 1)],
    },
}
ORDER = ["classic_chrome", "acros", "eterna", "classic_neg"]


# ------------------------------------------------------------------ colour model
E1 = np.array([1, -1, 0]) / math.sqrt(2)
E2 = np.array([1, 1, -2]) / math.sqrt(6)


def chroma_angle(rgb):
    c = np.asarray(rgb, float)
    return math.degrees(math.atan2(c @ E1, c @ E2)) % 360


ANCHOR_ANGLE = {k: chroma_angle(v) for k, v in ANCHOR_RGB.items()}


def anchor_interp(table, angle):
    """Interpolate a per-anchor value around the hue circle (anchors in ANCHORS order)."""
    pts = sorted((ANCHOR_ANGLE[k], table[k]) for k in ANCHORS)
    pts = [(a - 360, v) for a, v in pts[-1:]] + pts + [(a + 360, v) for a, v in pts[:1]]
    for (a0, v0), (a1, v1) in zip(pts, pts[1:]):
        if a0 <= angle <= a1:
            t = (angle - a0) / (a1 - a0)
            return v0 + t * (v1 - v0)
    raise ValueError(angle)


def hue_direction(anchor):
    """+1 if moving towards the next anchor (red->yellow->...) increases chroma_angle."""
    i = ANCHORS.index(anchor)
    nxt = ANCHORS[(i + 1) % 6]
    d = (ANCHOR_ANGLE[nxt] - ANCHOR_ANGLE[anchor] + 540) % 360 - 180
    return 1 if d > 0 else -1


def target(rgb, look):
    """Desired linear RGB for one input linear RGB under a colour look."""
    rgb = np.asarray(rgb, float)
    y = LUMA @ rgb
    c = rgb - y
    a = c @ E1
    b = c @ E2
    ang = math.degrees(math.atan2(a, b)) % 360
    dhue = anchor_interp({k: look["hue"][k] * hue_direction(k) for k in ANCHORS}, ang)
    sat = look["global"] * anchor_interp(look["sat"], ang)
    th = math.radians(dhue)
    a2 = sat * (a * math.cos(th) + b * math.sin(th))
    b2 = sat * (-a * math.sin(th) + b * math.cos(th))
    c2 = a2 * E1 + b2 * E2
    # keep luminance: remove the luma of the new chroma vector
    c2 = c2 - (LUMA @ c2) * np.ones(3) / (LUMA @ np.ones(3))
    return y + c2


def fit_matrix(look):
    """Least-squares 3x3 A with rows summing to 1 mapping samples to their targets."""
    xs, ts = [], []
    for hue in range(0, 360, 5):
        for s in (0.15, 0.3, 0.5):
            for y in (0.1, 0.25, 0.5):
                th = math.radians(hue)
                c = s * y * (math.sin(th) * E1 + math.cos(th) * E2)
                c = c - (LUMA @ c) * np.ones(3) / (LUMA @ np.ones(3))
                rgb = y + c
                if rgb.min() < 0:
                    continue
                xs.append(rgb)
                ts.append(target(rgb, look))
    X = np.array(xs)
    T = np.array(ts)
    # A = I + B, rows of B sum to 0: B[i] = (p, q, -p-q)
    A = np.eye(3)
    for i in range(3):
        G = np.stack([X[:, 0] - X[:, 2], X[:, 1] - X[:, 2]], 1)
        r = T[:, i] - X[:, i]
        p, q = np.linalg.lstsq(G, r, rcond=None)[0]
        A[i] += (p, q, -p - q)
    return A


def mono_matrix(look):
    a_ye = MONO_YE_M @ np.linalg.inv(PROVIA_M)
    return np.eye(3) + look["mono_filter"] * (a_ye - np.eye(3))


def look_matrix(name):
    look = LOOKS[name]
    return mono_matrix(look) if "mono_filter" in look else fit_matrix(look)


def look_curve(name):
    pts = np.array(LOOKS[name]["curve"], float)
    return PchipInterpolator(pts[:, 0], pts[:, 1])


def curve_table(name, n=33):
    f = look_curve(name)
    xs = np.linspace(0, 1, n)
    ys = np.clip(f(xs), 0, 1)
    out = np.round(ys * 16383).astype(int)
    out[0], out[-1] = 0, 16383
    assert all(b > a for a, b in zip(out, out[1:])), name
    return out


# ------------------------------------------------------------------ pipeline model
def provia_curve(x):           # x: linear 0..1 (768 = 1) -> 0..1 output
    return np.interp(x * 768, XGRID, PROVIA_CURVE) / 16383


def provia_curve_inv(y):
    return np.interp(y * 16383, PROVIA_CURVE, XGRID) / 768


def render(img8, name):
    """Approximate the camera's output for a look, treating img8 as the PROVIA output."""
    y = img8.astype(float) / 255
    lin = provia_curve_inv(y)
    if name in ("provia", "mono"):
        out = provia_curve(lin)
    else:
        A = look_matrix(name)
        lin2 = np.clip(lin @ A.T, 0, 1)
        out = provia_curve(lin2)
        out = look_curve(name)(out)
    if name == "mono" or "mono_filter" in LOOKS.get(name, {}):
        g = out @ np.array([0.299, 0.587, 0.114])
        out = np.repeat(g[..., None], 3, -1)
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


def checker_image():
    patches = [(115, 82, 68), (194, 150, 130), (98, 122, 157), (87, 108, 67), (133, 128, 177),
               (103, 189, 170), (214, 126, 44), (80, 91, 166), (193, 90, 99), (94, 60, 108),
               (157, 188, 64), (224, 163, 46), (56, 61, 150), (70, 148, 73), (175, 54, 60),
               (231, 199, 31), (187, 86, 149), (8, 133, 161), (243, 243, 242),
               (200, 200, 200), (160, 160, 160), (122, 122, 121), (85, 85, 85), (52, 52, 52)]
    img = np.zeros((4 * 64 + 48, 6 * 64, 3), np.uint8)
    for i, p in enumerate(patches):
        r, c = divmod(i, 6)
        img[r * 64 + 4:r * 64 + 60, c * 64 + 4:c * 64 + 60] = p
    ramp = np.linspace(0, 255, 6 * 64).astype(np.uint8)
    img[4 * 64 + 8:, :] = ramp[None, :, None]
    return img


def preview(outdir):
    from PIL import Image, ImageDraw
    from skimage import data
    os.makedirs(outdir, exist_ok=True)
    sources = {"chart": checker_image()}
    for nm in ("astronaut", "coffee", "chelsea", "rocket"):
        try:
            sources[nm] = getattr(data, nm)()
        except Exception:
            pass
    names = ["provia"] + ORDER[:1] + ["classic_neg", "eterna", "mono", "acros"]
    labels = {"provia": "PROVIA (input)", "mono": "MONOCHROME", **{k: LOOKS[k]["label"]
                                                                    for k in LOOKS}}
    for src, img in sources.items():
        h, w = img.shape[:2]
        scale = 320 / max(h, w)
        small = np.asarray(Image.fromarray(img).resize((int(w * scale), int(h * scale))))
        h, w = small.shape[:2]
        sheet = Image.new("RGB", (3 * (w + 8) + 8, 2 * (h + 28) + 8), (30, 30, 30))
        d = ImageDraw.Draw(sheet)
        for i, nm in enumerate(names):
            r, c = divmod(i, 3)
            x, y = 8 + c * (w + 8), 8 + r * (h + 28)
            sheet.paste(Image.fromarray(render(small, nm)), (x, y + 20))
            d.text((x, y + 4), labels[nm], fill=(230, 230, 230))
        sheet.save(os.path.join(outdir, "looks_%s.png" % src))
    print("wrote previews to", outdir)


def header(path):
    lines = ["/* Generated by mod/looks.py. Do not edit. */", "#ifndef FILM_TABLES_H",
             "#define FILM_TABLES_H", "#define N_FILMS %d" % len(ORDER), ""]
    lines.append("/* nibble stored in setting 0x3D, internal value of its base pipeline */")
    lines.append("static const u8 film_nibble[N_FILMS] = {%s};" %
                 ", ".join(str(LOOKS[k]["nibble"]) for k in ORDER))
    lines.append("static const u8 film_internal[N_FILMS] = {%s};" %
                 ", ".join(str(LOOKS[k]["internal"]) for k in ORDER))
    lines.append("/* matrix transform A, Q12 (4096 = 1.0), row major */")
    lines.append("static const s16 film_A[N_FILMS][9] = {")
    info = {}
    for k in ORDER:
        A = look_matrix(k)
        q = np.round(A * 4096).astype(int)
        for i in range(3):                       # rows must sum to exactly 4096
            q[i, i] += 4096 - q[i].sum()
        info[k] = {"A": A.round(4).tolist()}
        lines.append("  {%s}, /* %s */" % (", ".join(str(v) for v in q.flatten()), k))
    lines.append("};")
    lines.append("/* tone curve transform T sampled at 0, 512, ..., 16384 (0..0x3FFF) */")
    lines.append("static const u16 film_T[N_FILMS][33] = {")
    for k in ORDER:
        t = curve_table(k)
        lines.append("  {%s}, /* %s */" % (", ".join(str(v) for v in t), k))
    lines.append("};")
    lines.append("#endif")
    open(path, "w").write("\n".join(lines) + "\n")
    json.dump(info, open(path + ".json", "w"), indent=1)
    print("wrote", path)


if __name__ == "__main__":
    if sys.argv[1] == "header":
        header(sys.argv[2])
    elif sys.argv[1] == "preview":
        preview(sys.argv[2])
