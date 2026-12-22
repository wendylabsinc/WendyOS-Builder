#!/usr/bin/env bash
# release-version.sh — WendyOS release versions from git tags.
#
# A release tag is a plain MAJOR.MINOR.PATCH tag (no 'v', no suffix, no leading
# zeros, which bash arithmetic would read as octal). Only tags on main's
# first-parent line (origin/main; without it, the commit's own line) that the
# commit contains count: the commits build.yml releases from. A tag on a branch,
# merged or not, cannot steer the version, and a branch that merged main sees
# main's releases. Works on the git repo of the
# current directory. Prints the version on stdout; errors go to stderr and
# nothing is printed unless a version resolved.
#
# Usage:
#   release-version.sh current [REV]
#       The release REV is based on: the highest release tag on REV's line
#       (default HEAD). Exit 1 if there is none.
#   release-version.sh previous X.Y.Z [REV]
#       The highest release tag below X.Y.Z on REV's line (default HEAD).
#       Exit 1 if there is none.
#   release-version.sh check X.Y.Z [REV]
#       Exit 0 if X.Y.Z is the patch, minor or major bump of the release before
#       it on REV's line (default HEAD), else exit 1.
#   release-version.sh next <patch|minor|major|X.Y.Z> REV
#       The version to release at REV: the bump of the highest release tag on
#       REV's line. A typed X.Y.Z must be one of those bumps. When REV
#       already carries the version asked for, prints it again, so a re-run of
#       a half-finished release reuses its tag. Anything else exits 1.
set -euo pipefail

RELEASE_RE='^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$'

die()   { echo "release-version: $*" >&2; exit 1; }
usage() { echo "usage: $0 current [REV] | previous X.Y.Z [REV] | check X.Y.Z [REV] | next <patch|minor|major|X.Y.Z> REV" >&2; exit 2; }

# on_line REV -> the release tags on main's first-parent line that REV contains.
on_line() {
  # The full name: a tag pushed as origin/main would win over the short one.
  local main=refs/remotes/origin/main line merged
  git rev-parse -q --verify "$main^{commit}" >/dev/null || main=$1
  line=$(git rev-list --first-parent "$main")
  merged=$(git tag --merged "$1")
  git for-each-ref --format='%(if)%(*objectname)%(then)%(*objectname)%(else)%(objectname)%(end) %(refname:strip=2)' refs/tags \
    | awk 'FNR == 1 { f++ } f == 1 { on[$1] = 1; next } f == 2 { m[$1] = 1; next } on[$1] && m[$2] { print $2 }' \
        <(printf '%s\n' "$line") <(printf '%s\n' "$merged") - \
    | { grep -E "$RELEASE_RE" || true; }
}

# highest REV -> the highest release tag on REV's line, or "".
highest() {
  on_line "$1" | sort -V | tail -1
}

# carries REV TAG -> whether release tag TAG points at REV.
carries() {
  git tag --points-at "$1" | grep -qxF "$2"
}

# bump BASE KIND -> BASE with its KIND (major|minor|patch) part raised.
bump() {
  local maj min pat
  IFS=. read -r maj min pat <<<"$1"
  case "$2" in
    major) echo "$((maj + 1)).0.0" ;;
    minor) echo "$maj.$((min + 1)).0" ;;
    patch) echo "$maj.$min.$((pat + 1))" ;;
  esac
}

cmd_current() {
  local rev="${1:-HEAD}" v
  v=$(highest "$rev")
  [[ -n "$v" ]] || die "no release tag on the line of $rev"
  echo "$v"
}

cmd_previous() {
  local want="$1" rev="${2:-HEAD}" v
  [[ "$want" =~ $RELEASE_RE ]] || die "not a MAJOR.MINOR.PATCH version: $want"
  # Sort the version in among the tags and take the one just before it.
  v=$({ on_line "$rev" | { grep -vxF "$want" || true; }; echo "$want"; } | sort -V | grep -B1 -xF "$want" | head -1)
  [[ "$v" != "$want" ]] || die "no release before $want on $rev"
  echo "$v"
}

cmd_check() {
  local want="$1" rev="${2:-HEAD}" prev k
  [[ "$want" =~ $RELEASE_RE ]] || die "not a MAJOR.MINOR.PATCH version: $want"
  prev=$(cmd_previous "$want" "$rev" 2>/dev/null) || prev=0.0.0
  for k in patch minor major; do
    [[ "$want" == "$(bump "$prev" "$k")" ]] && return 0
  done
  die "$want is not the next patch, minor or major release after $prev"
}

cmd_next() {
  local want="$1" rev latest prev k
  rev=$(git rev-parse --verify -q "$2^{commit}") || die "not a commit: $2"
  latest=$(highest "$rev")

  case "$want" in
    patch|minor|major)
      # Reuse a tag already on REV only if this bump is what produced it; a
      # re-run that changed the bump must not quietly finish the old one.
      if [[ -n "$latest" ]] && carries "$rev" "$latest"; then
        prev=$(cmd_previous "$latest" "$rev" 2>/dev/null) || prev=0.0.0
        [[ "$(bump "$prev" "$want")" == "$latest" ]] \
          || die "$2 already carries release $latest; a $want bump would give $(bump "$prev" "$want")"
        echo "$latest"
        return
      fi
      k=$(bump "${latest:-0.0.0}" "$want")
      # A tag of that name off main (REV cannot carry it) would be "resumed".
      ! git rev-parse -q --verify "refs/tags/$k" >/dev/null \
        || die "tag $k already exists on another commit; delete it or type a version"
      echo "$k"
      ;;
    *)
      want="${want#v}"
      [[ "$want" =~ $RELEASE_RE ]] || die "not a MAJOR.MINOR.PATCH version: $1"
      if git rev-parse -q --verify "refs/tags/$want" >/dev/null; then
        carries "$rev" "$want" || die "tag $want already exists on another commit"
        echo "$want"
        return
      fi
      ! { [[ -n "$latest" ]] && carries "$rev" "$latest"; } \
        || die "$2 already carries release $latest; finish it with version=$latest"
      # Typed versions are checked against the bumps, so a typo such as
      # 2.3.0 for 0.23.0 cannot become a release every later bump starts from.
      for k in patch minor major; do
        [[ "$want" == "$(bump "${latest:-0.0.0}" "$k")" ]] && { echo "$want"; return; }
      done
      die "$want is not the next patch, minor or major release after ${latest:-0.0.0}"
      ;;
  esac
}

case "${1:-}" in
  current)  [[ $# -le 2 ]] || usage; cmd_current "${2:-HEAD}" ;;
  previous) [[ $# -eq 2 || $# -eq 3 ]] || usage; cmd_previous "$2" "${3:-HEAD}" ;;
  check)    [[ $# -eq 2 || $# -eq 3 ]] || usage; cmd_check "$2" "${3:-HEAD}" ;;
  next)     [[ $# -eq 3 ]] || usage; cmd_next "$2" "$3" ;;
  *)        usage ;;
esac
