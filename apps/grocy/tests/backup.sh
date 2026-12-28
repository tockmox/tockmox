#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# take: the backup job, started now. holds: is the marker's task in that backup, and its upload? The backup is read
# from the store into an empty folder, with the restore's own script.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
ns="$APPTEST_NAMESPACE"

job_ended() {
  local state
  state="$(k -n "$ns" get job "$1" -o 'jsonpath={.status.succeeded}/{.status.conditions[?(@.type=="Failed")].status}')" || return 1
  case "$state" in */True) echo failed > "$APPTEST_TMP/$1"; return 0 ;; 1/*) echo good > "$APPTEST_TMP/$1"; return 0 ;; esac
  return 1
}
last_line() { k -n "$ns" logs "job/$1" --tail=1; }

case "${1:-}" in
  take)
    job="grocy-backup-$APPTEST_RUN"
    k -n "$ns" create job "$job" --from=cronjob/grocy-backup >&2
    until_ok 280 "the backup" job_ended "$job"
    said="$(last_line "$job")"
    echo "$said" >&2
    [ "$(cat "$APPTEST_TMP/$job")" = good ] || die "the backup failed: $said"
    printf '%s\n' "$said" | sed -n 's/^OK: backup \([0-9TZ]*\),.*/\1/p'
    ;;
  holds)
    [ $# -eq 3 ] || bad_call "backup.sh holds NAME MARKER"
    plain "$3"
    job="grocy-look-$APPTEST_RUN"
    # shellcheck disable=SC2016  # $HAS is for the shell in the pod
    k -n "$ns" create job "$job" --from=cronjob/grocy-backup --dry-run=client -o json | python3 -c '
import json, sys
job = json.load(sys.stdin)
spec = job["spec"]["template"]["spec"]
job["spec"]["backoffLimit"] = 0
box = spec["containers"][0]
box["command"] = ["/bin/sh", "-c", "mkdir /tmp/look && sh /scripts/restore.sh && php -r \"$HAS\" && echo found || echo not found"]
box["env"] += [{"name": n, "value": v} for n, v in
               (("DATA", "/tmp/look"), ("BACKUP", sys.argv[1]), ("MARKER", sys.argv[2]), ("HAS", sys.argv[3]))]
print(json.dumps(job))' "$2" "$3" "$HAS" | k create -f - >&2
    until_ok 280 "reading the backup" job_ended "$job"
    k -n "$ns" logs "job/$job" --tail=3 >&2
    [ "$(last_line "$job")" = found ]
    ;;
  *) bad_call "backup.sh take | holds NAME MARKER" ;;
esac
