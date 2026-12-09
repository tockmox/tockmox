#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# THE HA PROFILE RENDERS, AND THE SINGLE-NODE DEFAULT DOES NOT MOVE.
#
#   ./tools/check-ha-profile.sh              the cases below
#   ./tools/check-ha-profile.sh --selftest   mutate a copy of the profile; each mutation must go red
#   HA_PROFILE=FILE ./tools/check-ha-profile.sh   assert on another copy of the profile
#
# profiles/ha.yaml is docs/deployment/sizing.md's HA values as a file. This
# renders the layers under it and asserts on the RENDERED objects:
#
#   A  the default (ci/values.yaml, no profile) keeps the single-node values:
#      one Longhorn replica, soft anti-affinity on, one CloudNativePG instance
#      for the model gateway, and no CoreDNS-HA object in kube-system
#   B  with the profile, Longhorn writes 3 replicas into its StorageClass and
#      default settings, replica-soft-anti-affinity is false, and kube-system
#      carries the CoreDNS-HA HorizontalPodAutoscaler (minReplicas 2) and its
#      PodDisruptionBudget
#   C  with the profile, the model gateway's CloudNativePG Cluster has 3 instances
#   D  every layer accepts the profile: a profile goes to all nine, and a key one
#      layer's closed schema does not know would be refused there
#   E  the identity database takes its instances from the identity layer's own
#      file, the route the profile's comment names, and renders 3 instances
#
# NOT CHECKED: that a three-node cluster schedules these objects, holds quorum,
# or survives a node loss. Nothing in this tree runs those; see
# docs/deployment/deployment-shapes.md.
#
# EXIT 2 is skipped, not passed, as everywhere in this directory.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
for t in helm python3; do
  if ! command -v "$t" >/dev/null 2>&1; then echo "check-ha-profile: SKIPPED ... $t is not on PATH" >&2; echo "SKIPPED: $t is not on PATH" >&2; exit 2; fi
done
python3 -I -c 'import yaml' 2>/dev/null || { echo "check-ha-profile: SKIPPED ... python3 -I has no PyYAML" >&2; echo "SKIPPED: python3 has no PyYAML" >&2; exit 2; }

PROFILE="${HA_PROFILE:-profiles/ha.yaml}"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT

if [ "${1:-}" = "--selftest" ]; then
  # Each mutated copy of the profile must turn the check red; the shipped file
  # must be green. A check that cannot go red is not a check.
  rc=0
  if bash tools/check-ha-profile.sh >"$T/st.out" 2>&1; then echo "  ok   shipped profile: green"; else echo "  FAIL shipped profile should be green"; cat "$T/st.out"; rc=1; fi
  mut() { # label, sed expression
    sed "$2" "$PROFILE" > "$T/m.yaml"
    if cmp -s "$T/m.yaml" "$PROFILE"; then echo "  FAIL mutation '$1' did not apply"; rc=1; return; fi
    if HA_PROFILE="$T/m.yaml" bash tools/check-ha-profile.sh >"$T/m.out" 2>&1; then echo "  FAIL mutation '$1' stayed green"; rc=1; else echo "  ok   mutation '$1': red"; fi
  }
  mut "Longhorn at one replica"        's/defaultClassReplicaCount: 3/defaultClassReplicaCount: 1/'
  mut "soft anti-affinity left on"     's/replicaSoftAntiAffinity: false/replicaSoftAntiAffinity: true/'
  mut "CoreDNS HA switched off"        's/enabled: true/enabled: false/'
  mut "model gateway at one instance"  's/instances: 3/instances: 1/'
  mut "identity keys in a shared file" 's/^modelGateway:/identity:\n  database:\n    instances: 3\nmodelGateway:/'
  exit "$rc"
fi

FAILS=0; NCHK=0
ok()  { NCHK=$((NCHK + 1)); echo "  ok    $*"; }
bad() { NCHK=$((NCHK + 1)); FAILS=$((FAILS + 1)); echo "  FAIL  $*"; }

# render CHART OUTFILE [helm args...]: the chart under the default values, then any extra files
render() {
  rl_chart="$1"; rl_out="$2"; shift 2
  helm template t "$rl_chart" -f ci/values.yaml "$@" > "$rl_out" 2> "$rl_out.err"
}

# lh FILE KEY -> the values written after KEY on its lines, sorted and de-duplicated, one per line.
# Longhorn writes these as plain YAML, quoted, or inside a JSON string; the scan takes the
# token after the key on the same line whichever form it is in.
lh() {
  python3 -I - "$1" "$2" <<'PY'
import re, sys
text = open(sys.argv[1]).read(); key = sys.argv[2]
vals = set()
for line in text.splitlines():
    if key in line:
        vals.update(re.findall(r'\btrue\b|\bfalse\b|(?<![\w.-])\d+\b', line.split(key, 1)[1]))
for v in sorted(vals): print(v)
PY
}
# has FILE KEY VALUE / hasnot FILE KEY VALUE: via a file, not a pipe, so pipefail cannot read a closed pipe as a miss
has()    { lh "$1" "$2" > "$T/lh.out"; grep -qx -- "$3" "$T/lh.out"; }
hasnot() { lh "$1" "$2" > "$T/lh.out"; ! grep -qx -- "$3" "$T/lh.out"; }

# cluster FILE KIND NAME -> spec.instances of that object, or MISSING
instances() {
  python3 -I - "$1" "$2" "$3" <<'PY'
import sys, yaml
path, kind, name = sys.argv[1:4]
for d in yaml.safe_load_all(open(path)):
    if isinstance(d, dict) and d.get("kind") == kind and (d.get("metadata") or {}).get("name") == name:
        print((d.get("spec") or {}).get("instances", "UNSET")); sys.exit(0)
print("MISSING")
PY
}

# coredns FILE -> "minReplicas PDBfound" for the kube-system objects named tockmox-coredns-ha, or MISSING
coredns() {
  python3 -I - "$1" <<'PY'
import sys, yaml
hpa = pdb = None
for d in yaml.safe_load_all(open(sys.argv[1])):
    if not isinstance(d, dict): continue
    m = d.get("metadata") or {}
    if m.get("name") != "tockmox-coredns-ha" or m.get("namespace") != "kube-system": continue
    if d.get("kind") == "HorizontalPodAutoscaler": hpa = d
    if d.get("kind") == "PodDisruptionBudget": pdb = d
if not hpa or not pdb:
    print("MISSING"); sys.exit(0)
print("%s %s" % (hpa["spec"].get("minReplicas"), "pdb"))
PY
}

# A: the default
render charts/tockmox-platform "$T/stock.yaml"
if [ ! -s "$T/stock.yaml" ]; then bad "A the default platform layer renders: $(head -c 200 "$T/stock.yaml.err")"
else
  if has "$T/stock.yaml" numberOfReplicas 1 && hasnot "$T/stock.yaml" numberOfReplicas 3; then ok "A default: the Longhorn class writes 1 replica"
  else bad "A default: Longhorn replicas (found: $(lh "$T/stock.yaml" numberOfReplicas | tr '\n' ' '), wanted 1)"; fi
  if has "$T/stock.yaml" replica-soft-anti-affinity true && hasnot "$T/stock.yaml" replica-soft-anti-affinity false; then ok "A default: replica-soft-anti-affinity is on"
  else bad "A default: replica-soft-anti-affinity is not on"; fi
  if [ "$(coredns "$T/stock.yaml")" = MISSING ]; then ok "A default: no CoreDNS-HA objects in the render"
  else bad "A default: a CoreDNS-HA object renders with the switch off"; fi
fi
render charts/tockmox-ai "$T/stock-ai.yaml"
if [ ! -s "$T/stock-ai.yaml" ]; then bad "A the default AI layer renders: $(head -c 200 "$T/stock-ai.yaml.err")"
else
  got="$(instances "$T/stock-ai.yaml" Cluster tockmox-litellm-db)"
  if [ "$got" = 1 ]; then ok "A default: the model gateway database has 1 instance"; else bad "A default: model gateway instances (found $got, wanted 1)"; fi
fi

# B: the profile on the platform layer
render charts/tockmox-platform "$T/ha.yaml" -f "$PROFILE"
if [ ! -s "$T/ha.yaml" ]; then bad "B the platform layer renders with the profile: $(head -c 240 "$T/ha.yaml.err")"
else
  ok "B the platform layer renders with the profile"
  if has "$T/ha.yaml" numberOfReplicas 3; then ok "B profile: the Longhorn class writes 3 replicas"
  else bad "B profile: Longhorn replicas (found: $(lh "$T/ha.yaml" numberOfReplicas | tr '\n' ' '), wanted 3)"; fi
  if has "$T/ha.yaml" replica-soft-anti-affinity false && hasnot "$T/ha.yaml" replica-soft-anti-affinity true; then ok "B profile: replica-soft-anti-affinity is off"
  else bad "B profile: replica-soft-anti-affinity is not off"; fi
  got="$(coredns "$T/ha.yaml")"
  if [ "$got" = "2 pdb" ]; then ok "B profile: kube-system carries the CoreDNS-HA HPA (minReplicas 2) and its PDB"
  else bad "B profile: CoreDNS-HA objects (found '$got', wanted '2 pdb')"; fi
fi

# C: the profile on the model gateway
render charts/tockmox-ai "$T/ha-ai.yaml" -f "$PROFILE"
if [ ! -s "$T/ha-ai.yaml" ]; then bad "C the AI layer renders with the profile: $(head -c 240 "$T/ha-ai.yaml.err")"
else
  got="$(instances "$T/ha-ai.yaml" Cluster tockmox-litellm-db)"
  if [ "$got" = 3 ]; then ok "C profile: the model gateway database has 3 instances"; else bad "C profile: model gateway instances (found $got, wanted 3)"; fi
fi

# D: every layer accepts the profile
layers=0
for c in charts/tockmox-*; do
  n="$(basename "$c")"
  case "$n" in tockmox-common) continue ;; esac
  layers=$((layers + 1))
  if helm template t "$c" -f ci/values.yaml -f "$PROFILE" >/dev/null 2>"$T/d.err"; then :
  else bad "D $n refuses the profile: $(head -c 240 "$T/d.err")"; fi
done
if [ "$layers" -ge 8 ]; then ok "D the other layers accept the profile ($layers layers reached)"
else bad "D the layers were reached (only $layers found)"; fi

# E: identity instances from the identity layer's own file
printf 'identity:\n  database:\n    instances: 3\n' > "$T/identity-site.yaml"
render charts/tockmox-identity "$T/id.yaml" -f "$PROFILE" -f "$T/identity-site.yaml"
if [ ! -s "$T/id.yaml" ]; then bad "E the identity layer renders with its own instances file: $(head -c 240 "$T/id.yaml.err")"
else
  got="$(instances "$T/id.yaml" Cluster tockmox-authentik-db)"
  if [ "$got" = 3 ]; then ok "E identity: the Authentik database has 3 instances from the identity file"; else bad "E identity: instances (found $got, wanted 3)"; fi
fi

[ "$FAILS" -eq 0 ] || { echo "check-ha-profile: FAIL ($FAILS of $NCHK)" >&2; exit 1; }
echo "check-ha-profile: ok ($NCHK checks)"
