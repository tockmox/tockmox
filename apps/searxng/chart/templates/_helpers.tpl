{{/* SPDX-License-Identifier: Apache-2.0 */}}
{{- define "searxng.labels" -}}
app.kubernetes.io/part-of: searxng
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* "true" when SearXNG is on. The switch is apps.searxng.enabled in the site's global.yaml; where that is not set,
     the older searxng.enabled decides, so a site made by 0.9.x stays as it is. The new key wins when both are set. */}}
{{- define "searxng.enabled" -}}
{{- $a := (.Values.apps | default dict).searxng | default dict -}}
{{- if ternary $a.enabled .Values.searxng.enabled (hasKey $a "enabled") }}true{{ end -}}
{{- end -}}

{{/* What must outlive the switch: Argo CD neither prunes it nor deletes it with the Application. */}}
{{- define "searxng.keep" -}}
argocd.argoproj.io/sync-options: Prune=false,Delete=false
{{- end -}}

{{- define "searxng.host" -}}
{{- .Values.searxng.host | default (printf "searxng.%s" (required "global.internalDomain is empty: read your site/values/global.yaml, or set searxng.host" (.Values.global | default dict).internalDomain)) -}}
{{- end -}}

{{- define "searxng.scheme" -}}
{{- if (.Values.global | default dict).certIssuer }}https{{ else }}http{{ end -}}
{{- end -}}

{{/* "true" when the alerts and the probe render. A site that declines observability in global.yaml counts. */}}
{{- define "searxng.monitoring" -}}
{{- $cap := dig "observability" "enabled" true (.Values.capabilities | default dict) -}}
{{- if and .Values.searxng.monitoring.enabled (ne (toString $cap) "false") }}true{{ end -}}
{{- end -}}

{{- define "searxng.image" -}}
{{- with (.ctx.Values.global | default dict).imageRegistry }}{{ trimSuffix "/" . }}/{{ end }}{{ .image -}}
{{- end -}}

{{- define "searxng.locked" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end -}}

{{/* The user the SearXNG pod runs as. It keeps no data, so it needs no volume of its own. */}}
{{- define "searxng.podSecurity" -}}
runAsNonRoot: true
runAsUser: {{ .Values.searxng.runAsUser }}
runAsGroup: {{ .Values.searxng.runAsUser }}
seccompProfile: { type: RuntimeDefault }
{{- end -}}
