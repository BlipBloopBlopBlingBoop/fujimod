"""Where the X-Pro1 research tools find their inputs.

Everything is relative to this folder. The reader's own Fujifilm files, and everything
derived from them, live in research/xpro1/work/, which git ignores: the 3.82 update file
(FPUPDATE.DAT), the RAM image decoded from it, message and film data exported from it in
the emulator, disassembly listings, card images and build outputs. None of them is part
of the repository."""
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent                 # research/xpro1
REPO = ROOT.parent.parent           # the FujiMod checkout (catalog/recovery/recipes.generated.json)
WORK = ROOT / "work"
PROBES = ROOT / "probes"
MOD = ROOT / "mod"
DATA = ROOT / "data"
MANIFEST = DATA / "manifest.json"   # emulator boot recipe (our own edits, no firmware bytes)
DAT = WORK / "FPUPDATE.DAT"         # the reader's own X-Pro1 3.82 update file
RAM = WORK / "xpro1_382_ram.bin"    # RAM image decoded from it
MESSAGES = WORK / "messages_en.json"
FILMSIMS = WORK / "filmsims_stock.json"
BUILD = WORK / "build"
GEN = BUILD / "gen"                 # generated sources that carry data from the firmware

DAT_SIZE = 38274200
DAT_SHA256 = "709e26f6dd77e922660010628fb20937b269be871b188b8810eb2cb4d5d33236"
# The 3.83 mod update this folder rebuilds (clang/ld.lld 18, Linux x86-64; see REPRODUCING.md)
MOD_383_SHA256 = "428320b21ad540d669a89748b7d19bf5a2ca756738db87cd8bc1f5a2af38ac52"
