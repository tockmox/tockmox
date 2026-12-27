# shellcheck shell=sh
# SPDX-License-Identifier: Apache-2.0
# Puts the photos of one backup into the empty photo volume, and checks each one. It runs before the
# application starts. It never overwrites: a volume that already holds photos is left as it is.
set -eu
# shellcheck disable=SC1091
. /scripts/store.sh
MEDIA="${MEDIA:-/media}"
done_mark="$MEDIA/.restored"
part="$MEDIA/.restoring"
if [ -f "$done_mark" ]; then echo "OK: already restored from $(cat "$done_mark")"; exit 0; fi
if [ ! -f "$part" ] && [ -n "$(find "$MEDIA" -type f | head -n 1)" ]; then
  echo "OK: the volume already holds photos, so nothing was restored"; exit 0
fi
if [ -z "${MANIFEST:-}" ]; then
  get latest "$WORK/latest" || { echo "STOP: the store has no photo backup"; exit 1; }
  MANIFEST=$(cut -d' ' -f2 "$WORK/latest")
fi
get "$MANIFEST" "$WORK/manifest" || { echo "STOP: cannot read $MANIFEST"; exit 1; }
echo "$MANIFEST" > "$part"
while IFS= read -r line; do
  h=${line%%  *}; f=${line#*  }
  case "$f" in ./*) ;; *) echo "STOP: unexpected path in $MANIFEST"; exit 1 ;; esac
  case "/$f/" in */../*) echo "STOP: unexpected path in $MANIFEST"; exit 1 ;; esac
  if [ -f "$MEDIA/$f" ] && [ "$(sum "$MEDIA/$f")" = "$h" ]; then continue; fi
  mkdir -p "$(dirname "$MEDIA/$f")"
  get "blobs/$h" "$MEDIA/$f" || { echo "STOP: $f is missing from the store"; exit 1; }
  [ "$(sum "$MEDIA/$f")" = "$h" ] || { echo "STOP: $f came back damaged"; exit 1; }
done < "$WORK/manifest"
mv "$part" "$done_mark"
echo "OK: restored $(wc -l < "$WORK/manifest" | tr -d ' ') file(s) from $MANIFEST"
