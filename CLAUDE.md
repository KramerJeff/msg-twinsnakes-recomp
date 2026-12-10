# CLAUDE.md: working on the Twin Snakes native port

This is a static recompilation of Metal Gear Solid: The Twin Snakes (GameCube,
PAL `GGSPA4`) into native Windows and Linux builds. DolRecomp translates the
game's PowerPC code to C, and a runtime written for this project reimplements
the GameCube SDK on SDL3 (GPU API, Vulkan).

This fork continues upstream `alphanu1/msg-twinsnakes-recomp`, which stopped
at commit "The engine calls the SDK directly" on 2026-09-26. Upstream's own
CLAUDE.md was git-ignored and never published. This file rebuilds it from what
the committed documents say about it.

---

## Read first, every session

The documents are large. Do not load them whole.

1. **`HANDOFF.md`, from the first `## STATE` to `## Findings` only**
   (`grep -n "^## " HANDOFF.md` for line numbers; they drift). The newest
   STATE section is the current state: "2026-11-27" (US discs), then
   "2026-09-25" for the open rendering and pacing problems. "NEXT, IN ORDER"
   is the older plan, mostly done. "WHAT NOT TO RE-PROPOSE" lists approaches
   that were tried, measured and rejected. **Read all of it before proposing
   anything.**
2. **`MILESTONES.md`, the status table at the top (lines ~18-52)**, then the
   checklist for the phase you are working in.
3. **`twin-snakes-native-port-design.md`**: the architecture. It is binding
   (rule 12).
4. **The findings (`HANDOFF.md` from `## Findings`)**: search them, do not
   read them. Use `grep -n "### F<n> "` for a number, and grep a symbol,
   address or env var to find what is already known about it. New findings
   take the number after the last one in the file
   (`grep -n "^### F" HANDOFF.md | tail -1`).

Where the documents disagree, the README's top-line status ("phase 0, not
playable") is stale. MILESTONES and HANDOFF are current: phase 2, with phase 3
(the GPU renderer) underway and gameplay reachable.

## Project rules

Upstream numbered its rules. These are the numbers the committed documents cite,
with each one's meaning taken from how it is used. Keep the numbers so the
existing references stay valid.

- **Rule 4: upstream stays unmodified.** Never edit anything in `extern/`.
  Game-specific code goes in `game/`. When a vendored tool really needs a
  change (such as DolRecomp's `--rel-bss`), keep it as a patch in
  `tools/patches/` and record it under rule 11.
- **Rule 6: vendored repos stay hidden from VS Code.** Every new `extern/`
  clone goes in `.vscode/settings.json` `git.ignoredRepositories`.
- **Rule 8: no game code or assets, ever.** No disc images, `main.dol`,
  `.rel`, extracted textures, audio, video or saves. No DolRecomp output or
  any other generated C. No Ghidra pseudo-C. No compiled game module. Builds
  that link the game are for the owner's machine only.
- **Rule 9: no leaked source, absolute.** Never read, search for, consult or
  refer to the leaked MGS2 source or any leaked Nintendo SDK. Community
  decompilations (for example `extern/dolsdk2004`) may be used for *names and
  behaviour only*: nothing is copied, and each name's origin is recorded.
- **Rule 11: every dependency and every borrowed behaviour is recorded** in
  `THIRD_PARTY.md` against its pinned commit. That covers code lifted from
  Dolphin, behaviour taken from Dolphin, and any local patch.
- **Rule 12: the design document is binding.** A change that alters a design
  decision updates `twin-snakes-native-port-design.md` *in the same commit*.
  In the order of authority, the design document comes first.
- **Rule 13: respect the phase order.** Do not build work owned by a later
  phase speculatively. A half-built later-phase subsystem is hard to tell apart
  from a correct one until much later.
- **Rule 14: recorded figures must never go stale.** Progress numbers are
  generated, never typed by hand. Run `python3 tools/progress.py --check`
  before committing, and `--readme` to regenerate the README block.
- **Rule 16: never falsify the README's legal notice.** If a change would make
  any statement in README's Provenance or Legal notice untrue, the change is
  wrong, not the notice.
- Rules 1-3, 5, 7, 10 and 15 are not referenced in the committed documents
  and are unknown. If one comes up, ask the owner.

## How work is done here

- **Every commit updates `HANDOFF.md`** (state, next steps and any new finding)
  **and `MILESTONES.md`** (status and checkboxes). A finding that exists only in
  a commit message is lost.
- **Findings are numbered and keep their history.** Each is a
  `### F<n> — <title>` section: what was believed, what was measured, and the
  result. Wrong conclusions are struck through and corrected, never deleted.
- **Claims are backed by a measurement**, a count, a diff or a test. Prefer a
  comparison against Dolphin (`tools/dolphin-watch.py`, `tools/compare-mem.py`)
  over a count, and a count over an impression. A measurement that improves
  does not prove that nothing else got worse.
- **Exit criteria are met or not met.** Never mark a phase or checkbox done
  because the work feels done. If only part of a criterion holds, say which
  part.
- **Profile before concluding** (F329/F331). Raise `MGS_PROFILE_LINES` and sum
  by function; do not judge from the top of the list.
- **Headless runs cannot judge audio or presentation pacing** (F332, F371).
  Those need a real window and device, and the owner's ears.
- **Run the test suite on every change**: `ctest --test-dir build`. It takes
  under a second, and upstream once went four commits with a failing test
  (F311).
- Runtime behaviour is controlled by `MGS_*` environment variables (such as
  `MGS_NO_GPU`, `MGS_PROFILE`, `MGS_WATCH`, `MGS_TRACE_FN`, `MGS_PAD_SCRIPT`,
  `MGS_AUDIO_WAV`, `MGS_MEM_ADDR`). Grep HANDOFF for a variable before adding a
  new one.
- Upstream's HANDOFF refers to "Ben", the original tester. In this fork the
  owner is Jeff. Ask him whenever a result has to be seen or heard.

## Building

Upstream was developed on **Linux**: bash scripts, Ghidra and Dolphin as
flatpaks, and Docker for release builds, including the Windows `.exe`, which
is cross-compiled with MinGW (`tools/windows-release/`). On Windows, WSL2 is
the closest match. Native MSVC builds are untested upstream, and the design
document notes MSVC is slow on the large generated files.

On a new Ubuntu 24.04 machine or WSL2, `tools/setup-linux.sh` does all of
this, plus DolRecomp, dtk and GXRuntime. `tools/region-build.sh <GAMEID>`
extracts, generates, builds and boots one region's game module (F395).

```sh
tools/bootstrap.sh                      # fetch the pinned deps (deps.lock) into extern/
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build
ctest --test-dir build                  # tests/; all must pass (28 at F406)
python3 tools/progress.py --check       # rule 14
```

The game module (`-DMGS_BUILD_MODULE=ON`) needs DolRecomp output generated
from the owner's own disc, with the engine REL generated using
`--rel-bss 0x8054A180` (F355; measured the same on US, F394). The disc must
hash-match its region's `config/<GAMEID>.toml`. This fork's discs are US
(`GGSEA4`); `tools/region-build.sh GGSEA4 ...` does the whole build.

On this fork's PC the build lives in the WSL clone
(`/home/jeffk/msg-twinsnakes-recomp`), not in the Windows checkout. `sudo`
needs a password there, and `python3 tools/progress.py --check` cannot run
because it needs PAL phase-0 outputs this fork never made (HANDOFF, "SETTING
UP A NEW PC").

Windows exe/DLL on this PC: Docker is unusable (F397), so build with MinGW
installed in WSL itself, following F405's steps (`mingw64.cmake`, SDL3 mingw
release in `~/sdl3-mingw`, `MGS_PREBUILT_SHADERS=build/runtime/shaders`).
Output goes to `build/windows-GGSEA4/twin-snakes/` on the Windows side. The
MinGW host build stops at `test_disc_locate` (POSIX `setenv`; F406). This
is known and the exe still builds.

## Open work

From HANDOFF's STATE sections. Check there for updates.

US (2026-11-27 onward): US is `ready = 1` (F406). The target is 60 Hz, not
50; it measures about 46 fps headless (F402). Jeff has not yet looked at the
F406 Windows rebuild in a window. PAL is unverified (no PAL discs). Five
engine functions (F401) and three data symbols (F404) are unplaced.

From 2026-09-25 (PAL-era, still open):

1. Gameplay frame rate: about 30 fps average against a 50 fps target (PAL).
2. Camera clipping: floors and walls beside the camera vanish. F357 partly
   fixes this.
3. Presentation cadence: a cutscene is sometimes shown at 48 fps instead of 25.
4. Invisible or transparent triangles. Re-check after F352 and F355.
5. MILESTONES "Retiring the register models": replace the chip-level models
   under the SDK (SI, VI, CP/PE, AI/DSP, EXI) with native SDK functions.
   Confirm the memory-card save fix (F381) with a real save.
