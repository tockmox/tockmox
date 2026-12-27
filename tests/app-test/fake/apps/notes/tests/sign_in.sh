#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
# shellcheck source=/dev/null  # read at run time from the app test
. "$APPTEST_LIB/app.sh"
site="$APPTEST_SCHEME://notes.$APPTEST_DOMAIN"

app_sign_in "$site/login"
case "${1:-}" in
  act) app_curl -f --data-urlencode "title=$2" "$site/api/notes" ;;
  find)
    list="$(app_curl -f "$site/api/notes")" || exit 4
    case "$list" in *"\"$2\""*) exit 0 ;; *) exit 1 ;; esac
    ;;
  *) exit 2 ;;
esac
