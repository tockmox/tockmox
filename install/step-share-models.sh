#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
#   tockmox-install.sh share-models --context NAME
#
# The install page's "Let everyone in the console see the models" as one command.
# It gives every user read access to the models nobody has set anything on, and
# leaves every other model exactly as it is. Run it again after adding a model.
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=step-lib.sh disable=SC1091
. "$SELF/step-lib.sh"

NS="tockmox-ai"; POD="tockmox-ai-open-webui-0"; ERRS=""
step_cleanup() { rm -f ${ERRS:+"$ERRS"}; }

usage() {
  cat <<USAGE
Tockmox installer: let everyone in the console see the models

  tockmox-install.sh share-models --context NAME [options]

  --namespace NS         default $NS
  --pod NAME             the chat pod (default $POD)
$(common_usage)

  A model with its own settings, restricted or private, is never changed.
  To make a model private again: Admin Settings, Models.
USAGE
}

step_begin share-models
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --namespace) NS="${2:?--namespace needs a name}"; shift 2 ;;
    --pod) POD="${2:?--pod needs a name}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; refuse "unknown argument: $1" ;;
  esac
done
command -v python3 >/dev/null 2>&1 || refuse "python3 is not installed"
name_cluster

# ---------------------------------------------------------------- chat
STEP_NOW="chat-ready"
ERRS="$(mktemp "${TMPDIR:-/tmp}/tockmox-step.XXXXXX")"
STATE="$(k -n "$NS" get pod "$POD" --ignore-not-found \
  -o 'jsonpath={.status.phase}{"|"}{.status.containerStatuses[?(@.name=="open-webui")].ready}' 2>"$ERRS")" \
  || fail "cannot reach the cluster: $(head -n 1 "$ERRS")" "check that it answers, then run this again"
[[ -n "$STATE" ]] || refuse "there is no chat pod $POD in $NS" "install the platform first (apply), and check chat is turned on"
[[ "$STATE" == "Running|true" ]] || finish waiting "chat is still starting" "wait a few minutes and run this again"
step ok chat-ready "chat is running"

# in_pod list | grant JSON -> sets NEW, LEFT and LATER as comma lists, NEW_JSON as sent
in_pod() {
  local out parsed
  out="$(kubectl --context "$CONTEXT" -n "$NS" exec -i "$POD" -c open-webui -- python3 - "$@" \
          <"$SELF/step-share-models.py" 2>"$ERRS")" || {
    if grep -q '^STOP: ' "$ERRS"; then
      refuse "$(sed -n 's/^STOP: //p' "$ERRS" | head -n 1)" \
        "sign in to chat as an administrator, and make each model public in Admin Settings under Models"
    fi
    fail "could not ask chat: $(tail -n 1 "$ERRS")" "run this again"
  }
  parsed="$(printf '%s\n' "$out" | tail -n 1 | python3 -I -c '
import json, sys
d = json.load(sys.stdin)
print(", ".join(d["new"]))
print(", ".join(d["left"]))
print(", ".join(d["later"]))
print(json.dumps(d["new"]))')" || fail "chat gave an answer that cannot be read" "run this again"
  NEW="$(printf '%s\n' "$parsed" | sed -n 1p)"
  LEFT="$(printf '%s\n' "$parsed" | sed -n 2p)"
  LATER="$(printf '%s\n' "$parsed" | sed -n 3p)"
  NEW_JSON="$(printf '%s\n' "$parsed" | sed -n 4p)"
}

# ---------------------------------------------------------------- list
STEP_NOW="list"
in_pod list
[[ -n "$NEW$LEFT" ]] || finish waiting "chat lists no models yet" \
  "name a model (add-model), or wait a few minutes for chat to reach the gateway, then run this again"
step ok list "left as they are: ${LEFT:-none}"
[[ -n "$NEW" ]] || finish skipped "no new model to share; left as they are: $LEFT"
$DRY_RUN && finish ok "dry run: would grant: $NEW"

step ok list "will be shared with every user: $NEW"

# ---------------------------------------------------------------- grant
confirm_cluster
STEP_NOW="grant"
in_pod grant "$NEW_JSON"
[[ -z "$LATER" ]] || step waiting grant "not shared, because it appeared after that list: $LATER" "run this again to see it and decide"
finish ok "every user can now use: ${NEW:-nothing new}" "left as they are: ${LEFT:-none}"
