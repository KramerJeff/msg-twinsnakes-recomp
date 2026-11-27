# Sourced, not run: reads a region's config/<GAMEID>.toml for the build
# scripts (region-build.sh, windows-release/build.sh), so there is one reader.
#
#   . tools/region-config.sh
#   region_toml_value config/GGSEA4.toml executables.rel path  -> files/shared/mgso.rel
#   region_toml_value config/GGSEA4.toml game region            -> NTSC-U

# region_toml_value <toml> <table> <key>: the value of <key> in [<table>],
# quotes removed; empty if absent. Single-word values only (paths, hashes,
# IDs), which is all the build scripts need.
region_toml_value() {
  awk -v sec="[$2]" -v key="$3" '
    { sub(/\r$/, "") }
    $0 == sec { on = 1; next }
    /^\[/ { on = 0 }
    on && $1 == key { gsub(/"/, "", $3); print $3; exit }
  ' "$1"
}

# region_rel_path <root> <GAMEID>: the engine REL's path inside the disc,
# from config/<GAMEID>.toml. Fails with a message if either is missing.
region_rel_path() {
  local toml="$1/config/$2.toml" p
  [ -f "$toml" ] || { echo "no region config: config/$2.toml" >&2; return 1; }
  p="$(region_toml_value "$toml" executables.rel path)"
  [ -n "$p" ] || { echo "config/$2.toml names no [executables.rel] path" >&2; return 1; }
  printf '%s\n' "$p"
}
