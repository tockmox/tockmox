#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Restores the newest Vaultwarden backup into a namespace of its own, beside the live app, so that you can see
# that it works. The live app is only read.
#
#   ./rehearse-restore.sh start  CONTEXT NAMESPACE
#   ./rehearse-restore.sh remove CONTEXT NAMESPACE
#
# The copy has no web address, no sign-in and no backups. It copies two Secrets from Vaultwarden's namespace to
# the new one, straight from one to the other: nothing is printed or saved.
# Needs kubectl and python3. Exit 0 done, 1 failed, 2 bad call.
set -euo pipefail

usage() { sed -n '3,14p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
[ $# -eq 3 ] || usage
verb="$1" context="$2" into="$3"
live=vaultwarden argo="${ARGOCD_NAMESPACE:-argocd}" platform="${PLATFORM_NAMESPACE:-tockmox-platform}"
stop() { echo "STOP: $*" >&2; exit 1; }
k() { kubectl --context "$context" "$@"; }

case "$into" in
  "$live" | default | kube-* | tockmox-* | "$argo") echo "STOP: $into is not a namespace for a rehearsal" >&2; exit 2 ;;
esac
mark=vaultwarden.tockmox.com/rehearsal

case "$verb" in
  start) ;;
  remove)
    found="$(k get namespace "$into" --ignore-not-found -o "jsonpath={.metadata.labels.vaultwarden\.tockmox\.com/rehearsal}")"
    [ "$found" = true ] || stop "$into was not made by this script, so it is left alone"
    k -n "$argo" delete applications.argoproj.io "$into" --ignore-not-found
    k -n "$platform" delete networkpolicy "allow-s3-from-$into" --ignore-not-found
    k delete namespace "$into" --timeout=5m
    echo "OK: the rehearsal is gone"
    exit 0 ;;
  *) usage ;;
esac

k -n "$live" get deployment vaultwarden -o name >/dev/null || stop "Vaultwarden is not running in the namespace $live"
if [ -n "$(k -n "$into" get deployment,pvc,clusters.postgresql.cnpg.io -o name 2>/dev/null)" ]; then
  stop "the namespace $into is not empty"
fi
k create namespace "$into" --dry-run=client -o yaml | k apply -f - >/dev/null
k label namespace "$into" "$mark=true" --overwrite >/dev/null

secrets="$(k -n "$live" get objectstores.barmancloud.cnpg.io vaultwarden-db-store \
  -o 'jsonpath={.spec.configuration.s3Credentials.accessKeyId.name}')"
[ -n "$secrets" ] || stop "Vaultwarden's backup store names no key"
app_secret="$(k -n "$live" get deployment vaultwarden \
  -o 'jsonpath={.spec.template.spec.containers[0].env[?(@.name=="SSO_CLIENT_SECRET")].valueFrom.secretKeyRef.name}')"
for name in "$secrets" "$app_secret"; do
  k -n "$live" get secret "$name" -o json | python3 -c '
import json, sys
s = json.load(sys.stdin)
print(json.dumps({"apiVersion": "v1", "kind": "Secret", "type": s.get("type", "Opaque"), "data": s["data"],
                  "metadata": {"name": s["metadata"]["name"], "namespace": sys.argv[1]}}))' "$into" \
    | k apply -f - >/dev/null || stop "could not copy a Secret to $into"
done

# The shipped store refuses a namespace it was not told about.
k apply -f - >/dev/null <<YAML
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-s3-from-$into
  namespace: $platform
spec:
  podSelector: { matchLabels: { app.kubernetes.io/name: tockmox-garage } }
  policyTypes: [Ingress]
  ingress:
    - from: [{ namespaceSelector: { matchLabels: { kubernetes.io/metadata.name: $into } } }]
      ports: [{ protocol: TCP, port: 3900 }]
YAML

# The live Application, with another name, another namespace, and the restore values on top.
k -n "$argo" get applications.argoproj.io "$live" -o json | python3 -c '
import json, sys
app, into = json.load(sys.stdin), sys.argv[1]
spec = app["spec"]
spec["destination"]["namespace"] = into
for source in spec.get("sources") or [spec["source"]]:
    if not source.get("path", "").endswith("apps/vaultwarden/chart"):
        continue
    values = source.setdefault("helm", {}).setdefault("valuesObject", {}).setdefault("vaultwarden", {})
    name = values.get("database", {}).get("name", "vaultwarden-db")
    values["restore"] = {"enabled": True, "rehearsal": True, "serverName": name}
    break
else:
    sys.exit("the Application does not use apps/vaultwarden/chart")
print(json.dumps({"apiVersion": app["apiVersion"], "kind": "Application", "spec": spec,
                  "metadata": {"name": into, "namespace": app["metadata"]["namespace"]}}))' "$into" \
  | k apply -f - >/dev/null || stop "could not make the rehearsal Application"

echo "restoring into $into. This takes a few minutes."
end=$((SECONDS + 780))
until k -n "$into" get deployment vaultwarden -o name >/dev/null 2>&1; do
  [ "$SECONDS" -lt "$end" ] || stop "Argo CD made nothing in $into. Look at the Application $into"
  sleep 5
done
left=$((end - SECONDS)); [ "$left" -gt 0 ] || left=1
k -n "$into" rollout status deployment/vaultwarden --timeout="${left}s" >/dev/null \
  || stop "the copy did not start. Look at: kubectl -n $into get pods"
# Without its Application the copy stays as it is, and one namespace is all there is to delete.
k -n "$argo" delete applications.argoproj.io "$into" >/dev/null

database="$(k -n "$into" get clusters.postgresql.cnpg.io -o 'jsonpath={.items[0].metadata.name}')"
live_database="$(k -n "$live" get deployment vaultwarden \
  -o 'jsonpath={.spec.template.spec.containers[0].env[?(@.name=="DATABASE_URL")].valueFrom.secretKeyRef.name}')"
count() {
  k -n "$1" exec "$(k -n "$1" get pods -l "cnpg.io/cluster=$2,cnpg.io/instanceRole=primary" -o 'jsonpath={.items[0].metadata.name}')" \
    -c postgres -- psql -X -U postgres -d vaultwarden -tAc 'SELECT count(*) FROM ciphers'
}
files() { k -n "$1" exec deployment/vaultwarden -c vaultwarden -- sh -c 'find /data/attachments -type f 2>/dev/null | wc -l' | tr -d ' '; }
echo "entries:     $(count "$live" "${live_database%-app}") live, $(count "$into" "$database") in the copy"
echo "attachments: $(files "$live") live, $(files "$into") in the copy"
echo "OK: the copy runs in the namespace $into"
echo "It holds everybody's vault. Remove it when you have looked: $0 remove $context $into"
