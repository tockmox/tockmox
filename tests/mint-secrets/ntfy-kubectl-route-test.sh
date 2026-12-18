#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# tools/mint-secrets.sh, the kubectl route for the ntfy credentials.
#
# When no container runtime answers, the script runs the ntfy image as a pod on
# the cluster. kubectl attaches only after the container starts, so a command
# that prints and exits at once (`ntfy token generate`) can lose its whole
# output through `kubectl run --rm -i`. 0.7.2 did exactly that: the bridge token
# came back empty and the mint stopped on the one Secret whose absence means no
# alert reaches anybody. The current route does not attach for a command that
# reads no stdin: it runs the pod, waits for it to finish and READS its log.
#
# HERMETIC. kubectl, kubeseal and the container runtimes are stubs in a scratch
# directory put in front of PATH. The stub kubectl models the race: an
# interactive `run` of `token generate` prints nothing, as the lost attach did,
# while the same pod's log still holds the token. Every value here is made by
# this test at run time and is thrown away; no value is ever printed.
#
# THE TEST PROVES IT CAN GO RED. After the real run it applies one mutation to a
# COPY of the script (the token call goes back through the attach route, the
# 0.7.2 behaviour) and requires that run to fail. The shipped script is never
# edited.
#
# Usage: tests/mint-secrets/ntfy-kubectl-route-test.sh
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="$HERE/../../tools/mint-secrets.sh"
[ -r "$SCRIPT" ] || { echo "FAIL: cannot read $SCRIPT" >&2; exit 1; }

REAL_OPENSSL="$(command -v openssl)" || { echo "FAIL: openssl is needed" >&2; exit 1; }
W="$(mktemp -d "${TMPDIR:-/tmp}/ntfy-route.XXXXXX")"
trap 'rm -rf "$W"' EXIT

FAILS=0
ok()   { echo "  ok   $1"; }
fail() { echo "  FAIL $1" >&2; FAILS=$((FAILS + 1)); }

# ---------------------------------------------------------------- the stubs
BIN="$W/bin"; mkdir -p "$BIN"

# No local runtime may answer: the script must fall through to kubectl.
for r in docker podman nerdctl; do
  printf '#!/bin/sh\nexit 1\n' > "$BIN/$r"; chmod +x "$BIN/$r"
done

# kubeseal reads the manifest on stdin and answers a sealed file. It keeps
# nothing of what it read.
cat > "$BIN/kubeseal" <<'EOF'
#!/bin/sh
cat >/dev/null
printf 'kind: SealedSecret\nspec:\n  encryptedData: {}\n'
EOF

# kubectl: records every call (arguments only; values travel on stdin) in
# $STUB_STATE/calls.log and keeps one log file per pod. `logs` answers only a
# pod that has a log, and fails for any other, as the real one does.
cat > "$BIN/kubectl" <<'EOF'
#!/bin/bash
S="$STUB_STATE"
echo "$*" >> "$S/calls.log"
args=("$@")
sub=""; pod=""
for ((i = 0; i < ${#args[@]}; i++)); do
  case "${args[$i]}" in
    config) sub=config; break ;;
    run|wait|logs|delete) sub="${args[$i]}"; pod="${args[$((i + 1))]:-}"; break ;;
  esac
done
case "$sub" in
  config) echo stub-context ;;
  run)
    cmd=""
    for ((i = 0; i < ${#args[@]}; i++)); do
      if [ "${args[$i]}" = "--" ]; then cmd="${args[$((i + 2))]:-}"; break; fi
    done
    if [ "$cmd" = "user" ]; then
      cat >/dev/null
      printf 'pod "%s" deleted from default namespace\n' "$pod"
      printf '$2a$10$%s\n' "$("$REAL_OPENSSL" rand -hex 27 | cut -c1-53)"
    elif [ "$cmd" = "token" ]; then
      tok="tk_$("$REAL_OPENSSL" rand -hex 15)"
      printf '%s\n' "$tok" > "$S/log.${pod#pod/}"
      # THE RACE: the output of an attached `run` is lost, so nothing reaches
      # stdout here. The pod's log still holds the token and `logs` returns it.
    fi
    ;;
  wait|delete) : ;;
  logs)
    f="$S/log.${pod#pod/}"
    if [ -r "$f" ]; then cat "$f"; else echo "Error from server (NotFound): pod not found" >&2; exit 1; fi
    ;;
esac
exit 0
EOF
chmod +x "$BIN/kubectl" "$BIN/kubeseal"

# ---------------------------------------------------------------- the runs
# run_mint <script> <dir>: one mint of the ntfy Secret, kubectl route only.
# Prints the exit status; stdout and stderr go to files in <dir>.
run_mint() {
  local script="$1" d="$2" rc=0
  mkdir -p "$d/state"; : > "$d/state/calls.log"
  printf 'throwaway-%s\n' "$("$REAL_OPENSSL" rand -hex 8)" > "$d/pw"
  : > "$d/cert.pem"
  env PATH="$BIN:$PATH" STUB_STATE="$d/state" REAL_OPENSSL="$REAL_OPENSSL" TMPDIR="$d" \
    bash "$script" --only ntfy --cert "$d/cert.pem" --context stub-context \
      --ntfy-password-file "$d/pw" --no-prompt --no-next --yes \
      --out "$d/secrets" >"$d/stdout" 2>"$d/stderr" || rc=$?
  echo "$rc"
}

# ---- 1. the shipped script
echo "mint-secrets ntfy kubectl route"
D1="$W/real"; mkdir -p "$D1"
RC="$(run_mint "$SCRIPT" "$D1")"
if [ "$RC" = 0 ]; then
  ok "mint exits 0 when the attach race is in play"
else
  fail "mint exited $RC; stderr: $(tail -3 "$D1/stderr")"
fi
if [ -s "$D1/secrets/ntfy-auth.sealed.yaml" ]; then
  ok "ntfy-auth.sealed.yaml was written"
else
  fail "ntfy-auth.sealed.yaml was not written (the silent stop)"
fi
if grep -q '^kind: SealedSecret' "$D1/secrets/ntfy-auth.sealed.yaml" 2>/dev/null; then
  ok "the file is a SealedSecret"
else
  fail "the file is not a SealedSecret"
fi

# The token pod: no stdin, so no attach (`-i`); its log is read, then it is deleted.
TOKRUN="$(grep -E ' run .* token generate' "$D1/state/calls.log" || true)"
if [ -n "$TOKRUN" ]; then
  ok "a pod ran 'ntfy token generate'"
else
  fail "no pod ran 'ntfy token generate'"
fi
case " $TOKRUN " in
  *" -i "*) fail "the token pod was run with -i (attach): that is the 0.7.2 route" ;;
  *) ok "the token pod is not attached (no -i)" ;;
esac
TOKPOD="$(printf '%s' "$TOKRUN" | grep -oE 'tockmox-ntfy-mint-[0-9]+-[0-9]+' | head -1 || true)"
if [ -n "$TOKPOD" ]; then
  if grep -qE " logs pod/$TOKPOD( |\$)" "$D1/state/calls.log"; then
    ok "the token is read from the pod log"
  else
    fail "the token pod's log was never read"
  fi
  if grep -qE " wait pod/$TOKPOD " "$D1/state/calls.log"; then
    ok "the script waits for the pod to finish before reading"
  else
    fail "no wait before the log read"
  fi
  if grep -qE " delete pod/$TOKPOD " "$D1/state/calls.log"; then
    ok "the token pod is deleted afterwards"
  else
    fail "the token pod was left behind"
  fi
else
  fail "could not name the token pod"
fi
# `user hash` waits on stdin, cannot exit before the attach, and keeps -i.
if grep -E ' run .* user hash' "$D1/state/calls.log" | grep ' -i ' >/dev/null; then
  ok "the stdin-reading 'user hash' pod keeps -i"
else
  fail "'user hash' lost its -i"
fi

# ---- 2. the same script with the 0.7.2 route: every pod attached
# One mutation of a COPY: the branch that sends only `user` through the attach
# route now sends everything through it.
# shellcheck disable=SC2016 # the text searched for holds a literal ${1:-}
OLD='if [ "${1:-}" = "user" ]; then'
MUT="$W/mint-secrets.mutated.sh"
SRC="$(cat "$SCRIPT")"
printf '%s\n' "${SRC/"$OLD"/if true; then}" > "$MUT"
if cmp -s "$SCRIPT" "$MUT"; then
  fail "mutation did not apply: the route in the script changed shape, update this test"
else
  D2="$W/mutated"; mkdir -p "$D2"
  RC2="$(run_mint "$MUT" "$D2")"
  if [ "$RC2" != 0 ] && [ ! -e "$D2/secrets/ntfy-auth.sealed.yaml" ]; then
    ok "the 0.7.2 route is RED: exit $RC2, no ntfy-auth.sealed.yaml"
  else
    fail "the 0.7.2 route was not caught (exit $RC2): this test cannot go red"
  fi
fi

if [ "$FAILS" -ne 0 ]; then echo "ntfy-kubectl-route: $FAILS failure(s)" >&2; exit 1; fi
echo "ntfy-kubectl-route: all checks passed"
