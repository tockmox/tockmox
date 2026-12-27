#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# TURNING THINGS OFF: WHAT ARGO CD REFUSES, AND WHAT MUST STOP FIRST. AT RENDER.
#
# Argo CD refuses an automated sync that would delete everything an application
# has ("auto-sync will wipe out all resources", autoSync in its application
# controller). So a layer that renders nothing once its last capability is off
# keeps running, and the switch does nothing. The devops layer renders one small
# ConfigMap that no switch removes, so there the switch works.
#
#   1  the layers that can still end up empty are the ones listed here and named
#      in docs/administration/capabilities.md. A layer that joins them is red
#   2  Workflow automation off: the layer keeps the ConfigMap and nothing else.
#      Private AI off with the Tockmox UI on, as shipped: the layer is not empty,
#      so Argo CD does delete, and the guard in 5 is what stands before the chats
#   3  tockmox-crds must stay on that list, and every object in it says to be left
#      alone: deleting one deletes every ServiceMonitor or rule in the cluster
#   4  red leg: without the ConfigMap, the same reader calls the layer empty
#   5  the keep guard (tockmox.keepGuard, guard.py): a sync stops while a volume,
#      database or workflow definition it would delete is not marked to be kept.
#      Every one the ai and devops layers can render is tried on its own, and the
#      command the guard prints is carried out
#
# Hooks are not counted as objects of a layer, because Argo CD does not.
#
#   tests/layer-never-empty/render.sh            (needs helm, jq and python3 with PyYAML)
set -uo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root" || exit 1
command -v helm >/dev/null 2>&1 || { echo "SKIPPED: helm is not on PATH"; exit 2; }
command -v jq >/dev/null 2>&1 || { echo "SKIPPED: jq is not on PATH"; exit 2; }
python3 -c 'import yaml' 2>/dev/null || { echo "SKIPPED: python3 has no PyYAML"; exit 2; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
want() { # NAME GOT WANTED
  if [ "$2" = "$3" ]; then printf '  ok   %s\n' "$1"
  else printf '  FAIL %s\n         wanted: %s\n         got:    %s\n' "$1" "$3" "$2"; fail=1; fi
}

# Every component follows its capability, so the CI values' own pins do not decide.
unset_apps=()
while read -r a; do unset_apps+=(--set "apps.$a.enabled=null"); done < <(
  awk '/define "tockmox.capabilityOwners"/{f=1;next} f&&/end/{exit} f&&/:/{sub(/:.*/,"");gsub(/ /,"");print}' \
    charts/tockmox-common/templates/_capabilities.tpl)
all_off=(-f profiles/observability-off.yaml)
while read -r c; do all_off+=(--set "capabilities.$c.enabled=false"); done < <(
  awk '/^capabilities:/{f=1;next} f&&/^  [a-zA-Z]+:/{gsub(/[ :]/,"");print;next} f&&/^[^ ]/{exit}' charts/tockmox-ai/values.yaml)
want "0 the lists this test reads are not empty" "$([ "${#unset_apps[@]}" -gt 20 ] && [ "${#all_off[@]}" -gt 10 ] && echo yes)" yes

# objects LAYER ARGS: "Kind/name" of all it renders but hooks, on one line; "none" for nothing.
objects() {
  local l="$1"; shift
  helm template t "charts/tockmox-$l" -f ci/values.yaml "${unset_apps[@]}" "$@" > "$tmp/out" 2> "$tmp/err" \
    || { echo "render failed: $(head -c 300 "$tmp/err")"; return; }
  python3 - "$tmp/out" <<'PY'
import sys, yaml
docs = [d for d in yaml.safe_load_all(open(sys.argv[1])) if isinstance(d, dict)]
names = sorted(f'{d["kind"]}/{d["metadata"]["name"]}' for d in docs
               if not {"argocd.argoproj.io/hook", "helm.sh/hook"} & set(d["metadata"].get("annotations") or {}))
print(" ".join(names) or "none")
PY
}

can_empty="crds ai identity observability exporters"
for d in charts/tockmox-*/; do
  l="$(basename "$d")"; l="${l#tockmox-}"; [ "$l" = common ] && continue
  got="$(objects "$l" "${all_off[@]}" --set tockmoxUi.enabled=false)"
  case "$got" in none) got=empty ;; "render failed"*) ;; *) got=something ;; esac
  case " $can_empty " in *" $l "*) wanted=empty ;; *) wanted=something ;; esac
  want "1 $l, every capability off and the Tockmox UI off: $wanted" "$got" "$wanted"
done
want "2 Workflow automation off" "$(objects devops --set capabilities.workflowAutomation.enabled=false)" \
  "ConfigMap/tockmox-devops-layer"
got="$(objects ai --set capabilities.aiPlane.enabled=false)"
case "$got" in none|"render failed"*) ;; *Deployment/tockmox-ui*) got="not empty" ;; esac
want "2 Private AI off, Tockmox UI as shipped" "$got" "not empty"

helm template t charts/tockmox-crds -f ci/values.yaml > "$tmp/out" 2>&1
kinds="$(grep -c '^kind: CustomResourceDefinition$' "$tmp/out")"
want "3 crds holds only CustomResourceDefinitions" "$(grep -c '^kind:' "$tmp/out")" "$kinds"
want "3 every one is left alone when the layer stops rendering it" \
  "$(grep -c '^    argocd.argoproj.io/sync-options: .*Prune=false' "$tmp/out") $(grep -c '^    argocd.argoproj.io/compare-options: .*IgnoreExtraneous' "$tmp/out")" \
  "$kinds $kinds"

cp -R charts "$tmp/charts-real"
rm -f "$tmp/charts-real/tockmox-devops/templates/layer-marker.yaml"
real="$PWD"; cd "$tmp" && mv charts-real charts && ln -s "$real/ci" ci
red="$(objects devops --set capabilities.workflowAutomation.enabled=false)"
cd "$real" || exit 1
want "4 red leg: without the marker the layer renders nothing" "$red" none

for l in ai devops; do
  more=(-f ci/values-all-on.yaml)   # for ai, a fixture of its own: it turns on what holds data and is off by default
  [ "$l" = ai ] && more=(-f ci/values-context-analyzer.yaml --set modelLifecycle.watch.enabled=true
    --set modelLifecycle.runner.enabled=true --set modelLifecycle.evalGateway.enabled=true
    --set-json 'modelLifecycle.evalGateway.allowedClients=[{"podSelector":{"matchLabels":{"tockmox.com/eval-client":"true"}}}]')
  helm template "tockmox-$l" "charts/tockmox-$l" -n "tockmox-$l" -f ci/values.yaml "${more[@]}" > "$tmp/on.yaml" 2> "$tmp/err" \
    || { want "5 $l renders with everything on" "$(head -c 300 "$tmp/err")" ""; continue; }
  helm template "tockmox-$l" "charts/tockmox-$l" -n "tockmox-$l" -f ci/values.yaml "${unset_apps[@]}" "${all_off[@]}" \
    --set tockmoxUi.enabled=false > "$tmp/off.yaml" 2> "$tmp/err" \
    || { want "5 $l renders with everything off" "$(head -c 300 "$tmp/err")" ""; continue; }
  python3 tests/layer-never-empty/guard.py "$l" "$tmp/on.yaml" "$tmp/off.yaml" || fail=1
done
if [ "$fail" -eq 0 ]; then echo "layer never empty render: PASSED"; else echo "layer never empty render: FAILED"; exit 1; fi
