"""SD card slot for the emulated X-Pro1: SDHCI host at 0xFFF44000 plus an SDHC card.

Host (standard SDHCI v2 layout, confirmed from the driver accessors 0x8A5E90..0x8A63B0):
  0x00 SDMA address, 0x04 block size, 0x06 block count, 0x08 argument, 0x0C transfer mode
  (+0x0E command; the driver writes both with one 32-bit store), 0x10..0x1F response,
  0x20 data port, 0x24 present state, 0x28 host/power control, 0x2C clock, 0x2E timeout,
  0x2F reset, 0x30/0x32 normal/error status (write 1 to clear), 0x34/0x36 status enable,
  0x38/0x3A signal enable, 0x40 capabilities, 0xFE version, 0x100/0x104 vendor.
  Interrupt: logical 0x3E -> line 55 (map 0x84BF14), handler 0x934E60. The driver uses
  SDMA (multi-block read 0x123A0037, write 0x193A0027 with auto CMD12).
Model: every command completes at once. Data commands move all blocks in one go (DMA to
or from DRAM, or PIO through the data port) and report command + transfer complete.

Card: SDHC (block addressed), CID/CSD/SCR synthesised, contents from a sparse base image
(read only) with an in-memory overlay for writes, so forked snapshots never touch the file.
"""
import os
import struct

SECTOR = 512


class SdCard:
    """Minimal SD physical-layer card state machine (SDHC, 3.3 V)."""

    def __init__(self, image_path):
        self.path = image_path
        self.fd = os.open(image_path, os.O_RDONLY)
        self.sectors = os.fstat(self.fd).st_size // SECTOR
        self.overlay = {}                      # lba -> 512 bytes written by the camera
        self.state = "idle"
        self.rca = 0x0001
        self.app = False
        self.blocklen = SECTOR
        self.acmd41_polls = 0
        self.log = []
        # CID: MID 0x03, OID "SD", PNM "XPEMU", PRV 1.0, PSN, MDT 2012-01
        self.cid = self._with_crc(bytes([0x03]) + b"SD" + b"XPEMU" + bytes([0x10]) +
                                  struct.pack(">I", 0x12345678) + bytes([0x00, 0xC1]))
        c_size = self.sectors // 1024 - 1       # (C_SIZE + 1) * 512 KiB
        csd = bytearray(16)
        csd[0] = 0x40                           # CSD structure 1 (SDHC/SDXC)
        csd[1] = 0x0E                           # TAAC
        csd[2] = 0x00                           # NSAC
        csd[3] = 0x32                           # TRAN_SPEED 25 MHz
        csd[4] = 0x5B                           # CCC high bits
        csd[5] = 0x59                           # CCC low nibble 5, READ_BL_LEN 9
        csd[6] = 0x00
        csd[7] = (c_size >> 16) & 0x3F
        csd[8] = (c_size >> 8) & 0xFF
        csd[9] = c_size & 0xFF
        csd[10] = 0x7F                          # ERASE_BLK_EN, SECTOR_SIZE
        csd[11] = 0x80
        csd[12] = 0x0A                          # R2W_FACTOR, WRITE_BL_LEN 9
        csd[13] = 0x40
        csd[14] = 0x00
        self.csd = self._with_crc(bytes(csd[:15]))
        self.scr = bytes([0x02, 0x35, 0x80, 0x00, 0, 0, 0, 0])   # SD 2.0, 1/4-bit bus

    @staticmethod
    def _with_crc(b15):
        crc = 0
        for byte in b15:
            for i in range(8):
                bit = (byte >> (7 - i)) & 1
                fb = ((crc >> 6) & 1) ^ bit
                crc = (crc << 1) & 0x7F
                if fb:
                    crc ^= 0x09
        return b15 + bytes([(crc << 1) | 1])

    # storage
    def read_block(self, lba):
        if lba in self.overlay:
            return self.overlay[lba]
        if lba >= self.sectors:
            return bytes(SECTOR)
        data = os.pread(self.fd, SECTOR, lba * SECTOR)
        return data + bytes(SECTOR - len(data))

    def write_block(self, lba, data):
        if lba < self.sectors:
            self.overlay[lba] = bytes(data[:SECTOR])

    def status(self):
        states = {"idle": 0, "ready": 1, "ident": 2, "stby": 3, "tran": 4, "data": 5,
                  "rcv": 6, "prg": 7}
        st = (states.get(self.state, 4) << 9) | 0x100        # READY_FOR_DATA
        if self.app:
            st |= 0x20                                      # APP_CMD
        return st

    def command(self, idx, arg):
        """Return (response_kind, response, data) where response_kind is None, 'r1', 'r2',
        'r3', 'r6', 'r7' and data describes a data phase: ('read', blocks) with a list of
        512-byte or shorter payloads, ('write', lba, count) or None."""
        app, self.app = self.app, False
        self.log.append((("ACMD" if app else "CMD") + str(idx), arg))
        if app:
            if idx == 41:
                if arg & 0x00FF8000 == 0:                  # inquiry
                    return "r3", 0x00FF8000, None
                self.acmd41_polls += 1
                if self.acmd41_polls < 2:
                    return "r3", 0x40FF8000, None          # still busy
                self.state = "ready"
                return "r3", 0xC0FF8000, None              # powered up, CCS = 1
            if idx == 6:
                return "r1", self.status(), None
            if idx == 51:
                return "r1", self.status(), ("read", [self.scr])
            if idx == 13:
                ssr = bytearray(64)
                ssr[0] = 0x80                              # 4-bit bus
                ssr[8] = 0x02                              # speed class 4
                return "r1", self.status(), ("read", [bytes(ssr)])
            if idx == 23:
                return "r1", self.status(), None
            if idx == 42:
                return "r1", self.status(), None
        if idx == 0:
            self.state = "idle"
            self.acmd41_polls = 0
            return None, 0, None
        if idx == 8:
            return "r7", arg & 0xFFF, None
        if idx == 55:
            self.app = True
            st = self.status() | 0x20
            return "r1", st, None
        if idx == 2:
            self.state = "ident"
            return "r2", self.cid, None
        if idx == 3:
            self.state = "stby"
            return "r6", (self.rca << 16) | 0x0500, None
        if idx == 9:
            return "r2", self.csd, None
        if idx == 10:
            return "r2", self.cid, None
        if idx == 7:
            self.state = "tran" if (arg >> 16) == self.rca else "stby"
            return "r1", self.status(), None
        if idx == 13:
            return "r1", self.status(), None
        if idx == 16:
            self.blocklen = arg or SECTOR
            return "r1", self.status(), None
        if idx == 6:
            sw = bytearray(64)
            sw[0], sw[1] = 0x00, 0x64                      # max current
            sw[12], sw[13] = 0x80, 0x03                    # group 1 supports 0, 1
            sw[16] = 0x01 if arg & 0x80000000 and (arg & 0xF) == 1 else 0x00
            return "r1", self.status(), ("read", [bytes(sw)])
        if idx in (17, 18):
            return "r1", self.status(), ("readblocks", arg, 1 if idx == 17 else None)
        if idx in (24, 25):
            return "r1", self.status(), ("write", arg, 1 if idx == 24 else None)
        if idx == 12:
            self.state = "tran"
            return "r1", self.status(), None
        if idx in (32, 33, 38):
            return "r1", self.status(), None
        return "r1", self.status(), None


class SdHost:
    """SDHCI register block (see module docstring). Accesses arrive with their size."""

    LINE = 55
    sized = True

    def __init__(self, machine, card=None):
        self.machine = machine
        self.card = card
        self.r = {}                              # 16-bit registers by even offset
        self.nstat = 0
        self.estat = 0
        self.resp = [0, 0, 0, 0]
        self.pio = None                          # pending PIO read [buffer, pos]
        self.pio_write = None                    # pending PIO write [lba, count, buffer]
        self.log = []

    # interrupt line 55, level: raised while an enabled status bit is pending
    def _irq(self):
        if (self.nstat & self.r.get(0x38, 0)) or (self.estat & self.r.get(0x3A, 0)):
            for ic in self.machine.intc:
                if ic.enable[self.LINE >> 5] >> (self.LINE & 31) & 1:
                    ic.raise_line(self.LINE)

    def present_state(self):
        v = 0
        if self.card is not None:
            v |= (1 << 16) | (1 << 17) | (1 << 18) | (1 << 19)     # inserted, stable, CD, writable
            v |= (0xF << 20) | (1 << 24)                           # DAT[3:0] and CMD high
        if self.pio is not None:
            v |= (1 << 11) | (1 << 9) | (1 << 1)
        if self.pio_write is not None:
            v |= (1 << 10) | (1 << 8) | (1 << 1)
        return v

    def _read16(self, o):
        if 0x10 <= o < 0x20:
            w = self.resp[(o - 0x10) // 4]
            return (w >> (16 * ((o >> 1) & 1))) & 0xFFFF
        if o == 0x24:
            return self.present_state() & 0xFFFF
        if o == 0x26:
            return self.present_state() >> 16
        if o == 0x2C:
            v = self.r.get(0x2C, 0)
            return v | 2 if v & 1 else v
        if o == 0x2E:
            return self.r.get(0x2E, 0) & 0xFF
        if o == 0x30:
            return self.nstat | (0x8000 if self.estat else 0)
        if o == 0x32:
            return self.estat
        if o == 0x40:
            return 0x32 | 0x80 | (50 << 8)            # timeout 50 MHz, base clock 50 MHz
        if o == 0x42:
            return (1 << 5) | (1 << 6) | (1 << 8)     # high speed, SDMA, 3.3 V
        if o == 0xFE:
            return 0x0001                             # SDHCI 2.00
        return self.r.get(o, 0)

    def read(self, off, size):
        if off == 0x20:
            return self._pio_read()
        if size == 1:
            return (self._read16(off & ~1) >> (8 * (off & 1))) & 0xFF
        v = self._read16(off & ~1)
        if size == 4:
            v |= self._read16((off & ~1) + 2) << 16
        return v

    def _write16(self, o, v):
        v &= 0xFFFF
        if o == 0x0E:
            self.r[0x0E] = v
            self._command(v)
            return
        if o == 0x2E:
            self.r[0x2E] = v & 0xFF
            if v >> 8:
                self._reset(v >> 8)
            return
        if o == 0x30:
            self.nstat &= ~v
            return
        if o == 0x32:
            self.estat &= ~v
            return
        self.r[o] = v
        if o in (0x38, 0x3A):
            self._irq()

    def write(self, off, value, size):
        if off == 0x20:
            self._pio_write(value if size == 4 else value & 0xFFFF)
            return
        if size == 1:
            o = off & ~1
            if o == 0x2E and off & 1:
                self._reset(value & 0xFF)
                return
            if o == 0x30:
                self.nstat &= ~((value & 0xFF) << (8 * (off & 1)))
                return
            if o == 0x32:
                self.estat &= ~((value & 0xFF) << (8 * (off & 1)))
                return
            cur = self.r.get(o, 0)
            sh = 8 * (off & 1)
            self.r[o] = (cur & ~(0xFF << sh)) | ((value & 0xFF) << sh)
            return
        self._write16(off & ~1, value)
        if size == 4:
            self._write16((off & ~1) + 2, value >> 16)

    def _reset(self, bits):
        if bits & 1:
            self.nstat = self.estat = 0
        if bits & 7:
            self.pio = self.pio_write = None

    def _command(self, cmd):
        idx = (cmd >> 8) & 0x3F
        arg = self.r.get(0x08, 0) | (self.r.get(0x0A, 0) << 16)
        tmode = self.r.get(0x0C, 0)
        self.log.append((idx, arg, cmd, tmode))
        if self.card is None:
            self.estat |= 1                            # command timeout
            self._irq()
            return
        kind, resp, data = self.card.command(idx, arg)
        if kind == "r2":
            v = int.from_bytes(resp[:15], "big")       # response bits 127..8
            self.resp = [(v >> (32 * i)) & 0xFFFFFFFF for i in range(4)]
        elif kind is not None:
            self.resp = [resp & 0xFFFFFFFF, 0, 0, 0]
        self.nstat |= 1                                 # command complete
        if data is not None:
            self._data(data, tmode)
        self._irq()

    def _data(self, data, tmode):
        m = self.machine
        bsize = self.r.get(0x04, 0) & 0xFFF or SECTOR
        count = self.r.get(0x06, 0) if tmode & 2 else 1
        count = max(count, 1)
        sdma = self.r.get(0x00, 0) | (self.r.get(0x02, 0) << 16)
        if data[0] == "write":
            n = data[2] or count
            if tmode & 1:
                buf = m.read_phys(sdma, n * SECTOR)
                for i in range(n):
                    self.card.write_block(data[1] + i, buf[i * SECTOR:(i + 1) * SECTOR])
                self._sdma_done(sdma + n * SECTOR)
            else:
                self.pio_write = [data[1], n, bytearray()]
                self.nstat |= 0x10                      # buffer write ready
            return
        if data[0] == "read":
            payload = b"".join(data[1])
            payload = payload[:bsize * count].ljust(bsize * count, b"\0")
        else:                                           # readblocks
            n = data[2] or count
            payload = b"".join(self.card.read_block(data[1] + i) for i in range(n))
        if tmode & 1:
            m.write_phys(sdma, payload)
            self._sdma_done(sdma + len(payload))
        else:
            self.pio = [bytearray(payload), 0]
            self.nstat |= 0x20                          # buffer read ready

    def _sdma_done(self, end):
        self.r[0x00], self.r[0x02] = end & 0xFFFF, end >> 16
        self.r[0x06] = 0
        self.nstat |= 2                                 # transfer complete

    def _pio_read(self):
        if self.pio is None:
            return 0
        buf, pos = self.pio
        v = int.from_bytes(bytes(buf[pos:pos + 4]).ljust(4, b"\0"), "little")
        pos += 4
        if pos >= len(buf):
            self.pio = None
            self.nstat |= 2
            self._irq()
        else:
            self.pio[1] = pos
        return v

    def _pio_write(self, value):
        if self.pio_write is None:
            return
        lba, n, buf = self.pio_write
        buf += (value & 0xFFFFFFFF).to_bytes(4, "little")
        if len(buf) >= n * SECTOR:
            for i in range(n):
                self.card.write_block(lba + i, bytes(buf[i * SECTOR:(i + 1) * SECTOR]))
            self.pio_write = None
            self.nstat |= 2
            self._irq()
