#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. The test-alert step: the message is sent with the token the pod already holds,
# which is never read out of the cluster.

# shellcheck source=lib/step-env.sh disable=SC1091
. "$HERE/lib/step-env.sh"

ta_run() { st_run test-alert "${ST_YES[@]}" --json "$@"; }
ta_sent() { if [[ -f "$D/sent" ]]; then grep -c '^args:' "$D/sent"; else echo 0; fi; }
ta_msg() { python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["message"])' "$D/stdout"; }
ta_leaks() { cat "$D/stdout" "$D/stderr" "$D/calls" | grep -c MARKER_TOKEN || true; }

path_begin "T1" "test-alert: sent from the pod, with the pod's token"
st_case send '{"subscribers": 2}'
ta_run
st_is "sent: only a person can say it arrived" 75 waiting
assert_artifact "one message" "ta_sent" "1"
assert_artifact "to the alerts topic, with the page's words" "grep -c 'args: publish --title Tockmox http://127.0.0.1/alerts install test, ignore' '$D/sent'" "1"
assert_artifact "the client gets the pod's token" "grep -c '^token: tk_MARKER_TOKEN' '$D/sent'" "1"
assert_artifact "no Secret is asked for" "grep -ci secret '$D/calls' || true" "0"
assert_artifact "the token is on no command line and in no output" "ta_leaks" "0"
assert_artifact "says how many devices are connected" "ta_msg | grep -c '2 device'" "1"
st_case nobody '{"subscribers": 0}'; ta_run
st_is "nobody connected" 75 waiting
assert_artifact "says to subscribe" "st_next | grep -c 'subscribe'" "1"

path_begin "T2" "test-alert: refusals"
st_case notready '{"ntfy_ready": ""}'; ta_run
st_is "the alert server is not ready" 75 waiting
assert_artifact "not ready: nothing sent" "ta_sent" "0"
st_case notoken '{"pod_token": ""}'; ta_run
st_is "no token in the pod" 1 refused
assert_artifact "no token: nothing sent" "ta_sent" "0"
st_case sendfails '{"send_fails": true}'; ta_run
st_is "the server turns it down" 1 failed

path_begin "T3" "test-alert: nothing before the confirmation"
st_case unconfirmed
st_run test-alert --context lab-test --no-prompt --json
st_is "not confirmed" 1 refused
assert_artifact "not confirmed: nothing sent" "ta_sent" "0"
ta_run --dry-run
st_is "--dry-run" 0 ok
assert_artifact "--dry-run sends nothing" "ta_sent" "0"
