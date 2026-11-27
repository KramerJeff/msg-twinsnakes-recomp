#!/usr/bin/env python3
import argparse
import importlib.util
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("align_regions", HERE / "align-regions.py")
align_regions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(align_regions)

HEX = re.compile(r"^0x[0-9A-Fa-f]+$")


def parse(ref_text):
    entries = []
    for line in ref_text.splitlines():
        f = line.split()
        if len(f) < 5 or line.lstrip().startswith("#") or not HEX.match(f[1]):
            continue
        entries.append({"section": f[0], "addr_token": f[1], "addr": int(f[1], 16),
                        "size_token": f[2], "name": f[3], "origin": " ".join(f[4:])})
    return entries


def usable(entry, sections):
    return (entry["section"] in sections and HEX.match(entry["size_token"])
            and int(entry["size_token"], 16) > 0)


def transfer(ref_text, ours, sections):
    entries = parse(ref_text)
    lines, missed, moved = [], [], 0
    skipped = sum(1 for e in entries if not usable(e, sections))
    for section in sections:
        picked = [e for e in entries if e["section"] == section and usable(e, sections)]
        ref = sorted((e["addr"], int(e["size_token"], 16), i) for i, e in enumerate(picked))
        r = align_regions.align(ref, ours.get(section, []))
        new_addr = {i: a for i, _, a, _ in r["matched"]}
        for _, _, i in ref:
            e = picked[i]
            if i not in new_addr:
                missed.append((e["name"], e["addr"], e["size_token"]))
                continue
            width = len(e["addr_token"]) - 2
            lines.append(f"{section} 0x{new_addr[i]:0{width}X} {e['size_token']} {e['name']} {e['origin']}")
            moved += 1
    return {"lines": lines, "moved": moved, "missed": missed, "skipped": skipped}


def load_ours(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        m = align_regions.DTK_LINE.match(line)
        if m:
            out.setdefault(m.group(2), set()).add((int(m.group(3), 16), int(m.group(4), 16)))
    return {s: sorted(v) for s, v in out.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True)
    ap.add_argument("--ours", required=True)
    ap.add_argument("--sections", default=".init,.text")
    ap.add_argument("--header", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    r = transfer(open(a.ref, encoding="utf-8").read(), load_ours(a.ours), a.sections.split(","))
    header = open(a.header, encoding="utf-8").read().rstrip("\n")
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(header + "\n\n" + "\n".join(r["lines"]) + "\n")
    print(f"transferred {r['moved']}, not found {len(r['missed'])}, not attempted {r['skipped']}")
    for name, addr, size in r["missed"]:
        print(f"  not found: {name} {addr:#x} size {size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
