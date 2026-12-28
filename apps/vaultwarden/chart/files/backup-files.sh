# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Copies Vaultwarden's files to the backup store: attachments, Sends, and the server's own signing key.
#
#   blobs/<sha256>          one object per file content, encrypted, written once and read back
#   manifests/<time>.enc    encrypted: one line per file, "<sha256>  <path>", the format of sha256sum
#   latest                  "<epoch seconds> <manifest> <number of files>", the only thing in plain text
#
# A file that is already in the store is not sent again. No good copy is ever deleted there, so every
# manifest can still be restored in full.
set -eu
# shellcheck disable=SC1091
. /scripts/store.sh
# shellcheck disable=SC1091
. /scripts/crypt.sh
FILES="${FILES:-/files}"
now=$(date -u +%s)
name="manifests/$(date -u +%Y%m%dT%H%M%SZ).enc"

rc=0; get latest "$WORK/latest" || rc=$?
case "$rc" in 0|3) ;; *) exit 1 ;; esac

cd "$FILES"
# The signing key exists from the first start on. Without it, this is a lost volume, not a tidy-up.
[ -s rsa_key.pem ] || { echo "STOP: the server's key is not in the volume. The last backup stays the newest one."; exit 1; }
nl='
'
bad=$(find . -type f -name "*$nl*" | head -n 1)
[ -z "$bad" ] || { echo "STOP: a file has a line break in its name"; exit 1; }
# Not saved: icons (fetched again), half-finished uploads, and the two marks a restore leaves.
find . -type f ! -path './icon_cache/*' ! -path './tmp/*' ! -path ./.restored ! -path ./.restoring \
  | LC_ALL=C sort > "$WORK/files"
: > "$WORK/manifest"
sent=0
while IFS= read -r f; do
  [ -f "$f" ] || continue                      # deleted since the list was made
  h=$(sum "$f")
  c=$(s3 HEAD "blobs/$h" /dev/null) || c="none"
  case "$c" in
    200) ;;
    404) seal "$f" "$WORK/sealed"; put "$WORK/sealed" "blobs/$h" "$(sum "$WORK/sealed")"; sent=$((sent + 1)) ;;
    *) echo "STOP: the store answered HTTP $c"; exit 1 ;;
  esac
  printf '%s  %s\n' "$h" "$f" >> "$WORK/manifest"
done < "$WORK/files"
count=$(wc -l < "$WORK/manifest" | tr -d ' ')
seal "$WORK/manifest" "$WORK/sealed"
put "$WORK/sealed" "$name" "$(sum "$WORK/sealed")"
printf '%s %s %s\n' "$now" "$name" "$count" > "$WORK/latest"
put "$WORK/latest" latest "$(sum "$WORK/latest")"
echo "OK: $count file(s) in $name, $sent new, all encrypted"
