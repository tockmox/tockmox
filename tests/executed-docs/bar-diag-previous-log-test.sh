#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Hermetic test for the previous-log block lib/p09-bar-diag.py --pods adds to the DIAG dump: a container that started
# and crashed also gets the last lines of its `kubectl logs --previous`, so a failed run names its crash cause from the
# log alone. No cluster: kubectl is a stub that answers from its arguments and records what it was asked.
#
#   A. a container in CrashLoopBackOff (and one terminated, restarted) gets at most 20 previous-log lines, naming pod
#      and container, and the call is read-only, names its cluster and namespace, and asks for --previous --tail=20
#   B. a Running container that never restarted gets no previous-log block and no logs call
#   C. a `logs --previous` call that errors gives one line saying the previous log was unreadable, and the dump
#      still names every other container and exits 0
#
#   ./tests/executed-docs/bar-diag-previous-log-test.sh
#   DIAG_PY=/path/to/p09-bar-diag.py ./tests/executed-docs/bar-diag-previous-log-test.sh     another copy
# shellcheck disable=SC2015  # `test && ok || bad`: ok only prints and counts, so it cannot fail into bad
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DIAG_PY="${DIAG_PY:-${HERE}/lib/p09-bar-diag.py}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
pass=0; fail=0
ok()  { pass=$((pass+1)); printf 'ok   %s\n' "$1"; }
bad() { fail=$((fail+1)); printf 'FAIL %s\n     %s\n' "$1" "${2:-}"; }
has() { printf '%s' "$1" | grep -F -- "$2" >/dev/null; }

BIN="${TMP}/bin"; mkdir -p "$BIN"
cat > "$BIN/kubectl" <<'STUB'
#!/usr/bin/env python3
import os, sys
with open(os.path.join(os.environ["SB"], "calls.log"), "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\n")
a = sys.argv[1:]
if "logs" in a and "--previous" in a:
    pod = a[a.index("logs") + 1]
    if pod == "broken-pod":
        sys.stderr.write("Error from server (BadRequest): previous terminated container not found\n"); sys.exit(1)
    for i in range(1, 26):
        print("%s line-%d: panic: cannot bind :2746" % (pod, i))
    sys.exit(0)
sys.stderr.write("stub kubectl: no answer for: %s\n" % " ".join(a)); sys.exit(1)
STUB
chmod +x "$BIN/kubectl"
SB="${TMP}/sb"; mkdir -p "$SB"

cat > "${SB}/pods.json" <<'EOF'
{"kind":"List","items":[
 {"metadata":{"name":"argo-server-1","namespace":"argocd"},"status":{"phase":"Running",
   "containerStatuses":[{"name":"server","image":"argo:1","ready":false,"restartCount":4,
     "state":{"waiting":{"reason":"CrashLoopBackOff","message":"back-off 2m40s"}},
     "lastState":{"terminated":{"reason":"Error","exitCode":1}}}]}},
 {"metadata":{"name":"authentik-2","namespace":"authentik"},"status":{"phase":"Failed",
   "containerStatuses":[{"name":"worker","image":"ak:2","ready":false,"restartCount":2,
     "state":{"terminated":{"reason":"Error","exitCode":137}}}]}},
 {"metadata":{"name":"fine-3","namespace":"argocd"},"status":{"phase":"Running",
   "containerStatuses":[{"name":"ui","image":"ui:1","ready":true,"restartCount":0,"state":{"running":{"startedAt":"x"}}}]}},
 {"metadata":{"name":"slow-4","namespace":"argocd"},"status":{"phase":"Running",
   "containerStatuses":[{"name":"app","image":"app:1","ready":false,"restartCount":0,"state":{"running":{"startedAt":"x"}}}]}}
]}
EOF
cat > "${SB}/pods-broken.json" <<'EOF'
{"kind":"List","items":[
 {"metadata":{"name":"broken-pod","namespace":"argocd"},"status":{"phase":"Running",
   "containerStatuses":[{"name":"main","image":"m:1","ready":false,"restartCount":3,
     "state":{"waiting":{"reason":"CrashLoopBackOff"}},"lastState":{"terminated":{"reason":"Error","exitCode":2}}}]}},
 {"metadata":{"name":"zz-other","namespace":"argocd"},"status":{"phase":"Pending",
   "containerStatuses":[{"name":"c","image":"c:1","ready":false,"restartCount":0,"state":{"waiting":{"reason":"ImagePullBackOff"}}}]}}
]}
EOF

run() { SB="$SB" KUBE_CONTEXT=stub-ctx PATH="${BIN}:${PATH}" python3 -I "$DIAG_PY" --pods < "$1"; }

# A, B
: > "${SB}/calls.log"
out="$(run "${SB}/pods.json")"; rc=$?
[ "$rc" = 0 ] && ok "dump exits 0" || bad "dump exits 0" "rc=${rc}"
n="$(printf '%s\n' "$out" | grep -cF 'pod argo-server-1: container server previous log: argo-server-1 line-')"
has "$out" "pod argo-server-1: container server previous log: argo-server-1 line-25: panic: cannot bind :2746" \
  && has "$out" "line-6: panic" && ! has "$out" "line-5: panic" && [ "$n" = 20 ] \
  && ok "A: a crash loop gets the last 20 previous-log lines, naming pod and container" \
  || bad "A: a crash loop gets the last 20 previous-log lines, naming pod and container" "${n} lines: $(printf '%s\n' "$out" | head -4)"
has "$out" "pod authentik-2: container worker previous log: authentik-2 line-25" \
  && ok "A: a terminated, restarted container gets its previous log too" || bad "A: a terminated, restarted container gets its previous log too" "$out"
calls="$(cat "${SB}/calls.log")"
grep -xF -- '--context=stub-ctx --request-timeout=20s -n argocd logs argo-server-1 -c server --previous --tail=20' <<<"$calls" >/dev/null \
  && ok "A: the call is read-only, names its cluster and namespace, and asks for --previous --tail=20" \
  || bad "A: the call is read-only, names its cluster and namespace, and asks for --previous --tail=20" "$calls"
printf '%s\n' "$out" | grep -E 'fine-3|slow-4' | grep -F 'previous log' >/dev/null \
  && bad "B: a Running, never-restarted container gets no previous-log block" "$out" \
  || ok "B: a Running, never-restarted container gets no previous-log block"
printf '%s\n' "$calls" | grep -E 'fine-3|slow-4' >/dev/null \
  && bad "B: no logs call is made for a Running, never-restarted container" "$calls" \
  || ok "B: no logs call is made for a Running, never-restarted container"
has "$out" "pod slow-4 (Running): container app, image app:1: running, not ready, 0 restart(s)" \
  && ok "B: such a container is still listed as before" || bad "B: such a container is still listed as before" "$out"

# C
: > "${SB}/calls.log"
out="$(run "${SB}/pods-broken.json")"; rc=$?
[ "$(printf '%s\n' "$out" | grep -c 'pod broken-pod: container main previous log unreadable')" = 1 ] \
  && ok "C: a failing logs call gives one unreadable line" || bad "C: a failing logs call gives one unreadable line" "$out"
has "$out" "pod zz-other (Pending): container c, image c:1: waiting ImagePullBackOff" && [ "$rc" = 0 ] \
  && ok "C: the dump still completes and exits 0" || bad "C: the dump still completes and exits 0" "rc=${rc} ${out}"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
