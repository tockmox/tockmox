#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# act: sign in, choose a master password, add an entry with an attachment. find: sign in and decrypt it.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
[ $# -eq 2 ] || bad_call "sign_in.sh act|find MARKER"
case "$1" in act | find) exec python3 "$APP_DIR/tests/vault.py" "$1" "$2" ;; *) bad_call "sign_in.sh act|find MARKER" ;; esac
