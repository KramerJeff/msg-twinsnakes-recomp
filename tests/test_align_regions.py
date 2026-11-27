import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("align_regions", ROOT / "tools" / "align-regions.py")
align_regions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(align_regions)
align = align_regions.align

failures = 0


def check(label, condition):
    global failures
    if not condition:
        failures += 1
        print(f"FAIL {label}")


def layout(sizes, base=0x80005000):
    out, addr = [], base
    for size in sizes:
        out.append((addr, size))
        addr += size
    return out


def named(funcs):
    return [(a, s, f"f{i}") for i, (a, s) in enumerate(funcs)]


SIZES = [0x40, 0x88, 0x1C, 0x120, 0x64, 0x30, 0x2C0, 0x48, 0x90, 0x14]

pal = layout(SIZES)
r = align(named(pal), pal)
check("identical: every function matched", len(r["matched"]) == len(SIZES))
check("identical: one run at delta 0", r["runs"] == [(0, len(SIZES))])

us = layout(SIZES[:4] + [0x50] + SIZES[4:])
r = align(named(pal), us)
check("insertion: every function matched", len(r["matched"]) == len(SIZES))
check("insertion: two runs", r["runs"] == [(0, 4), (0x50, 6)])

us_sizes = list(SIZES)
us_sizes[5] = 0x34
us = layout(us_sizes)
r = align(named(pal), us)
check("resized: resized function unmatched", [n for n, *_ in r["unmatched"]] == ["f5"])
check("resized: rest matched", len(r["matched"]) == len(SIZES) - 1)
check("resized: later functions shift by 4", r["matched"][-1][3] == 4)

us = layout([0x40, 0x88, 0x1C, 0x120, 0x64, 0x30, 0x2C0, 0x48, 0x90, 0x14], base=0x80006000)
r = align(named(pal), us)
check("whole shift: every function matched", len(r["matched"]) == len(SIZES))
check("whole shift: one run at +0x1000", r["runs"] == [(0x1000, len(SIZES))])

decoy_pal = layout([0x40, 0x88, 0x1C, 0x120])
decoy_us = layout([0x40, 0x88, 0x10, 0x1C, 0x200, 0x300])
r = align(named(decoy_pal), decoy_us)
check("unconfirmed: lone same-size decoy is not taken", "f3" in [n for n, *_ in r["unmatched"]])

tail_pal = layout([0x40, 0x88, 0x1C, 0x120])
tail_us = layout([0x40, 0x88, 0x1C, 0x60, 0x120])
r = align(named(tail_pal), tail_us)
check("last function: a move with nothing after it to confirm is not taken",
      [n for n, *_ in r["unmatched"]] == ["f3"])

if failures:
    print(f"{failures} failure(s)")
    sys.exit(1)
print("align-regions ok")
