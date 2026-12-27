#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
# shellcheck source=/dev/null  # read at run time from the app test
. "$APPTEST_LIB/app.sh"

case "${1:-}" in
  take) cnpg_backup notes-db ;;
  holds) cnpg_backup_holds "$2" notes-db notes "SELECT title FROM notes WHERE title = '$3'" ;;
  *) exit 2 ;;
esac
