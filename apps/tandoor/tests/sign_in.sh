#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# act: sign in the way the first sign-in page does, and add a recipe with a photo. find: look for it.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
[ $# -eq 2 ] || bad_call "sign_in.sh act|find MARKER"
photo_of "$2" >/dev/null
python3 "$APP_DIR/tests/sign_in.py" --start "$URL/setup/" --cookies "$APPTEST_COOKIES" >&2

case "$1" in
  act)
    token="$(awk '$6 == "csrftoken" { print $7 }' "$APPTEST_COOKIES")"
    [ -n "$token" ] || die "Tandoor gave no form token"
    write=(-H "X-CSRFToken: $token" -H "Referer: $URL/")
    python3 - "$2" "$APPTEST_TMP" <<'PY'
import json, struct, sys, zlib
marker, tmp = sys.argv[1:]
json.dump({"name": marker, "servings": 1, "working_time": 1, "waiting_time": 0, "keywords": [],
           "steps": [{"instruction": "Made by the app test.", "ingredients": []}]}, open(tmp + "/recipe.json", "w"))
def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
size = 64
rows = b"".join(b"\0" + bytes((x * 4, y * 4, 96)[c] for x in range(size) for c in range(3)) for y in range(size))
open(tmp + "/photo.png", "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
                                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
PY
    code="$(app_curl "${write[@]}" -H 'Content-Type: application/json' -d "@$APPTEST_TMP/recipe.json" \
      -o "$APPTEST_TMP/made.json" -w '%{http_code}' "$URL/api/recipe/")"
    [ "$code" = 201 ] || die "Tandoor answered $code to a new recipe"
    id="$(python3 -c 'import json, sys; print(int(json.load(open(sys.argv[1]))["id"]))' "$APPTEST_TMP/made.json")"
    code="$(app_curl "${write[@]}" -X PUT -F "image=@$APPTEST_TMP/photo.png;type=image/png" \
      -o /dev/null -w '%{http_code}' "$URL/api/recipe/$id/image/")"
    [ "$code" = 200 ] || die "Tandoor answered $code to the recipe's photo"
    ;;
  find)
    app_curl --fail -G --data-urlencode "query=$2" "$URL/api/recipe/" > "$APPTEST_TMP/found.json" || die "the recipe list cannot be read"
    python3 -c '
import json, sys
sys.exit(0 if any(r["name"] == sys.argv[2] for r in json.load(open(sys.argv[1]))["results"]) else 1)' "$APPTEST_TMP/found.json" "$2"
    ;;
  *) bad_call "sign_in.sh act|find MARKER" ;;
esac
