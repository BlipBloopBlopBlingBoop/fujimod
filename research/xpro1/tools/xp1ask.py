#!/usr/bin/env python3
"""Send a snippet to xp1serve.py and print its output.
usage: xp1ask.py [--commit] [--dir D] [--timeout S] FILE|-  (snippet from a file or stdin)"""
import argparse, os, sys, time
ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("--commit", action="store_true")
ap.add_argument("--dir", default="/tmp/xp1req"); ap.add_argument("--timeout", type=float, default=560)
a = ap.parse_args()
code = sys.stdin.read() if a.src == "-" else open(a.src).read()
name = "%d_%d" % (time.time() * 1000, os.getpid()) + (".commit" if a.commit else "")
tmp = os.path.join(a.dir, name + ".tmp")
open(tmp, "w").write(code)
os.rename(tmp, os.path.join(a.dir, name + ".py"))
out = os.path.join(a.dir, name + ".out")
t = time.time()
while not os.path.exists(out):
    if time.time() - t > a.timeout:
        sys.exit("timeout waiting for " + out)
    time.sleep(0.5)
print(open(out).read(), end="")
os.remove(out)
