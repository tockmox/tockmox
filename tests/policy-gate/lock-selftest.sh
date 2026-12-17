#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The hashed-lock checks can go red: P3 in tools/check-action-pins.sh and
# tools/check-policy-gate-lock.sh, each run on a fixture tree.
#
#   bash tests/policy-gate/lock-selftest.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
pins="$(pwd)/tools/check-action-pins.sh"
lockchk="$(pwd)/tools/check-policy-gate-lock.sh"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
H=$(printf '%064d' 0)

mk() {
  rm -rf "$tmp/t"; mkdir -p "$tmp/t/.github/workflows" "$tmp/t/tools" "$tmp/t/install" "$tmp/t/charts/tockmox-ai"
  printf 'dependencies:\n  - name: litellm-helm\n    alias: litellm\n    version: "1.2.3"\n    repository: "oci://example"\n' > "$tmp/t/charts/tockmox-ai/Chart.yaml"
}
lock() { printf '%s\n' "$1" > "$tmp/t/tools/requirements-policy-gate.txt"; }
# run name script want-exit pattern
run() {
  local out rc=0
  out=$(bash "$2" --root "$tmp/t" 2>&1) || rc=$?
  if [ "$rc" != "$3" ]; then echo "FAIL: $1: exit $rc, wanted $3: $out"; exit 1; fi
  if [ -n "$4" ]; then printf '%s' "$out" | grep -- "$4" >/dev/null || { echo "FAIL: $1: no match for '$4': $out"; exit 1; }; fi
  echo "ok: $1"
}
GOODLOCK=$'litellm==1.2.3 \\\n    --hash=sha256:'$H$'\npyyaml==6.0.2 \\\n    --hash=sha256:'$H

mk; lock "$GOODLOCK"
printf '  - run: pip install litellm==1.2.3\n' > "$tmp/t/.github/workflows/w.yaml"
run "P3 refuses an unhashed workflow install, naming file and line" "$pins" 1 "FAIL P3: .github/workflows/w.yaml:1"

mk; lock "$GOODLOCK"
printf '  - run: pip install --require-hashes -r tools/requirements-policy-gate.txt\n' > "$tmp/t/.github/workflows/w.yaml"
run "P3 passes a hashed install from the lock" "$pins" 0 ""

mk; printf '  - run: pip install litellm==1.2.3\n' > "$tmp/t/.github/workflows/w.yaml"
run "P3 only warns while there is no lock" "$pins" 0 "WARN P3: .github/workflows/w.yaml:1"

mk; run "the lock check is skipped when there is no lock" "$lockchk" 0 "SKIPPED: no lock yet"

mk; lock "$GOODLOCK"
run "a fully hashed lock at the chart's litellm version passes" "$lockchk" 0 "ok:"

mk; lock $'litellm==1.2.3 \\\n    --hash=sha256:'"$H"$'\npyyaml==6.0.2'
run "a requirement line with no hash is refused" "$lockchk" 1 "FAIL .*:3: .pyyaml==6.0.2. has no --hash"

mk; lock $'litellm==9.9.9 \\\n    --hash=sha256:'"$H"$'\npyyaml==6.0.2 \\\n    --hash=sha256:'"$H"
run "a litellm pin that differs from the chart is refused" "$lockchk" 1 "litellm is pinned to 9.9.9 but the chart vendors 1.2.3"

echo "lock-selftest: ok"
