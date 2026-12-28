#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# on: README.md's steps, applied to the cluster instead of pushed to a site repository.
# off: the switch off, and everything "on" made.
set -euo pipefail
# shellcheck source=common.sh disable=SC1091
. "$(dirname "$0")/common.sh"
ns="$APPTEST_NAMESPACE"

# Runs Python inside Authentik.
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
  # Step 2's two lists: the store's keys in the namespace, and the way to the store.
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
  # Step 1: the switch. The three addresses are the ones the platform layer of this cluster uses.
  k -n argocd get applications.argoproj.io tockmox-platform -o json > "$APPTEST_TMP/platform.json"
  python3 - "$APPTEST_TMP/platform.json" "$APP_DIR/site/grocy.yaml" "$APPTEST_RUN" <<'PY' | k apply -f - >&2
import json, os, sys
sources = json.load(open(sys.argv[1]))["spec"]["sources"]
product = next(s for s in sources if s.get("path", "").startswith("charts/"))
if os.environ.get("APPTEST_PRODUCT_REPO"):
    # The app under test is not in the release this cluster runs.
    product = {"repoURL": os.environ["APPTEST_PRODUCT_REPO"], "targetRevision": os.environ["APPTEST_PRODUCT_REVISION"]}
site = next(s for s in sources if s.get("ref") == "site")
text = open(sys.argv[2]).read()
for old, new in (("FILL_IN_TOCKMOX_REPO", product["repoURL"]), ("FILL_IN_TOCKMOX_VERSION", product["targetRevision"]),
                 ("FILL_IN_SITE_REPO", site["repoURL"]),
                 # Its own folder, so that the newest backup in it is this run's.
                 ("enabled: false", "enabled: true\n            backup: { folder: apptest-%s }" % sys.argv[3])):
    if text.count(old) != 1:
        sys.exit("site/grocy.yaml should hold %r once" % old)
    text = text.replace(old, new)
print(text)
PY
  # Step 3: sign-in. The site route mounts the ConfigMap in the worker. Here the same blueprint is applied once.
  until_ok 300 "the sign-in blueprint" k -n "$IDENTITY" get configmap grocy-sso-blueprint -o name >&2
  k -n "$IDENTITY" get configmap grocy-sso-blueprint -o json \
    | python3 -c 'import json, sys; sys.stdout.write(json.load(sys.stdin)["data"]["grocy.yaml"])' \
    | authentik '
import sys
from authentik.blueprints.v1.importer import Importer
importer = Importer.from_string(sys.stdin.read())
print("app-test blueprint:", "applied" if importer.validate()[0] and importer.apply() else "refused")' \
    | grep -x 'app-test blueprint: applied' >&2 || die "the identity provider refused the sign-in blueprint"
  # Step 4: the embedded outpost, as in the admin page. An address that is already set is left as it is.
  printf '%s\n' "$APPTEST_SCHEME://auth.$APPTEST_DOMAIN/" | authentik '
import sys
from authentik.outposts.models import Outpost
from authentik.providers.proxy.models import ProxyProvider
address = sys.stdin.readline().strip()
outpost = Outpost.objects.get(managed="goauthentik.io/outposts/embedded")
config = outpost.config
if not config.authentik_host:
    config.authentik_host = address
    outpost.config = config
    outpost.save()
outpost.providers.add(ProxyProvider.objects.get(name="tockmox-grocy"))
outpost.save()
print("app-test outpost: serves it")' \
    | grep -x 'app-test outpost: serves it' >&2 || die "the outpost did not take the provider"
}

off() {
  k -n argocd delete applications.argoproj.io grocy --ignore-not-found >&2
  authentik '
from authentik.core.models import Application
from authentik.providers.proxy.models import ProxyProvider
Application.objects.filter(slug="tockmox-grocy").delete()
ProxyProvider.objects.filter(name="tockmox-grocy").delete()
print("app-test sign-in: gone")' </dev/null | grep -x 'app-test sign-in: gone' >&2 || die "the sign-in entry is still there"
  k -n "$IDENTITY" delete ingress grocy-sign-in --ignore-not-found >&2
  k -n "$IDENTITY" delete secret grocy-sign-in-tls --ignore-not-found >&2
  k -n "$IDENTITY" delete configmap grocy-sso-blueprint --ignore-not-found >&2
  k delete namespace "$ns" --ignore-not-found --timeout=280s >&2
  k -n "$PLATFORM" delete networkpolicy "app-test-store-$ns" --ignore-not-found >&2
}

case "${1:-}" in on) on ;; off) off ;; *) bad_call "install.sh on|off" ;; esac
