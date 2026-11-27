import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ["tools/setup-linux.sh", "tools/region-build.sh"]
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
                   "k_patches_GGSEA4", "-DGAME_ID=GGSEA4", "MGS_ALLOW_UNFINISHED_REGION=1"],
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

    r = subprocess.run(["bash", "tools/region-build.sh", "GGSEA4", "--dry-run", "boot"], cwd=ROOT,
                       capture_output=True, text=True, env={**os.environ, "MGS_STEPS": "12345"})
    check("MGS_STEPS=12345 " in r.stdout, "boot overrides an MGS_STEPS the caller set")

for f in failures:
    print("FAIL", f)
print(f"{len(failures)} failure(s)" if failures else "setup scripts ok")
sys.exit(1 if failures else 0)
