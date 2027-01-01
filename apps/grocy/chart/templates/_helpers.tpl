{{/* SPDX-License-Identifier: Apache-2.0 */}}
{{- define "grocy.labels" -}}
app.kubernetes.io/part-of: grocy
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* "true" when Grocy is on. The switch is apps.grocy.enabled in the site's global.yaml; where that is not set,
     the older grocy.enabled decides, so a site made by 0.9.x stays as it is. The new key wins when both are set. */}}
{{- define "grocy.enabled" -}}
{{- $a := (.Values.apps | default dict).grocy | default dict -}}
{{- if ternary $a.enabled .Values.grocy.enabled (hasKey $a "enabled") }}true{{ end -}}
{{- end -}}

{{/* What must outlive the switch: Argo CD neither prunes it nor deletes it with the Application. */}}
{{- define "grocy.keep" -}}
argocd.argoproj.io/sync-options: Prune=false,Delete=false
{{- end -}}

{{- define "grocy.host" -}}
{{- .Values.grocy.host | default (printf "grocy.%s" (required "global.internalDomain is empty: read your site/values/global.yaml, or set grocy.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{- define "grocy.scheme" -}}
{{- if (.Values.global | default dict).certIssuer }}https{{ else }}http{{ end -}}
{{- end -}}

{{- define "grocy.image" -}}
{{- with (.ctx.Values.global | default dict).imageRegistry }}{{ trimSuffix "/" . }}/{{ end }}{{ .image -}}
{{- end -}}

{{- define "grocy.locked" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end -}}

{{/* The user every Grocy pod runs as: the image's own user, never root. */}}
{{- define "grocy.podSecurity" -}}
runAsNonRoot: true
runAsUser: 1000
runAsGroup: 1000
fsGroup: 1000
fsGroupChangePolicy: OnRootMismatch
seccompProfile: { type: RuntimeDefault }
{{- end -}}

{{/* "true" when the alerts and the probe render. A site that declines observability in global.yaml counts. */}}
{{- define "grocy.monitoring" -}}
{{- $cap := dig "observability" "enabled" true (.Values.capabilities | default dict) -}}
{{- if and .Values.grocy.monitoring.enabled (ne (toString $cap) "false") (not .Values.grocy.restore.rehearsal) }}true{{ end -}}
{{- end -}}

{{/* Where the backups are: the store, the bucket, the folder if there is one, and grocy. */}}
{{- define "grocy.storeEnv" -}}
{{- $b := .Values.grocy.backup -}}
- { name: STORE, value: "{{ trimSuffix "/" $b.endpoint }}/{{ $b.bucket }}/{{ with $b.folder }}{{ . | trimAll "/" }}/{{ end }}grocy" }
{{- end -}}

{{- define "grocy.scriptVolumes" -}}
- name: scripts
  configMap: { name: grocy-scripts }
- name: store-keys
  secret: { secretName: {{ .Values.grocy.backup.credentialsSecret }} }
{{- end -}}
