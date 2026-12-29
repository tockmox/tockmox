#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. install/step-test-dns.sh, and the parts of install/step-lib.sh every step
# command shares (confirming the cluster, the JSON lines, the exit codes).

# shellcheck source=lib/step-env.sh disable=SC1091
. "$HERE/lib/step-env.sh"

path_begin "D1" "test-dns: the record is right from here and from the cluster"
# This computer's resolver is stood in for, so no test depends on a real name server.
REAL_PY="$(command -v python3)"
dns_case() {  # name world here-answer
  st_case "$1" "$2"; mkdir -p "$D/bin"
  cat > "$D/bin/python3" <<SH
#!/bin/sh
case "\$3" in *getaddrinfo*) printf '%s\n' "$3"; exit 0 ;; esac
exec "$REAL_PY" "\$@"
SH
  chmod +x "$D/bin/python3"
  # The fake kubectl must not be started through that stand-in.
  { printf '#!%s\n' "$REAL_PY"; tail -n +2 "$HERE/lib/step-shims/kubectl"; } > "$D/bin/kubectl"
  chmod +x "$D/bin/kubectl"
}
ADDR=192.0.2.200

dns_case ok '{}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "right record" 0 ok
assert_artifact "one test pod is run" "st_calls '\"run\"'" "1"
assert_artifact "that pod, by name, is removed" \
  "grep -c \"\$(grep '\"run\"' '$D/calls' | grep -o 'tockmox-dnscheck-[0-9-]*' | head -n 1)\\\", \\\"--ignore-not-found\" '$D/calls'" "1"
assert_artifact "every cluster call names the context" \
  "grep -v -- '\"--context\", \"lab-test\"' '$D/calls' | wc -l | tr -d ' '" "0"
assert_artifact "the pod asks for a made-up name under the site's domain" \
  "grep -cE 'nslookup tockmox-probe-[0-9]+\\.$ST_DOMAIN ' '$D/calls'" "1"

dns_case plain '{}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}"
assert_artifact "without --json: exit 0" "echo $ST_STATUS" "0"
assert_artifact "without --json: no JSON on screen" "grep -c '^{' '$D/stdout' || true" "0"

path_begin "D2" "test-dns: a record that is missing or wrong is 'not yet', with what to add"
dns_case none '{"pod_answer": ""}' ""
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "no record" 75 waiting
assert_artifact "the next step is the exact record" "st_next | grep -cF '*.$ST_DOMAIN pointing to $ADDR'" "1"
dns_case elsewhere '{"pod_answer": "192.0.2.9"}' 192.0.2.9
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "record points elsewhere" 75 waiting
dns_case cluster-differs '{"pod_answer": ""}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "only the cluster misses it" 75 waiting
assert_artifact "it names the cluster's DNS server" "st_next | grep -c 'nodes use'" "1"
dns_case here-differs '{}' ""
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "only this computer misses it" 75 waiting

path_begin "D2b" "test-dns: a DNS server that denies the name to the IPv6 question is named, and stops nobody"
dns_case no-ipv6-name '{"no_ipv6_name": true}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "IPv4 answers, IPv6 says no such name" 0 ok
assert_artifact "it says what the DNS server does" "grep -c 'no such name.*IPv6' '$D/stdout'" "1"
assert_artifact "and what to change, with this site's domain" "grep -cF 'local=/$ST_DOMAIN/' '$D/stdout'" "1"
dns_case ipv6-fine '{}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
assert_artifact "a DNS server that answers rightly gets no such line" "grep -c 'IPv6' '$D/stdout' || true" "0"
dns_case no-name-at-all '{"pod_answer": ""}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "no address at all is still the missing record" 75 waiting
assert_artifact "and not called an IPv6 fault" "grep -c 'IPv6' '$D/stdout' || true" "0"

path_begin "D3" "test-dns: states it refuses or cannot finish"
dns_case no-traefik '{"traefik": null}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "no Traefik service" 1 refused
assert_artifact "no pod is run" "st_calls '\"run\"'" "0"
dns_case pending '{"traefik": []}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "Traefik has no address yet" 75 waiting
dns_case unreachable '{"unreachable": true}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "cluster does not answer" 1 failed
dns_case pod-fails '{"pod_fails": true}' $ADDR
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "the pod does not run" 1 failed
assert_artifact "its removal is still asked for" "st_calls '\"delete\", \"pod\"'" "1"
dns_case dry '{}' $ADDR
st_run test-dns --site "$D/site" --context lab-test --dry-run --json
st_is "dry run" 0 ok
assert_artifact "dry run writes nothing" "st_calls '\"run\"|\"delete\"'" "0"
dns_case nosite '{}' $ADDR
st_run test-dns --site "$D/nowhere" "${ST_YES[@]}" --json
st_is "not a site directory" 1 refused
dns_case bad-domain '{}' $ADDR
sed 's/^\( *internalDomain:\).*/\1 a.example;reboot/' "$ST_SITE/site/values/global.yaml" > "$D/site/site/values/global.yaml"
st_run test-dns --site "$D/site" "${ST_YES[@]}" --json
st_is "a domain that is not a plain name never reaches the pod's shell" 1 refused
assert_artifact "no pod is run for it" "st_calls '\"run\"'" "0"

path_begin "D4" "no step command writes without a confirmed, named cluster"
refused_without_write() {  # what, args...
  local what="$1"; shift
  dns_case "c-$RANDOM" '{}' $ADDR
  st_run test-dns --site "$D/site" --json "$@"
  st_is "$what" 1 refused
  assert_artifact "$what: nothing is run or removed" "st_calls '\"run\"|\"delete\"'" "0"
}
refused_without_write "no --context" --no-prompt
assert_artifact "and the cluster is not contacted at all" "wc -l < '$D/calls' | tr -d ' '" "0"
refused_without_write "an empty --context" --context "" --no-prompt
refused_without_write "not confirmed, --no-prompt" --context lab-test --no-prompt
refused_without_write "wrong --yes-context" --context lab-test --yes-context other --yes-server "$ST_SERVER"
refused_without_write "wrong --yes-server" --context lab-test --yes-context lab-test --yes-server https://192.0.2.99:6443
refused_without_write "--yes-context alone" --context lab-test --yes-context lab-test --no-prompt

typed_case() {  # name context-answer server-answer
  dns_case "$1" '{}' $ADDR
  printf '%s\n%s\n' "$2" "$3" > "$D/answers"
  set +e
  ( cd "$D" && env PATH="$D/bin:$HERE/lib/step-shims:$PATH" FAKE="$D" NO_COLOR=1 \
      "$REAL_PY" "$DRIVE" --answers "$D/answers" --timeout 60 -- bash "$INSTALLER" test-dns --site "$D/site" --context lab-test ) > "$D/stdout" 2>&1
  ST_STATUS=$?
  set -e
}
typed_case typed-right lab-test "$ST_SERVER"
assert_artifact "typed context and server: exit 0" "echo $ST_STATUS" "0"
typed_case typed-wrong lab-test https://192.0.2.99:6443
assert_artifact "a mistyped server: exit 1" "echo $ST_STATUS" "1"
assert_artifact "a mistyped server: nothing is run" "st_calls '\"run\"'" "0"

path_begin "D5" "test-dns stopped halfway removes its pod and still reports"
dns_case stopped '{"pod_sleeps": 3}' $ADDR
( cd "$D" && env PATH="$D/bin:$HERE/lib/step-shims:$PATH" FAKE="$D" NO_COLOR=1 \
    "$REAL_PY" -c 'import os,signal,subprocess,sys,time
p=subprocess.Popen(sys.argv[1:],start_new_session=True)
for _ in range(200):
    if os.path.exists("pod-running"): break
    time.sleep(0.05)
os.killpg(p.pid,signal.SIGTERM)
sys.exit(p.wait())' bash "$INSTALLER" test-dns --site "$D/site" "${ST_YES[@]}" --json ) >"$D/stdout" 2>"$D/stderr" && ST_STATUS=0 || ST_STATUS=$?
st_is "stopped" 143 failed
assert_artifact "its pod is removed" "st_calls '\"delete\", \"pod\"'" "1"

path_begin "D6" "test-dns uses the same image as the install page's check"
assert_artifact "image pin equals the page's" \
  "grep -o -- '--image=docker.io/library/busybox:[^ ]*' '$REPO_ROOT/docs/deployment/install.md' | head -n 1 | sed 's/--image=//'" \
  "$(sed -n 's/^IMAGE="\(.*\)"$/\1/p' "$REPO_ROOT/install/step-test-dns.sh")"
