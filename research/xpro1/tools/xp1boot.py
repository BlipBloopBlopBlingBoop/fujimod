#!/usr/bin/env python3
"""Boot emulator for the X-Pro1 3.82 firmware (EXR Processor Pro, 2x Cortex-R5F).

Runs the stock native loader from 0x4000 over the verified flat RAM image, with
fujimod's "preloaded" recipe edits applied in emulator memory only (the image
file on disk is never changed). Both cores share DRAM (and its uncached alias at
0x40000000), the system SRAM and the 64 KiB SRAM at 0xFFFF0000.

Hardware that is modelled is described next to its class, with the firmware
code it was derived from. Everything else is a logged register file.
STAND-INS replace firmware steps whose other party is not modelled; every run
prints each one that was used, so a stand-in is never mistaken for a pass.

usage: xp1boot.py RAM_IMAGE MANIFEST [--insns N] [--chunk N]
"""
import argparse
import collections
import heapq
import ctypes
import json
import struct

from unicorn import (Uc, UcError, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_MEM_UNMAPPED,
                     UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_INTR, UC_PROT_ALL)
import unicorn.arm_const as A
from unicorn.arm_const import (UC_CPU_ARM_CORTEX_R5F, UC_ARM_REG_PC, UC_ARM_REG_LR,
                               UC_ARM_REG_SP, UC_ARM_REG_CPSR, UC_ARM_REG_SPSR,
                               UC_ARM_REG_R0, UC_ARM_REG_R1)

GPR = [A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3, A.UC_ARM_REG_R4,
       A.UC_ARM_REG_R5, A.UC_ARM_REG_R6, A.UC_ARM_REG_R7, A.UC_ARM_REG_R8, A.UC_ARM_REG_R9,
       A.UC_ARM_REG_R10, A.UC_ARM_REG_R11, A.UC_ARM_REG_R12, A.UC_ARM_REG_SP, A.UC_ARM_REG_LR,
       A.UC_ARM_REG_PC]


def cond_passes(cond, cpsr):
    n, z, c, v = (cpsr >> 31) & 1, (cpsr >> 30) & 1, (cpsr >> 29) & 1, (cpsr >> 28) & 1
    table = {0: z, 1: not z, 2: c, 3: not c, 4: n, 5: not n, 6: v, 7: not v,
             8: c and not z, 9: (not c) or z, 10: n == v, 11: n != v,
             12: (not z) and n == v, 13: z or n != v, 14: True}
    return bool(table.get(cond, True))

DRAM = 0x10000000          # 256 MiB (catalog body.json)
UNCACHED = 0x40000000      # uncached alias of DRAM (catalog soc.json)
SRAM = 0xFFF00000          # 4 KiB system SRAM (catalog soc.json)
HISRAM = 0xFFFF0000        # 64 KiB shared SRAM: core1 high vectors (kernel1 0xD003C writes
                           # its vector literals here) and spinlocks (kernel 0x40438)

# Every "mrc p14,0,r1,c2,c0,0" in the image (core identity; soc.json cp14_identity
# 0x4003 on core0, 0x5003 on core1). The CPU model does not implement it.
CORE_ID_READS = (0x42BC, 0x142BC, 0x42C88, 0xD2C88, 0x8A5E08)
CP14_IDENTITY = (0x4003, 0x5003)
VECTOR_BASE = (0x00000000, 0xFFFF0000)     # kernel 0x40020: core0 low, core1 high vectors
# Core1 waits in the boot ROM; the loader wakes it at 0x47D4 by raising soft interrupt 90 on
# core1's controller (0xFFFB40C8 bit 26). (0xFFF88028 bit 24, written only when no card is
# present, is SD slot power, not the core release as first assumed.)
CORE1_RELEASE = (0xFFFB40C8, 0x04000000)

# Exclusive load/store sites (static scan of all code sections). Each core is a
# separate CPU model, so the hardware exclusive monitor is modelled here: a strex
# fails if the word changed since this core's ldrex (another core took the lock).
LDREX_SITES = (0x42CA4, 0x42CD0, 0x43F60, 0xD2CA4, 0xD2CD0, 0xD3F1C, 0x8A5E24, 0x8A5E50)
STREX_SITES = (0x42CB4, 0x42CE0, 0x43F68, 0xD2CB4, 0xD2CE0, 0xD3F24, 0x8A5E34, 0x8A5E60)

NAND_BLOCK = 0x20000       # 128 KiB logical block (read API 0x8631D0 counts blocks)
NAND_READ_API = 0x8631D0   # (lblk < 0x400, nblocks, buf, flags, [sp]=mode) -> 0 = ok
NAND_MAP = 0x9DE9E8        # u16 logical -> physical block map (identity on this image)
# Adjustment parameters: NAND block 0x57 is loaded to 0x40D3B580 at boot and read byte-wise
# by 0x857BE0(id). The update file carries a DEFAULT block; a real camera has its own
# factory-written one, which we do not have (no NAND dump). Some values are zero in the
# default block although the firmware divides by them, so the emulator overrides them
# with plausible values. Emulation only: nothing here goes into a flash file.
ADJUST_BLOCK = 0x57
ADJUST_OVERRIDES = {
    # 0x932F: weight of the newest sample in the AE running average (calc A 0x114EF68,
    # divisor = weight + history count at 0x114F288). 0 with an empty history is a
    # division by zero: core 1 traps in 0x43BA8 and AE never completes, so saclac never
    # finishes and the FILM SIMULATION submenu (GUI mode 0x2340) never draws.
    0x932F: 1,
}
DIV0_TRAP = 0x43BA8        # __aeabi_idiv by zero -> svc 0x1010; b . (fatal)
KLOG_FN = 0x96CF9C         # kernel event log (id, text); see Core on_klog
DEFAULT_DAT = __import__("os").path.join(
    __import__("os").path.dirname(__import__("os").path.dirname(
        __import__("os").path.abspath(__file__))), "fw", "FPUPDATE.DAT")


def nand_from_dat(path):
    """NAND content = update payload (from 0x25C, length u32 at 0x240) XOR 0xFF.
    Section table entries (RAM 0x770040, NAND offsets) confirm the layout."""
    raw = open(path, "rb").read()
    n = struct.unpack_from("<I", raw, 0x240)[0]
    return raw[0x25C:0x25C + n].translate(bytes(range(255, -1, -1)))


STANDINS = {
    0x4760: (0, "loader: installed-image header probe (NAND page 0x2480000, "
                "marker 0xAAAA at +0x1e); images are preloaded instead"),
}
SKIPS = {
    0x491C: (0x4928, "loader: waits for word 0x40021444 to leave 0x22b; no code in "
                     "the image writes it (boot ROM or hardware side, not modelled)"),
}


class IntC:
    """Per-core interrupt controller, 96 lines (kernel0 driver 0x42A44-0x43A80).

    +0x060 type (1 bit/line)     +0x080 enable, write-1-set   +0x0A0 enable, write-1-clear
    +0x0C0 soft set (0x42E2C)    +0x0E0 soft clear (0x42EE4)  +0x100 attr (1 bit/line)
    +0x120 end of interrupt (0x42F44: clears the in-service bit)
    +0x180 2 bits/line config    +0x1C0 current priority
    +0x200 vector of the interrupt being taken (read acknowledges; 0x431B8)
    +0x230 in-service bits (0x431B8 scans 0x230/0x234/0x238)
    +0x400 + 4n handler address  +0x800 + 4n priority
    Which pending line wins: lowest priority value, then lowest number (assumed).
    """

    def __init__(self, base, name):
        self.base = base
        self.name = name
        self.regs = {}
        self.enable = [0, 0, 0]
        self.pending = [0, 0, 0]
        self.inservice = [0, 0, 0]
        self.taken = collections.Counter()

    def raise_line(self, n):
        self.pending[n >> 5] |= 1 << (n & 31)

    def _best(self):
        best = None
        for w in range(3):
            cand = self.pending[w] & self.enable[w] & ~self.inservice[w]
            b = 0
            while cand:
                if cand & 1:
                    n = w * 32 + b
                    pr = self.regs.get(0x800 + 4 * n, 0)
                    if best is None or pr < best[0]:
                        best = (pr, n)
                cand >>= 1
                b += 1
        return best

    def wants_irq(self):
        if any(self.inservice):
            return False          # no nesting modelled yet
        return self._best() is not None

    def read(self, off):
        if 0x080 <= off < 0x08C:
            return self.enable[(off - 0x80) >> 2]
        if 0x230 <= off < 0x23C:
            return self.inservice[(off - 0x230) >> 2]
        if off == 0x200:
            best = self._best()
            if best is None:
                return self.regs.get(0x400 + 4 * 95, 0)
            n = best[1]
            self.inservice[n >> 5] |= 1 << (n & 31)
            self.pending[n >> 5] &= ~(1 << (n & 31))
            self.taken[n] += 1
            return self.regs.get(0x400 + 4 * n, 0)
        if off == 0x1C0:
            return 0
        return self.regs.get(off, 0)

    def write(self, off, value):
        if 0x080 <= off < 0x08C:
            self.enable[(off - 0x80) >> 2] |= value
        elif 0x0A0 <= off < 0x0AC:
            self.enable[(off - 0xA0) >> 2] &= ~value
        elif 0x0C0 <= off < 0x0CC:
            self.pending[(off - 0xC0) >> 2] |= value
        elif 0x0E0 <= off < 0x0EC:
            self.pending[(off - 0xE0) >> 2] &= ~value
        elif 0x120 <= off < 0x12C:
            self.inservice[(off - 0x120) >> 2] &= ~value
        else:
            self.regs[off] = value


class Timers:
    """Timer block at 0xFFFA9000 (loader 0x5070/0x204E0, kernel tick 0x40F30).

    +0x000 enable: bits 31..16 select, bits 15..0 value (0x00800080 starts channel 7)
    channel n at +0x100*(n+1): +0 control, +4 status, +8 counter, +0xC reload, +0x10 ?
    Counters count down; on passing zero they reload from +0xC and raise line 20+n
    (channel 7 -> line 27, the kernel tick; both cores' kernels enable line 27 and
    handle their own tick in 0x40E74 / 0xD0E74, so it is raised on both controllers).
    Rate: `counts_per_round` counts each time both cores have run one chunk.

    Prescaler (session 19): the block clock is 24 MHz and control bits 0..1 select a
    divider /1, /8, /32, /128 (timer driver 0x7A5C20: 2 ms -> ctrl 0xC000 reload 47999,
    10 ms -> 0xC001 reload 29999, 35 ms -> 0xC002 reload 26249; the kernel tick is
    channel 7, ctrl 0x9001 reload 29999 = 10 ms). `counts_per_round` is calibrated for
    the /8 divider (75 counts at 3 MHz per round = 40000 rounds per second). With
    prescale=True each channel advances 75 * 8 / divider counts per round (fractions
    carried), so all channels share one time base. prescale=False is the old model
    (every channel 75 counts per round), kept for comparison.
    """

    DIVIDERS = (1, 8, 32, 128)

    def __init__(self, machine, counts_per_round, prescale=True):
        self.machine = machine
        self.enable = 0
        self.regs = {}
        self.counts_per_round = counts_per_round
        self.prescale = prescale
        self.frac = [0] * 16               # carried fractions, 1/128 count units
        self.fired = collections.Counter()

    def read(self, off):
        if off == 0:
            return self.enable
        return self.regs.get(off, 0)

    def write(self, off, value):
        if off == 0:
            sel, val = value >> 16, value & 0xFFFF
            self.enable = (self.enable & ~sel) | (val & sel)
        else:
            self.regs[off] = value

    def advance(self):
        for n in range(15):
            if not self.enable >> n & 1:
                continue
            base = 0x100 * (n + 1)
            if self.prescale:
                div = self.DIVIDERS[self.regs.get(base, 0) & 3]
                acc = self.frac[n] + self.counts_per_round * 8 * 128 // div
                step, self.frac[n] = divmod(acc, 128)
            else:
                step = self.counts_per_round
            cnt = self.regs.get(base + 8, 0) - step
            reload = self.regs.get(base + 0xC, 0)
            while cnt < 0:
                if reload == 0:
                    cnt = 0
                    break
                cnt += reload + 1
                self.fired[n] += 1
                line = 20 + n
                for ic in self.machine.intc:
                    ic.raise_line(line)
            self.regs[base + 8] = cnt


class SerialBus:
    """Synchronous serial controller at 0xFFF84000, channel n at +0x40*n (driver 0x7A1D28,
    0x7A17A8, 0x7A1880): +0x0C control (write 0x3311 starts; read bit 9 = done),
    +0x10 receive level, +0x18 receive data, +0x1C transmit data (16-bit word).
    Devices are attached per channel with an exchange(word) -> word method."""

    def __init__(self):
        self.regs = {}
        self.devices = {}
        self.rx = {}
        self.log = collections.Counter()

    def read(self, off):
        ch, reg = off // 0x40, off % 0x40
        if reg == 0x0C:
            # bit 9 = transfer complete (transfers finish at once here, so it stays set;
            # 0x977F58 polls it again after the driver has already read the reply),
            # bit 8 = reply waiting.
            return self.regs.get(off, 0) | 0x200 | (0x100 if ch in self.rx else 0)
        if reg == 0x10:
            return 1 if ch in self.rx else 0
        if reg == 0x14:
            return 0                       # transmit FIFO level: always drained here
        if reg == 0x18:
            return self.rx.pop(ch, 0)
        return self.regs.get(off, 0)

    def write(self, off, value):
        ch, reg = off // 0x40, off % 0x40
        if reg == 0x1C:
            dev = self.devices.get(ch)
            self.log[(ch, value & 0xFFFF)] += 1
            self.rx[ch] = dev.exchange(value & 0xFFFF) if dev else 0
        else:
            self.regs[off] = value


class PowerIC:
    """Power-management chip on serial channel 2 (0x85E5CC read, 0x85E664 read-modify-
    write): word = (reg << 8) | (0x8000 if write) | data; reply low byte = register.
    Register 0x60 bits 7..4 report why the camera powered on (0x855104 decodes them);
    0x10 = power switch: 0x855460 debounces GPIO port 0 bit 0 (switch ON) four times,
    then normal start-up; the app (0x96F844) maps 0x10/0x30 -> 2 (shooting start),
    0x40 -> 1 and 0x80 -> 0 (non-shooting starts)."""

    def __init__(self, regs=None):
        self.regs = dict(regs or {})

    def exchange(self, word):
        reg, data = (word >> 8) & 0x7F, word & 0xFF
        if word & 0x8000:
            self.regs[reg] = data
            return 0
        return (reg << 8) | self.regs.get(reg, 0)


class I2cBus:
    """I2C controller at 0xFFF85000, channel n at +0x40*n (driver 0x85F010-0x85F47C).
    +0x00 control (bit0 reads back as written: enable / disabled), +0x04 data (write: address byte, then data;
    read: received byte), +0x08 command (bit0 enable/stop, bit1 start, bit5 receive one
    byte, bits 2..3 ack setup), +0x18 status (bit0 bus held, bit2 ack, bit3 transmitting).
    Every byte, enable and stop completes at once and raises the channel's line
    (73 for channel 0, 74 for channel 1, via the logical map at 0x84BF14).
    Devices are attached by 7-bit address with write(byte) / read() -> byte."""

    LINES = (73, 74)

    def __init__(self, machine):
        self.machine = machine
        self.regs = {}
        self.devices = {}
        self.target = {}
        self.log = collections.Counter()

    def _irq(self, ch):
        line = self.LINES[ch]
        for ic in self.machine.intc:
            if ic.enable[line >> 5] >> (line & 31) & 1:
                ic.raise_line(line)

    def read(self, off):
        ch, reg = off // 0x40, off % 0x40
        if reg == 0x18:
            addr, rw = self.target.get(ch, (0, 0))
            return 0x5 | (0 if rw else 0x8)
        if reg == 0x04:
            addr, rw = self.target.get(ch, (0, 0))
            dev = self.devices.get(addr)
            return dev.read() if dev else 0
        return self.regs.get(off, 0)

    def write(self, off, value):
        ch, reg = off // 0x40, off % 0x40
        if reg == 0x08:
            events = value & 0x21
            if value & 0x02:
                self.target[ch] = None          # next data write is an address byte
            if events:
                if events & 0x20:
                    addr, rw = self.target.get(ch) or (0, 1)
                self._irq(ch)
            self.regs[off] = value & ~0x23
        elif reg == 0x04:
            if self.target.get(ch) is None:
                self.target[ch] = ((value >> 1) & 0x7F, value & 1)
                self.log[("addr", ch, (value >> 1) & 0x7F, value & 1)] += 1
                dev = self.devices.get((value >> 1) & 0x7F)
                if dev and hasattr(dev, "start"):
                    dev.start(value & 1)
            else:
                addr, rw = self.target[ch]
                dev = self.devices.get(addr)
                self.log[("data", ch, addr, value & 0xFF)] += 1
                if dev:
                    dev.write(value & 0xFF)
            self._irq(ch)
        else:
            self.regs[off] = value


class RegisterChip:
    """Generic I2C register chip: first written byte selects a register, further
    writes store, reads return successive registers."""

    def __init__(self, name, regs=None):
        self.name = name
        self.regs = dict(regs or {})
        self.ptr = 0
        self.first = True

    def start(self, rw):
        if rw == 0:
            self.first = True

    def write(self, b):
        if self.first:
            self.ptr = b
            self.first = False
        else:
            self.regs[self.ptr] = b
            self.ptr = (self.ptr + 1) & 0xFF

    def read(self):
        v = self.regs.get(self.ptr, 0)
        self.ptr = (self.ptr + 1) & 0xFF
        return v


class Dma:
    """DMA controller at 0xFFF61000, channel n at +0x40*n (driver 0x7F040C configure,
    0x7F076C start). +0x00 source, +0x04 destination, +0x08 byte count, +0x10 mode
    (0x33 seen for the fill job 0x7F0C14, whose source is a 32-byte pattern),
    +0x24 status (0 = idle, bit 2 = transfer done; polled by 0x8A8C34 via 0x7F029C),
    +0x28 control (8 = reset, bit0 = start), +0x2C config. Some jobs use a second
    block at +0x0C (source), +0x10 (destination), +0x14 (count).
    A start performs the whole transfer at once and raises the channel's line
    (logical interrupt n -> line 0x43+n via the map at 0x84BF14: channel 0 -> 67).
    Only the modes seen so far are modelled; any other mode is logged and refused."""

    def __init__(self, machine):
        self.machine = machine
        self.regs = {}
        self.jobs = []

    def read(self, off):
        return self.regs.get(off, 0)

    def write(self, off, value):
        ch, reg = off // 0x40, off % 0x40
        self.regs[off] = value
        base = ch * 0x40
        if reg == 0x28 and value & 8:              # channel reset clears the status
            self.regs[base + 0x24] = 0
        if reg == 0x28 and value & 1:
            src, dst = self.regs.get(base, 0), self.regs.get(base + 4, 0)
            n, mode = self.regs.get(base + 8, 0), self.regs.get(base + 0x10, 0)
            self.jobs.append((ch, src, dst, n, mode, self.regs.get(base + 0x2C, 0)))
            mem = self.machine.dram
            def phys(a):
                return a - UNCACHED if a >= UNCACHED else a
            if dst >= 0xF0000000:
                # Transfer into a peripheral FIFO (e.g. the key-click sound: channel 1,
                # source PCM at 0x8F60A4 + second block at +0x0C..+0x14, destination
                # 0xFFFA0010, config 0x40221017; started by 0x8A8C24, which then polls
                # +0x24 bit 2). The data is consumed; nothing to copy.
                pass
            elif mode == 0x33:                     # pattern fill, 32-byte source
                pat = bytes(mem[phys(src):phys(src) + 32])
                d = phys(dst)
                full = (pat * (n // 32 + 1))[:n]
                ctypes.memmove(ctypes.addressof(mem) + d, full, n)
            elif mode == 0:
                ctypes.memmove(ctypes.addressof(mem) + phys(dst),
                               ctypes.addressof(mem) + phys(src), n)
            else:
                return
            self.regs[base + 0x24] = self.regs.get(base + 0x24, 0) | 4   # done
            self.regs[base + 0x28] = value & ~1
            line = 0x43 + ch
            for ic in self.machine.intc:
                if ic.enable[line >> 5] >> (line & 31) & 1:
                    ic.raise_line(line)


class Display:
    """Display controller at 0xFFF50000 (interrupt line 63; handler 0x8F7D78).
    +0x10 interrupt status, write-1-to-clear (the handler writes 0x3FFFF); bit 12 sets
    event flag 0x3C, bits 0..7 set flag 0x3D. +0x18 interrupt enable mask.
    Command lists: +0x80 = list area base (0x42416000; driver: 9 slots of 0x1000 from
    +0x1000). +0x40 = descriptor FIFO push (driver 0x8F7C08): bits 11..0 = slot offset
    >> 12, bits 23..12 = words - 1, bits 27..24 flags, 31..28 channel. The driver puts
    0xFFFFFFFF in a slot's first word and frees the slot once the hardware has written 0
    there (reaper 0x8F7A90 on flag 0x3D). Model: a pushed list is executed on the next
    round (first word := 0, vector graphics model) and raises status bit 0 at once.
    Frames start with the first list push; a frame event (bits 12 and 0) is raised every
    `vsync_rounds` rounds."""

    LINE = 63

    def __init__(self, machine, vsync_rounds):
        self.machine = machine
        self.regs = {}
        self.status = 0
        self.vsync_rounds = vsync_rounds
        self.rounds = 0
        self.frames = 0
        self.started = False
        self.lists = []                    # descriptors pushed since the last frame
        self.lists_done = 0
        self.vg = None                     # VGEngine, attached by Machine when enabled
        self.list_pending = False

    def read(self, off):
        if off == 0x10:
            return self.status
        return self.regs.get(off, 0)

    def write(self, off, value):
        if off == 0x10:
            self.status &= ~value
        else:
            self.regs[off] = value
            if off == 0x40:
                self.started = True
                self.lists.append(value)
                self.list_pending = True

    def run_lists(self):
        base = self.regs.get(0x80, 0) & 0x0FFFFFFF
        dram = self.machine.dram
        for desc in self.lists:
            addr = base + ((desc & 0xFFF) << 12)
            if base and addr + 4 <= len(dram):
                if self.vg is not None:
                    self.execute(base, addr, desc)
                dram[addr:addr + 4] = b"\0\0\0\0"
            self.lists_done += 1
        self.lists = []

    def execute(self, base, addr, desc):
        """Run a pushed command list on the vector graphics model (scripts/xp1vg.py).
        Slot 0 holds the driver's context list (render target, scissor, defaults; built
        by 0x8FF4B0); it is never pushed through the FIFO, so it is applied whenever its
        contents change (assumption: the hardware reloads it before the next job)."""
        dram = self.machine.dram
        ctx = struct.unpack_from("<64I", bytes(dram[base:base + 256]))
        if ctx[0] == 0xFFFFFFFF and ctx != self.vg.last_context:
            self.vg.last_context = ctx
            self.vg.run(list(ctx))
        n = (((desc >> 12) & 0xFFF) + 1) * 4
        words = struct.unpack_from("<%dI" % n, bytes(dram[addr:addr + 4 * n]))
        self.vg.run(list(words))

    def tick(self):
        if self.list_pending:
            # The engine finishes a list long before the next frame: execute pushed
            # lists on the next round and report completion (status bit 0) right away,
            # so the driver's reaper frees the slot without waiting for a vsync.
            self.list_pending = False
            self.run_lists()
            self.status |= 0x1 & self.regs.get(0x18, 0xFFFFFFFF)
            if self.status:
                for ic in self.machine.intc:
                    if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                        ic.raise_line(self.LINE)
        self.rounds += 1
        if self.rounds < self.vsync_rounds:
            return
        self.rounds = 0
        # Display output channel 1 frame interrupt: logical irq 0xA = line 43, handler
        # 0x88B7DC -> 0x88B398(1) (channel block 0xA44830 + 0x60: pushes the shadow
        # registers 0xA436EC + 0x8A0 to 0xFFF27xxx, then runs the per-frame callbacks,
        # e.g. 0x88BE60(1, 4, cb) used by the display start 0x891E40). The output scans
        # from power-up, so it does not wait for a command list. Start-up module 0x0102
        # also waits for it (milestone 0x11020000).
        # Lines 42 and 40 are the frame (vsync) edges used by the display driver's request
        # list 0xA43590 (0x887888 queues a callback after N frames): logical irq 6/7 ->
        # line 42 (rising/falling), handler 0x887B60; 8/9 -> line 40, handler 0x887DA4.
        # The display start 0x891E40 needs them (0x891DF8 -> 0x887888 -> 0x89234C ->
        # callback, e.g. start-up message 0x4201). Same free-running frame rate here.
        for line in (40, 42, 43):
            for ic in self.machine.intc:
                if ic.enable[line >> 5] >> (line & 31) & 1:
                    ic.raise_line(line)
        if not self.started:
            return                         # driver has not pushed a list yet
        self.run_lists()
        self.frames += 1
        self.status |= 0x1001 & self.regs.get(0x18, 0xFFFFFFFF)
        if self.status:
            for ic in self.machine.intc:
                if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                    ic.raise_line(self.LINE)


class PowerMicro(RegisterChip):
    """I2C 0x30 "PWIC" (task 'pwic' 0x85E288). Reads of status registers go through
    0x85DFC4, which reads 4 bytes and retries until the last byte has bit 7 set
    (reply valid); that byte also carries the value. Modelled that way."""

    def __init__(self):
        super().__init__("pwic")
        self.nread = 0

    def start(self, rw):
        super().start(rw)
        if rw == 1:
            self.nread = 0

    def write(self, b):
        if not self.first and 0x20 <= self.ptr <= 0x3B:
            b &= 0x7F                   # bit 7 is the reply-valid flag, not data
        super().write(b)

    def read(self):
        reg = self.ptr
        v = super().read() & 0x7F
        self.nread += 1
        if self.nread == 4:
            return 0x80 | (self.regs.get(reg - 3, 0) & 0x7F)
        return v


class Gpio:
    """GPIO block at 0xFFF89000, port n at +0x40*n; +0x14 is the input register.
    Inputs are fixed per port (dict); everything else is a register file.
    +0x00 is the output latch, written with a mask in bits 31..16 (bit n+16 enables bit n),
    e.g. 0x00400040 sets port bit 6; output(port) returns the latch (all ones before
    the first write, so chip selects start deasserted)."""

    def __init__(self, inputs=None):
        self.regs = {}
        self.inputs = dict(inputs or {})
        self.out = {}
        self.listeners = []                # fn(port, old, new) on output latch changes

    def read(self, off):
        port, reg = off // 0x40, off % 0x40
        if reg == 0x14:
            return self.inputs.get(port, 0)
        return self.regs.get(off, 0)

    def write(self, off, value):
        self.regs[off] = value
        port, reg = off // 0x40, off % 0x40
        if reg == 0:
            mask = value >> 16
            old = self.output(port)
            self.out[port] = (old & ~mask) | (value & mask)
            if self.out[port] != old:
                for fn in self.listeners:
                    fn(port, old, self.out[port])

    def output(self, port):
        return self.out.get(port, 0xFFFF)


class AuxUnit:
    """Unit at 0xFFFA8000 with two start/done channels (+0 used by the loader at 0x44DC,
    +4 by the app at 0x7A085C). Bit 24 = start, bit 26 = done (read). The app configures
    +4 (table 0x812240) and +0x44, sets bit 24, then waits up to 100 ms for interrupt
    line 72 (logical id 0x42, handler 0x7A0744). Start-up step 0x9726B4 needs that before
    it starts the switch/key scanner (0x85AE78). Assumption: one completion per start."""

    LINE = 72

    def __init__(self, machine, delay_rounds=400):
        self.machine, self.delay = machine, delay_rounds
        self.regs, self.pending = {}, None
        self.adc = list(self.ADC_DEFAULT)

    # ADC results, 10 bit, channel n at +0x10+4n (read by 0x7A07C0 into the cache at
    # 0x9DE7C8; ranges in the signal table 0x85B834). Assumed power-on state: ch1 switch
    # middle position (id 0x16), ch3 shutter dial at 1/125 s (id 0x322, range
    # 0x17F..0x1B9; ids 0x31C A .. 0x32B B, top range = B bulb), ch4 exposure
    # compensation at the middle (id 0x332, 0 EV), others mid-scale. Button ladders at
    # their released levels, which the release filter 0x858808 requires: ch6 keys
    # (UP/DOWN/LEFT/RIGHT, flag 0x10) release only at <= 0x64, ch7 keys (flag 0x40)
    # only inside 0x338..0x354. (With 0x3FF a pressed key never released.)
    ADC_DEFAULT = (0x300, 0x230, 0x300, 0x19C, 0x203, 0x300, 0x020, 0x346)

    def read(self, off):
        if 0x10 <= off < 0x30:
            return self.adc[(off - 0x10) // 4]
        v = self.regs.get(off, 0)
        return v | 0x04000000 if off in (0, 4) else v

    def write(self, off, value):
        if off == 4 and value & 0x01000000 and not self.regs.get(4, 0) & 0x01000000:
            self.pending = self.delay
        self.regs[off] = value

    def tick(self):
        if self.pending is None:
            return
        self.pending -= 1
        if self.pending > 0:
            return
        self.pending = None
        for ic in self.machine.intc:
            if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                ic.raise_line(self.LINE)


class NandCtl:
    """NAND controller at 0xFFF46000 (driver 0x930A44..0x933CDC). The driver registers
    logical irq 0x3D (line 57, handler 0x92FFAC, which only wakes the waiting task) and
    starts an operation by writing +0x08 with bit 23 set; it then waits for line 57.
    Model: complete every started operation after a short delay. The spare/data window
    +0x400..+0x7FF reads as erased flash. No data is transferred by this model yet
    (reads through the API 0x8631D0 are served by Machine.nand_read instead)."""

    LINE = 57

    def __init__(self, machine, delay_rounds=2):
        self.machine, self.delay = machine, delay_rounds
        self.regs, self.pending, self.ops = {}, None, 0

    def read(self, off):
        if 0x400 <= off < 0x800:
            return 0xFFFFFFFF
        return self.regs.get(off, 0)

    def write(self, off, value):
        self.regs[off] = value
        if off == 0x08 and value & 0x800000:
            self.pending = self.delay
            self.ops += 1

    def tick(self):
        if self.pending is None:
            return
        self.pending -= 1
        if self.pending > 0:
            return
        self.pending = None
        for ic in self.machine.intc:
            if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                ic.raise_line(self.LINE)


class SensorSync:
    """Sensor sync/timing block at 0xFFF10000 (driver 0x7EDA40.., module 'CCDIF').
    imgdc (msg 0x3714) programs +0x64..+0x78 (timing), enables +0x4F8 = 0x10002 and
    starts with +0x58 = 1 (+0x5C = 1). It then waits for logical irq 0x26 = line 35
    (handler 0x976720, which reads +0x4F8 bit 1 via 0x7EDA80 and writes +0x4F4).
    Model: while started, one sync event per display frame period: set +0x4F8 bit 1 and
    raise line 35. Assumption: the sensor runs at the display frame rate."""

    LINE = 35

    # The block also has a serial engine that sends register writes to the image
    # sensor: +0x80 mode and +0x84 format (0x7EE270), +0x88 received data (0x7ED990),
    # +0x7C bit 0 = start (0x7ED7A0) and busy; the caller 0x10D3290 polls 0x7ED9FC until
    # it reads clear ten times in a row. Model: every transfer finishes at once.
    def __init__(self, machine, period_rounds):
        self.machine, self.period = machine, period_rounds
        self.regs, self.rounds, self.events = {}, 0, 0
        self.serial_starts = 0
        self.units = []                    # (phase in eighths of a frame, FrameUnit)
        self.dma_starts, self.dma_done = 0, 0

    # DMA write channels (session 19): channel n at +0x300 + 0x180n: +0x04 bit 0 enable
    # (channel 0 only, 0x7EDC38), +0x0C interrupt acknowledge (write 1 clears status
    # bits 0..2, 0x7EDBB0), +0x20 control (bits 28..30 interrupt enables, 0x7EDBF4),
    # +0x24 destination, +0x28 count, +0x2C size. Both channels interrupt on logical
    # 0x23 = line 32 (table 0x7F0210; handlers 0x7EDCA4 / 0x7EDCD4 call the callbacks
    # at 0x9D6D8C+0x10 / +0x14). The still statistics job (imgdc 0x10BD568, completion
    # 0x1193DD8 -> imgdc message 0x3708 -> saclac code 0x5B) starts the block with
    # +0x04 = 0x10001 and waits for that interrupt.
    # Model (assumption): one frame period after a start, every channel whose bit-28
    # interrupt is enabled completes (status bit 0) and line 32 is raised.
    DMA_LINE = 32

    def _dma_complete(self):
        hit = False
        for ch in range(2):
            ctl = self.regs.get(0x320 + 0x180 * ch, 0)
            if ctl & 0x10000000:
                self.regs[0x308 + 0x180 * ch] = self.regs.get(0x308 + 0x180 * ch, 0) | 1
                hit = True
        if hit:
            self.dma_done += 1
            self._raise(self.DMA_LINE)

    def read(self, off):
        if off == 0x7C:
            return self.regs.get(off, 0) & ~1
        return self.regs.get(off, 0)

    # Five timing channels at +0xA0 + 32n (driver ids 0x12..0x16): bits 0..1 mode,
    # bit 16 busy, bit 31 flag. 0xF6C268 writes mode 2 to the chosen channels (0x7EEEB8)
    # and then +0x134 bit 0 (0x7EEBAC, "apply"); 0x10D2FA0 waits until each of them
    # reads mode 3. Model (assumption): apply moves mode 2 -> 3 at once (started).
    def write(self, off, value):
        if off in (0x30C, 0x48C):
            st = 0x308 + (off - 0x30C)
            self.regs[st] = self.regs.get(st, 0) & ~value
            return
        self.regs[off] = value
        if off == 0x04 and value & 1:
            self.dma_starts += 1
            self.machine.after(self.period, self._dma_complete)
        if off == 0x7C and value & 1:
            self.serial_starts += 1
        if off == 0x134 and value & 1:
            for n in range(5):
                a = 0xA0 + 32 * n
                if self.regs.get(a, 0) & 3 == 2:
                    self.regs[a] |= 3
            self.applies = getattr(self, "applies", 0) + 1

    # Two more sync interrupts: line 33 (handler 0x976868, acks +0x4F4 bit 0, then calls
    # the callback at 0xA7CEE0+0x118) and line 34 (0x976820, callback at +0x11C). The
    # imaging start (0x11ADABC) busy-waits until the line-33 callback (0x11AD9E0) and
    # then the line-34 callback (0x11ADA74) have both run, so 33 comes first in a frame.
    # Model (assumption): 33 with the frame sync, 34 half a period later.
    EARLY, LATE = 33, 34

    def _raise(self, line):
        for ic in self.machine.intc:
            if ic.enable[line >> 5] >> (line & 31) & 1:
                ic.raise_line(line)

    def tick(self):
        if not self.regs.get(0x58, 0) & 1:
            return
        self.rounds += 1
        if self.rounds == max(1, self.period // 2):
            self._raise(self.LATE)
        for phase, unit in self.units:
            if self.rounds == max(1, self.period * phase // 8):
                unit.frame()
        if self.rounds < self.period:
            return
        self.rounds = 0
        self.events += 1
        self.regs[0x4F8] = self.regs.get(0x4F8, 0) | 2
        self._raise(self.LINE)
        self._raise(self.EARLY)


class FrameUnit:
    """Imaging units that interrupt once per sensor frame while enabled. Generic
    register file plus a write-1-to-clear interrupt status; SensorSync calls frame()
    at the unit's phase of every frame. Subclasses say where the bits live.

    Unit 0xFFF20000 (driver 0x7F6400..0x7F6C00, line 38, handler 0x7F69E4 acks status
    bit 0 through +0x68 and calls the callback at 0x9D6E24): +0 bit 0 enable (bit 12
    reset, bit 16 run); +0x64/+0x68 status (write 1 to clear); +0x6C interrupt enable.
    The stop code 0x7F6A10 clears bit 0 and polls until +0 bit 0 reads 1, so bit 0
    reads 1 (stopped at once). Assumption: it signals the end of every frame (the
    sensor data capture), at 3/4 of the frame period."""

    LINE = 38

    def __init__(self, machine):
        self.machine = machine
        self.regs, self.status, self.frames = {}, 0, 0

    def read(self, off):
        if off == 0:
            return self.regs.get(0, 0) | 1
        if off in (0x64, 0x68):
            return self.status
        return self.regs.get(off, 0)

    def write(self, off, value):
        if off == 0x68:
            self.status &= ~value
        else:
            self.regs[off] = value

    def _raise(self, line):
        for ic in self.machine.intc:
            if ic.enable[line >> 5] >> (line & 31) & 1:
                ic.raise_line(line)

    def frame(self):
        if self.regs.get(0, 0) & 1:
            self.frames += 1
            self.status |= 1
            if self.regs.get(0x6C, 0) & 1:
                self._raise(self.LINE)


class FrameUnit2(FrameUnit):
    """Unit 0xFFF22000 (driver 0x7F8854..0x7F8D00, line 39 = logical 0x2A, handler
    0x7F8944): parameters at +0x100..+0x600 are rewritten every frame; two channels at
    +0x800 and +0x900: +0x84 bit 0 run, +0x8C busy bits 0..2 and +0x90 count (read 0
    = idle; the stop code 0x7F8A6C waits for +0x90 == 0), +0xF4 bit 0 interrupt status
    (write 1 clears; the handler writes 1 and waits for 0), +0xF8 bit 28 interrupt
    enable. Assumption: a running channel completes once per frame, after unit 20."""

    LINE = 39

    def __init__(self, machine):
        super().__init__(machine)
        self.chan_status = [0, 0]

    def read(self, off):
        ch, reg = (off - 0x800) >> 8, off & 0xFF
        if 0x800 <= off < 0xA00:
            if reg in (0x8C, 0x90):
                return 0
            if reg == 0xF4:
                return self.chan_status[ch]
        return self.regs.get(off, 0)

    def write(self, off, value):
        ch, reg = (off - 0x800) >> 8, off & 0xFF
        if 0x800 <= off < 0xA00 and reg == 0xF4:
            self.chan_status[ch] &= ~value
            return
        self.regs[off] = value

    def frame(self):
        fire = False
        for ch in (0, 1):
            base = 0x800 + 0x100 * ch
            if self.regs.get(base + 0x84, 0) & 1:
                self.chan_status[ch] |= 1
                fire = fire or bool(self.regs.get(base + 0xF8, 0) & 0x10000000)
        if fire:
            self.frames += 1
            self._raise(self.LINE)


class MotorDriver:
    """Two-channel stepping motor driver on serial channel 0, chip select GPIO port 2
    bit 6 (low = selected; soft serial channel 3 = controller 2 slot 3, 0x9783F0).
    Used by the mechanism task (mailbox 0x45, messages 0x5500..0x5502, state block
    0xA864A4, handlers 0x9AE264): an OVF/finder mechanism homed at power-on.
    Words are 16 bits. Registers 0, 9..0xF and 0x18..0x1A take a 4-bit address
    (word & 0xF000) and 12 data bits, 1..8 and 0x10..0x17 a 7-bit address (word & 0xFE00)
    and 9 data bits (firmware table 0x9AB85C; field table 0x9AB724).
    Channel B: register 0x18 bits 9..0 = step count (field 0x21), bits 11/10 = mode
    (fields 0x1F/0x20), written by 0x9ACD48. A nonzero count starts a move; when it ends
    the driver's done output gives a falling edge on line 12 (logical irq 0x49, event
    0x1B, mode 2 = falling edge), which 0x9AD274 turns into code 0 for the state machine
    (state 4 handler 0x9ACEFC -> state 5 -> 10 ms settle -> done, 0x9ADAD0).
    Assumptions: every move completes; `rounds_per_step` sets the speed; channel A
    (register 9) moves are recorded but raise nothing (its done line is unknown)."""

    LINE = 12
    TABLE = ((0x0000, 0xF000, 0x00), (0x1000, 0xFE00, 0x01), (0x1200, 0xFE00, 0x02),
             (0x1400, 0xFE00, 0x03), (0x1600, 0xFE00, 0x04), (0x1800, 0xFE00, 0x05),
             (0x1A00, 0xFE00, 0x06), (0x1C00, 0xFE00, 0x07), (0x1E00, 0xFE00, 0x08),
             (0x2000, 0xF000, 0x09), (0x3000, 0xF000, 0x0A), (0x4000, 0xF000, 0x0B),
             (0x5000, 0xF000, 0x0C), (0x6000, 0xF000, 0x0D), (0x7000, 0xF000, 0x0E),
             (0x8000, 0xF000, 0x0F), (0x9000, 0xFE00, 0x10), (0x9200, 0xFE00, 0x11),
             (0x9400, 0xFE00, 0x12), (0x9600, 0xFE00, 0x13), (0x9800, 0xFE00, 0x14),
             (0x9A00, 0xFE00, 0x15), (0x9C00, 0xFE00, 0x16), (0x9E00, 0xFE00, 0x17),
             (0xA000, 0xF000, 0x18), (0xB000, 0xF000, 0x19), (0xC000, 0xF000, 0x1A))

    def __init__(self, machine, rounds_per_step=2):
        self.machine, self.rounds_per_step = machine, rounds_per_step
        self.regs, self.other, self.moves = {}, {}, []
        self.remaining = None

    def exchange(self, word):
        for prefix, mask, reg in self.TABLE:
            if word & mask == prefix:
                data = word & ~mask & 0xFFFF
                self.regs[reg] = data
                if reg in (0x09, 0x18) and data & 0x3FF:
                    self.moves.append((reg, data))
                    if reg == 0x18:
                        self.remaining = max(1, (data & 0x3FF) * self.rounds_per_step)
                return 0
        self.other[word >> 9] = word & 0x1FF
        return 0

    def tick(self):
        if self.remaining is None:
            return
        self.remaining -= 1
        if self.remaining > 0:
            return
        targets = [ic for ic in self.machine.intc
                   if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1]
        if not targets:
            self.remaining = 1        # done output stays latched until the line is enabled
            return
        self.remaining = None
        for ic in targets:
            ic.raise_line(self.LINE)


class RegisterFile16:
    """Placeholder for a chip we have not decoded: accepts words, replies 0."""

    def __init__(self, name):
        self.name = name
        self.words = collections.Counter()

    def exchange(self, word):
        self.words[word] += 1
        return 0


class SpiRegChip:
    """Chip with 32-bit registers behind 16-bit serial words (the 'CCDIF' sensor
    interface on serial channel 2, chip select GPIO port 8 bit 3 = serial port 7 in
    the table 0x812330, opened at 0x8002F4; driver 0x7FF8A8 read, 0x7FFB70 write,
    0x7FF550/0x7FF4D8 word I/O).
    A transaction (chip select low) starts with an address word, bit 15 = write; then
    data words in (high half, low half) pairs, the address advancing after each pair.
    Reads clock the register out the same way. Register 0 is control/status: after the
    driver sets bits 24 and 20 (0x7FFE30) it waits for bit 28, modelled as ready at
    once (assumption: PLL/oscillator lock)."""

    # Operations the init code 0x7FFE30 starts and then polls for; all modelled as
    # finishing at once (assumption: they are internal clock/RAM set-up steps):
    #   write 0x470 (any value)  -> 0x471 bit 0 set     (polled at 0x7FFF0C)
    #   write 0x46E with bit 0   -> 0x46F bit 0 set     (polled at 0x8000AC)
    # Register 0xC00 bit 0 = done/sync flag. The driver clears it and polls bit 0 through
    # the shadow 0x9D6EC0 (0x800A90). The first wait of a shot is for the still readout
    # (set by StillShutter); register 0x2000 bit 4 going 0 -> 1 marks the start of a
    # shot ("exposure pending").
    # Registers 0xC02..0xC0D describe a transfer (0xC0A = DRAM address) and 0xC01 bits
    # 0..2 start it (mode 4 seen, writer 0x800AF8). The process-list step 0xF680B4 waits
    # for the exposure timer (event flag 0x2000), then reads 0xC01 (0x800A3C) and only
    # counts the step as finished when bits 0..2 read 0; otherwise the step's end notice
    # (e.g. 0x91 "CP defect data transfer done") is never sent and the rec job chain
    # stops. Model (assumption): a transfer takes OP_ROUNDS, then the command bits clear
    # and 0xC00 bit 0 is set; a clear of 0xC00 while no exposure is pending is answered
    # by the next sync SYNC_ROUNDS later (the process list waits for it between steps).
    DONE_ON_WRITE = {0x470: (0, 0x471, 1), 0x46E: (1, 0x46F, 1)}
    OP_ROUNDS = 100                    # ~2.5 ms, before the exposure timer expires
    SYNC_ROUNDS = 1333                 # ~1/30 s

    def __init__(self, name, machine=None):
        self.name = name
        self.machine = machine
        self.exposure_pending = False
        self.ops = self.syncs = 0
        self.regs = {}
        self.state = None
        self.addr = self.hi = 0
        self.writing = False
        self.log = collections.Counter()
        self.last_read, self.repeat = None, 0
        self.stuck = set()                 # registers read 5000+ times in a row

    def begin(self):
        self.state = None

    def load(self, addr):
        v = self.regs.get(addr, 0)
        if addr == 0:
            # Register 0 control bits with a matching ready/lock status bit
            # (assumption: they lock at once): bit 24 -> 28 (polled at 0x7FFE9C),
            # bit 12 -> 29 (set by 0x810D2C, polled by 0x10D2590 via 0x810CBC).
            if v & 0x01000000:
                v |= 0x10000000
            if v & 0x00001000:
                v |= 0x20000000
        return v

    def store(self, addr, value):
        if addr == 0x2000 and value & 0x10 and not self.regs.get(0x2000, 0) & 0x10:
            self.exposure_pending = True
        self.regs[addr] = value
        rule = self.DONE_ON_WRITE.get(addr)
        if rule and (rule[0] == 0 or value & rule[0]):
            self.regs[rule[1]] = self.regs.get(rule[1], 0) | rule[2]
        m = self.machine
        if m is None:
            return
        if addr == 0xC01 and value & 7:
            m.after(self.OP_ROUNDS, self._op_done)
        if addr == 0xC00 and not value & 1 and not self.exposure_pending:
            m.after(self.SYNC_ROUNDS, self._sync)
        # Second transfer unit (session 19): register 0x800 bits 0..2 = command (writer
        # 0x800FE0, idle test 0x800F04), bit 16 = done flag; 0x800F58 clears bit 16 and
        # polls until it reads 1 (process-list step 0xF67FF8 for units whose descriptor
        # 0xF68304+0x34n has +0x10 = 1, e.g. job 0x2B RAID0_COPRO_CRCT_DEF). Model
        # (assumption, same as 0xC00/0xC01): a command finishes OP_ROUNDS later (bits
        # 0..2 clear, bit 16 set); a clear of bit 16 with no command is answered by the
        # next sync SYNC_ROUNDS later.
        if addr == 0x800:
            if value & 7:
                m.after(self.OP_ROUNDS, self._op800_done)
            elif not value & 0x10000:
                m.after(self.SYNC_ROUNDS, self._sync800)

    def _op_done(self):
        self.ops += 1
        self.regs[0xC01] = self.regs.get(0xC01, 0) & ~7
        self.regs[0xC00] = self.regs.get(0xC00, 0) | 1

    def _sync(self):
        self.syncs += 1
        self.regs[0xC00] = self.regs.get(0xC00, 0) | 1

    def _op800_done(self):
        self.ops += 1
        self.regs[0x800] = (self.regs.get(0x800, 0) & ~7) | 0x10000

    def _sync800(self):
        self.syncs += 1
        self.regs[0x800] = self.regs.get(0x800, 0) | 0x10000

    def readout_done(self):
        """Called by StillShutter when the still frame has been read out."""
        self.exposure_pending = False
        self.regs[0xC00] = self.regs.get(0xC00, 0) | 1

    def exchange(self, word):
        if self.state is None:
            self.addr, self.writing, self.state = word & 0x7FFF, bool(word & 0x8000), "hi"
            return 0
        if self.writing:
            if self.state == "hi":
                self.hi, self.state = word, "lo"
                return 0
            self.store(self.addr, (self.hi << 16) | word)
            self.log[("w", self.addr)] += 1
            self.last_read = None
            self.addr, self.state = (self.addr + 1) & 0x7FFF, "hi"
            return 0
        v = self.load(self.addr)
        if self.state == "hi":
            self.state = "lo"
            return v >> 16
        self.log[("r", self.addr)] += 1
        if self.addr == self.last_read:
            self.repeat += 1
            if self.repeat == 5000:
                self.stuck.add(self.addr)
        else:
            self.last_read, self.repeat = self.addr, 0
        self.addr, self.state = (self.addr + 1) & 0x7FFF, "hi"
        return v & 0xFFFF


class CsRouter:
    """Routes one serial channel's words to the chip whose GPIO chip select is low.
    The serial driver's port table 0x812330 (40 bytes per port: hardware channel,
    channel lock semaphore, chip select = port << 16 | bit, active low) gives the map:
      channel 0: port 2 motor driver (p2.6), port 5 unknown chip (p15.1)
      channel 1: port 6 (no chip select)
      channel 2: ports 0/4 power IC (p4.0), port 7 CCDIF sensor interface (p8.3),
                 port 1 (p10.0), port 3 (p2.15)
    Words sent with no known chip select low go to `default` (the early loader talks
    to the power IC that way). Devices with a begin() method get it when their chip
    select goes high again (end of transaction)."""

    def __init__(self, gpio, chips, default):
        self.gpio, self.chips, self.default = gpio, list(chips), default
        self.counts = collections.Counter()
        for port, bit, dev in self.chips:
            if hasattr(dev, "begin"):
                def edge(p, old, new, port=port, bit=bit, dev=dev):
                    if p == port and not old >> bit & 1 and new >> bit & 1:
                        dev.begin()
                gpio.listeners.append(edge)

    def exchange(self, word):
        for port, bit, dev in self.chips:
            if not self.gpio.output(port) >> bit & 1:
                self.counts[getattr(dev, "name", type(dev).__name__)] += 1
                return dev.exchange(word)
        self.counts["default"] += 1
        return self.default.exchange(word)


IDRIVE_SCAN = 0x93C9E0    # FTL area check of drive type 5 (0 = valid; mount 0x93CA78)
IDRIVE_READ = 0x93D47C    # (req: start sector, count, buffer, ftl id) -> 0 = ok
IDRIVE_WRITE = 0x93D60C   # same request layout -> 0 = ok
IDRIVE_SECTORS, IDRIVE_SECTOR = 0x9200, 0x800


def fat16_image(sectors=IDRIVE_SECTORS, size=IDRIVE_SECTOR, per_cluster=4, label=b"NO NAME    "):
    """Header sectors of an empty FAT16 volume (boot sector, both FATs, root directory)
    as {sector: bytes}; every other sector reads as zeros."""
    root_entries, reserved, fats = 512, 1, 2
    root_secs = root_entries * 32 // size
    clusters = sectors // per_cluster
    fat_secs = -(-((clusters + 2) * 2) // size)
    boot = bytearray(size)
    boot[0:3] = b"\xEB\x3C\x90"
    boot[3:11] = b"FUJIFILM"
    struct.pack_into("<HBHBHHBHHHII", boot, 11, size, per_cluster, reserved, fats, root_entries,
                     sectors, 0xF8, fat_secs, 0x20, 8, 0, 0)
    struct.pack_into("<BBBI11s8s", boot, 36, 0x80, 0, 0x29, 0x58505231, label, b"FAT16   ")
    boot[510:512] = b"\x55\xAA"
    out = {0: bytes(boot)}
    for f in range(fats):
        fat = bytearray(size)
        struct.pack_into("<HH", fat, 0, 0xFFF8, 0xFFFF)
        out[reserved + f * fat_secs] = bytes(fat)
    return out


class InternalDrive:
    """The camera's internal FAT drive (file system drive 1, type 5) lives in a NAND area
    behind a flash translation layer (driver 0x93C9E0..0x941xxx, blocks 0x139..0x25D).
    The NAND model holds no data, so the FTL scan finds an empty (unformatted) area, the
    mount fails (result 5 -> drive state 6 -> media state 7 -> app state 3) and the
    shooting screen shows "TURN OFF THE CAMERA / AND TURN ON AGAIN" (message 0x64B).
    A real camera leaves the factory with this area formatted. Stand-in: the FTL scan
    reports a valid area and sector reads/writes (2048-byte sectors, 0x9200 of them, the
    geometry the mount code sets) are served from a sparse sector store that starts as an
    empty FAT16 volume. The firmware's own FAT code runs on top."""

    def __init__(self, machine):
        self.machine = machine
        self.sectors = fat16_image()
        self.reads = self.writes = self.scans = 0

    def _req(self, u):
        a = u.reg_read(UC_ARM_REG_R0)
        return struct.unpack("<4I", bytes(u.mem_read(a, 16)))

    def _ret(self, u, value):
        u.reg_write(UC_ARM_REG_R0, value)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def scan(self, u):
        self.scans += 1
        self._ret(u, 0)

    def read_req(self, u):
        start, count, buf, _ = self._req(u)
        data = b"".join(self.sectors.get(start + i, bytes(IDRIVE_SECTOR)) for i in range(count))
        dst = buf & (DRAM - 1)
        if count and dst + len(data) <= DRAM:
            ctypes.memmove(ctypes.addressof(self.machine.dram) + dst, data, len(data))
        self.reads += count
        self._ret(u, 0 if start + count <= IDRIVE_SECTORS else 0xFFFFFF01)

    def write_req(self, u):
        start, count, buf, _ = self._req(u)
        src = buf & (DRAM - 1)
        raw = bytes(self.machine.dram[src:src + count * IDRIVE_SECTOR])
        for i in range(count):
            self.sectors[start + i] = raw[i * IDRIVE_SECTOR:(i + 1) * IDRIVE_SECTOR]
        self.writes += count
        self._ret(u, 0 if start + count <= IDRIVE_SECTORS else 0xFFFFFF01)


class Peripherals:
    """Register-file stand-in for every MMIO page not claimed by a device, with a log."""

    def __init__(self):
        self.regs = {}
        self.reads = collections.Counter()
        self.writes = collections.Counter()
        self.first = {}
        self.write_log = []
        self.on_write = []
        self.read_models = []      # (lo, hi, fn(addr, size) -> value)
        self.devices = []          # (lo, hi, device) with read(off)/write(off, value)

    def _device(self, addr):
        for lo, hi, dev in self.devices:
            if lo <= addr < hi:
                return lo, dev
        return None, None

    def read(self, uc, offset, size, base, core):
        addr = base + offset
        self.reads[addr & ~0xFFF] += 1
        self.first.setdefault(addr & ~0xFFF, (core, uc.reg_read(UC_ARM_REG_PC)))
        lo, dev = self._device(addr)
        if dev is not None:
            if getattr(dev, "sized", False):           # device wants the access size
                return dev.read(addr - lo, size) & ((1 << (8 * size)) - 1)
            return dev.read(addr - lo) & ((1 << (8 * size)) - 1)
        for lo, hi, fn in self.read_models:
            if lo <= addr < hi:
                return fn(addr, size) & ((1 << (8 * size)) - 1)
        return self.regs.get(addr, 0) & ((1 << (8 * size)) - 1)

    def write(self, uc, offset, size, value, base, core):
        addr = base + offset
        self.writes[addr & ~0xFFF] += 1
        self.first.setdefault(addr & ~0xFFF, (core, uc.reg_read(UC_ARM_REG_PC)))
        if len(self.write_log) < 20000:
            self.write_log.append((core, uc.reg_read(UC_ARM_REG_PC), addr, value))
        lo, dev = self._device(addr)
        if dev is not None:
            if getattr(dev, "sized", False):
                dev.write(addr - lo, value, size)
            else:
                dev.write(addr - lo, value)
        else:
            self.regs[addr] = value
        for cb in self.on_write:
            cb(addr, value)


class Core:
    def __init__(self, machine, index):
        self.index = index
        self.machine = machine
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_ARM, cpu=UC_CPU_ARM_CORTEX_R5F)
        uc.mem_map_ptr(0, DRAM, UC_PROT_ALL, ctypes.addressof(machine.dram))
        uc.mem_map_ptr(UNCACHED, DRAM, UC_PROT_ALL, ctypes.addressof(machine.dram))
        uc.mem_map_ptr(SRAM, 0x1000, UC_PROT_ALL, ctypes.addressof(machine.sram))
        uc.mem_map_ptr(HISRAM, 0x10000, UC_PROT_ALL, ctypes.addressof(machine.hisram))
        self.blocks = collections.Counter()
        self.order = []
        self.seen = set()
        self.exceptions = []
        self.pc = 0x4000
        self.released = index == 0
        self.halted = None
        self.prefetch_aborts = []
        self.irqs_taken = 0
        self.idle_rounds = 0
        self.standin_hits = collections.Counter()
        periph = machine.periph

        def on_unmapped(u, access, addr, size, value, data):
            page = addr & ~0xFFFF
            try:
                u.mmio_map(page, 0x10000,
                           lambda uc_, off, sz, d: periph.read(uc_, off, sz, page, index), None,
                           lambda uc_, off, sz, val, d: periph.write(uc_, off, sz, val, page, index),
                           None)
            except UcError:
                return False
            return True

        def on_block(u, addr, size, data):
            self.blocks[addr] += 1
            if addr not in self.seen:
                self.seen.add(addr)
                self.order.append(addr)

        def on_core_id(u, addr, size, data):
            u.reg_write(UC_ARM_REG_R1, CP14_IDENTITY[index])
            u.reg_write(UC_ARM_REG_PC, addr + 4)

        def on_intr(u, intno, data):
            if intno == 3:
                # Prefetch abort. The app uses MPU permission faults to demand-load code
                # (handler 0x97111C reads IFSR == 0xD and IFAR, loads, returns to retry).
                # Unicorn does not enter the exception when a hook catches it, so do it.
                self.enter_prefetch_abort(u.reg_read(UC_ARM_REG_PC))
                u.emu_stop()
                return
            self.exceptions.append((intno, u.reg_read(UC_ARM_REG_PC)))
            u.emu_stop()

        uc.hook_add(UC_HOOK_MEM_UNMAPPED, on_unmapped)
        if machine.coverage:                 # block counters for report(); slow
            uc.hook_add(UC_HOOK_BLOCK, on_block)
        for a in CORE_ID_READS:
            uc.hook_add(UC_HOOK_CODE, on_core_id, begin=a, end=a)
        uc.hook_add(UC_HOOK_INTR, on_intr)
        self.reservation = None
        self.strex_forced_fail = 0

        def on_ldrex(u, addr, size, data):
            w = struct.unpack("<I", u.mem_read(addr, 4))[0]
            if not cond_passes(w >> 28, u.reg_read(UC_ARM_REG_CPSR)):
                return
            a = u.reg_read(GPR[(w >> 16) & 15])
            self.reservation = (a, bytes(u.mem_read(a, 4)))

        def on_strex(u, addr, size, data):
            w = struct.unpack("<I", u.mem_read(addr, 4))[0]
            if not cond_passes(w >> 28, u.reg_read(UC_ARM_REG_CPSR)):
                return
            a = u.reg_read(GPR[(w >> 16) & 15])
            rd, rt = (w >> 12) & 15, w & 15
            ok = (self.reservation is not None and self.reservation[0] == a
                  and bytes(u.mem_read(a, 4)) == self.reservation[1])
            if ok:
                u.mem_write(a, struct.pack("<I", u.reg_read(GPR[rt])))
                u.reg_write(GPR[rd], 0)
            else:
                u.reg_write(GPR[rd], 1)
                self.strex_forced_fail += 1
            self.reservation = None
            u.reg_write(UC_ARM_REG_PC, addr + 4)

        def on_milestone(u, addr, size, data):
            machine.milestones.append((index, u.reg_read(UC_ARM_REG_R0)))

        uc.hook_add(UC_HOOK_CODE, on_milestone, begin=0x96EEB8, end=0x96EEB8)
        for a_ in LDREX_SITES:
            uc.hook_add(UC_HOOK_CODE, on_ldrex, begin=a_, end=a_)
        for a_ in STREX_SITES:
            uc.hook_add(UC_HOOK_CODE, on_strex, begin=a_, end=a_)
        for fn_addr, (ret, why) in STANDINS.items():
            def on_standin(u, addr, size, data, ret=ret):
                self.standin_hits[addr] += 1
                u.reg_write(UC_ARM_REG_R0, ret)
                u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            uc.hook_add(UC_HOOK_CODE, on_standin, begin=fn_addr, end=fn_addr)
        if machine.nand is not None:
            def on_nand_read(u, addr, size, data):
                machine.nand_read(u)
            uc.hook_add(UC_HOOK_CODE, on_nand_read, begin=NAND_READ_API, end=NAND_READ_API)

        def on_klog(u, addr, size, data):
            # kernel event log 0x96CF9C(id, text): the firmware's own debug trace
            # ("A_REC_SINGLE (00, 00->01)", "Reccf_SvRecSingle", ...); kept in m.klog
            try:
                raw = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1), 48))
                text = raw.split(b"\0")[0].decode("latin1")
            except Exception:
                text = "?"
            machine.klog.append((self.index, u.reg_read(UC_ARM_REG_R0) & 0xFF, text,
                                 u.reg_read(UC_ARM_REG_LR)))
            if len(machine.klog) > 20000:
                del machine.klog[:5000]
        uc.hook_add(UC_HOOK_CODE, on_klog, begin=KLOG_FN, end=KLOG_FN)

        def on_div0(u, addr, size, data):
            lr = u.reg_read(UC_ARM_REG_LR)
            machine.traps.append(("div0", self.index, lr))
            if len(machine.traps) <= 5:
                print("TRAP: division by zero on core %d, caller lr=%#x" % (self.index, lr))
        uc.hook_add(UC_HOOK_CODE, on_div0, begin=DIV0_TRAP, end=DIV0_TRAP)
        if machine.idrive is not None:
            for a_, name in ((IDRIVE_SCAN, "scan"), (IDRIVE_READ, "read_req"),
                             (IDRIVE_WRITE, "write_req")):
                def on_idrive(u, addr, size, data, name=name):
                    getattr(machine.idrive, name)(u)     # looked up per call (probes may wrap)
                uc.hook_add(UC_HOOK_CODE, on_idrive, begin=a_, end=a_)
        for skip_addr, (target, why) in SKIPS.items():
            def on_skip(u, addr, size, data, target=target):
                self.standin_hits[addr] += 1
                u.reg_write(UC_ARM_REG_PC, target)
            uc.hook_add(UC_HOOK_CODE, on_skip, begin=skip_addr, end=skip_addr)
        uc.reg_write(UC_ARM_REG_CPSR, 0x400001D3)   # SVC, IRQ/FIQ masked (soc.json pstate)

    def take_irq(self):
        """ARM IRQ exception entry at an instruction boundary."""
        u = self.uc
        cpsr = u.reg_read(UC_ARM_REG_CPSR)
        ret = self.pc & ~1
        u.reg_write(UC_ARM_REG_CPSR, (cpsr & ~0x3F) | 0x92)      # IRQ mode, I set, ARM state
        u.reg_write(UC_ARM_REG_SPSR, cpsr)
        u.reg_write(UC_ARM_REG_LR, ret + 4)
        self.pc = VECTOR_BASE[self.index] + 0x18
        self.irqs_taken += 1

    def enter_prefetch_abort(self, addr):
        """ARM prefetch-abort entry: IFSR = 0xD (permission fault), IFAR = addr,
        LR_abt = addr + 4, SPSR_abt = CPSR, ABT mode with IRQ masked, PC = vector 0x0C."""
        u = self.uc
        cpsr = u.reg_read(UC_ARM_REG_CPSR)
        u.reg_write(UC_ARM_REG_CPSR, (cpsr & ~0x3F) | 0x97)
        u.reg_write(UC_ARM_REG_SPSR, cpsr)
        u.reg_write(UC_ARM_REG_LR, (addr & ~1) + 4)
        u.reg_write(A.UC_ARM_REG_CP_REG, (15, 0, 0, 5, 0, 0, 1, 0xD))
        u.reg_write(A.UC_ARM_REG_CP_REG, (15, 0, 0, 6, 0, 0, 2, addr & ~1))
        u.reg_write(UC_ARM_REG_PC, VECTOR_BASE[self.index] + 0x0C)
        self.prefetch_aborts.append(addr)

    # Idle task loop shared by both kernels: 0x854E20 wfi; 0x854E24 b 0x854E20.
    IDLE_PCS = (0x854E20, 0x854E24)

    def run(self, count):
        if not self.released or self.halted:
            return
        intc = self.machine.intc[self.index]
        wants = intc.wants_irq()
        if (not wants and self.pc in self.IDLE_PCS and self.machine.idle_skip):
            # WFI: the core sleeps until an interrupt is pending (session 19). Time
            # still advances by rounds, so timing is unchanged; only the idle loop's
            # instructions are not executed.
            self.idle_rounds += 1
            return
        if wants and not (self.uc.reg_read(UC_ARM_REG_CPSR) & 0x80):
            self.take_irq()
        try:
            self.uc.emu_start(self.pc, 0xFFFFFFFF, count=count)
        except UcError as e:
            self.halted = (f"{e} pc={self.uc.reg_read(UC_ARM_REG_PC):#x} "
                           f"lr={self.uc.reg_read(UC_ARM_REG_LR):#x}")
            return
        pc = self.uc.reg_read(UC_ARM_REG_PC)
        if self.uc.reg_read(UC_ARM_REG_CPSR) & 0x20:
            pc |= 1
        self.pc = pc
        if self.exceptions:
            self.halted = f"exception {self.exceptions[-1]}"

    def report(self):
        u = self.uc
        print(f"--- core{self.index}: released={self.released} halted={self.halted} "
              f"irqs taken={self.irqs_taken} strex refused={self.strex_forced_fail}")
        print(f"    pc={u.reg_read(UC_ARM_REG_PC):#x} lr={u.reg_read(UC_ARM_REG_LR):#x} "
              f"sp={u.reg_read(UC_ARM_REG_SP):#x} cpsr={u.reg_read(UC_ARM_REG_CPSR):#x}")
        print(f"    distinct blocks {len(self.order)}; last new:",
              [hex(a) for a in self.order[-10:]])
        print("    hottest:", [(hex(a), n) for a, n in self.blocks.most_common(8)])
        for a, n in self.standin_hits.items():
            why = STANDINS[a][1] if a in STANDINS else SKIPS[a][1]
            print(f"    STAND-IN used {n}x at {a:#x}: {why}")


class StillShutter:
    """Mechanical shutter and still readout for a shot (model; hardware not documented).
    After S2 the firmware releases the shutter (GPIO p2.2, p4.8, p4.9, a p4.2/p2.1 pulse
    and a word to the p15.1 chip) and arms interrupt line 16 (event 0x20 = logical 0x5A,
    falling edge, handler 0x11A9F64 in imgdc). Meanwhile reccont polls CCDIF 0xC00 bit 0.
    Model: when line 16 becomes enabled on core 0, the shutter closes EXPOSURE_ROUNDS
    later (line 16 raised), and READOUT_ROUNDS after that the sensor readout is
    reported complete (CCDIF 0xC00 bit 0). 1 s of camera time is about 40000 rounds."""

    LINE = 16
    EXPOSURE_ROUNDS = 400            # ~10 ms
    READOUT_ROUNDS = 2000            # ~50 ms

    def __init__(self, machine):
        self.machine = machine
        self.armed = False
        self.shots = 0

    def tick(self):
        m = self.machine
        en = m.intc[0].enable[self.LINE >> 5] >> (self.LINE & 31) & 1
        if en and not self.armed:
            self.armed = True
            m.after(self.EXPOSURE_ROUNDS, self._closed)
        elif not en:
            self.armed = False

    def _closed(self):
        m = self.machine
        self.shots += 1
        for ic in m.intc:
            if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                ic.raise_line(self.LINE)
        m.after(self.READOUT_ROUNDS, self._readout_done)

    def _readout_done(self):
        self.machine.ccdif.readout_done()


class ReadyUnit:
    """Generic register file for an imaging unit whose control register reports ready
    bits the driver polls (session 19). Unit 0xFFF31000 (driver 0x7F82C0..0x7F8668,
    used by the still pre-processing path 0xF64A04): the stop code 0x7F8630 writes 0 to
    +0x00 and waits until (+0x00 & 0x10001) == 0x10001; +0x04 bits 0..2 = mode
    (0x7F82C0), +0x08 = configuration bits (0x7F82E4). Model (assumption): the unit
    stops at once, so +0x00 always reads with bits 0 and 16 set."""

    def __init__(self, name, ready=None):
        self.name = name
        self.ready = ready or {0x00: 0x10001}
        self.regs = {}
        self.log = collections.Counter()

    def read(self, off):
        self.log[("r", off)] += 1
        return self.regs.get(off, 0) | self.ready.get(off, 0)

    def write(self, off, value):
        self.log[("w", off)] += 1
        self.regs[off] = value


class OutputUnit(ReadyUnit):
    """Still processing output unit 0xFFF32000 (session 19): +0x04 bits 0..5 = mode,
    written non-zero to start (0x7F7E38) and 0 to stop (0x7F7E5C); +0x50 interrupt
    status (read by 0x7F8004), +0x54 acknowledge (0x7F8024 writes back what it read).
    Its completion interrupt is line 46 (handler 0xF64B14 installed by the still
    pipeline 0xF64xxx: reads/acks the status, stops the units with 0xF64A04 and calls
    the job callback, e.g. 0x101665C -> set_flg 0x10 for RECC_POST_PROC).
    Model (assumption): DONE_ROUNDS after a start, status bit 0 is set and line 46 is
    raised. No pixel data is produced."""

    LINE = 46
    DONE_ROUNDS = 2000                 # ~50 ms

    def __init__(self, name, machine):
        super().__init__(name, {0x00: 0x10001})
        self.machine = machine
        self.starts = self.done = 0
        self.gen = 0

    def read(self, off):
        if off == 0x50:
            return self.regs.get(0x50, 0)
        return super().read(off)

    def write(self, off, value):
        if off == 0x54:
            self.regs[0x50] = self.regs.get(0x50, 0) & ~value
            return
        super().write(off, value)
        if off == 0x04:
            self.gen += 1
            if value & 0x3F:
                self.starts += 1
                gen = self.gen
                self.machine.after(self.DONE_ROUNDS, lambda: self._finish(gen))

    def _finish(self, gen):
        if gen != self.gen:
            return                     # stopped or restarted meanwhile
        self.done += 1
        self.regs[0x50] = self.regs.get(0x50, 0) | 1
        for ic in self.machine.intc:
            if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                ic.raise_line(self.LINE)


class ResizeUnit(ReadyUnit):
    """Still resize unit 0xFFF35000 (session 19; job RETCH_RESIZE): the start code
    0x7FDCB4 sets +0x00 bit 8 (after writing the configuration, e.g. 0x10001); the stop
    code 0x7FDBE0 clears bit 16 and waits for it. Completion interrupt: line 47 (handler
    0xF64A7C, no status register: it stops the units and calls the job callback).
    Model (assumption): DONE_ROUNDS after bit 8 is set, bit 8 clears and line 47 is
    raised. No pixel data is produced."""

    LINE = 47
    DONE_ROUNDS = 2000

    def __init__(self, name, machine):
        super().__init__(name, {0x00: 0x10000})
        self.machine = machine
        self.starts = self.done = 0
        self.gen = 0

    def write(self, off, value):
        old = self.regs.get(off, 0)
        super().write(off, value)
        if off == 0x00:
            self.gen += 1
            if value & 0x100 and not old & 0x100:
                self.starts += 1
                gen = self.gen
                self.machine.after(self.DONE_ROUNDS, lambda: self._finish(gen))

    def _finish(self, gen):
        if gen != self.gen:
            return
        self.done += 1
        self.regs[0x00] = self.regs.get(0x00, 0) & ~0x100
        for ic in self.machine.intc:
            if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                ic.raise_line(self.LINE)


class JpegDma:
    """DMA unit 0xFFF3F000 used by the JPEG codec (session 19; driver 0xF5C560..
    0xF5CC40). Channel n at +0x80n: +0x00 control, +0x04 enable (bit 16, bit 0 run),
    +0x08 status (bit 0 done), +0x0C acknowledge (write 1), +0x10 busy bits 0..1
    (polled until 0), +0x20 mode (bit 28 = completion interrupt), +0x24 address,
    +0x28 byte count (what is left), +0x2C.. strides. Channel 0 reads the YC source,
    channel 1 writes the coded data. Completion interrupt: line 53 (handler 0xF5C668:
    channel 0 -> callback [0x11F52A4+0x18], channel 1 -> [+0x1C])."""

    LINE = 53

    def __init__(self, machine):
        self.machine = machine
        self.regs = {}
        self.status = [0, 0]

    def read(self, off):
        ch, r = off >> 7, off & 0x7F
        if ch < 2 and r == 0x08:
            return self.status[ch]
        if ch < 2 and r == 0x10:
            return 0
        return self.regs.get(off, 0)

    def write(self, off, value):
        ch, r = off >> 7, off & 0x7F
        if ch < 2 and r == 0x0C:
            self.status[ch] &= ~value
            return
        self.regs[off] = value

    def complete(self, ch, nbytes):
        base = ch * 0x80
        self.regs[base + 0x24] = (self.regs.get(base + 0x24, 0) + nbytes) & 0xFFFFFFFF
        self.regs[base + 0x28] = max(0, self.regs.get(base + 0x28, 0) - nbytes)
        self.status[ch] |= 1
        if self.regs.get(base + 0x20, 0) & 0x10000000:
            for ic in self.machine.intc:
                if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                    ic.raise_line(self.LINE)


class JpegCodec:
    """JPEG codec 0xFFF3C000 (session 19). +0x00 bit 0 = start (0x81 seen for an
    encode), +0x20 = height, +0x28 = width (160 x 120 for the EXIF thumbnail), Huffman
    tables at +0x400.. (the standard Annex K tables), +0x6C interrupt flags (the end
    handler writes 0x40 then 0). End-of-image interrupt: line 52 (handler 0xF58338:
    waits for DMA channel 1 to be idle, reads its count at +0xA8 twice, then calls the
    job callback).
    Model (assumption): DONE_ROUNDS after a start the image is 'coded' as flat grey
    (every block DC difference 0 and EOB; 4:2:2 MCUs of 16x8, standard tables), the
    bytes plus an EOI marker are written through DMA channel 1, channel 0 is reported
    as fully read, and line 52 is raised. There is no pixel data in the emulation, so a
    flat image is what a correct pipeline would produce anyway."""

    LINE = 52
    DONE_ROUNDS = 1000

    def __init__(self, machine, dma):
        self.machine, self.dma = machine, dma
        self.regs = {}
        self.encodes = []

    def read(self, off):
        return self.regs.get(off, 0)

    def write(self, off, value):
        self.regs[off] = value
        if off == 0x00 and value & 1:
            self.machine.after(self.DONE_ROUNDS, self._done)

    @staticmethod
    def flat_scan(width, height):
        """Entropy-coded data of a flat grey 4:2:2 image with the standard tables:
        per MCU Y0, Y1 = DC '00' + EOB '1010', Cb, Cr = DC '00' + EOB '00'."""
        mcus = ((width + 15) // 16) * ((height + 7) // 8)
        bits = ('001010' '001010' '0000' '0000') * mcus
        bits += '1' * (-len(bits) % 8)
        return int(bits, 2).to_bytes(len(bits) // 8, 'big') if bits else b''

    # The firmware treats the codec output as a complete JPEG stream: 0xF5D83C finds
    # the SOF segment (marker walk 0xF5D704) and writes the real size into it. The
    # image size is not in a codec register we understand yet, so it is taken from the
    # source byte count (DMA channel 0, 2 bytes per pixel) and the X-Pro1 image sizes.
    SIZES = [(160, 120), (320, 240), (640, 480), (1920, 1280), (4896, 3264), (3456, 2304),
             (2496, 1664), (4896, 2760), (3456, 1944), (2496, 1408), (3264, 3264),
             (2304, 2304), (1664, 1664), (4896, 1808), (3456, 1280), (2496, 920)]
    _header = None

    @classmethod
    def header(cls, width, height):
        """SOI + DQT + SOF0 (4:2:2) + DHT (standard tables) + SOS, from a PIL template."""
        if cls._header is None:
            import io
            from PIL import Image
            b = io.BytesIO()
            Image.new("RGB", (16, 8), (128, 128, 128)).save(b, "JPEG", quality=90,
                                                             subsampling=1, optimize=False)
            j, out, i = b.getvalue(), bytearray(b"\xff\xd8"), 2
            while i < len(j):
                mk, ln = j[i + 1], int.from_bytes(j[i + 2:i + 4], "big")
                if mk != 0xE0:                       # drop the JFIF APP0 segment
                    out += j[i:i + 2 + ln]
                if mk == 0xDA:
                    break
                i += 2 + ln
            cls._header = bytes(out)
        hd = bytearray(cls._header)
        k = hd.index(b"\xff\xc0")
        hd[k + 5:k + 9] = height.to_bytes(2, "big") + width.to_bytes(2, "big")
        return bytes(hd)

    def _dims(self):
        # Image size registers (session 20): height = +0x1C (high byte) / +0x20 (low byte),
        # width = +0x24 / +0x28, e.g. 0x0C 0xC0 0x13 0x20 for 4896 x 3264.
        h = (self.regs.get(0x1C, 0) & 0xFF) << 8 | (self.regs.get(0x20, 0) & 0xFF)
        w = (self.regs.get(0x24, 0) & 0xFF) << 8 | (self.regs.get(0x28, 0) & 0xFF)
        if w and h:
            return w, h
        pixels = self.dma.regs.get(0x28, 0) // 2
        for w, h in self.SIZES:
            if w * h == pixels:
                return w, h
        w = max(16, int((pixels * 3 / 2) ** 0.5) // 16 * 16)
        return w, max(8, pixels // w // 8 * 8)

    def _done(self):
        w, h = self._dims()
        data = self.header(w, h) + self.flat_scan(w, h) + b'\xff\xd9'
        dst = self.dma.regs.get(0x80 + 0x24, 0)
        cap = self.dma.regs.get(0x80 + 0x28, 0)
        n = min(len(data), cap)
        if dst and n:
            self.machine.write_phys(dst, data[:n])
        self.encodes.append((self.machine.round, w, h, dst, n))
        # coded size in bytes, read back by 0x8A66D4 as +0x2C<<16 | +0x30<<8 | +0x34
        # (the bit-rate control 0xF58240 divides by it); +0x40 low bits = error code 0
        self.regs[0x2C], self.regs[0x30], self.regs[0x34] = (n >> 16) & 0xFF, (n >> 8) & 0xFF, n & 0xFF
        self.regs[0x40] = self.regs.get(0x40, 0) & ~0xF
        self.regs[0x00] = self.regs.get(0x00, 0) & ~1
        self.dma.complete(0, self.dma.regs.get(0x28, 0))
        self.dma.complete(1, n)
        for ic in self.machine.intc:
            if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                ic.raise_line(self.LINE)


class ExposureTimer:
    """Timer block at 0xFFF37000 (driver 0x810E00..0x811600, line 48 = logical 0x60,
    handler 0x811104). The rec process list starts it for each sensor-interface transfer
    (0xF67DF0 -> 0xF669E0 -> 0xF668D0 -> 0x81144C): compare values at +0x40..+0x64
    (seen +0x48 = 0x7F, +0x4C = 0x67FF, +0x50 = 0x67FF, +0x54 = 0x7F), +0x88 = channel
    interrupt enables (2 = channel 1), +0x00 = 0x1011000 (bit 12 = run). The handler
    reads +0x84 (status bits, cleared by writing them 0), clears +0x88 and calls back
    0x810E1C, which clears bit 12 and writes bit 31; the stop code 0x811378 then waits for
    bit 31 to read 0.
    Model (assumption): 1 count per microsecond; an enabled channel fires once the count
    reaches +0x4C + 1 (status bit set, line 48 raised); bit 31 is a request the hardware
    completes at once (reads back 0)."""

    LINE = 48
    US_PER_ROUND = 25                  # 1000 instructions per core at ~40 MHz

    def __init__(self, machine):
        self.machine = machine
        self.regs, self.gen, self.fired = {}, 0, 0

    def read(self, off):
        return self.regs.get(off, 0)

    def write(self, off, value):
        if off != 0:
            self.regs[off] = value
            return
        was = self.regs.get(0, 0)
        self.regs[0] = value & ~0x80000000
        self.gen += 1
        if value & 0x1000 and not was & 0x1000:
            gen, ticks = self.gen, self.regs.get(0x4C, 0) + 1
            self.machine.after(max(1, ticks // self.US_PER_ROUND), lambda: self._expire(gen))

    def _expire(self, gen):
        if gen != self.gen or not self.regs.get(0, 0) & 0x1000:
            return
        en = self.regs.get(0x88, 0)
        if not en:
            return
        self.regs[0x84] = self.regs.get(0x84, 0) | en
        self.fired += 1
        for ic in self.machine.intc:
            if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                ic.raise_line(self.LINE)


class Machine:
    def __init__(self, image_path, manifest_path, release_core1=True, counts_per_round=75,
                 internal_drive=False, lens="none", sd_image=None,
                 pmic_regs=None, gpio_inputs=None, vsync_rounds=6667, nand_dat=DEFAULT_DAT,
                 coverage=False, timer_prescale=True):
        self.release_core1 = release_core1
        self.coverage = coverage
        # NAND image for the high-level read model (None disables it). Read-only use.
        self.nand = (nand_from_dat(nand_dat) if nand_dat and
                     __import__("os").path.exists(nand_dat) else None)
        self.nand_reads = []
        self.round = 0
        self.scheduled = []                 # heap of (round, seq, fn), see after()
        self._seq = 0
        self.idle_skip = True               # sleep idle cores (Core.run, session 19)
        self.adjust_overrides = dict(ADJUST_OVERRIDES)
        self.traps = []
        self.klog = []                      # (core, id, text, lr) from 0x96CF9C
        self.dram = (ctypes.c_ubyte * DRAM)()
        self.sram = (ctypes.c_ubyte * 0x1000)()
        self.hisram = (ctypes.c_ubyte * 0x10000)()
        img = open(image_path, "rb").read()
        ctypes.memmove(self.dram, img, len(img))
        for e in json.load(open(manifest_path))["recipe_edits"]:
            cur = struct.unpack_from("<I", self.dram, e["address"])[0]
            assert cur == e["old"], (hex(e["address"]), hex(cur))
            struct.pack_into("<I", self.dram, e["address"], e["new"])
        # core1 starts at 0xFFFF0000 (soc.json); model it as the loader's own vector
        # page (reset -> 0x4000), which kernel1 later overwrites with its handlers.
        ctypes.memmove(self.hisram, img[:0x40], 0x40)
        self.milestones = []      # boot trace codes logged through 0x96EEB8
        self.periph = Peripherals()
        self.intc = [IntC(0xFFFB3000, "intc0"), IntC(0xFFFB4000, "intc1")]
        for ic in self.intc:
            self.periph.devices.append((ic.base, ic.base + 0x1000, ic))
        self.timers = Timers(self, counts_per_round, prescale=timer_prescale)
        self.periph.devices.append((0xFFFA9000, 0xFFFAA000, self.timers))
        self.serial = SerialBus()
        self.pmic = PowerIC(pmic_regs if pmic_regs is not None else {0x60: 0x10})
        self.serial.devices[2] = self.pmic
        # Channel 0: sensor interface chip used by the 'CCDIF' module (0x7FFxxx, strings at
        # 0x7FC62C) during imgdc start (msg 0x3717) and by 'lensdc'. Same word format as
        # the power IC (reg << 8 | 0x8000 write | data). Assumption: plain register file
        # (writes read back); status bits unknown.
        self.sensor_if = PowerIC({})
        self.serial.devices[0] = self.sensor_if
        self.periph.devices.append((0xFFF84000, 0xFFF85000, self.serial))
        self.i2c = I2cBus(self)
        for a, name in ((0x18, "dev18"), (0x44, "dev44"), (0x72, "dev72")):
            self.i2c.devices[a] = RegisterChip(name)
        self.i2c.devices[0x30] = PowerMicro()
        self.periph.devices.append((0xFFF85000, 0xFFF86000, self.i2c))
        self.display = Display(self, vsync_rounds)
        try:                                   # vector graphics model (needs numpy, PIL)
            import xp1vg
            self.display.vg = xp1vg.VGEngine(self.dram)
        except ImportError:
            self.display.vg = None
        self.periph.devices.append((0xFFF50000, 0xFFF51000, self.display))
        self.dma = Dma(self)
        # SD card slot: SDHCI host at 0xFFF44000 (scripts/xp1sd.py). sd_image = path of a
        # card image (sparse, read only; writes stay in memory) or None for an empty slot.
        import xp1sd
        self.sd = xp1sd.SdHost(self, xp1sd.SdCard(sd_image) if sd_image else None)
        self.periph.devices.append((0xFFF44000, 0xFFF45000, self.sd))
        self.periph.devices.append((0xFFF61000, 0xFFF62000, self.dma))
        # GPIO port 8 bit 2 = SD card detect, 1 = no card (loader 0x47EC, app 0x9306EC).
        # Idle input levels (key table 0x776D2C maps signals to KEY_xxx names):
        # port 0 bit 0 = signal 0x30 (power-on line seen by the early start-up, active
        # high); port 2 bit 10 = signal 6 = KEY_POWER (power switch ON, active high; with
        # it off the system controller treats the start as a switch-off and powers down);
        # active-low keys released: 0xC FMODE (p0 b10), 0x29 CMDL_PUSH (p0 b11), 0x1E PLAY
        # (p2 b12), 0x27 EVF_OVF (p4 b4); port 8 bit 2 = 1 (loader strap, see STATUS).
        # Lens mount detect pins, read by the lens task 0x883A0C (and the loader 0x14640):
        # "lens attached" = p0.0 1, p0.9 1, p1.2 1, p7.5 1, p7.1 0, p7.3 1 (then it powers
        # the lens and talks to it); "no lens" = p0.0 1, p1.2 1, p7.5 0, p7.1 1, p7.3 1
        # (lens state 0xA, event 0x422). Any other mix is a contact error: lens state 5,
        # event 0x92D, and the UI restarts REC mode (op 1) which then never completes,
        # so REC deinit/init cycles and the second REC start raises caution 0x12 "TURN
        # OFF THE CAMERA AND TURN ON AGAIN". lens="none" models a body cap; "mixed" keeps
        # the old all-zero ports 1 and 7 for comparison.
        # Mechanism sensors (signal table 0x9AEB74 via 0x976620): 0x18 = p0.7, 0x19 = p0.8,
        # 0x1A = p2.13. The checks 0x119D820 and 0x1191C9C accept only (1, 1, 0); anything
        # else reports event 0x933 (data 0), SYS sets the REC error flag [S+0x4FC4], the
        # next request posts 0x933/0x110 -> C_REC ev 67 restarts REC once and then shows
        # caution 0x12. Most likely the focal-plane shutter position switches (open for
        # live view); modelled as the idle state for now.
        inputs = {0: 0xC01 | 0x180, 2: 0x1400, 4: 0x10, 8: 0x4}
        if lens == "none":
            inputs.update({1: 0x4, 7: 0xA})
        elif lens != "mixed":
            raise ValueError("lens must be 'none' or 'mixed'")
        if sd_image:
            inputs[8] &= ~0x4                   # card detect (p8.2) low = card present
        self.gpio = Gpio(gpio_inputs if gpio_inputs is not None else inputs)
        self.periph.devices.append((0xFFF89000, 0xFFF8A000, self.gpio))
        # Channel 0 is shared: the motor driver is selected by GPIO port 2 bit 6 low
        # (0x978098 / 0x97821c), everything else goes to the sensor interface.
        self.motor = MotorDriver(self)
        self.motor.name = "motor"
        self.shutter = StillShutter(self)
        self.sensor_if.name = "p15.1 chip"
        self.chan0 = CsRouter(self.gpio, [(2, 6, self.motor), (15, 1, self.sensor_if)],
                              self.sensor_if)
        self.serial.devices[0] = self.chan0
        self.ccdif = SpiRegChip("ccdif", self)
        self.exptimer = ExposureTimer(self)
        self.periph.devices.append((0xFFF37000, 0xFFF38000, self.exptimer))
        # Still pre-/post-processing units whose stop code polls ready bits (session 19,
        # stop sequence 0xF64A04): 0xFFF31000 (0x7F8630, bits 0+16), 0xFFF32000 (0x7F81A4,
        # bits 0+16), 0xFFF35000 (0x7FDBE0, bit 16), 0xFFF36000 (0x7F16B4, bit 0).
        self.ready_units = {}
        for base, bits in ((0xFFF31000, 0x10001), (0xFFF32000, 0x10001),
                           (0xFFF35000, 0x10000), (0xFFF36000, 0x1)):
            if base == 0xFFF32000:
                unit = OutputUnit("unit %#x" % base, self)
            elif base == 0xFFF35000:
                unit = ResizeUnit("unit %#x" % base, self)
            else:
                unit = ReadyUnit("unit %#x" % base, {0x00: bits})
            self.ready_units[base] = unit
            self.periph.devices.append((base, base + 0x1000, unit))
        self.unit31 = self.ready_units[0xFFF31000]
        self.jpeg_dma = JpegDma(self)
        self.jpeg = JpegCodec(self, self.jpeg_dma)
        self.periph.devices.append((0xFFF3F000, 0xFFF40000, self.jpeg_dma))
        self.periph.devices.append((0xFFF3C000, 0xFFF3D000, self.jpeg))
        self.pmic.name = "pmic"
        self.chan2 = CsRouter(self.gpio, [(4, 0, self.pmic), (8, 3, self.ccdif),
                                          (10, 0, RegisterFile16("p10.0 chip")),
                                          (2, 15, RegisterFile16("p2.15 chip"))],
                              self.pmic)
        self.serial.devices[2] = self.chan2
        # Internal FAT drive stand-in: OFF. With it mounted the camera takes another path
        # and never draws the shooting screen, so a real X-Pro1's drive 1 is probably not
        # a mountable volume (see STATUS session 15). Kept for experiments.
        self.idrive = InternalDrive(self) if internal_drive else None
        self.cores = [Core(self, 0), Core(self, 1)]

        def release(addr, value):
            if not self.release_core1:
                return
            if addr == CORE1_RELEASE[0] and value & CORE1_RELEASE[1] and not self.cores[1].released:
                self.cores[1].released = True
                self.cores[1].pc = struct.unpack_from("<I", self.hisram, 0x20)[0]
                print(f"core1 released by write {value:#x} to {addr:#x}")

        self.periph.on_write.append(release)
        regs = self.periph.regs
        # NAND controller at 0xFFF46000 (loader 0x59C0): the spare/data window at
        # +0x400 reads as erased flash, so the bad-block scan finds no bad blocks.
        # Sync events at 8x the display frame rate: the imgdc start-up ramp needs ~744
        # events; at 60 Hz that is 12 s of emulated time, far longer than a real power-on,
        # so the real sync rate during start-up must be higher (assumption; timing only).
        self.ssg = SensorSync(self, max(1, vsync_rounds // 8))
        self.periph.devices.append((0xFFF10000, 0xFFF11000, self.ssg))
        self.unit20 = FrameUnit(self)
        self.unit22 = FrameUnit2(self)
        self.periph.devices.append((0xFFF20000, 0xFFF21000, self.unit20))
        self.periph.devices.append((0xFFF22000, 0xFFF23000, self.unit22))
        self.ssg.units = [(6, self.unit20), (7, self.unit22)]
        self.nandctl = NandCtl(self)
        self.periph.devices.append((0xFFF46000, 0xFFF47000, self.nandctl))
        # 0xFE80D800 (clock/power unit, driver 0x7A6B20/0x7A6B7C): after +0x44 = 1 the
        # driver polls +0x4C bit 0 for "applied"; report it done.
        regs_ = self.periph.regs
        self.periph.read_models.append(
            (0xFE80D84C, 0xFE80D850, lambda a, s: regs_.get(a, 0) | 1))
        # 0xFE80C000 (memory-controller side of the same clock switch, 0x7A6CCC): after
        # +0x1C0 = 1 the driver polls +0 bit 4 (W1C) for completion; report it done.
        self.periph.read_models.append(
            (0xFE80C000, 0xFE80C004,
             lambda a, s: regs_.get(a, 0) | (0x10 if regs_.get(0xFE80C1C0, 0) & 1 else 0)))
        # Clock controller 0xFFF88040 (app 0x8AB26C): setting bit 28 (PLL enable) is
        # followed by a wait for bit 24 (PLL locked); report lock at once.
        self.periph.read_models.append(
            (0xFFF88040, 0xFFF88060,          # all PLL controls (+0x40, +0x48 seen)
             lambda a, s: regs.get(a, 0) | (0x01000000 if regs.get(a, 0) & 0x10000000 else 0)))
        # Two twin units at 0xFFF23000 / 0xFFF27000 (app 0x88C004): bit 16 is pulsed
        # (reset) and then polled until it reads 1 again; report it set.
        for unit in (0xFFF23000, 0xFFF27000):
            self.periph.read_models.append(
                (unit, unit + 4, lambda a, s: regs.get(a, 0) | 0x10000))
        # Their siblings 0xFFF24000 / 0xFFF28000 (app 0x889D78): clearing bit 16 of +0
        # stops the unit, then +0x28 bit 1 is polled for idle; report idle.
        for unit in (0xFFF24028, 0xFFF28028):
            self.periph.read_models.append(
                (unit, unit + 4, lambda a, s: regs.get(a, 0) | 0x2))
        # 0xFFF25000 / 0xFFF29000 (app 0x88E674): +0 bit 28 is a busy flag polled until
        # clear; report the operation finished.
        for unit in (0xFFF25000, 0xFFF29000):
            self.periph.read_models.append(
                (unit, unit + 4, lambda a, s: regs.get(a, 0) & ~0x10000000))
        # Imaging input unit 0xFFF11000 (driver 0x7F5F6C..0x7F63D0, users 0x10CCBDC and
        # 0x10CCC10; 0xFFF20000 is the same pattern, see FrameUnit): software clears +0 bit 0 (enable) and then
        # polls until bit 0 reads 1 (a stop request completes by setting it). Other code
        # read-modify-writes +0 (0x7F5FCC clears bit 1), so bit 0 must not read 0 while
        # running either. Model: the stop completes at once and bit 0 always reads 1.
        for unit in (0xFFF11000,):
            self.periph.read_models.append(
                (unit, unit + 4, lambda a, s: regs.get(a, 0) | 1))
        # 0xFFFA8000: start/done unit (loader 0x44DC on +0, app 0x7A085C on +4).
        self.aux = AuxUnit(self)
        self.periph.devices.append((0xFFFA8000, 0xFFFA9000, self.aux))

    def read_phys(self, addr, n):
        """Bus-master read of n bytes at a physical (or uncached alias) DRAM address."""
        a = addr & (DRAM - 1)
        return bytes(self.dram[a:a + n])

    def write_phys(self, addr, data):
        a = addr & (DRAM - 1)
        if a + len(data) <= DRAM:
            ctypes.memmove(ctypes.addressof(self.dram) + a, bytes(data), len(data))

    def nand_read(self, u):
        """High-level model of NAND read API 0x8631D0: copy whole 128 KiB logical blocks
        (through the firmware's own block map) from the NAND image into the buffer and
        return 0. The controller at 0xFFF46000 is bypassed for these reads."""
        lblk, count, buf = (u.reg_read(r) for r in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1,
                                                     A.UC_ARM_REG_R2))
        out = bytearray()
        for i in range(count):
            lb = lblk + i
            pb = struct.unpack_from("<H", self.dram, NAND_MAP + 2 * lb)[0] if lb < 0x400 else lb
            chunk = self.nand[pb * NAND_BLOCK:(pb + 1) * NAND_BLOCK]
            out += chunk + b"\xff" * (NAND_BLOCK - len(chunk))
        dst = buf & (DRAM - 1)
        if dst + len(out) <= DRAM:
            ctypes.memmove(ctypes.addressof(self.dram) + dst, bytes(out), len(out))
        if lblk <= ADJUST_BLOCK < lblk + count and dst + len(out) <= DRAM:
            base = dst + (ADJUST_BLOCK - lblk) * NAND_BLOCK
            for pid, val in self.adjust_overrides.items():
                self.dram[base + pid] = val
        self.nand_reads.append((lblk, count, buf))
        u.reg_write(A.UC_ARM_REG_R0, 0)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def run(self, total, chunk):
        ran = 0
        while ran < total and not all(c.halted or not c.released for c in self.cores):
            for c in self.cores:
                c.run(chunk)
            self.timers.advance()
            self.display.tick()
            self.aux.tick()
            self.nandctl.tick()
            self.ssg.tick()
            self.motor.tick()
            self.shutter.tick()
            self.round += 1
            while self.scheduled and self.scheduled[0][0] <= self.round:
                heapq.heappop(self.scheduled)[2]()
            ran += chunk
        return ran

    def after(self, rounds, fn):
        """Run fn() after the given number of rounds (one round = chunk insns per core)."""
        self._seq += 1
        heapq.heappush(self.scheduled, (self.round + max(1, rounds), self._seq, fn))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("manifest")
    ap.add_argument("--insns", type=int, default=40_000_000)
    ap.add_argument("--chunk", type=int, default=1000)
    ap.add_argument("--timer-counts", type=int, default=75,
                    help="timer counts per round (75 = 1000 insns at 400 MHz, 30 MHz timer)")
    args = ap.parse_args()
    m = Machine(args.image, args.manifest, counts_per_round=args.timer_counts, coverage=True)
    ran = m.run(args.insns, args.chunk)
    print("instructions per core (approx):", ran)
    for c in m.cores:
        c.report()
    for ic in m.intc:
        en = [n for n in range(96) if ic.enable[n >> 5] >> (n & 31) & 1]
        print(f"{ic.name}: enabled lines {en}; taken {dict(ic.taken)}")
    print("timer channels fired:", dict(m.timers.fired), "display frames:", m.display.frames)
    print("boot milestones:", " ".join(f"{c}:{v:08x}" for c, v in m.milestones[:60]),
          f"({len(m.milestones)} total)")
    print("i2c:", dict(list(m.i2c.log.items())[:30]))
    print("dma jobs (ch, src, dst, bytes, mode, cfg):",
          [tuple(hex(x) for x in j) for j in m.dma.jobs[:12]], "total", len(m.dma.jobs))
    print("serial words sent (channel, word): count:",
          {f"{k[0]}:{k[1]:#06x}": v for k, v in list(m.serial.log.items())[:40]})
    p = m.periph
    pages = sorted(set(p.reads) | set(p.writes))
    print("peripheral 4 KiB pages: first touch (core, pc), reads, writes")
    for pg in pages:
        print(f"  {pg:#010x} first={p.first[pg][0]}@{p.first[pg][1]:#x} r={p.reads[pg]} w={p.writes[pg]}")


if __name__ == "__main__":
    main()
