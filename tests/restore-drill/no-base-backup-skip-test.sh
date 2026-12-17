#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Run the RENDERED model-gateway restore drill against a stand-in kubectl and a
# stand-in object store, with NO completed base backup and a recovery Job that
# fails on every retry (what a fresh install looks like before its first
# backup), and assert what the drill records.
#
#   bash tests/restore-drill/no-base-backup-skip-test.sh
#
# S1  No completed Backup and failing full-recovery pods: the drill ends within
#     a minute, exits 0, and its register row is a SKIP that names the missing
#     base backup (and still ends in backup=none). It does not wait out the 900 s
#     readiness timeout to record a FAIL.
# S2  The same failing pods WITH a completed Backup to pin are not a SKIP: a
#     restore that fails with a backup on record is a FAIL.
#
# LIMIT: stand-ins for kubectl and the store; a real CNPG recovery Job failing
# with "no target backup found" is the fresh-install lab proof, not this test.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
for c in helm python3 jq timeout sha256sum; do
  command -v "$c" >/dev/null 2>&1 || { echo "no-base-backup-skip: $c missing" >&2; echo "SKIPPED: $c is not on PATH" >&2; exit 2; }
done
python3 -c 'import yaml' 2>/dev/null || { echo "no-base-backup-skip: python3 PyYAML missing" >&2; echo "SKIPPED: python3 has no PyYAML" >&2; exit 2; }

T=$(mktemp -d "${TMPDIR:-/tmp}/drill-skip.XXXXXX"); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin"

helm template t charts/tockmox-ai -f ci/values.yaml --set modelGateway.database.backup.enabled=true > "$T/ai.yaml" 2>"$T/ai.err" \
  || { cat "$T/ai.err" >&2; exit 1; }
python3 - "$T" <<'PY' || exit 1
import sys, yaml
t = sys.argv[1]
for d in yaml.safe_load_all(open(t + "/ai.yaml")):
    if d and d["kind"] == "CronJob" and d["metadata"]["name"].endswith("-drill"):
        open(t + "/drill.sh", "w").write(d["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]["args"][0])
PY
[ -s "$T/drill.sh" ] || { echo "no-base-backup-skip: the drill CronJob did not render" >&2; exit 1; }
# the register's scratch files live in an emptyDir in the pod; here, under the scratch directory
sed "s#^REG_TMP=/tmp/drill-register\$#REG_TMP=$T/drill-register#" "$T/drill.sh" > "$T/drill.run.sh"

# Stand-in kubectl: no Backup unless backups.json says so, two failed full-recovery pods,
# and a readiness wait that outlasts the test (it fails after WAIT_SLEEP seconds).
cat > "$T/bin/kubectl" <<'SH'
#!/bin/sh
case "$*" in
  *"get backups.postgresql.cnpg.io"*) cat "$STUB_DIR/backups.json" ;;
  *"get pods"*) cat "$STUB_DIR/pods.json" ;;
  *apply\ -f*) cat > "$STUB_DIR/applied.yaml" ;;
  *" wait "*) sleep "${WAIT_SLEEP:-20}"; echo "error: timed out waiting for the condition" >&2; exit 1 ;;
esac
exit 0
SH
# Stand-in store: PUT keeps the body, GET returns it, both answer 200.
cat > "$T/bin/curl" <<'SH'
#!/bin/sh
out=""; body=""; method=GET; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o) out="$2"; shift ;;
    -T) body="$2"; shift ;;
    -X) method="$2"; shift ;;
    -w|--max-time|--aws-sigv4|--user|-H) shift ;;
    -*) ;;
    *) url="$1" ;;
  esac
  shift
done
key="$STUB_DIR/store/$(printf '%s' "$url" | tr '/:' '__')"
mkdir -p "$STUB_DIR/store"
if [ "$method" = PUT ]; then cp "$body" "$key"; : > "$out"; else cp "$key" "$out" 2>/dev/null || { printf 404; exit 0; }; fi
printf 200
SH
chmod +x "$T/bin/kubectl" "$T/bin/curl"

export REG_ENDPOINT=http://store.invalid REG_BUCKET=tockmox-drill-register REG_AK=ak REG_SK=sk REG_REGION=garage \
  REG_JOB=tockmox-drill-1 REG_CHART_VERSION=tockmox-test-0

PODS2='{"items":[{"status":{"phase":"Failed"}},{"status":{"phase":"Failed"}}]}'
BACKUP='{"items":[{"spec":{"cluster":{"name":"tockmox-litellm-db"}},"status":{"phase":"completed","backupId":"20260928T030000","stoppedAt":"2026-09-28T03:01:00Z"}}]}'

run() { # name backups.json: one drill run; sets D (its dir), RC and SECS
  D="$T/$1"; mkdir -p "$D"; printf '%s' "$2" > "$D/backups.json"; printf '%s' "$PODS2" > "$D/pods.json"
  local s; s=$(date +%s); RC=0
  env STUB_DIR="$D" WAIT_SLEEP=20 PATH="$T/bin:$PATH" timeout 60 sh "$T/drill.run.sh" > "$D/out" 2>&1 || RC=$?
  SECS=$(( $(date +%s) - s ))
}

rc=0
run s1 '{"items":[]}'
row=$(grep -m1 '^register: [0-9]' "$T/s1/out" || true)
if [ "$RC" -eq 0 ] && [ "$SECS" -lt 60 ] && printf '%s' "$row" | grep ' SKIP .*base backup.* backup=none$' >/dev/null; then
  echo "  ok   S1 no base backup and failing recovery pods: a SKIP row naming the missing base backup, in ${SECS}s"
else
  echo "  FAIL S1 want exit 0 inside a minute and a SKIP row naming the missing base backup; got exit $RC in ${SECS}s, row: ${row:-none}"
  tail -3 "$T/s1/out"; rc=1
fi

run s2 "$BACKUP"
row=$(grep -m1 '^register: [0-9]' "$T/s2/out" || true)
if [ "$RC" -ne 0 ] && printf '%s' "$row" | grep ' FAIL ' >/dev/null && ! printf '%s' "$row" | grep SKIP >/dev/null; then
  echo "  ok   S2 failing recovery pods with a completed backup on record stay a FAIL"
else
  echo "  FAIL S2 want a FAIL row and a non-zero exit; got exit $RC, row: ${row:-none}"; rc=1
fi
exit $rc
