#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# act: a visitor who is not signed in gets nothing; the test user signs in, is the owner, and sends a budget
# file named MARKER. find: sign in and look for that budget through Actual.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
[ $# -eq 2 ] || bad_call "sign_in.sh act|find MARKER"
plain "$2"
answer="$APPTEST_TMP/answer.json"
header="$APPTEST_TMP/actual-token"

signed_in() { python3 "$APP_DIR/tests/actual_sign_in.py" "$URL" "$header" >&2 || die "the sign-in did not work"; }

case "$1" in
  act)
    rm -f "$APPTEST_COOKIES"
    code="$(app_curl -o /dev/null -w '%{http_code}' "$URL/sync/list-user-files")"
    case "$code" in 401 | 403) ;; *) die "a visitor who is not signed in got $code for the list of budgets" ;; esac
    echo "not signed in: the answer is $code"
    # Nobody has signed in yet. A visitor must not be able to set a server password now.
    code="$(app_curl -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{"password":"a-visitor"}' "$URL/account/bootstrap")"
    [ "$code" = 400 ] || die "a visitor who is not signed in got $code for setting a server password"
    echo "not signed in: a server password is refused"
    signed_in
    app_curl -f -H "@$header" "$URL/account/validate" > "$answer" || die "Actual does not say who is signed in"
    python3 -c 'import json, sys; sys.exit(0 if json.load(open(sys.argv[1]))["data"]["permission"] == "ADMIN" else 1)' "$answer" \
      || die "the first person to sign in is not the owner"
    python3 - "$2" "$APPTEST_TMP" <<'PY'
import json, sqlite3, sys, zipfile
marker, tmp = sys.argv[1:]
sqlite3.connect(tmp + "/db.sqlite").execute("CREATE TABLE made_by_the_app_test (id INTEGER)").connection.close()
with zipfile.ZipFile(tmp + "/budget.zip", "w") as z:
    z.write(tmp + "/db.sqlite", "db.sqlite")
    z.writestr("metadata.json", json.dumps({"id": marker, "budgetName": marker}))
PY
    id="$(python3 -c 'import uuid; print(uuid.uuid4())')"
    code="$(app_curl -o "$answer" -w '%{http_code}' -H "@$header" -H "X-ACTUAL-NAME: $2" -H "X-ACTUAL-FILE-ID: $id" \
      -H 'X-ACTUAL-FORMAT: 2' -H 'Content-Type: application/encrypted-file' --data-binary "@$APPTEST_TMP/budget.zip" \
      "$URL/sync/upload-user-file")"
    [ "$code" = 200 ] || die "Actual answered $code to a new budget file"
    ;;
  find)
    signed_in
    app_curl -f -H "@$header" "$URL/sync/list-user-files" > "$answer" || { echo "the list of budgets cannot be read" >&2; exit 4; }
    python3 -c 'import json, sys; sys.exit(0 if any(f["name"] == sys.argv[2] and not f.get("deleted") for f in json.load(open(sys.argv[1]))["data"]) else 1)' "$answer" "$2"
    ;;
  *) bad_call "sign_in.sh act|find MARKER" ;;
esac
