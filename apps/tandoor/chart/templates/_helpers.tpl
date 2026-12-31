{{/* SPDX-License-Identifier: Apache-2.0 */}}
{{- define "tandoor.labels" -}}
app.kubernetes.io/part-of: tandoor
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* "true" when Tandoor is on. The switch is apps.tandoor.enabled in the site's global.yaml; where that is not set,
     the older tandoor.enabled decides, so a site made by 0.9.x stays as it is. The new key wins when both are set. */}}
{{- define "tandoor.enabled" -}}
{{- $a := (.Values.apps | default dict).tandoor | default dict -}}
{{- if ternary $a.enabled .Values.tandoor.enabled (hasKey $a "enabled") }}true{{ end -}}
{{- end -}}

{{/* What must outlive the switch: Argo CD neither prunes it nor deletes it with the Application. */}}
{{- define "tandoor.keep" -}}
argocd.argoproj.io/sync-options: Prune=false,Delete=false
{{- end -}}

{{- define "tandoor.host" -}}
{{- .Values.tandoor.host | default (printf "tandoor.%s" (required "global.internalDomain is empty: read your site/values/global.yaml, or set tandoor.host and tandoor.identity.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{- define "tandoor.identityHost" -}}
{{- .Values.tandoor.identity.host | default (printf "auth.%s" (required "global.internalDomain is empty: set tandoor.identity.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{- define "tandoor.scheme" -}}
{{- if (.Values.global | default dict).certIssuer }}https{{ else }}http{{ end -}}
{{- end -}}

{{/* "true" when Tandoor has to be given a private CA. */}}
{{- define "tandoor.privateCA" -}}
{{- if and (.Values.global | default dict).certIssuer (ne (toString .Values.tandoor.privateCA) "false") }}true{{ end -}}
{{- end -}}

{{/* "true" when the alerts and the probe render. A site that declines observability in global.yaml counts. */}}
{{- define "tandoor.monitoring" -}}
{{- $cap := dig "observability" "enabled" true (.Values.capabilities | default dict) -}}
{{- if and .Values.tandoor.monitoring.enabled (ne (toString $cap) "false") (not .Values.tandoor.restore.rehearsal) }}true{{ end -}}
{{- end -}}

{{- define "tandoor.image" -}}
{{- with (.ctx.Values.global | default dict).imageRegistry }}{{ trimSuffix "/" . }}/{{ end }}{{ .image -}}
{{- end -}}

{{- define "tandoor.locked" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end -}}

{{/* The user every Tandoor pod runs as. It owns the photos, so the backup job has to be the same user. */}}
{{- define "tandoor.podSecurity" -}}
runAsNonRoot: true
runAsUser: 65534
runAsGroup: 65534
fsGroup: 65534
fsGroupChangePolicy: OnRootMismatch
seccompProfile: { type: RuntimeDefault }
{{- end -}}

{{- define "tandoor.storeEnv" -}}
- { name: S3_ENDPOINT, value: {{ .Values.tandoor.backup.endpoint | quote }} }
- { name: S3_BUCKET, value: {{ .Values.tandoor.backup.bucket | quote }} }
- { name: S3_PREFIX, value: {{ include "tandoor.backupFolder" . }}tandoor-media }
- name: S3_KEY
  valueFrom: { secretKeyRef: { name: {{ .Values.tandoor.backup.credentialsSecret }}, key: ACCESS_KEY_ID } }
- name: S3_SECRET
  valueFrom: { secretKeyRef: { name: {{ .Values.tandoor.backup.credentialsSecret }}, key: ACCESS_SECRET_KEY } }
- name: S3_REGION
  valueFrom: { secretKeyRef: { name: {{ .Values.tandoor.backup.credentialsSecret }}, key: REGION } }
{{- end -}}

{{/* The folder in the bucket, with its slash, or nothing. */}}
{{- define "tandoor.backupFolder" -}}
{{- with .Values.tandoor.backup.folder }}{{ . | trimAll "/" }}/{{ end }}
{{- end -}}
