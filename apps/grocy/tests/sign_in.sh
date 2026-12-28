#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# act: a visitor who is not signed in gets nothing, also when they claim to be somebody; the test user signs in,
# adds a task and an upload. find: sign in and look for the task through Grocy.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
[ $# -eq 2 ] || bad_call "sign_in.sh act|find MARKER"
plain "$2"
answer="$APPTEST_TMP/answer.json"
tasks="$URL/api/objects/tasks"

case "$1" in
  act)
    rm -f "$APPTEST_COOKIES"
    code="$(app_curl -o /dev/null -w '%{http_code}' -H 'X-authentik-username: admin' "$tasks")"
    [ "$code" != 200 ] || die "a visitor who is not signed in can read Grocy's data"
    echo "not signed in: the answer is $code"
    app_sign_in "$URL/stockoverview"
    # Grocy has to know the person from the sign-in, and must not believe a name that the browser sends.
    app_curl -f -H 'X-authentik-username: admin' "$URL/api/user" > "$answer" || die "Grocy does not say who is signed in"
    python3 - "$answer" "$APPTEST_USER" <<'PY' || die "Grocy takes the test user for somebody else"
import json, sys
said = json.load(open(sys.argv[1]))
said = said[0] if isinstance(said, list) else said
sys.exit(0 if said.get("username") == sys.argv[2] else 1)
PY
    code="$(app_curl -o "$answer" -w '%{http_code}' -H 'Content-Type: application/json' --data-binary "{\"name\":\"$2\"}" "$tasks")"
    [ "$code" = 200 ] || die "Grocy answered $code to a new task"
    name="$(python3 -c 'import base64, sys, urllib.parse; print(urllib.parse.quote(base64.b64encode(sys.argv[1].encode()).decode(), safe=""))' "$2.txt")"
    code="$(app_curl -o "$answer" -w '%{http_code}' -X PUT -H 'Content-Type: application/octet-stream' --data-binary "$2" "$URL/api/files/userfiles/$name")"
    [ "$code" = 204 ] || die "Grocy answered $code to an upload"
    ;;
  find)
    app_sign_in "$URL/stockoverview"
    app_curl -f "$tasks" > "$answer" || cannot_read=1
    [ -z "${cannot_read:-}" ] || { echo "Grocy's tasks cannot be read" >&2; exit 4; }
    python3 -c 'import json, sys; sys.exit(0 if any(t["name"] == sys.argv[2] for t in json.load(open(sys.argv[1]))) else 1)' "$answer" "$2"
    ;;
  *) bad_call "sign_in.sh act|find MARKER" ;;
esac
