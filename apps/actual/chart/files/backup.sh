# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Sends the archive that snapshot.py made to the backup store.
#
#   backups/<time>.tar.gz  everything Actual keeps
#   history                "<epoch seconds> <time>", one line per backup that is kept, the newest last
#   latest                 the last line of history
#
# Archives older than KEEP_DAYS are deleted, and only after the new one was read back.
set -eu
# shellcheck disable=SC1091
. /scripts/store.sh
KEEP_DAYS="${KEEP_DAYS:-14}"
now=$(date -u +%s)
stamp=$(cat "$WORK/stamp")
databases=$(cat "$WORK/databases")

rc=0; get history "$WORK/history" || rc=$?
case "$rc" in 0) ;; 3) : > "$WORK/history" ;; *) exit 1 ;; esac
put "$WORK/data.tar.gz" "backups/$stamp.tar.gz"

printf '%s %s\n' "$now" "$stamp" >> "$WORK/history"
printf '%s %s\n' "$now" "$stamp" > "$WORK/latest"
put "$WORK/latest" latest
oldest=$((now - KEEP_DAYS * 86400))
: > "$WORK/kept"
while read -r at old; do
  if [ "$at" -ge "$oldest" ]; then echo "$at $old" >> "$WORK/kept"; continue; fi
  c=$(s3 DELETE "backups/$old.tar.gz" /dev/null) || c="none"
  case "$c" in 200 | 204 | 404) ;; *) echo "STOP: the store did not delete $old (HTTP $c)"; exit 1 ;; esac
done < "$WORK/history"
put "$WORK/kept" history
echo "OK: backup $stamp, $databases database(s)"
