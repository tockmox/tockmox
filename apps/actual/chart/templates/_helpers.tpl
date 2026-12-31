{{/* SPDX-License-Identifier: Apache-2.0 */}}
{{- define "actual.labels" -}}
app.kubernetes.io/part-of: actual
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* "true" when Actual is on. The switch is apps.actual.enabled in the site's global.yaml; where that is not set,
     the older actual.enabled decides, so a site made by 0.9.x stays as it is. The new key wins when both are set. */}}
{{- define "actual.enabled" -}}
{{- $a := (.Values.apps | default dict).actual | default dict -}}
{{- if ternary $a.enabled .Values.actual.enabled (hasKey $a "enabled") }}true{{ end -}}
{{- end -}}

{{/* What must outlive the switch: Argo CD neither prunes it nor deletes it with the Application. */}}
{{- define "actual.keep" -}}
argocd.argoproj.io/sync-options: Prune=false,Delete=false
{{- end -}}

{{- define "actual.host" -}}
{{- .Values.actual.host | default (printf "actual.%s" (required "global.internalDomain is empty: read your site/values/global.yaml, or set actual.host and actual.identity.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{- define "actual.identityHost" -}}
{{- .Values.actual.identity.host | default (printf "auth.%s" (required "global.internalDomain is empty: set actual.identity.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{/* "true" when Actual has to be given a private CA. */}}
{{- define "actual.privateCA" -}}
{{- if ne (toString .Values.actual.privateCA) "false" }}true{{ end -}}
{{- end -}}

{{- define "actual.image" -}}
{{- with (.ctx.Values.global | default dict).imageRegistry }}{{ trimSuffix "/" . }}/{{ end }}{{ .image -}}
{{- end -}}

{{- define "actual.locked" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end -}}

{{/* The user every Actual pod runs as: the app image's own user, never root. */}}
{{- define "actual.podSecurity" -}}
runAsNonRoot: true
runAsUser: 1001
runAsGroup: 1001
fsGroup: 1001
fsGroupChangePolicy: OnRootMismatch
seccompProfile: { type: RuntimeDefault }
{{- end -}}

{{/* "true" when the alerts and the probe render. A site that declines observability in global.yaml counts. */}}
{{- define "actual.monitoring" -}}
{{- $cap := dig "observability" "enabled" true (.Values.capabilities | default dict) -}}
{{- if and .Values.actual.monitoring.enabled (ne (toString $cap) "false") (not .Values.actual.restore.rehearsal) }}true{{ end -}}
{{- end -}}

{{/* Where the backups are: the store, the bucket, the folder if there is one, and actual. */}}
{{- define "actual.storeEnv" -}}
{{- $b := .Values.actual.backup -}}
- { name: STORE, value: "{{ trimSuffix "/" $b.endpoint }}/{{ $b.bucket }}/{{ with $b.folder }}{{ . | trimAll "/" }}/{{ end }}actual" }
{{- end -}}

{{- define "actual.scriptVolumes" -}}
- name: scripts
  configMap: { name: actual-scripts }
- name: store-keys
  secret: { secretName: {{ .Values.actual.backup.credentialsSecret }} }
{{- end -}}
