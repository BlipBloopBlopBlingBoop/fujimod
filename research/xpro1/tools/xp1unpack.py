#!/usr/bin/env python3
"""Verifying unpacker for Fujifilm X-Pro1 3.82 FPUPDATE.DAT.

Reads the update file (never modifies it), checks every region against the
hashes fujimod publishes for xpro1-382, and writes a flat RAM image of the
firmware as the loader would place it. Nothing here talks to a camera.

usage: xp1unpack.py FPUPDATE.DAT recipes.generated.json fflz_sections.py OUTDIR
"""
import hashlib
import importlib.util
import json
import os
import struct
import sys


def find_recipe(path, firmware_id):
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("firmware_id") == firmware_id and "plan" in o:
                found.append(o)
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(json.load(open(path)))
    return found[0]


def main():
    dat_path, recipes, fflz_path, out = sys.argv[1:5]
    raw = open(dat_path, "rb").read()
    inv = bytes(b ^ 0xFF for b in raw)
    rec = find_recipe(recipes, "xpro1-382")
    if hashlib.sha256(raw).hexdigest() != rec["source_sha256"]:
        sys.exit("input is not the catalogued X-Pro1 3.82 update file")

    spec = importlib.util.spec_from_file_location("fflz_sections", fflz_path)
    fflz = importlib.util.module_from_spec(spec)
    sys.modules["fflz_sections"] = fflz
    spec.loader.exec_module(fflz)

    plan = rec["plan"]
    img = bytearray(plan["size"])
    ok = True
    manifest = []
    for reg in plan["regions"]:
        s = reg["source"]
        data = None
        for view, vname in ((raw, "raw"), (inv, "inv")):
            blob = view[s["dat_offset"]:s["dat_offset"] + s["size"]]
            if s["compression"] == "raw":
                cand = blob
            else:
                unpacked, packed = struct.unpack_from("<2I", blob, 0)
                try:
                    cand = fflz.decode_tokens(blob[20:packed], unpacked)
                except Exception:
                    cand = b""
            if hashlib.sha256(cand).hexdigest() == s["sha256"]:
                data = cand
                break
        if data is None:
            print("FAIL", reg["name"])
            ok = False
            continue
        print(f"ok  {reg['name']:14s} {s['compression']:8s} view={vname} "
              f"addr={reg['address']:#010x} size={len(data):#x}")
        img[reg["address"]:reg["address"] + len(data)] = data
        manifest.append({"name": reg["name"], "address": reg["address"],
                         "size": len(data), "view": vname,
                         "compression": s["compression"], "sha256": s["sha256"]})

    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "xpro1_382_ram.bin"), "wb").write(img)
    digest = hashlib.sha256(img).hexdigest()
    json.dump({"ram_sha256": digest, "regions": manifest,
               "recipe_edits": plan.get("edits", [])},
              open(os.path.join(out, "manifest.json"), "w"), indent=1)
    print("RAM image sha256", digest, "ALL OK" if ok else "ERRORS")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
