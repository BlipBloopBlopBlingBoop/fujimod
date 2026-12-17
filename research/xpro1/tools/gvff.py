#!/usr/bin/env python3
"""GVFF vector images of the X-Pro1 GUI: parse, render, edit, encode.

GVFF is a serialized OpenVG scene (loader 0x8A1260 in the firmware's VG library):
  header 0x38 bytes:
    +0x00 'GVFF'   +0x04..+0x13 version/ids (kept as is)
    +0x14 n_paths  +0x18 n_paints  +0x1C n_gradients  +0x20 n_transforms
    +0x24 u32 (kept)  +0x28 float x0  +0x2C float y top  +0x30 float x1
    +0x34 float y bottom (y axis points up; view box x0..x1, y bottom..top)
  gradients: n_gradients x {u32 n_stops; n_stops x 5 floats (offset, R, G, B, A)}
  paints:    n_paints x 0x24 bytes {u32 ?, u32 type (0x1B00 colour, 0x1B01 linear,
             0x1B02 radial), 5 floats (RGBA, or x0 y0 x1 y1, or cx cy fx fy r),
             u32 gradient index, u32 ?}. Colour paints are KEYS: the GUI swaps them for
             theme colours (normal / selected / disabled) through a substitution table.
  paths:     n_paths x {0x34-byte header, segments, coordinates}:
             +0x00 flags (bit 0 fill with paint +0x0C, bit 1 stroke with paint +0x10)
             +0x04 u32  +0x08 u32  +0x0C fill paint  +0x10 stroke paint
             +0x14 transform index (0x29A = none)  +0x18 fill rule (0x1900 even-odd,
             0x1901 non-zero)  +0x1C join (0x1800..)  +0x20 cap (0x1700..)
             +0x24 float stroke width  +0x28 float miter limit
             +0x2C n_segments  +0x30 n_coordinate bytes
             +0x34 segment bytes, padded to (n & ~3) + 4, then float coordinates.
             Segments are OpenVG commands: 0 close, 2 move, 4 line, 6 hline, 8 vline,
             10 quad, 12 cubic, 14 squad, 16 scubic, 18..24 arcs; +1 = relative.
  transforms: n_transforms x 0x20 bytes (two words and six floats, affine).
usage:
  gvff.py render RAM.bin RESOURCE_ID OUT.png [--scale 4]
  gvff.py dump RAM.bin RESOURCE_ID
"""
import math
import struct
import sys

RES_TABLE = 0x20E190
SEG_COORDS = {0: 0, 2: 2, 4: 2, 6: 1, 8: 1, 10: 4, 12: 6, 14: 2, 16: 4,
              18: 5, 20: 5, 22: 5, 24: 5}


def resource(ram, rid):
    n = rid & 0xFFFF
    w, h, kind, z, ptr = struct.unpack_from("<4HI", ram, RES_TABLE + 12 * n)
    return {"w": w, "h": h, "kind": kind, "ptr": ptr}


class Gvff:
    def __init__(self, data):
        self.raw = bytes(data)
        d = self.raw
        if d[:4] != b"GVFF":
            raise ValueError("not GVFF")
        self.head = bytearray(d[:0x38])
        n_paths, n_paints, n_grads, n_xf = struct.unpack_from("<4I", d, 0x14)
        self.x0, self.ytop, self.x1, self.ybot = struct.unpack_from("<4f", d, 0x28)
        off = 0x38
        self.gradients = []
        for _ in range(n_grads):
            n = struct.unpack_from("<I", d, off)[0]
            stops = [struct.unpack_from("<5f", d, off + 4 + 20 * k) for k in range(n)]
            self.gradients.append(stops)
            off += 4 + 20 * n
        self.paints = []
        for _ in range(n_paints):
            u0, ptype = struct.unpack_from("<2I", d, off)
            vals = struct.unpack_from("<5f", d, off + 8)
            grad, u1 = struct.unpack_from("<2I", d, off + 0x1C)
            self.paints.append({"u0": u0, "type": ptype, "vals": list(vals), "grad": grad,
                                "u1": u1})
            off += 0x24
        self.paths = []
        for _ in range(n_paths):
            hdr = list(struct.unpack_from("<11I", d, off))
            nseg, ncb = struct.unpack_from("<2I", d, off + 0x2C)
            segs = list(d[off + 0x34:off + 0x34 + nseg])
            coff = off + 0x34 + (nseg & ~3) + 4
            pad = d[off + 0x34 + nseg:coff]          # uninitialised bytes in the stock files
            coords = list(struct.unpack_from("<%df" % (ncb // 4), d, coff))
            self.paths.append({"hdr": hdr, "segs": segs, "coords": coords, "pad": pad})
            off = coff + ncb
        # +0x20 is only a bound for transform indices (often garbage); the transforms that
        # exist are the ones the paths reference (0x29A = none)
        refs = [p["hdr"][5] for p in self.paths if p["hdr"][5] != 0x29A]
        self.transforms = []
        for _ in range(max(refs) + 1 if refs else 0):
            self.transforms.append(d[off:off + 0x20])
            off += 0x20
        self.size = off

    # header fields of a path
    @staticmethod
    def fill_paint(p):
        return p["hdr"][3] if p["hdr"][0] & 1 else None

    @staticmethod
    def stroke_paint(p):
        return p["hdr"][4] if p["hdr"][0] & 2 else None

    def encode(self):
        out = bytearray(self.head)
        struct.pack_into("<3I", out, 0x14, len(self.paths), len(self.paints),
                         len(self.gradients))
        struct.pack_into("<4f", out, 0x28, self.x0, self.ytop, self.x1, self.ybot)
        for stops in self.gradients:
            out += struct.pack("<I", len(stops))
            for s in stops:
                out += struct.pack("<5f", *s)
        for p in self.paints:
            out += struct.pack("<2I", p["u0"], p["type"])
            out += struct.pack("<5f", *p["vals"])
            out += struct.pack("<2I", p["grad"], p["u1"])
        for p in self.paths:
            hdr = list(p["hdr"])
            out += struct.pack("<11I", *hdr)
            out += struct.pack("<2I", len(p["segs"]), 4 * len(p["coords"]))
            segs = bytes(p["segs"])
            padlen = ((len(segs) & ~3) + 4) - len(segs)
            pad = p.get("pad", b"")
            out += segs + (pad if len(pad) == padlen else bytes(padlen))
            out += struct.pack("<%df" % len(p["coords"]), *p["coords"])
        for t in self.transforms:
            out += t
        return bytes(out)

    # -------------------------------------------------------------- geometry
    def subpaths(self, path, steps=12):
        """Flatten a path into point lists (absolute coordinates)."""
        segs, c = path["segs"], path["coords"]
        k = 0
        x = y = sx = sy = 0.0
        px, py = 0.0, 0.0           # last control point for smooth curves
        out, cur = [], []
        for s in segs:
            cmd, rel = s & ~1, s & 1
            n = SEG_COORDS[cmd]
            a = c[k:k + n]
            k += n
            ox, oy = (x, y) if rel else (0.0, 0.0)
            if cmd == 0:
                if cur:
                    out.append(cur)
                cur = []
                x, y = sx, sy
            elif cmd == 2:
                if cur:
                    out.append(cur)
                x, y = a[0] + ox, a[1] + oy
                sx, sy = x, y
                cur = [(x, y)]
            elif cmd == 4:
                x, y = a[0] + ox, a[1] + oy
                cur.append((x, y))
            elif cmd == 6:
                x = a[0] + ox
                cur.append((x, y))
            elif cmd == 8:
                y = a[0] + oy
                cur.append((x, y))
            elif cmd in (10, 12, 14, 16):
                if cmd == 10:
                    c1 = (a[0] + ox, a[1] + oy)
                    e = (a[2] + ox, a[3] + oy)
                    pts = [(x, y), c1, e]
                elif cmd == 12:
                    c1 = (a[0] + ox, a[1] + oy)
                    c2 = (a[2] + ox, a[3] + oy)
                    e = (a[4] + ox, a[5] + oy)
                    pts = [(x, y), c1, c2, e]
                elif cmd == 14:
                    c1 = (2 * x - px, 2 * y - py)
                    e = (a[0] + ox, a[1] + oy)
                    pts = [(x, y), c1, e]
                else:
                    c1 = (2 * x - px, 2 * y - py)
                    c2 = (a[0] + ox, a[1] + oy)
                    e = (a[2] + ox, a[3] + oy)
                    pts = [(x, y), c1, c2, e]
                for t in range(1, steps + 1):
                    u = t / steps
                    cur.append(bezier(pts, u))
                px, py = pts[-2]
                x, y = e
                continue
            else:
                # arcs: approximate with the end point (not used by the film icons)
                x, y = a[3] + ox, a[4] + oy
                cur.append((x, y))
            px, py = x, y
        if cur:
            out.append(cur)
        return out


def bezier(pts, u):
    while len(pts) > 1:
        pts = [((1 - u) * a[0] + u * b[0], (1 - u) * a[1] + u * b[1])
               for a, b in zip(pts, pts[1:])]
    return pts[0]


def render(g, scale=4, colours=None, strokes=True):
    """Rasterise with PIL: fills by winding number (non-zero / even-odd), strokes as
    polylines of the stroke width. Paint colours are the file's key colours unless a
    substitution dict {key RGBA: RGBA} is given."""
    import numpy as np
    from PIL import Image, ImageDraw
    w = max(1, int(round((g.x1 - g.x0) * scale)))
    h = max(1, int(round((g.ytop - g.ybot) * scale)))
    img = np.zeros((h, w, 4), float)

    def xy(p):
        return ((p[0] - g.x0) * scale, (g.ytop - p[1]) * scale)

    def blend(mask, col):
        a = col[3]
        for ch in range(3):
            img[..., ch] = np.where(mask, img[..., ch] * (1 - a) + col[ch] * a, img[..., ch])
        img[..., 3] = np.where(mask, a + img[..., 3] * (1 - a), img[..., 3])

    for path in g.paths:
        subs = g.subpaths(path)
        fp = Gvff.fill_paint(path)
        if fp is not None:
            acc = np.zeros((h, w), int)
            for sp in subs:
                if len(sp) < 3:
                    continue
                pts = [xy(p) for p in sp]
                m = Image.new("L", (w, h), 0)
                ImageDraw.Draw(m).polygon(pts, fill=1)
                acc += (1 if polygon_area(pts) > 0 else -1) * np.asarray(m, int)
            rule = path["hdr"][6]
            blend((acc != 0) if rule == 0x1901 else (acc % 2 != 0),
                  paint_colour(g.paints[fp] if fp < len(g.paints) else None, colours))
        sp_ = Gvff.stroke_paint(path)
        if strokes and sp_ is not None:
            width = struct.unpack("<f", struct.pack("<I", path["hdr"][9]))[0]
            m = Image.new("L", (w, h), 0)
            d = ImageDraw.Draw(m)
            for sp in subs:
                pts = [xy(p) for p in sp]
                if len(pts) > 1:
                    d.line(pts + pts[:1], fill=1, width=max(1, int(round(width * scale))))
            blend(np.asarray(m, int) > 0,
                  paint_colour(g.paints[sp_] if sp_ < len(g.paints) else None, colours))
    out = (np.clip(img, 0, 1) * 255).astype("uint8")
    return Image.fromarray(out, "RGBA")


def polygon_area(pts):
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))


def paint_colour(paint, colours=None):
    if paint is None:
        return (1, 1, 1, 1)
    if paint["type"] == 0x1B00:
        rgba = tuple(paint["vals"][:4])
        if colours and rgba in colours:
            return colours[rgba]
        return rgba
    return (0.6, 0.6, 0.6, 1)


def load(ram, rid):
    r = resource(ram, rid)
    return Gvff(ram[r["ptr"]:r["ptr"] + 0x10000]), r


def main():
    cmd = sys.argv[1]
    ram = open(sys.argv[2], "rb").read()
    rid = int(sys.argv[3], 16)
    g, r = load(ram, rid)
    if cmd == "dump":
        print(r, "size", g.size, "box", g.x0, g.ytop, g.x1, g.ybot)
        for i, p in enumerate(g.paints):
            print("paint", i, hex(p["type"]), [round(v, 3) for v in p["vals"]], p["grad"])
        for i, p in enumerate(g.paths):
            h = p["hdr"]
            print("path", i, "flags", h[0], "fill", h[3], "stroke", h[4], "xf", hex(h[5]),
                  "rule", hex(h[6]), "segs", len(p["segs"]), p["segs"][:24])
    elif cmd == "render":
        scale = int(sys.argv[sys.argv.index("--scale") + 1]) if "--scale" in sys.argv else 4
        render(g, scale).save(sys.argv[4])
        print("wrote", sys.argv[4])


if __name__ == "__main__":
    main()
