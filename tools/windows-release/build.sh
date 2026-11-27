#!/bin/bash
# Cross-compile the Windows release on Linux, in a container with MinGW-w64.
#
#   tools/windows-release/build.sh [--dry-run] [dol-generated-dir rel-generated-dir [GAMEID]]
#
# Output: build/windows-release/twin-snakes/ (twin-snakes.exe, SDL3.dll,
# README.txt). With the two generated directories - DolRecomp output made
# with DOLRECOMP_LLVM_TARGET=x86_64-w64-windows-gnu - the native game module
# is linked as a DLL into module/: FOR THE OWNER'S OWN MACHINES ONLY, it is
# compiled from the game's code and never distributed (project rule 8).
# GAMEID (default GGSPA4) picks config/<GAMEID>.toml, which names the REL;
# the disc is read from DISC1 (default discs/<GAMEID>/disc1). --dry-run
# prints the docker and module configure commands without running them.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
. "$ROOT/tools/region-config.sh"
DRY=0
if [ "${1:-}" = "--dry-run" ]; then DRY=1; shift; fi
OUT="$ROOT/build/windows-release"
IMAGE=mgs-windows-build:bookworm
DOLGEN="${1:-}"; RELGEN="${2:-}"; GAME_ID="${3:-GGSPA4}"
if [ -n "$DOLGEN" ] && [ -z "$RELGEN" ]; then
    echo "give both generated directories, or neither" >&2; exit 2
fi
REL_PATH="$(region_rel_path "$ROOT" "$GAME_ID")" || exit 1
case "$(region_toml_value "$ROOT/config/$GAME_ID.toml" game region)" in
    PAL)    RELEASE="European" ;;
    NTSC-U) RELEASE="North American" ;;
    *)      RELEASE="$GAME_ID" ;;
esac
DISC="${DISC1:-$ROOT/discs/$GAME_ID/disc1}"
GXRUNTIME="$ROOT/extern/ModernGekko-Template/lib/ModernGekko/vendor/dolphin/GXRuntime"
SHADERS="$ROOT/build/runtime/runtime/shaders"
TC="$ROOT/tools/windows-release/mingw64.cmake"

# The tree is mounted at its own path. Inputs that live outside it - a
# worktree's extern/ and discs/ symlinks, generated output kept elsewhere -
# are mounted read-only at their real paths, so the symlinks and the
# absolute paths recorded in build files resolve inside as outside.
MOUNTS=(-v "$ROOT:$ROOT")
mount_ro() {
    local p m
    p="$(realpath -m "$1")"
    case "$p/" in "$ROOT"/*) return ;; esac
    for m in "${MOUNTS[@]}"; do [ "$m" = "$p:$p:ro" ] && return; done
    MOUNTS+=(-v "$p:$p:ro")
}
for l in extern discs; do [ -L "$ROOT/$l" ] && mount_ro "$ROOT/$l"; done

MODULE_ARGS=""
if [ -n "$DOLGEN" ]; then
    DOLGEN="$(realpath -m "$DOLGEN")"; RELGEN="$(realpath -m "$RELGEN")"
    mount_ro "$DOLGEN"; mount_ro "$RELGEN"; mount_ro "$DISC"
    MODULE_ARGS="-DGAME_ID=$GAME_ID -DDOL_GENERATED=$DOLGEN -DREL_GENERATED=$RELGEN"
    MODULE_ARGS+=" -DDOL_FILE=$(realpath -m "$DISC/sys/main.dol") -DREL_FILE=$(realpath -m "$DISC/$REL_PATH")"
    MODULE_ARGS+=" -DGXRUNTIME_DIR=$(realpath -m "$GXRUNTIME") -DREL_BASE=0x7F008000"
fi

if [ "$DRY" -eq 1 ]; then
    echo "docker build -q -t $IMAGE $ROOT/tools/windows-release"
    echo "docker run --rm ${MOUNTS[*]} -w $ROOT $IMAGE"
    [ -z "$MODULE_ARGS" ] || echo "cmake -S game/module -DCMAKE_TOOLCHAIN_FILE=$TC $MODULE_ARGS"
    [ -z "$MODULE_ARGS" ] || echo "module: twin-snakes/module/g${GAME_ID}_recomp.dll"
    echo "README: images of the $RELEASE release"
    exit 0
fi

docker build -q -t "$IMAGE" "$ROOT/tools/windows-release" >/dev/null
[ -f "$SHADERS/gx.vert.inc" ] || { echo "build the runtime here first (shaders)"; exit 1; }
mkdir -p "$OUT"
docker run --rm -u "$(id -u):$(id -g)" "${MOUNTS[@]}" -w "$ROOT" \
    -e MODULE_ARGS="$MODULE_ARGS" -e GAME_ID="$GAME_ID" "$IMAGE" bash -euc '
  B='"$OUT"'/build
  cmake -S . -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
      -DCMAKE_TOOLCHAIN_FILE='"$TC"' \
      -DSDL3_DIR=/opt/sdl3/x86_64-w64-mingw32/lib/cmake/SDL3 \
      -DMGS_PREBUILT_SHADERS='"$SHADERS"' > "$B.configure.log"
  cmake --build "$B" --target twin-snakes
  P='"$OUT"'/twin-snakes
  mkdir -p "$P"
  cp "$B/host/twin-snakes.exe" "$P/"
  cp /opt/sdl3/x86_64-w64-mingw32/bin/SDL3.dll "$P/"
  if [ -n "$MODULE_ARGS" ]; then
    M="$B-module-$GAME_ID"
    cmake -S game/module -B "$M" -G Ninja -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_TOOLCHAIN_FILE='"$TC"' $MODULE_ARGS > "$M.configure.log"
    cmake --build "$M"
    mkdir -p "$P/module"
    cp "$M/g${GAME_ID}_recomp.dll" "$P/module/"
  fi
'
cat > "$OUT/twin-snakes/README.txt" <<README
Metal Gear Solid: The Twin Snakes - native PC port (Windows build)

START
  Double-click twin-snakes.exe. The launcher asks for disc 1 and disc 2 the
  first time - .iso, .gcm or NKit images of the $RELEASE release, with any
  file names - checks them, and remembers them.

CONTROLS
  Any controller (Xbox, PlayStation, Switch Pro), or keyboard:
  X=A  Z=B  S=X  A=Y  arrows=D-pad  Enter=Start  Q/W/E=L/R/Z  Esc=quit.

WHERE THINGS ARE KEPT
  Settings (volume, fullscreen, "start straight away") and the chosen discs:
    %APPDATA%\\twin-snakes\\settings.ini
  Plain text, safe to edit. Delete it and the launcher starts from defaults.
  disc1.path and disc2.path beside it hold the remembered disc images.

  Memory card: saves\\slot_a.raw in this folder. If a save goes wrong and the
  game stops after the logos, use "Reset memory card" in the launcher - the
  old card is kept beside it as slot_a.raw.backup-<date>-<time>.raw.

REQUIREMENTS
  64-bit Windows 10 or 11, a GPU with Vulkan, and a CPU with AVX2 and FMA
  (Intel Haswell / AMD Zen or newer).
README
if [ -n "$DOLGEN" ]; then
    printf '%s\n' "" "PERSONAL BUILD: module\\ holds the native game compiled from YOUR disc." \
        "Do not share this folder with anyone." "" | cat - "$OUT/twin-snakes/README.txt" \
        > "$OUT/twin-snakes/README.tmp" && mv "$OUT/twin-snakes/README.tmp" "$OUT/twin-snakes/README.txt"
fi
sed -i 's/$/\r/' "$OUT/twin-snakes/README.txt"
echo "built: $OUT/twin-snakes"
