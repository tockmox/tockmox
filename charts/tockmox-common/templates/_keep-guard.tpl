{{/* SPDX-License-Identifier: Apache-2.0 */}}
{{/*
THE KEEP GUARD. A sync that would delete saved data stops before it deletes any.

THE CASE. Volumes, databases and workflow definitions stay when their capability
is turned off, because Argo CD finds Prune=false on the LIVE object. That mark
arrives with the first sync of 0.9.0 that still renders the object. A site whose
switch was already off by then never gets it: Argo CD refused to empty the layer,
so everything kept running, unmarked. 0.9.0 puts something in those layers that no
switch removes (the Tockmox UI, on by default from 0.9.0, in ai; layer-marker.yaml in
devops), and that old "off" finally happens. The same goes for a switch turned off in
the upgrade itself.

WHAT IT DOES NOT SEE. Only what the caller lists. A volume or database that a site
adds through a subchart's extraResources, or by turning on Ollama or Pipelines, is not
listed; docs/deployment/upgrade.md says to mark those first.

WHY NOT A RENDER-TIME CHECK. Argo CD renders with `helm template`, where `lookup`
returns nothing, so only the cluster knows. Same reasoning, and the same PreSync
hook, as the identity layer's authentik-db-upgrade-guard.yaml: Argo CD runs it
before it applies or prunes anything, and a failed PreSync hook fails the whole
sync.

WHEN IT RENDERS. Only while something that holds data is switched off, so a
default site never sees it. It passes when the data is marked or not there.

FAIL CLOSED. If the API cannot be asked, the Job fails: a guard that passes when
it cannot see is not a guard. The one answer read as "not there" is a kind the
cluster does not have.

Expects a dict:
  ctx   the chart context
  what  names of what is off, for the message
  look  list of {resource, args}: what to read in the release namespace
  crds  list of {name, resource}: definitions to read; one counts only when the
        cluster holds objects of it
It reads and never writes. The pod carries the restore drill's name label because
the policy layer's allow-egress-restore-drill gives that label the Kubernetes API.
*/}}
{{- define "tockmox.keepGuard.meta" -}}
labels:
  {{- include "tockmox.labels" .ctx | nindent 2 }}
annotations:
  argocd.argoproj.io/hook: PreSync
  argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
  argocd.argoproj.io/sync-wave: {{ .wave | quote }}
  helm.sh/hook: pre-install,pre-upgrade
  helm.sh/hook-weight: {{ .wave | quote }}
  helm.sh/hook-delete-policy: before-hook-creation
{{- end -}}

{{- define "tockmox.keepGuard" -}}
{{- $ctx := .ctx -}}
{{- $name := printf "%s-keep-data" $ctx.Chart.Name -}}
{{- $ns := $ctx.Release.Namespace -}}
{{- $early := include "tockmox.keepGuard.meta" (dict "ctx" $ctx "wave" "-1") -}}
apiVersion: v1
kind: ServiceAccount
metadata:
  name: {{ $name }}
  namespace: {{ $ns }}
  {{- $early | nindent 2 }}
{{- if .look }}
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: {{ $name }}
  namespace: {{ $ns }}
  {{- $early | nindent 2 }}
rules:
  - apiGroups: [""]
    resources: ["persistentvolumeclaims"]
    verbs: ["get", "list"]
  - apiGroups: ["postgresql.cnpg.io"]
    resources: ["clusters"]
    verbs: ["get", "list"]
  - apiGroups: ["barmancloud.cnpg.io"]
    resources: ["objectstores"]
    verbs: ["get", "list"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: {{ $name }}
  namespace: {{ $ns }}
  {{- $early | nindent 2 }}
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: {{ $name }}
subjects:
  - kind: ServiceAccount
    name: {{ $name }}
    namespace: {{ $ns }}
{{- end }}
{{- if .crds }}
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: {{ $name }}
  {{- $early | nindent 2 }}
rules:
  - apiGroups: ["apiextensions.k8s.io"]
    resources: ["customresourcedefinitions"]
    resourceNames: [{{ range $i, $c := .crds }}{{ if $i }}, {{ end }}{{ $c.name | quote }}{{ end }}]
    verbs: ["get"]
  - apiGroups: ["argoproj.io"]
    resources: [{{ range $i, $c := .crds }}{{ if $i }}, {{ end }}{{ $c.resource | quote }}{{ end }}]
    verbs: ["list"]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: {{ $name }}
  {{- $early | nindent 2 }}
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: ClusterRole
  name: {{ $name }}
subjects:
  - kind: ServiceAccount
    name: {{ $name }}
    namespace: {{ $ns }}
{{- end }}
---
apiVersion: batch/v1
kind: Job
metadata:
  name: {{ $name }}
  namespace: {{ $ns }}
  {{- include "tockmox.keepGuard.meta" (dict "ctx" $ctx "wave" "0") | nindent 2 }}
spec:
  backoffLimit: 0
  # Long enough for a slow image pull: a guard that times out stops the sync.
  activeDeadlineSeconds: 600
  template:
    metadata:
      labels:
        {{- include "tockmox.labels" $ctx | nindent 8 }}
        app.kubernetes.io/name: tockmox-restore-drill
        app.kubernetes.io/component: keep-guard
    spec:
      restartPolicy: Never
      serviceAccountName: {{ $name }}
      # Needs the API: it reads what its Role names. Token kept on purpose.
      # tools/check-sa-tokens.sh renders no declined layer, so it does not list this.
      automountServiceAccountToken: true
      securityContext:
        runAsNonRoot: true
        runAsUser: 65534
        seccompProfile: { type: RuntimeDefault }
      containers:
        - name: guard
          image: {{ include "tockmox.image" (dict "ctx" $ctx "repo" "alpine/k8s:1.37.4@sha256:cab28545efcaa712d0493994d01040683f625ee4db65aa43c37d8e666a65a887") }}
          terminationMessagePolicy: FallbackToLogsOnError
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: { drop: ["ALL"] }
          resources:
            requests: { cpu: 10m, memory: 32Mi }
            limits:   { memory: 128Mi }
          command: ["sh", "-c"]
          args:
            - |
              set -u
              NS={{ $ns }}
              MARK='argocd.argoproj.io/sync-options=Prune=false argocd.argoproj.io/compare-options=IgnoreExtraneous'
              FOUND=""
              blind() {
                echo "Stopped: could not check whether saved data would be deleted ($1)."
                echo "Nothing in this layer was changed. Press Sync with Prune ticked on {{ $ctx.Chart.Name }}"
                echo "in Argo CD to try again."
                exit 1
              }
              # ask ARGS: kubectl's answer in OUT, empty when there is none of it.
              ask() {
                OUT=$(kubectl "$@" --ignore-not-found 2>/dev/null) && return 0
                ERR=$(kubectl "$@" --ignore-not-found 2>&1 >/dev/null | head -n 3)
                case "$ERR" in *"the server doesn't have a resource type"*) OUT=""; return 0 ;; esac
                blind "${ERR:-no answer from the Kubernetes API}"
              }
              # unmarked: names in OUT that Argo CD would delete.
              unmarked() {
                [ -n "$OUT" ] || return 0
                printf '%s' "$OUT" | jq -r '(if has("items") then .items[] else . end)
                  | select(.metadata.deletionTimestamp == null)
                  | select((.metadata.annotations["argocd.argoproj.io/sync-options"] // "") | contains("Prune=false") | not)
                  | .metadata.name'
              }
              # look RESOURCE ARGS: volumes and databases in this namespace.
              look() {
                ask -n "$NS" get "$@" -o json
                NAMES=$(unmarked) || blind "the answer about $1 was not readable"
                for n in $NAMES; do FOUND="$FOUND -n=$NS/$1/$n"; done
              }
              # definition CRD RESOURCE: a definition, when the cluster holds objects of it.
              definition() {
                ask get customresourcedefinitions.apiextensions.k8s.io "$1" -o json
                NAMES=$(unmarked) || blind "the answer about $1 was not readable"
                [ -n "$NAMES" ] || return 0
                ask get "$2.argoproj.io" --all-namespaces -o name
                [ -z "$OUT" ] || FOUND="$FOUND customresourcedefinition/$1"
              }
              {{- range .look }}
              look {{ .resource }} {{ .args }}
              {{- end }}
              {{- range .crds }}
              definition {{ .name }} {{ .resource }}
              {{- end }}
              if [ -z "$FOUND" ]; then
                echo "No saved data would be deleted. Going on."
                exit 0
              fi
              echo "Stopped, and nothing in this layer was changed."
              echo
              echo "Switched off: {{ join ", " .what }}. What was saved there is still in the cluster"
              echo "and is not marked to be kept. Going on would delete it for good."
              echo
              echo "To keep it, run this, then press Sync with Prune ticked on {{ $ctx.Chart.Name }} in Argo CD:"
              for f in $FOUND; do
                case "$f" in
                  -n=*) f=${f#-n=}; r=${f#*/}; echo "  kubectl -n ${f%%/*} annotate --overwrite $r $MARK" ;;
                  *) echo "  kubectl annotate --overwrite $f $MARK" ;;
                esac
              done
              echo
              echo "Or turn it on again, let {{ $ctx.Chart.Name }} sync, and turn it off after that."
              echo "To delete it, delete it yourself first. More: docs/deployment/upgrade.md,"
              echo "\"A layer stopped on a keep-data Job\"."
              exit 1
{{- end -}}
