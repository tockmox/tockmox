#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# shellcheck disable=SC2015  # `ok ... || bad ...`: ok and bad are printf wrappers that return 0, so C runs only when A or B failed
#
# OPEN WEBUI ADMINISTRATORS AND OTHER PEOPLE'S CHATS, AT RENDER.
#
# Upstream lets every administrator open, search and export everybody's chats
# (ENABLE_ADMIN_CHAT_ACCESS and ENABLE_ADMIN_EXPORT, both true when unset).
# Tockmox turns both off, through openWebUI.adminChatAccess.enabled. Both are read
# from the environment only (Open WebUI v0.14.3, env.py and config.py), so what
# reaches the container is what applies, on an old install as on a new one.
#
#   1  default: the console gets both as "false"
#   2  enabled: it gets both as "true"
#   3  API keys on: that switch still reaches it, and both stay "false"
#   4  a site's own env entry wins over the ConfigMap, as Kubernetes resolves it
#   5  red leg: a site that restates extraEnvFrom without the ConfigMap gets
#      neither, so the check above can fail (docs/administration/identity.md says
#      to keep the entry)
#
#   tests/open-webui-admin-chats/render.sh       (needs helm and python3 with PyYAML)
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
# source in order, then env over it. Prints "chats export apikeys", "unset" for a missing one.
effective() {
  helm template t charts/tockmox-ai -f ci/values.yaml "$@" > "$tmp/ai.yaml" 2> "$tmp/err" \
    || { head -c 300 "$tmp/err"; return; }
  python3 - "$tmp/ai.yaml" <<'PY'
import sys, yaml
docs = [d for d in yaml.safe_load_all(open(sys.argv[1])) if isinstance(d, dict)]
cms = {d["metadata"]["name"]: d.get("data") or {} for d in docs if d.get("kind") == "ConfigMap"}
seen = []
for d in docs:
    if d.get("kind") not in ("Deployment", "StatefulSet"):
        continue
    for c in d["spec"]["template"]["spec"].get("containers", []):
        if "WEBUI_AUTH" not in [e.get("name") for e in c.get("env", [])]:
            continue
        got = {}
        for f in c.get("envFrom", []):
            got.update(cms.get((f.get("configMapRef") or {}).get("name"), {}))
        got.update({e["name"]: e.get("value") for e in c.get("env", [])})
        seen.append(" ".join(str(got.get(k, "unset")) for k in
                             ("ENABLE_ADMIN_CHAT_ACCESS", "ENABLE_ADMIN_EXPORT", "ENABLE_API_KEYS")))
print(seen[0] if len(seen) == 1 else "want one Open WebUI container, got %d" % len(seen))
PY
}
want() { # LABEL EXPECTED ARGS...
  local label="$1" expected="$2" got; shift 2
  got="$(effective "$@")"
  [ "$got" = "$expected" ] && ok "$label" || bad "$label: got '$got', want '$expected'"
}

want "1 default: administrators cannot open or export other people's chats" "false false unset"
want "2 enabled: they can do both" "true true unset" --set openWebUI.adminChatAccess.enabled=true
want "3 API keys on: the keys work and other people's chats stay closed" "false false true" --set openWebUI.apiKeys.enabled=true
cat > "$tmp/own.yaml" <<'Y'
open-webui:
  extraEnvVars:
    - {name: WEBUI_AUTH, value: "True"}
    - {name: ENABLE_ADMIN_CHAT_ACCESS, value: "True"}
    - {name: SSL_CERT_FILE, value: /etc/tockmox/trust/ca-bundle.crt}
    - {name: REQUESTS_CA_BUNDLE, value: /etc/tockmox/trust/ca-bundle.crt}
Y
want "4 a site's own env entry wins" "True false unset" -f "$tmp/own.yaml"
cat > "$tmp/from.yaml" <<'Y'
open-webui:
  extraEnvFrom:
    - secretRef: {name: tockmox-ai-sso-env, optional: true}
Y
want "5 red leg: extraEnvFrom restated without the ConfigMap carries neither" "unset unset unset" -f "$tmp/from.yaml"

[ "$fail" = 0 ] && { echo "open webui admin chats render: PASSED"; exit 0; }
echo "open webui admin chats render: FAILED"; exit 1
