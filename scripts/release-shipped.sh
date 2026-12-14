#!/usr/bin/env bash
# release-shipped.sh — has a release reached every board type?
#
# A release has shipped when the published master manifest shows, for every
# board type in device-artifacts.json (keys are "<device>/<storage>"; a
# "manifest_alias" is a pointer of its own, checked too), "latest"
# at that release or a later one. Pass the release's own device-artifacts.json:
# a board added later is not one it was meant to reach. Only the manifest is
# read; no device is contacted.
#
# Usage: release-shipped.sh [--exact] X.Y.Z MASTER_JSON DEVICE_ARTIFACTS_JSON
#   --exact  every board's "latest" must be X.Y.Z itself, not a later release
#            (an announcement must not go out for a superseded release)
#   exit 0  shipped; prints nothing
#   exit 1  not shipped; prints "<device> <its latest, or ->" per board below it
#   exit 2  bad arguments or unreadable JSON
set -euo pipefail

die() { echo "release-shipped: $*" >&2; exit 2; }

exact=false
if [[ "${1:-}" == --exact ]]; then exact=true; shift; fi
[[ $# -eq 3 && "$1" =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]] \
  || die "usage: $0 X.Y.Z MASTER_JSON DEVICE_ARTIFACTS_JSON"
jq -e 'type == "object"' "$2" >/dev/null 2>&1 || die "unreadable master manifest: $2"
devices=$(jq -r '(keys[] | split("/")[0]), (.[] | .manifest_alias? // empty)' "$3" 2>/dev/null | sort -u) \
  || die "unreadable device list: $3"
# An empty list would make every release count as shipped.
[[ -n "$devices" ]] || die "no board types in $3"

# Numbers, not strings: 0.9.0 is below 0.10.0. A non-release latest is behind.
behind=$(jq -r --arg v "$1" --arg d "$devices" --argjson exact "$exact" '
  def num: if test("^[0-9]+\\.[0-9]+\\.[0-9]+$") then split(".") | map(tonumber) else null end;
  . as $m | ($v | num) as $want | $d | split("\n")[] | ($m.devices[.].latest // "") as $l
  | select(($l | num) as $have | $have == null or (if $exact then $have != $want else $have < $want end))
  | "\(.) \(if $l == "" then "-" else $l end)"' "$2")
[[ -z "$behind" ]] && exit 0
echo "$behind"
exit 1
