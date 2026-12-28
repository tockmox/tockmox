# shellcheck shell=bash
# SPDX-License-Identifier: Apache-2.0
# Shared by the test scripts. The contract is tests/app-test/README.md.
# shellcheck source=/dev/null disable=SC1091
. "$APPTEST_LIB/app.sh"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="${APPTEST_SCHEME:?}://grocy.${APPTEST_DOMAIN:?}"
IDENTITY=tockmox-authentik
PLATFORM=tockmox-platform
export APP_DIR URL IDENTITY PLATFORM

for tool in kubectl python3 curl; do
  command -v "$tool" >/dev/null || cannot "$tool is not here"
done
bad_call() { echo "bad call: $*" >&2; exit 2; }

# A task of this name, and an upload with it, are what the test makes. Plain characters only.
plain() { case "$1" in '' | *[!A-Za-z0-9-]*) bad_call "a marker has letters, digits and dashes" ;; esac; }
# has.php without its first line, for php -r.
HAS="$(tail -n +2 "$APP_DIR/tests/has.php")"
export HAS
