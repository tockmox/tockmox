# shellcheck shell=bash
# SPDX-License-Identifier: Apache-2.0
# Shared by the test scripts. The contract is tests/app-test/README.md.
# shellcheck source=/dev/null disable=SC1091
. "$APPTEST_LIB/app.sh"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="${APPTEST_SCHEME:?}://searxng.${APPTEST_DOMAIN:?}"
IDENTITY=tockmox-authentik
export APP_DIR URL IDENTITY

for tool in kubectl python3 curl; do
  command -v "$tool" >/dev/null || cannot "$tool is not here"
done
bad_call() { echo "bad call: $*" >&2; exit 2; }
