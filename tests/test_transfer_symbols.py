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

# ---- data symbols and labels (--data) ---------------------------------------
transfer_data = transfer_symbols.transfer_data
DREF = """.text 0x80005000 0x40 alpha dtk-sig
.text 0x80005010 ? a_label dtk-sig
.sbss 0x80300000 0x4 first dtk-sig
.sbss 0x80300010 0x4 mine own
.sbss 0x80300020 0x4 last dtk-sig
.sbss 0x80300030 0x4 lonely own
.data 0x80200000 0x10 Info dtk-sig
.data 0x80200100 0x10 Info dtk-sig
.data 0x80200200 0x8 anchor dtk-sig
.data 0x80200300 0x8 wrongsize dtk-sig
.bss 0x80400000 0x4 lo dtk-sig
.bss 0x80400100 0x20 split own
.bss 0x80400200 0x4 hi dtk-sig
.bss 0x80400300 0x4 gone dtk-sig
"""
DOURS = [
    {"name": "a_label", "section": ".text", "addr": 0x80005A9C, "size": None},
    {"name": "first", "section": ".sbss", "addr": 0x80300440, "size": 4},
    {"name": "lbl_80300450", "section": ".sbss", "addr": 0x80300450, "size": 8},
    {"name": "last", "section": ".sbss", "addr": 0x80300460, "size": 4},
    {"name": "lbl_80300470", "section": ".sbss", "addr": 0x80300470, "size": 4},
    {"name": "Info", "section": ".data", "addr": 0x802002C8, "size": 0x10},
    {"name": "Info", "section": ".data", "addr": 0x802003C8, "size": 0x10},
    {"name": "anchor", "section": ".data", "addr": 0x802002C8 + 0x100 + 0x100, "size": 8},
    {"name": "wrongsize", "section": ".data", "addr": 0x802005C8, "size": 0xC},
    {"name": "lo", "section": ".bss", "addr": 0x80401F00, "size": 4},
    {"name": "lbl_80402000", "section": ".bss", "addr": 0x80402000, "size": 0x20},
    {"name": "hi", "section": ".bss", "addr": 0x80400640, "size": 4},
]
d = transfer_data(DREF, DOURS, refs={0x80300450: {0x80006000}, 0x80402000: {0x80006000}},
                  fn_names={0x80006000: "user"})
dl = d["lines"]
reasons = {e["name"]: why for e, why in d["missed"]}
check("sized functions are left to the function transfer", not any(" alpha " in l for l in dl))
check("a label moves by its dtk name", ".text 0x80005A9C ? a_label dtk-sig" in dl)
check("data moves by its dtk name", ".sbss 0x80300440 0x4 first dtk-sig" in dl)
check("a name-placed symbol keeps size and origin", ".sbss 0x80300460 0x4 last dtk-sig" in dl)
check("bracketed own symbol with a reference is placed", ".sbss 0x80300450 0x4 mine own" in dl)
check("its referencing function is reported", any("mine" in l and "user" in l for l in d["report"]))
check("an own symbol with nothing name-placed after it stays out",
      reasons.get("lonely", "").startswith("bracket"))
check("a repeated local name is paired in order",
      ".data 0x802002C8 0x10 Info dtk-sig" in dl and ".data 0x802003C8 0x10 Info dtk-sig" in dl)
check("a size that disagrees stays out", "size" in reasons.get("wrongsize", ""))
check("a name dtk does not give stays out", "not named" in reasons.get("gone", ""))
check("a bracket whose two sides moved differently stays out",
      "moved differently" in reasons.get("split", ""))
d2 = transfer_data(DREF, DOURS, refs={}, fn_names={})
check("a bracketed symbol nothing references stays out",
      "nothing references" in {e["name"]: w for e, w in d2["missed"]}.get("mine", ""))

if failures:
    print(f"{failures} failure(s)")
    sys.exit(1)
print("transfer-symbols ok")
