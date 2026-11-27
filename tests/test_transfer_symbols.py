import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("transfer_symbols", ROOT / "tools" / "transfer-symbols.py")
transfer_symbols = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transfer_symbols)
transfer = transfer_symbols.transfer

failures = 0


def check(label, condition):
    global failures
    if not condition:
        failures += 1
        print(f"FAIL {label}")


REF = """# a header line that must not be copied
.init 0x80003154 ? gTRKInterruptVectorTable dtk-sig
.text 0x80005000 0x40 alpha dtk-sig
.text 0x80005040 0x88 beta mkdd-align
.text 0x800050C8 0x1C gamma own
.text 0x800050E4 0x120 delta callgraph
.text 0x80005204 0x64 epsilon own
.text 0x80005268 0x0 a_label own
.bss 0x80300000 0x10 some_global own
"""

OURS = {".text": [(0x80005000, 0x40), (0x80005040, 0x88), (0x800050C8, 0x20),
                  (0x800050E8, 0x1C), (0x80005104, 0x120), (0x80005224, 0x64)]}

r = transfer(REF, OURS, [".text"])
lines = r["lines"]
check("header comments are not copied", not any(l.startswith("#") for l in lines))
check("unmoved function keeps its address", ".text 0x80005000 0x40 alpha dtk-sig" in lines)
check("moved function gets the new address", ".text 0x800050E8 0x1C gamma own" in lines)
check("later functions follow the move", ".text 0x80005224 0x64 epsilon own" in lines)
check("origin and size token are kept", ".text 0x80005104 0x120 delta callgraph" in lines)
check("five functions transferred", r["moved"] == 5)
check("zero-size label is skipped, not reported as a miss", r["missed"] == [])
check("unrequested sections are not copied", not any(l.startswith((".bss", ".init")) for l in lines))
check("unrequested sections are counted", r["skipped"] == 3)

REL = """.text 0x000264 0x4C worker_take own
.text 0x0002B0 0x70 worker_set own
.text 0x000320 0x130 read_done own
"""
REL_OURS = {".text": [(0x1FB4, 0x4C), (0x2000, 0x70), (0x2070, 0x130)]}
r = transfer(REL, REL_OURS, [".text"])
check("offset width is kept", ".text 0x001FB4 0x4C worker_take own" in r["lines"])

MISS = """.text 0x80005000 0x40 alpha own
.text 0x80005040 0x88 beta own
.text 0x800050C8 0x1C gone own
.text 0x800050E4 0x120 delta own
"""
MISS_OURS = {".text": [(0x80005000, 0x40), (0x80005040, 0x88), (0x800050C8, 0x18), (0x800050E0, 0x120)]}
r = transfer(MISS, MISS_OURS, [".text"])
check("a function not found is reported", [m[0] for m in r["missed"]] == ["gone", "delta"])
check("a function not found is not written", not any("gone" in l for l in r["lines"]))

if failures:
    print(f"{failures} failure(s)")
    sys.exit(1)
print("transfer-symbols ok")
