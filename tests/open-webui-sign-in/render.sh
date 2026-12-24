#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# shellcheck disable=SC2015  # `ok ... || bad ...`: ok and bad are printf wrappers that return 0, so C runs only when A or B failed
#
# HOW ACCOUNTS ARE MADE IN THE CHAT CONSOLE WHEN SINGLE SIGN-ON IS ON, AT RENDER.
#
# With SSO on, Authentik makes the accounts. Open WebUI closes its own sign-up form when
# it creates its first administrator, but the console runs with
# ENABLE_PERSISTENT_CONFIG=False, so it forgets that at the next restart. The chart
# therefore says it on every start: ENABLE_SIGNUP=false, in the same Secret as the rest of
# the SSO settings, unless the site sets openWebUI.localSignUp.enabled.
#
#   1  default, SSO on: sign-up is off, and merging by email is on, as before
#   2  openWebUI.localSignUp.enabled=true: sign-up is on
#   3  SSO off: the chart says nothing about either, so a site with local logins only
#      keeps Open WebUI's own behaviour
#   4  an existing site's own env entries win over both
#   5  sso.mergeAccountsByEmail follows the site, and does not touch sign-up
#   6  red leg: a site that restates extraEnvFrom without the SSO Secret gets neither, so
#      1 can fail
#   7  persistent config is still off. If it is ever turned on, read the note above again
#
#   tests/open-webui-sign-in/render.sh       (needs helm and python3 with PyYAML)
set -uo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root" || exit 1
command -v helm >/dev/null 2>&1 || { echo "SKIPPED: helm is not on PATH"; exit 2; }
python3 -c 'import yaml' 2>/dev/null || { echo "SKIPPED: python3 has no PyYAML"; exit 2; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
ok()  { printf '  ok   %s\n' "$1"; }
bad() { printf '  FAIL %s\n' "$1"; fail=1; }

# effective ARGS: what the console container would get, resolved the way the kubelet does it: every envFrom
# source in order, then env over it. Prints "signup merge persistent", "unset" for a missing one.
effective() {
  helm template t charts/tockmox-ai -f ci/values.yaml "$@" > "$tmp/ai.yaml" 2> "$tmp/err" \
    || { head -c 300 "$tmp/err"; return; }
  python3 - "$tmp/ai.yaml" <<'PY'
import sys, yaml
docs = [d for d in yaml.safe_load_all(open(sys.argv[1])) if isinstance(d, dict)]
src = {(d["kind"], d["metadata"]["name"]): d.get("data") or d.get("stringData") or {}
       for d in docs if d.get("kind") in ("ConfigMap", "Secret")}
seen = []
for d in docs:
    if d.get("kind") not in ("Deployment", "StatefulSet"):
        continue
    for c in d["spec"]["template"]["spec"].get("containers", []):
        if "WEBUI_AUTH" not in [e.get("name") for e in c.get("env", [])]:
            continue
        got = {}
        for f in c.get("envFrom", []):
            for kind, ref in (("ConfigMap", "configMapRef"), ("Secret", "secretRef")):
                got.update(src.get((kind, (f.get(ref) or {}).get("name")), {}))
        got.update({e["name"]: e.get("value") for e in c.get("env", [])})
        seen.append(" ".join(str(got.get(k, "unset")) for k in
                             ("ENABLE_SIGNUP", "OAUTH_MERGE_ACCOUNTS_BY_EMAIL", "ENABLE_PERSISTENT_CONFIG")))
print(seen[0] if len(seen) == 1 else "want one Open WebUI container, got %d" % len(seen))
PY
}
want() { # LABEL EXPECTED ARGS...
  local label="$1" expected="$2" got; shift 2
  got="$(effective "$@")"
  [ "$got" = "$expected" ] && ok "$label" || bad "$label: got '$got', want '$expected'"
}

want "1 and 7 default, SSO on: local sign-up is off, merging is unchanged, persistent config is off" "false true False"
want "2 the site's switch turns local sign-up on" "true true False" --set openWebUI.localSignUp.enabled=true
want "3 SSO off: the chart leaves both to Open WebUI" "unset unset False" --set sso.enabled=false
cat > "$tmp/own.yaml" <<'Y'
open-webui:
  extraEnvVars:
    - {name: WEBUI_AUTH, value: "True"}
    - {name: ENABLE_PERSISTENT_CONFIG, value: "False"}
    - {name: ENABLE_SIGNUP, value: "true"}
    - {name: OAUTH_MERGE_ACCOUNTS_BY_EMAIL, value: "false"}
    - {name: SSL_CERT_FILE, value: /etc/tockmox/trust/ca-bundle.crt}
    - {name: REQUESTS_CA_BUNDLE, value: /etc/tockmox/trust/ca-bundle.crt}
Y
want "4 an existing site's own env entries win" "true false False" -f "$tmp/own.yaml"
want "5 merging follows the site's value and sign-up stays off" "false false False" --set sso.mergeAccountsByEmail=false
cat > "$tmp/from.yaml" <<'Y'
open-webui:
  extraEnvFrom:
    - configMapRef: {name: tockmox-ai-openwebui-env, optional: true}
Y
want "6 red leg: extraEnvFrom restated without the SSO Secret carries neither" "unset unset False" -f "$tmp/from.yaml"

[ "$fail" = 0 ] && { echo "open webui sign-in render: PASSED"; exit 0; }
echo "open webui sign-in render: FAILED"; exit 1
