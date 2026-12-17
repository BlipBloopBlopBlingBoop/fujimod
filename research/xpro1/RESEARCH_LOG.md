# X-Pro1 research log (sessions 1 to 24)

The working notes kept during the research, lightly cleaned for publication: private
paths removed, and `lab:NAME` marks a scratch probe that was not kept. Addresses are
RAM addresses in the 3.82 image unless stated. Later sessions correct earlier ones;
FIRMWARE_MAP.md and VALIDATION.md hold the current state.


Input: FPUPDATE.DAT sha256 709e26f6...3236 (matches fujimod xpro1-382). Read-only copy in fw/.
RAM image: analysis/xpro1_382_ram.bin sha256 e5f7efaa...990e, 9 regions all hash-verified (scripts/xp1unpack.py).

## Boot emulator (scripts/xp1boot.py, Unicorn Cortex-R5F x2, shared 256 MiB DRAM + 0x40000000 alias)
Reaches: loader -> DRAM/clock init -> NAND bad-block scan -> kernel0 on both cores ->
both-core barrier -> application (0x77xxxx-0x9cxxxx) RTOS init -> task creation.

Models (documented in the script):
- cp14 c2 core identity at 5 sites (0x4003 core0, 0x5003 core1)
- NAND spare window 0xFFF46400 reads as erased flash
- 0xFFFA8000 done bit 26
- core1 started at loader when 0xFFF88028 bit 24 set (hypothesis, --release-core1)
Stand-ins (printed every run):
- 0x4760 NAND installed-image header probe -> 0
- 0x491C loader handshake on 0x40021444 (no writer in the image) -> skipped

## Current blocker
Core1 copies an inter-core message whose length/source are garbage (memcpy via 0x96abcc,
len from the message header) and overwrites the task table; core0 then creates task 0x50
(entry 0x85e288) with a stack pointer of 0xe593f010. Cause: inter-core messaging hardware
(mailbox / interrupts) not modelled yet.

## Update file format (confirmed against the 3.82 updater code)
- 0x20C = ~sum(inverted payload bytes) over hdr[0x240] bytes from 0x25C (sub_F7D458; matches stock).
- 0x248/0x24C = part-2 (0x21C-byte trailer) length and ~sum of its bytes (sub_F7D3F4); kept unchanged.
- Reader sub_F7DD2C reads parts by the 0x23C-0x258 table. Version 0x204/0x208; mods use 3.83+.
- scripts/xp1build.py: selftest rebuild == stock byte-for-byte; compressed sections patched by
  optimal re-encode of a window inside one 16 KiB stream page (stock never straddles pages,
  references do cross pages); verify = fresh rebuild equality + full decode with own and
  third-party decoders + checksum + no stray bytes. Encoder test on 3 dummy patches: PASS
  (29 file bytes changed incl. version/checksum). Test outputs deleted, nothing to flash yet.

## Kernel / RTOS findings
- Each core runs its own kernel copy (core0 0x40000, core1 0xD0000); app sections shared.
- Service table pointer at 0x40A8D220. Core1 receive (0xD97A4) dispatches via 0xD3BC0 to a task
  that is itself waiting, returns E_OK with a null message -> corrupt task table later.
  Likely cause: dispatch from non-task context / interrupt-exit path not modelled
  (no interrupt controller or tick timer yet).

## Feature reconnaissance
- Film simulation names in ASCII only in a debug overlay (0x143D70C); real menu text is a
  localized resource -> new menu entries need the resource format decoded.
- AUTO_ACT.SCR recognised as a card file type (0xF4FB28); script engine gate not yet located.

## Hardware map (session 2, all derived from firmware code; see xp1boot.py class docstrings)
- Interrupt controllers: core0 0xFFFB3000, core1 0xFFFB4000, 96 lines. +0x80 enable W1S, +0xA0 W1C,
  +0xC0 soft set, +0xE0 soft clear, +0x120 EOI, +0x200 vector (read = ack), +0x230.. in-service,
  +0x400+4n handler, +0x800+4n priority. Line 90 = inter-core dispatch IPI (kernel 0x40D40,
  sender 0x4485C). Logical->physical IRQ map table at 0x84BF14 (12 bytes: line, prio, cfg).
- Vectors: core0 low (0x0), core1 high (0xFFFF0000, 64 KiB shared SRAM also holding spinlocks).
- Timers 0xFFFA9000: enable +0 (mask<<16|val), channel n at +0x100*(n+1) (+8 count down, +C reload);
  channel 7 = 1 ms kernel tick (30000 counts), line 27 on both cores (each kernel ticks itself).
  Channel 10 also runs (line 30).
- GPIO 0xFFF89000: port n at +0x40*n, +0x14 input. Port0 bit2 / port2 bit10 feed boot-cause bits.
- Serial (SIO) 0xFFF84000, channel n at +0x40n: +0C ctrl/status (bit9 done), +10 rx level,
  +18 rx, +1C tx. Power IC on channel 2: word (reg<<8)|0x8000 write|data. Reg 0x60 bits 7..4 =
  power-on cause; 0x40 = direct normal start (0x855104 decoder; 0x8553BC path = power off).
- I2C 0xFFF85000, 2 channels (+0x40): +0 ctrl, +4 addr<<1|rw, +8 start bits, +10 cfg, +18 status
  (bits 3..2 ack). Completion lines 73 (ch0) / 74 (ch1). Devices (table 0x84DFAC): 0x30 ch0,
  0x18 ch1, 0x44 ch0, 0x72 ch0. Driver 0x85F010; waits on flags 0x9DE944/948 set by
  callbacks 0x85EF40/0x85EF64.
- Kernel: per-core copies, service table pointer [0x40A8D220] (0x400C0400, per-processor slots),
  spinlocks ldrex/strex (sites listed in xp1boot.py), rot_rdq 0x4C850.
- Emulator fixes: fine interleave (1000 insns) because kernel1 must finish task init before
  core0's app activates core1 tasks (real cores run in parallel); exclusive monitor modelled.

## Boot progress (session 2)
loader -> kernels -> both cores' RTOS running with 1 ms ticks and IPIs -> power IC handshake ->
normal power-on path -> stuck waiting for I2C channel 0 completion (device 0x30 first).
- Clock controller 0xFFF88040: bit 28 PLL enable -> bit 24 locked (modelled).
- I2C modelled (all bytes ACK; placeholder register chips at 0x30/0x18/0x44/0x72; 0x44 is
  written first: reg 1, 0, 2, 3, 4).
- NAND (0xFFF46000): app FTL scans spare (+0x400..0x40C, 4 words) of every block via 0x932F28;
  logical->physical map at 0x9DE9E0+8 (u16 per logical block). Read API 0x8631D0(lblock,
  count, buf, cb, [sp]=async). Observed reads: lblock 0x57 x1 and 0x12 x0x11 (= section-5
  flash 0x240000..0x460000, i.e. logical == physical for the firmware area).
  NAND content = inverted DAT payload (updater 0xF7D494 inverts before writing).
- DMA: memory fill/copy engine (driver 0x7F040C configure, 0x7F076C start, regs 0xFFF2xxxx,
  0xFFF36000); 0x7F0C14 = DMA fill with completion callback. Boot now waits for a DMA fill
  completion (flag 0x9DEC5C set by callback 0x86175C).

## Boot progress (end of session 2)
core0 executes ~7300 distinct blocks: RTOS, PMIC regulator setup, I2C chip 0x44 init, PLLs,
NAND FTL scan, then waits on the first DMA job. Next: DMA controller model, then NAND data
(spare format for the FTL), then display/OSD, then buttons (likely via PMIC/sub-CPU or GPIO).

## Session 3 (continuation) results
- DMA controller 0xFFF61000 modelled (ch n at +0x40n: +0 src, +4 dst, +8 bytes, +0x10 mode
  (0x33 = 32-byte pattern fill), +0x24 status, +0x28 ctrl (8 reset, bit0 start), +0x2C cfg);
  completion line 0x43+ch (ch0 = 67). Only fill (0x33) and plain copy (0) implemented.
- Imaging twin units (index 0 at 0xFFF23000.., index 1 at 0xFFF27000..): +0x0000 reset
  handshake bit16, +0x1000 stop/idle (+0x28 bit1), +0x2000 busy bit28 -> modelled as
  always ready/idle/done (they are image-pipeline engines; fine for UI boot only).
- I2C 0x30 = "PWIC" power IC (task 'pwic', entry 0x85E288; 55 register fields from table
  0x84CA48 programmed at start, then status regs 0x20..0x23 polled continuously).
- Display controller 0xFFF50000 modelled: line 63, handler 0x8F7D78, status +0x10 W1C
  (bit12 -> flag 0x3C, bits0-7 -> flag 0x3D), enable mask +0x18, control +0x40 bit0,
  layer buffers at +0x80 (0x42416000) and +0x290 (0x42316000). Frame events at ~60 Hz.
- Tools: scripts/xp1tasks.py dumps TCBs (core0 TCB array 0x40057604, stride 0x38, +0xC state
  0x12 = waiting, +0xD priority, +8 tinib: [attr, exinf, entry, pri, stksz, stk]).

## Current state
Boot reaches the application's steady state: ~145 tasks on core0, almost all waiting on
messages/flags; core1 idle. No UI drawing yet. Enabled but silent lines: 43 (handler
0x88B7DC) and 82 (handler 0x89C7EC); both handlers only touch software state around
0xA4xxxx, so their hardware is still unidentified. Likely missing event sources for the
UI to start: sub-CPU / key scan, lens communication at power-on, sensor frames.
Next: identify lines 43 and 82 hardware (trace who enables them, via 0x7A33F4 logical ids),
find the mode-manager task and what it waits for before entering REC/live view, then dump
the display layer buffers as images to see the first UI frame.
- I2C 0x30 "PWIC" status regs 0x20..0x3B are read as 4-byte replies via 0x85DFC4; the last
  byte must have bit 7 set (reply valid). Modelled (PowerMicro); the pwic task now finishes
  and signals semaphore 0x2D.

## Boot milestone trace (key debugging tool)
The firmware logs boot milestones through 0x96EEB8(code) (trace buffer used only when
[0x409C89B0]==1). Hook 0x96EEB8 and log r0. Codes: 0x01MMxxxx = start of module step,
0x11MMxxxx = end. Static map of all 137 sites: grep "bl #0x96eeb8" in disasm.txt with the
movw/movt before it (script in session 3 notes: lab:probe24.py pattern).
Reached so far: 01010000 01010100 11010100 11010000 01040000 01020000 010b1000 110b1000.
Blocker: module 0x0104 (state at 0xA7C78C/+0x50, phase 0xA7CD80+6) logs its start in
0x97391C and calls 0x972028, which queries drives 'A:' (SD card) and 'C:' via 0x964C9C;
its end (0x88 -> 0x971CBC) is logged in 0x97388C, which never runs. So the file-system /
card mount step never completes: an SD host controller model (or a clean "no card"
answer) is needed next. GPIO port 8 bit 2 (0xFFF89214) is NOT card detect: the loader reads
it at 0x47EC and, when set, does not start core1 (boot strap).
Other milestones not reached yet include 0x0108, 0x0109xx (0x971BF0..0x9785D0), 0x0110xx
(0x1113A44..), 0x02xxxxxx (likely shooting mode), 0x03xxxxxx, 0x04xxxxxx.

## Session 4 (continuation) results
- FIX: core1 is woken by the loader's soft interrupt 90 on core1's controller (0xFFFB40C8
  bit 26, loader 0x47D4); 0xFFF88024/28 writes at 0x47F8 are SD slot power, done only when
  a card is present. CORE1_RELEASE now uses the IPI.
- GPIO port 8 bit 2 (0xFFF89214) = SD card detect, 1 = no card (loader 0x47EC, app 0x9306EC
  via 0x936E10 media query). Default now "no card" -> milestone 0x11040000 reached.
- Line 43 = imaging front-end interrupt (handler 0x88B7DC): start-up module 0x0102 waits for
  it; modelled as a 60 Hz sensor frame signal -> milestone 0x11020000 reached.
- Line 82 (handler 0x89C7EC, driver 0x89Cxxx, device probably 0xFFF70000) still unknown;
  pulsing it changes nothing visible.
- Milestones now: 01010000 01010100 11010100 11010000 01040000 01020000 010b1000 110b1000
  11020000 11040000 (built into xp1boot output).
- Start-up state machines: engine 0x972E88, decoded by scripts/xp1stm.py. Live states after
  600M insns: [0,1,6,3,6,1], last events [1,1,7,1,5,3]; SM3 in state 3 accepts nothing
  (finished). Message handler for SM4: 0x42xx codes (0x4208->1 ... other->5) at 0x973060.
  Next: understand SM0/SM1/SM2/SM5 waiting events (row decode: entries are (event, action id,
  action fn, next)); find the message codes that post those events and who should send them.

## Session 5 (continuation): start-up state machine wiring
- Event posters per SM (message -> event): SM2: 0x4202->1, 0x4200->2, 0x4201->3, 0x4206->4,
  0x4207->5, 0xAA00->6 (handler 0x9731A8..0x9732B0). SM3: 0x4208. SM4: 0x4203, 0x4209,
  0x420A, 0x420B. SM5: 0x4204, 0x4206. SM0/SM1 kicked by 0x97331C / 0x9732CC (event from
  [0xA7C78C+0x18] mode flag). Post helper: 0x971E28(code, len, data) to mailbox 0x32.
- Start-up callbacks handed to other modules: 0x971FC8 (posts 0x4201) via 0x891E40;
  0x97200C (0x4202) via 0x892490; 0x9723E8 (0x4204/5) via 0x9704E8; 0x971EE8 (0x4209) via
  0x9AE734; 0x971F4C (0xAA00) via 0x972380.
- Observed (600M insns): cb4206, reg4204/5, cb4204/5, reg4202, cb4202 happen; reg4201 and
  reg4209 registrations never happen; 0x4200/0x4207/0x4203/0xAA00 never posted.
- 0x4200 is posted by 0x971FB8 from SM2 action 0x973BCx, which also logs milestone 0x01080000
  (never seen) -> SM2 has not reached that state. SM2 sits in state 6.
- Idea for next session: inject the missing SM2 event as a diagnostic (not a model) to see
  what lies beyond, or decode SM2's full transition table (scripts/xp1stm.py row()) to find
  which state/event leads to action 0x973BCx, then who should post it.
- KEY FINDING: SM2 action 5 (0x973B40, on 0x4202 in state 1) reads the start-up mode word
  [0xA7C78C+0x50] = 0xA7C7DC. Mode 0/7 (and 5/6) skip shooting start-up and park SM2 in
  state 6 (idle) -> that is why the boot stops. Nothing writes 0xA7C7DC except the BSS clear,
  so the legitimate writer (power-switch start path) is still missing in the model.
  Diagnostic (forcing mode 1 at 0x973B40, lab:probe30.py pattern): boot continues to
  01070000 01030000 11030000 11070000 01060000 (module 0x0106 starts, not yet finished).
  Next: find who should write 0xA7C7DC (search stores via pointer arithmetic, or watch writes
  in a short run with the PMIC cause variants), make it legitimate, then chase module 0x0106.
- SM0 decides the path: its event = [0xA7C78C+0x18] (0 -> action 2 0x973D58, which fills the
  start-up parameter block at 0xA7C7DC via 0x97269C -> 0x7841C4 and kicks SM1/SM5; 1 -> action
  3 0x973CC4, the path we take). [0xA7C78C+0x18] becomes 1 at ~58.9M insns (round 58877),
  written by core0 inside the message-receive wrapper (pc 0x96AB4C), i.e. it arrives as
  message data copied into the start-up task's buffer, not by a plain store found statically.
  Next: identify the start-up task's receive buffer (likely 0xA7C78C itself; first word held
  0x32324208 = message 0x4208 for mailbox 0x32) and which message sets +0x18 = 1 and who sends
  it (probably the power/boot-cause side saying "start without display"); compare with the
  power-switch path so +0x18 = 0 and the mode block gets filled legitimately.
- Workspace survived an environment restart; leftover background runs were stopped.

## Session 6: legitimate power-switch start (no forcing)
- Power-on cause: PMIC reg 0x60 bits 7..4. 0x10 = power switch (0x855460 debounces GPIO
  port 0 bit 0 = switch ON for 4 ticks, else powers off); app 0x96F844 maps 0x10/0x30 -> 2
  (shooting start), 0x40 -> 1, 0x80/0x20 -> 0. Emulator default is now 0x60=0x10 and GPIO
  port 0 bit 0 = 1 (switch ON). Old 0x40 default gave a non-shooting start (mode 0).
- Mode-manager events (0x782338): event 12 when start reason == 2 -> request state 2;
  event 13 otherwise -> state 0xA/0xB. Mode word 0xA7C7DC = switch on [0x9CF4B0]:
  2->8, 3->1, 4->2, 5->3, 6->4, 7->5, 8->6, 9->7, else 0. Shooting start = mode 8.
- Signal table 0x85B834 (60 x 0x1C): id, ..., +8 type (byte 9 == 2 -> GPIO), +0xC
  (port<<16|bit), +0x12 active level, +0x15 debounced state, +0x16 raw. Power switch =
  id 0x30 (port 0 bit 0, active high). SD detect = id 0xB (port 8 bit 2, active low).
  Active-low ids with my all-zero GPIO read as active: 0x1E (p2 b12), 0x27 (p4 b4),
  0xC (p0 b10), 0x29 (p0 b11) -> check what they are (buttons/doors) if trouble.
- Start-up step 0x9726B4 (inside SM0 action 2) calls 0x7A0A7C(1): programs unit
  0xFFFA8000 +4 (cfg table 0x812240), sets bit 24, waits <=100 ms for line 72 (logical
  0x42, handler 0x7A0744). Without it the switch/key scanner (0x85AE78) never started,
  so SM1's first-start check 0x9725F0 saw no power domain in use, started module 'flash'
  and sent 0x5800 to 'lswatch' (standby: watches switch; switch ON -> 0x580C -> signal
  dispatcher 0x859A74(0x30) -> NULL handler -> jump to 0 = reboot loop).
  FIX: AuxUnit device model (0xFFFA8000) raises line 72 once per start. Now: no reboot,
  mode stays 8, scanner runs, signal events dispatched (0x859A74 = signal dispatcher,
  NOT a reset routine).
- Status after fix (300M insns): milestones ... 01060000 11040000 01040000 (16 total);
  SM states [0,1,3,3,6,1], events [1,1,7,1,5,3]. Next: find what 0x0104 restart and
  0x0106 wait on; then UI frame dump.
- Display +0x40 is NOT a run bit: it is the command-list descriptor FIFO (see Display
  docstring). Modelled list execution (slot first word := 0 at next frame). vglib task
  (id 62, mailbox 0x3E, state 0xA44F3C) was stuck in 0x8F8124 waiting for slot
  0x4241A000 to complete -> module 0x0106 (display path switch via 0x891E40, callback
  0x971FC8 -> msg 0x4201 -> SM2 event 3) now finishes: milestone 11060000.
- Module loggers: 0x971C44 (0x0106), 0x971CBC (0x0104) called by SM actions with
  0x87 = start / 0x88 = end. SM3 runs module 0x0104, SM2 runs 0x0106.
- Start-up task SM2 event map (0x97318C) from message id: 0x4202->1, 0x4200->2,
  0x4201->3, 0x4206->4, 0x4207->5, ...->6, (0x9732C4) 7.
- Tools: /tmp probes are throwaway; vglib unwinding trick: TCB +0x18 saved sp,
  [sp+0x20] = resume lr, [sp+0x1C] = fp, then fp chain ([fp] = lr, [fp-4] = prev fp).
- SM ENGINE FIX: 0x972E88 indexes T[event * w + state], w = u16[0x974030+2i] = number of
  STATES (widths [2,2,7,4,7,3]). xp1stm.row(i, state, nev) fixed. Actions set states
  themselves (strh to 0xA7CD80+2i) or via entry fns.
- Master SM0 action 0x973CE8 (each start-up message): runs SM1 0x9732CC, SM5 0x972F58,
  SM2 0x97318C, SM4 0x973008, SM3 0x973104; when ALL return 1 -> SM0 state 1 and
  0x972518 (start-up complete -> shooting mode). Done states now: SM1=1, SM2=6, SM3=3,
  SM4=6 all done; SM5=1 NOT done: needs event 2 = message 0x4204.
- 0x4204 comes from callback 0x9723E8 registered by 0x972528 -> 0x9704E8(0, cb) ->
  0x9707D4: overlay/program load id 0 (msg 0x4300+id to mailbox 0x33; names
  'flashloader', 'elfloader', 'LoadEnd', 'WaitLoad'). In emulation the callback runs
  with r1 = 1 (FAILED) because NAND reads (API 0x8631D0, e.g. (0x57,1,buf) and
  (0x12,0x11,buf)) return nothing real. NEXT BIG STEP: NAND controller + data model
  (NAND image = DAT payload XOR 0xFF; find controller regs from 0x8631D0 path and the
  block/page -> offset mapping, maybe FTL). Then start-up completes (0x972518).
- NAND read API 0x8631D0(lblk<0x400, count, buf, flags): needs [0x9DE9E0]==1 (driver
  ready); physical block = u16[0x9DE9E0 + 8 + 2*lblk] (block map filled at init, probably
  by scanning spare areas -> my spare model returns 0xFF everywhere); request block on
  stack (phys, count, [0x84BB3C+0xE8]-[0x9DE9E0+4], buf|0x40000000, ...) -> 0x93D1F8...
  Controller around 0xFFF46000 (spare window 0xFFF46400-0x800). Plan: trace one read
  end to end (registers written, DMA used, completion IRQ), map logical blocks to DAT
  payload offsets (payload XOR 0xFF = NAND image), then model.
- NAND controller trace (first read, lblk 0x57): base 0xFFF46000. Writes: +0xE8=0x10003,
  +0x00=1, +0x50=0x22212221, +0x78=2, +0x04=0x108, +0x98=0x80000000, +0x58=0x330,
  +0x18=0x80A3/0x8083, +0x1C=0x300000, +0x60=0x15C0, +0x20=0x200, +0x24=0x15C0,
  +0x08=0x802041 then 0x8023F3 (row addr? 0x2041 = blk 0x81 pg 1 if 64 pages/blk),
  reads spare +0x400..+0x40C. DMA sub-block +0x880..: +0x8A0=0x80301000, +0x884=0x10000,
  +0x8A4=dest phys (0xD3B580), +0x8A8=0x100000, +0x88C=1 start, status +0x890/+0x884.
  Drivers: 0x8A52xx..0x8A5Bxx (controller), 0x92F9xx..0x932Fxx (DMA + spare).
  Tool: lab:probe66.py pattern (hook 0x8631D0 entry, then log MMIO 0xFFF40000-6FFFF).

## Session 7: NAND model, start-up completes
- NAND image = DAT payload XOR 0xFF; 128 KiB logical blocks; block map at 0x9DE9E8 is
  identity. Section table (RAM 0x770040, 0x2C-byte entries) lists NAND offsets that match
  the payload: loader 0x40000, sec0 0x80000, sec1 0xA0000, table 0xE0000, sec4 0x100000,
  sec5 0x240000 (blocks 0x12..0x22), sec6 0x460000, sec2 0xC80000, sec3 0x1540000.
  Used blocks also 0x57..0x74, 0x82.. (data/resources).
- HLE: Machine(nand_dat=fw/FPUPDATE.DAT by default) hooks read API 0x8631D0 and copies
  whole blocks (bypassing the controller). Reads seen: (0x57,1 -> heap 0xD3B580) and
  (0x12,0x11 -> 0x42C85660 = compressed section 5, loaded by flashloader id 0).
  Result: load callback 0x9723E8 succeeds -> 0x4204 -> SM5 done -> master SM0 calls
  0x972518 (start-up complete) at milestone 15.
- Then a clock/memory switch (0x7A6D38): 0xFE80D800 (+0x44=1, poll +0x4C bit0) and
  0xFE80C000 (+0x1C0=1, poll +0 bit4 W1C). Both modelled as "done". Milestones now 17:
  ... 11060000 01010100 11010100. Next: what follows 0x972518 (shooting mode start).
- Speed: ~10 s per 300M insns again (the spin loops made it ~290 s).
- Prefetch aborts are now delivered to the firmware (Core.enter_prefetch_abort: IFSR=0xD,
  IFAR, LR=addr+4, ABT mode, vector 0x0C). The app demand-loads code through MPU
  permission faults (handler 0x97111C -> 0x971348). First one: task entry 0x15F1078
  (section-6 code). No more halts. NAND reads seen: (0x57,1) (0x58,1) (0x12,0x11)
  (0x59,1)x2 (0x64,0x11) (0xAA,5) (0x82,1) (0xC4,7).
- Serial status +0x0C: bit 9 (complete) now always set, bit 8 = reply waiting.
- Milestones now 20: ... 11010100 01020000 11020000 11090600, then no progress in 900M
  insns (~320 s). Core0 is busy with endless serial traffic on handle 3 = SIO channel 0
  from module 'lensdc' (0x9A0608; strings "IRIS same pos.", "IntrBusy Ctrl : Focus";
  chain 0x9A2220 -> 0x9AB5D4 -> 0x9AA2xx/0x9AAxxx -> 0x9AA1B8 -> send 0x977E6C), words
  like 0xE800, 0xEC00/01, 0xE488, 0xE058, replies are 0 (no device on ch 0).
  Candidates: lens (needs "no lens" via a detect input, or a lens model) or the body's
  focus/iris/shutter motor driver ('fshut' module at 0x9AE4D4). Check the active-low
  GPIO signals 0x1E (p2 b12), 0x27 (p4 b4), 0xC (p0 b10), 0x29 (p0 b11): one may be
  "lens attached". Next: identify the ch0 device and model "no lens" or a lens.
- After start-up the shooting app runs its own SM engine (0x10A81E0; logs 0x01020000/
  0x11020000 again at 0x10AB864/0x10AB848) and 0x11090600 (0x1098AC8 <- 0xF9C184).
- OSD layer buffers (from main list 0x42416000: 640x480, stride 0xA00, 32 bpp, double
  buffered 0x419FB100 / 0x41CFB100) are still blank at 300M insns: UI not drawn yet.
  Dump tool pattern: lab:probe73.py (PIL Image.frombuffer RGBA/BGRA). Copy kept as
  scripts/xp1osd.py.
- lensdc init 0x9AB500: writes a 0x16-entry register table (0x982BE0) via 0x9AA274,
  sets [0xA863B8]=1 when done; the endless traffic afterwards is periodic driving.
- App reads input signals 0x2D (p15 b1), 0x30 (switch), 6 (p2 b10) via 0x77C33C/0x858CC8;
  0xC/0x1E/0x27/0x29 only through the signal dispatcher callback [0x9DE7A8].
- Static milestone scan: 184 sites. Shooting mode: 0x02000000 logged by 0x10F6D88 (end
  0x12000000 at 0x10F6D80), reached via handler tables 0x10F338C (fn 0x10E5504) and
  0x10F2AEC (fn 0x10EE818) of the app SM engine; other 0x02xxxxxx at 0x10F94xx,
  0x10FF0xx.., 0x1101xxx.., 0x11256C8. NEXT: decode the app SM engine 0x10A81E0 (like
  0x972E88) to see which machine/state/event leads to 0x10E5504/0x10EE818 and what it
  waits for (lens init? sensor? sub-CPU?). Lens serial (ch0) may need a model.

## Session 8 notes
- App SM engine 0x10A8158 decoded: scripts/xp1appstm.py (14 machines; T=[0x10AC2B4+4i],
  A=[0x10AC7D8+4i], E=[0x10AC810+4i], w=u16[0x10AC4F0+2i], event u16[0x1280F2C+2i],
  state u16[0x1280F48+2i]; index = event*w + state). At 300M insns: states
  [1,0,5,0,...], events [7,0,6,1,...]. App SM2 state 5 = done (all -> 0x10AADF4).
  App SM0 state 1: ev6 -> 0x10ABB60 (next -5), ev8 -> 0x10ABC60 (next -2), others ->
  0x10ABBB8 -> 0x10A951C (dispatch on app message id u16[0x128A6F0]: 1->SM2 ev0,
  2->SM2 ev1, 8 (payload [0x128A6F8]->[0] 0x22 / 0xFA) -> SM2 ev2/ev3, 9 ...).
- 0x10E5504 / 0x10EE818 (log 0x02000000) are NOT in these machines: they are entries of
  handler arrays 0x10F30F8 (index 165) and 0x10F2AB0 (index 15) referenced from mode
  descriptors at 0x10F3144..0x10F318C (per-mode event handler tables). Find the
  dispatcher that indexes those arrays (xref 0x10F3144 / 0x10F318C users).
- lensdc init completes ([0xA863B8]=1). Serial log is small; ch2 (PMIC) has most traffic.
- MODE engine 0x10DE4E4 decoded: scripts/xp1modestm.py (34 machines; T=[0x10F2EC8+4i],
  A=[0x10F313C+4i], E=[0x10F1714+4i], w=u16[0x10F179C+2i], event u16[0x13A3414+2i],
  state u16[0x13A33D0+2i]; index = event*w + state, confirmed at 0x10DE56C).
  Shooting start 0x10EE818 (logs 0x02000000) = machine 2 (w=6) action 15, in states
  1/3/5 for events 14..18 (+ state 5 ev 14). Live at 300M: machine 0 state 1 (ev 42),
  machine 12 state 22 (ev 32), machine 2 state 0 ev 0 (never kicked).
- Machine 2 events come from 0x10DFB60(msg, arg): msg 4->ev0, 0x30->1, 0x31->2,
  0x2E->3, 5->4, 0x3E->5, 0x3F->6, 0x2F->7, ...->8 (more cases further down, read the
  whole function). Callers 0x10EFFDC/0x10F0118/0x10F0180/... are entry fns of other
  machines (table ~0x10F188C). NEXT: map all msg->event cases, find which message moves
  machine 2 to state 1 and then events 14..18, and who should send them (follow machine
  0 state 1 / machine 12 state 22 waits).
- Shooting start chain (mode engine): machine 5 state 0 ev0 -> 0x10EE818 (0x02000000);
  machine 5 events come from 0x10DF880 (msg 0xE4->ev0, 0xE5->1, 0xC->2, else 3), called
  by machine 3 actions 6/22/23 (forwarders, only in machine 3 states 2/3, events 1/8);
  machine 3 events from 0x10DF9F4, called by machine 0 actions 20/25/27/42/43 (machine
  0 states 4/9/10). scripts/xp1modeup.py K walks this upward.
- Master mode machine 0 (w=11) dispatcher 0x10DFFF4(msg,arg) maps msg -> event:
  4->2, 5->3, 2->4, 3->5, 0x16..0x19->6..9, 0x1B->0xA, 0x1D->0xB, 0x1C->0xC, 0x1E->0xD,
  0x1F->0xE, 0x20->0xF, 0xC->0x10, 0x22->0x11, 0x21->0x12, 6->0x13, 7->0x14, 0xB->0x15,
  0x27->0x16, 8->0x17, 9->0x18, 0xA->0x19, 0xD..0x15->0x1A..0x22, 0x2A->0x23,
  0x1A->0x24, 0x23->0x25, 0x24->0x26, 0x3B->0x27, 0x26->0x28, 0x25->0x29, 0x28->0x2A,
  0x29->0x2B, 0x2B->0x2C, 0x2C->0x2D. Live: only ev0 (init -> state 1) and ev 0x2A
  (msg 0x28) arrived. State 1 notable: ev1->0x10F0720, ev2 (msg 4)->0x10F06AC,
  ev3 (msg 5)->0x10F0328, ev16 (msg 0xC)->0x10F0660, ev40 (msg 0x26)->0x10F04AC.
- Start-up completion 0x972518 -> 0x854E48 -> module #5 interface 0xE0EC80, [+0xC] =
  app main 0xF57540. NEXT: find who should send mode-manager messages 2/3/4/5 (mode
  requests) to the task that calls 0x10DFFF4, starting from app main 0xF57540, and what
  that sender waits on.
- Mode manager task: entry 0x10E2ECC, mailbox 0x23, message id = 0x3300 + code, then
  0x10DFFF4(code). Poster 0x10DD324(code,...); per-code wrappers 0x10DA4xx..0x10DAFxx
  (code 1 @0x10DAAC4, 2 @0x10DAFB0, 3 @0x10DAA9C, 4 @0x10DAA58, 5 @0x10DAA14). Sent
  during boot: 0x3300 (init, via 0x10DAE90 <- 0xFA1510) and 0x3328 (0x10DA4C4 <-
  0xF9A7E8 <- 0xFC4B14). Code 4/5 wrappers are reached from handler tables 0x1002BD4 /
  0x1002BDC (fe4d58/fe4d34); code 2/3 from 0xF85CCC/0xF85C8C.
- Code 2 request = action 91 (0x10B1DFC -> 0xF85CCC) of machine 2 of a THIRD engine
  0x10B0070 (scripts/xp1ctlstm.py; 4 machines: T=[0x10B339C+4i], A=[0x10B33AC+4i],
  E=[0x10B33BC+4i], w=u16[0x10B290C+2i], ev u16[0x128AF94+2i], st u16[0x128AF8C+2i]),
  in machine 2 states 2/3 on event 90. Live at 300M: states [0,3,0,0], events [0,1,0,0]
  (machines 0, 2, 3 never kicked). NEXT: find who kicks control machines 0/2/3 (event
  stores at 0x128AF94+2i then 0x10B0070(i)) and why that does not happen.
- Control engine machine 1 (flash/strobe messages): 0x1700->ev0, 0xAC00->1, 0x1701->2,
  0xAC01->3, 0x1705->4 (kicks machine 0, state 5), 0x1706->5, 0x1718->6 (state 4),
  0x1719->7, 0xAC03->8. Live state 3. 0x1718 is sent by the 'flash' charge module
  (0x86F8xx, strings "Start/Stop ... Charge of a Flash"); 0x1705 by code at 0x9B78xx.
- Mode request codes 4/5 come from GUI scene handler tables (0x1002BC4 etc., pointer
  array at 0x10004C0..0x10004FC): a GUI scene framework is involved.
- Silent IRQ lines (enabled, never raised) at 300M: 8 (handler 0x885324 = lswatch
  power-off path, keep silent), 42 (handler 0x887B60: reads 0xFFF28028 bit 1, state
  0xA43590, unregisters itself; edge/one-shot style), 57 (0x92FFAC NAND DMA, not needed
  with the HLE), 82 (HDMI 0x89C7EC). Probe: lab:probe80.py pattern (wrap
  ic.raise_line, compare with enable bits; handler = ic.regs[0x400+4*line]).
  NEXT candidate: line 42. Find who registers it (0x7A33F4 with handler 0x887B60), what
  it waits for, and what real event raises it.
- Line 42 (handler 0x887B60) is an edge/change interrupt of an external signal
  (registered as logical id 7 or 6 at 0x887A78 depending on the level; re-armed for the
  opposite edge). Constant inputs give no edges, so it is not the blocker.
- REAL BLOCKER FOUND: task 51 (flashloader, entry 0x970B3C) waits on semaphore 0x22 =
  NAND driver recursive lock (0x930070 lock / 0x930040 unlock; owner task id at
  0x40A8D1F0). The owner is task 21 (entry 0x965408, file system), stuck inside the
  real NAND driver (0x932C58 -> twai 0x96B894) waiting for controller completion
  (line 57, handler 0x92FFAC, never raised). Its chain: 0x949428 -> 0x94BA2C ->
  0x937330 -> 0x93CAF0/0x93CA54 -> 0x93D93C -> 0x940394 -> 0x932EE0 -> 0x932C58.
  So file-system/FTL I/O goes through the controller, not the 0x8631D0 API.
  NEXT: model the NAND controller (0xFFF46000: command/address via +0x04/+0x08/+0x18,
  spare window +0x400, DMA +0x880.. dest +0x8A4, start +0x88C, completion -> line 57)
  enough for reads (data from the NAND image, spare from a synthetic layout) and
  writes/erases (to an in-memory copy). Read driver 0x930A44..0x933CDC for the protocol.
  Note: the DAT payload has no spare bytes; FTL metadata for the C: area may need a
  freshly formatted (all 0xFF) state so the firmware formats it itself.

## Session 9 notes
- NandCtl device (0xFFF46000): any +0x08 write with bit 23 completes after 2 rounds
  (raise line 57, handler 0x92FFAC just wakes the waiter); spare window reads 0xFF; no
  data transfer yet. Result: the file-system task 21 finished its scan (~3600 ops) and
  released the NAND lock (owner 0x40A8D1F0 = 0).
- Still 20 milestones even at 1.5G insns (507 s, ~3M insns/s; performance is now a
  problem: profile Python MMIO hooks, lensdc serial polling and NAND ops).
- Blocked at 600M: task 51 (flashloader 0x970B3C) is in the semaphore-0x22 path of
  0x863B28 (taken because 0x7EBDF4() != 0): loop of r6 x {sleep 14 ms (0x8119F8), progress
  0x970F1C(n<<17)}; it holds sem 0x22 meanwhile, so FS task 21 waits in 0x9300A4.
  Task 8 (entry 0x869B88) waits in the serial driver (0x7A26B8) for a PMIC read
  (0x85E5F4 <- 0x85E7A4): serial channel lock or completion. Check whether r6 is huge,
  whether software timers (0x8117F8) fire at the right rate, and what holds the serial
  lock (lensdc on channel 0?).
- Speed: per-block coverage hook made optional (Machine(coverage=False); CLI keeps it).
  Cascade found and fixed: software timers are serviced by a task on mailbox 9 (line 30
  handler 0x811FBC posts msg 0x1900); that task (8, entry 0x869B88) was stuck on serial
  channel 2's lock because another task spun in 0x7FF5F0 waiting for TX FIFO level
  (+0x14) == 0 -> SerialBus now reads +0x14 as 0. Then a PLL at 0xFFF88048 (bit 28 ->
  wait bit 24) spun -> PLL read model widened to 0xFFF88040..0xFFF8805F.
  Now 22 milestones (... 11090600 11040000 01040000), 1.5G insns in 54 s.
- Interrupt lines 25 and 73 fire constantly from the timer model although not enabled
  (2.5M raises per 100M insns): wasteful; consider skipping raises of disabled lines.
- After the fixes no task is blocked outside a message receive at 600M: the system is
  idle, waiting for an external event. Loader loop (0x863B28) completes (21 progress
  calls). Mode manager still machine 0 state 1 (only msg 0x28 so far).
- UI engine 0xFB8A00 decoded: scripts/xp1uistm.py (90 machines; T=[0x10002DC+4i],
  A=[0x1000480+4i], E=[0xFFEDC0+4i], w=u16[0x1001C3C+2i], ev u16[0x1228810+2i],
  st u16[0x12288C4+2i]). UI machine 24 (w=4) posts the mode requests: state 0 ev 1 ->
  0xFE4D58 (mode code 4, REC?) next 1; state 0 ev 11 / state 2 ev 2 -> 0xFE4D34 (code 5).
  Live at 600M: machine 24 state 0 event 0 (never kicked); active UI machines: 4 (st 6,
  ev 5), 23 (st 0, ev 17), 79 (st 2, ev 2), 80 (st 1, ev 1).
  Machine 24 events come from 0xFBDA58 (msg code compare; code 4 -> ev 1 roughly),
  called by 0xF9CAC8 <- 0xFA9BF4/0xFAA2xx/0xFAB4xx <- 0xFC4244/0xFC4AC4.
  NEXT: decode 0xFBDA58's exact code->event map, find which code/event kicks machine 24
  with ev 1, trace its sender up to the root event (likely a hardware status: sub-CPU,
  key, lens, eye sensor or OVF/EVF lever) and model it.
- 0xFFFA8000 IS THE ADC: 8 channels, result = [+0x10+4n] & 0x3FF (reader 0x7A07C0,
  cache u16[0x9DE7C8+2n] filled by 0x85A4D4). Before, all channels read 0, so every dial
  position was unknown and button 0x25 (ch7 range 0..0x64) read as pressed. AuxUnit now
  returns ADC_DEFAULT (ch1 0x230 -> id 0x16, ch3 0x3EF -> 0x32B, ch4 0x203 -> 0x332 =
  0 EV, ch6/ch7 0x3FF = buttons released). GPIO defaults now also release the
  active-low inputs 0xC/0x29 (p0 b10/b11), 0x1E (p2 b12), 0x27 (p4 b4): port values
  {0: 0xC01, 2: 0x1000, 4: 0x10, 8: 0x4}. Milestones unchanged (22).
- UI chain to the REC request: UI machine 75 (w=25) action 101/102 (state 1/2, ev 21)
  -> 0xF9D880 -> 0xFB91AC (machine 81 ev from [0x1223540]: 0 -> ev0, 1..4 -> ev1) ->
  machine 81 state 0 ev 1 -> action 4 0xFC4AB0 -> 0xFA9BF4 -> 0xF9CAC8(3) -> 0xFBDA58
  (machine 24 ev from [0x12244C8]: <=4 -> ev1) -> machine 24 state 0 ev 1 -> 0xFE4D58
  -> mode code 4. Machines 75/81/24 never kicked; active: 4 (st6 ev5), 23 (st0 ev17),
  79 (st2 ev2), 80 (st1 ev1).
- UI chain further up: machine 75 dispatcher 0xFB9B30 (event from [0x1220AA8]) <-
  0xFAED68 <- actions of UI machine 74 (w=21; idx 26/33/34 in states 2/3, ev 11/18) <-
  machine 74 dispatcher 0xFC0B1C <- actions of UI machine 70 <- machine 70 dispatcher
  0xFBA5FC <- 0xFD9E9C/0xFDA008/0xFDA098/0xFDADA0/0xFDAE1C/0xFDB984 which are listed in
  a pointer table near machine 4's entry table (indices 14..41) BUT machine 4 has only
  w=7 states, so that attribution is probably wrong (table belongs to something else).
  Tools: scripts/xp1uiwho.py (literal -> UI machine table), scripts/xp1uiup.py K (walk
  up). Root UI machine 4 (w=7) is in state 6 after event 5; its state-6 row: ev5 -> act
  14 (0xFCDB8..), ev6 -> act 2 (0xFCF90..); events >= 8 are garbage (8 events).
  NEXT: identify the table holding 0xFD9E9C.. properly (xref its base), find which
  machine/engine and state uses it, and what event it waits for.

## Session 10 notes
- UI engine logging (hook 0xFB8A00, r0 = machine): only 8 dispatches in 600M insns:
  4:0/4 79:0/1 23:0/5 4:6/5 79:1/2 23:1/9 23:1/17 80:0/1 (machine:state/event).
  The UI task (message buffer 0x121CB50, id u16) received only 0x13E9 and 0x139A.
- Root UI machine 4 events (dispatcher 0xFC02BC): msg 0x200 -> 0/1, 0x13E8 -> 2,
  0x13E7 -> 3, 0x13E9 -> 4, anything else -> 5. Machine 4 state 6: ev0..4 deferred
  (0xFC3B20 -> 0xFB17F0), ev5 -> action 0xFFCDB8: kicks start-up UI machine 79 with
  event 2 via 0xF9E27C(2) -> 0xFB97FC; if it returns 1, machine 4 -> state 0 (then the
  REC path via machines 70/74/75/81/24, entries E4[14,18,20,25,32,41]). If msg == 0x13C9
  it also calls 0xF9E2F4(0x17,1).
- UI machine 79 (w=4) advances one state per kick: st1 ev2 -> 0xFC4D78 (needs
  0xFAB204(0xA,0,0,..) == 1 -> state 2), st2 ev2 -> 0xFC4BA0 (needs 0xFAB0D0(..) == 1 and
  [0x121CB50+0x4F98] == 1 -> state 3), st3 ev2 -> 0xFC4B54. Live: machine 79 state 2.
  So the UI is starved: it needs more messages (each "other" message = machine 4 ev5 =
  one more poll of machine 79) and the checks 0xFAB0D0 / [0x1226AE8] must pass.
- 0x13C9 to the UI is sent by 0x9721FC (if [0xA7C78C+0x40] == 1; callback, no direct
  callers). NEXT: find the UI task's mailbox and its normal message sources (periodic UI
  timer? display/LCD ready? lens? sensor?), see what 0xFAB204(0xA..) / 0xFAB0D0 check.
- UI post function 0xFB19DC(id, a, b): 139 distinct ids (0x1303..0x13AE..). During a
  600M boot only 0x139A is posted through it (by callback 0xFB24CC, registered at
  0xFA14F8, when its arg == 0); 0x13E9 arrives by another path. 0x13E7/0x13E8/0x13E9
  are looked up next to key codes 0x212/0x214/0x215 in 0xF98A54 (an id -> name table).
- Machine 79 state-2 check 0xFAB0D0(buf, out) copies 8 bytes to a global and runs another
  UI machine through 0xFB9728; i.e. checks are nested UI machines.
  NEXT (suggested method): hook 0xFB8A00 entry and its return (0xFB8AC8 area, r6 = result)
  to log (machine, state, event, result) for nested calls, then follow the first nested
  machine that returns 0 down to the hardware/status it reads.
- Nested UI log (probe: hook 0xFB8A00 entry + 0xFB8AC8 return, r6 = result):
  4:0/4>0 -> 79:0/1>0 -> 23:0/5>0 ; 4:6/5>0 -> 79:1/2>0 -> 23:1/9>0, 23:1/17>1,
  80:0/1>0. UI machine 80 state 0 ev 1 -> 0xFC4B04: 0xF91C5C(); 0xF9A7B0() = mode
  request code 0x28 (param from table 0xFB86F0 by [0x121CB50+0x77CC]) with completion
  callback 0xFB218C, then waits (state 1). The callback never comes.
- Mode manager side: master machine 0 state 1 ev 0x2A -> 0x10EFAF4 -> 0x10E26E4(0x28, p)
  -> mode machine 11 (w=31, "mode transition") state 0 ev 20 -> 0x10EB950 which combines
  0x10DFCCC (mode machine 1) and 0x10E1E1C (mode machine 12) results: both pending -> 2.
  Live: machine 1 ev 19, machine 12 state 22 ev 32. NEXT: see what machines 1 and 12
  are waiting for (their current state rows and what completes them); likely sensor /
  imaging pipeline or lens start (live view).

## Session 11 notes
- Firmware error log hook (0x96EC68(class, code)): only (2, 0x52) twice, from the file
  system 0x963E58 (callers 0x95703C / 0x9563A8 via tables 0x96560C / 0x96566C), at
  milestones 20 and 22; it sets bit 3 of byte [[0xA7AFF4]+0x16BD8]. Likely drive C:
  (internal NAND FTL area) unreadable/unformatted because NandCtl returns no data.
- Resource blocks are read through the API and are fine: 0xAA and 0xC4 start with
  "FDL Font"; 0x57..0x74 and 0x82 are data tables.
- Mode side: transition machine 11 (0x10EB950) combines machine 1 (state 0 ev 19 ->
  0x10E2F8C returns 3 = done-ish) and machine 12 (dispatcher 0x10E1E1C: code 0xA3->ev0,
  0xA4->1, 0xA1->2, 0xA2->3, 4->4, 5->5, 2->6, 3->7, 8->8, 9->9, ...). Machine 12 is in
  state 22 where all events except 2..5 hit 0x10E391C (error 0x11238AC) and 2..5 hit a
  no-op; live event 32. Machine 12 state 22 looks like an error/idle state reached
  earlier; find how it got there (log its transitions from boot) and whether the C:
  error caused it.
- Two options next: (a) trace machine 12's path to state 22 (hook 0x10DE4E4 with r0=12);
  (b) build a NAND page model (reads from the NAND image by page address, writes/erases
  into an overlay) so the FS can mount or format C:. Start with (a).
- Mode dispatch log (hook 0x10DE4E4): 0:0/0(c0) 0:1/42(c28) 11:0/20(c28) 1:0/19(c28)
  12:0/32(c28). Machine 12 (0, ev 32) -> 0x10E9F04: 0x111017C(); 0x110D7A4();
  0x110DC9C() = async start via 0x1194014(cb 0x110DB08, param) = message 0x3717 to the
  'imgdc' module (mailbox id at [0x13E7D60], send helper 0x1193D3C), returns 2 and goes
  to state 22. Completion: cb 0x110DB08 posts mode code 0x60 -> machine 12 event 45
  (0x10E9524). So the start-up mode op waits for imgdc (imaging pipeline / live view).
- Line 42 is the EYE SENSOR (module 'eyesensor' 0x887614; armed by 0x887888 from the
  display start path). Constant input, not a blocker.
- NEXT: find the imgdc task (receives on mailbox [0x13E7D60]), log what it receives and
  how it handles 0x3717 (dispatcher may index by id - 0x3700), and what hardware event
  it waits for (imaging units 0xFFF23000/0xFFF27000/0xFFF24000/0xFFF28000..., sensor
  interrupts, DMA). Model it legitimately; then 0x60 -> machine 12 -> UI callback
  0xFB218C -> REC request -> 0x02000000.
- imgdc task: entry 0x1192D60; inits sub-modules, loop: receive on mailbox [0x13E7D60]
  into buffer (r4+4), dispatch 0x1193118(table, state, id). Received only 0x3717 and
  0x3714 (at milestone 20). Handling 0x3717 talks over serial via 0x7FF2B4 / 0x7FF46C /
  0x7FF4D8 / 0x7FF57C (module at 0x7FFxxx, words through 0x7A1D28, status 0x7A17A8,
  reads 0x7A1880, lock 0x7A2550/0x7A23E4), then 0x10C95F0 -> 0x10D3758 -> 0x11AC5D4 ->
  0x978AB8 -> 0x7A3010 -> 0x811E50 -> 0x7A6280 (hardware timer set-up) -> registers
  logical irq 4 = line 29 = timer channel 9 (handler 0x811D68 posts msg 0x1600 to
  mailbox 6). Channel 9 programmed: +0 0x8000, +8 0x5DC0, +0xC 0x5DBF, enabled at frame
  5 (0xFFFA9000 <- 0x2000200 at 0x7A6080) and disabled at frame 6 (0x2000000 at
  0x7A6178 <- 0x7A6144), so it behaves as a one-shot. My Timers model reloads
  periodically; check that the one-shot fired once and that msg 0x1600 reached its task.
- NEXT: identify the serial device the 0x7FFxxx module talks to during 0x3717 (sensor
  timing generator / AFE?) and whether its replies (all 0 now) are acceptable; follow
  0x3714 and what imgdc waits for next; check mailbox 6 consumer of 0x1600.

## Session 12 notes
- Serial channel 0 now has a register-file device (Machine.sensor_if = PowerIC({})); it
  carries the 'CCDIF' sensor-interface chip traffic (module 0x7FFxxx; reg writes 0x0C,
  0x10, 0x12, 0x16, 0x18, 0x1A, 0x1C; reads 0x10, 0x12, 0x16, 0x1E, 0x20) and lensdc
  words. No milestone change.
- imgdc on 0x3714 (0x11A7A44 -> 0x9776D0) registers logical irq 0x26 = line 35, handler
  0x976720 (sensor sync block 0xFFF10000: +0x4F8 status/enable, +0x4F4 written by
  handler, start +0x58 = 1, timing +0x64..+0x78). Modelled as SensorSync (one event per
  frame period while +0x58 bit 0 is set). Works: 79 events, 79 handler runs in 600M.
  imgdc still receives nothing after 0x3714. The handler only runs its callback list
  ([pc+0x38] in 0x976720) when byte [0xA7CEE0+0xD0] != 0. NEXT: check that byte and
  the callback list at runtime, find who sets it (sensor power-up / AFE ready / CCDIF
  data path?), and what message imgdc expects next.
- BREAKTHROUGH (6G insns, 224 s): the imgdc start-up runs a per-sync ramp ([0x13EF4F8]
  +0x10 start 0x384 -> +0x12 target 0x210, step 1, twice) that needs ~744 sync events;
  after it, imgdc gets 0x3718/0x3716, mode machine 12 gets ev 45 (done), mode master
  goes 0:1/46 .. 0:1/1 -> 0:0/0, and the UI advances (79 -> state 3, machines 41, 67, 68
  kicked, root machine 4 leaves state 6). Milestones 23 (another 11090600). No
  0x02000000 yet within 6G.
- SensorSync now runs at 8x the display frame rate (assumption, timing only); the same
  progress is reached by 3G insns (~106 s). Then it stops: last UI dispatch 68:0/1, root
  UI machine 4 in state 4 (after 4:4/5). NEXT: decode UI machines 68 and 4 (state 4) and
  find what they wait for.
- Current blocker = LENS. UI machine 68 (state 0 ev 1 -> 0xFDC484: 0xF91C20();
  0xF9A7EC()) asks lensdc for an operation: 0x10DAB68(cb 0xFB21B0, a, b) ->
  0x99F960 (stores cb at [0xA8603C]; if 0x9AE2FC() (-> 0x9ACD08) then 0x9AE30C(0x99DDFC,
  a, b) else 0x9AE390(0x99DDFC, a, 1) -> message to mailbox 0x45 = lensdc task). The
  completion callback never comes. Root UI machine 4 is in state 4 (ev5 -> 0xFFCEB8 ->
  0xF9E29C(4) -> 0xFBA98C sub-machine, needs result 1).
  NEXT: decide between modelling a lens on serial channel 0 (lensdc protocol: words
  0xE0xx..0xECxx writes, reads; probably also a lens MCU channel) or a clean "no lens
  attached" state (find the lens-detect input: one of the GPIO/ADC signals, check
  0x9ACD08 and the lens attach logic). "No lens" is the faster path to a UI.

## Session 13 notes
- The "lens" task (mailbox 0x45, messages 0x5500..0x5502, state block 0xA864A4) is NOT
  the lens: it drives a body-side two-channel STEPPING MOTOR DRIVER and homes a finder
  mechanism at power-on (most likely the hybrid finder's optics; to confirm later).
  * Task loop 0x9AE248..0x9AE258 (receive mailbox 0x45), dispatch 0x9ACBB4 over the
    (id, fn) table 0x9AE2CC: 0x5500 -> 0x9ACC3C (runs the handler for the current state,
    table 0x9AE264: state n -> fn), 0x5501 -> 0x9AE18C (start), 0x5502 -> 0x9AE048.
  * Message 0x5500 carries a code at [L+0xC] (L = 0xA864A4): 0 = motor done (line 12,
    callback 0x9AD274 registered by 0x9AD1CC on event 0x1B), 1 = position sensor level
    (line 9, events 0x19 high / 0x1A low, callback 0x9AD24C), 2 = timeout (soft timer
    0x17 callback 0x9AD234). Poster: 0x9AD1EC(code).
  * Events -> lines: 0x977480(event, cb) registers logical irq [0x9AECF4+4*event]:
    0x19 -> 0x47 line 9 mode 1, 0x1A -> 0x48 line 9 mode 0, 0x1B -> 0x49 line 12 mode 2.
    Kernel attach 0x969F08 maps mode -> (type, polarity): 0 (level,2) 1 (level,1)
    2 (edge,2) 3 (edge,1) 4 (edge,3).
  * Position sensor = GPIO signal 0x3A = port 0 bit 1 (0x9ACF34 returns !bit).
  * Soft timers (0x979604 start, 0x979894 open, 0x979734 close; table 0xA7D43C stride
    12, parameter blocks 0xA7D04C stride 0x1C; units table 0x97996C) sit on hardware
    timer channels via logical ids (0x9AED84[n] -> 0x84C818[logical] = channel):
    soft 0x16/0x17 -> logical 0x19 -> channel 4. Delays are in microseconds (5000 = 5 ms).
  * Parameters come from adjustment bytes [0x40D3B580 + id] (getter 0x857BE0) through
    the field table 0x9AE4DC (16 bytes per entry).
  * Path at boot: 0x5501 -> state 1 + 5 ms timer; timeout (code 2) in state 1 -> if the
    sensor bit is 0 and [L+0x28] == 1: register line 12, state 4, command a move
    (0x9ACD48 -> register 0x18); code 0 in state 4 -> state 5 + 10 ms timer; timeout ->
    state 0, 0x9ADA28 (completion, callback 0x99DDFC -> UI 0xFB21B0).
- Motor driver interface: soft serial channel 3 = (controller 2, slot 3) in 0x9783F0,
  which is hardware serial channel 0 with chip select GPIO port 2 bit 6 (low = selected;
  0x978098 asserts, the write 0x00400040 to 0xFFF89080 releases). Words are 16 bits
  (address/data split per register, tables 0x9AB85C and 0x9AB724). Sender 0x9AA130 ->
  0x977E6C. So channel 0 carries two chips: the motor driver and the sensor interface.
- Emulator changes:
  * Gpio tracks the output latch at +0x00 (masked writes, mask in bits 31..16).
  * MotorDriver (register decode, channel B move on register 0x18 -> falling edge on
    line 12 after steps*2 rounds) and CsRouter (port 2 bit 6) on serial channel 0.
- Result (3G insns, 232 s): the mechanism homes (st 0->1->4->5->0, DONE at milestone
  23), the UI continues: 68:1/2, 41, 67:3/2, root 4:0/3 -> state 5, machine 15:0/1.
  Words on channel 0: 65 to the motor driver, 2 to the sensor interface.
- BIG FINDING: the camera was SHUTTING ITSELF DOWN because the power key read OFF.
  * Key table at 0x776D2C (12 bytes: key id, signal id, name ptr; names "KEY_xxx" at
    0x7747FC..): signal 6 = KEY_POWER (GPIO p2.10, active high, debounce 10), 1 = OK,
    0x1D = DISPBACK, 7/8 = S1/S2, 2/3/4/5 = UP/DOWN/LEFT/RIGHT, 0xC = FMODE,
    0x2E = DRIVE, 0x2F = QUICK, 0x1C = INFO, 0x19 = ONEPUSH_AF, 0x1A = AE_LOCK,
    0x1B = EVF_LCD, 0x1E = PLAY, 0x1F = ISO, 0xB = CARD_DET, 0xA = USB, 0x16/0x18/0x17 =
    FOCUS AF/MF/CAF, 0x24 = AE, 0x25 = VIEW, 0x26 = RAW, 0x27 = EVF_OVF, 0x29/0x2A/0x2B =
    command dial push/left/right, 0x31C..0x32B shutter dial, 0x32C..0x338 EV dial.
  * Signal states become "flags" in the system controller's bitmap [0x9CC040 + 0x3204]
    (test 0x77C33C(n), set 0x77C3B0, clear 0x77C3EC) via posts 0x970540 (queue 0xA7C33C,
    processed by 0x78304C).
  * System controller ("SYS", engine 0xE0ED88, decoder scripts/xp1sysstm.py) talks to
    the app with request codes 0x1000 + 0x40*n named at 0xEE42E8: 0x1000 SYS_INIT,
    0x1040 SYS_DEINIT, 0x1080 SYS_POWER, 0x1140 SYS_BEEP, 0x1340 SYS_DUST_REDUCTION ...
    (+1 in replies, e.g. status 0x813 with 0x1341 = dust reduction done).
  * Start-up mode choice 0x783934/0x78362C via 0x782338(event) into [S+0x347C]
    (S = 0x9CC040): KEY_POWER off + cause 2 -> mode 2 (= switch-off processing: sensor
    cleaning, then 0xEE6DC4 sees KEY_POWER off -> mode 0xB -> SYS_DEINIT, SYS_POWER 0x81
    -> app power-off 0x10ADC1C, spins). That is exactly what the emulator did.
  * KEY_POWER on (p2.10 = 1): event 1 -> mode 3; then 0x7821BC sees setting 1 == 0
    ([S+0x36C8] = 1) -> event 3 -> mode 5 (start-up word 3, module 0x2F): most likely
    the first-start setup screen (language / date), because the settings are empty.
    That run stops at 16 milestones (to investigate next).
- Default GPIO now has KEY_POWER on (port 2 = 0x1400). With it, start-up mode 5
  (start-up word 3) is chosen because setting 1 reads 0 (0x7821BC, [S+0x36C8] = 1):
  probably the first-start setup (language/date) since no settings are stored.
- Display start for that mode (start-up module 6 = 0x87, 0x9739F8 -> 0x9729C8 ->
  0x891E40(params, cb 0x971FC8 = start-up message 0x4201 -> SM2 event 3)) reconfigures
  the output and needs frame interrupts: channel 1 frame (line 43, 0x88B7DC ->
  0x88B398(1), slot callbacks; 0x88BE60(ch, slot, cb) registers) then the request list
  0xA43590 (0x887888 queues {cb, count}; 0x88890C picks line 40 for output type 3,
  else line 42; handlers 0x887DA4 / 0x887B60 re-arm for the opposite edge each time
  and read the level at 0xFFF28028 bit 1). CORRECTION: line 42 is a frame-timing edge
  (counted both ways), not the eye sensor; the 'eyesensor' task (0x8875A0 creates
  task 0x1E, entry 0x88730C) only sits next to this code.
  Model: Display.tick raises lines 40, 42, 43 every frame whenever they are enabled,
  from power-up (no longer waiting for the first command list). Module 6 now ends.
- Result with KEY_POWER on (3G insns, ~130 s): NO power-off any more. The mechanism
  homes (state 1 -> 3 -> 0, one move of 80 steps), the app runs its start sequence
  (app machine 10: 0/1 -> 2/8 -> 3/6 -> 4/8 -> 4/7), the system controller sends
  screen requests to task 0x19 (0x10F0, 0xD402, 0x10CA) and the UI keeps running.
  Periodic traffic continues (no hang).
- The UI DRAWS through the display controller's command lists, which is really a 2D
  graphics engine. Lists (base 0x42416000, slots of 0x1000) seen at 3G:
  * 0x220000F1 <surface 0x419FB100> <stride 0xA00> <0x01DF027F = h-1/w-1> ... = target
    surface (OSD layer, 640x480, 4 bytes per pixel).
  * 0x14C00007 0x80000000 0x01E00280 ... = fill 640x480 (colour word first).
  * 0x4010001F 0x80000000 0x01E00280 ... and 0x4070001F ... = other fills/clears.
  * 0x222000F1 <src surface 0x41FFB000 / 0x4200D880 / 0x41FFF500> <stride 0x170 /
    0x4F8> <0x002F005B> ... followed by float matrices (0x3F800000 = 1.0, 0xBF800000 =
    -1.0, 0x43840000 = 264.0, ...) = textured blits with an affine transform (glyphs and
    icons).
  The emulator only marks lists done, so the OSD buffers stay empty. A YUV422 white
  frame is at 0x2420000 (fefe8080...).
  NEXT: implement the 2D engine (decode the list format from the driver that builds
  the lists, 0x8F7C08 and its callers; start with target-surface, fill and blit),
  render into DRAM, then dump 0x419FB100 / 0x41CFB100 and look at the first screen
  (expected: first-start setup, language). Then settings: find where settings 1/2 are
  stored (0x793048 getter) to boot straight into shooting mode.
- 2D engine command format (first look, builder 0x8FF4B0.. and 0x8FE940..):
  * slot word 0 = 0xFFFFFFFF marker (hardware clears it when done).
  * 0x22xxxxxx headers: bits 31..20 = register group (0x220 target surface, 0x224,
    0x226 second surface), low 16 bits = MASK; data words = popcount(mask)
    (0x...F1 -> 5 words: address, stride, (h-1)<<16|(w-1), format (0x600 = 32-bit),
    origin y<<16|x; 0x...71 -> 4 words).
  * other headers: low 16 bits = COUNT-1 (0x14C00007 -> 8 words; 0x02800003 -> 4 words:
    [ctx+0xC1C], [ctx+0xC28], size, mode; 0x04880001 = 2 words? (kick/flush)).
  * float words in blits = 2D affine matrices (OpenVG-like image drawing).
  Builders live in 0x8FD000..0x916000 (graphics library); list push 0x8F7C08.

## Session 14 notes
- MILESTONE: the emulator renders the camera's first screen. scripts/xp1vg.py models
  the display controller's 2D vector graphics engine (OpenVG library vendor "NECST",
  renderer "IWAYAG"); Display.run_lists feeds it every pushed list (plus the slot-0
  context list when it changes). At 3G insns the OSD layer 0x419FB100 shows the
  first-start "START MENU": language list (日本語 highlighted, ENGLISH), "言語/LANG.",
  "OK 設定 / BACK あとで". Image: out/xpro1_start_menu.png.
- Command format (full details in the xp1vg.py docstring): list length in the
  descriptor is in 16-byte units; packets: burst write (top nibble 0/1), masked write
  (2), context-save copy (4, ignored); path engine on register 0x410 (1 move, 2 line,
  6 cubic, 0 close, 0xF fill, 0xE rectangle); render target = masked group 0x200,
  image paint source = group 0x220 (rows bottom-up), 0xEC4 group = memory fill; paint
  modes in 0x600 low byte: 0x68 colour, 0x6C linear gradient, 0x5A image, 0x28 clear.
  Text labels are drawn by the CPU into 32-bit RGBA images (alpha in byte 3) that the
  engine then composites.
- New tools: scripts/xp1serve.py (boot once, run snippets in forked children =
  snapshots; NAME.commit.py advances the shared state), scripts/xp1ask.py (client),
  scripts/xp1input.py (press(name), shot(path); ADC ladder and GPIO key map).
- Keys: the 10 ms key scan (0x85A840, timer callback registered by 0x85A998) debounces
  each signal (0x859770) and queues events (0x858EA0 -> queue 0x9DE38C, count
  0x9DE34C; release = id | 0x80); 0x859D8C dispatches them (key DOWN = status post 3).
  Timing: 1 s of camera time is about 26M emulated instructions (10 ms scan every
  ~264K), so a normal press is ~4M instructions, not 100M (long holds = key repeat).
- First key press hung the camera: the key-click sound is a DMA job (channel 1,
  PCM 0x8F60A4 + 0x8A954C, destination FIFO 0xFFFA0010, started by 0x8A8C24) and the
  caller busy-polls DMA status +0x24 bit 2 at high priority; the model never set it,
  so the timer task starved (timer ISR 0x811D68 then failed to post 0x1600 to mailbox 6
  and called the error hook 0x84E170 = status 0x91B over and over). Dma now accepts
  peripheral destinations and sets +0x24 bit 2 when a job completes (reset clears it).
- Button ladders idle at their release levels, not 0x3FF: the release filter 0x858808
  keeps a key pressed unless ch6 (UP/DOWN/LEFT/RIGHT, flag 0x10) reads <= 0x64 and
  ch7 (VIEW/QUICK/DISPBACK/OK/AE-L, flag 0x40) reads 0x338..0x354. Defaults now
  ch6 = 0x020, ch7 = 0x346 (with 0x3FF, UP stayed held and auto-repeated).
- Display lists now run on the next round after the push, with completion reported
  at once (was: at the next frame, ~6 fps), so screens draw ~10x faster.
- Start menu navigation works: UP moves the cursor to ENGLISH (guide switches to
  "OK SET / BACK NO"), drawn into the second buffer 0x41CFB100 (double buffering).
- UI flow verified in emulation: START MENU -> UP selects ENGLISH -> OK -> "DATE/TIME
  NOT SET" screen (date format list DD.MM.YY / YY.MM.DD / MM/DD/YY, 2012. 1. 1 12:00
  AM) -> BACK skips it -> the camera starts the shooting mode (app machine 10, UI
  machines 4/5/22/23/82/50/3/1/2/13/43, mode requests MODE0 ev6, MODE11 ev20, MODE1
  ev19, MODE12 ev18, MODE13 ev9; milestones 0x01090000.., 0x0103, 0x0107, 0x0110700x,
  0x0106, 0x0108). Images: out/xpro1_start_menu.png, out/xpro1_date_screen.png.
- NEXT BLOCKER: after that the shooting-mode start stalls (no events for 400M insns,
  OSD empty). Mode machines: 0 in state 6 (ev 38), 2 state 3, 11 state 3, 12 state 2
  (ev 6). Only task not waiting on a mailbox: task 8 (entry 0x869B88) blocked in
  wai_sem 0x96B084 from 0x7A26B8 (serial driver) <- 0x85E5F4 <- 0x85E7A4 <- 0x85EAB0
  <- 0x85ECBC (PMIC access path). Find which semaphore and who holds it (serial
  channel lock? a transfer whose completion interrupt is not modelled?).
- Working procedure: start `python3 -I scripts/xp1serve.py 3000000000` in the
  background (READY after ~110 s), then drive it with scripts/xp1ask.py: plain
  snippets fork (state kept), --commit advances it. Key presses: press('UP', hold=4M,
  after=40M..150M). Remember the server must be restarted after editing xp1boot.py.

## Session 15 notes
- MILESTONE: the shooting screen renders. START MENU -> UP (ENGLISH) -> OK -> DATE/TIME
  NOT SET -> BACK now reaches live-view start and draws the shooting OSD: metering icon,
  AF area grid with the green AF box, image size L / quality F, DR100, focus mode list
  (MF / AF-C / AF-S), battery, and the exposure bar "M  BULB  F0  ISO 200" at the bottom.
  Images: out/xpro1_emulator_screens.png (start menu, date screen, shooting screen),
  out/xpro1_shooting_screen.png, out/xpro1_shooting_screen_warning.png.
- ORIENTATION FIX: OSD surfaces are stored bottom-up (OpenVG: memory row 0 = bottom
  line, y up) and the panel shows the last row at the top. xp1vg now samples images
  with row = v (the firmware's surface-to-image matrices flip the top-down text
  bitmaps) and save_surface flips for viewing. Evidence: vector glyphs (M, AF-S, the
  info icon) are upright only this way, two-line messages read in order, menu title
  bars end up on top with the button guide below, and UP moves the start-menu cursor
  up (to ENGLISH). All earlier screenshots were mirrored top to bottom (re-rendered).
- Serial routing: CsRouter now routes each channel by chip select using the driver's
  port table 0x812330 (40 bytes per port: [0] channel, [4] lock semaphore,
  [8] = gpio port << 16 | bit, active low):
    channel 0: port 2 motor driver (p2.6), port 5 chip on p15.1 (words 0x23, 0xAA, 0,
               1, 0, 0, 0xF, 0, 0x28, 1, 0 ...; unknown, replies 0)
    channel 2: ports 0/4 power IC (p4.0), port 7 CCDIF sensor interface (p8.3),
               port 1 chip on p10.0 (16-bit reg << 8 | value writes 0x03..0x6F incl.
               gamma-like ramps: most likely an LCD panel/timing controller, write-only),
               port 3 (p2.15, unused so far)
  Words with no chip select low go to the default device (power IC).
- SpiRegChip models the CCDIF chip (32-bit registers over 16-bit words: address word,
  bit 15 = write, then hi/lo pairs with auto-increment). Register 0: bit 24 -> ready
  bit 28, bit 12 -> ready bit 29 (assumed instant lock). Start-and-poll steps of init
  0x7FFE30 complete at once: write 0x470 -> 0x471 bit 0; write 0x46E bit 0 -> 0x46F
  bit 0. Per frame the camera writes registers 0x2006/0x2007 (exposure/gain?).
- SensorSync (0xFFF10000) additions:
  * serial engine to the image sensor: +0x80 mode, +0x84 format/count (e.g. 0xDB0002 =
    219 16-bit words from the buffer at +0x324 = 0x1415BC0), +0x300 group = its DMA,
    +0x7C bit 0 start/busy; transfers finish at once.
  * five timing channels at +0xA0 + 32n (driver ids 0x12..0x16): bits 0..1 mode,
    bit 16 busy; 0xF6C268 writes mode 2 then +0x134 bit 0 (apply) and 0x10D2FA0 waits
    for mode 3; apply moves 2 -> 3 at once.
  * frame interrupts: line 35 (frame sync, +0x4F8 bit 1), line 33 (handler 0x976868,
    acks +0x4F4 bit 0, callback 0xA7CEE0+0x118) with the frame sync, line 34 (handler
    0x976820, callback +0x11C) at half a frame. The imaging start 0x11ADABC busy-waits
    for the line-33 callback then the line-34 callback.
- New units (FrameUnit / FrameUnit2), both interrupt once per sensor frame:
  * 0xFFF20000 (line 38, handler 0x7F69E4 -> callback 0x10BCCC8): +0 bit 0 enable
    (reads 1: stop completes at once), +0x64/+0x68 status (write 1 clears), +0x6C
    interrupt enable. Fires at 6/8 of the frame.
  * 0xFFF22000 (line 39 = logical 0x2A, handler 0x7F8944 -> callback 0x10BAFD0):
    parameters +0x100..+0x600 rewritten every frame; channels at +0x800/+0x900 with
    +0x84 bit 0 run, +0x8C/+0x90 busy (read 0), +0xF4 bit 0 status (write 1 clears),
    +0xF8 bit 28 interrupt enable. Fires at 7/8 of the frame.
  * 0xFFF11000 (imaging input, driver 0x7F5F6C..0x7F63D0): +0 bit 0 reads 1 (stop
    acknowledged at once; read-modify-write users must not see 0).
- Logical interrupt table 0x9AEB74 (+4*id): value = gpio port << 16 | bit for GPIO
  edge interrupts (ids 0xB, 0xC, 0xE = port 4 bits 8, 9, 12 enabled by the imaging
  start; edge config at 0xFFF8900C + 0x40*port).
- Text resources are not in RAM as ASCII or UTF-16 (loaded from NAND resource blocks).
- WARNINGS EXPLAINED (session 15, later part). Message texts: the GUI message table
  [0x1487A58] (8 bytes per id: u16 info, u32 object; object+0 = UTF-16 string) gives the
  text for ids 1..0x69E in the current language; full English dump: lab:messages_en.txt
  (regenerate with lab:e91.py pattern). Two separate messages appear after BACK:
  1. 0x64B "NO MEMORY CARD" (element 0x146372C, shown when [GUI 0x12AEF50+0x690] == 1,
     raised by 0x1420218 when app state [0x9D526C+0x44] == 3). App state comes from the
     media info (0x10AD164: media state 7 -> 3). With no SD card the media manager falls
     back to drive 1 (type 5, internal NAND FAT 'B:'; drive table 0xA64F48; config table
     0x964DD4: drive 0 'C' code 8 -> kind 7 -> type 6 SD, drive 1 'B' code 7 -> kind 6 ->
     type 5) and type 5 always reports media state 7. This is CORRECT behaviour with no
     card (the real camera says NO MEMORY CARD too).
  2. 0x65A "TURN OFF THE CAMERA" (+ "AND TURN ON AGAIN"): caution item 0x12 (bitmaps
     0x9CF4D0/0x9CF4F0, highest active item -> [0x9CC040+0x348C] -> GUI [0x128B054+0x3E0]
     -> dialog 0x1456324 maps code -> message). Raised by SYS machine 74 state 4 event 67
     action 0xE9412C, a REC-start guard: if busy [0x9CC040+0x3488] -> ignore; if the
     in-progress flag [0x9CC040+0x4FC8] is already set -> caution 0x12; else set it and
     start system operation 1 (0xF0DF70(1): mode [0x347C] = 3, busy = 1). Operations
     complete in the periodic SYS0 s2/e40 action (0xEB81D4 -> 0xF0DB14 -> 0x783330: mode 0,
     busy 0); the in-progress flag is only cleared by the reset paths 0xF09DB4/0x783E94.
     Observed cycle: machine 74 goes 0 -> 4 on event 109 (action 0xE915F4, when the
     situation code 0xE270B8() == 3 and status [0x9CC040+0x36C8] is not 4/5) and back to
     0 on event 109 in state 4 (0xE91108, situation 0x23). Event 67 (from SYS0 s2/e11,
     action 0xEB8340) in state 4 starts REC the first time and raises the caution the
     second time. So the camera re-requests REC because the situation code keeps
     alternating; the shooting start does not "stick". Situation code = result of SYS
     machine 100 dispatched by 0xE270B8 from [0x9CC040] and [0x9CC040+0x3044].
- Internal drive stand-in (InternalDrive: FTL scan 0x93C9E0 -> ok, sector read 0x93D47C /
  write 0x93D60C served from an empty FAT16 image, 0x9200 x 2048-byte sectors) exists
  but is OFF by default (Machine(internal_drive=True) / xp1serve --idrive). It is not
  needed: drive 1 is a fallback that reports "no card" either way.
- Card present experiment (GPIO p8.2 = 0): boot takes the card path (register pages
  0xFFF44000 and 0xFFF46000 busy) and does not reach the start menu: an SD host model is
  needed before a card can be emulated.
- NEXT: find why the REC start does not stick (what makes the situation code alternate
  3 <-> 0x23; check [0x36C8] writers 0xE7A6xx/0xE87xxx, SYS100 states, and which hardware
  completion is missing). Then MENU screens, then the feature work.

## Session 16 notes
- MILESTONE: REC start now sticks and the MENU works. MENU/OK in shooting mode opens the
  SHOOTING MENU (tabs camera 1..5 and wrench 1..3; ISO 200, IMAGE SIZE L 3:2, IMAGE
  QUALITY F, DYNAMIC RANGE DR100, FILM SIMULATION STD, FILM SIMULATION BKT, SELF-TIMER
  OFF) and the cursor moves. The only warning left on the shooting screen is the legit
  NO MEMORY CARD. Images: out/xpro1_shooting_menu.png, out/xpro1_shooting_screen_clean.png.
- SYS name table at 0x77ACB4 (153 names, index = SYS machine): 0 UI, 25 A_REC_DEINIT,
  26 A_REC_INIT, 31 A_REC_SINGLE, 32 A_REC_ZOOM, 36 A_SYS_BODYTUBE, 74 C_REC, 76 C_SETUP,
  100 S_REC, 101 S_SETUP. (A_ = action machines, C_ = controllers, S_ = situation
  dispatchers.) Request codes 0x1000 + 0x40n are named at 0xEE42E8 (0x1180 SYS_BODYTUBE,
  0x13C0 SETUP_DEINIT, 0x1580 REC_INIT ...); 0x813 carries the reply code + sequence.
- System operations 0xF0DF70(n) set the target mode [S+0x347C] (op 1 -> 3 = REC, op 2 ->
  4, ...) and busy; completion (0x7832F4: 3478 <- 3474 <- 3470 <- 347C, busy 0) happens
  when the UI ev40 action sees C_REC return 0x32. While busy, requests (0xF0D558) are
  deferred by posting 0xA03; each 0xA03 makes C_REC ev107 set sub-code 0xC and S_REC
  offers it to the A_REC handlers (0xE5FF20); if none takes it, A_REC_DEINIT ev0 runs
  (that was the REC deinit/init cycle).
- ROOT CAUSE 1, lens detect pins (lens task 0x883A0C, also the loader 0x14640): attached
  = p0.0 1, p0.9 1, p1.2 1, p7.5 1, p7.1 0, p7.3 1; no lens = p0.0 1, p1.2 1, p7.5 0,
  p7.1 1, p7.3 1. Our all-zero ports 1/7 were neither -> lens state 5 -> event 0x92D ->
  UI s2 ev6 starts op 1, which waits for a SYS_BODYTUBE reply that A_REC_INIT never asks
  for without a lens (0xEB4C88 needs 0xEEB248() == 1). Fix: Machine(lens="none") sets
  p1 = 0x4, p7 = 0xA (lens state 0xA, event 0x422, clean "no lens"). "mixed" = old pins.
- ROOT CAUSE 2, mechanism sensors: signals 0x18 = p0.7, 0x19 = p0.8, 0x1A = p2.13 (table
  0x9AEB74, reader 0x976620). Checks 0x119D820 / 0x1191C9C accept only (1, 1, 0), else
  the module reports 0x933 (data 0) through callback [0x13EA19C+0x1AFC] (0xF9AED4); SYS
  sets the REC error flag [S+0x4FC4] (0xE2A6CC); 0xF0A034 then posts 0x933/0x110 ->
  UI s2 ev11 -> C_REC ev67 (0xE9412C): first time restart REC (sets [S+0x4FC8]),
  second time caution 0x12. Fix: p0 default 0xD81 (bits 7 and 8 set). Most likely the
  focal-plane shutter position switches (shutter open for live view). A shot will need
  a shutter model that drives them.
- Eye sensor = I2C 0x44 (task 'eyesensor' 0x88730C, register table 0x887368): with the
  generic register chip it always mismatches and never reports; harmless for now.
- FILM SIMULATION submenu now draws (PROVIA/STANDARD title, icon list STD, V, S, NH, NS,
  B, BY, ... with scroll arrow). Image: out/xpro1_film_sim_menu.png. Chain that blocked it:
  GUI mode 0x2340 -> saclac (task 35, 3A control; engine 0x10DE4E4, decoder
  scripts/xp1saclac.py) msg 0x331C with GUI callback 0xFB22A8 -> m12 s17 waits for flag
  bits [0x13C6A54+0x1C] == 3 -> m13 -> m8 waits for pending mask [0x13C6A94+2] bit 0 ->
  m24 (calc controller) waits for calc A done (code 0x83). Calc A = msg 0x3501 to task
  'calc1' (mailbox 37, runs on CORE 1, handler 0x114EF68 = AE running average). It
  divided by zero: divisor = weight (request field +0x3A = adjustment param 0x932F via
  0x117EA38) + history count ([0x11EA980+0xF1D], 0 at first). 0x9C2BAC (idiv) -> 0x43BA8
  svc 0x1010 + endless loop, core 1 dead, AE never ran.
- Adjustment data: NAND block 0x57 -> 0x40D3B580 (getter 0x857BE0(id) = byte). The update
  file carries a DEFAULT block (blocks 0x56 and 0x5A are erased; 0x57 adjust, 0x58/0x59
  settings). Values a factory would write can be zero there. Emulator: ADJUST_OVERRIDES
  {0x932F: 1} applied when block 0x57 is read (Machine.adjust_overrides), and a trap hook
  on 0x43BA8 records division by zero in Machine.traps and prints the caller. Emulation
  only: the flash file never touches block 0x57 (camera-specific data stays as is).
- Task table (create calls to 0x96C8DC): 1 ui, 2 syscont, 3 reccont, 4 playcont, 5 beep,
  9 timer, 10 flash, 25 uilib, 26 lcdevf, 29 keytimer, 30 eyesensor, 31 levelsens,
  32 graphic, 35 saclac, 36 calc, 37 calc1, 39 imgdc, 40 movdc, 41 lensdc, 45 finz,
  62 vglib, 69 fshut, 71 lenscom, 72 lswatch, 73 lensdata (mailbox = id).
- Film simulation messages: 0x288..0x29B (submenu list: icon glyph + name, PROVIA /
  Velvia / ASTIA use logo glyphs 0xF06A..0xF071), 0x320..0x340 and 0x4AC..0x4C0 (other
  lists). NEXT: decode the menu tables and the film simulation setting (value list, how it
  reaches the image pipeline) to add new simulations.
- xp1serve has --lens {none,mixed} (default none). Both servers restarted with the fixes.

- SD CARD WORKS: scripts/xp1sd.py = SDHCI host at 0xFFF44000 (line 55, logical 0x3E,
  handler 0x934E60; SDMA with auto CMD12) + SDHC card (CID/CSD/SCR synthesised, sparse
  base image read only, writes kept in an in-memory overlay so forked probes never touch
  the file). Machine(sd_image=...) / xp1serve --sd PATH (card detect p8.2 low).
  Card image: sd/card4g.img (4 GiB sparse, MBR + FAT32 at LBA 8192, made with pyfatfs).
  The camera runs the full init (CMD0, 8, ACMD41, 2, 3, 9, 7, ACMD42, ACMD6 4-bit, ACMD13,
  ACMD51, CMD6 high speed) and reads the FAT; shooting screen shows 000659 frames left
  and no NO MEMORY CARD. Image: out/xpro1_shooting_with_card.png. Peripherals now pass
  the access size to devices with `sized = True`; Machine.read_phys/write_phys for DMA.
- Shutter dial default is now 1/125 s (ADC ch3 0x19C, id 0x322); B (bulb) was 0x3EF.
- Shutter keys: S1 = signal 7, S2 = signal 8 (type 4 = interrupt keys). Probes inject
  key events into the key queue (0x9DE38C, count 0x9DE34C; release = id | 0x80), which
  the 10 ms key task dispatches (S1 -> A_REC_S1, S2 -> A_REC_SINGLE).
- CAPTURE (in progress): S2 -> Reccf_SvRecSingle; resources ObjFrame, MemRaw,
  MemGeneral64, MemAdjFlashWork, UniCCDIF; process list _PROC_LIST_RECC_COPRO_DRAM_INIT;
  recbf (task 13) uses UniCpRECC; imgdc 0x3702/0x3700/0x374C/0x374D. Shutter release
  outputs p2.2, p4.8, p4.9, p4.2 + p2.1 pulse, a word to the p15.1 chip; then line 16
  (event 0x20, falling edge, handler 0x11A9F64) is armed and reccont polls CCDIF 0xC00
  bit 0 (0x800A90). After the edge: p4.12 and p1.7 pulses; timer block 0xFFF37000 (line
  48, handler 0x811104; channel 1 enable +0x88 = 2, control +0 = 0x1011000) is started
  by 0xF668D0 from the rec module. Model so far: StillShutter (line 16 raised 400 rounds
  after arming, CCDIF 0xC00 bit 0 set 2000 rounds later). Probes that also fire the
  0xFFF37000 timer and auto-set 0xC00 when polled reach reccont 0x1355 / GUI 835, then
  everything idles (no imgdc development, no comp/media). Face engine 0xFFF40000 (line
  54, callback [0x11FB2AC]) gets enabled but its callback is 0: do not raise it.
- FIRMWARE DEBUG LOG: kernel event log 0x96CF9C(id, text) (261 call sites; ids look like
  task/module ids: 1 SYS, 3 reccont, 10 flash, 13 recbf, 41 lensdc). Now always recorded
  in Machine.klog as (core, id, text, lr). Best tool for following the capture.
- NEXT: find the event that should follow the readout (what reccont/recbf/imgdc wait
  for: DMA of the RAW frame, coprocessor "RECC" completion, SSG still timing lines),
  model it, and iterate until comp/media write a file to the card. Then the feature work
  (film simulation entries via the menu tables at 0x142AC5C, etc.).

## Session 17 notes (still capture pipeline)
- NEW MODELS in xp1boot.py: ExposureTimer (0xFFF37000, line 48: +0x4C+1 us after
  +0x00 bit 12 is set, fires the channels enabled in +0x88; bit 31 request completes at
  once) and SpiRegChip ("ccdif") operations: 0xC01 bits 0..2 = transfer command, done
  OP_ROUNDS later (bits clear, 0xC00 bit 0 set); a clear of 0xC00 while no exposure is
  pending is answered SYNC_ROUNDS later; 0x2000 bit 4 rising = shot started (exposure
  pending until StillShutter reports the readout). Probe prototypes: lab:stimer.py,
  lab:ccmodel.py (now superseded by the built-in models).
- REC FRAMEWORK MAP (all three engines are the same table design as saclac/SYS):
  * reccont message machines: engine 0x1069658, 21 machines, scripts/xp1reccf.py
    (T=[0x103E6BC+4m], A=[0x103E668+4m], E=[0x103CB90+4m], w=u16[0x103CEA8+2m],
    event u16[0x125D248+2m], state u16[0x125D21C+2m]); `xp1reccf.py find ADDR`.
  * frame machines: engine 0x1074E98, 7 machines per frame context,
    scripts/xp1recstm.py (state u16[0x127A504+2*(7*ctx+m)], ctx u16[0x127AA52]).
    Machine 6 handles a still frame; decoder 0x106AC78 maps rec messages and process
    list notices (msg 0x9B00, id at [0x125D598+0x1C]) to its events: notice 0x91 -> 12,
    0x93 -> 13, 0x95 -> 14, 0x97 -> 15, 0x9D -> 16 ...; REPLY (id 0x13E) of job 0x2A ->
    39, 0x2B -> 40, 0x2C -> 41, 0x2D -> 42, 0x2E -> 43 ...; category 0x37 -> 4.
  * Job scheduler: 0x105B940(ctx, job) computes a 64-bit requirement mask per job and
    starts the job (0x105B778 -> 0x1086F10 sends msg 0x1B00 to a recbf worker, tasks
    11..15) when (available & mask) == mask; available = u64 [0x125D598 + 0x214*ctx +
    0x34E8]; waiting jobs at +0x3520 (10 x {job, mask, missing}). Job id = process list
    index in the table 0x108ECB4 (name strings): 0x2A RECC_COPRO_DRAM_INIT, 0x2B
    RAID0_COPRO_CRCT_DEF, 0x2C ..._CRCT_SHADE_DEF, 0x2D RECC_COPRO_CRCT_RAW, 0x2E
    RECC_COPRO_YC, 0x2F ..._PRE_PROC, 0x31 ..._TRANS_RAW, 0x33 RECC_POST_PROC, 0x35/0x36
    JPEG_COMP(_ALL), 0x37 MEDIA_SAVE_RAF, 0x38/0x39 MEDIA_SAVE_JPEG(_ORG).
  * Notice ids (table 0x1065D70: id, short name, Japanese description): 0x90/0x91
    CPDD defect data transfer, 0x92/0x93 CPSD black-fill data transfer, 0x95 CPDF main
    pixel defect correction done, 0x97 shaded pixels, 0x99 CPRD RAW correction done,
    0x9D CPYC YC conversion done, 0x9F CPPE preprocessing done, 0xA1 CPMY composite YC,
    0x8D/0x8F post-processing upper/lower, 0x13E EXEC_E (job done = REPLY), media
    write start/end 0x82..0x85 (JPEG), 0x7E..0x81 (RAF), resize/compress 0x49..0x7D.
    recbf sends start/end notices around each list item (0x107B670 from 0x108140C and
    0x10814C8); the end notice only goes out when the step returns 1.
- CAPTURE NOW REACHES (emulated): S2 -> A_REC_SINGLE -> reccont job 0x2A (DRAM_INIT:
  item 1 defect data transfer with notices 0x90/0x91, item 2 black-fill data in 20
  bands, 0x92/0x93, REPLY) -> frame ev12 tries job 0x2B (needs available bit 1) and
  0x2C; ev13 tries jobs 0x2D/0x2E (need bits 8 and 9).
  * bit 1: set by 0x105C09C, called from reccont machine 20 action 0x1032B50 on event
    5 = rec message 0x1380. 0x1380 is sent by the saclac notifier 0x10578E0 for code 10,
    which saclac machine 22 issues (actions 0x10E6A9C/0x10E6B08/0x10E70C4/0x10E7078).
    m22 event map 0x10DEB40: code 0xFB -> 0, 0x0B -> 1, 0x27 -> 2, 0x5D -> 3, 0x5C -> 4,
    0x5A -> 5, 0x5B -> 6, 0x5F -> 7, 0x59 -> 8, 0x39 -> 9, 0x34 -> 10, 0x79 -> 11, other
    -> 12. In the run m22 only gets ev0 (code 0xFB) at S2; saclac then receives no more
    messages. NEXT: find who should send saclac its next codes after the readout
    (likely imgdc/statistics or a core-1 calc reply).
  * bit 8 (0x100): PermitProcess (Reccf_SvPermitProcess 0x102A200 -> msg 0x1352 ->
    reccont m17 ev6 -> category 0x37 -> frame ev4). Granted by the UI rec machine 74 in
    state 2 on UI events 20/23 = rec notifications 0x1358 / 0x1363, which the notify
    callback 0xFB3314 sends for notices 0x143 / 0x147 (UI m74 map at 0xFC0D08).
  * bit 9 (0x200): notice 0x95 (defect correction done, i.e. job 0x2B finished).
- Injected PermitProcess(0) by hand (probe s48): reccont logs Reccf_HitImpCell for
  FRAME_STILL FrameId 001 Event 04 Status 00 (wrong state); not a real fix.
- Tools: scripts/xcall.py (find BL/B callers of an address).
- SACLAC m22 / IMGDC STILL SEQUENCE: saclac m22 (still 3A) starts the imgdc still
  statistics request 0x1194558 (msg 0x3742) with callbacks that send saclac codes 0x59,
  0x5A/0x5B, 0x5C, 0x5D, 0x5F (send helper 0x10DD324 = msg 0x3300+code to mailbox 35;
  151 call sites, code table in session log). Those callbacks never fire: imgdc stops in
  its shutter sequence state [0x13EF524+0xB8] = 2 after the exposure (imgdc handlers:
  0x3742 -> 0x11AC098, 0x3702 -> 0x11AA4A0, 0x3700 -> 0x11ABF00, 0x374C -> 0x11AAE40,
  0x374D -> 0x11A8524; join flag [0x13EF524+0x1A8]: 1 = 0x3702 seen, 2 = lens reply
  seen, both -> 0x11A8430 arms the next soft timer). imgdc timers (0x11931C0(params
  {id, us, 1}, cb)) all fire; timing uses adjustment bytes 0x8881..0x8885 (x1000 us).
  Shutter outputs during a shot: signals 0x15/0x16 (p2.2/p2.3), 0x0B/0x0C (p4.8/p4.9),
  0x1B (p4.2), 0x13/0x14 (p2.0/p2.1), 0x0E/0x0F (p4.12/p1.7); line 16 (shutter closed)
  handler 0x11A9F64. Signal id -> GPIO map 0x9AEB74 (+4*id = port<<16|bit).
  Open question: which input event imgdc expects after the exposure end (b8 = 2). Next
  look: the b8 transition code (stores to +0xB8 listed in the session log: 0x11A8C58,
  0x11A9070, 0x11A9580, 0x11A9D70, 0x11AA644, 0x11AB9E8, 0x11ABA40/54, 0x11ABEF0,
  0x11ABFDC, 0x11AC088, 0x11AC114) and whether the mechanism sensors (signals 0x18,
  0x19, 0x1A = p0.7, p0.8, p2.13) should change during the shot.
- Soft timer rate looks inconsistent (0x3E8 us timer fired after 324 rounds, 0x2710 us
  after ~404 rounds, 0xFA00 after 643): check the soft timer units per id before trusting
  emulated timing of the shutter sequence.

## Film simulation pipeline (session 17)
- Live view: selecting Velvia in FILM SIMULATION (probe analysis/probes or lab:f1.py:
  MENU/OK, 4x DOWN, OK, DOWN, OK) changes only the IPU block 0xFFF21000: +0x118..+0x12C
  (color matrix, 13-bit two's complement pairs), +0x164..+0x198 (tone curve, 14-bit
  pairs), +0x210/+0x214, +0x24C..+0x260. Register image struct 0x11F5D68 (40 words,
  copied by 0x8A6850 with list 0x80DA48; applied by 0xF6E574) is converted (0x80D020)
  from the LOGICAL YC parameter struct at 0x13A1296 (u16 words): [10..18] 3x3 matrix in
  1/1024 (rows sum to 0x400; PROVIA 0x55C,-0x186,0x2A / -0x5A,0x478,-0x1E / 0x51,-0xBB,
  0x46A; Velvia 0x510,-0x173,0x63 / -0x1F,0x496,-0x77 / 0x8C,-0x116,0x48A), [21..39]
  0x200 (per-hue gain, neutral), [45..72] tone curve 28 points 0..0x3FFF (PROVIA 0,
  0x259, 0x326, 0x495, 0x5DA, 0x709, 0x82B, 0xA6F, 0xC7F, 0xE6A, 0x1241, 0x157F, 0x1858,
  0x1DFE, 0x2212, 0x2597, 0x290D, 0x2BC5, 0x2E0B, 0x305F, 0x321C, 0x33BB, 0x36DE,
  0x390F, 0x3B05, 0x3CF2, 0x3EA5, 0x3FFF; Velvia 0, 0x13, 0x6D, 0x151, 0x21C, 0x32F,
  0x45F, 0x6C2, 0x98A, 0xC18, 0x114A, 0x1566, 0x1880, 0x1EAD, 0x2218, 0x2537, 0x283B,
  0x2A8B, 0x2CC0, 0x2EF1, 0x3104, 0x330D, 0x372C, 0x3A27, 0x3C5E, 0x3E88, 0x3FCE,
  0x3FFF). Computed by 0xF338F8 (matrix, via 0xF32FCC: 64-bit matrix composition with
  adjustment-data selected tables at 0xF3428C / 0xF33FA4 / 0xF342BC) and 0xF32808
  (curve), called from 0xF28CD4 / 0xF28CB8 <- 0x10C04E8..0x10C0500 (IPU parameter calc).
  Film sim setting storage: not in 0x9DEC80..+0x4000 (search the calc input struct
  fields +0xC4/+0xC8/+0xD0/+0x104 next).
- Plan for new simulations: keep the firmware's own selection, add a custom-sim setting
  and override the matrix/curve (and the still pipeline's YC job parameters) after the
  base simulation's values are computed; menus via the SHOOTING MENU item tables.

## Patch architecture (session 17)
- Update file sections (recipe): loader 0x0 raw, section-0 0x40000 raw (kernel0),
  section-1 0xD0000 raw (kernel1), section-2 0x130000..0x345A54 raw, section-3
  0x510000..0x591134 raw, section-4 0x774000..0x9C89C0 COMPRESSED (method 4, 0x140000
  NAND bytes), section-5 0xE0EC80..0x11EA780 COMPRESSED (0x220000), section-6
  0x1420000..0x16A0000 raw (GUI code + data). Raw sections can be patched freely
  (same size); compressed ones only with xp1build.py's in-place token re-encoding
  (small patches that compress into the same window).
- FREE SPACE (raw, zero, no code references, stays zero at runtime): 0x14E35D8
  (0x1CA2C = 117 KB), 0x15B8CF8 (0x7308), 0x14BA99C (0x5664), section-6 tail 0x169998C
  (0x6674; 7 movw/movt refs nearby, check before use). Section-3 0x510049 (0x3848B) has
  a reference to 0x546000 from reccont (0x107FA70): avoid. New code/data goes to
  0x14E35D8; hooks = small branch patches in the original code.
- Messages: per-language tables at fixed RAM addresses 0x4Fxxxx (35 pointers set by
  0x148C714..0x148CA64 into [0x1487A58]; loaded from NAND resources at run time, not in
  the update file's code sections). Entry = 8 bytes (u16 info, u32 object -> UTF-16
  text); ids 1..0x69E; bounds checks use movw #0x69D / #0x69E in the GUI readers
  (0x1486CEC, 0x148704C, ...). Plan for new strings: hook the GUI lookups (raw section)
  so ids >= 0x6A0 come from our own table in free space.

## ROADMAP (written session 17; keep updated)
Foundation (needed by every feature):
 F1 Strings: extended message table (ids >= 0x6A0) from free space; hook the language
    table setter (0x148C6xx..0x148CA88 stores [0x1487A58]) to copy the RAM table into a
    larger buffer and append ours; patch bound checks only on the paths our ids use.
    Entry = {u16 width?, u8 lines?, pad, u32 -> UTF-16 text}.
 F2 Menus: decode a menu page item (SHOOTING MENU page 1 FILM SIMULATION) end to end:
    page list -> item descriptor -> option list (0x142AC5C = 10 film sim name ids
    0x289..0x29B; Q menu set 0x320..0x340; info/playback set 0x4AC..0x4C0) -> setting
    store; then add items/options.
 F3 Hooks: new code in section-6 free space 0x14E35D8; branch patches in compressed
    sections via xp1build in-place encoder (keep hooks tiny).
Features:
 A Film simulations: settings value + override of matrix/curve/per-hue table for live
   view (0xF338F8 / 0xF32808 outputs -> logical struct 0x13A1296) and stills (find the
   still YC parameter path used by job RECC_COPRO_YC). Designs: Classic Chrome, Acros
   (+Ye/R/G), Classic Neg, Eterna. Grain: CPU pass on the YC buffer before JPEG.
 B XPan 65:24: image size table entry (4896x1808 crop), JPEG/EXIF dims, EVF frame lines
   (OSD), OVF frame lines (OVF overlay LCD). STATUS s21: capture, menu, Q icons, LV band
   (LCD/EVF) and OVF bright frame all done in emulation; info icon optional.
 C Exposure aids: zebra/blinkies in live view (OSD from live view buffer stats), RAW-ish
   histogram from AE/AWB statistics.
 D Intervalometer: menu (interval, count), timer, S1/S2 trigger through the key queue
   path, stop on button.
 E Emulation: finish the still capture (imgdc shutter state b8 = 2 stall) so a JPEG is
   written to the SD card; then regression-test every build.
 G Build: one 3.83 flash file + a 3.84 back-to-stock file; never touch NAND 0x57..0x59.
- Film sim enum: the shooting parameter struct field [r6+0x4C] -> 0x10D1B54 -> setting
  value 1..12 -> 0xF38780 maps via table 0xF396B0 to the IPU color mode code stored at
  calc input +0xC4 (calc input struct 0x13A106C, built by 0xF38A00 from 0x10C0348 /
  0x10C06D0): setting 1->5, 2->0 (PROVIA), 3->4 (Velvia), 4->2, 5->3, 6->1, 7..10->2
  (B&W family), 11->6, 12->7. Codes: 0 STD, 1 soft?, 2 B&W, 3 sepia?, 4 vivid, 5 ?,
  6/7 PRO Neg Hi/Std (confirm each by selecting it). Velvia also changes input +0x151
  (0 -> 0x80) and +0x1D4/+0x1D5 (0 -> 3, 2).
- STILL path uses the same calculators: 0xF2923C (output struct r5, fields from +0x56,
  +0x2A0, ...) calls 0xF321A0, 0xF338F8 (matrix), 0xF28B54, 0xF32808 (curve), like the
  live-view path 0xF28CD4/0xF28CB8. So one hook at the end of 0xF338F8 (before the
  epilogue at 0xF33960) and one at the end of 0xF32808 cover live view AND stills.
  Hook plan: bl from section-5 (compressed, small patch) to code at 0x14E35D8 (raw
  section-6), override when the film sim setting value is one of ours (13..16: the map
  0xF38780 already returns code 0 = STD for values > 12, so the rest of the pipeline
  treats new values as PROVIA). The FILM SIMULATION menu list has 10 entries, the
  firmware enum 12 (values 1 and 10..12 not all in the X-Pro1 list): check every user
  of the film sim value (EXIF, info icons, Q menu) for table bounds before adding 13+.
- The UI engine machines do not handle the menu OK on a film sim option (only periodic
  machines run); the menu logic is in the GUI layer (0x14xxxxx). Settings store not yet
  found: a write 2 -> 3 at 0xAB2778 appears in a snapshot diff but no core-0 store was
  caught there (check core 1 / DMA / other alias next).
- FILM SIM SETTING: settings bank 0 (0x9CAF04, 0x12A bytes; bank 1 = copy at +0x12A),
  byte 0x66 low nibble = setting id 0x3D (accessor 0x78FB50 case 0x790C2C); high
  nibble = setting id 0xF3. Nibble per menu entry: PROVIA 0, Velvia 2, ASTIA 1, PRO Neg
  Hi 12, PRO Neg Std 11, MONOCHROME 6, +Ye 4, +R 3, +G 5, SEPIA 7. FREE NIBBLE VALUES:
  8, 9, 10, 13, 14, 15 (persistent storage for new simulations is already there).
  IPU color code per entry: 0, 4, 5, 7, 6, 2, 2, 2, 2, 3. Calc input +0x151 = 0x80 |
  menu index. Highlighting an entry already applies it (live preview) to bank 0.
  All ten parameter sets (matrix, curve, per-hue table, misc) dumped to
  analysis/filmsims_stock.json (probe lab:f16.py: menu, 4x DOWN, OK, then DOWN x9).
  The per-hue table (19 x 0x200) is loaded into IPU registers +0x134..+0x15C and is
  neutral for every stock simulation: usable for hue-selective saturation.
- Settings accessor = switch over ids 1..0x1F7 at 0x78FB50 (jump table 0x78FB70);
  scripts/xp1setbits.py maps bits used by its cases (bank bytes 0x70..0x9F look unused
  by the accessor but bank 0 has live data at 0xA0..0xA7, 0xCE, 0xE8..0xF2 from other
  code: do not assume spare bytes without checking writers).
- FILM SIM VALUE CHAIN (solved):
  GUI request (code, value) at [S+0x3048]/[S+0x304C] (S = 0x9CC040), e.g. (0x3D, list
  position) -> SYS action -> 0xF22E00(code, value): r8 = 0x78A9EC(code, value, 0, 1)
  and r6 = 0x78A9EC(code, value, 0, 3) using the per-setting conversion table
  [0x78BA10 + 4*code] (rows of 3 words, terminator row 0x7FFFFFFE x3 then 0xFFFF x3;
  0x78A9EC(id, v, match, ret): match 0 = row index, return column ret 1..3) -> set
  setting 0x3D (nibble) = r8 via 0x79AC60 (writer 0x7955D0).
  Film sim table 0x78F168 (row: nibble, n/a, internal): 0 (0,-,0) PROVIA, 1 (2,-,3)
  Velvia, 2 (1,-,1) ASTIA, 3 (3,-,8) +R, 4 (4,-,9) +Ye, 5 (5,-,0xA) +G, 6 (6,-,7) MONO,
  7 (0xB,-,0xB) PRO Neg Std, 8 (0xC,-,0xC) PRO Neg Hi, 9 (7,-,5) SEPIA.
  Internal value -> pipeline: 0x10D1B54 accepts 0..12; 0xF38780 maps (v-1) via 0xF396B0
  to the IPU colour code (v 0 or > 12 -> code 0). UNUSED INTERNAL VALUES 2 (code 0,
  colour), 4 (code 2, B&W), 6 (code 1, colour) are fully supported by the pipeline.
  PLAN: new sims = new rows in a relocated copy of the 0x3D table (pointer at
  0x78BA10 + 0xF4, compressed section-4: 4-byte patch): Classic Chrome (nibble 8 ->
  internal 2), Acros (9 -> 4, B&W pipeline), Eterna (10 -> 6), Classic Neg (13 -> 2);
  the matrix/curve/hue override hook keys on the nibble (bank0 0x66 & 0xF). Other
  nibble users to patch: 0xF11550 (nibble 3..7 = B&W handling; add Acros), 0xF11A30,
  0xF1F298, 0x79C70C, GUI lists/icons/names, Q menu, info display, EXIF film mode.
- Mod toolchain available: clang 18 --target=armv7r-none-eabi -mcpu=cortex-r5 -marm,
  ld.lld, llvm-objcopy-18, llvm-objdump-18 (C hooks compiled at 0x14E35D8).

## Session 18: first mod running in the emulated camera (film simulations, core)
- RESIDENT MOD AREA: RAM 0x770400..0x774000 (15 KB). The boot loader reads the whole
  first 128 KiB NAND block of the section table (NAND 0xE0000) to RAM 0x770000
  (0x4668 -> 0x4A28(0xE0000, 0x770000, 1 block); blocks are 0x20000, see 0x4AF0), before
  the kernel; the kernel then decompresses section-4 from 0x774000 (0x4B94; its NAND read
  buffer is [0x6268] = 0x42420000, BSS 0x9C89C0..0xD3B580). Stock bytes 0xE0400..0xE4000
  are zero, no firmware reference into 0x770226..0x774000 (literal and movw/movt scan;
  the few matching words are byte streams), and the area stays zero through start-up
  and shooting mode. MPU (0x41E8): region 0 = 0..0x0FFFFFFF normal WB cached, AP full,
  XN clear -> executable. xp1build widens region "section-table" to 0x4000 bytes.
- SECTION-6 IS DEMAND-LOADED: demand table [0x770004] -> {entries 0x7701A4, 0x1420000,
  0x280000}; entries {id, start, size, 0, loaded, semaphore}: (0, 0x1420000, 0x9A9A0,
  sem 0x41), (5, 0x14C0000, 0x235E0, 0x42), (2, 0x1500000, 0xB8D00, 0x43),
  (3, 0x15C0000, 0xD99A0, 0x44). Loader 0x863B28 reads all 20 blocks (whole section,
  gaps included) from NAND 0x460000 with progress 0x970F1C; kernel MPU regions 5..7
  (0x97146C/0x9710E0, AP=0) guard the not-yet-loaded tail; prefetch/data abort handlers
  (0x97111C / 0x9711D0) call 0x971348: fault inside an entry -> wait on its semaphore;
  fault in a GAP between entries -> fatal. So mod code in the section-6 gaps would only
  be safe once loading completes (or with an entry widened). The emulator recipe sets
  [0x770008] = 1 (preloaded), which makes 0x863B28 only simulate progress.
- Free section-6 gaps (exact): 0x14BA9A0..0x14C0000, 0x14E35E0..0x1500000,
  0x15B8D00..0x15C0000, 0x16999A0..0x16A0000 (earlier list started 8 bytes early).
- EMULATOR BOOTS ANY UPDATE FILE: xp1serve.py --dat FILE builds the RAM image from the
  file's sections (identical to analysis/xpro1_382_ram.bin for stock) and uses the file
  as the NAND image, so section-5 is decompressed at run time by the firmware's own
  decoder from the patched stream. Mod server: --dir lab:xp1mod.
- MOD BUILD: scripts/xp1modbuild.sh = mod/looks.py header (look tables) ->
  scripts/xp1mod.py (clang armv7r/cortex-r5 ARM, link mod/link.ld at 0x770400,
  mod/hooks.json -> patches.json + ram.bin + map.txt) -> xp1build build + verify ->
  mod/build/FPUPDATE_mod.DAT (3.83). VERIFY PASS (third-party decoder agrees).
- FILM SIMULATION CORE WORKS IN EMULATION (mod 0.1):
  * relocated setting 0x3D table (pointer 0x78BB04 -> film_conv_table): stock rows 0..10
    kept, new rows 11 CLASSIC CHROME (nibble 8 -> internal 2), 12 ACROS (9 -> 4),
    13 ETERNA (10 -> 2), 14 CLASSIC NEG. (13 -> 2). The pipeline uses the INTERNAL value
    (0x786524 -> 0x78A9EC(0x3D, nibble, 1, 3) -> param [0x9CB2FC+0x128] -> rec params
    [0x13A0974+0x4C] -> 0x10D1B54 -> 0xF38A00 code). Internal 2 = PROVIA path (code 0),
    4 = MONOCHROME path (code 2); no stock simulation produces 2 or 4.
  * hooks: 0xF38A0C (record internal value per calc input), 0xF28CFC/0xF292DC (matrix
    LV/still), 0xF28CCC/0xF2930C (curve LV/still), 0x10C5EB4 (force the colour recalc when
    the setting changes between two simulations with the same internal value: stock
    0x10C53A0 only marks [0x13A0A2A] |= 0x80 when the internal value changes).
  * output matches the Python reference exactly (matrix A.M with neutral fix, curve via
    T): e.g. CLASSIC CHROME matrix [1035,-15,4,6,1004,14,121,96,807].
  * still path (0xF2923C) uses the same hooks; not yet exercised (capture stall).
- Looks: mod/looks.py (A fitted to hue/saturation targets at 6 anchors, T monotone cubic).
  Preview sheets mod/build/preview/*.png (sample photos treated as PROVIA output).
- Messages: entry = {u16 width, u8 lines, u8, u32 -> {u32 text ptr (UTF-16), ...}}
  (table [0x1487A58], ids 1..0x69C; 0x148C2B0 lines, 0x148C2FC width). Film sim icons are
  PUA glyphs: 0xF06A PROVIA, 0xF06B Velvia, 0xF06C ASTIA (+ logo glyphs 0xF06F..0xF071),
  0xF201 PRO Neg Hi, 0xF202 PRO Neg Std, 0xF06D MONO, 0xF1B4 +Ye, 0xF1B3 +R, 0xF1B5 +G,
  0xF06E SEPIA. 0x285..0x287 = 'FILM 1..3' (film simulation bracketing items, descriptors
  at 0x142EC98.. use option list 0x142AC5C).
- NEXT: GUI (F1 strings + glyphs, F2 menus: FILM SIMULATION list, Q menu, info display),
  Acros B&W UI checks (0xF11550 nibble 3..7), EXIF film mode, then the capture stall.
- CORRECTION: no message table copy is needed (and none is made): only the accessors
  index [0x1487A58] (0x148C2B0 lines, 0x148C2FC width, 0x148C348 entry for 0x148C378/
  0x148C400/0x148C450); renderers only NULL-test it. The S6 gap and the demand entry
  widening are NOT used. (A first attempt wrote a copy to the S6 gap at language load,
  which happens before section-6 has loaded: data abort, halted the emulator core, which
  does not deliver data aborts; real hardware would have waited via 0x9711D0.)
- MESSAGE EXTENSION WORKS (mod 0.2): ids 0x6A0..0x6AB (mod/messages.py -> msg_new.h);
  accessors 0x148C0A0/10C/178/1E0/248 (layout fields from section-2 0x130000+id*10),
  0x148C2B0, 0x148C2FC, 0x148C378, 0x148C400, 0x148C450 and 0x145ADB4 (stock: id >
  0x69C = vector image resource) hooked with stock continuations (tramp.S); movw bounds
  0x69E/0x69D raised at 0x1486CEC, 0x1487278, 0x148704C, 0x1487138, 0x1487E0C,
  0x1487FB8, 0x1488428, 0x14884A0, 0x14884F0, 0x14888C8, 0x1488F90, 0x1432A00,
  0x1432DE4, 0x1433030, 0x14331C0, 0x14332B0, 0x1433564. 0x69E/0x69F never occur as
  constants or in GUI data (0x69D is the "none" sentinel, 287 uses).
- FILM SIMULATION MENU WITH 14 ENTRIES WORKS IN EMULATION: SYS item 0x77A544 (submenu)
  options -> film_menu_options (order PROVIA, Velvia, ASTIA, CLASSIC CHROME, PRO Neg Hi,
  PRO Neg Std, CLASSIC Neg., ETERNA, ACROS, MONO, +Ye, +R, +G, SEPIA); GUI items
  0x14299EC/0x142BD88 lists (+0x10 value icons, +0x14 list icons); the name above the
  list comes from 0x147C748 (names 0x1483C20, bound 9; hooked, extended list only when
  the current SYS item [0x9CC040+0x5214] is 0x77A544). Every position sets the right
  nibble and the pipeline output matches. SYS item 0x779FFC options also extended.
  Icons for now: CLASSIC CHROME = icon-font glyph U+F2B9 (canister "Cc", present in the
  font), others plain text (ACR, ETR, Nc).
- GUI GRAPHICS: icon font FONT_ICON.FDL = section-3 (RAM 0x510000, 0x81132 bytes; engine
  0x14ADxxx..0x14B0xxx); language fonts FONT_*.FDL load to 0x5B0000 (font table
  0x148E8A8). Glyph sheet survey: lab:f44_*.png (U+F000..U+F2D0). Q menu cells and most
  icons are VECTOR images "GVFF" (bitmap resource ids 0xFF000000|n, n <= 0x880, table
  section-2 0x20E190: {u16 w, u16 h, u16 kind 1|2, u16 0, u32 data}; loader 0x8A1260):
  serialized OpenVG paths (segment bytes 2 move, 4 line, 0xC cubic, 0 close; float
  coords; fill rule 0x1901, join 0x18xx, cap 0x17xx, paint type 0x1B00 colour).
  No CLASSIC CHROME/ACROS/ETERNA/Neg icons exist among the 80x48 vector icons.
- Message id overlay tool: lab:msgid.py overlay(m) (every text shows its id).
- TODO film UI: shooting-menu value icon and Q menu show STD for new simulations (the Q
  menu cell uses a vector-image list; find it and add GVFF icons); B&W-only UI for ACROS
  (0xF11550 nibble 3..7); EXIF film mode; playback info; RAW conversion/bracketing keep
  the 10 stock simulations (the look override keys on setting 0x3D).
- MENU VALUE ICON FIXED: the menu value index comes from 0x146EF68 (case 8: byte table
  0x1474E7C[GUI film value]) and 0x146FA10 (table 0x1474E3C); the GUI film value
  [0x128B054+0x5F8] = INTERNAL value (0..12), so new simulations collide (2, 4). Hooked
  (0x146F3B8, 0x146FD3C -> mod_film_pos: position of the setting nibble in the extended
  list). Shooting menu now shows the Cc icon for CLASSIC CHROME.
- Q MENU film cell: vector image list, key 0x80005 at 0x142F32C -> list 0x14275F0
  (STD 0x77B, V 0x77A, S 0x779, NH 0x780, NS 0x77F, B 0x77E, BY 0x785, BR 0x784,
  BG 0x783, SEPIA 0x270 as 0xFF000xxx), patched to film_q_icons (14). Message ids are
  NOT accepted there (falls back to entry 0), so the Q menu needs real vector images for
  the new simulations -> GVFF toolkit next (parse, render, compose letters, encode; put
  new images in RES and repoint unused resource ids, e.g. scene-mode icons the X-Pro1
  never shows).
- GUI film value consumers (internal value, for later): 0x1437028 (7,5,8,9.. B&W set),
  0x146FC88 (table 0x1474D68, bound 5), 0x1473C70 (1,3), 0x1473CA8 (7,4,8,9,10 = B&W,
  includes 4 = ACROS base), 0x1476AC8 (mask 0x7B0 = 4,5,7,8,9,10, includes 4).
- GVFF TOOLKIT (scripts/gvff.py): parse/encode round-trips all 2177 vector images
  exactly; renderer (fills by winding, strokes); header +0x28 x0, +0x2C y top, +0x30 x1,
  +0x34 y bottom (y up); +0x20 is only a bound for transform indices. Colour paints are
  keys (red = foreground, black = outline, white = frame) swapped by the GUI theme.
  Q menu film canisters (80x48): STD 74C, V 74D, S 744, NH 749, NS 74A, B 748, BY 747,
  BR 746, BG 745, SEPIA 74B (stock list 0x1429C9C, referenced by Q cell tables at
  0x142C55C key 0x8000B and 0x142F350 key 0x80013). Letters are clockwise holes in the
  canister path; the small suffix letter (H, S) is a separate filled path in a notch;
  letter counters (P, A) are separate filled rectangles. Info display (60x48): STD 367,
  V 368, S 363, NH 364, NS 365, B 32E, BY 331, BR 330, BG 32F, SEPIA 366 (table
  0x1467668 indexed by internal value, used at 0x145F64C; PROVIA and internal 2/4 show
  nothing).
- NEW ICONS (mod/icons.py, built from the stock icons): Cc, A, E, Nc canisters, preview
  mod/build/preview/icons.png. Stored in the SECTION-2 TAIL (RAM 0x345A54..0x350000,
  loaded by the flashloader with section-2's 17 blocks, zero and unreferenced; xp1build
  widens region section-2 to 0x220000) and served through four scene-mode image slots
  the X-Pro1 never shows: 0x7DF (cat) CC, 0x7E0 (dog) ACROS, 0x7E3 (sport) ETERNA,
  0x7EB (stars) CLASSIC Neg. (no references anywhere). Q menu shows the Cc canister for
  CLASSIC CHROME in emulation. Rear command dial is not modelled, so Q menu value changes
  were not exercised (they use SYS item 0x779FFC, extended).
- ACROS gets the MONOCHROME menu restrictions (0xF11554 hook).

## Session 19 notes (still capture pipeline, emulator timing)
- TIMER PRESCALER (xp1boot Timers): block clock 24 MHz, control bits 0..1 select /1, /8,
  /32, /128 (driver 0x7A5C20). The old model ran every channel at 75 counts per round,
  so /1 timers were 8x slow and /32 timers 4x fast (imgdc's 64 ms guard timer 0x1E fired
  before the sensor VD). Now each channel advances 75*8/div counts per round (fractions
  carried); kernel tick = channel 7 /8 = 10 ms = 400 rounds, 40000 rounds per second.
  `xp1serve.py --old-timers` restores the old model. Boot and shooting screen unchanged.
- IMGDC SHUTTER SEQUENCE now completes: b8 2 -> 4 -> 5 -> 6 -> 7 -> 0. State tables at
  0x11AC338 (index b8): 2 = 0x11AC140, 3 = 0x11AC484, 4 = 0x11AC2C8, 5 = 0x11AC260,
  6 = 0x11AC41C, 7 = 0x11AC180. Messages: 0x3700 = sensor VD callback (0x9776D0 channel
  1, logical 0x26 = line 35), 0x3702 = signal 0x1E edge or 64 ms guard timer, 0x374C/D
  lens steps, 0x3749 = timer after 0x3702 (adj 0x8885 ms), 0x3708 = still statistics
  job done (cb 0x1193DD8), 0x3703 = end. Join flag +0x1A8 needs 0x3700 before 0x3702.
  Callbacks to saclac stored at 0x13EF524: +0 cb 0x59, +4 cb 0x5A/0x5B (statistics,
  called from 0x11AAB60 in the 0x3708 handler 0x11AAA20), +8 cb 0x5C, +0xC cb 0x5D,
  +0x10 cb 0x5F, +0x14 cb5.
- CCDIF DMA CHANNELS (SensorSync model): channel n at 0xFFF10300+0x180n (+0x0C ack,
  +0x20 control with bit 28 = interrupt enable, +0x24 dst, +0x28 count, +0x2C size);
  both interrupt on logical 0x23 = line 32 (table 0x7F0210, handlers 0x7EDCA4/0x7EDCD4).
  The still statistics job 0x10BD568 starts the block with +0x04 = 0x10001. Model: one
  frame period after the start, enabled channels complete and line 32 is raised. This
  gives 0x3708 -> saclac 0x5B -> m22 code 10 -> rec 0x1380 -> Reccf_Offset_FIX.
- SPI CCDIF CHIP register 0x800 = second transfer unit (bits 0..2 command, bit 16 done,
  wait 0x800F58 after clearing bit 16). Modelled like 0xC00/0xC01. Job 0x2B
  RAID0_COPRO_CRCT_DEF then completes (NOTICE 0x95, REPLY 0x2B).
- READY UNITS (ReadyUnit): still pre/post-processing blocks 0xFFF31000 / 0xFFF32000
  (stop waits for +0 bits 0 and 16), 0xFFF35000 (bit 16), 0xFFF36000 (bit 0); stop
  sequence 0xF64A04. Scanner for such loops: lab:polls.py (copy in analysis/probes).
- IDLE SLEEP: both kernels idle in 0x854E20 (wfi loop). Core.run now skips a core whose
  pc is in the idle loop with no pending interrupt (time still advances per round).
  About 3x faster overall, 10x+ while waiting. `--no-idle-skip` disables it.
- REC JOBS: 0x2A DRAM_INIT and 0x2B CRCT_DEF complete; 0x2D CRCT_RAW and 0x2E YC wait for
  bit 8 (PermitProcess). The UI grants it in m74 action 40 (0xFD42AC, event 23 =
  notice 0x147 via the second notify callback 0xFB3890 -> UI 0x1363) unless this is the
  last frame ([0x121CB50+0x391C] == setting 0x206/0x87): then it sets +0x3918 = 1 and
  waits for event 20 (notice 0x143 -> UI 0x1358, action 36 0xFD60AC). Notice 0x143 is
  sent by 0x105E74C (frame m1 action 54 etc.); the emulation never reaches it yet.
  STAND-IN for tests: lab:permit.py (hook 0xFD42E0 -> 0xFD42F8, permit at once).
  With it: CRCT_RAW, YC (NOTICE 0x9D, REPLY 0x2E), JPEG_COMP_ALL (task 17 waits
  Recbf_Wait_Comp_Thum_Org_), RECC_POST_PROC (task 15) start; task 15 then busy-waited
  on 0xFFF32000 (now modelled).
- Probe helpers: lab:diag.py (stall diagnosis), lab:sched.py (job scheduler dump:
  available mask and waiting jobs), lab:wdis.py (per-word disassembler with grep),
  lab:xref.py (literal/movw/bl references).
- MILESTONE (session 19): THE EMULATED CAMERA TAKES A PHOTO END TO END. S1/S2 -> shutter
  -> RAW jobs -> YC -> post-processing -> resize -> JPEG (thumbnail 160x120, 320x240,
  main 4896x3264) -> MEDIA_SAVE_JPEG_ORG -> /DCIM/100_FUJI/DSCF0001.JPG on the SD card
  (380 567 bytes, decodes as 4896x3264 flat grey since there is no sensor image), with
  full EXIF (FUJIFILM / X-Pro1 / Ver3.82, 1/125 s, ISO 200, manual) and the Fujifilm
  maker note (48 tags; FilmMode 0x1401 = 0 PROVIA, Quality FINE ...). Copy:
  out/emulated_DSCF0001_stock.JPG. Only stand-in: lab:permit.py (UI permit, see above).
- MODELS ADDED FOR THIS (xp1boot.py): OutputUnit 0xFFF32000 (start +0x04 mode, status
  +0x50, ack +0x54, line 46), ResizeUnit 0xFFF35000 (start +0x00 bit 8, line 47),
  JpegDma 0xFFF3F000 (2 channels at +0x80n: +0x08 status, +0x0C ack, +0x10 busy, +0x20
  mode bit 28 = interrupt, +0x24 address, +0x28 count; line 53) and JpegCodec
  0xFFF3C000 (+0x00 bit 0 start; emits a complete JPEG stream SOI/DQT/SOF0/DHT/SOS/scan/
  EOI as flat grey 4:2:2 with the standard Huffman tables; coded size readback
  +0x2C/+0x30/+0x34 (0x8A66D4), error code +0x40 (0x8A66A0); line 52). The firmware
  finds the SOF in the codec output (0xF5D704) and patches the real size (0xF5D83C);
  the image size is taken from the DMA source count and the known X-Pro1 sizes.
  Rate control 0xF58240 divides by the coded size (division by zero if it is 0).
- SD card writes stay in SdCard.overlay (m.sd.card); lab:f116.py pickles them,
  pyfatfs reads the rebuilt image (partition at LBA 8192).
- MOD STILLS VERIFIED (session 19, emulated captures with scripts/xp1shoot_probe.py +
  scripts/xp1photo.py): all four new simulations are applied in the still path (the
  development uses calc structs 0x13A106C, 0x122C398 (per band) and 0x1256D98, all go
  through the hooked call sites 0xF292DC / 0xF2930C and get the look), and the maker
  note now records them like later Fujifilm bodies: CC FilmMode 0x600, ETERNA 0x700,
  CLASSIC Neg. 0x800, ACROS no FilmMode + Saturation 0x500 (hooks 0x1092BA8 /
  0x1092998 -> mod_exif_filmmode / mod_exif_saturation; the EXIF builder's internal
  film code is at ctx+0x1570, table 0x1097F70: 1 ASTIA 0x120, 2 PROVIA, 3 Velvia 0x200,
  4/5/7..10 monochrome/sepia (Saturation 0x300/0x310/0x301..0x303), 11/12 PRO Neg
  0x500/0x501).
- INFO DISPLAY ICONS: 60x48 canisters (mod/icons.py build60, from 0x363 / 0x364 /
  0x366) in unused scene slots 0x7D8 (CC), 0x7E8 (ACROS), 0x7F5 (ETERNA), 0x7FC (Nc);
  hook 0x145F65C -> mod_info_icon_stub (table 0x1467668 by internal value).
- EXIF Software tag still says "Ver3.82" on the mod (version string not patched yet).
- SHOOTING MENU STRUCTURE (session 19):
  * GUI catalog of shooting-menu rows: table 0x142BCC8, 0x18-byte entries {idx, title
    msg, icon image, flags (0x101 = IMAGE SIZE), list A (value shown in the row), list B
    (submenu rows)}; 53 entries 0x00..0x34 (0 SELF-TIMER, 1 ISO, 4 IMAGE SIZE, 5 IQ,
    7 DR, 8 FILM SIM, 0x17 FILM SIM BKT, 0x18 WB, 0xC COLOR, 0xD SHARPNESS, 0xE/0xF
    HIGHLIGHT/SHADOW, 0x10 NR, 0x30 LONG EXP NR, ...). Unused entries: 2, 3, 6, 9,
    0xA, 0xB, 0x12 (FLASH COMP, Q menu), 0x13, 0x24..0x2C (FLASH MODE variants), 0x2E.
  * Page layout: 0x1429D44 + 96*variant ([0x12AEF50+0x5A8]); bytes {u8 ?, u8 ?, 0, 0,
    u8 pages=5, then per page 15 bytes: u8 count=7, 7 x (u8 catalog idx, u8 1)}. Row
    lookup 0x1476B8C case 0 (screen type 0 = shooting menu), title 0x1479320. All five
    pages are full; offset 80 (page 6) is zero.
  * SYS side: shooting menu root item 0x779754 {1, 5, 7, 0, 0x776B24, children
    0x775B0C}; children = 36 x {row id, item descriptor} ended by 0x7FFFFFFE, in GUI
    order (one hidden extra entry, setting 0x1A6 between DR and FILM SIM). Entering a
    row: CURITEM [0x9CC040+0x5214] = children[cursor].item (0xF20554). IMAGE SIZE =
    item 0x778D10 (setting 0x3A, 9 options), FILM SIM = 0x77A544 (0x3D).
  * Setting getter 0x78FB50: switch over ids 1..0x1F7 (229 unused ids return 0);
    settings bank 0x9CAF04 + 0x12A * bank, bitfields; per-mode sub-tables (film sim at
    0xEB + 7*mode high nibble). Free storage for NEW settings not found yet (static bit
    map in lab:setbits.py is incomplete: per-mode tables are missed).
- IMAGE SIZE values are icon-font messages: list A 0x375.. (odd, row), list B 0x374..
  (even, submenu): U+F056/57/58 = L/M/S, U+F062 = 3:2, U+F060 = 16:9, U+F1F3 = 1:1.
  An emulated L 16:9 capture gives a 4896 x 2760 JPEG (crop handled by the firmware;
  resize unit 0xFFF35000 +0x44/+0x50/+0x78/+0x7C and source addresses differ). Size
  tables: 0x151B000.. ({code,w,h} and lists, section 6, read by 0x151AB14..), rec-side
  0x1007B30.., 0x10B9AF0.., 0x16006C4. XPan (65:24 = 4896 x 1808, offset 728 rows)
  would follow the 16:9 path with other numbers.

## Session 20: XPan 65:24 capture path (emulated end to end)
- ASPECT ENCODING. Setting 0x3B = bank[0x53] bits 5..6 ("field"): menu rows store 0 = 3:2,
  1 = 16:9, 2 = 1:1 (conversion table 0x78AD08 rows {field, NA, internal 1/2/3}). Field 3
  is the shared-code "4:3" slot and is ALSO a factory default: the default initialiser
  0x860988 sets field = table 0x861040[adj 0x219] (adj 0 -> 3, 1 -> 0, 2 -> 1, >2 -> 3),
  and the derived-aspect function 0x793208 maps field 3 to 3:2 (else branch). So field 3
  can be the normal 3:2 state of a real camera: NOT usable as the XPan marker. (The
  emulator has field 3 because its adjustment block is blank.)
- DERIVED ASPECT 0x793208: mode 0x29 -> 2, mode 0x1D -> 1, field 0 -> 1 (3:2), 1 -> 2
  (16:9), 2 -> 3 (1:1), else 1. Cached in [0x9CB2FC+0x108] (written by the menu flow at
  0x77D484), rec config words [0x9CC040+0x4640/4644/4648] (0x77F950/974/998, never read
  during a capture). The rec manager receives it at menu time (0xF9E584 -> 0x1006410,
  struct 0x1226EC0 +0x1C) and the pipeline context holds it at +0x1558.
- PIPELINE GEOMETRY: width 0x9B6A58 / height 0x9B6B54 (section 4) = tables 0x9B8BBC /
  0x9B89AC [size*4 + aspect] (aspect 0 -> 0, 1, 2, else 3). Slot aspect 0 is zero for
  L/M/S on the X-Pro1 (the X10's 4:3 slot): XPan goes there. The YC stage centres the
  crop (16:9: source + 252 lines; XPan 4896 x 1808: + 728 lines, verified).
- SIZE ESTIMATES (remaining frames, buffer sizes): tables 0x1007AA8 / 0x1007F24 (28-byte
  entries {size, b, aspect, ?, w@+0x10, h@+0x12, src w/h, flag}, lookup 0x1005B78);
  aspect-0 entries are 0 x 0. JPEG quality table 0x10B9A48 (by w, h; 62 entries, ids
  0x10F02 + 3k from adjustment data) falls back to 32/10 for unknown sizes (fine).
- IMAGE LIBRARY (section 6, raw): size code table 0x151AFE8 (24 x {s16 w, s16 h, u8 code,
  u8}, -1 terminated, lookup 0x151AAE4, bound 0x18) -> codes 1..23 all used; per-code
  arrays BSS 0x11FE22C (60 B/code), 0x11FE7CC (36), 0x11FEB2C (6), 0x11FEBBC (60), flags
  0x151B078 / 0x151B9C0 (3 B/code, initial 0x01); record list 0x151B0C0 {type, w, h, sub,
  idx} (idx = adjustment-data index 0x10F00 + 3*idx), zero space from 0x151B520; init
  0x151ACB0 (flag 0x11FE22A), list init 0x151AC00 (flag 0x11FE22B). An unknown size makes
  0x151AED0 return -1 and the capture dies after "JPEG/O" (REPLY 053 carries a bad frame
  pointer -> Reccf_UnknownErr / FrameIdErr). Extension (codes 24..26 for 4896x1808,
  3456x1280, 2496x920, arrays moved, 12 records reusing the 16:9 idx 12..23): all refs
  are in 0x151A9F4..0x151AFBC (22 movw/movt pairs + memset sizes + the loop bound).
- RESULT (probe lab:f155.py = lab:xpan_tables.py + lab:xpan_lib.py, aspect forced to 0
  for the 16:9 row): DSCF0001.JPG 4896 x 1808, EXIF PixelX/Y 4896/1808, 160x120 thumb;
  playback shows the file (100-0001, 4896X1808) without errors.
- JPEG codec model now reads the size registers: height = +0x1C/+0x20 (high/low byte),
  width = +0x24/+0x28 (xp1boot.py; running servers get it from lab:jpegdims.py).
- XPAN FLAG STORAGE: bank[0x6F] bits 6..7 and bank[0xA8] bits 1..7 are untouched by the
  setting accessor and the bank copy code (0x7940AC.. bfi per field); defaults 0x04 / 0.
  Plan: XPan = bank[0x6F] bit 7 (bank 0 and 1), aspect field stays 0 (3:2) so the camera
  falls back to 3:2 if the mod is removed.
- XPAN IN THE MOD (session 20, mod/src/xpan.c, 124 patches, VERIFY PASS): hooks 0x793208
  -> mod_aspect_derived (field 3 + flag -> 0), 0x79AEA0 -> mod_aspect_store (sets the
  field, then the flag in bank 0, then 0x793640 = store bank0[0x10..0xCF] into the
  settings image 0x40A8C844; the setter 0x79AC60 reloads bank0 from that image before
  every change (0x793704) and stores it after (0x7935EC), so a bank-only bit is lost).
  IMAGE SIZE options 0..11 (XPan rows 9..11 after S 1:1; the menu applies the row under
  the cursor live, 0xF23FF4 r7 = row -> table 0x77BC08 {size code, derived aspect, size
  field, aspect field}), conversion tables 0x3A/0x3B with 12 rows, GUI lists A/B (new
  messages "L 65:24" etc.), menu position hook 0x146F24C (leaf 0x146EF68 case 4: GUI
  copies size +0x5B0 / derived aspect +0x5BC of 0x128B054; stock byte tables 0x1474AFC /
  0x1474B00 / 0x1474C50 have no aspect-0 column). Pipeline / estimate / image library
  patches as in the probe. Verified in the emulator: menu row shows "L 65:24", remaining
  frames 1173, capture 4896 x 1808, playback 4896X1808.
- Q MENU IMAGE SIZE cell: image list 0x14275F0 (ref 0x142F330); XPan icons built by
  mod/icons.py build_xpan (stock capsule + digits 6/5/:/2/4 from 0x77A, 0x769, 0x77B,
  0x781) in the unreferenced image slots 0x782 (L), 0x781 (M), 0x786 (S) (shared-code 4:3
  icons). Unreferenced 80x48 slots left: 0x743, 0x75A, 0x75B, 0x75E, 0x76B, 0x79B, 0x7B9.
- EMULATOR UI STATE: after boot the start menu needs UP, OK (English), OK (date format);
  the emulated RTC always reports "date/time cleared", so the first MENU/OK shows the
  reminder (lab:menu_open.py = OK, BACK, OK) and the language falls back to Japanese when
  the menu closes; lab:p_film_en.py sets English inside one menu session for screenshots.
- SAFER TEST PATH (project doc claude/xpro1-sd-boot-status.md, Nov 30): fujimod's SD
  "startup card" (Fn + command dial press at power on, no USB) boots a RAM image
  (ffuser.bin) from the card without flashing; our mod/build/ram.bin could be packaged the
  same way (CRC32 in ffboot.bin +0x180, length +0x17C). The LED test card result is not
  known here. Raise this with the camera owner before any flash.

## Session 21: XPan live view framing and OVF bright frame (emulated)
- LV WINDOW: LV manager 0x11D36A0 copies table 0x11D3D58 (10 entries x 36 bytes:
  {x, y, w, h, mask top, mask bottom, mask left, mask right, line offset}) and picks
  the entry from the aspect code [0x13F22A8+0x1E7C] (w:h packed: 0x30002 3:2,
  0x100009 16:9, 0x10001 1:1, 0x40003 4:3 = XPan's derived aspect 0). LCD branch
  ([+0x1EB0] bit 0 set) uses entries 0..4, EVF branch 5..9; [+0x1E88] == 8 gives 3/8.
  0x10CE860 turns the entry into rect struct 0x13A1844: +0x30..+0x36 = visible
  {x+left, y+top, w-left-right, h-top-bottom} (-> regs 0xFFF27018 = x<<16|y,
  0xFFF2701C = (w-1)<<16|(h-1)), +0x38.. = full source window. Stock 1:1 uses the
  side masks (107/107), 16:9 a 640x360 source window.
- XPAN LV PATCH: 0x11D3898 ("mov r5,#0", shared by the 4:3 code and unknown codes)
  -> mod_lv_idx_s: 4:3 keeps entry 0, everything else takes entry 2 (byte-identical
  to stock entry 0). Entry 0 masks top/bottom 95/95 (LCD band 640x236 at y 95),
  entry 5 masks 118/119 (EVF band 800x296 at y 118). EVF entry 5 is only reached by
  the 4:3 code. Verified: XPan LCD regs 0x5F / 0x27F00EB, EVF branch (forced
  [+0x1EB0] bit 0 = 0, direct call) visible (0,118,800,296); 3:2 unchanged.
  Composite helper lab:lvshot.py (synthetic 3:2 scene in the visible window + OSD).
- VIEWFINDER IN EMULATION: one VIEW press from the LCD state switches the VG target to
  0x41CFB000 (800x600, stride 0xC80) and shows the OVF overlay (bright frame, parallax
  frame, info bar). The EVF_OVF lever presses change nothing visible yet.
- OVF BRIGHT FRAME CHAIN: OSD sprites (unit 20x24 rect path scaled by the 0x440
  matrix; renderer 0x8A1xxx, x1.25 for 800x600) from GUI part descriptors (white frame
  0x1351434/560/68C/7B8, parallax frame 0x135AA34..; fields +0x24..+0x2C size,
  +0x34/+0x36 position, 640x480 units) set by 0x1461BD0 (OVF frame layout, called from
  0x1466F18 / 0x1437F40) -> 0xF78BF0(mode, focal, rectA, rectB, flag) -> calculator
  0xFA2DBC (lens tables around 0x88A00.., focus-distance blocks). Rect = {left, top,
  cx, cy, right, bottom}, OVF units, y up; rectA = parallax-corrected frame (cx,cy
  = 20,-16 at the test distance), rectB = plain frame. Aspect is read inside the
  calculator from [[0x121CB50+0x1E44]+0x108] (derived aspect cache): 2 -> height x
  0x3F587387 (= 2760/3264, the 16:9 sensor crop), 3 -> square, else 3:2.
  0x1451038 = M-mount adapter focal length (21/24/28/35/custom x2), 0x1450EE0 mode.
  Other users of 0xF78BF0: 0x14519F0 (parallax limit reference frames) and 0x14536B8.
- XPAN OVF PATCH: calculator exit 0xFA4198 ("sub sp, fp, #0x20", reached only after
  the rects are written; mode 1 writes rectA only) -> mod_frame_tail_s ->
  mod_frame_fix(rectA, rectB, mode): when mod_aspect_derived() == 0 both rects keep
  1808/3264 of their height about their own centre (same treatment the stock code
  gives 16:9, so every user of the calculator sees a consistent XPan frame).
  Verified: XPan rectB (focal 62) (-156,58,..,157,-58) = 313x116 (2.70:1), rectA
  centred on cy -16; 3:2 and 16:9 rects identical to stock. Screenshot lab:f200_9.png.
- BUILD: 130 patches, VERIFY PASS (mod/build/FPUPDATE_mod.DAT).
- XPAN REMAINING: info display size indicator still shows the 3:2 "L" capsule (the Q
  menu has the XPan icons); AF area limits in the XPan band not adjusted (AF grid fits
  inside the band on the LCD); M/S XPan capture runs; flag persistence over a power
  cycle.
- SHOOTING MENU PAGE 6 (mod settings) WORKS IN EMULATION (195 patches, VERIFY PASS):
  * SYS menu: root item 0x779754 +0x14 -> page6_children (36 stock rows + 5, row ids
    0x90..0x94). Cursor moves skip by the visibility array [0x9CC040+0x53C4+4i]
    (0 selectable, 1 greyed, 2 hidden; 170 slots); child count = entries up to the
    {0x7FFFFFFE, 0} terminator (0xF0EB98); entering = children[cursor].item.
  * The SYS apply function 0xF22E00 has a switch on the setting id (ids 8..0x1BF);
    ids without a case go to a generic setter call (0xF24B80: setter(id, conv(value),
    0)). Ids 0x26..0x2A look free in the getter but have apply cases, so the mod uses
    0x198..0x19C (default in getter 0x78FB50, per-id setter 0x793814 and apply switch,
    no conversion table). Conversion tables {menu, NA, stored} at 0x78BA10 + 4*id.
  * Setter 0x79AC60(id, value, bank): bank 0 -> reload (0x793704), per-id 0x793814,
    if it returns 1 store 0x7935EC (request {0x9CAF14, 0xC0 bytes, offset 0x10} ->
    0x96FDD4); the saved image mirrors the bank (image 0x40A8C844 + off = bank0 + off).
  * GUI: layout 0x1429D44 + 96*variant (2 variants): byte 4 = pages (5 -> 6), page n at
    5 + 15n {count, (catalog idx, 1) x7}. Every menu screen has its own layout and
    catalog numbering; screen 0 (shooting) and the Q menu (screen 0x1E) share the
    shooting catalog 0x142BCC8 (0x18-byte entries {idx, title, badge image, flags, list
    A (row value messages), list B (submenu row messages)}). Option counts per idx at
    0x142B834 + 3*idx {visible rows, options, ?}. Row value = 0x146EF68(idx) (hooked).
    Tab icons: 0x1472A1C reads table 0x142EBDC [15*variant + 3*page + state] (state 0
    selected, 1 normal, 2 dimmed; variant from 0x1474CBC); relocated with stride 32
    (insn 0x1472B60) and page 6 icons in images 0x7EC..0x7F3 (kind 2, 100x48).
  * Rows: GRAIN EFFECT (OFF/WEAK/STRONG), ZEBRA (OFF/ON), HIGHLIGHT WARNING (OFF/ON),
    HISTOGRAM (STD/RAW), INTERVAL TIMER (OFF/2s/5s/10s/30s/1m/5m/15m). Verified: values
    shown, submenus open, choices land in bank0[0xA8]/[0x6F] and in the saved image.
  * Emulator note: every popup submenu (stock ones too) draws its rows as black boxes;
    a VG model gap, not a mod problem.
- STILL ENCODE PATH (session 21): encode request 0xF579FC(req): req+0x00 = w << 16 | h,
  +0x0C source (uncached alias), +0x10 output buffer, +0x14 output size, +0x70/+0x74
  w/h, +0x78 edge padding (0x10 bytes). Captures encode 160x120, 320x240 and the main
  image (L 3:2: source 0x49573E70, 4896 x 3264). Codec start: job starter 0xF5D348 ->
  0x8A64B4(job 0x11F52C4) writes the start word (0x81) to 0xFFF3C000. JPEG DMA channel
  0 (0xFFF3F000) at that point: +0x24 source (cached alias), +0x28 bytes, +0x2C 7 (8-row
  blocks), +0x30 64-byte segments per row - 1 (0x98 = 32 x 8 pixel blocks), +0x34
  pitch - 64 (0x2620 -> pitch 9824 = 4896*2 + 32), +0x38 -7 * pitch.
- YC FORMAT: 4:2:2 groups of 4 bytes {Y left, Y right, C, C}: the edge padding routine
  0xF5EACC (CPU, on the encode buffer) replicates the first pixel as {b0, b0, b2, b3}
  and the last as {b5, b5, b6, b7}.
- Cache range helpers: 0x8A5C84 clean+invalidate, 0x8A5C8C clean, 0x8A5C94 invalidate
  (r0 addr, r1 size; addr or size 0 = whole cache). Not used by the mod (it works
  through the uncached alias with 32-byte LDM/STM bursts instead).
- GRAIN EFFECT WORKS IN EMULATION (mod/src/grain.c, hook 0x8A64B4 -> mod_jpeg_start_s,
  196 patches): main image only (>= 512 rows of >= 2048 bytes), luma bytes only, per
  shot a 512 x 128 smoothed noise tile read at random offsets per 512-px segment and
  128-row band, plus a small per-pixel term, weighted by luma (peak in mid-tones).
  Mid-grey test frame, STRONG: luma sd 4.9..5.0 levels, mean -0.1..-0.25, range
  -17..+17, chroma untouched, neighbour correlation 0.56 (both directions), 0.15 at
  two pixels. WEAK = half amplitude.
- INTERVAL TIMER WORKS IN EMULATION (mod/src/interval.c, bl patch 0x85A8B0, 197
  patches). The 10 ms key scan 0x85A840 debounces keys (0x858EA0 appends to queue
  0x9DE38C, count 0x9DE34C, release = id | 0x80) and then calls the dispatcher
  0x859D8C (two passes: releases, then presses; each code -> 0x859C54; count = 0).
  mod_keytick reads the tick's user events and appends its own before dispatching.
  Start: user S2 (8) with the timer set; then every interval (press to press) S1, S2
  +30 ms, S2 up +150 ms, S1 up +20 ms. Stop: user S1/S2/OK/DISPBACK/PLAY/Q or OFF.
  Verified (2 SEC): presses every 200 ticks, captures accepted (3 frames in a row),
  a user half-press stops the sequence (no further frames over ~39 s).
  Emulator notes: probes must exec lab:permit.py (stand-in for notice 0x143) or the
  camera never accepts a second capture; keys injected between slices can land after
  mod_keytick has read the queue (inject from a code hook at mod_keytick instead).
  1 tick = 10 ms = about 400 rounds.
  Not handled: AUTO POWER OFF shorter than the interval; no on-screen indicator yet.

## Session 22: highlight warning, zebra, AUTO POWER OFF, version string (emulated)
- PLAYBACK TEST CARD: sd/card_play.img = empty card + /DCIM/100_FUJI/DSCF0001.JPG (the
  emulated stock capture). Server C: xp1serve.py --dir lab:xp1reqC --sd sd/card_play.img
  (then lab:g2.commit.py). Playback decode: codec start value 0x89 (encode is 0x81),
  first the 320x240 preview, then the main 4896x3264 into 0x2DFAD10 (DMA ch1, pitch 9824);
  the 640x426 display image is at 0x25F4C00 (the codec model does not decode, so probes
  write synthetic YC frames there). Live view buffers seen: 0x2420000, then 0x25F4C00.
- DISPLAY UNIT 0xFFF27000 (LCD; EVF unit 0xFFF23000): +0x00 0x10102, +0x10 panel
  (w-1)<<16|(h-1), +0x18/+0x1C window, video layer +0x20 position, +0x24 size, +0x28
  buffer, +0x30 1; OSD layer +0x40 position, +0x44 size, +0x48 buffer (0x19FB100 /
  0x1CFB100, double buffered). Shadow copies (pushed every frame by 0x88B398): channel n
  at 0xA436EC + n * 0x8A0 in write order +0x00, +0x04, +0x08, +0x0C, +0x10, +0x18, +0x1C,
  +0x38, +0x3C, +0x58, +0x5C, +0x20, +0x24, +0x28 (word 13 = +0x34), +0x2C, +0x30, +0x40..
  Video layer address writer: 0x88A4E0 <- 0x891430 <- 0x10CEBFC (applies the descriptor
  0x13A1844 when its +0x00 bit 2 is set) <- 0x11D3690 <- 0x11D62D0.
- VIDEO DESCRIPTOR 0x13A1844 (filled by 0x10CE8xx / 0x10CE9C4 for live view and
  playback): +0x34 u16 width, +0x36 u16 height (shown part), +0x3C u16 pitch in pixels
  (+0x3E source height), +0x44 pitch again, +0x50 first shown pixel (uncached alias).
- SYS MODE: word 0x9CC040 + 0x3470 = 3 shooting, 4 playback; +0x3474 / +0x3478 hold the
  previous modes (LV 3,5,1; PB 4,3,5; back to LV 3,4,3). UI machine 2 state: 6 in LV, 4
  in playback. Stock playback commands: PB_HISTOGRAM 0x16, PB_HIGHLIGHT 0x1A (name table
  0xEE48B8, {id, name}); app actions A_PLAY_HIGHLIGHT 135, A_PLAY_HISTGRAM 136 (table
  0x77ACB4). DISP/BACK did not change the playback display in the emulator (not chased).
- HIGHLIGHT WARNING WORKS IN EMULATION (mod/src/aids.c, from mod_keytick every 10 ms):
  in playback with the setting ON and the descriptor buffer on screen, cells of 4x2 pixels
  with >= 3 of 4 groups clipped (darker pixel reaching 250 in R, G or B, {Y,Y,Cb,Cr}
  assumed) blink: luma inverted (Y ^ 0xFF) 250 ms, normal 350 ms. Mask built 16 rows per
  tick (burst copies), flips at most 512 cells per tick, dark cells always [dlo, dhi).
  Tests (lab:f235.py, lab:f236.py, synthetic 640x426 frame): 3750 flagged cells exactly
  (white 200x100 block and an R-clipped block; a 240 grey block untouched); new image
  while dark: 0 bytes changed by the mod, rescan, blinks the new image; setting OFF while
  dark: restored byte for byte; leaving playback while dark: restored byte for byte.
- ZEBRA (aids.c): in shooting mode, cells of 8x8 pixels tested at group (1, 2), black
  stripes ((x + y) & 7 < 2) on clipped cells; one full pass per newly shown buffer, else
  every 3 ticks, at most 1024 cells per pass. Test lab:f237.py: 507 of 507 clipped cells
  striped, 0 bytes changed outside. Real frames (flicker, buffer rotation) need the camera.
- VERSION STRING: 0x8579E8 writes "VerX.YZ" for the EXIF Software tag, the RAF header and
  two more section-6 users (0x16100C4, 0x1610914, 0x163CC10, 0x151AA6C): from
  [0xD3B580 + 0x204/0x205] only if [+0x206] == 0xFF (it is 0 here), else the fixed
  "Ver3.82". Patch: 0x857A98 mov r3, #0x32 -> #0x33 ("Ver3.83"). Not used by the update
  check (0xF7DAA0 compares model id bytes 0x7372A..D of the same block).
- SECTION-6 GAP: the "demand entry 1 widened" note in link.ld / xp1mod.py was never in
  hooks.json. Added: word 0x7701C4 0x235E0 -> 0x40000 (entry 1 now ends at 0x1500000, so
  an early access to the .s6bss buffers waits for the load instead of being a fatal gap
  fault). Entry layout {id, start, size, 0, loaded, semaphore} from 0x7701A4; the loader
  marks an entry loaded when its progress passes start + size (0x970F1C). aids.c and
  grain.c also do nothing until entry 3 is loaded ([0x7701FC] = 1): the key tick runs in
  a cyclic handler, where waiting is not allowed.
- AUTO POWER OFF: firmware software timers, table 0x40A8C1A4 (uncached), 32 entries of
  {active, remaining, reload, periodic, callback}, service 0x81164C every 2.5 ms (enabled
  by [0x40A8C1A0] == 1). APO entry (index 4 here): reload 48000 (2 MIN), reloaded by a
  key press (0x811908), expiry callback 0xEE5228 posts message 0xA02. interval.c reloads
  the entry with that callback once a second while a sequence runs. Test lab:f241.py:
  remaining stays at 47999 while running, counts down again (400/s) once stopped.
- BUILD: 199 patches (+ version string, + demand entry), VERIFY PASS; resident 13130 bytes
  (2230 free), .s6bss ends 0x14FA0F8 (24 KB free).
- NEXT: RAW histogram (find the stock live histogram source); interval on-screen counter;
  XPan info icon; 3.84 back-to-stock file; SD-boot first test plan.

## Session 23 (Dec 10): release checks, playback detail view
- Servers restarted on the session 22 build (B = empty card, C = sd/card_play.img).
- XPAN M AND S CAPTURES VERIFIED: lab:f243.py (XROW 10) -> DSCF0001.JPG 3456 x 1280,
  lab:f244.py (XROW 11, server C) -> DSCF0002.JPG 2496 x 920; both EXIF Software
  "Digital Camera X-Pro1 Ver3.83" (version patch confirmed in real output).
  lab:xp1photo_play.py = xp1photo.py with CARD = sd/card_play.img (server C captures).
- PLAYBACK KEYS: DISP/BACK, LEFT, RIGHT through the ADC model do nothing in playback, but
  posting codes through the key queue works (0x1D/0x9D DISP, 0x04/0x84 LEFT, 0x05/0x85
  RIGHT; _key() from xp1shoot_probe.py). The first DISP opens the selector bar
  (INFO / OFF / FAVORITES / DETAIL), each next DISP moves it; DETAIL = 4 presses.
- KNOWN COSMETIC BUG: playback DETAIL view shows the film row as an empty badge for the
  four new simulations (PROVIA shows the STD badge). Path: maker note parser 0x15057xx
  stores tag 0x1401 (FilmMode) at info +0x544 (store 0x1505828; info structs at
  0x2C18F54 and a copy 0xFA8 lower); converter 0x1602EA4.. reads it at 0x1602F8C
  (r4 + 0x4F0) and maps 0x000/0x100/0x110/0x120/0x130/0x200/0x500/0x501 -> index 0..7 at
  [r5 + 0xC8], anything else (CC 0x600, ETERNA 0x700, CLASSIC Neg 0x800) -> -1; ACROS
  (no FilmMode, Saturation 0x500) goes through the saturation decode that follows
  (0x1603038.., reads +0x540 at 0x1603778, result at [r5 + 0x98]). A twin converter at
  0x1602B94 (fields +0x224/+0x220) serves RAW conversion. NEXT: find the reader of
  [r5 + 0xC8] (badge per index: logo glyph or message), add indices 8..11 for the new
  simulations with their own badges (our message table or glyph strings), hook 0x1602F8C.
- Stock detail view draws use message ids 0x602/0x608/0x60A/0x615/0x616 (dynamic slots,
  caller 0x1432A14) and image ids 0x25A (3:2), 0x31C (DR), 0x35A (film canister), 0x490
  (flash), 0x706 (L), 0x7BB (exposure comp.), 0x836 (WB), 0x295 (battery).
- (session 23, later) PLAYBACK BADGE TRACE: converter output [r5 + 0xC8] (r5 = 0x1209878)
  is read at 0x160213C and handed to setter 0x15F70BC -> GUI block [0x1209030] (0x9D2450
  here) + 0x164 (stored only when it changes, then notify 0x15F6810); snapshot copies at
  0xF7B4E4 (-> snapshot + 0x84). Confirmed by forcing the converter (hook 0x1602F90,
  0x600 -> 0x200): the DETAIL badge then shows the Velvia "V". The index -> badge drawing
  itself was not found (no reads of the snapshot +0x84 seen); fix deferred (cosmetic).
- SETTINGS PERSISTENCE: bank 0 bytes 0x10..0xCF are loaded from / stored to the settings
  storage as one raw block (0x793704: 0x96FE00 request {bank0, 0xC0, 0x10}; store
  0x7935EC), so bank[0x6F] bits 6..7 and bank[0xA8] travel with the stock settings in
  the same bytes; session 21 saw the page 6 choices land in the saved image.
- HISTOGRAM ROW HIDDEN for the first flash: layout rows (0x1429D94 / 0x1429DF4) now
  04 02 01 03 01 06 01 0A 01 (4 rows) and the SYS child 0x93 removed from page6_children
  (SYS items stay in GUI order). Test lab:f267.py: page 6 shows GRAIN EFFECT, ZEBRA,
  HIGHLIGHT WARNING, INTERVAL TIMER; wrap from page 1 lands on item 39 (INTERVAL), its
  option 1 sets bank[0xA8] = 0x40 in bank and image, 3 x UP = item 36 (GRAIN), a 4th UP
  goes to page 5. Setting storage for bit 5 stays reserved.
- RELEASE CHECK: mod DAT changes NAND blocks 0x7, 0x8, 0xB, 0xC, 0x11, 0x15, 0x17, 0x19,
  0x1B, 0x1C, 0x22..0x26, 0x2A, 0x6B, 0x74 and header bytes 0x208 (version) and
  0x20C..0x20E (checksum); never 0x57..0x59. Back-to-stock 3.84 differs from stock only
  at 0x208. Release folder: out/release/XPro1_mod_3.83 (+ .zip) with README.txt.
  sha256 mod 428320b2..., stock384 bcb280fe..., original 709e26f6... (unchanged).

## Session 24 (Dec 10): SD boot cards for the no-flash test (not sent yet)
- fujimod rebuilt at 7738152 in src_fujimod/fujimod (cargo 1.97, 4 min 43 s).
- STOCK CARD out/sdcards/stock382 (fujimod-sd-card sd-boot-v1-startup xpro1-382
  fw/FPUPDATE.DAT): ffsys.bin (512 B, 7661dadc...), ffboot.bin (860 B, d9a40f35...),
  ffuser.bin (23724032 B, 50905e31...), FPUPDATE.DAT (stock 709e26f6...). ffuser.bin =
  stock RAM image + exactly the six documented edits (0x44D4 lamp default 0xffff0009,
  0x46D0 / 0x46DC / 0x46F8 / 0x486C -> mov r0, #0, 0x770008 = 1). ffboot.bin +0x17C length
  0x16A0000, +0x180 CRC32 0xA6002B16 = zlib.crc32(ffuser.bin).
- MOD CARD out/sdcards/mod383: ffuser.bin = mod/build/ram.bin + the same six edits (none
  overlaps a mod patch), ffboot.bin = stock card's with only +0x180 replaced by the new
  CRC32, ffsys.bin and FPUPDATE.DAT (STOCK 3.82, so the card never offers the mod as an
  update) copied unchanged. sha256: ffboot 249942d7..., ffuser f27790a0...
- mod/build/ram.bin is byte-identical to the RAM image the emulator builds from the mod
  update file (lab:xp1reqB/ram_from_dat.bin), i.e. the image every emulator test ran.
- The emulator boot recipe (analysis/manifest.json) is the card's edits minus the lamp
  word, so the emulator has always booted "preloaded" like the SD card. New check
  (lab:sdcheck/sdboot_check.py): mod RAM image with a STOCK internal flash
  (nand_dat = fw/FPUPDATE.DAT), 3G insns: reaches the first-start SETUP screen, and every
  hook site checked (section-4 0x85A8B0, section-5 0xF38A0C / 0xF28CFC, section-6
  0x1429D48, resident 0x770420, demand entry 0x7701C4, version 0x857A98) still holds the
  mod bytes: nothing is reloaded from the stock flash at run time.
- Order for the camera owner: green LED card (Nov 30) -> stock382 card -> mod383 card. Send the
  cards only after he reports the LED test.
