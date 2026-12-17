#!/usr/bin/env python3
"""Build and verify a modified FPUPDATE.DAT for the Fujifilm X-Pro1 (3.82 base).

WARNING: the output of `build` is an update file the camera's own updater will
accept. Installing it rewrites the camera's flash. Nothing here talks to a camera.

Update file format (read from the 3.82 updater, sub_F7D458 / sub_F7D3F4 / sub_F7DD2C):
  0x000        u32 4 (DAT format)
  0x004-0x203  model codes
  0x204/0x208  version major / minor (3 / 0x82); the camera refuses an equal version
  0x20C        ~sum(~b for b in payload) over hdr[0x240] bytes from 0x25C
  0x23C-0x25B  part table: 0x240 payload length, 0x248/0x24C part-2 length and
               ~sum(bytes) (part 2 is the 0x21C-byte trailer, kept unchanged)
  0x25C        payload: the NAND image, XOR 0xFF
Sections inside the payload are located with fujimod's xpro1-382 recipe and
every one is hash-checked before use.

Compressed (method 4) sections are patched by re-encoding a window of tokens
inside one 16 KiB stream page. The window keeps its exact byte length (padding
with zero-length literals, as the stock streams do), so no other byte of the
file moves. Only token shapes found in the stock streams are emitted.

usage:
  xp1build.py selftest STOCK.DAT                  rebuild with no change; must equal stock
  xp1build.py build STOCK.DAT PATCHES.json OUT.DAT [--minor 0x83]
  xp1build.py verify STOCK.DAT PATCHES.json OUT.DAT [--minor 0x83]
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import argparse
import hashlib
import json
import struct
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import fflz  # noqa: E402

STOCK_SHA256 = "709e26f6dd77e922660010628fb20937b269be871b188b8810eb2cb4d5d33236"
CROSS_CHECK = None
RECIPES = str(xp1paths.REPO / "catalog" / "recovery" / "recipes.generated.json")
PAYLOAD = 0x25C
PAGE = 0x4000


def recipe():
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("firmware_id") == "xpro1-382" and "plan" in o:
                found.append(o)
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(json.load(open(RECIPES)))
    return found[0]


REGIONS = recipe()["plan"]["regions"]

# The boot loader reads the whole first 128 KiB NAND block of the section table
# (0xE0000) to RAM 0x770000 (loader 0x4668 -> 0x4A28(0xE0000, 0x770000, 1 block)); the
# kernel then decompresses section-4 from 0x774000. RAM 0x770400..0x774000 is therefore
# loaded at every boot, before the kernel runs, and nothing in the firmware references
# it (stock bytes are zero; it stays zero through start-up and shooting mode in the
# emulator). The mod keeps its always-resident code and data there. The catalogue region
# covers only the first 0x400 bytes, so widen it (the extra stock bytes must be zero).
RESIDENT_LO, RESIDENT_HI = 0x770400, 0x774000
# Section-2 (raw, GUI vector images etc., 0x215A54 bytes at RAM 0x130000) is read by the
# flashloader as 17 whole blocks (NAND 0xC80000, read (0x64, 17) -> 0x130000), so RAM
# 0x345A54..0x350000 is loaded with it from the (zero) tail of its NAND allocation. No
# firmware reference points there and it stays zero at run time; the mod keeps GUI-only
# data (vector icons) there. Widen the region to the allocation (extra bytes must be zero).
SECTION2_TAIL = (0x345A54, 0x350000)
for _r in REGIONS:
    if _r["name"] == "section-table":
        _r["source"] = dict(_r["source"], size=0x4000, decoded_size=0x4000,
                            sha256_first_0x400=_r["source"]["sha256"])
        del _r["source"]["sha256"]
    if _r["name"] == "section-2":
        _r["source"] = dict(_r["source"], size=0x220000, decoded_size=0x220000,
                            sha256_first_0x215a54=_r["source"]["sha256"])
        del _r["source"]["sha256"]


def payload_checksum(dat):
    n = struct.unpack_from("<I", dat, 0x240)[0]
    s = sum(dat[PAYLOAD:PAYLOAD + n])          # sum of file bytes
    inv_sum = 255 * n - s                       # sum of inverted bytes
    return (~inv_sum) & 0xFFFFFFFF


def region_for(addr, length):
    for r in REGIONS:
        lo = r["address"]
        hi = lo + r["source"]["decoded_size"]
        if lo <= addr and addr + length <= hi:
            return r
    raise ValueError(f"{addr:#x}+{length:#x} is not inside one firmware section")


def extract(dat):
    """Decode every section of a DAT (inverted view); returns {name: bytes}."""
    out = {}
    for r in REGIONS:
        s = r["source"]
        blob = bytes(255 - b for b in dat[s["dat_offset"]:s["dat_offset"] + s["size"]])
        if s["compression"] == "raw":
            out[r["name"]] = blob
        else:
            out[r["name"]] = fflz.decode(blob)
    return out


# ---------------------------------------------------------------- encoder
def encode_window(prefix, data, budget):
    """Minimum-length LZ encoding of `data`, which follows `prefix` (already-decoded
    output), using only stock token shapes: literals 1..127, copies 3..15 at
    distance 3..2047 with distance >= length (never overlapping).
    Returns bytes, or None if the shortest encoding exceeds `budget`."""
    hist = bytes(prefix[-2047:])
    base = len(hist)
    buf = hist + bytes(data)
    n = len(data)
    index = {}
    for j in range(0, base - 2):
        index.setdefault(buf[j:j + 3], []).append(j)
    best = [(0, 0)] * n                      # (length, distance) of longest legal match
    for k in range(n):
        i = base + k
        key = buf[i:i + 3]
        bl, bd = 0, 0
        if len(key) == 3:
            for j in reversed(index.get(key, [])):
                d = i - j
                if d > 2047:
                    break
                if d < 3:
                    continue
                ln = 0
                while ln < 15 and i + ln < len(buf) and ln < d and buf[j + ln] == buf[i + ln]:
                    ln += 1
                if ln > bl:
                    bl, bd = ln, d
                    if ln == 15:
                        break
            index.setdefault(key, []).append(i)
        best[k] = (bl, bd)
    INF = 1 << 30
    cost = [INF] * (n + 1)
    choice = [None] * (n + 1)
    cost[n] = 0
    for k in range(n - 1, -1, -1):
        bl, bd = best[k]
        for ln in range(3, bl + 1):
            c = cost[k + ln] + 2
            if c < cost[k]:
                cost[k], choice[k] = c, ("C", ln, bd)
        for ln in range(1, min(127, n - k) + 1):
            c = cost[k + ln] + 1 + ln
            if c < cost[k]:
                cost[k], choice[k] = c, ("L", ln, 0)
    if cost[0] > budget:
        return None
    out = bytearray()
    k = 0
    while k < n:
        kind, ln, d = choice[k]
        if kind == "C":
            out.append(0x80 | (d >> 4))
            out.append(((d & 15) << 4) | ln)
        else:
            out.append(ln)
            out.extend(data[k:k + ln])
        k += ln
    return bytes(out)


def patch_compressed(stream, region_addr, patches):
    """Apply patches (list of (offset_in_section, new_bytes)) to one method-4 stream."""
    stream = bytearray(stream)
    for off, new in patches:
        hdr, toks = fflz.tokenize(bytes(stream))
        old_out = fflz.decode(bytes(stream))
        target = bytearray(old_out)
        target[off:off + len(new)] = new
        # first token whose output reaches the patch, last token covering its end
        t_first = max(i for i, t in enumerate(toks) if t[4] <= off)
        t_last = min(i for i, t in enumerate(toks) if t[4] + t[2] >= off + len(new))
        page = toks[t_first][0] // PAGE
        if toks[t_last][0] // PAGE != page:
            raise ValueError(f"patch at {region_addr + off:#x} spans a stream page boundary")
        # grow the window within the page until the encoding fits; later tokens that
        # copy from changed bytes are pulled into the window as well
        page_toks = [i for i, t in enumerate(toks) if t[0] // PAGE == page]
        p_lo, p_hi = page_toks[0], page_toks[-1]
        # a token is only re-encodable if it does not straddle the page end
        for grow in list(range(0, 64)) + list(range(64, 2048, 32)):
            lo = max(p_lo, t_first - grow)
            hi = min(p_hi, t_last + grow)
            w_pos = toks[lo][0]
            w_end = toks[hi][0] + (1 + toks[hi][2] if toks[hi][1] == "L" else 2)
            o_lo = toks[lo][4]
            o_hi = toks[hi][4] + toks[hi][2]
            if w_end > (page + 1) * PAGE:
                continue
            # tokens after the window must not copy from bytes that change
            bad = False
            for t in toks[hi + 1:]:
                if t[4] > off + len(new) + 2047:
                    break
                if t[1] == "C":
                    src = t[4] - t[3]
                    if src < off + len(new) and src + t[2] > off and \
                            target[src:src + t[2]] != old_out[src:src + t[2]]:
                        bad = True
                        break
            if bad:
                continue
            enc = encode_window(target[:o_lo], target[o_lo:o_hi], w_end - w_pos)
            if enc is None:
                continue
            pad = (w_end - w_pos) - len(enc)
            stream[w_pos:w_end] = enc + b"\x00" * pad
            got = fflz.decode(bytes(stream))
            if got != bytes(target):
                raise AssertionError(f"re-encode at {region_addr + off:#x} did not reproduce target")
            break
        else:
            raise ValueError(f"no window inside its page fits the patch at {region_addr + off:#x}")
    return bytes(stream)


# ---------------------------------------------------------------- build
def load_patches(path):
    spec = json.load(open(path))
    out = []
    for p in spec["patches"]:
        out.append((int(p["address"], 16), bytes.fromhex(p["old"]), bytes.fromhex(p["new"]),
                    p.get("what", "")))
    return spec, out


def build(stock, patches, minor):
    dat = bytearray(stock)
    image = {r["name"]: bytearray(b) for r, b in zip(REGIONS, extract(stock).values())}
    by_region = {}
    for addr, old, new, what in patches:
        if len(old) != len(new):
            raise ValueError(f"{addr:#x}: old/new length differ")
        r = region_for(addr, len(new))
        off = addr - r["address"]
        cur = bytes(image[r["name"]][off:off + len(old)])
        if cur != old:
            raise ValueError(f"{addr:#x} ({what}): stock bytes {cur.hex()} != expected {old.hex()}")
        by_region.setdefault(r["name"], []).append((off, new))
        image[r["name"]][off:off + len(new)] = new
    for r in REGIONS:
        if r["name"] not in by_region:
            continue
        s = r["source"]
        if s["compression"] == "raw":
            for off, new in by_region[r["name"]]:
                for k, b in enumerate(new):
                    dat[s["dat_offset"] + off + k] = 255 - b
        else:
            stream = bytes(255 - b for b in dat[s["dat_offset"]:s["dat_offset"] + s["size"]])
            stream = patch_compressed(stream, r["address"], by_region[r["name"]])
            dat[s["dat_offset"]:s["dat_offset"] + s["size"]] = bytes(255 - b for b in stream)
    struct.pack_into("<I", dat, 0x208, minor)
    struct.pack_into("<I", dat, 0x20C, payload_checksum(dat))
    return bytes(dat), image


def verify(stock, patches, minor, out):
    expected_dat, expected_image = build(stock, patches, minor)
    problems = []
    if len(out) != len(stock):
        problems.append("size differs from stock")
    if out != expected_dat:
        problems.append("file differs from a fresh build of the same patch list")
    got = extract(out)
    for r in REGIONS:
        if got[r["name"]] != bytes(expected_image[r["name"]]):
            problems.append(f"{r['name']} decodes differently from stock+patches")
    # optional independent cross-check with a third-party decoder: a checkout of
    # github.com/EnglandLobster/fujifilm-firmware-tools passed as --cross-check-tools PATH
    if CROSS_CHECK:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "fflz_sections", os.path.join(CROSS_CHECK, "src", "fujitools", "fflz_sections.py"))
        third = importlib.util.module_from_spec(spec)
        sys.modules["fflz_sections"] = third
        spec.loader.exec_module(third)
        for r in REGIONS:
            s_ = r["source"]
            if s_["compression"] != "method4":
                continue
            blob = bytes(255 - b for b in out[s_["dat_offset"]:s_["dat_offset"] + s_["size"]])
            unpacked, packed = struct.unpack_from("<2I", blob, 0)
            if third.decode_tokens(blob[20:20 + packed], unpacked) != bytes(expected_image[r["name"]]):
                problems.append(f"{r['name']}: third-party decoder disagrees")
    if struct.unpack_from("<I", out, 0x20C)[0] != payload_checksum(out):
        problems.append("payload checksum wrong")
    if out[:0x204] != stock[:0x204] or out[0x210:PAYLOAD] != stock[0x210:PAYLOAD]:
        problems.append("header outside version/checksum changed")
    n = struct.unpack_from("<I", out, 0x240)[0]
    if out[PAYLOAD + n:] != stock[PAYLOAD + n:]:
        problems.append("part 2 (trailer) changed")
    if struct.unpack_from("<I", out, 0x204)[0] != 3 or struct.unpack_from("<I", out, 0x208)[0] != minor:
        problems.append("version fields wrong")
    # every changed byte must belong to a declared patch, the version, or the checksum
    changed_sections = 0
    for r in REGIONS:
        s = r["source"]
        a = stock[s["dat_offset"]:s["dat_offset"] + s["size"]]
        b = out[s["dat_offset"]:s["dat_offset"] + s["size"]]
        if a != b:
            changed_sections += 1
    covered = set()
    for r in REGIONS:
        s = r["source"]
        covered.update(range(s["dat_offset"], s["dat_offset"] + s["size"]))
    stray = [i for i in range(len(out)) if out[i] != stock[i] and i not in covered
             and not (0x208 <= i < 0x210)]
    if stray:
        problems.append(f"{len(stray)} changed bytes outside sections, first at {stray[0]:#x}")
    return problems, changed_sections


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["selftest", "build", "verify"])
    ap.add_argument("stock")
    ap.add_argument("patches", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--minor", type=lambda s: int(s, 0), default=0x83)
    ap.add_argument("--cross-check-tools", default=None,
                    help="checkout of EnglandLobster/fujifilm-firmware-tools for an independent "
                         "decode of every compressed section (optional)")
    a = ap.parse_args()
    global CROSS_CHECK
    CROSS_CHECK = a.cross_check_tools
    stock = open(a.stock, "rb").read()
    if hashlib.sha256(stock).hexdigest() != STOCK_SHA256:
        sys.exit("stock file is not the catalogued X-Pro1 3.82 update")
    if struct.unpack_from("<I", stock, 0x20C)[0] != payload_checksum(stock):
        sys.exit("checksum model does not reproduce the stock header")
    if a.cmd == "selftest":
        dat, _ = build(stock, [], 0x82)
        ok = dat == stock
        print("no-change rebuild identical to stock:", ok)
        # round-trip every compressed section through tokenize/decode
        for r in REGIONS:
            s = r["source"]
            if s["compression"] == "method4":
                blob = bytes(255 - b for b in stock[s["dat_offset"]:s["dat_offset"] + s["size"]])
                h = hashlib.sha256(fflz.decode(blob)).hexdigest()
                print(r["name"], "decoder hash matches catalog:", h == s["sha256"])
        sys.exit(0 if ok else 1)
    spec, patches = load_patches(a.patches)
    if a.cmd == "build":
        dat, _ = build(stock, patches, a.minor)
        open(a.out, "wb").write(dat)
        print("wrote", a.out, "sha256", hashlib.sha256(dat).hexdigest())
    out = open(a.out, "rb").read()
    problems, n = verify(stock, patches, a.minor, out)
    print(f"patches: {len(patches)}; sections changed: {n}; version 3.{a.minor:02X}")
    print("VERIFY:", "PASS" if not problems else "FAIL")
    for p in problems:
        print("  -", p)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
