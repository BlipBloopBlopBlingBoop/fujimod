#!/usr/bin/env python3
"""Build the X-Pro1 mod: compile mod/src/*.c and *.S for the Cortex-R5 (ARM state), link
with mod/link.ld, and turn mod/hooks.json into byte patches for xp1build.py.

Memory (see mod/link.ld and STATUS.md):
  RES  0x770400..0x774000  resident: loaded by the boot loader with the section table
                           block, before the kernel runs. All mod code and constant data.
  S6   0x14E35E0..0x1500000 section-6 gap after part 0x41, NOLOAD buffers only (written
                           at run time). Demand entry 1 is widened to cover it (hooks.json).

Outputs (mod/build/): mod.elf, res.bin (RES contents), patches.json (xp1build format, with
stock bytes), ram.bin (stock RAM image with every patch applied), map.txt (symbols).

hooks.json:
  "branches": [{"site": "0x...", "kind": "bl" | "b", "target": symbol, "expect": hex}]
      replace one ARM instruction with BL/B to a mod symbol
  "movw": [{"site": "0x...", "old": 0x69E, "new": "MSG_MAX" | number}]
      change the immediate of a MOVW (checks the stock instruction is MOVW #old)
  "words": [{"addr": "0x...", "symbol": name | "value": number, "expect": hex}]
      store a 32-bit symbol address or literal
  "addr32": [{"movw": "0x...", "movt": "0x...", "old": value, "symbol" | "value": new}]
      change the 32-bit value loaded by a MOVW/MOVT pair (checks the stock value)
  "insns": [{"site": "0x...", "expect": hex, "new": hex}]   raw instruction words
  "bytes": [{"addr": "0x...", "new": hex, "expect": hex (default: zeros)}]   raw data
Symbol and value expressions may use symbols from the ELF and "+"/"-".
usage: xp1mod.py"""
import json
import os
import struct
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths  # noqa: E402

ROOT = str(xp1paths.ROOT)
MOD = str(xp1paths.MOD)
OUT = str(xp1paths.BUILD)
GEN = str(xp1paths.GEN)      # film_tables.h, msg_new.h, icons_gvff.c (made from the firmware)
STOCK_RAM = str(xp1paths.RAM)


def llvm(name):
    """LLVM 18 tool: versioned name first (Debian/Ubuntu packages), then the plain name."""
    return shutil.which(name + "-18") or shutil.which(name) or name + "-18"
RES_LO, RES_HI = 0x00770400, 0x00774000
S2_LO, S2_HI = 0x00345A60, 0x00350000
S6_LO, S6_HI = 0x014E35E0, 0x01500000
CFLAGS = ["--target=armv7r-none-eabi", "-mcpu=cortex-r5", "-marm", "-mfloat-abi=soft",
          "-Os", "-ffreestanding", "-fno-builtin", "-nostdlib", "-fno-pic",
          "-fno-exceptions", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables",
          "-ffunction-sections", "-fdata-sections", "-Wall", "-Werror", "-std=c11"]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("FAILED: %s\n%s%s" % (" ".join(cmd), r.stdout, r.stderr))
    return r.stdout


def arm_branch(site, target, link):
    off = target - (site + 8)
    if off % 4 or not -(1 << 25) <= off < (1 << 25):
        raise ValueError("branch %#x -> %#x out of range" % (site, target))
    return struct.pack("<I", (0xEB if link else 0xEA) << 24 | ((off >> 2) & 0xFFFFFF))


def evaluate(expr, syms):
    if isinstance(expr, int):
        return expr
    total = 0
    for part in expr.replace("-", "+-").split("+"):
        part = part.strip()
        if not part:
            continue
        neg = part.startswith("-")
        part = part.lstrip("-")
        v = syms[part] if part in syms else int(part, 0)
        total += -v if neg else v
    return total


def header_defines(path):
    """#define NAME 0x... values from a generated header (for "new" expressions)."""
    out = {}
    for line in open(path):
        p = line.split()
        if len(p) >= 3 and p[0] == "#define":
            try:
                out[p[1]] = int(p[2], 0)
            except ValueError:
                pass
    return out


def build():
    os.makedirs(OUT, exist_ok=True)
    src = os.path.join(MOD, "src")
    objs = []
    sources = [os.path.join(src, n) for n in os.listdir(src)] + \
              [os.path.join(GEN, n) for n in os.listdir(GEN)]
    for path in sorted(sources, key=os.path.basename):
        name = os.path.basename(path)
        if name.endswith((".c", ".S")):
            o = os.path.join(OUT, name + ".o")
            run(["clang"] + CFLAGS + ["-I", src, "-I", GEN, "-c", path, "-o", o])
            objs.append(o)
    spec = json.load(open(os.path.join(MOD, "hooks.json")))
    keep = sorted({h["target"] for h in spec.get("branches", [])} |
                  {w["symbol"] for w in spec.get("words", []) if "symbol" in w} |
                  {w["symbol"] for w in spec.get("addr32", []) if "symbol" in w})
    elf = os.path.join(OUT, "mod.elf")
    run(["ld.lld", "-T", os.path.join(MOD, "link.ld"), "--gc-sections", "-e", "mod_entry",
         "-o", elf] + ["--undefined=" + k for k in keep] + objs)
    syms = {}
    for line in run([llvm("llvm-nm"), elf]).splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
    defines = {}
    for d in (src, GEN):
        for name in os.listdir(d):
            if name.endswith(".h"):
                defines.update(header_defines(os.path.join(d, name)))
    if "MSG_FIRST_NEW" in defines and "NEW_MSG_COUNT" in defines:
        defines["MSG_MAX"] = defines["MSG_FIRST_NEW"] + defines["NEW_MSG_COUNT"] - 1
    names = dict(defines, **syms)

    s2 = os.path.join(OUT, "s2.bin")
    run([llvm("llvm-objcopy"), "-O", "binary", "--only-section=.s2data", elf, s2])
    s2blob = open(s2, "rb").read() if os.path.exists(s2) else b""
    if S2_LO + len(s2blob) > S2_HI:
        sys.exit("S2 data too large: %#x bytes" % len(s2blob))
    res = os.path.join(OUT, "res.bin")
    run([llvm("llvm-objcopy"), "-O", "binary", "--only-section=.text", "--only-section=.rodata",
         "--only-section=.data", elf, res])
    blob = open(res, "rb").read()
    if RES_LO + len(blob) > RES_HI or syms.get("__res_end", 0) > RES_HI:
        sys.exit("resident part too large: %#x bytes, end %#x" % (len(blob),
                                                                 syms.get("__res_end", 0)))
    if syms.get("__s6_end", S6_LO) > S6_HI:
        sys.exit("S6 buffers too large: end %#x" % syms["__s6_end"])
    stock = open(STOCK_RAM, "rb").read()
    if any(stock[RES_LO:RES_LO + len(blob)]):
        sys.exit("resident area is not zero in the stock image")
    patches = [{"address": hex(RES_LO), "old": stock[RES_LO:RES_LO + len(blob)].hex(),
                "new": blob.hex(), "what": "mod resident code and data (%d bytes)" % len(blob)}]
    if s2blob:
        if any(stock[S2_LO:S2_LO + len(s2blob)]):
            sys.exit("section-2 tail is not zero in the stock image")
        patches.append({"address": hex(S2_LO), "old": stock[S2_LO:S2_LO + len(s2blob)].hex(),
                        "new": s2blob.hex(), "what": "mod GUI data in the section-2 tail (%d "
                        "bytes)" % len(s2blob)})

    def add(addr, new, what, expect=None):
        old = stock[addr:addr + len(new)]
        if expect is not None and old.hex() != expect.lower():
            sys.exit("%s at %#x: stock %s != expect %s" % (what, addr, old.hex(), expect))
        patches.append({"address": hex(addr), "old": old.hex(), "new": new.hex(),
                        "what": what})

    for h in spec.get("branches", []):
        site = int(h["site"], 16)
        add(site, arm_branch(site, syms[h["target"]], h["kind"] == "bl"),
            h.get("what", "%s -> %s" % (h["kind"], h["target"])), h["expect"])
    for h in spec.get("movw", []):
        site = int(h["site"], 16)
        w = struct.unpack_from("<I", stock, site)[0]
        old_imm = (w >> 4 & 0xF000) | (w & 0xFFF)
        if w & 0x0FF00000 != 0x03000000 or old_imm != evaluate(h["old"], names):
            sys.exit("movw at %#x: stock %08x is not MOVW #%s" % (site, w, h["old"]))
        imm = evaluate(h["new"], names)
        if not 0 <= imm <= 0xFFFF:
            sys.exit("movw at %#x: immediate %#x" % (site, imm))
        new = (w & 0xFFF0F000) | (imm & 0xF000) << 4 | (imm & 0xFFF)
        add(site, struct.pack("<I", new), h.get("what", "movw #%#x -> #%#x" % (old_imm, imm)))
    for wd in spec.get("words", []):
        addr = evaluate(wd["addr"], names)
        val = evaluate(wd["symbol"] if "symbol" in wd else wd["value"], names)
        add(addr, struct.pack("<I", val & 0xFFFFFFFF), wd.get("what", ""), wd["expect"])
    for h in spec.get("addr32", []):
        # MOVW/MOVT pair loading a 32-bit address: check the stock value, load a new one
        lo, hi = int(h["movw"], 16), int(h["movt"], 16)
        wl, wh = struct.unpack_from("<I", stock, lo)[0], struct.unpack_from("<I", stock, hi)[0]
        if wl & 0x0FF00000 != 0x03000000 or wh & 0x0FF00000 != 0x03400000 or \
                (wl >> 12 & 15) != (wh >> 12 & 15):
            sys.exit("addr32 at %#x/%#x: not a MOVW/MOVT pair" % (lo, hi))
        old_v = ((wh >> 4 & 0xF000) | (wh & 0xFFF)) << 16 | (wl >> 4 & 0xF000) | (wl & 0xFFF)
        if old_v != evaluate(h["old"], names):
            sys.exit("addr32 at %#x: stock value %#x != %s" % (lo, old_v, h["old"]))
        v = evaluate(h["symbol"] if "symbol" in h else h["value"], names) & 0xFFFFFFFF
        for site, w, imm in ((lo, wl, v & 0xFFFF), (hi, wh, v >> 16)):
            add(site, struct.pack("<I", (w & 0xFFF0F000) | (imm & 0xF000) << 4 | (imm & 0xFFF)),
                h.get("what", "addr32 %#x -> %#x" % (old_v, v)))
    for h in spec.get("insns", []):
        # raw instruction replacement (hex words, little-endian as in memory)
        add(int(h["site"], 16), bytes.fromhex(h["new"]), h.get("what", "insn"), h["expect"])
    for h in spec.get("bytes", []):
        new = bytes.fromhex(h["new"])
        addr = int(h["addr"], 16)
        exp = h.get("expect", "00" * len(new))
        add(addr, new, h.get("what", "bytes"), exp)

    seen = {}
    for p in patches:
        a = int(p["address"], 16)
        for k in range(a, a + len(p["new"]) // 2):
            if k in seen:
                sys.exit("patches overlap at %#x: %s / %s" % (k, seen[k], p["what"]))
            seen[k] = p["what"]
    json.dump({"name": "xpro1-mod", "patches": patches},
              open(os.path.join(OUT, "patches.json"), "w"), indent=1)
    ram = bytearray(stock)
    for p in patches:
        a = int(p["address"], 16)
        new = bytes.fromhex(p["new"])
        ram[a:a + len(new)] = new
    open(os.path.join(OUT, "ram.bin"), "wb").write(ram)
    with open(os.path.join(OUT, "map.txt"), "w") as f:
        for k, v in sorted(syms.items(), key=lambda kv: kv[1]):
            f.write("%08x %s\n" % (v, k))
    print("resident %d bytes (%d free), section-2 tail %d bytes (%d free), %d patches" % (
        len(blob), RES_HI - RES_LO - len(blob), len(s2blob), S2_HI - S2_LO - len(s2blob),
        len(patches)))
    return patches


if __name__ == "__main__":
    build()
