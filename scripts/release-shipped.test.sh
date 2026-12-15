#!/usr/bin/env bash
# Tests for release-shipped.sh — plain bash, no framework.
#
# Feeds small master.json / device-artifacts.json fixtures and asserts whether a
# release has reached every board (each on it or a later release), and which
# boards it reports as behind.
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPT="$SCRIPT_DIR/release-shipped.sh"

pass=0
fail=0
ok()   { pass=$((pass + 1)); echo "ok   - $1"; }
bad()  { fail=$((fail + 1)); echo "FAIL - $1"; }

# assert_eq label expected actual
assert_eq() {
  if [[ "$2" == "$3" ]]; then ok "$1"; else bad "$1 (expected '$2', got '$3')"; fi
}

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# Two board types; b has two storage variants, which count once, and its sd
# variant has its own manifest pointer (an alias), which counts too.
ART="$TMP/device-artifacts.json"
echo '{"a/disk": {}, "b/nvme": {}, "b/sd": {"manifest_alias": "b-sd"}}' > "$ART"

# master LATEST_A LATEST_B [EXTRA_JSON] -> writes master.json; the b-sd alias
# follows b unless EXTRA_JSON sets it.
master() {
  local b=""
  [[ -n "$2" ]] && b=", \"b\": {\"latest\": \"$2\"}, \"b-sd\": {\"latest\": \"$2\", \"alias_of\": \"b\"}"
  echo "{\"devices\": {\"a\": {\"latest\": \"$1\"}$b${3:-}}}" > "$TMP/master.json"
}

# rs ARGS... -> sets OUT (stdout) and RC; stderr is dropped.
rs() {
  OUT=$(bash "$SCRIPT" "$@" 2>/dev/null)
  RC=$?
}

master 0.23.0 0.23.0
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "on every board: exit 0" 0 "$RC"
assert_eq "on every board: prints nothing" "" "$OUT"

master 0.23.0 0.22.0
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "one board behind: exit 1" 1 "$RC"
assert_eq "one board behind: names it (and its alias) with its latest" "b 0.22.0
b-sd 0.22.0" "$OUT"

master 0.22.0 0.22.0
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "no board yet: lists all three pointers" "a 0.22.0
b 0.22.0
b-sd 0.22.0" "$OUT"

master 0.24.0 0.23.0
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "a board already on a newer release counts: exit 0" 0 "$RC"

master 0.10.0 0.9.0
rs 0.10.0 "$TMP/master.json" "$ART"
assert_eq "versions compare as numbers (0.9.0 is behind 0.10.0)" "b 0.9.0
b-sd 0.9.0" "$OUT"

master 0.23.0 "nightly-20261207T000000"
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "a non-release latest counts as behind" "b nightly-20261207T000000
b-sd nightly-20261207T000000" "$OUT"

master 0.23.0 ""
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "board missing from master: exit 1" 1 "$RC"
assert_eq "board missing from master: shown as -" "b -
b-sd -" "$OUT"

master 0.23.0 0.23.0 ', "c": {"latest": "0.21.0"}, "a-emmc": {"latest": "0.20.0", "alias_of": "a"}'
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "boards and aliases outside device-artifacts are ignored" 0 "$RC"

echo '{"devices": {"a": {"latest": "0.23.0"}, "b": {"latest": "0.23.0"}, "b-sd": {"latest": "0.22.0", "alias_of": "b"}}}' > "$TMP/master.json"
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "an alias pointer held back: exit 1" 1 "$RC"
assert_eq "an alias pointer held back: named" "b-sd 0.22.0" "$OUT"

master 0.24.0 0.24.0
rs --exact 0.23.0 "$TMP/master.json" "$ART"
assert_eq "--exact: boards on a newer release do not count" 1 "$RC"
master 0.23.0 0.23.0
rs --exact 0.23.0 "$TMP/master.json" "$ART"
assert_eq "--exact: every board on it: exit 0" 0 "$RC"

echo 'not json' > "$TMP/master.json"
rs 0.23.0 "$TMP/master.json" "$ART"
assert_eq "unreadable master: exit 2" 2 "$RC"

master 0.23.0 0.23.0
rs 0.23.0 "$TMP/master.json" "$TMP/nope.json"
assert_eq "unreadable device list: exit 2" 2 "$RC"

echo '{}' > "$TMP/empty.json"
rs 0.23.0 "$TMP/master.json" "$TMP/empty.json"
assert_eq "empty device list: exit 2 (nothing to check is not shipped)" 2 "$RC"

rs 0.23.0 "$TMP/master.json"
assert_eq "missing argument: exit 2" 2 "$RC"

echo
echo "===================="
echo "passed: $pass  failed: $fail"
[[ "$fail" -eq 0 ]]
