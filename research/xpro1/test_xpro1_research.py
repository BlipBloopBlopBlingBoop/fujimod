"""Checks that need no Fujifilm file: publication audit, patch list sanity, paths, and that
every script compiles."""
import importlib.util
import json
import py_compile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGE_SIZE = 0x16A0000
# words an SD startup card changes in the loader; a mod patch must never touch them
SD_BOOT_WORDS = {0x44D4, 0x46D0, 0x46DC, 0x46F8, 0x486C, 0x770008}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PublicationAudit(unittest.TestCase):
    def test_audit_passes(self):
        audit = load("audit_public", HERE / "audit-public.py")
        files, failures = audit.inspect()
        self.assertEqual(failures, [])
        self.assertIn("README.md", files)


class HookList(unittest.TestCase):
    def setUp(self):
        self.hooks = json.load(open(HERE / "mod" / "hooks.json"))

    def sites(self):
        for kind, entries in self.hooks.items():
            for e in entries:
                for key in ("site", "addr", "movw", "movt"):
                    if key in e:
                        yield kind, int(e[key], 16), e

    def test_every_patch_is_described(self):
        for kind, entries in self.hooks.items():
            for e in entries:
                self.assertTrue(e.get("what"), (kind, e))

    def test_sites_inside_the_image_and_away_from_sd_boot_words(self):
        for kind, addr, e in self.sites():
            self.assertLess(addr, IMAGE_SIZE, (kind, e))
            self.assertNotIn(addr & ~3, SD_BOOT_WORDS, (kind, e))

    def test_expected_stock_bytes_are_short(self):
        for kind, entries in self.hooks.items():
            for e in entries:
                for key in ("expect", "new"):
                    v = e.get(key)
                    if isinstance(v, str) and v and all(c in "0123456789abcdefABCDEF" for c in v):
                        self.assertLessEqual(len(v) // 2, 128, (kind, e.get("what")))

    def test_branch_and_instruction_patches_are_one_word(self):
        for e in self.hooks["branches"] + self.hooks["insns"]:
            self.assertEqual(len(e["expect"]), 8, e)


class Paths(unittest.TestCase):
    def test_work_folder_is_inside_and_ignored(self):
        paths = load("xp1paths", HERE / "tools" / "xp1paths.py")
        self.assertEqual(paths.ROOT, HERE)
        self.assertEqual(paths.WORK.parent, HERE)
        self.assertIn("work/", (HERE / ".gitignore").read_text().split())
        for p in (paths.DAT, paths.RAM, paths.MESSAGES, paths.FILMSIMS, paths.BUILD):
            self.assertTrue(p.is_relative_to(paths.WORK), p)


class Sources(unittest.TestCase):
    def test_python_compiles(self):
        for path in sorted(HERE.rglob("*.py")):
            if "work" in path.relative_to(HERE).parts:
                continue
            py_compile.compile(str(path), doraise=True)


if __name__ == "__main__":
    unittest.main()
