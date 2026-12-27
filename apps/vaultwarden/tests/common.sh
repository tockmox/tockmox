# shellcheck shell=bash
# SPDX-License-Identifier: Apache-2.0
# Shared by the five test scripts. The contract is tests/app-test/README.md.
# shellcheck source=/dev/null disable=SC1091
. "$APPTEST_LIB/app.sh"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DB=vaultwarden-db
PLATFORM=tockmox-platform
IDENTITY=tockmox-authentik
export APP_DIR DB PLATFORM IDENTITY

for tool in kubectl python3 curl openssl; do
  command -v "$tool" >/dev/null || cannot "$tool is not here"
done
bad_call() { echo "bad call: $*" >&2; exit 2; }

# SQL for the marker's entry. Its name is encrypted, so the test keeps the id that it got when it made it.
entry_of() {
  local id=none
  case "$1" in '' | *[!A-Za-z0-9-]*) bad_call "a marker has letters, digits and dashes" ;; esac
  [ ! -s "$APPTEST_TMP/entry-$1" ] || id="$(cat "$APPTEST_TMP/entry-$1")"
  case "$id" in *[!a-z0-9-]*) die "not an entry's id" ;; esac
  printf "SELECT uuid FROM ciphers WHERE uuid = '%s'" "$id"
}
