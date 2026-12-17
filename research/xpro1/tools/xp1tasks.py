"""Dump kernel task states for both cores of a running xp1boot Machine."""
import struct

KERNELS = {0: (0x40057604, 0x40059124), 1: None}


def dump(m, core=0, base=0x40057604, max_tasks=160):
    u = m.cores[core].uc
    rows = []
    for i in range(max_tasks):
        t = base + i * 0x38
        b = bytes(u.mem_read(t, 0x38))
        tinib = struct.unpack_from("<I", b, 8)[0]
        if tinib == 0 or tinib > 0x50000000:
            continue
        ib = bytes(u.mem_read(tinib, 0x20))
        words = struct.unpack("<8I", ib)
        rows.append((i + 1, hex(t), b[0xC], b[0xD], [hex(w) for w in words[:8]],
                     hex(struct.unpack_from("<I", b, 0x1C)[0])))
    return rows


def stacks(m, core=0, base=0x40057604, max_tasks=160, depth=6):
    """For every waiting task: entry and the return addresses on its saved stack
    (dispatch 0x43BC0 pushes r4-r11, lr; then fp chain)."""
    u = m.cores[core].uc
    out = []
    rd = lambda a: struct.unpack("<I", bytes(u.mem_read(a, 4)))[0]
    for i in range(max_tasks):
        t = base + i * 0x38
        b = bytes(u.mem_read(t, 0x38))
        tinib = struct.unpack_from("<I", b, 8)[0]
        if tinib == 0 or tinib > 0x50000000 or b[0xC] in (0, 1):
            continue
        entry = rd(tinib + 8)
        sp = struct.unpack_from("<I", b, 0x18)[0]
        chain = []
        try:
            fp = rd(sp + 0x1C)
            chain.append(rd(sp + 0x20))
            for _ in range(depth):
                if not (0 < fp < 0x50000000):
                    break
                chain.append(rd(fp))
                fp = rd(fp - 4)
        except Exception:
            pass
        out.append((i + 1, b[0xC], b[0xD], hex(entry), [hex(c) for c in chain]))
    return out
