#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# shellcheck disable=SC2015  # `ok ... || bad ...`: ok and bad are printf wrappers that return 0, so C runs only when A or B failed
#
# OPEN WEBUI API KEYS, AT RENDER.
#
# The console runs with ENABLE_PERSISTENT_CONFIG=False, so the API-keys switch
# turned on in Admin Settings is gone at the next pod restart or upgrade, and
# every key then answers 403 "Use of API key is not enabled". The chart value
# openWebUI.apiKeys.enabled renders ENABLE_API_KEYS so it survives.
#
#   1  default: no ENABLE_API_KEYS reaches the console from this chart's
#      openWebUI value (today's behaviour: upstream's default, off)
#   2  enabled: a ConfigMap carries ENABLE_API_KEYS=true, and the console reads
#      it through envFrom
#   3  explicit false renders what the default does
#
#   Enabled also proves persistent config is still off, and that nothing in the
#   container's own env list sets the key (env would beat envFrom).
#
#   tests/open-webui-api-keys/render.sh       (needs helm and python3 with PyYAML)
set -uo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$root" || exit 1
command -v helm >/dev/null 2>&1 || { echo "open-webui-api-keys render: REFUSING ... helm is not on PATH" >&2; echo "SKIPPED: helm is not on PATH" >&2; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "open-webui-api-keys render: REFUSING ... python3 is not on PATH" >&2; echo "SKIPPED: python3 is not on PATH" >&2; exit 2; }
python3 -c 'import yaml' 2>/dev/null || { echo "open-webui-api-keys render: REFUSING ... PyYAML is missing" >&2; echo "SKIPPED: PyYAML is missing" >&2; exit 2; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
fail=0
ok()  { printf '  ok   %s\n' "$1"; }
bad() { printf '  FAIL %s\n' "$1"; fail=1; }
ai()  { helm template t charts/tockmox-ai -f ci/values.yaml "$@" > "$tmp/ai.yaml" 2> "$tmp/err"; }
why() { grep -oE 'execution error.*|Error:.*' "$tmp/err" | head -c 240; }

cat > "$tmp/check.py" <<'PY'
import sys, yaml

mode, path = sys.argv[1], sys.argv[2]
docs = [d for d in yaml.safe_load_all(open(path)) if isinstance(d, dict)]
NAME = "tockmox-ai-openwebui-env"
cms = [d for d in docs if d.get("kind") == "ConfigMap" and d["metadata"]["name"] == NAME]

containers = []
for d in docs:
    if d.get("kind") not in ("Deployment", "StatefulSet"):
        continue
    for c in d["spec"]["template"]["spec"].get("containers", []):
        if "WEBUI_AUTH" in [e.get("name") for e in c.get("env", [])]:
            containers.append(c)
errs = []
if not containers:
    sys.exit("no Open WebUI container rendered, so this proves nothing")

for c in containers:
    env = {e.get("name"): e.get("value") for e in c.get("env", [])}
    refs = [f.get("configMapRef", {}).get("name") for f in c.get("envFrom", [])]
    if mode == "off":
        if env.get("ENABLE_API_KEYS") not in (None, "False", "false"):
            errs.append("ENABLE_API_KEYS is %r by default" % env.get("ENABLE_API_KEYS"))
        if cms:
            errs.append("the ConfigMap renders by default")
    else:
        if NAME not in refs:
            errs.append("the console does not read ConfigMap %s through envFrom" % NAME)
        if "ENABLE_API_KEYS" in env:
            errs.append("ENABLE_API_KEYS is also set in env and would override the ConfigMap")
        if env.get("ENABLE_PERSISTENT_CONFIG") != "False":
            errs.append("ENABLE_PERSISTENT_CONFIG is %r, want 'False'" % env.get("ENABLE_PERSISTENT_CONFIG"))
if mode == "on":
    if len(cms) != 1:
        errs.append("want one ConfigMap %s, got %d" % (NAME, len(cms)))
    elif cms[0].get("data", {}).get("ENABLE_API_KEYS") != "true":
        errs.append("ENABLE_API_KEYS is %r, want 'true'" % cms[0].get("data", {}).get("ENABLE_API_KEYS"))
sys.exit("; ".join(errs) if errs else 0)
PY
chk() { python3 "$tmp/check.py" "$@" 2>&1; }

ai && o="$(chk off "$tmp/ai.yaml")" && ok "1 default: nothing sets ENABLE_API_KEYS" || bad "1 default: ${o:-$(why)}"
ai --set openWebUI.apiKeys.enabled=true && o="$(chk on "$tmp/ai.yaml")" && ok "2 enabled: ConfigMap carries ENABLE_API_KEYS=true and the console reads it" || bad "2 enabled: ${o:-$(why)}"
ai --set openWebUI.apiKeys.enabled=false && o="$(chk off "$tmp/ai.yaml")" && ok "3 explicit false: same as the default" || bad "3 explicit false: ${o:-$(why)}"

[ "$fail" = 0 ] && { echo "open webui api keys render: PASSED"; exit 0; }
echo "open webui api keys render: FAILED"; exit 1
