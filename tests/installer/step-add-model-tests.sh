#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Sourced by run.sh. The add-model step: what it writes into the site's ai and policy values, run
# twice, and what it refuses. The model server is a small one on 127.0.0.1; the command is told to
# ask there through TOCKMOX_STEP_PROBE_BASE, because it refuses 127.0.0.1 as a server address.

# shellcheck source=lib/step-env.sh disable=SC1091
. "$HERE/lib/step-env.sh"

cat > "$ST/models.py" <<'PY'
import http.server, json, sys
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        code, body = 200, {"data": [{"id": "qwen"}, {"id": "org/llama-3.1:8b"}]}
        if self.path.startswith("/needkey/"): code, body = 401, {}
        elif self.path != "/v1/models": code, body = 404, {}
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
open(sys.argv[1], "w").write(str(s.server_address[1]))
s.serve_forever()
PY
rm -f "$ST/port"
python3 -I "$ST/models.py" "$ST/port" >/dev/null 2>&1 &
AM_PID=$!
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [[ -s "$ST/port" ]] && break; sleep 0.25; done
AM_BASE="http://127.0.0.1:$(cat "$ST/port")"
AM_URL="http://192.0.2.10:8080/v1"

am_run() {  # name model url [more]
  local n="$1" m="$2" u="$3"; shift 3
  TOCKMOX_STEP_PROBE_BASE="$AM_BASE" st_run add-model --site "$D/site" --name "$n" --model "$m" --api-base "$u" "${ST_YES[@]}" --json "$@"
}
AI() { printf '%s' "$D/site/site/values/ai.yaml"; }
POL() { printf '%s' "$D/site/site/values/policy.yaml"; }
am_sum() { cat "$(AI)" "$(POL)" | cksum; }
am_tops() { grep -cE "^$2:" "$D/site/site/values/$1.yaml" || true; }
am_msg() { python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).read().splitlines()[-1])["message"])' "$D/stdout"; }
am_refuses() {  # what, words, name model url [more]
  local what="$1" words="$2" before; shift 2
  before="$(am_sum)"
  am_run "$@"
  st_is "$what" 1 refused
  assert_artifact "$what: for that reason" "am_msg | grep -c -- '$words'" "1"
  assert_artifact "$what: the files are unchanged" "am_sum" "$before"
}

path_begin "M1" "add-model: the first model"
st_case first; cp "$(AI)" "$D/ai.orig"
am_run local-chat qwen "$AM_URL"
st_is "first model" 0 ok
assert_artifact "the model block is the install page's" "sed -n '/^# tockmox:begin add-model/,/^# tockmox:end add-model/p' '$(AI)' | sed '1d;\$d'" \
'litellm:
  proxy_config:
    model_list:
      - model_name: "local-chat"
        litellm_params:
          model: "openai/qwen"
          api_base: "http://192.0.2.10:8080/v1"
          api_key: no-auth'
assert_artifact "one address is let through" "sed -n '/^# tockmox:begin add-model/,/^# tockmox:end add-model/p' '$(POL)' | sed '1d;\$d'" \
'aiEgress:
  litellm:
    extraEgress:
      - to: [{ipBlock: {cidr: 192.0.2.10/32}}]
        ports: [{protocol: TCP, port: 8080}]'
assert_artifact "what was in the file stays" "head -n \$(wc -l < '$D/ai.orig') '$(AI)' | cksum" "$(cksum < "$D/ai.orig")"
assert_artifact "says to commit and push" "st_next | grep -c 'commit and push'" "1"

path_begin "M2" "add-model: again, another, changed"
AM_SUM="$(am_sum)"
am_run local-chat qwen "$AM_URL/"
st_is "the same again" 0 skipped
assert_artifact "the same again: nothing changes" "am_sum" "$AM_SUM"
am_run second org/llama-3.1:8b "$AM_URL"
st_is "a second model, same server" 0 ok
assert_artifact "one litellm key, two models" "am_tops ai litellm; grep -c 'model_name:' '$(AI)'" $'1\n2'
assert_artifact "one way through for one server" "grep -c 'cidr: 192.0.2.10/32' '$(POL)'" "1"
am_run third qwen http://192.0.2.11/v1
assert_artifact "another server, its own way through on port 80" "grep -c 'ipBlock' '$(POL)'; grep -c 'port: 80}' '$(POL)'" $'2\n1'
am_refuses "a changed model without --replace" "already" local-chat org/llama-3.1:8b "$AM_URL"
am_run local-chat org/llama-3.1:8b "$AM_URL" --replace
st_is "--replace" 0 ok
assert_artifact "replaced, not added" "grep -c 'model_name:' '$(AI)'" "3"
sed -i.bak '/^# tockmox:begin/,/^# tockmox:end/d' "$(POL)"; rm "$(POL).bak"
am_run third qwen http://192.0.2.11/v1
st_is "the policy block lost" 0 ok
assert_artifact "a rerun puts every address back" "grep -c 'ipBlock' '$(POL)'" "2"

path_begin "M3" "add-model: refused, and nothing written"
st_case hand-ai; printf 'litellm:\n  environmentSecrets: [x]\n' >> "$(AI)"
am_refuses "litellm written by hand" "by hand" a qwen "$AM_URL"
st_case hand-pol; printf 'aiEgress:\n  openWebui: {}\n' >> "$(POL)"
am_refuses "aiEgress written by hand" "by hand" a qwen "$AM_URL"
st_case edited; am_run a qwen "$AM_URL"; sed -i.bak 's/api_key: no-auth/api_key: os.environ\/K/' "$(AI)"; rm "$(AI).bak"
am_refuses "the block was edited" "changed by hand" b qwen "$AM_URL"
st_case markers; printf '# tockmox:begin add-model\n' >> "$(AI)"
am_refuses "a marker without its pair" "marker" a qwen "$AM_URL"
st_case names
am_refuses "a host name" "IP address" a qwen http://models.example:8080/v1
am_refuses "localhost" "IP address" a qwen http://localhost:8080/v1
am_refuses "a loopback address" "IP address" a qwen http://127.0.0.1:8080/v1
am_refuses "a link-local address" "IP address" a qwen http://169.254.169.254/v1
am_refuses "an impossible address" "IP address" a qwen http://300.0.0.1/v1
am_refuses "a name that would break the file" "--name" 'a"b' qwen "$AM_URL"
am_refuses "a model the server does not list" "does not list" a other "$AM_URL"
am_refuses "a server that wants a key" "needs a key" a qwen http://192.0.2.10:8080/needkey/v1
am_refuses "a password in the address" "IP address" a qwen "http://user:MARKERPASS@192.0.2.10/v1"
assert_artifact "the password is nowhere" "cat '$D/stdout' '$D/stderr' | grep -c MARKERPASS || true" "0"
st_case dead; TOCKMOX_STEP_PROBE_BASE="http://127.0.0.1:1" st_run add-model --site "$D/site" --name a --model qwen --api-base "$AM_URL" "${ST_YES[@]}" --json
st_is "a server that does not answer" 1 failed
st_case running '{"root": true}'; sed -i.bak 's/siteForge: external/siteForge: built-in/' "$D/site/site/values/global.yaml"
am_refuses "a running built-in site" "built-in Git server" a qwen "$AM_URL"

path_begin "M4" "add-model: nothing before the confirmation"
st_case unconfirmed; AM_SUM="$(am_sum)"
TOCKMOX_STEP_PROBE_BASE="$AM_BASE" st_run add-model --site "$D/site" --name a --model qwen --api-base "$AM_URL" --context lab-test --no-prompt --json
st_is "not confirmed" 1 refused
assert_artifact "not confirmed: unchanged" "am_sum" "$AM_SUM"
am_run a qwen "$AM_URL" --dry-run
st_is "--dry-run" 0 ok
assert_artifact "--dry-run: unchanged" "am_sum" "$AM_SUM"
assert_artifact "no temporary file is left" "find '$D/site' -name '*.tmp.*' | grep -c . || true" "0"

kill "$AM_PID" 2>/dev/null || true
wait "$AM_PID" 2>/dev/null || true
