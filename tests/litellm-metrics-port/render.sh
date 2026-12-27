#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# shellcheck disable=SC2015  # `ok ... || bad ...`: ok and bad are printf wrappers that return 0, so C runs only when A or B failed
#
# THE MODEL GATEWAY'S DEDICATED METRICS PORT, AT RENDER.
#
# The gateway's /metrics on the API port needs a LiteLLM key, so a scrape of it
# with no credentials is down. litellm-helm can serve metrics on a separate,
# keyless port (metricsServer); this proves what an operator who turns it on
# gets, and what the policy layer does about who can reach it.
#
#   1  default: no metrics port, no env var, no metrics Service, no ServiceMonitor
#   2  switched on: the env var, the container port, a ClusterIP metrics Service,
#      and a ServiceMonitor that scrapes the Service's `metrics` port
#   3  a custom port reaches all of those
#   4  policy defaults: the AI namespace's allow-intra-namespace and
#      allow-from-traefik admit the port (the residual exposure, stated, not
#      hidden), and the gate can see it
#   5  aiEgress.gatewayMetricsPort set: no rule but Prometheus's admits the
#      port, Prometheus still can, and the other ports are still admitted
#   6  a port outside 1024 to 65534 is refused by name
#
#   tests/litellm-metrics-port/render.sh       (needs helm and python3 with PyYAML)
set -uo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root" || exit 1
command -v helm >/dev/null 2>&1 || { echo "litellm-metrics-port render: REFUSING ... helm is not on PATH" >&2; echo "SKIPPED: helm is not on PATH" >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "litellm-metrics-port render: REFUSING ... python3 is not on PATH" >&2; echo "SKIPPED: python3 is not on PATH" >&2; exit 2; }
python3 -c 'import yaml' 2>/dev/null || { echo "litellm-metrics-port render: REFUSING ... PyYAML is missing" >&2; echo "SKIPPED: PyYAML is missing" >&2; exit 2; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
ok()  { printf '  ok   %s\n' "$1"; }
bad() { printf '  FAIL %s\n' "$1"; fail=1; }
# The Tockmox UI (on by default) brings a metrics Service and a ServiceMonitor of its own; this file is about the
# gateway's, so the UI is off in every AI render here.
ai()  { helm template t charts/tockmox-ai -f ci/values.yaml --set tockmoxUi.enabled=false "$@" > "$tmp/ai.yaml" 2> "$tmp/err"; }
pol() { helm template t charts/tockmox-policy -f ci/values.yaml "$@" > "$tmp/pol.yaml" 2> "$tmp/err"; }
why() { grep -oE 'execution error.*|Error:.*' "$tmp/err" | head -c 240; }

cat > "$tmp/check.py" <<'PY'
import sys, yaml

mode, path = sys.argv[1], sys.argv[2]
docs = [d for d in yaml.safe_load_all(open(path)) if isinstance(d, dict)]
kind = lambda k: [d for d in docs if d.get("kind") == k]

def gateway_containers():
    for d in kind("Deployment"):
        for c in d["spec"]["template"]["spec"].get("containers", []):
            if "litellm" in str(c.get("image", "")):
                yield d, c

def metrics_services():
    return [s for s in kind("Service") if s["metadata"]["name"].endswith("-metrics")]

if mode == "off":
    errs = []
    for d, c in gateway_containers():
        if any(e.get("name") == "PROMETHEUS_METRICS_PORT" for e in c.get("env", [])):
            errs.append("PROMETHEUS_METRICS_PORT is set by default")
        if any(p.get("name") == "metrics" for p in c.get("ports", [])):
            errs.append("a metrics container port renders by default")
    if metrics_services():
        errs.append("a -metrics Service renders by default")
    if kind("ServiceMonitor"):
        errs.append("a ServiceMonitor renders by default")
    if not list(gateway_containers()):
        errs.append("no gateway Deployment rendered, so this proves nothing")
    sys.exit("; ".join(errs) if errs else 0)

if mode == "on":
    port = int(sys.argv[3])
    errs = []
    found = list(gateway_containers())
    if not found:
        sys.exit("no gateway Deployment rendered")
    for d, c in found:
        env = {e.get("name"): e.get("value") for e in c.get("env", [])}
        if env.get("PROMETHEUS_METRICS_PORT") != str(port):
            errs.append("PROMETHEUS_METRICS_PORT is %r, want %r" % (env.get("PROMETHEUS_METRICS_PORT"), str(port)))
        ports = {p.get("name"): p.get("containerPort") for p in c.get("ports", [])}
        if ports.get("metrics") != port:
            errs.append("container port metrics is %r, want %r" % (ports.get("metrics"), port))
    svcs = metrics_services()
    if len(svcs) != 1:
        sys.exit("want one -metrics Service, got %d" % len(svcs))
    svc = svcs[0]
    if svc["spec"].get("type", "ClusterIP") != "ClusterIP":
        errs.append("the metrics Service is not ClusterIP")
    sp = {p.get("name"): p.get("port") for p in svc["spec"]["ports"]}
    if sp != {"metrics": port}:
        errs.append("metrics Service ports are %r, want only metrics: %d" % (sp, port))
    for s in kind("Service"):
        if s is not svc and any(p.get("port") == port or p.get("name") == "metrics" for p in s["spec"].get("ports", [])):
            errs.append("Service %s also exposes the metrics port" % s["metadata"]["name"])
    sms = kind("ServiceMonitor")
    if len(sms) != 1:
        sys.exit("want one ServiceMonitor, got %d" % len(sms))
    sm = sms[0]["spec"]
    eps = sm.get("endpoints", [])
    if [e.get("port") for e in eps] != ["metrics"]:
        errs.append("ServiceMonitor endpoints are %r, want only the metrics port" % [e.get("port") for e in eps])
    want = sm.get("selector", {}).get("matchLabels", {})
    have = svc["metadata"].get("labels", {})
    if not want or any(have.get(k) != v for k, v in want.items()):
        errs.append("ServiceMonitor selector does not select the metrics Service")
    sys.exit("; ".join(errs) if errs else 0)

if mode == "netpol":
    ns, port, expect = sys.argv[3], int(sys.argv[4]), sys.argv[5]
    pols = [d for d in kind("NetworkPolicy") if d["metadata"].get("namespace") == ns]
    if not any(p["metadata"]["name"] == "default-deny-ingress" for p in pols):
        sys.exit("no AI default-deny policy rendered in %s, so this proves nothing" % ns)

    def selects_gateway(sel):
        # An empty selector, or one that only excludes the isolated eval gateway.
        sel = sel or {}
        if sel.get("matchLabels"):
            return False
        return all(e.get("key") == "tockmox.com/isolated" and e.get("operator") == "DoesNotExist" for e in sel.get("matchExpressions", []))

    def admits_tcp(rule, p):
        ports = rule.get("ports")
        if not ports:
            return True
        for e in ports:
            if str(e.get("protocol", "TCP")) != "TCP":
                continue
            lo = e.get("port")
            if not isinstance(lo, int):
                continue
            if lo <= p <= e.get("endPort", lo):
                return True
        return False

    def prometheus_only(rule):
        peers = rule.get("from")
        if not peers:
            return False
        return all(((x.get("podSelector") or {}).get("matchLabels") or {}).get("app.kubernetes.io/name") == "prometheus" for x in peers)

    exposed, prom_ok, other_ports_ok = [], False, {}
    for p in pols:
        if "Ingress" not in (p["spec"].get("policyTypes") or []) or not selects_gateway(p["spec"].get("podSelector")):
            continue
        for r in p["spec"].get("ingress") or []:
            if admits_tcp(r, port):
                if prometheus_only(r):
                    prom_ok = True
                else:
                    exposed.append(p["metadata"]["name"])
            if p["metadata"]["name"] in ("allow-intra-namespace", "allow-from-traefik"):
                other_ports_ok[p["metadata"]["name"]] = admits_tcp(r, 4000) and admits_tcp(r, 65000) and admits_tcp(r, 1100)
    if not prom_ok:
        sys.exit("Prometheus is not admitted on port %d" % port)
    if expect == "clean":
        if exposed:
            sys.exit("admitted to non-Prometheus sources on port %d by: %s" % (port, ", ".join(sorted(set(exposed)))))
        if set(other_ports_ok) != {"allow-intra-namespace", "allow-from-traefik"} or not all(other_ports_ok.values()):
            sys.exit("the other ports are no longer admitted by the intra-namespace and Traefik rules: %r" % other_ports_ok)
    else:
        if sorted(set(exposed)) != ["allow-from-traefik", "allow-intra-namespace"]:
            sys.exit("the default render should admit port %d via allow-intra-namespace and allow-from-traefik, got %r" % (port, sorted(set(exposed))))
    sys.exit(0)

sys.exit("unknown mode %s" % mode)
PY
chk() { python3 "$tmp/check.py" "$@" 2>&1; }

ON=(--set litellm.metricsServer.enabled=true --set litellm.serviceMonitor.enabled=true)

ai && o="$(chk off "$tmp/ai.yaml")" && ok "1 default: no metrics port, env var, Service or ServiceMonitor" || bad "1 default: ${o:-$(why)}"
ai "${ON[@]}" && o="$(chk on "$tmp/ai.yaml" 4001)" && ok "2 on: env var, container port, ClusterIP metrics Service, ServiceMonitor on the metrics port" || bad "2 on: ${o:-$(why)}"
ai "${ON[@]}" --set litellm.metricsServer.port=4101 && o="$(chk on "$tmp/ai.yaml" 4101)" && ok "3 a custom port reaches the env var, the ports and the Service" || bad "3 custom port: ${o:-$(why)}"

pol && o="$(chk netpol "$tmp/pol.yaml" tockmox-ai 4001 exposed)" && ok "4 policy defaults: the intra-namespace and Traefik rules admit the port (the stated residual)" || bad "4 policy defaults: ${o:-$(why)}"
pol --set aiEgress.gatewayMetricsPort=4001 && o="$(chk netpol "$tmp/pol.yaml" tockmox-ai 4001 clean)" && ok "5 gatewayMetricsPort=4001: only Prometheus reaches 4001, other ports still admitted" || bad "5 gatewayMetricsPort=4001: ${o:-$(why)}"
pol --set aiEgress.gatewayMetricsPort=4101 && o="$(chk netpol "$tmp/pol.yaml" tockmox-ai 4101 clean)" && ok "5b gatewayMetricsPort=4101: only Prometheus reaches 4101" || bad "5b gatewayMetricsPort=4101: ${o:-$(why)}"

for v in 80 70000; do
  if pol --set aiEgress.gatewayMetricsPort="$v"; then bad "6 gatewayMetricsPort=$v rendered"
  elif grep -q 'gatewayMetricsPort' "$tmp/err"; then ok "6 gatewayMetricsPort=$v is refused by name"
  else bad "6 gatewayMetricsPort=$v refused for another reason: $(why)"; fi
done

[ "$fail" = 0 ] && { echo "litellm metrics port render: PASSED"; exit 0; }
echo "litellm metrics port render: FAILED"; exit 1
