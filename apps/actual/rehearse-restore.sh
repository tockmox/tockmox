#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# Restores the newest Actual backup into a namespace of its own, beside the live app, so that you can see
# that it works. The live app is only read.
#
#   ./rehearse-restore.sh list   CONTEXT             shows the backups that you can restore
#   ./rehearse-restore.sh start  CONTEXT NAMESPACE
#   ./rehearse-restore.sh remove CONTEXT NAMESPACE
#
# The copy has no web address, no sign-in entry and no backups. It copies the Secret with the
# store's keys from Actual's namespace to the new one: nothing is printed or saved.
# Needs kubectl and python3. Exit 0 done, 1 failed, 2 bad call.
set -euo pipefail

usage() { sed -n '3,13p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
case "${1:-}/$#" in list/2 | start/3 | remove/3) ;; *) usage ;; esac
verb="$1" context="$2" into="${3:-}"
live=actual argo="${ARGOCD_NAMESPACE:-argocd}" platform="${PLATFORM_NAMESPACE:-tockmox-platform}"
stop() { echo "STOP: $*" >&2; exit 1; }
k() { kubectl --context "$context" "$@"; }

case "$into" in
  "$live" | default | kube-* | tockmox-* | "$argo") echo "STOP: $into is not a namespace for a rehearsal" >&2; exit 2 ;;
esac
mark=actual.tockmox.com/rehearsal

case "$verb" in
  start) ;;
  list)
    job="list-backups-$(date +%s)"
    # The backup job's own way to the store, without the data and without a backup. Actual need not run for it.
    # shellcheck disable=SC2016  # the $ signs are for the shell in the pod
    k -n "$live" create job "$job" --from=cronjob/actual-backup --dry-run=client -o json | python3 -c '
import json, sys
job = json.load(sys.stdin)
# Without its owner: else a list would count as a good backup of the CronJob, and the alert would stay quiet.
job["metadata"].pop("ownerReferences", None)
job["spec"].update(backoffLimit=0, ttlSecondsAfterFinished=600)
spec = job["spec"]["template"]["spec"]
del spec["initContainers"], spec["affinity"]
spec["volumes"] = [v for v in spec["volumes"] if v["name"] != "data"]
spec["containers"][0]["command"] = ["/bin/sh", "-c", ". /scripts/store.sh\n"
    "rc=0; get history /tmp/history || rc=$?\n"
    "[ $rc -ne 3 ] || echo \"STOP: the store has no backup of Actual\"\n"
    "[ $rc -eq 0 ] || exit 1\n"
    "cut -d \" \" -f 2 /tmp/history"]
print(json.dumps(job))' | k create -f - >/dev/null || stop "could not ask the store. Is Actual switched on?"
    k -n "$live" wait "job/$job" --for=condition=Complete --timeout=2m >/dev/null 2>&1 \
      || { k -n "$live" logs "job/$job" --tail=3 >&2 || true; stop "no list. Do not delete anything"; }
    k -n "$live" logs "job/$job"
    echo "OK: these backups are listed, the newest last"
    exit 0 ;;
  remove)
    found="$(k get namespace "$into" --ignore-not-found -o "jsonpath={.metadata.labels.actual\.tockmox\.com/rehearsal}")"
    [ "$found" = true ] || stop "$into was not made by this script, so it is left alone"
    k -n "$argo" delete applications.argoproj.io "$into" --ignore-not-found
    k -n "$platform" delete networkpolicy "allow-s3-from-$into" --ignore-not-found
    k delete namespace "$into" --timeout=5m
    echo "OK: the rehearsal is gone"
    exit 0 ;;
  *) usage ;;
esac

k -n "$live" get deployment actual -o name >/dev/null || stop "Actual is not running in the namespace $live"
if [ -n "$(k -n "$into" get deployment,pvc -o name 2>/dev/null)" ]; then
  stop "the namespace $into is not empty"
fi
k create namespace "$into" --dry-run=client -o yaml | k apply -f - >/dev/null
k label namespace "$into" "$mark=true" --overwrite >/dev/null

# The store's keys go straight from one namespace to the other: nothing is printed or saved.
name="$(k -n "$live" get cronjob actual-backup \
  -o 'jsonpath={.spec.jobTemplate.spec.template.spec.volumes[?(@.name=="store-keys")].secret.secretName}')"
[ -n "$name" ] || stop "Actual's backup job names no keys"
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
    if not source.get("path", "").endswith("apps/actual/chart"):
        continue
    values = source.setdefault("helm", {}).setdefault("valuesObject", {}).setdefault("actual", {})
    values["restore"] = {"enabled": True, "rehearsal": True}
    break
else:
    sys.exit("the Application does not use apps/actual/chart")
print(json.dumps({"apiVersion": app["apiVersion"], "kind": "Application", "spec": spec,
                  "metadata": {"name": into, "namespace": app["metadata"]["namespace"]}}))' "$into" \
  | k apply -f - >/dev/null || stop "could not make the rehearsal Application"

echo "restoring into $into. This takes a few minutes."
end=$((SECONDS + 780))
until k -n "$into" get deployment actual -o name >/dev/null 2>&1; do
  [ "$SECONDS" -lt "$end" ] || stop "Argo CD made nothing in $into. Look at the Application $into"
  sleep 5
done
left=$((end - SECONDS)); [ "$left" -gt 0 ] || left=1
k -n "$into" rollout status deployment/actual --timeout="${left}s" >/dev/null \
  || stop "the copy did not start. Look at: kubectl -n $into get pods"
# Without its Application the copy stays as it is, and one namespace is all there is to delete.
k -n "$argo" delete applications.argoproj.io "$into" >/dev/null

k -n "$into" logs deployment/actual -c restore-unpack --tail=1
for ns in "$live" "$into"; do
  printf '%s: ' "$ns"
  k -n "$ns" exec deployment/actual -c actual -- node -e '
    const fs = require("fs");
    let files = [];
    try { files = fs.readdirSync("/data/user-files"); } catch {}
    console.log(files.filter(f => f.endsWith(".blob")).length + " budget file(s)");'
done
echo "OK: the copy runs in the namespace $into"
