# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Fetches one backup for unpack.py. It runs before Actual starts. A volume that already holds a database is
# left as it is.
set -eu
DATA="${DATA:-/data}"
if [ -f "$DATA/.restored" ]; then echo "OK: already restored from $(cat "$DATA/.restored")"; exit 0; fi
if [ ! -f "$DATA/.restoring" ] && [ -n "$(find "$DATA" -type f -name '*.sqlite' 2>/dev/null | head -n 1)" ]; then
  echo "OK: the volume already holds a database, so nothing was restored"; exit 0
fi
# shellcheck disable=SC1091
. /scripts/store.sh
if [ -z "${BACKUP:-}" ]; then
  get latest "$WORK/latest" || { echo "STOP: the store has no backup"; exit 1; }
  BACKUP=$(cut -d' ' -f2 "$WORK/latest")
fi
get "backups/$BACKUP.tar.gz" "$WORK/data.tar.gz" || { echo "STOP: cannot read backup $BACKUP"; exit 1; }
echo "$BACKUP" > "$WORK/backup"
echo "OK: fetched backup $BACKUP"
