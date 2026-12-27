# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Puts the files of one backup into the empty file volume, and checks each one. It runs before the
# application starts. It never overwrites: a volume that already holds files is left as it is.
set -eu
# shellcheck disable=SC1091
. /scripts/store.sh
# shellcheck disable=SC1091
. /scripts/crypt.sh
FILES="${FILES:-/files}"
done_mark="$FILES/.restored"
part="$FILES/.restoring"
if [ -f "$done_mark" ]; then echo "OK: already restored from $(cat "$done_mark")"; exit 0; fi
if [ ! -f "$part" ] && [ -n "$(find "$FILES" -type f | head -n 1)" ]; then
  echo "OK: the volume already holds files, so nothing was restored"; exit 0
fi
if [ -z "${MANIFEST:-}" ]; then
  get latest "$WORK/latest" || { echo "STOP: the store has no file backup"; exit 1; }
  MANIFEST=$(cut -d' ' -f2 "$WORK/latest")
fi
get "$MANIFEST" "$WORK/sealed" || { echo "STOP: cannot read $MANIFEST"; exit 1; }
unseal "$WORK/sealed" "$WORK/manifest" || { echo "STOP: the backup key does not open $MANIFEST. It has to be the key the backup was made with."; exit 1; }
echo "$MANIFEST" > "$part"
while IFS= read -r line; do
  h=${line%%  *}; f=${line#*  }
  case "$f" in ./*) ;; *) echo "STOP: unexpected path in $MANIFEST"; exit 1 ;; esac
  case "/$f/" in */../*) echo "STOP: unexpected path in $MANIFEST"; exit 1 ;; esac
  if [ -f "$FILES/$f" ] && [ "$(sum "$FILES/$f")" = "$h" ]; then continue; fi
  mkdir -p "$(dirname "$FILES/$f")"
  get "blobs/$h" "$WORK/sealed" || { echo "STOP: $f is missing from the store"; exit 1; }
  unseal "$WORK/sealed" "$FILES/$f" || { echo "STOP: the backup key does not open $f"; exit 1; }
  [ "$(sum "$FILES/$f")" = "$h" ] || { echo "STOP: $f came back damaged"; exit 1; }
done < "$WORK/manifest"
mv "$part" "$done_mark"
echo "OK: restored $(wc -l < "$WORK/manifest" | tr -d ' ') file(s) from $MANIFEST"
