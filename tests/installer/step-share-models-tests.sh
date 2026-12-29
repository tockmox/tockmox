#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. The share-models step: who gets to see a model, and above all which access
# lists are never touched. The chat pod is lib/step-shims/fakechat.py.

# shellcheck source=lib/step-env.sh disable=SC1091
. "$HERE/lib/step-env.sh"

SM_GROUP='[{"principal_type":"group","principal_id":"g1","permission":"read"}]'
sm_run() { st_run share-models "${ST_YES[@]}" --json "$@"; }
sm_writes() { if [[ -f "$D/writes" ]]; then sort "$D/writes" | tr '\n' ' '; else echo none; fi; }
sm_grants() { python3 -I -c 'import json,sys; c=json.load(open(sys.argv[1]))["chat"]; print(json.dumps(c[sys.argv[2]].get(sys.argv[3]), separators=(",",":")))' "$D/world.json" "$1" "$2"; }
sm_all() { cat "$D/stdout" "$D/stderr"; }
sm_msg() { python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["message"])' "$D/stdout"; }

path_begin "S1" "share-models: a fresh install, and again"
st_case fresh '{"chat": {"models": ["a", "org/b c"]}}'
sm_run
st_is "fresh install" 0 ok
assert_artifact "every model is granted" "sm_writes" "a org/b c "
assert_artifact "to every user, read only" "sm_grants saved a" '[{"principal_type":"user","principal_id":"*","permission":"read"}]'
assert_artifact "names them" "sm_msg | grep -c 'a, org/b c'" "1"
assert_artifact "the password is nowhere" "sm_all | grep -c MARKER_PASSWORD || true; grep -c MARKER_PASSWORD '$D/calls' || true" $'0\n0'
rm "$D/writes"; sm_run
st_is "run again" 0 skipped
assert_artifact "run again: writes nothing" "sm_writes" "none"

path_begin "S2" "share-models: what someone set is left alone"
st_case kept "{\"chat\": {\"models\": [\"a\", \"b\", \"p\", \"x\", \"l:latest\"], \"own\": \"mine-own\",
  \"saved\": {\"a\": $SM_GROUP, \"p\": [], \"l\": $SM_GROUP}, \"presets\": {\"x\": $SM_GROUP, \"custom\": $SM_GROUP}}}"
sm_run
st_is "with settings already there" 0 ok
assert_artifact "only the untouched model is granted" "sm_writes" "b "
assert_artifact "a restricted model keeps its group" "sm_grants saved a" "$SM_GROUP"
assert_artifact "a private one stays private" "sm_grants saved p" "[]"
assert_artifact "a custom model with a gateway model's id keeps its list" "sm_grants presets x" "$SM_GROUP"
assert_artifact "the ones left are named" "grep '\"step\":\"list\"' '$D/stdout' | grep -c 'left as they are: a, p, x, l:latest, mine-own, custom'" "1"
st_case unsure '{"chat": {"models": ["a"], "lookup_fails": true}}'
sm_run
st_is "a lookup that fails" 0 skipped
assert_artifact "when unsure, nothing is granted" "sm_writes" "none"

path_begin "S3" "share-models: not there yet, and refusals"
st_case starting '{"chat": {"pod": "Pending|false"}}'; sm_run
st_is "chat is still starting" 75 waiting
st_case nopod '{"chat": {"pod": ""}}'; sm_run
st_is "no chat pod" 1 refused
st_case none '{"chat": {"models": []}}'; sm_run
st_is "no models yet" 75 waiting
st_case nopw '{"chat": {"models": ["a"], "no_password": true}}'; sm_run
st_is "no first administrator" 1 refused
assert_artifact "says why" "sm_msg | grep -c 'no bootstrap administrator'" "1"
st_case badpw '{"chat": {"models": ["a"], "bad_password": true}}'; sm_run
st_is "the first administrator cannot sign in" 1 refused

st_case appears '{"chat": {"models": ["a"], "appears": ["late"]}}'
sm_run
st_is "a model that appears while the person decides" 0 ok
assert_artifact "only what was shown is granted" "sm_writes" "a "
assert_artifact "shown before the question" "grep -c '\"message\":\"will be shared with every user: a\"' '$D/stdout'" "1"
assert_artifact "the late one is named" "sm_all | grep -c 'not shared, because it appeared after that list: late' | sed 's/^[1-9]$/yes/'" "yes"

path_begin "S5" "share-models: it leaves alone exactly what the install page's block leaves alone"
sm_lookup() { sed -n '/^def has_settings/,/^new = /p' "$1" | grep -v '^$' || true; }
SM_PAGE="$(sm_lookup "$REPO_ROOT/docs/deployment/install.md")"
assert_artifact "the page has the lookup" "grep -c '^def has_settings' <<<\"\$SM_PAGE\"" "1"
assert_artifact "the script's is the same, line for line" "sm_lookup \"$REPO_ROOT/install/step-share-models.py\"" "$SM_PAGE"

path_begin "S4" "share-models: nothing before the confirmation"
st_case unconfirmed '{"chat": {"models": ["a"]}}'
st_run share-models --context lab-test --no-prompt --json
st_is "not confirmed" 1 refused
assert_artifact "not confirmed: the names were shown first" "grep -c 'will be shared with every user: a' '$D/stderr'" "1"
assert_artifact "not confirmed: nothing granted" "sm_writes" "none"
sm_run --dry-run
st_is "--dry-run" 0 ok
assert_artifact "--dry-run grants nothing" "sm_writes" "none"
assert_artifact "--dry-run says what it would do" "sm_msg | grep -c 'would grant: a'" "1"
