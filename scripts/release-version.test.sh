#!/usr/bin/env bash
# Tests for release-version.sh — plain bash, no framework.
#
# Each case builds a throwaway git repo with release and look-alike tags and
# asserts which version `current` and `next` print.
set -uo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPT="$SCRIPT_DIR/release-version.sh"

# The user's git config (signing, hooks, default branch) must not leak in.
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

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

# repo NAME -> a fresh repo with one commit on main; cds into it.
repo() {
  cd "$TMP" || exit 1
  git init -q -b main "$1"
  cd "$1" || exit 1
  commit
}

# commit -> a new empty commit on the current branch. The message is unique:
# same parent, message and second would give the side branch's commit hash.
n=0
commit() { n=$((n + 1)); git -c user.name=t -c user.email=t@t commit -q --allow-empty -m "c$n"; }

# rv ARGS... -> sets OUT (stdout) and RC; stderr is dropped.
rv() {
  OUT=$(bash "$SCRIPT" "$@" 2>/dev/null)
  RC=$?
}

# expect label expected ARGS... -> exit 0 and exactly expected on stdout.
expect() {
  local label="$1" want="$2"; shift 2
  rv "$@"
  assert_eq "$label: exit 0" 0 "$RC"
  assert_eq "$label: prints $want" "$want" "$OUT"
}

# refuse label ARGS... -> exits 1 and prints nothing on stdout.
refuse() {
  local label="$1"; shift
  rv "$@"
  assert_eq "$label: exits 1" 1 "$RC"
  assert_eq "$label: no output" "" "$OUT"
}

# --- current ---------------------------------------------------------------

repo no-tags
refuse "current with no tags" current

repo numeric-sort
git tag 0.9.0; commit; git tag 0.10.0
expect "current sorts 0.10.0 above 0.9.0" 0.10.0 current

repo look-alikes
git tag nightly-20261207T000000; git tag 1.2.3-rc1; git tag v1.0.0
refuse "current ignores nightly, rc and v-prefixed tags" current

repo side-branch
git tag 0.22.0
git checkout -q -b hotfix; commit; git tag 0.22.5; git checkout -q main; commit
expect "current ignores an unreachable side-branch tag" 0.22.0 current

repo older-rev
git tag 0.21.0; A=$(git rev-parse HEAD); commit; git tag 0.22.0
expect "current at an older commit" 0.21.0 current "$A"

repo same-commit
git tag 0.22.0; git tag 0.22.1
expect "current picks the higher of two tags on one commit" 0.22.1 current

# --- stray tags ----------------------------------------------------------------

repo stray
git tag 0.22.0
git checkout -q -b feat; commit; git tag 1.0.0; git checkout -q main
commit; N=$(git rev-parse HEAD)
expect "current ignores a stray tag off main" 0.22.0 current
expect "next minor ignores a stray tag off main" 0.23.0 next minor "$N"
refuse "next explicit cannot reuse a stray tag's name" next 1.0.0 "$N"

repo bump-hits-stray
git tag 0.22.0
git checkout -q -b hotfix; commit; git tag 0.23.0; git checkout -q main
commit; N=$(git rev-parse HEAD)
refuse "next minor refuses a version tagged off main" next minor "$N"
expect "next patch beside it is fine" 0.22.1 next patch "$N"

repo merged-feature-tag
git tag 0.22.0
git checkout -q -b feat; commit; git tag 0.23.0; git checkout -q main
git -c user.name=t -c user.email=t@t merge -q --no-ff feat -m merge; M=$(git rev-parse HEAD)
expect "current ignores a tag on a merged-in feature commit" 0.22.0 current
refuse "next minor refuses its name (tag on another commit)" next minor "$M"
expect "next patch is unaffected" 0.22.1 next patch "$M"
expect "previous ignores it too" 0.22.0 previous 0.24.0

repo merged-main-into-branch
git tag 0.21.0; F=$(git rev-parse HEAD)
commit; git tag 0.22.0; MAIN=$(git rev-parse HEAD)
git checkout -q -b feat "$F"; commit
git -c user.name=t -c user.email=t@t merge -q --no-ff main -m "merge main"
git update-ref refs/remotes/origin/main "$MAIN"
expect "a branch that merged main reports main's release" 0.22.0 current
git checkout -q -b feat2 "$F"; commit; git tag 0.22.5
git -c user.name=t -c user.email=t@t merge -q --no-ff main -m "merge main"
expect "a tag on the branch itself still does not count" 0.22.0 current
git tag origin/main feat2
expect "a tag named origin/main does not stand in for main" 0.22.0 current
git tag -d origin/main >/dev/null
git update-ref -d refs/remotes/origin/main
expect "no origin/main: falls back to HEAD's own line" 0.22.5 current

# --- check -----------------------------------------------------------------------

repo check
git tag 0.22.0; commit
git tag 0.23.0; git tag 2.3.0; git tag 0.22.1
ok_check()  { rv check "$2" HEAD; assert_eq "$1: exit 0" 0 "$RC"; }
bad_check() { rv check "$2" HEAD; assert_eq "$1: exits 1" 1 "$RC"; }
ok_check  "check accepts a minor bump" 0.23.0
ok_check  "check accepts a patch bump" 0.22.1
bad_check "check refuses a typo (2.3.0 for 0.23.0)" 2.3.0
bad_check "check refuses a skipped minor" 0.25.0
bad_check "check refuses a malformed version" 0.23
repo check-first
ok_check  "check accepts a first release" 0.1.0
bad_check "check refuses a skipping first release" 0.3.0

# --- previous ------------------------------------------------------------------

repo previous
git tag 0.21.0; commit; git tag 0.22.0
git checkout -q -b hotfix; commit; git tag 0.22.5; git checkout -q main
commit; git tag 0.23.0; git tag 0.23.0-rc1
expect "previous below a new version" 0.23.0 previous 0.24.0
expect "previous skips the version itself" 0.22.0 previous 0.23.0
expect "previous ignores higher tags" 0.21.0 previous 0.21.5
expect "previous ignores tags not on REV" 0.22.0 previous 0.23.0 main
refuse "previous of the first release" previous 0.21.0
refuse "previous of a malformed version" previous 0.23

# --- next (latest release 0.22.0 at T, new commit N after it) --------------

repo next
git tag 0.22.0; commit; N=$(git rev-parse HEAD)
expect "next minor" 0.23.0 next minor "$N"
expect "next patch" 0.22.1 next patch "$N"
expect "next major" 1.0.0 next major "$N"
expect "next explicit" 0.23.0 next 0.23.0 "$N"
expect "next explicit strips v" 0.23.0 next v0.23.0 "$N"
refuse "next explicit tag that exists elsewhere" next 0.22.0 "$N"
refuse "next explicit lower than latest" next 0.21.9 "$N"
expect "next explicit patch" 0.22.1 next 0.22.1 "$N"
expect "next explicit major" 1.0.0 next 1.0.0 "$N"
refuse "next explicit that skips a minor" next 0.24.0 "$N"
refuse "next explicit typo (2.3.0 for 0.23.0)" next 2.3.0 "$N"
refuse "next explicit two-part version" next 0.23 "$N"
refuse "next explicit garbage" next abc "$N"
refuse "next explicit suffixed version" next 0.23.0-rc1 "$N"
refuse "next explicit zero-padded patch" next 0.22.00 "$N"
refuse "next explicit zero-padded minor" next 0.023.0 "$N"

repo zero-padded-tags
git tag 0.22.0; git tag 0.22.08; commit; N=$(git rev-parse HEAD)
expect "current ignores a zero-padded tag" 0.22.0 current
expect "next patch is not confused by a zero-padded tag" 0.22.1 next patch "$N"

repo next-no-tags
expect "next minor with no tags" 0.1.0 next minor "$(git rev-parse HEAD)"
expect "next explicit first release" 0.1.0 next 0.1.0 "$(git rev-parse HEAD)"
refuse "next explicit first release that skips" next 0.3.0 "$(git rev-parse HEAD)"

repo next-side-branch
git tag 0.22.0
git checkout -q -b hotfix; commit; git tag 0.22.5; git checkout -q main
commit; N=$(git rev-parse HEAD)
expect "next minor ignores an unreachable side-branch tag" 0.23.0 next minor "$N"
refuse "next explicit below an unreachable newer tag" next 0.22.3 "$N"

# --- next re-runs (0.23.0 already pushed on N) ------------------------------

repo rerun
git tag 0.22.0; commit; N=$(git rev-parse HEAD); git tag 0.23.0
expect "re-run bump reuses the tag already on the commit" 0.23.0 next minor "$N"
expect "re-run explicit reuses the tag already on the commit" 0.23.0 next 0.23.0 "$N"
refuse "re-run with a different bump does not reuse it (major)" next major "$N"
refuse "re-run with a different bump does not reuse it (patch)" next patch "$N"
refuse "typed version other than the unfinished one on the same commit" next 0.24.0 "$N"

repo rerun-first
N=$(git rev-parse HEAD); git tag 0.1.0
expect "re-run of a first minor release" 0.1.0 next minor "$N"
refuse "re-run of a first release with another bump" next patch "$N"

# --- usage -------------------------------------------------------------------

repo usage
rv bogus
assert_eq "unknown command: exits 2" 2 "$RC"
rv next minor
assert_eq "next without REV: exits 2" 2 "$RC"

echo
echo "===================="
echo "passed: $pass  failed: $fail"
[[ "$fail" -eq 0 ]]
