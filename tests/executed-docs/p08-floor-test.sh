#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Hermetic test for the version floor in paths/P08-existing-cluster-checks.sh. No cluster: the path's
# `--floor-of PAGE SERVER_VERSION` mode runs the same parser and comparison the live path uses, against a stub
# server version. One PASS or FAIL line per case; exit 1 on any FAIL.
#
#   1. the real page, with a stub server at the floor it states, is green
#   2. a copy of the page with the floor raised above the stub server is red (a changed page turns P08 red)
#   3. a page with no Check 1 'Passes when' sentence is refused (exit 2), never green
#   4. a stub server below the real page's floor is red
#
# What it does not show: that a live cluster reports the version it is asked about. The path on a throwaway does.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "${HERE}/../.." && pwd)"
P08="${HERE}/paths/P08-existing-cluster-checks.sh"
PAGE="${ROOT}/docs/deployment/existing-cluster.md"
W="$(mktemp -d "${TMPDIR:-/tmp}/p08-floor-test.XXXXXX")"
trap 'rm -rf "$W"' EXIT
FAILS=0
pass() { echo "PASS $1"; }
fail() { echo "FAIL $1"; FAILS=$((FAILS+1)); }
run() { OUT="$(bash "$P08" --floor-of "$@" 2>"$W/err")"; RC=$?; }

# the floor the real page states, read here independently of the parser under test
FLOOR="$(sed -n 's/^\*\*Passes when\*\* the server is \([0-9][0-9]*\.[0-9][0-9]*\) or newer.*/\1/p' "$PAGE" | head -1)"
if [ -z "$FLOOR" ]; then fail "setup: the real page no longer has a 'Passes when the server is N.N or newer' line"; exit 1; fi
MAJ="${FLOOR%%.*}"; MIN="${FLOOR#*.}"

run "$PAGE" "v${MAJ}.${MIN}.2+k3s1"
if [ "$RC" = 0 ]; then pass "1: a stub server at the page's floor (${FLOOR}) is green"; else fail "1: at floor -> rc=$RC out=$OUT"; fi

sed "s/the server is ${FLOOR} or newer/the server is ${MAJ}.$((MIN+3)) or newer/" "$PAGE" > "$W/raised.md"
if cmp -s "$PAGE" "$W/raised.md"; then fail "2: could not raise the floor in the copy"; else
  run "$W/raised.md" "v${MAJ}.${MIN}.2+k3s1"
  if [ "$RC" = 1 ]; then pass "2: a page that raises the floor above the stub server is red"; else fail "2: raised floor -> rc=$RC out=$OUT"; fi
fi

sed 's/^\*\*Passes when\*\* the server is .*$/Check this by eye./' "$PAGE" > "$W/nofloor.md"
run "$W/nofloor.md" "v${MAJ}.${MIN}.2"
if [ "$RC" = 2 ] && grep -q 'REFUSED' "$W/err"; then pass "3: a page with no Check 1 sentence is refused"; else fail "3: no sentence -> rc=$RC out=$OUT"; fi

run "$PAGE" "v${MAJ}.$((MIN-1)).9"
if [ "$RC" = 1 ]; then pass "4: a stub server below the page's floor is red"; else fail "4: below floor -> rc=$RC out=$OUT"; fi

[ "$FAILS" = 0 ] || exit 1
