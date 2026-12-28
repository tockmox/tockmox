# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Copies all of Grocy to the backup store: the database, the uploads and the settings.
#
#   files/<sha256>          one object per upload or settings file, written once and read back
#   databases/<time>.db.gz  the database, made with SQLite's own online backup and checked
#   lists/<time>.txt        what belongs together: "<sha256>  <path>", the format of sha256sum
#   history                 "<epoch seconds> <time>", one line per backup that is kept, the newest last
#   latest                  the last line of history, and the number of files
#
# Databases and lists older than KEEP_DAYS are deleted. Uploads are not, so every list can be restored in full.
set -eu
# shellcheck disable=SC1091
. /scripts/store.sh
DATA="${DATA:-/data}"
KEEP_DAYS="${KEEP_DAYS:-14}"
now=$(date -u +%s)
stamp=$(date -u +%Y%m%dT%H%M%SZ)

[ -s "$DATA/grocy.db" ] || { echo "STOP: there is no database in the volume. The last backup stays the newest one."; exit 1; }
rc=0; get history "$WORK/history" || rc=$?
case "$rc" in 0) ;; 3) : > "$WORK/history" ;; *) exit 1 ;; esac

php /scripts/db.php copy "$DATA/grocy.db" "$WORK/grocy.db"
db_sum=$(sum "$WORK/grocy.db")
gzip -c "$WORK/grocy.db" > "$WORK/grocy.db.gz"
put "$WORK/grocy.db.gz" "databases/$stamp.db.gz"

cd "$DATA"
nl='
'
bad=$(find . -type f -name "*$nl*" | head -n 1)
[ -z "$bad" ] || { echo "STOP: a file has a line break in its name"; exit 1; }
# Not saved: the live database (its copy is above), pages that Grocy makes again, the image's own copies of the
# database, and the two marks a restore leaves.
find . -type f ! -name 'grocy.db*' ! -path './viewcache/*' ! -path './backups/*' ! -path ./.restored ! -path ./.restoring \
  | LC_ALL=C sort > "$WORK/files"
printf '%s  ./grocy.db\n' "$db_sum" > "$WORK/list"
sent=0
while IFS= read -r f; do
  [ -f "$f" ] || continue                      # deleted since the list was made
  h=$(sum "$f")
  c=$(s3 HEAD "files/$h" /dev/null) || c="none"
  case "$c" in
    200) ;;
    404) put "$f" "files/$h"; sent=$((sent + 1)) ;;
    *) echo "STOP: the store answered HTTP $c"; exit 1 ;;
  esac
  printf '%s  %s\n' "$h" "$f" >> "$WORK/list"
done < "$WORK/files"
count=$(wc -l < "$WORK/list" | tr -d ' ')
put "$WORK/list" "lists/$stamp.txt"

# The new backup counts from here on. Only then do old ones go.
printf '%s %s\n' "$now" "$stamp" >> "$WORK/history"
printf '%s %s %s\n' "$now" "$stamp" "$count" > "$WORK/latest"
put "$WORK/latest" latest
oldest=$((now - KEEP_DAYS * 86400))
: > "$WORK/kept"
while read -r at old; do
  if [ "$at" -ge "$oldest" ]; then echo "$at $old" >> "$WORK/kept"; continue; fi
  for gone in "lists/$old.txt" "databases/$old.db.gz"; do
    c=$(s3 DELETE "$gone" /dev/null) || c="none"
    case "$c" in 200 | 204 | 404) ;; *) echo "STOP: the store did not delete $gone (HTTP $c)"; exit 1 ;; esac
  done
done < "$WORK/history"
put "$WORK/kept" history
echo "OK: backup $stamp, the database and $((count - 1)) other file(s), $sent new"
