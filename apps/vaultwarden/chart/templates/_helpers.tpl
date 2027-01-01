{{/* SPDX-License-Identifier: Apache-2.0 */}}
{{- define "vaultwarden.labels" -}}
app.kubernetes.io/part-of: vaultwarden
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* What must outlive the switch: Argo CD neither prunes it nor deletes it with the Application. */}}
{{- define "vaultwarden.keep" -}}
argocd.argoproj.io/sync-options: Prune=false,Delete=false
{{- end -}}

{{/* "true" when Vaultwarden is on. The switch is apps.vaultwarden.enabled in the site's global.yaml; where that is not set,
     the older vaultwarden.enabled decides, so a site made by 0.9.x stays as it is. The new key wins when both are set. */}}
{{- define "vaultwarden.enabled" -}}
{{- $a := (.Values.apps | default dict).vaultwarden | default dict -}}
{{- if ternary $a.enabled .Values.vaultwarden.enabled (hasKey $a "enabled") }}true{{ end -}}
{{- end -}}

{{- define "vaultwarden.host" -}}
{{- .Values.vaultwarden.host | default (printf "vaultwarden.%s" (required "global.internalDomain is empty: read your site/values/global.yaml, or set vaultwarden.host and vaultwarden.identity.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{- define "vaultwarden.identityHost" -}}
{{- .Values.vaultwarden.identity.host | default (printf "auth.%s" (required "global.internalDomain is empty: set vaultwarden.identity.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{- define "vaultwarden.scheme" -}}
{{- if (.Values.global | default dict).certIssuer }}https{{ else }}http{{ end -}}
{{- end -}}

{{/* "true" when Vaultwarden has to be given a private CA. */}}
{{- define "vaultwarden.privateCA" -}}
{{- if and (.Values.global | default dict).certIssuer (ne (toString .Values.vaultwarden.privateCA) "false") }}true{{ end -}}
{{- end -}}

{{/* "true" when the alerts and the probe render. A site that declines observability in global.yaml counts. */}}
{{- define "vaultwarden.monitoring" -}}
{{- $cap := dig "observability" "enabled" true (.Values.capabilities | default dict) -}}
{{- if and .Values.vaultwarden.monitoring.enabled (ne (toString $cap) "false") (not .Values.vaultwarden.restore.rehearsal) }}true{{ end -}}
{{- end -}}

{{- define "vaultwarden.image" -}}
{{- with (.ctx.Values.global | default dict).imageRegistry }}{{ trimSuffix "/" . }}/{{ end }}{{ .image -}}
{{- end -}}

{{- define "vaultwarden.locked" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end -}}

{{/* The user every Vaultwarden pod runs as. It owns the files, so the backup job has to be the same user. */}}
{{- define "vaultwarden.podSecurity" -}}
runAsNonRoot: true
runAsUser: 65534
runAsGroup: 65534
fsGroup: 65534
fsGroupChangePolicy: OnRootMismatch
seccompProfile: { type: RuntimeDefault }
{{- end -}}

{{- define "vaultwarden.storeEnv" -}}
- { name: S3_ENDPOINT, value: {{ .Values.vaultwarden.backup.endpoint | quote }} }
- { name: S3_BUCKET, value: {{ .Values.vaultwarden.backup.bucket | quote }} }
- { name: S3_PREFIX, value: {{ include "vaultwarden.backupFolder" . }}vaultwarden-files }
- name: S3_KEY
  valueFrom: { secretKeyRef: { name: {{ .Values.vaultwarden.backup.credentialsSecret }}, key: ACCESS_KEY_ID } }
- name: S3_SECRET
  valueFrom: { secretKeyRef: { name: {{ .Values.vaultwarden.backup.credentialsSecret }}, key: ACCESS_SECRET_KEY } }
- name: S3_REGION
  valueFrom: { secretKeyRef: { name: {{ .Values.vaultwarden.backup.credentialsSecret }}, key: REGION } }
{{- end -}}

{{/* The folder in the bucket, with its slash, or nothing. */}}
{{- define "vaultwarden.backupFolder" -}}
{{- with .Values.vaultwarden.backup.folder }}{{ . | trimAll "/" }}/{{ end }}
{{- end -}}
