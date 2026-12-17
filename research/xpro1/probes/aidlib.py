# helpers for exposure-aid probes: synthetic YC frames and YC -> PNG
import struct
import numpy as np
from PIL import Image
SYMS = {}
for line in open(WORK + '/build/map.txt'):
    a, n = line.split()
    SYMS[n] = int(a, 16)
def u32(a): return struct.unpack_from('<I', bytes(m.dram[a:a+4]))[0]
def geo():
    r = 0x13A1844
    wh = u32(r + 0x34); p = u32(r + 0x3C) & 0xFFFF
    return u32(r + 0x50) & 0x0FFFFFFF, wh & 0xFFFF, wh >> 16, p * 2
def fill(buf, w, h, pitch, rects):
    """rects: list of (x0, y0, x1, y1, Y, Cb, Cr); background mid grey"""
    img = np.zeros((h, w // 2, 4), np.uint8)
    img[:, :, 0:2] = 128; img[:, :, 2:4] = 128
    for x0, y0, x1, y1, Y, cb, cr in rects:
        img[y0:y1, x0 // 2:x1 // 2] = (Y, Y, cb, cr)
    for y in range(h):
        m.dram[buf + y * pitch: buf + y * pitch + w * 2] = img[y].tobytes()
def topng(buf, w, h, pitch, path):
    a = np.frombuffer(bytes(m.dram[buf: buf + pitch * h]), np.uint8).reshape(h, pitch)[:, :w * 2]
    g = a.reshape(h, w // 2, 4).astype(np.float32)
    Y = np.repeat(g[:, :, 0:2].reshape(h, w // 2, 2), 1, axis=2).reshape(h, w)
    cb = np.repeat(g[:, :, 2], 2, axis=1) - 128; cr = np.repeat(g[:, :, 3], 2, axis=1) - 128
    rgb = np.stack([Y + 1.402 * cr, Y - 0.344 * cb - 0.714 * cr, Y + 1.772 * cb], -1)
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(path)
def setbit(off, bit, on=True):
    for base in (0x9CAF04, 0xA8C844):
        v = m.dram[base + off]
        m.dram[base + off] = (v | (1 << bit)) if on else (v & ~(1 << bit) & 0xFF)
