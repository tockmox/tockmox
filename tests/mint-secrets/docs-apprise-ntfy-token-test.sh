#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The "Adding Apprise later" example in docs/administration/secrets.md must write
# the same tockmox line that `tools/mint-secrets.sh --with-apprise` writes: an
# ntfy:// URL whose credential is the ntfy bridge token. A bare ntfy:// line is
# refused by the shipped ntfy, so an operator who copies the example gets no
# alert through the phone path. The page must also say which key holds the token.
#
# READS FILES ONLY. No cluster, no kubectl, no network. Nothing here is a token:
# the page is checked for the placeholder form, never for a real value.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$HERE/../../tools/mint-secrets.sh"
DOCS="$HERE/../../docs/administration/secrets.md"

fail=0
check() { # description, status
  if [ "$2" = ok ]; then echo "ok   $1"; else echo "FAIL $1"; fail=1; fi
}

# The form the script writes. If the script changes, this test must follow it.
# shellcheck disable=SC2016 # the ${...} are literal text in the script, not expansions
if grep -qF 'APPRISE_AUTH="${BRIDGE_TOKEN}@"' "$SCRIPT" \
  && grep -qF 'tockmox=ntfy://${APPRISE_AUTH}tockmox-ntfy.tockmox-monitoring.svc/alerts' "$SCRIPT"; then
  check "the script writes the bridge token as the ntfy:// credential" ok
else
  check "the script writes the bridge token as the ntfy:// credential" bad
fi

# The section, from its label to the next heading. sed ranges are the same on
# Linux and macOS; no GNU-only forms.
section=$(sed -n '/^Adding Apprise later:/,/^### Until they exist/p' "$DOCS")
[ -n "$section" ] || { echo "FAIL the Adding Apprise later section is not in the page"; exit 1; }

# shellcheck disable=SC2016 # literal text in the page, not an expansion
if printf '%s\n' "$section" | grep -qF 'tockmox=ntfy://${BRIDGE_TOKEN}@tockmox-ntfy.tockmox-monitoring.svc/alerts'; then
  check "the example writes the tockmox line with the bridge token as its credential" ok
else
  check "the example writes the tockmox line with the bridge token as its credential" bad
fi

if printf '%s\n' "$section" | grep -qF 'ntfy://tockmox-ntfy'; then
  check "the example carries no bare ntfy:// line" bad
else
  check "the example carries no bare ntfy:// line" ok
fi

# One prose sentence names the key. The command lines name it too, but on other
# lines; the sentence is the one line that names both the key and the Secret.
if printf '%s\n' "$section" | grep -F 'NTFY_BRIDGE_TOKEN' | grep -qF 'tockmox-ntfy-auth'; then
  check "a sentence says the token is the NTFY_BRIDGE_TOKEN key of tockmox-ntfy-auth" ok
else
  check "a sentence says the token is the NTFY_BRIDGE_TOKEN key of tockmox-ntfy-auth" bad
fi

if printf '%s\n' "$section" | grep -qE 'tk_[A-Za-z0-9]'; then
  check "the example shows no real token" bad
else
  check "the example shows no real token" ok
fi

exit "$fail"
