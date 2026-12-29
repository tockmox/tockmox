#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
#   tockmox-install.sh add-model --site DIR --context NAME --name N --model ID --api-base URL
#
# The install page's "Name your first model" as one command, for a model server
# on your network that needs no key: it asks the server for its model list, then
# writes the model into site/values/ai.yaml and the one address it may be reached
# at into site/values/policy.yaml, each between two marker lines.
# shellcheck disable=SC2034 # STEP_NOW and friends are read by step-lib.sh
set -euo pipefail

SELF="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=step-lib.sh disable=SC1091
. "$SELF/step-lib.sh"

SITE="./tockmox-site"; ARGO_NS="argocd"; NAME=""; MODEL=""; BASE=""; REPLACE=false; WORKDIR=""
NEW_AI=""; NEW_POL=""
step_cleanup() { rm -rf ${WORKDIR:+"$WORKDIR"}; rm -f ${NEW_AI:+"$NEW_AI"} ${NEW_POL:+"$NEW_POL"}; }

usage() {
  cat <<USAGE
Tockmox installer: add a model from a server on your network

  tockmox-install.sh add-model --site DIR --context NAME --name N --model ID --api-base URL

  --site DIR             the generated site repository (default ./tockmox-site)
  --name N               the name chat shows
  --model ID             the model's name on your server
  --api-base URL         http://<IP address>:<port>/v1
  --replace              change a model this command added earlier
  --argocd-namespace NS  default $ARGO_NS
$(common_usage)

  A server that needs a key, or a hosted provider, is added by hand: the key
  must not go into Git. See the install page, "Name your first model".
USAGE
}

step_begin add-model
while [[ $# -gt 0 ]]; do
  common_flag "$@"; [[ $SHIFT -gt 0 ]] && { shift "$SHIFT"; continue; }
  case "$1" in
    --site) SITE="${2:?--site needs a directory}"; shift 2 ;;
    --name) NAME="${2:?--name needs a value}"; shift 2 ;;
    --model) MODEL="${2:?--model needs a value}"; shift 2 ;;
    --api-base) BASE="${2:?--api-base needs a URL}"; shift 2 ;;
    --replace) REPLACE=true; shift ;;
    --argocd-namespace) ARGO_NS="${2:?--argocd-namespace needs a name}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) usage; refuse "unknown argument" ;;
  esac
done

AI="$SITE/site/values/ai.yaml"; POLICY="$SITE/site/values/policy.yaml"
[[ -f "$SITE/site/values/global.yaml" ]] || refuse "$SITE is not a site repository: site/values/global.yaml is missing" "name it with --site"
for f in "$AI" "$POLICY"; do
  [[ -f "$f" ]] || refuse "$f is missing" "this site was not generated with that layer"
  [[ ! -L "$f" ]] || refuse "$f is a link; it is not replaced" "make it an ordinary file, or edit it by hand"
done
# These go into YAML, so only plain names pass.
plain='^[A-Za-z0-9][A-Za-z0-9._:/-]*$'
[[ "$NAME" =~ $plain ]] || refuse "--name is missing or has characters that are not letters, digits or . _ : / -"
[[ "$MODEL" =~ $plain ]] || refuse "--model is missing or has characters that are not letters, digits or . _ : / -"
BASE="${BASE%/}"
# The network rule lets one address through, so it has to be an address. The
# pattern has no @ or ?, so a key or password in the URL never passes; and it is
# not repeated in the message.
url='^https?://([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})(:[0-9]{1,5})?(/[A-Za-z0-9._/-]*)?$'
bad_url() { refuse "--api-base must be http://<IP address>:<port>/v1, with the server's address on your network (not a host name, not this computer's own loopback address, no password)"; }
[[ "$BASE" =~ $url ]] || bad_url
for i in 1 2 3 4; do (( 10#${BASH_REMATCH[$i]} <= 255 )) || bad_url; done
(( 10#${BASH_REMATCH[1]} != 127 && 10#${BASH_REMATCH[1]} != 0 )) || bad_url
(( ! (10#${BASH_REMATCH[1]} == 169 && 10#${BASH_REMATCH[2]} == 254) )) || bad_url
command -v python3 >/dev/null 2>&1 || refuse "python3 is not installed"
name_cluster

# ---------------------------------------------------------------- check
STEP_NOW="check"
WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/tockmox-step.XXXXXX")"
site_is_read "$SITE" "$ARGO_NS" "$WORKDIR/err"

# ---------------------------------------------------------------- probe
STEP_NOW="probe"
ANSWER="$(python3 -I - "$BASE" "$MODEL" "${TOCKMOX_STEP_PROBE_BASE:-}" <<'PY'
import json, sys, urllib.error, urllib.parse, urllib.request

base, model, stand_in = sys.argv[1:]
if stand_in:  # tests/installer
    base = stand_in + urllib.parse.urlsplit(base).path
# No proxy: the server is on this network.
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with opener.open(base + "/models", timeout=15) as r:
        ids = [m["id"] for m in json.load(r)["data"]]
except urllib.error.HTTPError as e:
    print("key" if e.code in (401, 403) else "http %d" % e.code)
except (OSError, ValueError, KeyError, TypeError) as e:
    print("down")
else:
    print("ok" if model in ids else "missing " + ", ".join(str(i) for i in ids[:10]))
PY
)" || fail "could not ask the server for its models"
case "$ANSWER" in
  ok) step ok probe "the server lists $MODEL" ;;
  key) refuse "this server needs a key, and a key must not go into Git" "add this model by hand: the install page, \"Name your first model\"" ;;
  missing\ *) refuse "the server does not list $MODEL" "it lists: ${ANSWER#missing }" ;;
  down) fail "no model list from $BASE/models" "check the server is running and reachable, then run this again" ;;
  *) fail "the server answered $ANSWER at $BASE/models" "check the address ends the way your server expects, usually /v1" ;;
esac

# ---------------------------------------------------------------- write
STEP_NOW="write"
NEW_AI="$(mktemp "$SITE/site/values/.ai.yaml.tmp.XXXXXX")"
NEW_POL="$(mktemp "$SITE/site/values/.policy.yaml.tmp.XXXXXX")"
cp -p "$AI" "$NEW_AI"; cp -p "$POLICY" "$NEW_POL"
PLAN="$(python3 -I - "$AI" "$NEW_AI" "$POLICY" "$NEW_POL" "$NAME" "$MODEL" "$BASE" "$REPLACE" <<'PY'
import re, sys, urllib.parse

ai_path, ai_out, pol_path, pol_out, name, model, base, replace = sys.argv[1:]
BEGIN, END = "# tockmox:begin add-model", "# tockmox:end add-model"
HEAD = BEGIN + " (written by tockmox-install.sh; add more models with it)"

def done(word):
    print(word)
    sys.exit(0)

def split(path, top):
    """(text, lines before our block, our block's lines, lines after)."""
    text = open(path, encoding="utf-8").read()
    lines = text.split("\n")
    b = [i for i, l in enumerate(lines) if l.startswith(BEGIN)]
    e = [i for i, l in enumerate(lines) if l.startswith(END)]
    if len(b) != len(e) or len(b) > 1 or (b and e[0] < b[0]):
        done("markers " + path)
    before, ours, after = (lines[:b[0]], lines[b[0] + 1:e[0]], lines[e[0] + 1:]) if b else (lines, [], None)
    outside = before + (after or [])
    if any(re.match(r"""^["']?%s["']?\s*:""" % top, l) or l.startswith("...") for l in outside):
        done("hand " + path)
    return text, before, ours, after

def join(text, before, block, after):
    block = [HEAD] + block + [END]
    if after is None:
        return text + ("" if not text or text.endswith("\n") else "\n") + "\n".join(block) + "\n"
    return "\n".join(before + block + after)

def ai_block(models):
    out = ["litellm:", "  proxy_config:", "    model_list:"]
    for n, m, u in models:
        out += ['      - model_name: "%s"' % n, "        litellm_params:", '          model: "openai/%s"' % m,
                '          api_base: "%s"' % u, "          api_key: no-auth"]
    return out

def pol_block(models):
    out, seen = ["aiEgress:", "  litellm:", "    extraEgress:"], []
    for _, _, u in models:
        p = urllib.parse.urlsplit(u)
        way = (p.hostname, p.port or (443 if p.scheme == "https" else 80))
        if way not in seen:
            seen.append(way)
            out += ["      - to: [{ipBlock: {cidr: %s/32}}]" % way[0], "        ports: [{protocol: TCP, port: %d}]" % way[1]]
    return out

ai = split(ai_path, "litellm")
pol = split(pol_path, "aiEgress")
body = "\n".join(ai[2])
models = re.findall(r'model_name: "([^"]*)"\n        litellm_params:\n          model: "openai/([^"]*)"\n'
                    r'          api_base: "([^"]*)"', body)
if ai[2] and ai[2] != ai_block(models):
    done("edited " + ai_path)
way_line = r"^(aiEgress:|  litellm:|    extraEgress:|      - to: \[\{ipBlock: \{cidr: [0-9.]+/32\}\}\]|        ports: \[\{protocol: TCP, port: [0-9]+\}\])$"
if not all(re.match(way_line, l) for l in pol[2]):
    done("edited " + pol_path)

wanted = (name, model, base)
old = [m for m in models if m[0] == name]
if old and old[0] != wanted and replace != "true":
    done("conflict")
models = [wanted if m[0] == name else m for m in models] if old else models + [wanted]
new_ai = join(ai[0], ai[1], ai_block(models), ai[3])
new_pol = join(pol[0], pol[1], pol_block(models), pol[3])
if new_ai == ai[0] and new_pol == pol[0]:
    done("same")
for path, text in ((ai_out, new_ai), (pol_out, new_pol)):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
done("write")
PY
)" || fail "could not work out the new files"

case "$PLAN" in
  same) finish skipped "$NAME is already in the site; nothing to write" ;;
  write) ;;
  conflict) refuse "a model called $NAME is already there with other values" "add --replace to change it, or use another --name" ;;
  hand\ *) refuse "${PLAN#hand } already has these settings written by hand; they are not merged or doubled" \
    "add the model by hand: the install page, \"Name your first model\"" ;;
  edited\ *) refuse "the block this command writes in ${PLAN#edited } was changed by hand; it is not overwritten" \
    "put your change back, or edit that block yourself from now on" ;;
  markers\ *) refuse "the marker lines in ${PLAN#markers } are not a matching pair" "restore or remove both '# tockmox:' lines and what is between them" ;;
  *) fail "unexpected result while reading the site's values" ;;
esac

if $DRY_RUN; then finish ok "dry run: the site was not changed"; fi
confirm_cluster
STEP_NOW="write"
# The address first: a way through with no model does nothing, a model with no
# way through times out.
mv -f "$NEW_POL" "$POLICY"; mv -f "$NEW_AI" "$AI"
step ok write "wrote $NAME into $AI and its address into $POLICY"
finish ok "model added" "$(site_next "$SITE")"
