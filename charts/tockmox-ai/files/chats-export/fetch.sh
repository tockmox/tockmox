#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# The weekly restore check, step 1 of 2: fetch the newest bundle of chats from the shipped store.
# The names there are fixed (chats-day-<n>), so this reads each manifest and takes the newest.
set -eu
: "${SHIPPED_ENDPOINT:?}" "${SHIPPED_BUCKET:?}" "${SHIPPED_REGION:?}" "${SHIPPED_KEEP:?}" "${SHIPPED_KEY_ID:?}" "${SHIPPED_KEY_SECRET:?}" "${WORK:?}"
s3() {
  printf 'user = "%s:%s"\n' "$SHIPPED_KEY_ID" "$SHIPPED_KEY_SECRET" \
    | curl -sS -K - --aws-sigv4 "aws:amz:$SHIPPED_REGION:s3" --connect-timeout 15 --max-time 3000 -o "$2" -w '%{http_code}' \
        "$SHIPPED_ENDPOINT/$SHIPPED_BUCKET/chats/$1"
}
# This is the first thing its pod does, and the network rules reach a new pod a few seconds after
# it starts. Until then every connection is refused, so ask again for a minute. Any answer will do.
TRY=1
until curl -sS -o /dev/null --connect-timeout 15 --max-time 60 "$SHIPPED_ENDPOINT" 2>"$WORK/reach"; do
  [ "$TRY" -lt "${REACH_TRIES:-12}" ] || { cat "$WORK/reach" >&2; echo "restore check: cannot reach the store" >&2; exit 1; }
  TRY=$((TRY + 1)); sleep 5
done
NEWEST=""; DAY=0
while [ "$DAY" -lt "$SHIPPED_KEEP" ]; do
  NAME=$(printf 'chats-day-%02d' "$DAY"); DAY=$((DAY + 1))
  CODE=$(s3 "$NAME.manifest.json" "$WORK/$NAME.manifest.json") || { echo "restore check: cannot reach the store" >&2; exit 1; }
  case "$CODE" in
    200) CREATED=$(sed -n 's/^ "created": "\([0-9TZ]*\)",*$/\1/p' "$WORK/$NAME.manifest.json") ;;
    404) continue ;;
    *) echo "restore check: the store answered $CODE for $NAME.manifest.json" >&2; exit 1 ;;
  esac
  [ -n "$CREATED" ] || { echo "restore check: $NAME.manifest.json is not a manifest" >&2; exit 1; }
  # The time is written so that the later of two sorts last.
  NEWEST=$(printf '%s\n' "$NEWEST" "$CREATED $NAME" | sort | tail -n 1)
done
[ -n "$NEWEST" ] || { echo "restore check: the store holds no bundle of chats" >&2; exit 1; }
NAME=${NEWEST#* }
CODE=$(s3 "$NAME.tar.gz" "$WORK/chats.tar.gz") || CODE="no whole file"
[ "$CODE" = 200 ] || { echo "restore check: the store answered $CODE for $NAME.tar.gz" >&2; exit 1; }
mv "$WORK/$NAME.manifest.json" "$WORK/chats.manifest.json"
echo "restore check: fetched $NAME, made ${NEWEST%% *}."
