#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE F1c CHECK GOES RED WHEN A PREREQUISITE OF THE MIGRATIONS JOB IS IN A LATER WAVE THAN THE JOB.
#
#   ./tools/test_f1c_prerequisites.sh
#
# WHY. The migrations Job is an Argo Sync hook at wave -1, and the database it
# connects to, the CNPG Cluster, is at the same wave. A Cluster moved to a later
# wave is applied after the Job has already run against nothing. F1c asserts the
# Job's prerequisites are no later than the Job, and this script proves it: it
# plants that fault in a copy of the chart and fails unless the checker goes red
# on it, and stays green on the chart as shipped.
#
# WHAT IT ASSERTS:
#   1. the chart as shipped passes F1c.
#   2. the Cluster planted at wave 0, after the Job at -1, fails F1c (exit 1),
#      and the failure names the Cluster.
#
# The plant edits a COPY of the chart in a temp directory; the chart in the
# repository is never changed. BSD sed has no portable -i, so the copy is
# written through a temp file, as tools/check-upgrade-safety.sh does.

set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

CHECK=tools/check-upgrade-safety.sh
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

fail=0

# The shipped chart: F1c must say it is green.
shipped=$(AI_CHART=charts/tockmox-ai bash "$CHECK" 2>&1)
case "$shipped" in
  *"ok F1c"*) echo "  ok the chart as shipped passes F1c" ;;
  *)
    echo "FAIL the chart as shipped does not pass F1c"
    echo "$shipped" | grep -E 'F1c' | sed 's/^/    /'
    fail=1
    ;;
esac

# The planted fault: the Cluster's sync wave goes from -1 to 0, a later wave than the Job.
cp -R charts/tockmox-ai "$TMP/ai-chart"
sed '/^kind: Cluster$/,/sync-wave/ s/"-1"/"0"/' "$TMP/ai-chart/templates/litellm-db.yaml" > "$TMP/litellm-db.yaml"
mv "$TMP/litellm-db.yaml" "$TMP/ai-chart/templates/litellm-db.yaml"

planted=$(AI_CHART="$TMP/ai-chart" bash "$CHECK" 2>&1)
rc=$?
if [ "$rc" -eq 0 ]; then
  echo "FAIL F1c passed with the database Cluster in a later wave than the migrations Job"
  fail=1
elif ! printf '%s\n' "$planted" | grep -F 'FAIL F1c' >/dev/null; then
  echo "FAIL the checker failed, but not with the F1c message"
  printf '%s\n' "$planted" | sed 's/^/    /'
  fail=1
elif ! printf '%s\n' "$planted" | grep -F 'tockmox-litellm-db' >/dev/null; then
  echo "FAIL F1c is red but does not name the database Cluster"
  fail=1
else
  echo "  ok F1c goes red when the database Cluster is in a later wave than the migrations Job"
fi

if [ "$fail" -ne 0 ]; then
  echo "FAIL F1c did not behave as the cases require"
  exit 1
fi
echo "  ok F1c is green on the shipped chart and red on the planted fault"
exit 0
