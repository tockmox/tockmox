#!/bin/sh
# SPDX-License-Identifier: Apache-2.0
# The chats export, step 1 of 3: the console's pod makes the archive, this one receives it.
# The program goes in on stdin, so the console's image needs nothing but its own Python.
set -eu
: "${NS:?}" "${POD:?}" "${CONTAINER:?}" "${LIMIT_BYTES:?}"
# The first call of a new pod: the network rules can reach it a few seconds late, so ask again for a minute.
TRY=1
until IMAGE=$(kubectl -n "$NS" get pod "$POD" -o jsonpath="{.spec.containers[?(@.name=='$CONTAINER')].image}"); do
  [ "$TRY" -lt "${REACH_TRIES:-12}" ] || { echo "chats export: cannot read the console's pod $POD" >&2; exit 1; }
  TRY=$((TRY + 1)); sleep 5
done
VERSION=$(printf '%s' "${IMAGE%%@*}" | sed -n 's#^.*/[^/:]*:\([^/:]*\)$#\1#p')
[ -n "$VERSION" ] || { echo "chats export: cannot read the console's version from its pod $POD" >&2; exit 1; }
mkdir -p "$WORK/in"
cat "$SCRIPTS/console_db.py" "$SCRIPTS/collect.py" | kubectl -n "$NS" exec -i "$POD" -c "$CONTAINER" -- python3 -c \
  'import sys; s = sys.stdin.read(); exec(compile(s, "chats_export", "exec"), {"__name__": "chats_export", "SOURCE": s})' \
  "$VERSION" "$(date -u +%Y%m%dT%H%M%SZ)" "$LIMIT_BYTES" > "$WORK/in/chats.tar"
# An exec that lost its stream can still exit 0. Step 2 refuses an archive that has no manifest at its end.
[ -s "$WORK/in/chats.tar" ] || { echo "chats export: the console's pod sent nothing" >&2; exit 1; }
