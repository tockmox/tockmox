#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# take: the database, then the files. holds: is the marker's entry in the backup, and its attachment beside the key?
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
ns="$APPTEST_NAMESPACE"
job="vaultwarden-files-apptest-$APPTEST_RUN"

job_ended() {
  local state
  state="$(k -n "$ns" get job "$job" -o 'jsonpath={.status.succeeded}/{.status.conditions[?(@.type=="Failed")].status}')" || return 1
  case "$state" in */True) die "the file backup failed: $(k -n "$ns" logs "job/$job" --tail=1)" ;; 1/*) return 0 ;; esac
  return 1
}

case "${1:-}" in
  take)
    name="$(cnpg_backup "$DB")"
    k -n "$ns" delete job "$job" --ignore-not-found >&2
    k -n "$ns" create job "$job" --from=cronjob/vaultwarden-files-backup >&2
    until_ok 280 "the file backup" job_ended
    k -n "$ns" logs "job/$job" --tail=1 >&2
    printf '%s\n' "$name"
    ;;
  holds)
    [ $# -eq 3 ] || bad_call "backup.sh holds NAME MARKER"
    cnpg_backup_holds "$2" "$DB" vaultwarden "$(entry_of "$3")" || exit 1
    # Two files at least: the server's key and the attachment. The job reads each one back from the store.
    k -n "$ns" logs "job/$job" --tail=1 | grep -E '^OK: ([2-9]|[1-9][0-9]+) file' >&2 || exit 1
    ;;
  *) bad_call "backup.sh take | holds NAME MARKER" ;;
esac
