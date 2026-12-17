"""Model of the X-Pro1 2D vector graphics engine behind the display controller.

The firmware's OpenVG library (vendor string "NECST", renderer "IWAYAG", code at
0x8FD000..0x916000) builds command lists in 0x42416000 (slots of 0x1000) and pushes
descriptors to 0xFFF50040: bits 11..0 = slot address >> 12, bits 23..12 = length in
16-byte units minus 1, bits 27..24 flags, 31..28 channel. A list starts with the marker
0xFFFFFFFF (the hardware clears it when done) and is padded with 0xF0000000.

Packets (reverse engineered from the list builders and from captured lists):
  top nibble 0/1: burst register write, register = bits 28..16 (byte offset),
                  count = low 16 bits + 1 data words to consecutive registers.
  top nibble 2:   masked write, base = bits 27..16, low 16 bits = mask; one data word for
                  each set bit n, written to base + 4*n.
  top nibble 4:   copy of a register write into the context save table (count =
                  bits 27..20 + 1, low bits = slot). No effect on drawing here.
  0x0F000000, 0xF0000000, 0xFFFFFFFF: sync / padding / marker, no data.

Registers used by the UI so far:
  0x200 group (masked base 0x200): render target: +0 address, +0x10 stride,
        +0x14 ((h-1) << 16 | (w-1)), +0x18 format, +0x1C origin.
  0x220 group: image paint source (same layout). 0x240, 0x260: other surfaces.
  0x400 mode word (bit 15: path coordinates go through the 0x440 matrix).
  0x410 path command, operands in 0x418..0x434: 1 move, 2 line, 6 cubic
        (0x420..0x42C control points, 0x430/0x434 end point), 0 close, 0xF end of path
        = fill it, 0xE fill the rectangle (0x418 = y0 << 16 | x0, 0x41C = y1 << 16 | x1).
  0x440..0x460 path user-to-surface matrix (9 floats, row major).
  0x480/0x484 bounding box (y << 16 | x), 0x548 paint colour RGBA (R in bits 31..24).
  0x550..0x570 surface-to-image matrix (rows stored bottom-up, y up), 0x574..0x594
        surface-to-paint matrix.
  0x5A0..0x5B0 linear gradient (x0, y0, dx, dy, 1/len^2), 0x5C0..0x5C8 gradient stop
        (position, colour, slope), the three words written again for each stop.
  0x600 paint mode: low byte 0x68 solid colour, 0x6C linear gradient, 0x5A image,
        0x28 clear (replace). 0x604, 0x60C: blend and channel settings (not modelled).
  0xEC4 group: memory fill: 0xEC4 address, 0xEC8 stride, 0xED0 ((h-1) << 16 |
        (width in bytes - 1)), 0xED4 fill value, 0xED8 bit 0 = start.
Pixels are 32-bit, bytes R, G, B, A in memory (text images written by the CPU have the
alpha in byte 3). Surfaces and images are stored bottom-up (memory row n = y n, y up):
the firmware's matrices flip the top-down text bitmaps, and the panel shows the last
row at the top (save_surface flips for viewing). Non-premultiplied source-over blending; no anti-aliasing.
Assumptions are marked; the model only needs to make the UI visible, not pixel exact."""
import struct

import numpy as np
from PIL import Image, ImageDraw


def _f(word):
    return struct.unpack("<f", struct.pack("<I", word & 0xFFFFFFFF))[0]


class VGEngine:
    def __init__(self, dram):
        self.mem = np.ctypeslib.as_array(dram)          # shared view of emulated DRAM
        self.regs = {}
        self.path = []                                  # list of subpaths (point lists)
        self.stops = []
        self.draws = 0
        self.fills = 0
        self.errors = []
        self.last_context = None

    # ------------------------------------------------------------------ packets
    def run(self, words):
        """Execute one command list (sequence of 32-bit words, marker first)."""
        i, n = 1, len(words)
        while i < n:
            h = words[i]
            i += 1
            if h in (0xFFFFFFFF, 0xF0000000, 0x0F000000):
                continue
            top = h >> 28
            if top in (0, 1):
                reg, cnt = (h >> 16) & 0x1FFF, (h & 0xFFFF) + 1
                vals = words[i:i + cnt]
                i += cnt
                for k, v in enumerate(vals):
                    self.write(reg + 4 * k, v)
                self.after_packet({reg + 4 * k for k in range(len(vals))})
            elif top == 2:
                base, mask = (h >> 16) & 0xFFF, h & 0xFFFF
                touched = set()
                for bit in range(16):
                    if mask >> bit & 1:
                        if i >= n:
                            break
                        self.write(base + 4 * bit, words[i])
                        touched.add(base + 4 * bit)
                        i += 1
                self.after_packet(touched)
            elif top == 4:
                i += ((h >> 20) & 0xFF) + 1
            else:
                self.errors.append(("unknown header", hex(h)))
                break

    def write(self, reg, value):
        self.regs[reg] = value & 0xFFFFFFFF
        if reg == 0x5A0:                                # new gradient: forget old stops
            self.stops = []
        if reg == 0x5C8:
            self.stops.append((self.regs.get(0x5C0, 0), self.regs.get(0x5C4, 0)))

    def after_packet(self, touched):
        if 0x410 in touched:
            self.path_command(self.regs[0x410])
        if 0xED8 in touched and self.regs[0xED8] & 1:
            self.memory_fill()

    # ------------------------------------------------------------------ helpers
    def mat(self, base):
        return [_f(self.regs.get(base + 4 * k, 0x3F800000 if k in (0, 4, 8) else 0))
                for k in range(9)]

    def surface(self, base):
        addr = self.regs.get(base, 0) & 0x0FFFFFFF
        stride = self.regs.get(base + 0x10, 0)
        size = self.regs.get(base + 0x14, 0)
        w, h = (size & 0xFFFF) + 1, (size >> 16) + 1
        if not addr or stride < 4 * w or addr + stride * h > len(self.mem):
            return None
        view = self.mem[addr:addr + stride * h].reshape(h, stride)[:, :4 * w]
        return view.reshape(h, w, 4)

    @staticmethod
    def xform(m, x, y):
        return m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5]

    def point(self, xr, yr):
        return _f(self.regs.get(xr, 0)), _f(self.regs.get(yr, 0))

    # ------------------------------------------------------------------ commands
    def memory_fill(self):
        addr = self.regs.get(0xEC4, 0) & 0x0FFFFFFF
        stride = self.regs.get(0xEC8, 0)
        size = self.regs.get(0xED0, 0)
        wb, h = (size & 0xFFFF) + 1, (size >> 16) + 1
        if not addr or addr + stride * h > len(self.mem):
            return
        pattern = np.frombuffer(struct.pack("<I", self.regs.get(0xED4, 0)), np.uint8)
        row = np.resize(pattern, wb)
        area = self.mem[addr:addr + stride * h].reshape(h, stride)
        area[:, :wb] = row
        self.fills += 1

    def path_command(self, cmd):
        if cmd == 1:
            self.path.append([self.point(0x430, 0x434)])
        elif cmd == 2:
            if self.path:
                self.path[-1].append(self.point(0x430, 0x434))
        elif cmd == 6:
            if self.path:
                p0 = self.path[-1][-1]
                p1, p2, p3 = (self.point(0x420, 0x424), self.point(0x428, 0x42C),
                              self.point(0x430, 0x434))
                for k in range(1, 9):
                    t = k / 8
                    a, b, c, d = (1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3
                    self.path[-1].append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                                          a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
        elif cmd == 0:
            pass                                        # close: polygons are closed anyway
        elif cmd == 0xF:
            self.fill_path()
            self.path = []
        elif cmd == 0xE:
            a, b = self.regs.get(0x418, 0), self.regs.get(0x41C, 0)
            x0, y0, x1, y1 = a & 0xFFFF, a >> 16, b & 0xFFFF, b >> 16
            self.fill_polygons([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]], surface_space=True)
        else:
            self.errors.append(("path cmd", cmd))

    def fill_path(self):
        polys = [p for p in self.path if len(p) >= 3]
        if polys:
            self.fill_polygons(polys, surface_space=False)

    def fill_polygons(self, polys, surface_space):
        dst = self.surface(0x200)
        if dst is None:
            self.errors.append(("no target",))
            return
        h, w = dst.shape[:2]
        if not surface_space and self.regs.get(0x400, 0) & 0x8000:
            m = self.mat(0x440)
            polys = [[self.xform(m, x, y) for x, y in p] for p in polys]
        mask_img = Image.new("L", (w, h), 0)
        drw = ImageDraw.Draw(mask_img)
        for p in polys:                                 # even-odd by XOR of subpaths
            single = Image.new("L", (w, h), 0)
            ImageDraw.Draw(single).polygon([(x, y) for x, y in p], fill=255)
            mask_img = Image.fromarray(np.bitwise_xor(np.asarray(mask_img), np.asarray(single)))
        mask = np.asarray(mask_img) > 0
        ys, xs = np.nonzero(mask)
        if not len(ys):
            return
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        mask = mask[y0:y1, x0:x1]
        region = dst[y0:y1, x0:x1]
        src = self.paint(x0, y0, x1, y1)
        if src is None:
            return
        mode = self.regs.get(0x600, 0) & 0xFF
        if mode == 0x28:                                # clear: replace
            region[mask] = src[mask]
        else:
            a = src[..., 3:4].astype(np.float32) / 255.0
            out = src[..., :3] * a + region[..., :3] * (1 - a)
            oa = src[..., 3:4] + region[..., 3:4] * (1 - a)
            blended = np.concatenate([out, oa], axis=2).clip(0, 255).astype(np.uint8)
            region[mask] = blended[mask]
        self.draws += 1

    def paint(self, x0, y0, x1, y1):
        mode = self.regs.get(0x600, 0) & 0xFF
        c = self.regs.get(0x548, 0)
        colour = np.array([c >> 24, c >> 16 & 255, c >> 8 & 255, c & 255], np.float32)
        hh, ww = y1 - y0, x1 - x0
        if mode in (0x68, 0x28) or mode not in (0x6C, 0x5A):
            return np.broadcast_to(colour, (hh, ww, 4)).astype(np.float32)
        gy, gx = np.mgrid[y0:y1, x0:x1].astype(np.float32) + 0.5
        if mode == 0x5A:                                # image paint
            src = self.surface(0x220)
            if src is None:
                return np.broadcast_to(colour, (hh, ww, 4)).astype(np.float32)
            m = self.mat(0x550)
            u, v = self.xform(m, gx, gy)
            # Surfaces and images share the OpenVG convention: memory row n is y = n,
            # with y pointing up (see save_surface). The matrix does any flipping.
            ui = np.clip(np.floor(u).astype(np.int64), 0, src.shape[1] - 1)
            vi = np.clip(np.floor(v).astype(np.int64), 0, src.shape[0] - 1)
            inside = (u >= 0) & (v >= 0) & (u < src.shape[1]) & (v < src.shape[0])
            out = src[vi, ui].astype(np.float32)
            out[~inside] = 0
            return out
        # linear gradient (assumed layout: x0, y0, dx, dy, 1/len^2)
        m = self.mat(0x574)
        u, v = self.xform(m, gx, gy)
        gx0, gy0, dx, dy, inv = (_f(self.regs.get(0x5A0 + 4 * k, 0)) for k in range(5))
        t = np.clip(((u - gx0) * dx + (v - gy0) * dy) * inv, 0, 1)[..., None]
        if len(self.stops) >= 2:
            c0, c1 = self.stops[0][1], self.stops[-1][1]
        else:
            c0 = c1 = c
        a = np.array([c0 >> 24, c0 >> 16 & 255, c0 >> 8 & 255, c0 & 255], np.float32)
        b = np.array([c1 >> 24, c1 >> 16 & 255, c1 >> 8 & 255, c1 & 255], np.float32)
        return a * (1 - t) + b * t


def save_surface(mem, addr, w, h, stride, path):
    """Write a 32-bit RGBA surface from emulated DRAM to a PNG (on a dark background).
    Surfaces are stored bottom-up (OpenVG: memory row 0 is the bottom line of the
    screen), so the picture is flipped to show it the way the panel does. Evidence:
    vector glyphs (mode letter, AF-S, the info icon) come out upright only this way,
    two-line messages read in the right order, the menu title bar ends up on top with
    the button guide below, and the UP key moves the start-menu cursor up."""
    addr &= 0x0FFFFFFF
    raw = bytes(mem[addr:addr + stride * h])
    img = Image.frombuffer("RGBA", (w, h), raw, "raw", "RGBA", stride, 1)
    img = img.transpose(Image.FLIP_TOP_BOTTOM)
    bg = Image.new("RGBA", (w, h), (40, 40, 40, 255))
    bg.alpha_composite(img)
    bg.convert("RGB").save(path)
