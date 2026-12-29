#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
#   tockmox-install.sh apply --site DIR --context NAME [--until platform|ready]
#
# The install page's phase 3 as one command: apply bootstrap/root.yaml, the one
# file you apply yourself, then watch what Argo CD installs from it. It applies
# only when no tockmox-root is there, so running it again only watches.
#
# THERE IS NO UNDO. Once applied, Argo CD installs the platform; taking it out is
# docs/operations/uninstall.md. So everything that can be checked beforehand is.
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=step-lib.sh disable=SC1091
. "$SELF/step-lib.sh"

SITE="./tockmox-site"; ARGO_NS="argocd"; UNTIL="platform"; WAIT=1800; ERRS=""
# The readiness bar: clean for this long, as the page's two looks three minutes
# apart. The variables are for tests/installer.
POLL="${TOCKMOX_STEP_POLL_SECONDS:-10}"
STABLE="${TOCKMOX_STEP_STABLE_SECONDS:-180}"
step_cleanup() { rm -f ${ERRS:+"$ERRS"}; }

usage() {
  cat <<USAGE
Tockmox installer: apply the root Application and wait

  tockmox-install.sh apply --site DIR --context NAME [options]

  --site DIR             the generated site repository (default ./tockmox-site)
  --until platform       (default) stop when the platform part is Synced and Healthy and
                         the sealed secrets have landed: time to set the DNS record
  --until ready          stop when every part of Tockmox is Synced and Healthy, and has
                         stayed so for three minutes: the page's readiness bar
  --wait-seconds N       how long to wait before reporting "not yet" (default $WAIT)
  --argocd-namespace NS  default $ARGO_NS
$(common_usage)

  There is no undo. See docs/operations/uninstall.md.
USAGE
}

step_begin apply
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --site) SITE="${2:?--site needs a directory}"; shift 2 ;;
    --until) UNTIL="${2:?--until needs platform or ready}"; shift 2 ;;
    --wait-seconds) WAIT="${2:?--wait-seconds needs a number}"; shift 2 ;;
    --argocd-namespace) ARGO_NS="${2:?--argocd-namespace needs a name}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; refuse "unknown argument: $1" ;;
  esac
done

[[ "$UNTIL" == platform || "$UNTIL" == ready ]] || refuse "--until must be platform or ready, not '$UNTIL'"
[[ "$WAIT" =~ ^[0-9]+$ ]] || refuse "--wait-seconds must be a number"
ROOT="$SITE/bootstrap/root.yaml"
[[ -f "$ROOT" ]] || refuse "$ROOT is missing: $SITE is not a generated site" "name it with --site"
WANT_REPO="$(awk '$1=="repoURL:" {print $2; exit}' "$ROOT" | tr -d "\"'")"
[[ -n "$WANT_REPO" ]] || refuse "root.yaml names no repository"
# Every Application the site declares, so that one not there yet is not "ready".
EXPECT="tockmox-root"
for f in "$SITE"/bootstrap/applications/*.yaml; do
  [[ -f "$f" ]] || continue
  EXPECT="$EXPECT $(awk '/^metadata:/ {m=1} m && $1=="name:" {print $2; m=0}' "$f" | tr '\n' ' ')"
done
# The check below looks where root.yaml writes, or it checks nothing.
ROOT_NS="$(awk '/^metadata:/ {m=1; next} /^[^ #]/ {m=0} m && $1=="namespace:" {print $2; exit}' "$ROOT" | tr -d "\"'")"
[[ -z "$ROOT_NS" || "$ROOT_NS" == "$ARGO_NS" ]] \
  || refuse "--argocd-namespace is $ARGO_NS, but root.yaml puts it in $ROOT_NS" "leave the flag off, or give --argocd-namespace $ROOT_NS"
name_cluster

# ---------------------------------------------------------------- check
STEP_NOW="check"
ERRS="$(mktemp "${TMPDIR:-/tmp}/tockmox-step.XXXXXX")"
if ! k get crd applications.argoproj.io -o name >/dev/null 2>"$ERRS"; then
  grep -q 'NotFound' "$ERRS" && refuse "Argo CD is not installed on this cluster" "install it first: docs/deployment/fresh-install.md"
  fail "cannot reach the cluster: $(head -n 1 "$ERRS")" "check that it answers, then run this again"
fi
HAVE_REPO="$(k -n "$ARGO_NS" get application tockmox-root --ignore-not-found -o 'jsonpath={.spec.source.repoURL}')" \
  || fail "cannot tell whether tockmox-root is there" "run this again"
if [[ -n "$HAVE_REPO" && "$HAVE_REPO" != "$WANT_REPO" ]]; then
  refuse "a tockmox-root is already there and reads $HAVE_REPO, not $WANT_REPO" \
    "check the context and the --site folder. Nothing was changed"
fi

if [[ -z "$HAVE_REPO" ]]; then
  if grep -rq PLACEHOLDER_SITE_REPO_URL "$SITE/bootstrap"; then
    refuse "the site still has the repository placeholder" "do the install page's step 2b, then run this again"
  fi
  SEALED=("$SITE"/secrets/*.sealed.yaml)
  [[ -f "${SEALED[0]}" ]] || refuse "there are no sealed secrets in $SITE/secrets" "create them first: $0 bootstrap-secrets --help"
  # The policy layer refuses to render without the node list, unless that rule is off.
  POLICY="$SITE/site/values/policy.yaml"
  if [[ -f "$SITE/bootstrap/applications/tockmox-policy.yaml" ]] \
     && ! grep -Eq '^[^#]*nodeOriginSources:' "$POLICY" 2>/dev/null \
     && ! grep -A2 -E '^[[:space:]]+platform_netpol:' "$POLICY" 2>/dev/null | grep -E 'enabled:[[:space:]]*false' >/dev/null; then
    refuse "the policy layer has no node address list yet" "run: tockmox-install.sh write-node-sources --site $SITE --context $CONTEXT"
  fi
  if [[ "$(site_value "$SITE" siteForge)" == built-in ]]; then
    FORGE_NS="$(k get namespace tockmox-forge --ignore-not-found -o name)" || fail "cannot read namespaces" "run this again"
    [[ -n "$FORGE_NS" ]] || refuse "the built-in Git server is not set up yet, so there is nothing for Argo CD to read" \
      "run bootstrap-forge first: $0 bootstrap-forge --help"
  fi
  step ok check "ready to apply"
  if $DRY_RUN; then finish ok "dry run: would apply $ROOT, and nothing was changed"; fi
  confirm_cluster
  STEP_NOW="apply"
  # create, not apply: it never changes a root made since the check above.
  if ! k create --save-config -f "$ROOT" >&2 2>"$ERRS"; then
    cat "$ERRS" >&2
    grep -q 'AlreadyExists' "$ERRS" \
      && refuse "a tockmox-root appeared while this was waiting to be confirmed; it was not changed" "run this again to check which one it is"
    fail "the cluster did not accept $ROOT: $(tail -n 1 "$ERRS")" "read the message above"
  fi
  step ok apply "applied $ROOT"
else
  step skipped apply "tockmox-root is already there; it is left as it is"
  if $DRY_RUN; then finish ok "dry run: nothing to apply"; fi
fi

# ---------------------------------------------------------------- wait
STEP_NOW="wait"
APPS_PATH='jsonpath={range .items[*]}{.metadata.name}{"|"}{.status.sync.status}{"|"}{.status.health.status}{"\n"}{end}'
DEADLINE=$((SECONDS + WAIT)); CLEAN_SINCE=""; SEEN=false; LAST=""; PENDING=""; SECRETS=""; NAMED=""
while :; do
  if LIST="$(k -n "$ARGO_NS" get applications -o "$APPS_PATH" 2>"$ERRS")"; then
    SEEN=true; PENDING=""; READY=0; TOTAL=0; SECRETS=""; PLATFORM=""; OTHERS=""
    # site-apps holds your own applications, so the page leaves it out.
    while IFS='|' read -r name sync health; do
      [[ -n "$name" && "$name" != site-apps ]] || continue
      # Only what the site declares is Tockmox's to wait for.
      if [[ " $EXPECT " != *" $name "* ]]; then OTHERS="${OTHERS:+$OTHERS, }$name"; continue; fi
      TOTAL=$((TOTAL + 1))
      if [[ "$sync" == Synced && "$health" == Healthy ]]; then READY=$((READY + 1))
      else PENDING="$PENDING $name"; fi
      [[ "$name" != site-secrets ]] || SECRETS="$sync"
      [[ "$name" != tockmox-platform ]] || PLATFORM="$sync/$health"
    done <<<"$LIST"
    for name in $EXPECT; do
      [[ "$name" != site-apps ]] || continue
      case $'\n'"$LIST" in *$'\n'"$name|"*) ;; *) PENDING="$PENDING $name"; TOTAL=$((TOTAL + 1)) ;; esac
    done
    if [[ -n "$OTHERS" && "$OTHERS" != "$NAMED" ]]; then
      NAMED="$OTHERS"; step skipped wait "not part of Tockmox, not waited for: $OTHERS"
    fi
    if [[ "$READY of $TOTAL" != "$LAST" ]]; then
      LAST="$READY of $TOTAL"; step running wait "$LAST ready"
    fi
    if [[ "$UNTIL" == platform ]]; then
      # Healthy alone comes too early: Argo CD can say it while the last waves, Traefik's
      # Service among them, are not made yet. Synced means nothing is missing.
      if [[ "$PLATFORM" == Synced/Healthy ]] && { [[ "$SECRETS" == Synced ]] || [[ " $EXPECT " != *" site-secrets "* ]]; }; then
        finish ok "the platform part is up. Next: the DNS record" "tockmox-install.sh test-dns --site $SITE --context $CONTEXT"
      fi
    elif [[ -z "$PENDING" && "$TOTAL" -gt 1 ]]; then
      [[ -n "$CLEAN_SINCE" ]] || { CLEAN_SINCE=$SECONDS; step running wait "everything is ready; checking that it stays so for ${STABLE}s"; }
      (( SECONDS - CLEAN_SINCE < STABLE )) || finish ok "every part of Tockmox is Synced and Healthy, and stayed so"
      # A clean cluster finishes the bar, however little waiting time is left.
      sleep "$POLL"; continue
    else
      CLEAN_SINCE=""
    fi
  else
    CLEAN_SINCE=""; warn "no answer from the cluster: $(head -n 1 "$ERRS")"
  fi
  (( SECONDS < DEADLINE )) || break
  sleep "$POLL"
done

$SEEN || fail "the cluster never answered after the apply" "check it, then run this again: it only watches"
NEXT="run this again to keep watching. If it stays, see the install page, \"If something fails\""
if [[ "$UNTIL" == platform && -n "$SECRETS" && "$SECRETS" != Synced ]]; then
  NEXT="if site-secrets stays $SECRETS for ten minutes, Argo CD cannot read your site repository: docs/administration/argocd.md"
fi
finish waiting "not ready yet ($LAST ready). Waiting on:$PENDING" "$NEXT"
