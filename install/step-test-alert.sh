#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
#   tockmox-install.sh test-alert --context NAME
#
# The install page's test alert as one command. The message is published from
# inside the alert server's pod with the token that pod already holds, so no
# token is read out of the cluster. Only a person can say the message arrived, so
# a sent message ends "waiting" (75), never "done".
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=step-lib.sh disable=SC1091
. "$SELF/step-lib.sh"

NS="tockmox-monitoring"; DEPLOY="tockmox-ntfy"; ERRS=""
step_cleanup() { rm -f ${ERRS:+"$ERRS"}; }

usage() {
  cat <<USAGE
Tockmox installer: send a test alert

  tockmox-install.sh test-alert --context NAME [options]

  --namespace NS         default $NS
$(common_usage)

  Subscribe a device first: the install page, "Subscribe a device".
USAGE
}

step_begin test-alert
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --namespace) NS="${2:?--namespace needs a name}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; refuse "unknown argument: $1" ;;
  esac
done
name_cluster

# ---------------------------------------------------------------- ready
STEP_NOW="ready"
ERRS="$(mktemp "${TMPDIR:-/tmp}/tockmox-step.XXXXXX")"
UP="$(k -n "$NS" get deployment "$DEPLOY" -o 'jsonpath={.status.availableReplicas}' 2>"$ERRS")" \
  || fail "cannot read the alert server: $(head -n 1 "$ERRS")" "check the platform is installed, then run this again"
[[ "${UP:-0}" -gt 0 ]] || finish waiting "the alert server is not ready yet" "wait a few minutes and run this again"
step ok ready "the alert server is running"
$DRY_RUN && finish ok "dry run: no alert was sent"

# ---------------------------------------------------------------- send
confirm_cluster
STEP_NOW="send"
# Single quotes: the pod's shell reads its own variable.
# shellcheck disable=SC2016
k -n "$NS" exec "deploy/$DEPLOY" -- sh -c \
  'NTFY_TOKEN="${NTFY_BRIDGE_TOKEN:?no token in this pod}" ntfy publish --title Tockmox http://127.0.0.1/alerts "install test, ignore"' \
  >/dev/null 2>"$ERRS" || {
    grep -q 'no token in this pod' "$ERRS" \
      && refuse "the alert server's pod holds no token" "see docs/operations/monitoring.md"
    fail "the alert was not sent: $(tail -n 1 "$ERRS")" "run this again; see docs/operations/monitoring.md"
  }
step ok send "sent: \"install test, ignore\""

# How many devices are listening. Only a hint: a phone may check now and then.
COUNT="$(k -n "$NS" exec "deploy/$DEPLOY" -- wget -qO- http://127.0.0.1:9090/metrics 2>/dev/null \
  | awk '$1=="ntfy_subscribers_total" {print int($2); exit}' || true)"
HINT="check that \"install test, ignore\" arrived on your device; nothing else proves it"
[[ "$COUNT" != 0 ]] || HINT="no device is connected right now: subscribe one (the install page, \"Subscribe a device\"), then run this again"
finish waiting "alert sent${COUNT:+; $COUNT device(s) connected right now}" "$HINT"
