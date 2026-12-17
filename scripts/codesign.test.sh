#!/usr/bin/env bash
# Runs codesign.sh against a local stub of the signing service.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
stub_pid=""
cleanup() {
  [[ -n "$stub_pid" ]] && kill "$stub_pid" 2>/dev/null
  rm -rf "$tmp"
}
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; exit 1; }

# The stub answers like the service: {"envelope": base64(DER)}. Its "DER" is
# "<algorithm>:<digest>" so the test can check what was asked for. MODE file:
# ok, 429-once (one rate limit, then ok), drop-once (closes the connection
# without an answer, then ok), 401-once (cannot fetch GitHub's keys, then ok)
# or 403.
cat > "$tmp/stub.py" <<'PY'
import base64, json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

tmp = Path(sys.argv[1])

class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with (tmp / "requests.jsonl").open("a") as f:
            f.write(json.dumps({"auth": self.headers.get("Authorization"), "body": body}) + "\n")
        mode = (tmp / "MODE").read_text().strip()
        if mode == "429-once":
            (tmp / "MODE").write_text("ok")
            return self.answer(429, {"error": "RATE_LIMITED"}, {"Retry-After": "1"})
        if mode == "drop-once":
            (tmp / "MODE").write_text("ok")
            self.close_connection = True
            return
        if mode == "401-once":
            (tmp / "MODE").write_text("ok")
            return self.answer(401, {"error": "UNAUTHENTICATED"})
        if mode == "403":
            return self.answer(403, {"error": "RULE_NOT_MATCHED", "request_id": "r1"})
        envelope = base64.b64encode(f"{body['algorithm']}:{body['digest']}".encode()).decode()
        self.answer(200, {"format": "cms", "envelope": envelope, "request_id": "r1"})

    def answer(self, code, value, headers={}):
        data = json.dumps(value).encode()
        self.send_response(code)
        for key, val in headers.items():
            self.send_header(key, val)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

server = HTTPServer(("127.0.0.1", 0), Stub)
(tmp / "PORT").write_text(str(server.server_port))
server.serve_forever()
PY
echo ok > "$tmp/MODE"
python3 "$tmp/stub.py" "$tmp" &
stub_pid=$!
for _ in $(seq 50); do [[ -s "$tmp/PORT" ]] && break; sleep 0.1; done
[[ -s "$tmp/PORT" ]] || fail "stub did not start"

stub="http://127.0.0.1:$(cat "$tmp/PORT")/v1/sign/blob"
export CODESIGN_TOKEN="test-token"
# An exported endpoint must not redirect the token.
export CODESIGN_URL="http://127.0.0.1:1/elsewhere"

# Two variants of one machine: they share the image and SBOM, and the
# flashpack lives in its own directory.
mkdir -p "$tmp/deploy" "$tmp/flashpack"
echo image > "$tmp/deploy/img.wic.zst"
echo bmap > "$tmp/deploy/img.wic.bmap"
echo sbom > "$tmp/deploy/sbom.spdx.tar.zst"
echo flashpack > "$tmp/flashpack/fp.flashpack.tar.zst"
echo devkit > "$tmp/deploy/devkit.tar.zst"
p=images/dev/1.2.3
cat > "$tmp/entry-a.json" <<JSON
{"device": "dev", "version": "1.2.3", "file_path": "$p/img.wic.zst", "zst_path": "$p/img.wic.zst",
 "bmap_path": "$p/img.wic.bmap", "sbom_path": "$p/sbom.spdx.tar.zst", "ota_update_path": "",
 "flashpack_path": "$p/fp.flashpack.tar.zst", "devkit": {"path": "$p/devkit.tar.zst", "sha256": "x"}}
JSON
cat > "$tmp/entry-b.json" <<JSON
{"device": "dev", "version": "1.2.3", "file_path": "$p/img.wic.zst", "sbom_path": "$p/sbom.spdx.tar.zst"}
JSON

out="$tmp/out"
"$here/codesign.sh" --test-url "$stub" "$out" "$tmp/entry-a.json" "$tmp/deploy" "$tmp/flashpack" > /dev/null
"$here/codesign.sh" --test-url "$stub" "$out" "$tmp/entry-b.json" "$tmp/deploy" > /dev/null

for local in deploy/img.wic.zst deploy/img.wic.bmap deploy/sbom.spdx.tar.zst \
             flashpack/fp.flashpack.tar.zst deploy/devkit.tar.zst; do
  digest=$(sha384sum "$tmp/$local" | cut -d' ' -f1)
  object="$p/${local#*/}"
  [[ "$(cat "$out/$object.mldsa.p7s")" == "ml-dsa:$digest" ]] || fail "$object.mldsa.p7s"
  [[ "$(cat "$out/$object.ecdsa.p7s")" == "ecdsa:$digest" ]] || fail "$object.ecdsa.p7s"
done
[[ "$(find "$out" -type f | wc -l)" -eq 10 ]] || fail "expected exactly 10 signature files"
# Shared objects are signed once: 5 files x 2 algorithms.
[[ "$(wc -l < "$tmp/requests.jsonl")" -eq 10 ]] || fail "expected 10 sign calls"
jq -e -s 'all(.[]; .auth == "Bearer test-token" and .body.digest_alg == "sha384"
              and .body.format == "cms" and .body.request_timestamp == true
              and (.body | has("signer_id") | not))' "$tmp/requests.jsonl" > /dev/null \
  || fail "request shape"

# A rate limit, a dropped connection and a 401 are retried.
for mode in 429-once drop-once 401-once; do
  rm -rf "$out"
  echo "$mode" > "$tmp/MODE"
  "$here/codesign.sh" --test-url "$stub" "$out" "$tmp/entry-b.json" "$tmp/deploy" > /dev/null 2>&1 \
    || fail "$mode not retried"
  [[ -s "$out/$p/sbom.spdx.tar.zst.ecdsa.p7s" ]] || fail "no signature after $mode"
done

# A refusal that outlasts the retries fails the run, within the bound.
rm -rf "$out"
echo 403 > "$tmp/MODE"
SECONDS=0
if "$here/codesign.sh" --test-url "$stub" "$out" "$tmp/entry-b.json" "$tmp/deploy" 2> "$tmp/err"; then
  fail "403 did not fail"
fi
(( SECONDS < 150 )) || fail "403 took ${SECONDS}s to fail"
grep -q RULE_NOT_MATCHED "$tmp/err" || fail "403 error body not reported"
grep -q test-token "$tmp/err" && fail "token leaked into the error output"

# A published object with no local bytes fails the run.
echo ok > "$tmp/MODE"
if "$here/codesign.sh" --test-url "$stub" "$out" "$tmp/entry-a.json" "$tmp/deploy" > /dev/null 2>&1; then
  fail "missing local file did not fail"
fi

echo "codesign tests passed"
