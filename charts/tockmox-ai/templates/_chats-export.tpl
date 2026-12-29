{{- /*
SPDX-License-Identifier: Apache-2.0

WHO MAY READ A BUNDLE THAT LEAVES THE CLUSTER: the one place that decides it. A bundle
holds every chat, every account's password hash and every uploaded file. So the off-site
copy is made only when one of these is true:

  age          modelGateway.chatsExport.encryption.agePublicKey is set. The age program
               encrypts the bundle before it is sent, and only the private key, which is
               never in the cluster, opens it.
  destination  modelGateway.chatsExport.encryption.destinationIsEncrypted is true. The
               site says that the store encrypts what it holds. Nothing here can check
               that.

Neither: the layer does not render. To change the rule, change this template: the job only
carries out the word it returns.

THE COPY IN THE SHIPPED STORE IS NOT ENCRYPTED. That store is in this cluster, beside the
volume the chats already lie on in the clear and the databases' backups, and whoever can
read it can read those. The private key that opens a bundle must not be in the cluster, so
an encrypted copy there could not be restored and read by the weekly check.
*/ -}}
{{- define "tockmox-ai.chatsExport.protection" -}}
{{- $e := .encryption | default dict -}}
{{- $key := $e.agePublicKey | default "" -}}
{{- if hasPrefix "AGE-SECRET-KEY-" (upper $key) -}}
{{- fail "modelGateway.chatsExport.encryption.agePublicKey holds a PRIVATE key. Take it out of the site repository, make a new pair with age-keygen, and set the public key, which starts with age1." -}}
{{- else if and $key (not (or (regexMatch "^age1[02-9ac-hj-np-z]{58}$" $key) (and (regexMatch "^age1pq1[02-9ac-hj-np-z]+$" $key) (eq (len $key) 1959)))) -}}
{{- fail "modelGateway.chatsExport.encryption.agePublicKey is not an age public key. It starts with age1 and has 62 characters, or starts with age1pq1 and has 1959; age-keygen -y prints it from your key file." -}}
{{- else if $key -}}
age
{{- else if eq (toString $e.destinationIsEncrypted) "true" -}}
destination
{{- else -}}
{{- fail "modelGateway.chatsExport.enabled is true, and nothing says how the bundle is protected. Set modelGateway.chatsExport.encryption.agePublicKey, or, only if the destination encrypts what it stores, modelGateway.chatsExport.encryption.destinationIsEncrypted: true." -}}
{{- end -}}
{{- end -}}

{{- /*
The off-site store, checked, as JSON: on, endpoint, host, port, bucket, prefix, region,
secret, caSecret, cidrs, protection, key. `on` is false while no endpoint is named.
*/ -}}
{{- define "tockmox-ai.export.offsite" -}}
{{- $x := (.Values.modelGateway | default dict).chatsExport | default dict -}}
{{- $d := $x.destination | default dict -}}
{{- if not $d.endpoint -}}
{{- range $k := list "bucket" "credentialsSecret" -}}
{{- if index $d $k -}}
{{- fail (printf "modelGateway.chatsExport.destination.%s is set but modelGateway.chatsExport.destination.endpoint is empty, so no copy would leave the cluster." $k) -}}
{{- end -}}
{{- end -}}
{{- dict "on" false | toJson -}}
{{- else -}}
{{- $protection := include "tockmox-ai.chatsExport.protection" $x -}}
{{- range $k := list "bucket" "credentialsSecret" -}}
{{- if not (index $d $k) -}}
{{- fail (printf "modelGateway.chatsExport.destination.endpoint is set but modelGateway.chatsExport.destination.%s is empty." $k) -}}
{{- end -}}
{{- end -}}
{{- $url := urlParse (trimSuffix "/" $d.endpoint) -}}
{{- if or (not (has $url.scheme (list "http" "https"))) (not $url.host) $url.path $url.query $url.userinfo -}}
{{- fail "modelGateway.chatsExport.destination.endpoint must be the address of the store alone, for example https://s3.example.com. The bucket and the prefix have keys of their own." -}}
{{- end -}}
{{- if and (eq $url.scheme "http") (eq $protection "destination") -}}
{{- fail "modelGateway.chatsExport.destination.endpoint is http://, so the bundle would cross the network unencrypted. Use https://, or set modelGateway.chatsExport.encryption.agePublicKey." -}}
{{- end -}}
{{- $host := regexReplaceAll ":[0-9]+$" $url.host "" -}}
{{- if or (hasSuffix ".svc" $host) (hasSuffix ".cluster.local" $host) (not (contains "." $host)) -}}
{{- fail (printf "modelGateway.chatsExport.destination.endpoint names a store inside this cluster (%s). The shipped store already gets a copy (modelGateway.chatsExport.shippedStore): name a store on another machine here." $host) -}}
{{- end -}}
{{- $port := regexFind "[0-9]+$" (regexFind ":[0-9]+$" $url.host) | default (ternary "443" "80" (eq $url.scheme "https")) -}}
{{- dict "on" true "endpoint" (trimSuffix "/" $d.endpoint) "host" $host "port" $port "bucket" $d.bucket
      "prefix" (trimAll "/" ($d.prefix | default "")) "region" ($d.region | default "us-east-1")
      "secret" $d.credentialsSecret "caSecret" ($d.caSecret | default "") "cidrs" ($d.cidrs | default list)
      "protection" $protection "key" (($x.encryption | default dict).agePublicKey | default "") | toJson -}}
{{- end -}}
{{- end -}}

{{- /*
The shipped store, as JSON: on, endpoint, bucket, region, secret, namespace, port, keep,
maxBytes; or on=false and why. It is the store the gateway's database backs up to
(modelGateway.database.backup.objectStore), so one setting names it for both. It counts
only while it is inside this cluster: a copy that leaves needs the protection above.
*/ -}}
{{- define "tockmox-ai.export.shipped" -}}
{{- $s := ((.Values.modelGateway | default dict).chatsExport | default dict).shippedStore | default dict -}}
{{- $b := .Values.modelGateway.database.backup | default dict -}}
{{- $o := $b.objectStore | default dict -}}
{{- $spaces := list -}}
{{- range $n := values .Values.namespaces }}{{- if kindIs "string" $n }}{{- $spaces = append $spaces $n }}{{- end }}{{- end -}}
{{- if eq (toString $s.enabled) "false" -}}
{{- dict "on" false "why" "modelGateway.chatsExport.shippedStore.enabled is false" | toJson -}}
{{- else if or $b.objectStoreName (not $o.create) (not $o.endpoint) -}}
{{- dict "on" false "why" "the databases back up to a store of your own, which this chart does not know" | toJson -}}
{{- else if not (include "tockmox.resilience.endpointProblem" (dict "endpoint" $o.endpoint "namespaces" $spaces)) -}}
{{- dict "on" false "why" "the databases back up to a store outside this cluster, and chats leave the cluster only when the site says how they are protected" | toJson -}}
{{- else -}}
{{- $hostport := regexReplaceAll "/.*$" (regexReplaceAll "^https?://" $o.endpoint "") "" -}}
{{- $host := regexReplaceAll ":[0-9]+$" $hostport "" -}}
{{- $parts := splitList "." $host -}}
{{- dict "on" true "endpoint" (trimSuffix "/" $o.endpoint) "bucket" $o.bucket "region" $o.region "secret" $o.credentialsSecretName
      "namespace" (ternary (index $parts (min 1 (sub (len $parts) 1))) .Values.namespaces.ai (gt (len $parts) 1))
      "port" (regexFind "[0-9]+$" (regexFind ":[0-9]+$" $hostport) | default "80")
      "keep" (int ($s.keepDays | default 7)) "maxBytes" (printf "%d" (mul (int64 ($s.maxBundleMiB | default 500)) 1048576)) | toJson -}}
{{- end -}}
{{- end -}}

{{- define "tockmox-ai.export.securityContext" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: ["ALL"] }
{{- end -}}

{{- define "tockmox-ai.export.tools" -}}
{{- include "tockmox.image" (dict "ctx" . "repo" "alpine/k8s:1.37.4@sha256:cab28545efcaa712d0493994d01040683f625ee4db65aa43c37d8e666a65a887") -}}
{{- end -}}

{{- /* The two scripts every export shares, as keys of a ConfigMap. */ -}}
{{- define "tockmox-ai.export.scripts" -}}
{{- range $file := list "bundle.py" "send.sh" }}
{{ $file }}: |
  {{- $.Files.Get (printf "files/chats-export/%s" $file) | nindent 2 }}
{{- end }}
{{- end -}}

{{- /* The key pair and address of the shipped store, for a step that reads or writes it. */ -}}
{{- define "tockmox-ai.export.shippedEnv" -}}
- { name: SHIPPED_ENDPOINT, value: {{ .endpoint | quote }} }
- { name: SHIPPED_BUCKET, value: {{ .bucket | quote }} }
- { name: SHIPPED_REGION, value: {{ .region | quote }} }
- { name: SHIPPED_KEEP, value: {{ .keep | quote }} }
- name: SHIPPED_KEY_ID
  valueFrom: { secretKeyRef: { name: {{ .secret | quote }}, key: ACCESS_KEY_ID } }
- name: SHIPPED_KEY_SECRET
  valueFrom: { secretKeyRef: { name: {{ .secret | quote }}, key: ACCESS_SECRET_KEY } }
{{- end -}}

{{- /* Step 2: check, compress and encrypt every archive in /work/in. Arguments: ctx, shipped. */ -}}
{{- define "tockmox-ai.export.sealContainer" -}}
{{- $off := include "tockmox-ai.export.offsite" .ctx | fromJson -}}
{{- $in := include "tockmox-ai.export.shipped" .ctx | fromJson -}}
{{- $image := include "tockmox-ai.uiImage" .ctx -}}
{{- if not $image -}}
{{- fail "The export runs its second step in the Tockmox UI's image, and there is none: leave tockmoxUi.imageRepository at its default, or name your build in tockmoxUi.image. The UI itself can stay off." -}}
{{- end -}}
- name: seal
  image: {{ $image }}
  securityContext:
    {{- include "tockmox-ai.export.securityContext" . | nindent 4 }}
  terminationMessagePolicy: FallbackToLogsOnError
  resources:
    requests: { cpu: 50m, memory: 64Mi }
    limits:   { memory: 256Mi }
  env:
    - { name: PROTECTION, value: {{ $off.protection | default "" | quote }} }
    - { name: AGE_PUBLIC_KEY, value: {{ $off.key | default "" | quote }} }
    {{- if and .shipped $in.on }}
    - { name: SHIPPED_KEEP, value: {{ $in.keep | quote }} }
    - { name: SHIPPED_MAX_BYTES, value: {{ $in.maxBytes | quote }} }
    {{- end }}
  command: ["python3", "/scripts/bundle.py", "seal", "/work/in", "/work/out"]
  volumeMounts:
    - { name: scripts, mountPath: /scripts, readOnly: true }
    - { name: work, mountPath: /work }
    - { name: tmp, mountPath: /tmp }
{{- end -}}

{{- /* Step 3: store what step 2 made. Arguments: ctx, shipped. */ -}}
{{- define "tockmox-ai.export.sendContainer" -}}
{{- $off := include "tockmox-ai.export.offsite" .ctx | fromJson -}}
{{- $in := include "tockmox-ai.export.shipped" .ctx | fromJson -}}
{{- $targets := list -}}
{{- if and .shipped $in.on }}{{- $targets = append $targets "shipped" }}{{- end -}}
{{- if $off.on }}{{- $targets = append $targets "offsite" }}{{- end -}}
- name: send
  image: {{ include "tockmox-ai.export.tools" .ctx }}
  securityContext:
    {{- include "tockmox-ai.export.securityContext" . | nindent 4 }}
  terminationMessagePolicy: FallbackToLogsOnError
  resources:
    requests: { cpu: 20m, memory: 32Mi }
    limits:   { memory: 128Mi }
  env:
    - { name: HOME, value: /tmp }
    - { name: WORK, value: /work }
    - { name: TARGETS, value: {{ join " " $targets | quote }} }
    {{- if and .shipped $in.on }}
    {{- include "tockmox-ai.export.shippedEnv" $in | nindent 4 }}
    {{- end }}
    {{- if $off.on }}
    - { name: OFFSITE_ENDPOINT, value: {{ $off.endpoint | quote }} }
    - { name: OFFSITE_BUCKET, value: {{ $off.bucket | quote }} }
    - { name: OFFSITE_PREFIX, value: {{ $off.prefix | quote }} }
    - { name: OFFSITE_REGION, value: {{ $off.region | quote }} }
    {{- if $off.caSecret }}
    - { name: OFFSITE_CA_FILE, value: /ca/ca.crt }
    {{- end }}
    - name: OFFSITE_KEY_ID
      valueFrom: { secretKeyRef: { name: {{ $off.secret | quote }}, key: ACCESS_KEY_ID } }
    - name: OFFSITE_KEY_SECRET
      valueFrom: { secretKeyRef: { name: {{ $off.secret | quote }}, key: ACCESS_SECRET_KEY } }
    {{- end }}
  command: ["sh", "/scripts/send.sh"]
  volumeMounts:
    - { name: scripts, mountPath: /scripts, readOnly: true }
    - { name: work, mountPath: /work }
    - { name: tmp, mountPath: /tmp }
    {{- if $off.caSecret }}
    - { name: ca, mountPath: /ca, readOnly: true }
    {{- end }}
{{- end -}}

{{- /* The volumes of the three steps. Arguments: ctx, scripts (a ConfigMap's name), size. */ -}}
{{- define "tockmox-ai.export.volumes" -}}
{{- $off := include "tockmox-ai.export.offsite" .ctx | fromJson -}}
- name: scripts
  configMap: { name: {{ .scripts }} }
# Every archive and the bundles made from it, for the length of one run.
- name: work
  emptyDir: { sizeLimit: {{ .size | default "11Gi" }} }
- name: tmp
  emptyDir: { sizeLimit: 64Mi }
{{- if $off.caSecret }}
- name: ca
  secret: { secretName: {{ $off.caSecret | quote }}, items: [{ key: ca.crt, path: ca.crt }] }
{{- end }}
{{- end -}}

{{- /* What the job may connect to. Arguments: ctx, shipped, and api: false for a job that never asks the Kubernetes API. */ -}}
{{- define "tockmox-ai.export.egress" -}}
{{- $off := include "tockmox-ai.export.offsite" .ctx | fromJson -}}
{{- $in := include "tockmox-ai.export.shipped" .ctx | fromJson -}}
{{- $v := .ctx.Values -}}
{{ include "tockmox-ai.export.dnsEgress" . }}
{{- if ne (toString .api) "false" }}
# The Kubernetes API, for the exec.
- to:
    - ipBlock: { cidr: {{ $v.global.serviceCIDR }} }
    {{- with $v.global.lanCIDR }}
    - ipBlock: { cidr: {{ . }} }
    {{- end }}
  ports:
    - { port: 443, protocol: TCP }
    - { port: 6443, protocol: TCP }
{{- end }}
{{- if and .shipped $in.on }}
{{ include "tockmox-ai.export.shippedEgress" $in }}
{{- end }}
{{- if $off.on }}
# The off-site store: the ranges the site names, or the internet and no private range.
- to:
    {{- if $off.cidrs }}
    {{- range $off.cidrs }}
    - ipBlock: { cidr: {{ . }} }
    {{- end }}
    {{- else }}
    - ipBlock:
        cidr: 0.0.0.0/0
        except:
          - 10.0.0.0/8
          - 172.16.0.0/12
          - 192.168.0.0/16
          - 100.64.0.0/10
          - 169.254.0.0/16
          - 127.0.0.0/8
    {{- end }}
  ports:
    - { port: {{ $off.port }}, protocol: TCP }
{{- end }}
{{- end -}}

{{- define "tockmox-ai.export.dnsEgress" -}}
- to:
    - namespaceSelector:
        matchLabels: { kubernetes.io/metadata.name: kube-system }
  ports:
    - { port: 53, protocol: UDP }
    - { port: 53, protocol: TCP }
{{- end -}}

{{- define "tockmox-ai.export.shippedEgress" -}}
# The shipped store.
- to:
    - namespaceSelector:
        matchLabels: { kubernetes.io/metadata.name: {{ .namespace }} }
  ports:
    - { port: {{ .port }}, protocol: TCP }
{{- end -}}

{{- /*
One alert for a night with no copy. Arguments: ctx, alert, cronjob, hours, what, and section, the heading in the backup page. Two arms:
the last success is too old, or there has never been one and the CronJob is older than
that. A run that fails, one that is suspended and one that never starts all end here.
*/ -}}
{{- define "tockmox-ai.export.overdueRule" -}}
{{- $ns := .ctx.Values.namespaces.ai -}}
{{- $sel := printf "{namespace=%q, cronjob=%q}" $ns .cronjob -}}
- alert: {{ .alert }}
  expr: >-
    (time() - max by (namespace, cronjob) (kube_cronjob_status_last_successful_time{{ $sel }})) > {{ mul .hours 3600 }}
    or
    (
      (time() - max by (namespace, cronjob) (kube_cronjob_created{{ $sel }})) > {{ mul .hours 3600 }}
      unless on (namespace, cronjob)
      kube_cronjob_status_last_successful_time{{ $sel }}
    )
  for: 15m
  labels:
    severity: warning
  annotations:
    summary: "No complete backup of the {{ .what }} in {{ .hours }} hours"
    description: >-
      The job {{ $ns }}/{{ .cronjob }} has not succeeded for more than {{ .hours }} hours.
      It succeeds only when every destination has its copy. Read why with
      `kubectl -n {{ $ns }} logs -l app.kubernetes.io/name={{ .cronjob }} --all-containers --tail=20`,
      then docs/operations/backup-restore.md, "{{ .section | default "The nightly backup of the chats" }}".
{{- end -}}
