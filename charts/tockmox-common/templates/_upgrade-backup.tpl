{{/* SPDX-License-Identifier: Apache-2.0 */}}
{{/*
THE PRE-UPGRADE BACKUP HOOK, ONE COPY. The model gateway's database and
Authentik's are both migrated forward by a new version and never back, so both
layers take a CNPG Backup before one starts. The hook lives here so the two cannot
drift apart. WHY a PreSync hook, why it refuses, and why it tries again are in
charts/tockmox-ai/templates/upgrade-backup.yaml, where it was written first.

Expects a dict:
  ctx                the chart context
  namespace          where the database, the workloads and this Job are
  targets            list of {name, kind, workload, image, want, cluster}: the
                     Deployment or StatefulSet whose running image says which version
                     runs now, the image's last path segment, the version this render
                     runs, and the CNPG Cluster to back up. An entry with no cluster
                     goes to copy.call instead, with its pod and container.
  settings           {timeoutSeconds, image}
  switch             the values path of the settings, for the messages
  priorityClassName  optional
  copy               optional {rules, files, functions, call}: a layer whose database
                     is a file adds its own Role rules, the files the pod mounts at
                     /scripts, the shell functions and the one to call

The pod carries the restore drill's name label because the policy layer's
allow-egress-restore-drill gives that label the Kubernetes API. Call it only when
there is a target: it always renders.
*/}}
{{- define "tockmox.upgradeBackup.hook" -}}
{{- $ctx := .ctx -}}
{{- $ub := .settings | default dict -}}
{{- $ns := .namespace -}}
{{- $targets := .targets -}}
{{- $copy := .copy | default dict -}}
{{- $timeout := int ($ub.timeoutSeconds | default 900) }}
{{- $image := include "tockmox.image" (dict "ctx" $ctx "repo" ($ub.image | default "alpine/k8s:1.38.0@sha256:458c9a0c7d1d2b41405b932f03a55d0564b303d29ef65b6e7fbfdd0c989b47a9")) }}
{{- $clusters := list -}}
{{- range $targets }}{{ if .cluster }}{{ $clusters = append $clusters .cluster }}{{ end }}{{ end }}
{{- $kinds := dict "Deployment" (list) "StatefulSet" (list) -}}
{{- range $targets }}{{ $_ := set $kinds .kind (append (index $kinds .kind) .workload) }}{{ end }}
apiVersion: v1
kind: ServiceAccount
metadata:
  name: tockmox-pre-upgrade-backup
  namespace: {{ $ns }}
  labels:
    {{- include "tockmox.labels" $ctx | nindent 4 }}
  annotations:
    argocd.argoproj.io/hook: PreSync
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
    argocd.argoproj.io/sync-wave: "-1"
    helm.sh/hook: pre-install,pre-upgrade
    helm.sh/hook-weight: "-1"
    helm.sh/hook-delete-policy: before-hook-creation
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata:
  name: tockmox-pre-upgrade-backup
  namespace: {{ $ns }}
  labels:
    {{- include "tockmox.labels" $ctx | nindent 4 }}
  annotations:
    argocd.argoproj.io/hook: PreSync
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
    argocd.argoproj.io/sync-wave: "-1"
    helm.sh/hook: pre-install,pre-upgrade
    helm.sh/hook-weight: "-1"
    helm.sh/hook-delete-policy: before-hook-creation
rules:
  {{- if $clusters }}
  # Read the database Cluster(s), by name: does one exist yet.
  - apiGroups: ["postgresql.cnpg.io"]
    resources: ["clusters"]
    resourceNames: {{ $clusters | uniq | toJson }}
    verbs: ["get"]
  # Create the Backup and read its phase. RBAC cannot scope a create by name, so
  # the guardrail is the script, which creates one Backup per changing
  # application and nothing else. No update, patch or delete: a Backup this Job
  # made stays, as the record of what was taken before which version.
  - apiGroups: ["postgresql.cnpg.io"]
    resources: ["backups"]
    verbs: ["get", "create"]
  {{- end }}
  {{- with $copy.rules }}
  {{- . | nindent 2 }}
  {{- end }}
  # Read which version runs now: the named workloads, read-only.
  {{- if index $kinds "Deployment" }}
  - apiGroups: ["apps"]
    resources: ["deployments"]
    resourceNames: {{ index $kinds "Deployment" | toJson }}
    verbs: ["get"]
  {{- end }}
  {{- if index $kinds "StatefulSet" }}
  - apiGroups: ["apps"]
    resources: ["statefulsets"]
    resourceNames: {{ index $kinds "StatefulSet" | toJson }}
    verbs: ["get"]
  {{- end }}
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata:
  name: tockmox-pre-upgrade-backup
  namespace: {{ $ns }}
  labels:
    {{- include "tockmox.labels" $ctx | nindent 4 }}
  annotations:
    argocd.argoproj.io/hook: PreSync
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
    argocd.argoproj.io/sync-wave: "-1"
    helm.sh/hook: pre-install,pre-upgrade
    helm.sh/hook-weight: "-1"
    helm.sh/hook-delete-policy: before-hook-creation
roleRef:
  apiGroup: rbac.authorization.k8s.io
  kind: Role
  name: tockmox-pre-upgrade-backup
subjects:
  - kind: ServiceAccount
    name: tockmox-pre-upgrade-backup
    namespace: {{ $ns }}
{{- if $copy.files }}
---
apiVersion: v1
kind: ConfigMap
metadata:
  name: tockmox-pre-upgrade-backup
  namespace: {{ $ns }}
  labels:
    {{- include "tockmox.labels" $ctx | nindent 4 }}
  annotations:
    argocd.argoproj.io/hook: PreSync
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
    argocd.argoproj.io/sync-wave: "-1"
    helm.sh/hook: pre-install,pre-upgrade
    helm.sh/hook-weight: "-1"
    helm.sh/hook-delete-policy: before-hook-creation
data:
  {{- range $file, $text := $copy.files }}
  {{ $file }}: |
    {{- $text | nindent 4 }}
  {{- end }}
{{- end }}
---
apiVersion: batch/v1
kind: Job
metadata:
  name: tockmox-pre-upgrade-backup
  namespace: {{ $ns }}
  labels:
    {{- include "tockmox.labels" $ctx | nindent 4 }}
  annotations:
    argocd.argoproj.io/hook: PreSync
    argocd.argoproj.io/hook-delete-policy: BeforeHookCreation
    argocd.argoproj.io/sync-wave: "0"
    helm.sh/hook: pre-install,pre-upgrade
    helm.sh/hook-weight: "0"
    helm.sh/hook-delete-policy: before-hook-creation
spec:
  backoffLimit: 0
  # One wait per application, plus a margin for the reads. The Job's own
  # deadline is the hard stop; the script's timeout is the polite one.
  activeDeadlineSeconds: {{ add (mul $timeout (len $targets)) 120 }}
  template:
    metadata:
      labels:
        {{- include "tockmox.labels" $ctx | nindent 8 }}
        app.kubernetes.io/name: tockmox-restore-drill
        app.kubernetes.io/component: pre-upgrade-backup
    spec:
      restartPolicy: Never
      serviceAccountName: tockmox-pre-upgrade-backup
      # Needs the API, for what the Role above allows and nothing else. Token kept on purpose; allowlisted in
      # tools/check-sa-tokens.sh.
      automountServiceAccountToken: true
      {{- with .priorityClassName }}
      priorityClassName: {{ . }}
      {{- end }}
      securityContext:
        runAsNonRoot: true
        runAsUser: 65534
        seccompProfile: { type: RuntimeDefault }
      containers:
        - name: backup
          image: {{ $image }}
          securityContext:
            allowPrivilegeEscalation: false
            readOnlyRootFilesystem: true
            capabilities: { drop: ["ALL"] }
          resources:
            requests: { cpu: 10m, memory: 32Mi }
            limits:   { memory: 64Mi }
          # kubectl keeps a discovery cache under $HOME; a read-only root has no HOME to
          # write, so give it an emptyDir rather than let it warn on every call.
          env:
            - { name: HOME, value: /tmp }
          volumeMounts:
            - { name: tmp, mountPath: /tmp }
            {{- if $copy.files }}
            - { name: scripts, mountPath: /scripts, readOnly: true }
            {{- end }}
          command: ["sh", "-c"]
          args:
            - |
              set -u
              NS={{ $ns }}
              TIMEOUT={{ $timeout }}

              fail_blind() {
                echo "pre-upgrade backup: $1"
                echo "Refusing: a guard that cannot see must not pass. Nothing of the new version has been applied."
                exit 1
              }

              # changing <label> <kind> <workload> <image name> <version this render runs>
              # True, with HAVE set to the running version, when that version is about to change.
              # Data on stdout only: a kubectl warning on stderr must not read as an answer. The
              # message is fetched by asking again, and only when the first ask failed.
              changing() {
                LABEL=$1; KIND=$2; WORKLOAD=$3; IMG=$4; WANT=$5

                W=$(kubectl -n "$NS" get "$KIND" "$WORKLOAD" --ignore-not-found -o json 2>/dev/null) \
                  || fail_blind "$LABEL: cannot read $KIND $WORKLOAD: $(kubectl -n "$NS" get "$KIND" "$WORKLOAD" -o name 2>&1 | head -3)"
                if [ -z "$W" ]; then
                  echo "$LABEL: no $KIND $WORKLOAD yet; no old version to protect."
                  return 1
                fi

                # The tag of the running container whose image is <IMG>:<tag>, digest and registry
                # prefix ignored (global.imageRegistry changes the prefix, never the tag).
                HAVE=$(printf '%s' "$W" | jq -r --arg img "$IMG" '
                  [.spec.template.spec.containers[].image
                   | sub("@.*$"; "")
                   | select((split("/") | last) | startswith($img + ":"))
                   | split(":") | last] | first // empty' 2>&1) \
                  || fail_blind "$LABEL: the answer for $KIND $WORKLOAD was not a workload ($(printf '%s' "$HAVE" | head -1))"
                [ -n "$HAVE" ] || fail_blind "$LABEL: $KIND $WORKLOAD exists but none of its containers runs an image named $IMG, so the running version cannot be read."

                if [ "$HAVE" = "$WANT" ]; then
                  echo "$LABEL: $HAVE is already running; no version change, no backup."
                  return 1
                fi
              }

              # backup_if_changing <label> <cluster> <kind> <workload> <image name> <version this render runs>
              backup_if_changing() {
                LABEL=$1; CLUSTER=$2

                CL=$(kubectl -n "$NS" get cluster.postgresql.cnpg.io "$CLUSTER" --ignore-not-found -o name 2>/dev/null) \
                  || fail_blind "$LABEL: cannot read Cluster $CLUSTER: $(kubectl -n "$NS" get cluster.postgresql.cnpg.io "$CLUSTER" -o name 2>&1 | head -3)"
                if [ -z "$CL" ]; then
                  echo "$LABEL: no Cluster $CLUSTER yet (a first install); nothing to back up."
                  return 0
                fi

                changing "$LABEL" "$3" "$4" "$5" "$6" || return 0

                echo "$LABEL: $HAVE -> $WANT. Backing up $CLUSTER before the new version starts."
                SAFE=$(printf '%s' "$WANT" | tr 'A-Z' 'a-z' | sed 's/[^a-z0-9.-]/-/g')
                BASE=$(printf '%s-pre-%s' "$CLUSTER" "$SAFE" | cut -c1-48 | sed 's/[.-]*$//')
                # One clock for every try: the Job's own deadline allows each database TIMEOUT once.
                END=$(( $(date +%s) + TIMEOUT )); TRY=1
                until take_backup; do
                  if [ "$TRY" -ge 6 ] || [ $(( $(date +%s) + 30 )) -ge "$END" ]; then
                    echo "Nothing of $WANT has been applied; $HAVE keeps running. Fix the backup (kubectl -n $NS describe cluster.postgresql.cnpg.io $CLUSTER), or set {{ .switch }}.enabled: false to upgrade without one."
                    exit 1
                  fi
                  TRY=$(( TRY + 1 ))
                  echo "$LABEL: trying again in 30 seconds (try $TRY of 6)."
                  sleep 30
                done
              }

              # take_backup: one Backup, waited for. 0 when it completed, 1 when it was refused or failed, which is worth
              # another try. One that is still running when the time is up ends the Job. Each has a name of its own: a
              # failed one stays, as the record.
              take_backup() {
                BNAME="${BASE}-$(date -u +%Y%m%d%H%M%S)"
                # JSON through jq, not a heredoc: a heredoc inside a YAML block scalar needs its body
                # and terminator at the scalar's own indentation, which reads as a mistake.
                CREATED=$(jq -n --arg name "$BNAME" --arg ns "$NS" --arg cluster "$CLUSTER" --arg from "$HAVE" --arg to "$WANT" '
                  {apiVersion: "postgresql.cnpg.io/v1", kind: "Backup",
                   metadata: {name: $name, namespace: $ns,
                              labels: {"tockmox.com/pre-upgrade-backup": "true"},
                              annotations: {"tockmox.com/from-version": $from, "tockmox.com/to-version": $to}},
                   spec: {cluster: {name: $cluster}, method: "plugin",
                          pluginConfiguration: {name: "barman-cloud.cloudnative-pg.io"}}}' \
                  | kubectl -n "$NS" create -f - 2>&1) \
                  || { echo "$LABEL: the Backup was refused: $(printf '%s' "$CREATED" | head -3)"; return 1; }
                echo "$CREATED"

                while :; do
                  PHASE=$(kubectl -n "$NS" get backup.postgresql.cnpg.io "$BNAME" -o jsonpath='{.status.phase}' 2>/dev/null || true)
                  case "$PHASE" in
                    completed)
                      echo "$LABEL: backup $BNAME completed (backupId $(kubectl -n "$NS" get backup.postgresql.cnpg.io "$BNAME" -o jsonpath='{.status.backupId}' 2>/dev/null || true))."
                      return 0 ;;
                    failed)
                      echo "$LABEL: backup $BNAME FAILED: $(kubectl -n "$NS" get backup.postgresql.cnpg.io "$BNAME" -o jsonpath='{.status.error}' 2>/dev/null || true)"
                      return 1 ;;
                  esac
                  if [ "$(date +%s)" -ge "$END" ]; then
                    echo "$LABEL: backup $BNAME is still '${PHASE:-unknown}' after ${TIMEOUT}s."
                    echo "Nothing of $WANT has been applied; $HAVE keeps running. Look at the Backup (kubectl -n $NS describe backup.postgresql.cnpg.io $BNAME), or raise {{ .switch }}.timeoutSeconds."
                    exit 1
                  fi
                  sleep 5
                done
              }

              # end of the shared part
              {{- with $copy.functions }}
              {{- . | nindent 14 }}
              {{- end }}

              {{- range $targets }}
              {{- if .cluster }}
              backup_if_changing {{ .name | squote }} {{ .cluster | squote }} {{ .kind | squote }} {{ .workload | squote }} {{ .image | squote }} {{ .want | squote }}
              {{- else }}
              {{ $copy.call }} {{ .name | squote }} {{ .pod | squote }} {{ .container | squote }} {{ .kind | squote }} {{ .workload | squote }} {{ .image | squote }} {{ .want | squote }}
              {{- end }}
              {{- end }}
              echo "pre-upgrade backup: done."
      volumes:
        - name: tmp
          emptyDir: { sizeLimit: 16Mi }
        {{- if $copy.files }}
        - name: scripts
          configMap: { name: tockmox-pre-upgrade-backup }
        {{- end }}
{{- end -}}
