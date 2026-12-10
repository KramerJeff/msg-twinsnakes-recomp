import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ["tools/setup-linux.sh", "tools/region-build.sh", "tools/region-config.sh",
           "tools/windows-release/build.sh", "tools/linux-release/build.sh"]
failures = []


def check(cond, what):
    if not cond:
        failures.append(what)


def run(*args):
    return subprocess.run(["bash", *args], cwd=ROOT, capture_output=True, text=True)


for s in SCRIPTS:
    path = ROOT / s
    check(path.is_file(), f"{s} is missing")
    if path.is_file():
        r = run("-n", s)
        check(r.returncode == 0, f"{s} does not parse: {r.stderr.strip()}")

for path in sorted((ROOT / "tools").rglob("*.sh")):
    check(b"\r" not in path.read_bytes(), f"{path.relative_to(ROOT)} has CRLF line endings")

attrs = ROOT / ".gitattributes"
check(attrs.is_file() and "*.sh text eol=lf" in attrs.read_text(), ".gitattributes does not keep *.sh as LF")

if (ROOT / "tools/region-build.sh").is_file():
    r = run("tools/region-build.sh", "--help")
    check(r.returncode == 0 and "usage" in r.stdout.lower(), "region-build.sh --help")

    r = run("tools/region-build.sh", "GALE01", "--dry-run", "generate")
    check(r.returncode != 0, "region-build.sh accepts a game ID with no config")

    expect = {
        "GGSEA4": ["discs/GGSEA4/disc1/files/shared/mgso.rel", "--rel-bss 0x8054A180",
                   "k_patches_GGSEA4", "-DGAME_ID=GGSEA4"],
        "GGSPA4": ["discs/GGSPA4/disc1/files/shared/mgso_pal.rel", "--rel-bss 0x8054A180",
                   "k_patches_GGSPA4", "-DGAME_ID=GGSPA4"],
    }
    for game_id, wants in expect.items():
        r = run("tools/region-build.sh", game_id, "--dry-run", "generate", "module", "boot")
        check(r.returncode == 0, f"{game_id} dry run failed: {r.stderr.strip()}")
        for want in wants:
            check(want in r.stdout, f"{game_id} dry run does not mention {want}")
        # F396: the headless host stops at 40,000,000 steps unless MGS_STEPS
        # is set, which a fast PC reaches before SECS. boot must raise it.
        check("MGS_STEPS=" in r.stdout, f"{game_id} boot does not raise the step ceiling (MGS_STEPS)")
        # Both regions are ready, so boot must not need the override.
        check("MGS_ALLOW_UNFINISHED_REGION" not in r.stdout, f"{game_id} boot still sets MGS_ALLOW_UNFINISHED_REGION")

    r = subprocess.run(["bash", "tools/region-build.sh", "GGSEA4", "--dry-run", "boot"], cwd=ROOT,
                       capture_output=True, text=True, env={**os.environ, "MGS_STEPS": "12345"})
    check("MGS_STEPS=12345 " in r.stdout, "boot overrides an MGS_STEPS the caller set")

    # module links a Linux .so; a Windows-target generate must not reach it.
    r = subprocess.run(["bash", "tools/region-build.sh", "GGSEA4", "--dry-run", "module"], cwd=ROOT,
                       capture_output=True, text=True,
                       env={**os.environ, "DOLRECOMP_LLVM_TARGET": "x86_64-w64-windows-gnu"})
    check(r.returncode != 0 and "windows-release" in r.stderr,
          "region-build.sh module accepts a Windows-target generate")

# The Windows release follows the game ID: the REL from config/<ID>.toml, the
# module's name, -DGAME_ID, the README's release. No ID keeps it PAL.
if (ROOT / "tools/windows-release/build.sh").is_file():
    win = "tools/windows-release/build.sh"
    expect = {
        ("GGSEA4",): ["-DGAME_ID=GGSEA4", "files/shared/mgso.rel", "gGGSEA4_recomp.dll",
                      "North American", "-DREL_BASE=0x7F008000"],
        ("GGSPA4",): ["-DGAME_ID=GGSPA4", "files/shared/mgso_pal.rel", "gGGSPA4_recomp.dll",
                      "European"],
        (): ["-DGAME_ID=GGSPA4", "files/shared/mgso_pal.rel", "gGGSPA4_recomp.dll", "European"],
    }
    for ids, wants in expect.items():
        r = run(win, "--dry-run", "/gen/dol", "/gen/rel", *ids)
        what = ids[0] if ids else "default"
        check(r.returncode == 0, f"windows build {what} dry run failed: {r.stderr.strip()}")
        for want in wants:
            check(want in r.stdout, f"windows build {what} dry run does not mention {want}")
        # Generated output outside the tree is mounted, read-only.
        check("-v /gen/dol:/gen/dol:ro" in r.stdout, f"windows build {what} does not mount the generated code")
    r = run(win, "--dry-run")
    check(r.returncode == 0 and "_recomp.dll" not in r.stdout, "windows build without a module dry run")
    r = run(win, "--dry-run", "/gen/dol", "/gen/rel", "GALE01")
    check(r.returncode != 0, "windows build accepts a game ID with no config")
    r = run(win, "--dry-run", "/gen/dol")
    check(r.returncode != 0, "windows build accepts one generated directory")

if (ROOT / "tools/linux-release/build.sh").is_file():
    text = (ROOT / "tools/linux-release/build.sh").read_text()
    check("gGGSPA4_recomp.so" not in text, "linux release still copies only the PAL module")

for f in failures:
    print("FAIL", f)
print(f"{len(failures)} failure(s)" if failures else "setup scripts ok")
sys.exit(1 if failures else 0)
