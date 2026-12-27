#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# What the installer's step commands share (step-*.sh): how they talk, how they
# report to a program, how they name the cluster and ask before the first write,
# and how they end. Sourced, never run.
#
# THE CONTRACT every step command keeps:
#   exit 0   done
#   exit 1   refused or failed; the message says the next step
#   exit 75  not there yet; run it again (the docs test harness uses 75 this way)
#   --json   standard output carries one JSON line a step and nothing else, the
#            words for people go to standard error, and the last line is "result".
#            No secret ever goes in a line.
#
# macOS bash 3.2 and BSD userland.
# shellcheck disable=SC2034 # what is set here is read by the script that sources this

if [[ -t 1 ]] && [[ -z "${NO_COLOR:-}" ]]; then
  B=$'\033[1m'; R=$'\033[31m'; G=$'\033[32m'; Y=$'\033[33m'; X=$'\033[0m'
else B=""; R=""; G=""; Y=""; X=""; fi
say()  { printf '\n%s== %s%s\n' "$B" "$*" "$X"; }
ok()   { printf '%s  ✓%s %s\n' "$G" "$X" "$*"; }
warn() { printf '%s  !%s %s\n' "$Y" "$X" "$*"; }
err()  { printf '%s  ✗%s %s\n' "$R" "$X" "$*" >&2; }
info() { printf '    %s\n' "$*"; }

JSON=false; CONTEXT=""; YES_CONTEXT=""; YES_SERVER=""; NO_PROMPT=false; DRY_RUN=false
YES_CTX_GIVEN=false; YES_SRV_GIVEN=false
STEP_COMMAND=""; STEP_RESULT_SENT=false; STEP_NOW="check"

# ---------------------------------------------------------------- JSON lines
json_string() {  # value -> a quoted JSON string
  local s="$1" bs=$'\\' dq='"' nl=$'\n' cr=$'\r' tab=$'\t'
  s=${s//"$bs"/$bs$bs}
  s=${s//"$dq"/$bs$dq}
  s=${s//"$nl"/${bs}n}
  s=${s//"$cr"/${bs}r}
  s=${s//"$tab"/${bs}t}
  # Any other control byte (a colour code from a tool's message) is dropped.
  s="$(printf '%s' "$s" | LC_ALL=C tr -d '\000-\037')"
  printf '"%s"' "$s"
}

# emit STATE STEP MESSAGE [NEXT]
#   STATE is running, ok, skipped, waiting, refused or failed.
emit() {
  $JSON || return 0
  local next="null"
  [[ -n "${4:-}" ]] && next="$(json_string "$4")"
  printf '{"v":1,"command":%s,"step":%s,"state":%s,"message":%s,"next":%s}\n' \
    "$(json_string "$STEP_COMMAND")" "$(json_string "$2")" "$(json_string "$1")" \
    "$(json_string "$3")" "$next" >&3
}

# step STATE STEP MESSAGE [NEXT]: says it to the person and to the program.
step() {
  STEP_NOW="$2"
  case "$1" in
    ok|skipped) ok "$3" ;;
    waiting)    warn "$3" ;;
    refused|failed) err "$3" ;;
    *)          info "$3" ;;
  esac
  [[ -z "${4:-}" ]] || info "$4"
  emit "$1" "$2" "$3" "${4:-}"
}

# finish STATE MESSAGE [NEXT]: the last line, then the exit code that goes with it.
finish() {
  local rc=1
  case "$1" in ok|skipped) rc=0 ;; waiting) rc=75 ;; esac
  case "$1" in
    ok|skipped) ok "$2" ;;
    waiting)    warn "$2" ;;
    *)          err "$2" ;;
  esac
  [[ -z "${3:-}" ]] || info "$3"
  STEP_RESULT_SENT=true
  emit "$1" result "$2" "${3:-}"
  exit "$rc"
}
refuse() { emit refused "$STEP_NOW" "$1" "${2:-}"; finish refused "$1" "${2:-}"; }
fail()   { emit failed  "$STEP_NOW" "$1" "${2:-}"; finish failed  "$1" "${2:-}"; }

# A command that ends without saying how (set -e, Ctrl-C) still sends a result.
# A script with temporary things to remove defines step_cleanup.
step_exit() {
  local rc=$?
  if declare -F step_cleanup >/dev/null; then step_cleanup || true; fi
  if ! $STEP_RESULT_SENT && [[ $rc -ne 0 ]]; then
    emit failed result "stopped before finishing (exit $rc)" "read the messages above, then run the same command again"
  fi
}

# step_begin NAME: call first.
step_begin() {
  STEP_COMMAND="$1"
  trap step_exit EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
}

# The flags every step command takes. Sets SHIFT to how many arguments it used,
# or 0 when the argument is not one of these.
SHIFT=0
common_flag() {  # "$@"
  SHIFT=1
  case "$1" in
    --json) if ! $JSON; then JSON=true; exec 3>&1 1>&2; fi ;;
    --context) CONTEXT="${2-}"; SHIFT=$(( $# > 1 ? 2 : 1 )) ;;
    --yes-context) YES_CONTEXT="${2-}"; YES_CTX_GIVEN=true; SHIFT=$(( $# > 1 ? 2 : 1 )) ;;
    --yes-server) YES_SERVER="${2-}"; YES_SRV_GIVEN=true; SHIFT=$(( $# > 1 ? 2 : 1 )) ;;
    --no-prompt) NO_PROMPT=true ;;
    --dry-run) DRY_RUN=true ;;
    *) SHIFT=0 ;;
  esac
}

common_usage() {
  cat <<USAGE
  --context NAME         REQUIRED. The kubectl context of the cluster
  --yes-context NAME     confirm it without a prompt. Must EQUAL --context
  --yes-server URL       confirm the API server the same way. Required with
                         --yes-context: a context NAME can be reused across
                         clusters, the server address is what it points at
  --no-prompt            never read a terminal. Refuses instead
  --dry-run              read and report; change nothing
  --json                 one JSON line a step on standard output
  -h, --help             this

  Exit codes: 0 done, 1 refused or failed, 75 not there yet (run it again).
USAGE
}

# Names the cluster. Call before any contact with it.
SERVER=""
name_cluster() {
  STEP_NOW="check"
  command -v kubectl >/dev/null 2>&1 || refuse "kubectl is not installed" "install it, or run this from the install kit"
  # An EMPTY context is refused, never defaulted: it is what an unset shell
  # variable produces, and kubectl would fall back to the current context.
  [[ -n "${CONTEXT// }" ]] || refuse "--context is missing or empty" "name the cluster: kubectl config get-contexts"
  if $YES_CTX_GIVEN && [[ -z "${YES_CONTEXT// }" ]]; then refuse "--yes-context was given empty"; fi
  if $YES_SRV_GIVEN && [[ -z "${YES_SERVER// }" ]]; then refuse "--yes-server was given empty"; fi
  SERVER="$(kubectl config view --minify --context "$CONTEXT" -o jsonpath='{.clusters[0].cluster.server}' 2>/dev/null || true)"
  [[ -n "$SERVER" ]] || refuse "cannot read the API server address for context '$CONTEXT'" "check the name: kubectl config get-contexts"
  info "context     $CONTEXT"
  info "API server  $SERVER"
}

# kubectl against the named cluster, and nothing else.
k() { kubectl --context "$CONTEXT" --request-timeout=30s "$@"; }

# Asks before the first write. The same two answers bootstrap-secrets asks for.
confirm_cluster() {
  STEP_NOW="confirm"
  if [[ -n "$YES_CONTEXT" || -n "$YES_SERVER" ]]; then
    [[ "$YES_CONTEXT" == "$CONTEXT" ]] \
      || refuse "--yes-context '$YES_CONTEXT' does not match --context '$CONTEXT'. Nothing was changed."
    [[ "$YES_SERVER" == "$SERVER" ]] \
      || refuse "--yes-server '$YES_SERVER' does not match the API server in use, '$SERVER'. Nothing was changed."
    ok "context and API server confirmed by --yes-context and --yes-server"
    return 0
  fi
  local how="re-run with --yes-context '$CONTEXT' --yes-server '$SERVER' if that is the cluster you mean"
  $NO_PROMPT && refuse "the cluster is not confirmed, and --no-prompt was given" "$how"
  (: < /dev/tty) 2>/dev/null || refuse "no terminal to confirm the cluster on" "$how"
  local ans
  printf '  Type the context name to write to that cluster: ' >&2
  read -r ans </dev/tty || ans=""
  [[ "$ans" == "$CONTEXT" ]] || refuse "not confirmed. Nothing was changed."
  printf '  Type the API server it reaches (as shown above): ' >&2
  read -r ans </dev/tty || ans=""
  [[ "$ans" == "$SERVER" ]] || refuse "not confirmed. Nothing was changed."
}

# For a command that writes into the site folder. With the built-in forge, a
# running cluster reads the forge and not the folder: writing there would look
# done and change nothing. Sets SITE_PUBLISHED when the forge holds a copy.
SITE_PUBLISHED=""; SITE_RUNNING=""
site_is_read() {  # site-dir argocd-namespace error-file
  local forge
  forge="$(site_value "$1" siteForge)"
  if ! SITE_RUNNING="$(k -n "$2" get application tockmox-root --ignore-not-found -o name 2>"$3")"; then
    grep -q "doesn't have a resource type" "$3" \
      || fail "cannot tell whether Tockmox is already running: $(head -n 1 "$3")" "check that the cluster answers, then run this again"
    SITE_RUNNING=""
  fi
  if [[ -n "$SITE_RUNNING" && "$forge" == built-in ]]; then
    refuse "Tockmox is already running from its built-in Git server, which does not read this folder" \
      "change it there: docs/administration/changing-your-site.md"
  fi
  if [[ "$forge" == built-in && -z "$SITE_RUNNING" ]]; then
    SITE_PUBLISHED="$(k get namespace tockmox-forge --ignore-not-found -o name)" \
      || fail "cannot tell whether the site was published already" "run this again"
  fi
}

# What to do after a change in the site folder.
site_next() {  # site-dir
  if [[ -n "$SITE_PUBLISHED" ]]; then
    printf '%s' "the built-in Git server may already hold an older copy: run bootstrap-forge again (with a new --kit-out file name) before apply"
  elif [[ "$(site_value "$1" siteForge)" == external ]]; then
    printf '%s' "commit and push the change in $1"
  fi
}

# The site's internal domain, read the way the install page reads it.
site_value() {  # site-dir key
  awk -v k="$2:" '$1==k {print $2; exit}' "$1/site/values/global.yaml" | tr -d "\"'"
}
