#!/usr/bin/env bash
# Sign the files one image build published with the Wendy code-signing
# service. Each file gets two detached CMS signatures over its SHA-384, one
# ML-DSA-65 and one ECDSA P-384, both with a trusted timestamp. They are
# written to OUT_DIR/<object>.mldsa.p7s and OUT_DIR/<object>.ecdsa.p7s, where
# <object> is the file's bucket path, so OUT_DIR uploads as-is next to the files.
#
# Usage: codesign.sh [--test-url URL] OUT_DIR ENTRY_JSON SEARCH_DIR...
#   ENTRY_JSON  the manifest entry the publisher wrote (--metadata-out). Every
#               field whose name ends in "path" is a published object.
#   SEARCH_DIR  directories holding the bytes the publisher uploaded. The
#               local file is the first one named like the object.
#   --test-url  sign endpoint for tests (a local stub). The endpoint is not
#               read from the environment, so nothing an earlier step exports
#               can send the token to another host.
#
# Env:
#   CODESIGN_TOKEN  GitHub OIDC token for audience pki.wendy.dev (required).
#                   The service picks the signing rule from its claims.
#
# Every failure is retried, at most 5 times within 2 minutes, honouring
# Retry-After: besides 429 and 503, a dropped or refused connection and a
# 401 (the service answers 401 when it cannot fetch GitHub's keys) are often
# transient. A failure that outlasts the retries exits non-zero, so nothing
# ships without signatures; a permanent 401/403 fails after about 30 seconds.
set -euo pipefail

: "${CODESIGN_TOKEN:?CODESIGN_TOKEN is required}"
url=https://codesign.pki.wendy.dev/v1/sign/blob
if [[ "${1:-}" == --test-url ]]; then
  url=$2
  shift 2
fi
out_dir=$1
entry=$2
shift 2

# sign FILE_DIGEST ALGORITHM OUTPUT
sign() {
  local response
  response=$(mktemp)
  # The token goes in a header file, never on the command line or in the log.
  if ! jq -n --arg digest "$1" --arg algorithm "$2" \
      '{digest: $digest, digest_alg: "sha384", format: "cms", request_timestamp: true, algorithm: $algorithm}' |
    curl --silent --show-error --fail-with-body --max-time 60 \
      --retry 5 --retry-all-errors --retry-max-time 120 \
      -H @<(printf 'Authorization: Bearer %s\n' "$CODESIGN_TOKEN") \
      -H 'Content-Type: application/json' --data-binary @- \
      --output "$response" "$url"; then
    echo "::error::$2 signing failed for $3: $(head -c 500 "$response")" >&2
    rm -f "$response"
    return 1
  fi
  jq -er '.envelope' "$response" | base64 -d > "$3"
  rm -f "$response"
}

objects=$(jq -r '[.. | objects | to_entries[] | select(.key | endswith("path"))
                  | .value | strings | select(. != "")] | unique[]' "$entry")
while IFS= read -r object; do
  [[ -n "$object" ]] || continue
  # Variants of one machine share objects; sign each once.
  [[ -s "$out_dir/$object.ecdsa.p7s" ]] && continue
  name=${object##*/}
  file=""
  for dir in "$@"; do
    if [[ -f "$dir/$name" ]]; then
      file="$dir/$name"
      break
    fi
  done
  if [[ -z "$file" ]]; then
    echo "::error::no local file named $name for published object $object" >&2
    exit 1
  fi
  digest=$(sha384sum "$file" | cut -d' ' -f1)
  mkdir -p "$out_dir/$(dirname "$object")"
  sign "$digest" ml-dsa "$out_dir/$object.mldsa.p7s"
  sign "$digest" ecdsa "$out_dir/$object.ecdsa.p7s"
  echo "signed $object"
done <<< "$objects"
