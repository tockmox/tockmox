#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Assert, ON THE RENDER, that the observability layer refuses two Prometheus
# replicas behind a Service with no sessionAffinity, and only that.
#
#   ./tools/check-prometheus-affinity.sh              the cases below
#   ./tools/check-prometheus-affinity.sh --selftest   prove each assertion can go red
#   PROM_AFFINITY_CHART=DIR ./tools/check-prometheus-affinity.sh   assert on another copy
#
#   replicas 1 / unset   renders, no sessionAffinity ClientIP on the Prometheus Service
#   replicas 2, unset    refused; the error names the reason and prints the values block
#   replicas 2, ClientIP renders, and the Service carries sessionAffinity: ClientIP
#   replicas 2, None     renders (an explicit answer), the Service carries no ClientIP
#
# The error text is read, not the exit code: `helm template` exits 1 for every
# failure, and a case that broke for another reason must not read as "refused".
#
# NOT PROVEN: that kube-proxy pins a client to a replica, or that the replicas
# then agree on ALERTS (they do not; docs/operations/monitoring.md says so).
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
command -v helm >/dev/null 2>&1 || { echo "check-prometheus-affinity: helm not on PATH" >&2; echo "SKIPPED: helm is not on PATH" >&2; exit 2; }
python3 -I -c 'import yaml' 2>/dev/null || { echo "check-prometheus-affinity: python3 -I (isolated) has no PyYAML" >&2; echo "SKIPPED: python3 has no PyYAML" >&2; exit 2; }

if [ "${1:-}" = "--selftest" ]; then
  # Each mutation of the chart must turn the check red; the unmutated copy must be
  # green. The mutations are made on a COPY of the chart, never on the tree.
  st="$(mktemp -d "${TMPDIR:-/tmp}/prom-affinity-st.XXXXXX")"; trap 'rm -rf "$st"' EXIT
  rc=0
  fresh() { rm -rf "$st/c"; mkdir -p "$st/c"; cp -R charts "$st/c/charts"; }
  run() { PROM_AFFINITY_CHART="$st/c/charts/tockmox-observability" bash tools/check-prometheus-affinity.sh >"$st/out" 2>&1; }
  fresh
  if run; then echo "  ok   unmutated copy: green"; else echo "  FAIL unmutated copy should be green"; cat "$st/out"; rc=1; fi
  expect_red() { # name, old, new (in the preflight)
    fresh
    if ! python3 -I - "$st/c/charts/tockmox-observability/templates/preflight.yaml" "$2" "$3" <<'PY'
import sys
p, old, new = sys.argv[1:4]
t = open(p).read()
if old not in t:
    print("mutation target not found: " + old); sys.exit(3)
open(p, "w").write(t.replace(old, new, 1))
PY
    then echo "  FAIL mutation '$1' did not apply"; rc=1; return; fi
    if run; then echo "  FAIL mutation '$1' stayed green"; rc=1; else echo "  ok   mutation '$1': red"; fi
  }
  # shellcheck disable=SC2016  # Helm template text, matched literally
  {
    expect_red "the condition is inverted"            '(gt $promReplicas 1) (not $promAffinity)' '(le $promReplicas 1) (not $promAffinity)'
    expect_red "the guard is gone"                    '(gt $promReplicas 1) (not $promAffinity)' '(gt $promReplicas 1) false'
    expect_red "the guard fires at one replica"       '(gt $promReplicas 1) (not $promAffinity)' '(gt $promReplicas 0) (not $promAffinity)'
    expect_red "an explicit None is refused too"      '(not $promAffinity)' '(not (eq $promAffinity "ClientIP"))'
    expect_red "the refusal loses the values block"   'sessionAffinity: ClientIP\n' 'sessionAffinity: x\n'
    expect_red "the refusal loses its reason"         'sends each request to whichever replica' 'is wrong'
  }
  exit "$rc"
fi

chart="${PROM_AFFINITY_CHART:-charts/tockmox-observability}"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/prom-affinity.XXXXXX")"; trap 'rm -rf "$tmp"' EXIT
fail=0
ok()  { printf '  ok   %s\n' "$1"; }
bad() { printf '  FAIL %s\n       %s\n' "$1" "$2"; fail=1; }
echo "helm: $(helm version --short 2>/dev/null)"

K=kube-prometheus-stack.prometheus
render() { # out-file, extra helm args...
  local o="$1"; shift
  helm template t "$chart" -f ci/values.yaml "$@" > "$o" 2>"$o.err"
}
# svc FILE: prints "<sessionAffinity> <replicas>" of the Prometheus Service and object.
svc() {
  python3 -I - "$1" <<'PY'
import sys, yaml
d = [x for x in yaml.load_all(open(sys.argv[1]), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)) if isinstance(x, dict)]
s = [x for x in d if x.get("kind") == "Service" and x["spec"].get("selector", {}).get("app.kubernetes.io/name") == "prometheus"]
p = [x for x in d if x.get("kind") == "Prometheus"]
if len(s) != 1 or len(p) != 1: print("MISSING %d %d" % (len(s), len(p))); sys.exit(0)
print("%s %s" % (s[0]["spec"].get("sessionAffinity") or "unset", p[0]["spec"].get("replicas")))
PY
}

render "$tmp/one.yaml"
if [ -s "$tmp/one.yaml" ]; then
  got="$(svc "$tmp/one.yaml")"
  case "$got" in
    "unset 1"|"None 1") ok "replicas unset: one Prometheus, no ClientIP ($got)" ;;
    *) bad "replicas unset renders one Prometheus with no affinity" "got: $got" ;;
  esac
else bad "replicas unset renders" "$(head -c 240 "$tmp/one.yaml.err")"; fi

render "$tmp/one2.yaml" --set "$K.prometheusSpec.replicas=1"
if [ -s "$tmp/one2.yaml" ] && cmp -s "$tmp/one.yaml" "$tmp/one2.yaml"; then ok "replicas 1 renders exactly as the default"
else bad "replicas 1 renders exactly as the default" "$(head -c 240 "$tmp/one2.yaml.err")"; fi

render "$tmp/two.yaml" --set "$K.prometheusSpec.replicas=2"
if [ ! -s "$tmp/two.yaml" ] && grep -q "service.sessionAffinity is unset" "$tmp/two.yaml.err" \
   && grep -q "replicas is 2" "$tmp/two.yaml.err" && grep -q "sessionAffinity: ClientIP" "$tmp/two.yaml.err"; then
  ok "replicas 2 with affinity unset is refused, and the error names the reason and prints the values block"
else bad "replicas 2 with affinity unset is refused by name" "rendered=$([ -s "$tmp/two.yaml" ] && echo yes || echo no) stderr: $(head -c 240 "$tmp/two.yaml.err")"; fi

render "$tmp/aff.yaml" --set "$K.prometheusSpec.replicas=2" --set "$K.service.sessionAffinity=ClientIP"
got="$( [ -s "$tmp/aff.yaml" ] && svc "$tmp/aff.yaml" )"
if [ "$got" = "ClientIP 2" ]; then ok "replicas 2 with ClientIP: the Service carries sessionAffinity ClientIP"
else bad "replicas 2 with ClientIP renders the affinity" "got: ${got:-nothing} $(head -c 240 "$tmp/aff.yaml.err")"; fi

render "$tmp/none.yaml" --set "$K.prometheusSpec.replicas=2" --set "$K.service.sessionAffinity=None"
got="$( [ -s "$tmp/none.yaml" ] && svc "$tmp/none.yaml" )"
if [ "$got" = "None 2" ]; then ok "replicas 2 with an explicit None renders, with no ClientIP"
else bad "replicas 2 with an explicit None renders" "got: ${got:-nothing} $(head -c 240 "$tmp/none.yaml.err")"; fi

[ "$fail" -eq 0 ] || { echo "check-prometheus-affinity: FAIL" >&2; exit 1; }
echo "check-prometheus-affinity: ok"
