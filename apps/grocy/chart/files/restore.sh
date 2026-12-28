# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Puts one backup into the empty data volume, and checks each file and the database. It runs before Grocy starts.
# It never overwrites: a volume that already holds a database is left as it is.
set -eu
# shellcheck disable=SC1091
. /scripts/store.sh
DATA="${DATA:-/data}"
done_mark="$DATA/.restored"
part="$DATA/.restoring"
if [ -f "$done_mark" ]; then echo "OK: already restored from $(cat "$done_mark")"; exit 0; fi
if [ ! -f "$part" ] && [ -e "$DATA/grocy.db" ]; then
  echo "OK: the volume already holds a database, so nothing was restored"; exit 0
fi
if [ -z "${BACKUP:-}" ]; then
  get latest "$WORK/latest" || { echo "STOP: the store has no backup"; exit 1; }
  BACKUP=$(cut -d' ' -f2 "$WORK/latest")
fi
get "lists/$BACKUP.txt" "$WORK/list" || { echo "STOP: cannot read backup $BACKUP"; exit 1; }
echo "$BACKUP" > "$part"
while IFS= read -r line; do
  h=${line%%  *}; f=${line#*  }
  case "$f" in ./*) ;; *) echo "STOP: unexpected path in backup $BACKUP"; exit 1 ;; esac
  case "/$f/" in */../*) echo "STOP: unexpected path in backup $BACKUP"; exit 1 ;; esac
  if [ -f "$DATA/$f" ] && [ "$(sum "$DATA/$f")" = "$h" ]; then continue; fi
  mkdir -p "$(dirname "$DATA/$f")"
  if [ "$f" = ./grocy.db ]; then
    get "databases/$BACKUP.db.gz" "$WORK/grocy.db.gz" || { echo "STOP: the database is missing from the store"; exit 1; }
    gzip -dc "$WORK/grocy.db.gz" > "$DATA/grocy.db"
  else
    get "files/$h" "$DATA/$f" || { echo "STOP: $f is missing from the store"; exit 1; }
  fi
  [ "$(sum "$DATA/$f")" = "$h" ] || { echo "STOP: $f came back damaged"; exit 1; }
done < "$WORK/list"
php /scripts/db.php check "$DATA/grocy.db"
mv "$part" "$done_mark"
echo "OK: restored backup $BACKUP, $(wc -l < "$WORK/list" | tr -d ' ') file(s), $(php /scripts/db.php count "$DATA/grocy.db")"
