#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
usage: tools/setup-linux.sh [--no-packages]

Sets up a fresh Ubuntu 24.04 machine (native or WSL2) to build this project
and the game module: system packages and SDL3 (with sudo), the pinned
dependencies, ModernGekko's GXRuntime, DolRecomp with its LLVM backend and
dtk. Then builds the host and runs the tests. Safe to run again.

Clone the repository into the Linux file system (not /mnt/c) before running
it: generation writes tens of thousands of files.
EOF
}

packages=1
for arg in "$@"; do
  case "$arg" in
    -h|--help) usage; exit 0 ;;
    --no-packages) packages=0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
sudo=""
[ "$(id -u)" -eq 0 ] || sudo=sudo
jobs="$(nproc 2>/dev/null || echo 4)"
sdl_tag=release-3.4.14

step() { printf '\n== %s\n' "$*"; }

if [ "$packages" -eq 1 ]; then
  step "system packages"
  $sudo env DEBIAN_FRONTEND=noninteractive apt-get update -q
  $sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -q \
    build-essential clang cmake ninja-build git python3 pkg-config glslc \
    libvulkan-dev libx11-dev libxext-dev libxrandr-dev libxcursor-dev libxfixes-dev \
    libxi-dev libxss-dev libxtst-dev libxkbcommon-dev libwayland-dev wayland-protocols \
    libdecor-0-dev libegl-dev libgles-dev libdrm-dev libgbm-dev libpulse-dev \
    libasound2-dev libpipewire-0.3-dev libudev-dev libdbus-1-dev libibus-1.0-dev \
    llvm-20-dev libzstd-dev zlib1g-dev rustc-1.91 cargo-1.91

  if [ ! -f /usr/local/lib/cmake/SDL3/SDL3Config.cmake ]; then
    step "SDL3 $sdl_tag"
    tmp="$(mktemp -d)"
    git clone -q --depth 1 --branch "$sdl_tag" https://github.com/libsdl-org/SDL "$tmp/src"
    cmake -S "$tmp/src" -B "$tmp/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_INSTALL_PREFIX=/usr/local -DSDL_TESTS=OFF -DSDL_EXAMPLES=OFF > "$tmp/configure.log"
    cmake --build "$tmp/build"
    $sudo cmake --install "$tmp/build" > /dev/null
    $sudo ldconfig
    rm -rf "$tmp"
  fi
fi

step "pinned dependencies"
"$root/tools/bootstrap.sh"

sparse_submodule() {
  local parent="$1" path="$2"
  shift 2
  local dir="$parent/$path" url commit
  url="$(git -C "$parent" config -f .gitmodules "submodule.$path.url")"
  commit="$(git -C "$parent" ls-tree HEAD "$path" | awk '{print $3}')"
  [ -n "$url" ] && [ -n "$commit" ] || { echo "no submodule $path in $parent" >&2; exit 1; }
  if [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)" = "$commit" ]; then
    printf '  %-28s present at %s\n' "$path" "${commit:0:8}"
    return
  fi
  printf '  %-28s fetching %s\n' "$path" "${commit:0:8}"
  mkdir -p "$dir"
  [ -e "$dir/.git" ] || { git -C "$dir" init -q .; git -C "$dir" remote add origin "$url"; }
  git -C "$dir" config core.sparseCheckout true
  git -C "$dir" sparse-checkout init --cone 2>/dev/null || true
  git -C "$dir" sparse-checkout set "$@"
  git -C "$dir" fetch -q --depth 1 --filter=blob:none origin "$commit"
  git -C "$dir" checkout -q --detach FETCH_HEAD
  git -C "$dir" config remote.origin.pushurl DO-NOT-PUSH
}

step "GXRuntime (pinned by ModernGekko-Template's submodules)"
template="$root/extern/ModernGekko-Template"
sparse_submodule "$template" lib/ModernGekko \
  include vendor/dolphin/GXRuntime vendor/dolphin/module-template \
  vendor/dolphin/Source/Core/Core/PowerPC/StaticRecomp
sparse_submodule "$template/lib/ModernGekko" vendor/dolphin \
  GXRuntime module-template Source/Core/Core/PowerPC/StaticRecomp

step "DolRecomp with the LLVM backend"
cmake -S "$root/extern/DolRecomp" -B "$root/extern/DolRecomp/build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DDOLRECOMP_ENABLE_LLVM=ON \
  -DLLVM_DIR=/usr/lib/llvm-20/lib/cmake/llvm > /dev/null
cmake --build "$root/extern/DolRecomp/build" "-j$jobs" > /dev/null
ls -la "$root/extern/DolRecomp/build/dolrecomp"

step "dtk"
(cd "$root/extern/decomp-toolkit" && cargo-1.91 build --release -q)
ls -la "$root/extern/decomp-toolkit/target/release/dtk"

step "host and tests"
cmake -S "$root" -B "$root/build" -G Ninja -DCMAKE_BUILD_TYPE=Release > /dev/null
cmake --build "$root/build" "-j$jobs" > /dev/null
ctest --test-dir "$root/build" 2>&1 | tail -3

cat <<'EOF'

Done. Next, for each region you have discs for:
  RVZ1=<disc 1 image> RVZ2=<disc 2 image> tools/region-build.sh GGSEA4 extract
  tools/region-build.sh GGSEA4 generate module boot
EOF
