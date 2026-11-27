#!/usr/bin/env python3
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
SYMBOLS = CONFIG / "symbols"
GAME_ID = re.compile(r"^[A-Z0-9]{6}$")
REL_PATH = re.compile(r'^\[executables\.rel\][^\[]*?^path\s*=\s*"([^"]+)"', re.M | re.S)
FLAT = re.compile(r"""config/symbols(?:/(?![A-Z0-9]{6}\b|<|%s[/"']|\{[^}]*\}[/"'])[A-Za-z0-9_%{*]|['"])""")
SCANNED = ("host", "runtime", "game", "tools", "tests")
SUFFIXES = {".c", ".h", ".py", ".sh", ".txt", ".cmake", ".toml"}


def regions():
    return sorted(p for p in CONFIG.glob("*.toml") if GAME_ID.match(p.stem))


def check_region(toml):
    problems = []
    game = toml.stem
    folder = SYMBOLS / game
    if not folder.is_dir():
        return [f"{game}: no folder {folder.relative_to(ROOT)}"]
    if not (folder / "main.dol.symbols.txt").is_file():
        problems.append(f"{game}: no main.dol.symbols.txt in {folder.relative_to(ROOT)}")
    rel = REL_PATH.search(toml.read_text(encoding="utf-8"))
    if not rel:
        problems.append(f"{game}: {toml.name} names no [executables.rel] path")
    else:
        name = Path(rel.group(1)).name
        if not (folder / f"{name}.symbols.txt").is_file():
            problems.append(f"{game}: no {name}.symbols.txt in {folder.relative_to(ROOT)}")
    return problems


def check_flat_files():
    return [f"region data outside a region folder: {p.relative_to(ROOT)}"
            for p in sorted(SYMBOLS.glob("*.txt"))]


def check_flat_references():
    me = Path(__file__).resolve()
    problems = []
    for top in SCANNED:
        for path in sorted((ROOT / top).rglob("*")):
            if not path.is_file() or path.suffix not in SUFFIXES and path.name != "CMakeLists.txt":
                continue
            if path.resolve() == me:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for number, line in enumerate(text.splitlines(), 1):
                if FLAT.search(line):
                    problems.append(f"{path.relative_to(ROOT)}:{number}: flat symbols path: {line.strip()}")
    return problems


def main():
    found = regions()
    problems = [] if found else ["no config/<GAMEID>.toml found"]
    for toml in found:
        problems += check_region(toml)
    problems += check_flat_files()
    problems += check_flat_references()
    for p in problems:
        print(p)
    if problems:
        print(f"{len(problems)} region layout problem(s)")
        return 1
    print(f"region layout ok: {', '.join(t.stem for t in found)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
