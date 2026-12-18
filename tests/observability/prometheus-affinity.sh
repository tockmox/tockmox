#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# TWO PROMETHEUS REPLICAS REFUSE TO RENDER WITHOUT SESSION AFFINITY.
#
#   1  replicas 2, no sessionAffinity: the render fails and the message prints
#      the values block to paste
#   2  replicas 1 (and unset): renders, and exactly as the default does
#   3  replicas 2 with sessionAffinity ClientIP: renders
#
#   tests/observability/prometheus-affinity.sh       (needs helm)
set -uo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root" || exit 1
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
ok()  { printf '  ok   %s\n' "$1"; }
bad() { printf '  FAIL %s\n' "$1"; fail=1; }
obs() { helm template t charts/tockmox-observability -f ci/values.yaml "$@" > "$tmp/out.yaml" 2> "$tmp/err"; }
R=kube-prometheus-stack.prometheus.prometheusSpec.replicas
A=kube-prometheus-stack.prometheus.service.sessionAffinity

if obs --set "$R=2"; then
  bad "1 replicas 2 with no affinity rendered"
elif grep -q 'sessionAffinity: ClientIP' "$tmp/err" && grep -q 'replicas: 2' "$tmp/err"; then
  ok "1 replicas 2 with no affinity is refused and prints the values block"
else
  bad "1 refused without the values block: $(head -c 300 "$tmp/err")"
fi

if obs; then
  cp "$tmp/out.yaml" "$tmp/default.yaml"
  ok "2a default renders"
else
  bad "2a default: $(head -c 300 "$tmp/err")"
fi
if obs --set "$R=1"; then
  if cmp -s "$tmp/out.yaml" "$tmp/default.yaml"; then
    ok "2b replicas 1 renders exactly as the default"
  else
    bad "2b replicas 1 differs from the default"
  fi
else
  bad "2b replicas 1: $(head -c 300 "$tmp/err")"
fi

if obs --set "$R=2" --set "$A=ClientIP"; then
  ok "3 replicas 2 with sessionAffinity ClientIP renders"
else
  bad "3 replicas 2 with affinity: $(head -c 300 "$tmp/err")"
fi

if [ "$fail" = 0 ]; then
  echo "prometheus affinity render: PASSED"
  exit 0
fi
echo "prometheus affinity render: FAILED"
exit 1
