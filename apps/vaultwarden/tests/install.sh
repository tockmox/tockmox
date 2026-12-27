#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# on: README.md's steps, applied to the cluster instead of pushed to a site repository.
# off: the switch off, and everything "on" made.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
ns="$APPTEST_NAMESPACE"

# Runs Python inside Authentik. Standard input reaches it, so a secret is never in an argument.
authentik() {
  local worker
  worker="$(k -n "$IDENTITY" get deploy -l app.kubernetes.io/name=authentik,app.kubernetes.io/component=worker \
    -o 'jsonpath={.items[0].metadata.name}')" && [ -n "$worker" ] || die "no identity provider worker in $IDENTITY"
  # Its own log is long. It is shown only when the call fails.
  k -n "$IDENTITY" exec -i "deploy/$worker" -- ak shell -c "$1" 2> "$APPTEST_TMP/authentik.log" \
    || { tail -n 20 "$APPTEST_TMP/authentik.log" >&2; return 1; }
}

on() {
  k create namespace "$ns" --dry-run=client -o yaml | k apply -f - >/dev/null
  # Step 1: the app's own Secret.
  openssl rand -hex 32 > "$APPTEST_TMP/client-secret"
  python3 - "$ns" "$APPTEST_TMP/client-secret" <<'PY' | k apply -f - >/dev/null
import json, secrets, sys
print(json.dumps({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "vaultwarden-app", "namespace": sys.argv[1]},
                  "stringData": {"backup-key": secrets.token_hex(32), "client-secret": open(sys.argv[2]).read().strip()}}))
PY
  # Step 3's two lists: the store's key in the namespace, and the way to the store.
  k -n "$PLATFORM" get secret tockmox-garage-credentials -o json | python3 -c '
import json, sys
s = json.load(sys.stdin)
print(json.dumps({"apiVersion": "v1", "kind": "Secret", "data": s["data"],
                  "metadata": {"name": s["metadata"]["name"], "namespace": sys.argv[1]}}))' "$ns" | k apply -f - >/dev/null
  k apply -f - >/dev/null <<YAML
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: app-test-store-$ns
  namespace: $PLATFORM
  labels: { tockmox.io/app-test: "$APPTEST_RUN" }
spec:
  podSelector: { matchLabels: { app.kubernetes.io/name: tockmox-garage } }
  policyTypes: [Ingress]
  ingress:
    - from: [{ namespaceSelector: { matchLabels: { kubernetes.io/metadata.name: $ns } } }]
      ports: [{ protocol: TCP, port: 3900 }]
YAML
  # Step 2: the switch. The three addresses are the ones the platform layer of this cluster uses.
  k -n argocd get applications.argoproj.io tockmox-platform -o json > "$APPTEST_TMP/platform.json"
  python3 - "$APPTEST_TMP/platform.json" "$APP_DIR/site/vaultwarden.yaml" "$APPTEST_RUN" <<'PY' | k apply -f - >&2
import json, os, sys
sources = json.load(open(sys.argv[1]))["spec"]["sources"]
product = next(s for s in sources if s.get("path", "").startswith("charts/"))
if os.environ.get("APPTEST_PRODUCT_REPO"):
    # The app under test is not in the release this cluster runs.
    product = {"repoURL": os.environ["APPTEST_PRODUCT_REPO"], "targetRevision": os.environ["APPTEST_PRODUCT_REVISION"]}
site = next(s for s in sources if s.get("ref") == "site")
text = open(sys.argv[2]).read()
for old, new in (("FILL_IN_TOCKMOX_REPO", product["repoURL"]), ("FILL_IN_TOCKMOX_VERSION", product["targetRevision"]),
                 ("FILL_IN_SITE_REPO", site["repoURL"]), ("FILL_IN_YOUR_EMAIL", os.environ["APPTEST_USER"] + "@example.com"), # Its own folder: a new database refuses one that holds an earlier run's backups.
                 ("enabled: false", "enabled: true\n            backup: { folder: apptest-%s }" % sys.argv[3])):
    if text.count(old) != 1:
        sys.exit("site/vaultwarden.yaml should hold %r once" % old)
    text = text.replace(old, new)
print(text)
PY
  # Step 4: sign-in. The site route mounts the ConfigMap in the worker. Here the same blueprint is applied once.
  until_ok 300 "the sign-in blueprint" k -n "$IDENTITY" get configmap vaultwarden-sso-blueprint -o name >&2
  k -n "$IDENTITY" get configmap vaultwarden-sso-blueprint -o json > "$APPTEST_TMP/blueprint.json"
  python3 -c '
import json, sys
print(json.dumps({"blueprint": json.load(open(sys.argv[1]))["data"]["vaultwarden.yaml"], "secret": open(sys.argv[2]).read().strip()}))' \
    "$APPTEST_TMP/blueprint.json" "$APPTEST_TMP/client-secret" | authentik '
import json, os, sys
from authentik.blueprints.v1.importer import Importer
given = json.load(sys.stdin)
os.environ["VAULTWARDEN_CLIENT_SECRET"] = given["secret"]
importer = Importer.from_string(given["blueprint"])
print("app-test blueprint:", "applied" if importer.validate()[0] and importer.apply() else "refused")' \
    | grep -x 'app-test blueprint: applied' >&2 || die "the identity provider refused the sign-in blueprint"
}

off() {
  k -n argocd delete applications.argoproj.io vaultwarden --ignore-not-found >&2
  k -n "$IDENTITY" delete configmap vaultwarden-sso-blueprint --ignore-not-found >&2
  authentik '
from authentik.core.models import Application
from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
Application.objects.filter(slug="tockmox-vaultwarden").delete()
OAuth2Provider.objects.filter(name="tockmox-vaultwarden").delete()
ScopeMapping.objects.filter(name="tockmox-vaultwarden-email").delete()
print("app-test sign-in: gone")' </dev/null | grep -x 'app-test sign-in: gone' >&2 || die "the sign-in entry is still there"
  # Last, because it can take minutes. The way to the store goes after it: a database that stops sends its last
  # log there first, and waits a long time when it cannot.
  k delete namespace "$ns" --ignore-not-found --timeout=280s >&2
  k -n "$PLATFORM" delete networkpolicy "app-test-store-$ns" --ignore-not-found >&2
}

case "${1:-}" in on) on ;; off) off ;; *) bad_call "install.sh on|off" ;; esac
