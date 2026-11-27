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


# ---- data symbols and labels (F389 did not attempt them) -------------------
#
# Size alignment cannot place data: most objects are 4 bytes, so a size says
# nothing. Two rules, each tied to the code that uses the symbol:
#
#   name     the reference name came from dtk's signatures ("dtk-sig"), and
#            dtk, run on OUR binary, names exactly one symbol that way in the
#            same section, of the same size. dtk names data from the
#            relocations of the functions its signatures match, so this is
#            the referencing instruction speaking, in our own copy. A name
#            dtk gives more than once (a file-local static) is paired in
#            address order only when both sides have the same count and every
#            pair moved by the delta of the nearest uniquely named neighbour.
#   bracket  any other origin: the nearest name-placed symbols before and
#            after it in its section moved by the same delta, our binary has
#            an object of the same size at the moved address, and code in our
#            binary references it. The referencing functions are reported, to
#            be checked against what the reference map says uses it.
#
# Anything else is not placed and is reported with the reason.

OURS_ANY = re.compile(r"^(\S+) = (\.\w+):0x([0-9A-Fa-f]+);\s*//(.*)$")
FN_SECTIONS = (".init", ".text")


def load_ours_all(path):
    out = []
    for line in open(path, encoding="utf-8"):
        m = OURS_ANY.match(line)
        if not m:
            continue
        size = re.search(r"\bsize:0x([0-9A-Fa-f]+)", m.group(4))
        out.append({"name": m.group(1), "section": m.group(2), "addr": int(m.group(3), 16),
                    "size": int(size.group(1), 16) if size else None})
    return out


def load_refs(asm_dir, ours_all):
    """symbol address -> set of function addresses whose code names it."""
    if not asm_dir:
        return None
    by_name = {}
    for s in ours_all:
        by_name.setdefault(s["name"], []).append(s["addr"])
    refs = {}
    fn = None
    for path in sorted(Path(asm_dir).glob("*.s")):
        for line in open(path, encoding="utf-8", errors="replace"):
            if line.startswith(".fn "):
                addrs = by_name.get(line[4:].split(",")[0].strip())
                fn = addrs[0] if addrs and len(addrs) == 1 else None
            elif line.startswith(".endfn"):
                fn = None
            elif fn is not None and "@" in line:
                for sym in re.findall(r"([\w$.]+)@(?:ha|h|l|sda21)\b", line):
                    addrs = by_name.get(sym, [])
                    if len(addrs) == 1:
                        refs.setdefault(addrs[0], set()).add(fn)
    return refs


def sized(token):
    return int(token, 16) if HEX.match(token) else None


def transfer_data(ref_text, ours_all, refs=None, fn_names=None):
    entries = [e for e in parse(ref_text)
               if not (e["section"] in FN_SECTIONS and usable(e, FN_SECTIONS))]
    ours_by = {}
    for s in ours_all:
        ours_by.setdefault((s["section"], s["name"]), []).append(s)
    ours_at = {(s["section"], s["addr"]): s for s in ours_all if s["size"]}
    ref_count = {}
    for e in entries:
        ref_count[(e["section"], e["name"])] = ref_count.get((e["section"], e["name"]), 0) + 1

    placed, missed, dup = {}, [], []
    for i, e in enumerate(entries):
        if not e["origin"].startswith("dtk-sig"):
            continue
        cands = ours_by.get((e["section"], e["name"]), [])
        size = sized(e["size_token"])
        if not cands:
            missed.append((e, "name: not named in our binary"))
        elif len(cands) == 1 and ref_count[(e["section"], e["name"])] == 1:
            c = cands[0]
            if size and c["size"] is not None and c["size"] != size:
                missed.append((e, f"name: our size 0x{c['size']:X} differs"))
            else:
                placed[i] = (c["addr"], "name")
        else:
            dup.append(i)

    # Neighbours by ADDRESS within the section; the map's own order is by topic.
    order = sorted(range(len(entries)), key=lambda k: (entries[k]["section"], entries[k]["addr"]))
    rank = {k: n for n, k in enumerate(order)}

    def delta_near(i, step):
        n = rank[i] + step
        while 0 <= n < len(order):
            j = order[n]
            if entries[j]["section"] != entries[i]["section"]:
                return None
            if j in placed and placed[j][1] == "name":
                return placed[j][0] - entries[j]["addr"]
            n += step
        return None

    # file-local statics with one name: pair in order, check each pair's move.
    groups = {}
    for i in dup:
        groups.setdefault((entries[i]["section"], entries[i]["name"]), []).append(i)
    for key, idx in groups.items():
        cands = sorted(ours_by.get(key, []), key=lambda s: s["addr"])
        if len(cands) != len(idx):
            for i in idx:
                missed.append((entries[i], f"name: {len(idx)} here, {len(cands)} in ours"))
            continue
        for i, c in zip(sorted(idx, key=lambda k: entries[k]["addr"]), cands):
            d = c["addr"] - entries[i]["addr"]
            if d in (delta_near(i, -1), delta_near(i, 1)):
                placed[i] = (c["addr"], "name, in order")
            else:
                missed.append((entries[i], "name: repeated, and its move matches no neighbour"))

    for i, e in enumerate(entries):
        if e["origin"].startswith("dtk-sig") or i in placed:
            continue
        lo, hi = delta_near(i, -1), delta_near(i, 1)
        if lo is None or hi is None or lo != hi:
            missed.append((e, "bracket: neighbours missing or moved differently"))
            continue
        addr = e["addr"] + lo
        obj = ours_at.get((e["section"], addr))
        size = sized(e["size_token"])
        # dtk sizes an unnamed label (lbl_...) to the next label it knows of,
        # so for those the size is a bound, not a measurement.
        inferred = obj and obj["name"].startswith("lbl_")
        if not obj or (size and obj["size"] != size and not (inferred and obj["size"] >= size)):
            missed.append((e, f"bracket: no object of size {e['size_token']} at 0x{addr:08X}"))
            continue
        users = sorted((refs or {}).get(addr, ()))
        if refs is not None and not users:
            missed.append((e, f"bracket: nothing references 0x{addr:08X}"))
            continue
        placed[i] = (addr, "bracket", users)

    lines, report = [], []
    for i, e in enumerate(entries):
        if i not in placed:
            continue
        p = placed[i]
        width = len(e["addr_token"]) - 2
        lines.append(f"{e['section']} 0x{p[0]:0{width}X} {e['size_token']} {e['name']} {e['origin']}")
        if p[1] == "bracket":
            names = [(fn_names or {}).get(u, f"0x{u:08X}") for u in p[2]]
            report.append(f"  bracket: {e['name']} 0x{e['addr']:08X} -> 0x{p[0]:08X}, "
                          f"referenced by {', '.join(names) if names else '(refs not read)'}")
    return {"lines": lines, "placed": len(placed), "missed": missed, "report": report,
            "by_rule": {r: sum(1 for p in placed.values() if p[1] == r)
                        for r in ("name", "name, in order", "bracket")}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True)
    ap.add_argument("--ours", required=True)
    ap.add_argument("--sections", default=".init,.text")
    ap.add_argument("--header", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--data", action="store_true",
                    help="also place data symbols and labels (see transfer_data)")
    ap.add_argument("--ours-asm", help="dtk asm folder for our binary, for the bracket rule's references")
    a = ap.parse_args()

    ref_text = open(a.ref, encoding="utf-8").read()
    r = transfer(ref_text, load_ours(a.ours), a.sections.split(","))
    lines = r["lines"]
    if a.data:
        ours_all = load_ours_all(a.ours)
        fn_names = {}
        for line in lines:
            f = line.split()
            fn_names.setdefault(int(f[1], 16), f[3])
        d = transfer_data(ref_text, ours_all, load_refs(a.ours_asm, ours_all), fn_names)
        lines = lines + d["lines"]
    header = open(a.header, encoding="utf-8").read().rstrip("\n")
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(header + "\n\n" + "\n".join(lines) + "\n")
    print(f"transferred {r['moved']}, not found {len(r['missed'])}, not attempted {r['skipped']}")
    for name, addr, size in r["missed"]:
        print(f"  not found: {name} {addr:#x} size {size}")
    if a.data:
        print(f"data and labels: placed {d['placed']} {d['by_rule']}, not placed {len(d['missed'])}")
        for line in d["report"]:
            print(line)
        for e, why in d["missed"]:
            print(f"  not placed: {e['section']} {e['name']} 0x{e['addr']:08X} - {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
