{{- /*
SPDX-License-Identifier: Apache-2.0

The Tockmox UI's image, one answer for every workload that runs it (the UI, tockmox-actions, the model watcher,
the health watch, the eval runner). tockmoxUi.image, when set, wins and is used exactly as written. Empty, it is
the published image for this chart's version: tockmoxUi.imageRepository at .Chart.Version, through tockmox.image,
so global.imageRegistry mirrors it like every other image the chart names. Both empty: no image (the old
build-your-own behaviour; each caller refuses as it always did).
*/ -}}
{{- define "tockmox-ai.uiImage" -}}
{{- $ui := .Values.tockmoxUi | default dict -}}
{{- if $ui.image -}}
{{- $ui.image -}}
{{- else if $ui.imageRepository -}}
{{- include "tockmox.image" (dict "ctx" . "repo" (printf "%s:%s" $ui.imageRepository .Chart.Version)) -}}
{{- end -}}
{{- end -}}
