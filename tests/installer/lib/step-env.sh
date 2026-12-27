#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by the step-*-tests.sh files: a fake cluster (lib/step-shims/kubectl) and the helpers to
# run one step command against it and read what it did. HERMETIC: nothing here reaches a network or
# a cluster, and nothing here is evidence that a real cluster behaves as the fake does.

ST="$WORK/steps"; mkdir -p "$ST"
ST_SITE="$SITE_C/tockmox-site"
# shellcheck disable=SC2034 # used by the files that source this one
ST_DOMAIN="$(awk '$1=="internalDomain:" {print $2; exit}' "$ST_SITE/site/values/global.yaml")"
ST_SERVER="https://192.0.2.10:6443"
# shellcheck disable=SC2034 # used by the files that source this one
ST_YES=(--context lab-test --yes-context lab-test --yes-server "$ST_SERVER" --no-prompt)

st_case() {  # name [world-json]  ->  a fresh directory with its own copy of the site
  D="$ST/$1"; rm -rf "$D"; mkdir -p "$D"
  cp -R "$ST_SITE" "$D/site"
  printf '%s\n' "${2:-{\}}" > "$D/world.json"
  : > "$D/calls"
}
ST_STATUS=0
st_run() {  # args for tockmox-install.sh, run in $D against the fake
  set +e
  ( cd "$D" && env PATH="$D/bin:$HERE/lib/step-shims:$PATH" FAKE="$D" NO_COLOR=1 \
      bash "$INSTALLER" "$@" </dev/null ) >"$D/stdout" 2>"$D/stderr"
  ST_STATUS=$?
  set -e
}
st_calls() { grep -cE "$1" "$D/calls" || true; }
# Every line of standard output is one JSON object with the five keys, and the last is the result.
# Prints "STATE" of the result, or why not.
st_result() {
  python3 -I - "$D/stdout" <<'PY'
import json, sys
try:
    rows = [json.loads(l) for l in open(sys.argv[1]).read().splitlines()]
    assert rows, "no lines"
    for r in rows:
        assert set(r) == {"v", "command", "step", "state", "message", "next"}, "keys %s" % sorted(r)
        assert r["state"] in {"running", "ok", "skipped", "waiting", "refused", "failed"}, r["state"]
    assert [r["step"] for r in rows].count("result") == 1 and rows[-1]["step"] == "result", "result not last"
    print(rows[-1]["state"])
except Exception as e:
    print("NOT JSON LINES: %s" % e)
PY
}
st_next() { python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["next"] or "")' "$D/stdout"; }
st_is() {  # what, exit, result-state
  assert_artifact "$1: exit $2" "echo $ST_STATUS" "$2"
  assert_artifact "$1: result $3" "st_result" "$3"
}
