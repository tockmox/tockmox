# shellcheck shell=bash
# SPDX-License-Identifier: Apache-2.0
#
# Helpers for an app's five test scripts. Read it at the top of a script:
#   . "$APPTEST_LIB/app.sh"
# ../README.md says what each helper promises. Nothing here decides that a step passed.

: "${KUBE_CONTEXT:?KUBE_CONTEXT is empty: name the cluster under test}"
: "${APPTEST_LIB:?}" "${APPTEST_TMP:?}" "${APPTEST_RUN:?}" "${APPTEST_NAMESPACE:?}"

APPTEST_COOKIES="$APPTEST_TMP/cookies.txt"
_PLUGIN=barman-cloud.cloudnative-pg.io

# die WORDS... the script failed (exit 1). cannot WORDS... it cannot run here (exit 3, the step is a SKIP).
die() { echo "$*" >&2; exit 1; }
cannot() { echo "$*" >&2; exit 3; }

k() { kubectl --context "$KUBE_CONTEXT" "$@"; }

# until_ok SECONDS WHAT COMMAND... tries the command until it succeeds
until_ok() {
  local end=$((SECONDS + $1)) what="$2"
  shift 2
  until "$@"; do
    [ "$SECONDS" -lt "$end" ] || { echo "$what: not in time" >&2; return 1; }
    sleep "${APPTEST_POLL:-5}"
  done
}

# ---------------------------------------------------------------- the app, as a signed-in person

app_sign_in() { python3 "$APPTEST_LIB/sign_in.py" --start "$1" --cookies "$APPTEST_COOKIES"; }

app_curl() {
  local more=()
  [ -z "${APPTEST_INGRESS_IP:-}" ] || more+=(--connect-to "::${APPTEST_INGRESS_IP}:")
  [ -z "${APPTEST_CA:-}" ] || more+=(--cacert "$APPTEST_CA")
  # ${more[@]+...}: an empty list is an error under set -u in bash 3.2
  curl -sS --noproxy '*' --max-time 60 -b "$APPTEST_COOKIES" -c "$APPTEST_COOKIES" ${more[@]+"${more[@]}"} "$@"
}

# ---------------------------------------------------------------- a CloudNativePG database

# _sql NAMESPACE CLUSTER DATABASE SQL ... on the cluster's primary, as its superuser
_sql() {
  local pod
  pod="$(k -n "$1" get pods -l "cnpg.io/cluster=$2,cnpg.io/instanceRole=primary" \
    -o 'jsonpath={.items[0].metadata.name}')" && [ -n "$pod" ] \
    || { echo "the database $2 in $1 has no primary" >&2; return 1; }
  k -n "$1" exec "$pod" -c postgres -- psql -X -U postgres -d "$3" -tA -v ON_ERROR_STOP=1 -c "$4"
}

# cnpg_has NAMESPACE CLUSTER DATABASE SQL ... 0 when the SQL prints a line, 1 when it does not, 2 when it cannot be read
cnpg_has() {
  local rows
  rows="$(_sql "$@")" || return 2
  [ -n "$rows" ]
}

_backup_done() {
  local phase
  phase="$(k -n "$APPTEST_NAMESPACE" get backups.postgresql.cnpg.io "$1" -o 'jsonpath={.status.phase}')" || return 1
  [ "$phase" != failed ] || die "backup $1 failed"
  [ "$phase" = completed ]
}

# cnpg_backup CLUSTER ... prints the backup's name when it is complete
cnpg_backup() {
  local name="$1-apptest-$APPTEST_RUN" at
  # Everything written up to now is before this point in the database's log. cnpg_backup_holds compares it with the
  # point where the backup ends.
  at="$(_sql "$APPTEST_NAMESPACE" "$1" postgres 'SELECT pg_current_wal_insert_lsn()')" || return 1
  [ -n "$at" ] || { echo "the database did not say where its log is" >&2; return 1; }
  printf '%s\n' "$at" > "$APPTEST_TMP/$name.asked-at"
  k create -f - >&2 <<YAML || return 1
apiVersion: postgresql.cnpg.io/v1
kind: Backup
metadata:
  name: $name
  namespace: $APPTEST_NAMESPACE
  labels: { tockmox.io/app-test: "$APPTEST_RUN" }
spec:
  cluster: { name: $1 }
  method: plugin
  pluginConfiguration: { name: $_PLUGIN }
YAML
  until_ok 600 "backup $name" _backup_done "$name" || return 1
  printf '%s\n' "$name"
}

# cnpg_backup_holds NAME CLUSTER DATABASE SQL ... 0 yes, 1 no
cnpg_backup_holds() {
  local asked ends
  cnpg_has "$APPTEST_NAMESPACE" "$2" "$3" "$4" || { echo "the live database does not have it" >&2; return 1; }
  asked="$(cat "$APPTEST_TMP/$1.asked-at")" || return 1
  ends="$(k -n "$APPTEST_NAMESPACE" get backups.postgresql.cnpg.io "$1" -o 'jsonpath={.status.endLSN}')" || return 1
  [ -n "$ends" ] || { echo "backup $1 does not say where it ends" >&2; return 1; }
  python3 - "$asked" "$ends" <<'PY' || { echo "backup $1 ends at $ends, before $asked" >&2; return 1; }
import sys
asked, ends = ([int(part, 16) for part in lsn.split("/")] for lsn in sys.argv[1:])
sys.exit(0 if ends >= asked else 1)
PY
}

_restored() {
  [ "$(k -n "$1" get clusters.postgresql.cnpg.io "$2" -o 'jsonpath={.status.readyInstances}')" = 1 ] \
    && _sql "$1" "$2" "$3" 'SELECT 1 WHERE NOT pg_is_in_recovery()' 2>/dev/null | grep -x 1 >/dev/null
}

# cnpg_restore NAMESPACE CLUSTER STORE DATABASE OWNER ... a new cluster of the same name, from the store's newest state
cnpg_restore() {
  local into="$1" cluster="$2" store="$3" secret names
  names="$(k -n "$APPTEST_NAMESPACE" get objectstores.barmancloud.cnpg.io "$store" -o json \
    | python3 "$APPTEST_LIB/restore_objects.py" secrets)" || return 1
  for secret in $names; do
    # Straight from one namespace to the other: no file, no output.
    k -n "$APPTEST_NAMESPACE" get secret "$secret" -o json \
      | python3 "$APPTEST_LIB/restore_objects.py" move "$into" "$APPTEST_RUN" | k create -f - >/dev/null || return 1
  done
  k -n "$APPTEST_NAMESPACE" get objectstores.barmancloud.cnpg.io "$store" -o json \
    | python3 "$APPTEST_LIB/restore_objects.py" move "$into" "$APPTEST_RUN" | k create -f - >&2 || return 1
  # The shipped store refuses a namespace it was not told about.
  k create -f - >&2 <<YAML || return 1
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: app-test-store-$APPTEST_RUN
  namespace: tockmox-platform
  labels: { tockmox.io/app-test: "$APPTEST_RUN" }
spec:
  podSelector: { matchLabels: { app.kubernetes.io/name: tockmox-garage } }
  policyTypes: [Ingress]
  ingress:
    - from:
        - namespaceSelector: { matchLabels: { kubernetes.io/metadata.name: $into } }
      ports: [{ protocol: TCP, port: 3900 }]
YAML
  k -n "$APPTEST_NAMESPACE" get clusters.postgresql.cnpg.io "$cluster" -o json \
    | python3 "$APPTEST_LIB/restore_objects.py" cluster "$into" "$APPTEST_RUN" "$store" "$4" "$5" \
    | k create -f - >&2 || return 1
  until_ok 840 "the restored database $cluster" _restored "$into" "$cluster" "$4"
}
