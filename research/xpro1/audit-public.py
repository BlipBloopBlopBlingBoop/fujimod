#!/usr/bin/env python3
"""Check research/xpro1 before publication: only our own source text, no private paths or
credentials, no Fujifilm data and nothing generated from it. work/ (the reader's own
firmware and everything derived from it) is never scanned and must stay ignored."""
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOWED = {".py", ".md", ".json", ".c", ".h", ".S", ".ld", ".txt"}
ALLOWED_NAMES = {"LICENSE", ".gitignore"}
# generated from the reader's firmware by mod/looks.py, mod/messages.py, mod/icons.py
FIRMWARE_DERIVED = {"icons_gvff.c", "msg_new.h", "film_tables.h", "film_tables.h.json",
                    "messages_en.json", "filmsims_stock.json", "disasm.txt"}
PATTERNS = {
    "absolute personal directory": r"""(?:^|[\s"'=(])/(?:home|Users|root)/[^\s"')]+""",
    "Windows personal directory": r"[A-Za-z]:\\(?:Users|Documents and Settings)\\",
    "private key": r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})",
    "Slack token": r"\bxox[baprs]-[A-Za-z0-9-]{20,}",
    "email address": r"\b[A-Za-z0-9._%+-]+@(?!users\.noreply\.github\.com)[A-Za-z0-9.-]+\.[a-z]{2,}\b",
}
HEX = re.compile(r"^[0-9A-Fa-f]+$")


def source_files():
    return sorted(p for p in HERE.rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts
                  and p.relative_to(HERE).parts[0] != "work")


def inspect():
    files, failures = {}, []
    for path in source_files():
        name = path.relative_to(HERE).as_posix()
        raw = path.read_bytes()
        if path.name in FIRMWARE_DERIVED:
            failures.append((name, "file generated from Fujifilm firmware"))
            continue
        if (path.suffix not in ALLOWED and path.name not in ALLOWED_NAMES) or b"\0" in raw \
                or len(raw) > 1048576:
            failures.append((name, "unexpected file type, binary data or oversized file"))
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            failures.append((name, "not UTF-8 source text"))
            continue
        for description, pattern in PATTERNS.items():
            if re.search(pattern, text, re.M):
                failures.append((name, description))
        if path.suffix == ".json":
            def visit(v):
                if isinstance(v, dict):
                    for x in v.values():
                        visit(x)
                elif isinstance(v, list):
                    if len(v) > 128 and all(isinstance(x, int) and 0 <= x <= 255 for x in v):
                        failures.append((name, "binary array over 128 bytes in JSON"))
                    for x in v:
                        visit(x)
                elif isinstance(v, str) and len(v) > 256 and HEX.match(v):
                    failures.append((name, "hex data over 128 bytes in JSON"))
            visit(json.loads(text))
        files[name] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    ignore = (HERE / ".gitignore").read_text().split() if (HERE / ".gitignore").exists() else []
    if "work/" not in ignore:
        failures.append((".gitignore", "work/ must be ignored"))
    return files, failures


def main():
    files, failures = inspect()
    if failures:
        for name, reason in failures:
            print("FAIL", name + ":", reason)
        sys.exit(1)
    print("PASS publication audit: %d source files; no Fujifilm data, private paths, "
          "credentials or binary files" % len(files))


if __name__ == "__main__":
    main()
