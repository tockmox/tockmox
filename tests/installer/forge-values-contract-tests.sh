#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Standalone: bash tests/installer/forge-values-contract-tests.sh
#
# HERMETIC: reads docs/administration/values-contract.md only. The built-in forge's
# interface is promised `stable` in a four-row table there: the in-cluster repository
# address, the approvers mapping, the `Approved-by:` line, the off-site copy's format.
# This fails when a row is missing. It then runs the same check on a temporary copy
# with one row deleted, and that run must fail: the test passes only when the deletion
# is caught.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
CONTRACT="${1:-$REPO_ROOT/docs/administration/values-contract.md}"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

# One fixed string per promise row, each the start of its table line.
ROWS=(
  '| The in-cluster repository address |'
  '| The approvers mapping |'
  "| The \`Approved-by:\` line |"
  "| The off-site copy's format |"
)

# check_rows FILE: print each missing row, return 1 if any is missing.
check_rows() {
  local file="$1" row rc=0
  for row in "${ROWS[@]}"; do
    if ! grep -qF -- "$row" "$file"; then
      echo "missing promise row: $row"
      rc=1
    fi
  done
  return "$rc"
}

FAILED=0
pass() { echo "ok   $1"; }
fail() { echo "FAIL $1"; FAILED=1; }

[ -f "$CONTRACT" ] || { echo "FAIL no such file: $CONTRACT"; exit 1; }

if check_rows "$CONTRACT" >"$WORK/head.out"; then
  pass "all four forge promise rows are in the values contract"
else
  fail "a forge promise row is missing from the values contract"
  cat "$WORK/head.out"
fi

# Self-check: with each row deleted in turn, the check must fail.
i=0
for row in "${ROWS[@]}"; do
  i=$((i + 1))
  copy="$WORK/contract-$i.md"
  grep -vF -- "$row" "$CONTRACT" >"$copy" || true
  if check_rows "$copy" >"$WORK/del-$i.out"; then
    fail "deleting row $i was not caught"
  else
    pass "deleting row $i is caught"
  fi
done

exit "$FAILED"
