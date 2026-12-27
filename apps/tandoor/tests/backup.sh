#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# take: the database, then the photos. holds: is the marker's recipe, with its photo, in both?
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
ns="$APPTEST_NAMESPACE"
job="tandoor-media-apptest-$APPTEST_RUN"

job_ended() {
  local state
  state="$(k -n "$ns" get job "$job" -o 'jsonpath={.status.succeeded}/{.status.conditions[?(@.type=="Failed")].status}')" || return 1
  case "$state" in */True) die "the photo backup failed: $(k -n "$ns" logs "job/$job" --tail=1)" ;; 1/*) return 0 ;; esac
  return 1
}

case "${1:-}" in
  take)
    name="$(cnpg_backup "$DB")"
    k -n "$ns" delete job "$job" --ignore-not-found >&2
    k -n "$ns" create job "$job" --from=cronjob/tandoor-media-backup >&2
    until_ok 280 "the photo backup" job_ended
    k -n "$ns" logs "job/$job" --tail=1 >&2
    printf '%s\n' "$name"
    ;;
  holds)
    [ $# -eq 3 ] || bad_call "backup.sh holds NAME MARKER"
    cnpg_backup_holds "$2" "$DB" tandoor "$(photo_of "$3")" || exit 1
    # The job checks every photo against what the store gives back, and its last line counts them.
    k -n "$ns" logs "job/$job" --tail=1 | grep -E '^OK: [1-9][0-9]* file' >&2 || exit 1
    ;;
  *) bad_call "backup.sh take | holds NAME MARKER" ;;
esac
