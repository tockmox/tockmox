#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Hermetic check of the one-administrator route: the page still says what the route is and what the forge refuses,
# P17 is written under the route the page names, and expected-outcomes.txt declares P17 as BLOCKED with a reason.
# No cluster, no network. The cluster path itself is not run here.
#
#   ./tests/executed-docs/one-admin-route-test.sh
# shellcheck disable=SC2015  # `test && ok || bad`: ok only prints and counts, so it cannot fail into bad
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "${HERE}/../.." && pwd)"
DOC="${REPO}/docs/administration/site-forge.md"
OUTCOMES="${HERE}/expected-outcomes.txt"
P17="${HERE}/paths/P17-one-admin-route.sh"
EMDASH=$'\342\200\224'
pass=0; fail=0
ok()  { pass=$((pass+1)); printf 'ok   %s\n' "$1"; }
bad() { fail=$((fail+1)); printf 'FAIL %s\n     %s\n' "$1" "${2:-}"; }
has() { grep -F -- "$2" "$1" >/dev/null; } # FILE TEXT: the text, as a fixed string, is in the file
hasre() { grep -E -- "$2" "$1" >/dev/null; } # FILE REGEX: a line matches the extended regex

# --- the page still says what the one-administrator route is ---
for want in \
  "### If you are the only admin" \
  "the forge's own page refuses you" \
  "**Approve your own pull request in the console, not in the forge.**" \
  "Choose **Approve and apply**" \
  "Self-approved: sole approver" \
  "It works only while you are the only" \
  "selfApproval: never"
do
  if has "$DOC" "$want"; then ok "site-forge.md says: ${want}"
  else bad "site-forge.md says: ${want}" "the one-administrator section no longer has this text"; fi
done

# --- P17 is written under the route the page names, and is declared in the outcomes list ---
if [ -f "$P17" ]; then ok "P17 path exists"
else bad "P17 path exists" "paths/P17-one-admin-route.sh is missing"; fi
if has "$P17" "# tockmox:route=argocd-helm"; then ok "P17 is in P09's route group (argocd-helm)"
else bad "P17 is in P09's route group (argocd-helm)" "the header has no # tockmox:route=argocd-helm"; fi
if has "$P17" 'path_begin "P17-one-admin-route"'; then ok "P17 names itself in path_begin"
else bad "P17 names itself in path_begin" "path_begin does not say P17-one-admin-route"; fi
if hasre "$OUTCOMES" '^P17 \| BLOCKED \| always \| [^|]+\.$'; then ok "expected-outcomes.txt declares P17 BLOCKED, always, with a one-sentence reason"
else bad "expected-outcomes.txt declares P17 BLOCKED, always, with a one-sentence reason" "no P17 row, or its reason is not one sentence"; fi

# --- no em-dash in the files this change adds or edits (the public repo's text rule) ---
for f in "$P17" "$OUTCOMES" "${HERE}/one-admin-route-test.sh"; do
  if has "$f" "$EMDASH"; then bad "no em-dash in ${f#"${REPO}"/}" "an em-dash is in the file"
  else ok "no em-dash in ${f#"${REPO}"/}"; fi
done

printf '\n  %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
