#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Restores the newest Grocy backup into a namespace of its own, beside the live app, so that you can see
# that it works. The live app is only read.
#
#   ./rehearse-restore.sh start  CONTEXT NAMESPACE
#   ./rehearse-restore.sh remove CONTEXT NAMESPACE
#
# The copy has no web address, no sign-in and no backups. It copies the Secret with the
# store's keys from Grocy's namespace to the new one: nothing is printed or saved.
# Needs kubectl and python3. Exit 0 done, 1 failed, 2 bad call.
set -euo pipefail

usage() { sed -n '3,14p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
[ $# -eq 3 ] || usage
verb="$1" context="$2" into="$3"
live=grocy argo="${ARGOCD_NAMESPACE:-argocd}" platform="${PLATFORM_NAMESPACE:-tockmox-platform}"
stop() { echo "STOP: $*" >&2; exit 1; }
k() { kubectl --context "$context" "$@"; }

case "$into" in
  "$live" | default | kube-* | tockmox-* | "$argo") echo "STOP: $into is not a namespace for a rehearsal" >&2; exit 2 ;;
esac
mark=grocy.tockmox.com/rehearsal

case "$verb" in
  start) ;;
  remove)
    found="$(k get namespace "$into" --ignore-not-found -o "jsonpath={.metadata.labels.grocy\.tockmox\.com/rehearsal}")"
    [ "$found" = true ] || stop "$into was not made by this script, so it is left alone"
    k -n "$argo" delete applications.argoproj.io "$into" --ignore-not-found
    k -n "$platform" delete networkpolicy "allow-s3-from-$into" --ignore-not-found
    k delete namespace "$into" --timeout=5m
    echo "OK: the rehearsal is gone"
    exit 0 ;;
  *) usage ;;
esac

k -n "$live" get deployment grocy -o name >/dev/null || stop "Grocy is not running in the namespace $live"
if [ -n "$(k -n "$into" get deployment,pvc -o name 2>/dev/null)" ]; then
  stop "the namespace $into is not empty"
fi
k create namespace "$into" --dry-run=client -o yaml | k apply -f - >/dev/null
k label namespace "$into" "$mark=true" --overwrite >/dev/null

# The store's keys go straight from one namespace to the other: nothing is printed or saved.
name="$(k -n "$live" get cronjob grocy-backup \
  -o 'jsonpath={.spec.jobTemplate.spec.template.spec.volumes[?(@.name=="store-keys")].secret.secretName}')"
[ -n "$name" ] || stop "Grocy's backup job names no keys"
k -n "$live" get secret "$name" -o json | python3 -c '
import json, sys
s = json.load(sys.stdin)
print(json.dumps({"apiVersion": "v1", "kind": "Secret", "type": s.get("type", "Opaque"), "data": s["data"],
                  "metadata": {"name": s["metadata"]["name"], "namespace": sys.argv[1]}}))' "$into" \
  | k apply -f - >/dev/null || stop "could not copy the store's keys to $into"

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
    if not source.get("path", "").endswith("apps/grocy/chart"):
        continue
    values = source.setdefault("helm", {}).setdefault("valuesObject", {}).setdefault("grocy", {})
    values["restore"] = {"enabled": True, "rehearsal": True}
    break
else:
    sys.exit("the Application does not use apps/grocy/chart")
print(json.dumps({"apiVersion": app["apiVersion"], "kind": "Application", "spec": spec,
                  "metadata": {"name": into, "namespace": app["metadata"]["namespace"]}}))' "$into" \
  | k apply -f - >/dev/null || stop "could not make the rehearsal Application"

echo "restoring into $into. This takes a few minutes."
end=$((SECONDS + 780))
until k -n "$into" get deployment grocy -o name >/dev/null 2>&1; do
  [ "$SECONDS" -lt "$end" ] || stop "Argo CD made nothing in $into. Look at the Application $into"
  sleep 5
done
left=$((end - SECONDS)); [ "$left" -gt 0 ] || left=1
k -n "$into" rollout status deployment/grocy --timeout="${left}s" >/dev/null \
  || stop "the copy did not start. Look at: kubectl -n $into get pods"
# Without its Application the copy stays as it is, and one namespace is all there is to delete.
k -n "$argo" delete applications.argoproj.io "$into" >/dev/null

k -n "$into" logs deployment/grocy -c restore --tail=1
for ns in "$live" "$into"; do
  printf '%s: ' "$ns"
  # shellcheck disable=SC2016  # the $ signs are PHP
  k -n "$ns" exec deployment/grocy -c grocy -- php -r '
    $db = new SQLite3("/data/grocy.db", SQLITE3_OPEN_READONLY);
    foreach (["products", "tasks", "recipes"] as $t) echo $db->querySingle("SELECT count(*) FROM $t"), " $t ";'
  echo
done
echo "OK: the copy runs in the namespace $into"
