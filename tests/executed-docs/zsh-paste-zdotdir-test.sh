#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Hermetic test: P09's run_ws pastes into a zsh that does not read the operator's rc.
# Like P16, it exports ZSH_PASTE_ZDOTDIR to a directory under the run's state holding
# an empty .zshrc, so lib/zsh-paste.py sets ZDOTDIR to it. A line-level read of the
# run_ws function (the path itself needs a cluster).
#
#   ./tests/executed-docs/zsh-paste-zdotdir-test.sh
#   P09=/path/to/P09-install-md-end-to-end.sh ./tests/executed-docs/zsh-paste-zdotdir-test.sh
#
# P09 points the case at another copy of the path, to show it goes red there.
# shellcheck disable=SC2015  # `test && ok || bad`: ok only prints and counts, so it cannot fail into bad
# shellcheck disable=SC2016  # the greps read the path's source text literally
set -uo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
P09="${P09:-${HERE}/paths/P09-install-md-end-to-end.sh}"
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf 'ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf 'FAIL %s\n     %s\n' "$1" "${2:-}"; }

fn="$(sed -n '/^run_ws() {/,/^}/p' "$P09")"
[ -n "$fn" ] && ok "run_ws is found in the path" || bad "run_ws is found in the path" "no run_ws in $P09"

printf '%s\n' "$fn" | grep -F 'ZSH_PASTE_ZDOTDIR="${STATE}/zdotdir"' >/dev/null \
  && ok "run_ws exports ZSH_PASTE_ZDOTDIR to a directory under the run's state" \
  || bad "run_ws exports ZSH_PASTE_ZDOTDIR to a directory under the run's state" "no ZSH_PASTE_ZDOTDIR in run_ws"

printf '%s\n' "$fn" | grep -F ': > "${STATE}/zdotdir/.zshrc"' >/dev/null \
  && ok "that directory holds an empty .zshrc" \
  || bad "that directory holds an empty .zshrc" "run_ws does not empty ${STATE:-STATE}/zdotdir/.zshrc"

printf '%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
