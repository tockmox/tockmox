#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Hermetic proof of the no-email row (the executed-docs C8 row): a person whose Authentik user has an email is registered on
# first sign-in, and one whose user has none is not, and lands on the forge's Complete new account form. No cluster.
# Three layers.
#
#   1. The page says so. administration/site-forge.md states that each person needs an email address, that the forge
#      registers from the email claim, that a user with no email lands on Complete new account, and that install does
#      not check for it. A page edit that drops one of these claims is red here, per commit.
#   2. The inventory carries the row, as a C row, OPEN, and names this test. It stays OPEN until a live sign-in has run
#      against the claim; this test proves the documented claim, not the sign-in itself.
#   3. run.sh runs this test before it provisions anything, so a red here stops the run with no cluster built.
#
#   ./tests/executed-docs/no-email-registration-test.sh
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TREE="$(cd "${HERE}/../.." && pwd)"
PAGE="${TREE}/docs/administration/site-forge.md"
INV="${HERE}/INVENTORY.md"
RUN="${HERE}/run.sh"
pass=0; fail=0
ok()  { pass=$((pass+1)); printf 'ok   %s\n' "$1"; }
bad() { fail=$((fail+1)); printf 'FAIL %s\n     %s\n' "$1" "${2:-}"; }
has() { # LABEL FILE FIXED-TEXT ... the file must carry the text on one line
  if grep -qF -- "$3" "$2"; then ok "$1"; else bad "$1" "no line in ${2#"${TREE}"/} carries: $3"; fi
}

# ------------------------------------------------------------------ 1. the page
has "the page requires an email on each Authentik user" "$PAGE" "**Each person needs an email address on their Authentik user.**"
has "the page registers from the email claim on first sign-in" "$PAGE" "registers a person automatically on first sign-in from the email claim."
has "the page says a user with no email is not registered" "$PAGE" "A person whose user has no email is not registered."
has "the page names the Complete new account landing" "$PAGE" "**Complete new account** form, which the claim cannot fill in"
has "the page says install does not check for it" "$PAGE" "Tockmox does not check for this at install time."

# ------------------------------------------------------------------ 2. the inventory
ROW="$(grep -F '| C8 |' "$INV" | head -1)"
if [ -n "$ROW" ]; then ok "the inventory has a C8 row"; else bad "the inventory has a C8 row" "no row begins | C8 |"; fi
case "$ROW" in *'**OPEN**'*) ok "the C8 row is OPEN" ;; *) bad "the C8 row is OPEN" "row: ${ROW:-none}" ;; esac
case "$ROW" in *'no-email-registration-test.sh'*) ok "the C8 row names this test" ;; *) bad "the C8 row names this test" "row: ${ROW:-none}" ;; esac

# ------------------------------------------------------------------ 3. run.sh
if grep -q '^for t in .*no-email-registration-test\.sh; do$' "$RUN"; then ok "run.sh runs this test"; else bad "run.sh runs this test" "no hermetic loop in run.sh names it"; fi

printf '\n  %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
