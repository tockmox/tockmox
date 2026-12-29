#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
#   tockmox-install.sh test-dns --site DIR --context NAME
#
# The install page's DNS check ("Point DNS at Traefik's address") as one command:
# a made-up name under your domain must resolve to Traefik's address, both from
# this computer and from inside the cluster. It writes one short-lived pod and
# removes it. It never changes DNS: that record is yours to add.
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=step-lib.sh disable=SC1091
. "$SELF/step-lib.sh"

# The same image as the page's block. tests/installer holds the two equal.
IMAGE="docker.io/library/busybox:1.38.0"
SITE="./tockmox-site"; RESOLVER=""; NS_PLATFORM="tockmox-platform"; NS_POD="tockmox-monitoring"
POD=""

usage() {
  cat <<USAGE
Tockmox installer: test the wildcard DNS record

  tockmox-install.sh test-dns --site DIR --context NAME [options]

  --site DIR             the generated site repository (default ./tockmox-site)
  --resolver IP          ask this DNS server from this computer (needs dig).
                         Without it, this computer's own resolver is asked
  --image REF            the image for the test pod, for a mirror
                         (default $IMAGE)
  --platform-namespace NS    default $NS_PLATFORM
  --monitoring-namespace NS  where the test pod runs (default $NS_POD)
$(common_usage)
USAGE
}

step_begin test-dns
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --site) SITE="${2:?--site needs a directory}"; shift 2 ;;
    --resolver) RESOLVER="${2:?--resolver needs an IP address}"; shift 2 ;;
    --image) IMAGE="${2:?--image needs a reference}"; shift 2 ;;
    --platform-namespace) NS_PLATFORM="${2:?--platform-namespace needs a name}"; shift 2 ;;
    --monitoring-namespace) NS_POD="${2:?--monitoring-namespace needs a name}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; refuse "unknown argument: $1" ;;
  esac
done

[[ -f "$SITE/site/values/global.yaml" ]] || refuse "$SITE is not a site repository: site/values/global.yaml is missing" "name it with --site"
DOMAIN="$(site_value "$SITE" internalDomain)"
# It goes into a shell command in the pod, so only a plain name passes.
[[ "$DOMAIN" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || refuse "global.internalDomain in $SITE is missing or is not a domain name"
if [[ -n "$RESOLVER" ]]; then
  [[ "$RESOLVER" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || refuse "--resolver must be an IPv4 address"
  command -v dig >/dev/null 2>&1 || refuse "--resolver needs dig, which is not installed here" "leave --resolver off to ask this computer's own resolver"
else
  command -v python3 >/dev/null 2>&1 || refuse "python3 is not installed" "install it, or give --resolver IP (needs dig)"
fi
name_cluster

# ---------------------------------------------------------------- address
STEP_NOW="address"
FOUND="$(k -n "$NS_PLATFORM" get svc -l app.kubernetes.io/name=traefik -o name)" \
  || fail "cannot read services in namespace $NS_PLATFORM" "check that the cluster answers, then run this again"
[[ -n "$FOUND" ]] || refuse "no Traefik service in namespace $NS_PLATFORM" "install the platform first (apply), or name its namespace with --platform-namespace"
ADDRS="$(k -n "$NS_PLATFORM" get svc -l app.kubernetes.io/name=traefik \
  -o jsonpath='{range .items[*].status.loadBalancer.ingress[*]}{.ip}{"\n"}{end}')" \
  || fail "cannot read Traefik's service" "run this again"
ADDR="$(printf '%s\n' "$ADDRS" | sed '/^$/d' | head -n 1)"
[[ -n "$ADDR" ]] || finish waiting "Traefik has no address yet" \
  "wait a few minutes and run this again. If it stays, see docs/administration/load-balancing.md"
step ok address "Traefik's address is $ADDR"
RECORD="add one wildcard record on your DNS server: *.$DOMAIN pointing to $ADDR"

PROBE="tockmox-probe-$RANDOM$RANDOM.$DOMAIN"
info "probe       $PROBE"

if ! $DRY_RUN; then confirm_cluster; fi

# ---------------------------------------------------------------- from here
STEP_NOW="from-here"
if [[ -n "$RESOLVER" ]]; then
  HERE_ANS="$(dig +short +time=3 +tries=2 A "$PROBE" "@$RESOLVER" | grep -E '^[0-9.]+$' || true)"
else
  HERE_ANS="$(python3 -I -c '
import socket, sys
try:
    print("\n".join(sorted({a[4][0] for a in socket.getaddrinfo(sys.argv[1], None, socket.AF_INET)})))
except socket.gaierror:
    pass' "$PROBE")"
fi
has_addr() {  # answers -> true when one of Traefik's addresses is among them
  local a
  for a in $1; do grep -qxF "$a" <<<"$ADDRS" && return 0; done
  return 1
}
HERE_ONE="$(printf '%s\n' "$HERE_ANS" | head -n 1)"
if has_addr "$HERE_ANS"; then step ok from-here "this computer resolves the name to $ADDR"
elif [[ -z "$HERE_ONE" ]]; then step waiting from-here "this computer does not find the name" "$RECORD"
else step waiting from-here "this computer resolves the name to $HERE_ONE, not to Traefik" "$RECORD"
fi

if $DRY_RUN; then
  finish ok "dry run: the test from inside the cluster was not run, and nothing was changed"
fi

# ---------------------------------------------------------------- from the cluster
STEP_NOW="from-cluster"
POD="tockmox-dnscheck-$$-$RANDOM"
# Only ever the pod this run named.
step_cleanup() {
  [[ -n "$POD" ]] || return 0
  k -n "$NS_POD" delete pod "$POD" --ignore-not-found --wait=false >/dev/null 2>&1 || true
}
step running from-cluster "asking from a short-lived pod in $NS_POD"
# --request-timeout is left off: the run waits for the image and the answer.
# The sleep lets the network rules reach the new pod, as on the install page.
OUT="$(kubectl --context "$CONTEXT" -n "$NS_POD" run "$POD" --rm -i --restart=Never \
  --pod-running-timeout=3m --labels=app.kubernetes.io/name=tockmox-dnscheck --image="$IMAGE" -- \
  sh -c "sleep 12; nslookup $PROBE | awk '/^Name:/ {n=1} n && /^Address/ {a=a \$NF \" \"} /NXDOMAIN/ {d=1} END {print \"pod-answer: \" a; if (a && d) print \"pod-ipv6: denied\"}'")" \
  || fail "the test pod did not run" "see: kubectl --context $CONTEXT -n $NS_POD get events"
LINE="$(printf '%s\n' "$OUT" | grep '^pod-answer:' | head -n 1 || true)"
[[ -n "$LINE" ]] || fail "the test pod gave no answer line" "run this again"
POD_ANS="${LINE#pod-answer:}"

if has_addr "$POD_ANS"; then
  step ok from-cluster "the cluster resolves the name to $ADDR"
  # nslookup asks for both kinds of address. Tockmox copes with this answer; other programs may not.
  if grep -q '^pod-ipv6: denied' <<<"$OUT"; then
    step ok ipv6 "your DNS server says 'no such name' to the IPv6 question, for a name that exists. Tockmox works with that, but some of your own programs may not find it" \
      "to put it right in dnsmasq, write local=/$DOMAIN/ and not the domain above it. See docs/administration/external-integrations.md"
  fi
  has_addr "$HERE_ANS" && finish ok "the wildcard record works from this computer and from the cluster"
  finish waiting "the cluster finds the record, this computer does not" "point this computer at the same DNS server, or wait for its cache, then run this again"
fi
if has_addr "$HERE_ANS"; then
  step waiting from-cluster "the cluster does not find the record" "the cluster's nodes use a different DNS server from this computer: add the record there, or change the nodes' DNS server"
  finish waiting "this computer finds the record, the cluster does not" "add the record to the DNS server your cluster's nodes use. Fix this now, or sign-in fails later"
fi
step waiting from-cluster "the cluster does not find the record" "$RECORD"
finish waiting "the wildcard record is not in place" "$RECORD. Then run this again. With one record for each name instead of a wildcard, this test cannot pass"
