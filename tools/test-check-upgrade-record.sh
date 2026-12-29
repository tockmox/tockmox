#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE UPGRADE-RECORD CHECKER GOES RED ON AN INCOMPLETE RECORD, AND GREEN ON A COMPLETE ONE.
#
#   ./tools/test-check-upgrade-record.sh
#
# WHY. tools/check-upgrade-record.sh is the one thing that says a written upgrade
# record proves the upgrade converged and kept its data. A checker that passes
# everything proves nothing, so this script feeds it one complete record and one
# record for each way a record can fall short, and fails unless the checker
# answers as it should: green on the complete one, red on each of the others.
#
# WHAT IT ASSERTS:
#   1. the green fixture passes (exit 0).
#   2. a layer that is not Healthy fails (exit 1), and the failure names the layer.
#   3. a missing after-upgrade data row for chat fails (exit 1), and names it.
#   4. a deviation with no defect or documented marker fails (exit 1).
#   5. a record that declares zero layers, or none at all, fails (exit 1).
#
# WHAT IT DOES NOT PROVE: that the record is true. The checker reads only the
# file it is given; this script proves the checker reads that file the way the
# format says it does, not that anyone's upgrade went well.

set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

CHECK=tools/check-upgrade-record.sh
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

fail=0

# The green record: two versions that differ, nine layers all Healthy, a before
# and an after row for the database and for chat, and one documented deviation.
cat > "$TMP/green.txt" <<'EOF'
# a complete upgrade record
from 0.7.1
to 0.8.0
layers 9
layer database Healthy
layer chat Healthy
layer ingress Healthy
layer identity Healthy
layer storage Healthy
layer monitoring Healthy
layer backup Healthy
layer ai-gateway Healthy
layer console Healthy
data db before 1204 rows, checksum recorded
data db after 1204 rows, checksum matches
data chat before 88 messages, latest id recorded
data chat after 88 messages, latest id matches
deviation documented the console pod was restarted once by hand after the rollout
EOF

# Red 1: one layer is Degraded, not Healthy.
sed 's/^layer monitoring Healthy$/layer monitoring Degraded/' "$TMP/green.txt" > "$TMP/unhealthy.txt"

# Red 2: the chat after-upgrade row is missing.
grep -v '^data chat after' "$TMP/green.txt" > "$TMP/no-row.txt"

# Red 3: a deviation with no marker: the text is there, the defect or documented word is not.
sed 's/^deviation documented .*$/deviation the console pod was restarted once by hand/' "$TMP/green.txt" > "$TMP/unmarked.txt"

# Red 4: zero layers declared and none listed. It reports on nothing, so it proves nothing.
grep -v '^layer ' "$TMP/green.txt" | sed 's/^layers 9$/layers 0/' > "$TMP/zero-layers.txt"

# Red 5: no layers line at all, and no layer lines.
grep -v -e '^layer ' -e '^layers ' "$TMP/green.txt" > "$TMP/no-layers.txt"

run_case() {
  # $1 is the fixture, $2 is the expected exit code, $3 is a word the output must carry, $4 is the case name.
  local out rc indented
  out=$(bash "$CHECK" "$TMP/$1" 2>&1)
  rc=$?
  indented=${out//$'\n'/$'\n    '}
  if [ "$rc" -ne "$2" ]; then
    echo "FAIL $4: exit $rc, want $2"
    echo "    $indented"
    fail=1
    return
  fi
  case "$out" in
    *"$3"*) echo "  ok $4" ;;
    *)
      echo "FAIL $4: output does not name [$3]"
      echo "    $indented"
      fail=1
      ;;
  esac
}

run_case green.txt 0 "ok" "the complete record passes"
run_case unhealthy.txt 1 "Degraded" "a layer that is not Healthy fails and is named"
run_case no-row.txt 1 "chat" "a missing after-upgrade chat row fails and is named"
run_case unmarked.txt 1 "deviation" "an unmarked deviation fails"
run_case zero-layers.txt 1 "layers" "a record with zero layers fails"
run_case no-layers.txt 1 "layers" "a record with no layers line fails"

if [ "$fail" -ne 0 ]; then
  echo "FAIL the upgrade-record checker did not behave as the cases require"
  exit 1
fi
echo "  ok the upgrade-record checker is red on each incomplete record and green on the complete one"
exit 0
