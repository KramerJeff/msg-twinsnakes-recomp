#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
usage: tools/region-build.sh <GAMEID> [--dry-run] [stage...]

Builds the game module for one region from its extracted disc and boots it
headless. Stages run in the order given; the default is generate module.

  extract    RVZ1=<disc 1 image> [RVZ2=<disc 2 image>]: extract into
             discs/<GAMEID>/disc1 and disc2, and check the hashes in
             config/<GAMEID>.toml
  generate   recompile main.dol and the engine REL (DolRecomp, LLVM)
  module     link the game module (Linux .so)
  boot       run it headless for SECS seconds (default 60; Linux)

module and boot are Linux-only. For Windows, generate with
DOLRECOMP_LLVM_TARGET=x86_64-w64-windows-gnu and a separate MGS_OUT, then
link the DLL with tools/windows-release/build.sh <dol-gen> <rel-gen> <GAMEID>.

Environment: MGS_OUT (default build/<GAMEID>), MGS_EXTERN (default extern),
JOBS (default nproc), DISC1, SECS, MGS_STEPS (boot's step ceiling, default
10^12 so SECS ends the run). --dry-run prints the commands without running them.
EOF
}

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
game_id=""
dry=0
stages=()
for arg in "$@"; do
  case "$arg" in
    -h|--help) usage; exit 0 ;;
    --dry-run) dry=1 ;;
    extract|generate|module|boot) stages+=("$arg") ;;
    -*) echo "unknown option: $arg" >&2; exit 2 ;;
    *) if [ -z "$game_id" ]; then game_id="$arg"; else echo "unknown stage: $arg" >&2; exit 2; fi ;;
  esac
done
[ -n "$game_id" ] || { usage >&2; exit 2; }
[ ${#stages[@]} -gt 0 ] || stages=(generate module)

. "$root/tools/region-config.sh"
toml="$root/config/$game_id.toml"
toml_value() { region_toml_value "$toml" "executables.$1" "$2"; }
rel_path="$(region_rel_path "$root" "$game_id")" || exit 1
rel_bss="$(awk '/^#define MGS_OVERLAY_BSS_ADDR/ { sub(/\r$/, ""); sub(/u$/, "", $3); print $3 }' "$root/host/module.h")"
rel_base=0x7F008000

out="${MGS_OUT:-$root/build/$game_id}"
disc="${DISC1:-$root/discs/$game_id/disc1}"
dol="$disc/sys/main.dol"
rel="$disc/$rel_path"
jobs="${JOBS:-$(nproc 2>/dev/null || echo 4)}"
extern="${MGS_EXTERN:-$root/extern}"
dtk="$extern/decomp-toolkit/target/release/dtk"
dolrecomp="$extern/DolRecomp/build/dolrecomp"
gxruntime="$extern/ModernGekko-Template/lib/ModernGekko/vendor/dolphin/GXRuntime"
host="$root/build/host/twin-snakes"
module="$out/module/g${game_id}_recomp.so"

run() {
  if [ "$dry" -eq 1 ]; then printf '%s\n' "$*"; else "$@"; fi
}

run_log() {
  local log="$1"; shift
  if [ "$dry" -eq 1 ]; then printf '%s > %s\n' "$*" "$log"; return; fi
  "$@" > "$log" 2>&1 || { tail -20 "$log" >&2; echo "failed, see $log" >&2; exit 1; }
}

need() {
  [ "$dry" -eq 1 ] && return
  [ -e "$1" ] || { echo "missing $1 - $2" >&2; exit 1; }
}

check_sha1() {
  local file="$1" want="$2" got
  [ "$dry" -eq 1 ] && { echo "sha1 $file == $want"; return; }
  got="$(sha1sum "$file" | cut -d' ' -f1)"
  if [ "$got" != "$want" ]; then
    echo "$file: sha1 $got, config/$game_id.toml expects $want" >&2
    exit 1
  fi
  echo "ok  $file"
}

stage_extract() {
  need "$dtk" "run tools/setup-linux.sh"
  [ -n "${RVZ1:-}" ] || [ "$dry" -eq 1 ] || { echo "extract needs RVZ1=<disc 1 image>" >&2; exit 1; }
  run "$dtk" disc extract -q "${RVZ1:-<disc 1 image>}" "$disc"
  if [ -n "${RVZ2:-}" ]; then
    run "$dtk" disc extract -q "$RVZ2" "$(dirname "$disc")/disc2"
  fi
  check_sha1 "$dol" "$(toml_value main_dol sha1)"
  check_sha1 "$rel" "$(toml_value rel sha1)"
}

stage_generate() {
  need "$dolrecomp" "run tools/setup-linux.sh"
  need "$dol" "run the extract stage"
  need "$rel" "run the extract stage"
  run mkdir -p "$out"
  run python3 "$root/tools/rel-dol-entries.py" "$rel" -o "$out/rel-dol-entries.txt"
  if [ "$dry" -eq 1 ]; then
    echo "k_patches_$game_id entries from runtime/os/patch_table.c > $out/guarded-entries.txt"
  else
    sed -n "/k_patches_${game_id}\[\]/,/^};/p" "$root/runtime/os/patch_table.c" \
      | grep -o "{0x[0-9A-Fa-f]*u" | tr -d '{u' > "$out/guarded-entries.txt"
    [ -s "$out/guarded-entries.txt" ] || { echo "no k_patches_$game_id in runtime/os/patch_table.c" >&2; exit 1; }
  fi

  export DOLRECOMP_ENTER_DATA_REFS=1
  export DOLRECOMP_EXTRA_ENTRIES="$out/rel-dol-entries.txt"
  export DOLRECOMP_GUARDED_ENTRIES="$out/guarded-entries.txt"
  export DOLRECOMP_MEM2_BASE=0x3E000000
  export DOLRECOMP_EE_EXIT_WHEN_PENDING=1
  export DOLRECOMP_FP_NATIVE=1
  export DOLRECOMP_PURE_EXTERNAL=1
  export DOLRECOMP_LLVM_OPT_LEVEL=2
  export DOLRECOMP_NO_THINLTO=1
  local common=(--gamecube --cpu gekko --backend llvm --native-abi off --targets x86-64-v3 "-j$jobs")

  local start=$SECONDS
  run_log "$out/dol.log" "$dolrecomp" "${common[@]}" "$dol" "$out/dol-llvm"
  [ "$dry" -eq 1 ] || echo "main.dol: $((SECONDS - start)) s"

  if [ "$dry" -eq 1 ]; then
    echo "python3 $root/tools/dol-ranges.py $out/dol-llvm/generated/generated.h > $out/dol-ranges.txt"
  else
    python3 "$root/tools/dol-ranges.py" "$out/dol-llvm/generated/generated.h" > "$out/dol-ranges.txt"
  fi
  export DOLRECOMP_EXTERNAL_RANGES="$out/dol-ranges.txt"

  start=$SECONDS
  run_log "$out/rel.log" "$dolrecomp" "${common[@]}" --rel-base "$rel_base" --rel-bss "$rel_bss" "$rel" "$out/rel-llvm"
  [ "$dry" -eq 1 ] || echo "$(basename "$rel"): $((SECONDS - start)) s"
}

stage_module() {
  case "${DOLRECOMP_LLVM_TARGET:-}" in
    *windows*) echo "module links a Linux .so; for a Windows DLL use tools/windows-release/build.sh" >&2; exit 2 ;;
  esac
  need "$gxruntime" "run tools/setup-linux.sh"
  need "$out/rel-llvm/generated/generated.h" "run the generate stage"
  run_log "$out/module-configure.log" cmake -S "$root/game/module" -B "$out/module" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release "-DGAME_ID=$game_id" \
    "-DDOL_GENERATED=$out/dol-llvm/generated" "-DREL_GENERATED=$out/rel-llvm/generated" \
    "-DDOL_FILE=$dol" "-DREL_FILE=$rel" "-DGXRUNTIME_DIR=$gxruntime"
  run_log "$out/module-build.log" cmake --build "$out/module" "-j$jobs"
  [ "$dry" -eq 1 ] || ls -la "$module"
}

stage_boot() {
  need "$host" "build the host: cmake -S . -B build -G Ninja && cmake --build build"
  need "$module" "run the module stage"
  local secs="${SECS:-60}"
  # Headless, the host stops at 40,000,000 steps unless MGS_STEPS says
  # otherwise, and a fast PC gets there in about 11 s (F396). Raise the
  # ceiling so SECS is what ends the run; a caller's MGS_STEPS still wins.
  local steps="${MGS_STEPS:-1000000000000}"
  if [ "$dry" -eq 1 ]; then
    echo "MGS_ALLOW_UNFINISHED_REGION=1 MGS_NO_GPU=1 MGS_RUN_SECONDS=$secs MGS_STEPS=$steps $host --headless --disc1 $disc --module $module > $out/boot.log"
    return
  fi
  (cd "$root" && MGS_ALLOW_UNFINISHED_REGION=1 MGS_NO_GPU=1 MGS_RUN_SECONDS="$secs" MGS_STEPS="$steps" \
    timeout $((secs + 60)) "$host" --headless --disc1 "$disc" --module "$module") > "$out/boot.log" 2>&1 || true
  grep -E '^region:|reached the fallback|MGS_RUN_SECONDS reached|^stopped after' "$out/boot.log" || true
  echo "log: $out/boot.log"
}

for s in "${stages[@]}"; do
  echo "== $game_id: $s"
  "stage_$s"
done
