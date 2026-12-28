#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# act: a visitor who is not signed in gets no search page; the test user signs in and runs a search.
# find: does not apply. SearXNG stores nothing, so there is nothing of an earlier search to read back. The results
# page repeats whatever is asked of it, so looking there would say yes to a search that nobody ever made.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
[ $# -eq 2 ] || bad_call "sign_in.sh act|find MARKER"

search() { app_curl -o "$APPTEST_TMP/search.html" -w '%{http_code}' --data-urlencode "q=$1" "$URL/search"; }
shown() { grep -F "value=\"$1\"" "$APPTEST_TMP/search.html" >/dev/null; }

case "$1" in
  act)
    rm -f "$APPTEST_COOKIES"
    code="$(search "$2")"
    if [ "$code" = 200 ] || shown "$2"; then die "a visitor who is not signed in can search"; fi
    echo "not signed in: the answer is $code, and no search page"
    app_sign_in "$URL/"
    code="$(search "$2")"
    [ "$code" = 200 ] || die "SearXNG answered $code to a search"
    shown "$2" || die "the answer to the search is not SearXNG's results page"
    ;;
  find) echo "SearXNG stores nothing, so an earlier search cannot be read back" >&2; exit 5 ;;
  *) bad_call "sign_in.sh act|find MARKER" ;;
esac
