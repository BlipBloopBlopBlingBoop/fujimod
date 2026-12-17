#!/usr/bin/env python3
"""Boot the emulator once, then run experiment snippets against that state.

usage: xp1serve.py INSNS [--dir /tmp/xp1req]
Requests are Python files dropped into the request directory (scripts/xp1ask.py does
this). NAME.py runs in a forked child, so the booted state stays untouched (a cheap
snapshot); NAME.commit.py runs in the server itself and advances the shared state.
Output (stdout and errors) goes to NAME.out; the snippet sees `m` (the Machine), `xp1vg`,
`xp1boot`, and helpers from xp1input (press, release, run, shot)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import argparse, contextlib, glob, io, os, sys, time, traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1boot, xp1vg, xp1input


def execute(path, env):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try:
            exec(compile(open(path).read(), path, "exec"), env)
        except Exception:
            traceback.print_exc()
    return buf.getvalue()


def ram_image_from_dat(dat_path, out_path):
    """RAM image = every firmware section of the update file decoded and placed at its
    load address (identical to work/xpro1_382_ram.bin for the stock 3.82 file)."""
    import xp1build
    dat = open(dat_path, "rb").read()
    img = bytearray(0x16A0000)          # size of the X-Pro1 3.82 RAM image
    for r, b in zip(xp1build.REGIONS, xp1build.extract(dat).values()):
        img[r["address"]:r["address"] + len(b)] = b
    open(out_path, "wb").write(img)
    return out_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("insns", type=int)
    ap.add_argument("--dir", default="/tmp/xp1req")
    ap.add_argument("--idrive", action="store_true", help="mount the internal FAT drive stand-in")
    ap.add_argument("--sd", default=None, help="SD card image (sparse; read only, writes kept in memory)")
    ap.add_argument("--lens", default="none", choices=("none", "mixed"),
                    help="lens detect pins: none = body cap (default), mixed = old contact error")
    ap.add_argument("--dat", default=None,
                    help="boot from this update file (RAM image and NAND both built from it), "
                         "e.g. a modded FPUPDATE.DAT; default = stock 3.82")
    ap.add_argument("--old-timers", action="store_true",
                    help="pre-session-19 timer model (ignores the prescaler)")
    ap.add_argument("--no-idle-skip", action="store_true",
                    help="execute the idle loop instead of sleeping idle cores")
    a = ap.parse_args()
    os.makedirs(a.dir, exist_ok=True)
    image = (xp1boot.DEFAULT_IMAGE if hasattr(xp1boot, "DEFAULT_IMAGE")
             else str(xp1paths.RAM))
    nand_dat = xp1boot.DEFAULT_DAT
    if a.dat:
        image = ram_image_from_dat(a.dat, os.path.join(a.dir, "ram_from_dat.bin"))
        nand_dat = a.dat
    m = xp1boot.Machine(image, str(xp1paths.MANIFEST),
                        internal_drive=a.idrive, lens=a.lens, sd_image=a.sd, nand_dat=nand_dat,
                        timer_prescale=not a.old_timers)
    m.dat_path = nand_dat
    m.idle_skip = not a.no_idle_skip
    t = time.time()
    m.run(a.insns, 1000)
    env = {"m": m, "xp1vg": xp1vg, "xp1boot": xp1boot,
           "PROBES": str(xp1paths.PROBES), "WORK": str(xp1paths.WORK), "TOOLS": str(xp1paths.TOOLS)}
    env.update(xp1input.helpers(m))
    open(os.path.join(a.dir, "READY"), "w").write("%d insns in %.0f s\n" % (a.insns, time.time() - t))
    while True:
        reqs = sorted(glob.glob(os.path.join(a.dir, "*.py")))
        if not reqs:
            time.sleep(0.2)
            continue
        for req in reqs:
            out = req[:-3] + ".out"
            if req.endswith(".commit.py"):
                text = execute(req, env)
            else:
                rd, wr = os.pipe()
                pid = os.fork()
                if pid == 0:
                    os.close(rd)
                    text = execute(req, env)
                    os.write(wr, text.encode())
                    os._exit(0)
                os.close(wr)
                chunks = []
                while True:
                    c = os.read(rd, 65536)
                    if not c:
                        break
                    chunks.append(c)
                os.close(rd)
                os.waitpid(pid, 0)
                text = b"".join(chunks).decode(errors="replace")
            os.remove(req)
            tmp = out + ".tmp"
            open(tmp, "w").write(text)
            os.rename(tmp, out)


if __name__ == "__main__":
    main()
