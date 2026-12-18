#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE THREE-NODE HARNESS HAS A PLAN, AND THE PLAN NAMES ITS FOUR PROOFS.
#
#   ./tools/check-three-node-plan.sh
#   THREE_NODE_ROOT=DIR ./tools/check-three-node-plan.sh   look for the plan under DIR
#
# Passes when tests/three-node/PLAN.md exists and carries a row for each of:
#
#   P17  kube-bench on etcd
#   P18  loss of one etcd member
#   P19  Longhorn RF=3 rebuild
#   P20  MetalLB L2 failover
#
# A row is a line that starts with its id (after an optional table bar) and
# names its proof. Fails with the missing file or the missing rows named.
#
# NOT CHECKED: that any of the four runs. This reads the plan, not a cluster.
set -uo pipefail
ROOT="${THREE_NODE_ROOT:-$(cd "$(dirname "$0")/.." && pwd)}"
PLAN="$ROOT/tests/three-node/PLAN.md"

if [ ! -f "$PLAN" ]; then
  echo "check-three-node-plan: FAIL the three-node plan file is missing: tests/three-node/PLAN.md" >&2
  exit 1
fi

missing=""
want() { # id, pattern the row must name
  if ! grep -Eqi "^[|[:space:]]*$1([^0-9].*)?$2" "$PLAN"; then missing="$missing $1"; fi
}
want P17 'kube-bench'
want P18 'etcd member'
want P19 'longhorn'
want P20 'metallb'

if [ -n "$missing" ]; then
  echo "check-three-node-plan: FAIL tests/three-node/PLAN.md lacks the row for:$missing" >&2
  exit 1
fi
echo "check-three-node-plan: ok (P17 to P20 present)"
