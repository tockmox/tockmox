#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Run tools/check-three-node-plan.sh against fixture trees and assert what it says.
#
#   bash tests/three-node/three-node-plan-test.sh
#
# S1  A tree with no three-node plan file: red, and the reason names the missing file.
# S2  A plan that lacks one of P17 to P20: red, and the reason names that row.
# S3  A plan with all four rows (kube-bench on etcd, loss of one etcd member,
#     Longhorn RF=3 rebuild, MetalLB L2 failover): green.
#
# LIMIT: this checks that the plan names the four proofs, not that any of them runs.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
CHECK="$PWD/tools/check-three-node-plan.sh"
[ -f "$CHECK" ] || { echo "three-node-plan-test: tools/check-three-node-plan.sh is missing" >&2; exit 1; }

T=$(mktemp -d "${TMPDIR:-/tmp}/three-node-plan.XXXXXX"); trap 'rm -rf "$T"' EXIT
rc=0

# run NAME ROOT: one check run against a fixture root; sets RC and OUT
run() {
  RC=0; OUT="$T/$1.out"
  THREE_NODE_ROOT="$2" bash "$CHECK" > "$OUT" 2>&1 || RC=$?
}

# S1: no plan
mkdir -p "$T/none/tests/three-node"
run s1 "$T/none"
if [ "$RC" -ne 0 ] && grep -q 'plan file is missing' "$T/s1.out"; then
  echo "  ok   S1 no plan file: red, naming the missing file"
else
  echo "  FAIL S1 want a non-zero exit naming the missing plan file; got exit $RC"; tail -3 "$T/s1.out"; rc=1
fi

# S2: plan without P20
mkdir -p "$T/partial/tests/three-node"
cat > "$T/partial/tests/three-node/PLAN.md" <<'EOF'
# Three-node harness plan

| Path | Proof |
|---|---|
| P17 | kube-bench on etcd |
| P18 | loss of one etcd member |
| P19 | Longhorn RF=3 rebuild |
EOF
run s2 "$T/partial"
if [ "$RC" -ne 0 ] && grep -q 'P20' "$T/s2.out" && ! grep -q 'P17\|P18\|P19' "$T/s2.out"; then
  echo "  ok   S2 plan without P20: red, naming only P20"
else
  echo "  FAIL S2 want a non-zero exit naming only P20; got exit $RC"; tail -3 "$T/s2.out"; rc=1
fi

# S3: plan with all four rows
mkdir -p "$T/full/tests/three-node"
cat > "$T/full/tests/three-node/PLAN.md" <<'EOF'
# Three-node harness plan

| Path | Proof |
|---|---|
| P17 | kube-bench on etcd |
| P18 | loss of one etcd member |
| P19 | Longhorn RF=3 rebuild |
| P20 | MetalLB L2 failover |
EOF
run s3 "$T/full"
if [ "$RC" -eq 0 ]; then
  echo "  ok   S3 plan with P17 to P20: green"
else
  echo "  FAIL S3 want exit 0; got exit $RC"; tail -3 "$T/s3.out"; rc=1
fi
exit "$rc"
