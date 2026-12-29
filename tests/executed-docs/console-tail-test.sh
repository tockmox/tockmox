#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# When the throwaway guest never becomes usable, the run output holds the tail of its console log.
#
# A guest that never writes its kubeconfig times out, and the caller's teardown then deletes the VM
# and with it the only record of why. So the timeout path of fetch_kubeconfig reads the tail of the
# virt-launcher guest-console-log container before anything exits. This holds:
#   1. on the timeout, the output carries the console's last lines, under a label that says what they are;
#   2. that read goes to the same context and namespace every other call in the script uses;
#   3. a read that fails changes neither the exit status (1) nor the TIMEOUT line;
#   4. no network address, URL host or beacon line from the console reaches the output.
#
# Hermetic: throwaway-cluster.sh runs unmodified from a copy, beside a kubectl stub. No cluster.
#
#   ./tests/executed-docs/console-tail-test.sh
#
# shellcheck disable=SC2016  # stubs are literal text
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
ok()  { pass=$((pass+1)); printf 'ok   %s\n' "$1"; }
bad() { fail=$((fail+1)); printf 'FAIL %s\n     %s\n' "$1" "${2:-}"; }

T="$TMP/tree/tests/executed-docs"
mkdir -p "$T" "$TMP/bin"
cp -R "${HERE}/provision" "$T/provision"
cp -R "${HERE}/lib" "$T/lib"
# The stub answers every call as an empty success, except the two that decide the path: no guest
# configmap (so this is the plain Ubuntu lane), and the console read, which is CONSOLE_MODE's to fail.
cat > "$TMP/bin/kubectl" <<'STUB'
#!/bin/sh
echo "$*" >> "$KUBECTL_LOG"
case "$*" in
  *configmap*) exit 1 ;;
  *guest-console-log*)
    if [ "${CONSOLE_MODE:-ok}" = fail ]; then echo "Error from server (NotFound): stub refused the console" >&2; exit 1; fi
    echo "TOCKMOX-STUB-CONSOLE cloud-init: stage 3 never finished"
    echo "TOCKMOX-STUB-CONSOLE network: 192.0.2.10/24 198.51.100.1 2001:db8::1 02:00:00:00:00:01 http://files.example.com/k3s"
    echo "TOCKMOX-BEACON body: ZXhhbXBsZQ=="
    exit 0 ;;
  *"get events"*)
    if [ "${CONSOLE_MODE:-ok}" = fail ]; then echo "Error from server (Forbidden): stub refused the events" >&2; exit 1; fi
    echo "other-vm-root   ErrCreatingPVCPrime   TOCKMOX-STUB-EVENT of another VM"
    echo "k3s-test-01-root   ErrCreatingPVCPrime   TOCKMOX-STUB-EVENT exceeded quota: stub-ceiling, from 192.0.2.10"
    exit 0 ;;
esac
exit 0
STUB
chmod +x "$TMP/bin/kubectl"

N=0
# run_await MODE: the script's await verb for a guest that never reports, with the console read answering as MODE says.
# Its output is in $OUT, its status in $RC, and the kubectl calls it made in $KLOG. Run under env -i, so no caller setting
# (a pinned address, a protected list) reaches it.
run_await() {
  N=$((N+1)); local h="$TMP/run-$N"; mkdir -p "$h/work"; OUT="$h/out"; KLOG="$h/kubectl.log"; : > "$KLOG"
  env -i PATH="$TMP/bin:/usr/bin:/bin" HOME="$h" CONSOLE_MODE="$1" KUBECTL_LOG="$KLOG" TOCKMOX_WORKDIR="$h/work" \
    TOCKMOX_SUBSTRATE_CONTEXT=stub-substrate TOCKMOX_K3S_TIMEOUT=0 \
    bash "$T/provision/throwaway-cluster.sh" await > "$OUT" 2>&1
  RC=$?
}

# ------------------------------------------------------------ 1. the timeout with a readable console
run_await ok
if [ "$RC" = 1 ] && grep -F 'TIMEOUT: no usable kubeconfig after 0 minutes.' "$OUT" >/dev/null; then
  ok "timeout: still exits 1 with the TIMEOUT line"
else bad "timeout: exit status and message" "rc=${RC}; $(tail -3 "$OUT" | tr '\n' ';')"; fi
if grep -F '    TOCKMOX-STUB-CONSOLE cloud-init: stage 3 never finished' "$OUT" >/dev/null; then
  ok "timeout: the run output holds the guest console's tail"
else bad "timeout: console tail" "not in the output: $(tail -5 "$OUT" | tr '\n' ';')"; fi
if grep -- '--context=stub-substrate -n tockmox-test logs -l vm.kubevirt.io/name=k3s-test-01 -c guest-console-log' "$KLOG" >/dev/null; then
  ok "timeout: the console is read with the script's context and namespace"
else bad "timeout: console read target" "calls: $(tr '\n' ';' < "$KLOG")"; fi
# The stub's network line and beacon line must not reach the output, and the stage 3 line still must.
leaks="$(grep -c -F -e '192.0.2.10' -e '198.51.100.1' -e '2001:db8' -e '02:00:00:00:00:01' -e 'files.example.com' -e 'TOCKMOX-BEACON' -e 'ZXhhbXBsZQ' "$OUT" || true)"
if [ "$leaks" = 0 ] && grep -F '    TOCKMOX-STUB-CONSOLE cloud-init: stage 3 never finished' "$OUT" >/dev/null; then
  ok "timeout: no console address, URL host or beacon line reaches the output, and stage 3 still does"
else bad "timeout: console masking" "${leaks} leaked line(s); $(tail -5 "$OUT" | tr '\n' ';')"; fi

if grep -F '    k3s-test-01-root   ErrCreatingPVCPrime   TOCKMOX-STUB-EVENT exceeded quota: stub-ceiling, from <addr>' "$OUT" >/dev/null \
   && ! grep -F 'of another VM' "$OUT" >/dev/null; then
  ok "timeout: the output names the warning event that stopped this VM, masked, and no other VM's"
else bad "timeout: warning events" "$(grep -A3 'Warning events' "$OUT" | tr '\n' ';')"; fi

# ------------------------------------------------------------ 2. the timeout with an unreadable console
run_await fail
if [ "$RC" = 1 ] && grep -F 'TIMEOUT: no usable kubeconfig after 0 minutes.' "$OUT" >/dev/null; then
  ok "failed read: still exits 1 with the TIMEOUT line"
else bad "failed read: exit status and message" "rc=${RC}; $(tail -3 "$OUT" | tr '\n' ';')"; fi
if grep -F '(could not read the guest console log)' "$OUT" >/dev/null && ! grep -F 'stub refused the console' "$OUT" >/dev/null; then
  ok "failed read: the output says the console could not be read, and keeps kubectl's own words back"
else bad "failed read: message" "$(tail -4 "$OUT" | tr '\n' ';')"; fi

if grep -F '    k3s-test-01 (could not read the events)' "$OUT" >/dev/null && ! grep -F 'stub refused the events' "$OUT" >/dev/null; then
  ok "failed read: the output says the events could not be read"
else bad "failed read: events" "$(grep -A3 'Warning events' "$OUT" | tr '\n' ';')"; fi

echo
echo "console-tail-test: ${pass} passed, ${fail} failed"
[ "$fail" -eq 0 ]
