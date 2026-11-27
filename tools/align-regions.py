#!/usr/bin/env python3
import argparse
import bisect
import re
import sys
from collections import Counter

WINDOW = 0x40000
CONFIRM = 2
DTK_LINE = re.compile(
    r"^(\S+) = (\.\w+):0x([0-9A-Fa-f]+);.*\btype:function\b.*\bsize:0x([0-9A-Fa-f]+)")


def load_ref(path, section):
    out = []
    for line in open(path, encoding="utf-8"):
        f = line.split()
        if len(f) < 4 or f[0] != section or not f[1].startswith("0x") or f[2] == "?":
            continue
        out.append((int(f[1], 16), int(f[2], 16), f[3]))
    return sorted(out)


def load_dtk(path, section):
    out = []
    for line in open(path, encoding="utf-8"):
        m = DTK_LINE.match(line)
        if m and m.group(2) == section:
            out.append((int(m.group(3), 16), int(m.group(4), 16)))
    return sorted(set(out))


def align(ref, ours, window=WINDOW, confirm=CONFIRM):
    ours = sorted(ours)
    addrs = [a for a, _ in ours]
    size_at = dict(ours)

    def fits(i, delta):
        a, s, _ = ref[i]
        return size_at.get(a + delta) == s

    def confirmed(i, delta):
        following = ref[i + 1:i + 1 + confirm]
        return bool(following) and all(size_at.get(a + delta) == s for a, s, _ in following)

    matched, unmatched = [], []
    delta = 0
    for i, (addr, size, name) in enumerate(ref):
        if fits(i, delta):
            matched.append((name, addr, addr + delta, delta))
            continue
        target = addr + delta
        lo = bisect.bisect_left(addrs, target - window)
        hi = bisect.bisect_right(addrs, target + window)
        candidates = sorted((abs(a - target), a) for a, s in ours[lo:hi] if s == size)
        for _, a in candidates:
            if confirmed(i, a - addr):
                delta = a - addr
                matched.append((name, addr, a, delta))
                break
        else:
            unmatched.append((name, addr, size))

    runs = []
    for _, _, _, d in matched:
        if runs and runs[-1][0] == d:
            runs[-1] = (d, runs[-1][1] + 1)
        else:
            runs.append((d, 1))
    return {"matched": matched, "unmatched": unmatched, "runs": runs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True)
    ap.add_argument("--ours", required=True)
    ap.add_argument("--section", default=".text")
    ap.add_argument("--ref-base", type=lambda v: int(v, 0), default=0)
    ap.add_argument("--out")
    a = ap.parse_args()

    ref = [(addr + a.ref_base, size, name) for addr, size, name in load_ref(a.ref, a.section)]
    ours = load_dtk(a.ours, a.section)
    r = align(ref, ours)
    m, u = r["matched"], r["unmatched"]
    print(f"reference functions with a size: {len(ref)}")
    print(f"functions found in ours:         {len(ours)}")
    print(f"matched:   {len(m)} ({100.0 * len(m) / max(len(ref), 1):.1f}%)")
    print(f"unmatched: {len(u)}")
    print(f"offset runs: {len(r['runs'])}")
    for d, n in Counter(d for *_, d in m).most_common(8):
        print(f"  offset {d:+#x}: {n} functions")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            for name, ra, oa, d in m:
                f.write(f"match {ra:#010x} {oa:#010x} {d:+#x} {name}\n")
            for name, ra, s in u:
                f.write(f"miss  {ra:#010x} size {s:#x} {name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
