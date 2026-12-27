# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Copies the photos to the backup store.
#
#   blobs/<sha256>          one object per file content, written once and read back
#   manifests/<time>.txt    one line per file: "<sha256>  <path>", the format of sha256sum
#   latest                  "<epoch seconds> <manifest> <number of files>"
#
# A photo that is already in the store is not sent again. No good copy is ever deleted there, so
# every manifest can still be restored in full.
set -eu
# shellcheck disable=SC1091
. /scripts/store.sh
MEDIA="${MEDIA:-/media}"
now=$(date -u +%s)
name="manifests/$(date -u +%Y%m%dT%H%M%SZ).txt"

rc=0; get latest "$WORK/latest" || rc=$?
case "$rc" in 0) before=$(cut -d' ' -f3 "$WORK/latest") ;; 3) before=0 ;; *) exit 1 ;; esac

cd "$MEDIA"
nl='
'
bad=$(find . -type f -name "*$nl*" | head -n 1)
[ -z "$bad" ] || { echo "STOP: a file has a line break in its name: $bad"; exit 1; }
# Two marks that a restore leaves are not photos.
find . -type f ! -path ./.restored ! -path ./.restoring | LC_ALL=C sort > "$WORK/files"
: > "$WORK/manifest"
sent=0
while IFS= read -r f; do
  [ -f "$f" ] || continue                      # deleted since the list was made
  h=$(sum "$f")
  c=$(s3 HEAD "blobs/$h" /dev/null) || c="none"
  case "$c" in
    200) ;;
    404) put "$f" "blobs/$h" "$h"; sent=$((sent + 1)) ;;
    *) echo "STOP: the store answered HTTP $c"; exit 1 ;;
  esac
  printf '%s  %s\n' "$h" "$f" >> "$WORK/manifest"
done < "$WORK/files"
count=$(wc -l < "$WORK/manifest" | tr -d ' ')

# An empty folder after a backup that had photos is a lost volume, not a tidy-up. Keep the good backup newest.
if [ "$count" -eq 0 ] && [ "$before" -gt 0 ]; then
  echo "STOP: there are no photos, and the last backup had $before. The last backup stays the newest one."
  exit 1
fi
put "$WORK/manifest" "$name" "$(sum "$WORK/manifest")"
printf '%s %s %s\n' "$now" "$name" "$count" > "$WORK/latest"
put "$WORK/latest" latest "$(sum "$WORK/latest")"
echo "OK: $count file(s) in $name, $sent new"
