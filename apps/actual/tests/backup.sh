#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# take: the backup job, started now. holds: is the marker's budget in that backup? The backup is read from the
# store into an empty folder, with the restore's own scripts.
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
    job="actual-backup-$APPTEST_RUN"
    k -n "$ns" create job "$job" --from=cronjob/actual-backup >&2
    until_ok 280 "the backup" job_ended "$job"
    said="$(last_line "$job")"
    echo "$said" >&2
    [ "$(cat "$APPTEST_TMP/$job")" = good ] || die "the backup failed: $said"
    printf '%s\n' "$said" | sed -n 's/^OK: backup \([0-9TZ]*\),.*/\1/p'
    ;;
  holds)
    [ $# -eq 3 ] || bad_call "backup.sh holds NAME MARKER"
    plain "$3"
    job="actual-look-$APPTEST_RUN"
    # shellcheck disable=SC2016  # $HAS is for the shell in the pod
    k -n "$ns" create job "$job" --from=cronjob/actual-backup --dry-run=client -o json | python3 -c '
import json, sys
job = json.load(sys.stdin)
spec = job["spec"]["template"]["spec"]
job["spec"]["backoffLimit"] = 0
fetch, look = spec["containers"][0], spec["initContainers"][0]
fetch["name"], look["name"] = "fetch", "look"
fetch["command"] = ["/bin/sh", "/scripts/restore.sh"]
fetch["env"] += [{"name": "DATA", "value": "/tmp/look"}, {"name": "BACKUP", "value": sys.argv[1]}]
look["command"] = ["/bin/sh", "-c", "mkdir /tmp/look && python3 /scripts/unpack.py && python3 -c \"$HAS\" /tmp/look && echo found || echo not found"]
look["env"] = [{"name": n, "value": v} for n, v in (("DATA", "/tmp/look"), ("MARKER", sys.argv[2]), ("HAS", sys.argv[3]))]
spec["initContainers"], spec["containers"] = [fetch], [look]
print(json.dumps(job))' "$2" "$3" "$HAS" | k create -f - >&2
    until_ok 280 "reading the backup" job_ended "$job"
    k -n "$ns" logs "job/$job" --tail=3 >&2
    [ "$(last_line "$job")" = found ]
    ;;
  *) bad_call "backup.sh take | holds NAME MARKER" ;;
esac
