# shellcheck shell=bash
# SPDX-License-Identifier: Apache-2.0
# Shared by the five test scripts. The contract is tests/app-test/README.md.
# shellcheck source=/dev/null disable=SC1091
. "$APPTEST_LIB/app.sh"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="${APPTEST_SCHEME:?}://tandoor.${APPTEST_DOMAIN:?}"
DB=tandoor-db
PLATFORM=tockmox-platform
IDENTITY=tockmox-authentik
export APP_DIR URL DB PLATFORM IDENTITY

for tool in kubectl python3 curl openssl; do
  command -v "$tool" >/dev/null || cannot "$tool is not here"
done
bad_call() { echo "bad call: $*" >&2; exit 2; }

# SQL for the marker's recipe, with its photo. The marker goes into SQL, so only plain characters.
photo_of() {
  case "$1" in '' | *[!A-Za-z0-9\ _.-]*) bad_call "a marker has letters, digits, spaces, dots, dashes and underscores" ;; esac
  printf "SELECT image FROM cookbook_recipe WHERE name = '%s' AND image <> ''" "$1"
}
