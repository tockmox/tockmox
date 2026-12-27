#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
#   tockmox-install.sh install-argocd --context NAME
#
# The fresh-install page's "Install ArgoCD" as one command: helm, with the page's
# six metrics settings, then a wait for the server. An Argo CD that is already
# there and working is left untouched; anything half there that this command did
# not make is refused, never taken over.
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=step-lib.sh disable=SC1091
. "$SELF/step-lib.sh"

REPO_URL="https://argoproj.github.io/argo-helm"
VERSION=""; CHART=""; WAIT=300; NS="argocd"; ERRS=""
step_cleanup() { rm -f ${ERRS:+"$ERRS"}; }

usage() {
  cat <<USAGE
Tockmox installer: install Argo CD

  tockmox-install.sh install-argocd --context NAME [options]

  --chart-version V      a chart version (default: the newest)
  --chart FILE           a chart file you already have, for a site with no internet
  --chart-repo URL       default $REPO_URL
  --wait-seconds N       how long to wait for the server (default $WAIT)
$(common_usage)

  It installs into the namespace argocd. Before the platform is applied,
  'helm uninstall argocd -n argocd' takes it out again.
USAGE
}

step_begin install-argocd
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --chart-version) VERSION="${2:?--chart-version needs a version}"; shift 2 ;;
    --chart) CHART="${2:?--chart needs a file}"; shift 2 ;;
    --chart-repo) REPO_URL="${2:?--chart-repo needs a URL}"; shift 2 ;;
    --wait-seconds) WAIT="${2:?--wait-seconds needs a number}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; refuse "unknown argument: $1" ;;
  esac
done

[[ "$WAIT" =~ ^[0-9]+$ && "$WAIT" -gt 0 ]] || refuse "--wait-seconds must be a number above 0"
[[ -z "$CHART" || -z "$VERSION" ]] || refuse "give --chart or --chart-version, not both"
[[ -z "$CHART" || -f "$CHART" ]] || refuse "there is no chart file at $CHART"
command -v helm >/dev/null 2>&1 || refuse "helm is not installed" "install it, or run this from the install kit"
command -v python3 >/dev/null 2>&1 || refuse "python3 is not installed"
# helm must reach the cluster that was named and confirmed, and no other.
unset HELM_KUBECONTEXT HELM_KUBEAPISERVER HELM_KUBETOKEN
name_cluster

wait_for_server() {
  STEP_NOW="wait"
  step running wait "waiting for the Argo CD server"
  kubectl --context "$CONTEXT" -n "$NS" wait --for=condition=available \
    --timeout="${WAIT}s" deployment/argocd-server >&2 \
    || finish waiting "the Argo CD server is not ready yet" "run this again. If it stays: kubectl --context $CONTEXT -n $NS get pods"
  step ok wait "the Argo CD server is ready"
}

# ---------------------------------------------------------------- check
STEP_NOW="check"
ERRS="$(mktemp "${TMPDIR:-/tmp}/tockmox-step.XXXXXX")"
k get --raw /version >/dev/null 2>"$ERRS" \
  || fail "cannot reach the cluster: $(head -n 1 "$ERRS")" "check that it answers, then run this again"

RELEASE=""; REVISION=""
if OUT="$(helm --kube-context "$CONTEXT" -n "$NS" status argocd -o json 2>"$ERRS")"; then
  RELEASE="$(printf '%s' "$OUT" | python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(d["info"]["status"], int(d["version"]))' 2>/dev/null)" \
    || fail "cannot read the state of the helm release argocd" "see: helm --kube-context $CONTEXT -n $NS status argocd"
  REVISION="${RELEASE##* }"; RELEASE="${RELEASE%% *}"
else
  grep -q 'release: not found' "$ERRS" \
    || fail "cannot read the helm releases: $(head -n 1 "$ERRS")" "check your access to namespace $NS, then run this again"
fi

SERVERS="$(k get deployment -A -l app.kubernetes.io/name=argocd-server \
  -o 'jsonpath={range .items[*]}{.metadata.namespace}{"|"}{.spec.template.spec.containers[0].image}{"|"}{.status.availableReplicas}{"\n"}{end}')" \
  || fail "cannot tell whether Argo CD is already there" "run this again"

HAVE=""; AVAILABLE=0
while IFS='|' read -r ns image up; do
  [[ -n "$ns" ]] || continue
  [[ "$ns" == "$NS" ]] || refuse "there is already an Argo CD in namespace $ns; a second one is not installed" \
    "Tockmox needs it in namespace $NS: docs/administration/argocd.md"
  tag="${image%@*}"; tag="${tag##*:}"
  [[ "$tag" =~ ^v?([0-9]+)\.([0-9]+) ]] \
    || refuse "cannot tell which version of Argo CD is there (image $image)" "check it is 2.6 or newer; then there is nothing to install"
  major="${BASH_REMATCH[1]}"; minor="${BASH_REMATCH[2]}"
  (( major > 2 || (major == 2 && minor >= 6) )) \
    || refuse "the Argo CD there is $tag, older than 2.6. It is left as it is" "upgrade it the way you installed it"
  HAVE="$tag"; AVAILABLE="${up:-0}"
done <<<"$SERVERS"

case "$RELEASE" in
  pending-*|uninstalling) refuse "the helm release argocd is stuck in $RELEASE" \
    "if no other install is running: helm --kube-context $CONTEXT -n $NS history argocd, then roll back or uninstall it" ;;
esac

# Only a FIRST install that failed and left no running server is retried. A later
# failed change may be someone's working Argo CD: an upgrade from here would drop
# their settings and could move them a major version.
if [[ "$RELEASE" == failed ]] && { [[ "$REVISION" != 1 ]] || [[ "$AVAILABLE" -gt 0 ]]; }; then
  refuse "the helm release argocd is there, and its last helm change failed; it is not upgraded over" \
    "repair it the way you installed it: helm --kube-context $CONTEXT -n $NS history argocd"
fi
if [[ -n "$HAVE" && "$RELEASE" != failed ]]; then
  if [[ "$AVAILABLE" -gt 0 ]]; then
    finish skipped "Argo CD $HAVE is already there and working; it is left as it is"
  fi
  [[ "$RELEASE" == deployed ]] || refuse "there is an Argo CD here that is not working, and no helm release of this name installed it" \
    "repair or remove it, then run this again"
  wait_for_server
  finish ok "Argo CD is installed"
fi
if [[ -z "$HAVE" ]]; then
  case "$RELEASE" in
    ""|failed) ;;
    *) refuse "the helm release argocd says $RELEASE, but there is no Argo CD server" \
         "see: helm --kube-context $CONTEXT -n $NS status argocd" ;;
  esac
fi
if [[ -z "$RELEASE" ]]; then
  OWNER="$(k get crd applications.argoproj.io --ignore-not-found \
    -o 'jsonpath={.metadata.annotations.meta\.helm\.sh/release-name}{"|"}{.metadata.annotations.meta\.helm\.sh/release-namespace}')" \
    || fail "cannot read the cluster's resource definitions" "run this again"
  [[ -z "$OWNER" || "$OWNER" == "argocd|$NS" ]] \
    || refuse "there are Argo CD definitions on this cluster, left from another install" \
         "remove that install completely, or finish it, then run this again"
fi
step ok check "Argo CD can be installed"
$DRY_RUN && finish ok "dry run: nothing was installed"

# ---------------------------------------------------------------- install
confirm_cluster
STEP_NOW="install"
if [[ -n "$CHART" ]]; then FROM=("$CHART")
else FROM=(argo-cd --repo "$REPO_URL" ${VERSION:+--version "$VERSION"})
fi
step running install "installing Argo CD; this can take a few minutes"
helm --kube-context "$CONTEXT" upgrade --install argocd "${FROM[@]}" \
  --namespace "$NS" --create-namespace \
  --set controller.metrics.enabled=true \
  --set controller.metrics.serviceMonitor.enabled=false \
  --set server.metrics.enabled=true \
  --set server.metrics.serviceMonitor.enabled=false \
  --set repoServer.metrics.enabled=true \
  --set repoServer.metrics.serviceMonitor.enabled=false >/dev/null 2>"$ERRS" \
  || fail "helm did not install it: $(tail -n 1 "$ERRS")" "read the message, then run this again"
step ok install "helm installed Argo CD"
wait_for_server
finish ok "Argo CD is installed"
