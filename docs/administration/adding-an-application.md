---
okf_version: "0.2"
type: HowTo
title: "Adding an application"
description: "Add your own application to Tockmox, with a database, a web address, single sign-on, metrics and alerts."
tags: [administration, applications, gitops]
status: stable
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Adding an application ... the full wiring, worked end to end

This page adds your own application to Tockmox, with a database, a web address, single sign-on, metrics and alerts.
The worked example is [Miniflux](https://miniflux.app), a small feed reader. Use your own names where it says `news` and `miniflux`.

If the application is already listed in [the applications list](../../apps/README.md), turn it on instead of adding it.

> **Only admins should add applications, and only ones they trust.** Argo CD
> applies whatever is in `apps/` with full access to the cluster. A manifest
> there can read any Secret, change Tockmox itself, or run a container with
> control of a node. The policy layer refuses two of the widest grants (binding
> `cluster-admin`, and a role with every permission), and that is not a fence
> around an application. Read a manifest or chart before you add it, and limit
> who can change `main`: on the built-in forge that takes an approval from the
> admin group, and on your own forge it is whoever you let push or merge.

## Choose

| You want | Follow |
|---|---|
| An application that runs on your cluster | The steps below. **Recommended** |
| Only a launch tile for something that already runs elsewhere | [Card-only applications](#variant-card-only-applications) |

## Add it

You put files in your **site repository**, under `apps/`. Nothing here changes the Tockmox charts.

1. Add the [namespace and network policy](#1-namespace--network-policy).
2. Add the [database and its backups](#2-a-managed-database-cnpg-with-backups-from-day-one), if the application needs one.
3. Add the [application](#3-the-application-consuming-everything-by-reference) and seal its secrets ([secrets](secrets.md#sealing-one)).
4. Add the [web address](#4-the-way-in--ingress--dns), and add the name to your LAN DNS.
5. Register [single sign-on](#5-single-sign-on). **Choose who may open it:** bind a group, or everyone who can sign in can open it.
6. Add [metrics](#6-metrics--a-dashboard), for the application and for its database, and [alerts](#7-alerts). Skip both if your site declines observability.
7. Send the change to `main`: `git push` on your own forge, or an approved pull request on the built-in forge ([changing your site](site-forge.md#changing-your-site)).

**Success condition:** every row of [the checklist](#the-checklist) passes, and an hour later the console's Status page shows no warning that names your application or its database.

| What you see | Why | What to do |
|---|---|---|
| `site-apps` will not sync: "could not find monitoring.coreos.com/ServiceMonitor", or `PodMonitor` or `PrometheusRule` | Your site declines observability | Remove all three objects, and `METRICS_COLLECTOR` |
| Status says the database "has no Prometheus scrape target" | It has no PodMonitor, or one with another name | Add the PodMonitor of [step 6](#6-metrics--a-dashboard), with the database's own name |
| Every sign-in to the application is rejected | The provider has no grant types | Add `authorization_code` and `refresh_token` |
| The blueprint shows `error` in Authentik | A binding has no group, for example | Use `!KeyOf` for the group, as in [step 5](#5-single-sign-on) |
| Status says the application "is open to every signed-in user" | No group is bound | Bind the groups, or say that you want it open ([step 5](#5-single-sign-on)) |
| A tile is hidden but the address still opens | Hiding a tile protects nothing | Put forward-auth in front of the address |

To take it out again, see [removing an application](removing-an-application.md).

**Next:** [backup and restore](../operations/backup-restore.md), because a backup you never restored is untested.

## 0. The rules that keep upgrades free

Before 1.0 the only promise is the
[values contract](values-contract.md#before-10-there-is-no-downstream-abi): the
service names, Secret shapes and endpoints below are the supported wiring today,
not a frozen interface.

- Namespace: pick your own (`news` here). The `tockmox-` prefix is reserved.
- Reference platform services by their documented names
  (`tockmox-garage.tockmox-platform.svc`, `auth.<internalDomain>`); never patch
  platform objects from your app. Every component in a layer lands in THAT
  LAYER'S namespace, not in the namespace its upstream project conventionally
  uses ... so it is `tockmox-platform`, never `garage` or `cert-manager`. If you
  installed a layer somewhere other than the default, substitute accordingly.
- Secrets are operator-created (sealed in your site repo), never plaintext
  in manifests.
- Pin every image as `tag@sha256:digest`. Take the digest from the registry, so
  a tag that is pushed again cannot change what runs. Run
  `docker buildx imagetools inspect <image>:<tag>` to read it.
- Before you set `runAsUser` and `containerPort`, read the image's user and its
  exposed ports (`docker image inspect <image>@sha256:<digest>` shows
  `Config.User` and `Config.ExposedPorts`). A non-root process cannot bind a port
  below 1024.
- Check the upstream project is still maintained: a release in the last year,
  and no open security advisory on the version you pin. An image nobody updates
  gets no fixes.

## 1. Namespace + network policy

Site namespaces get NO policy from Tockmox ... bring your own, using the same
recipe the guarded namespaces use (default deny for incoming and outgoing
traffic, then explicit allows). Allow only what the application needs. A bare
egress deny also cuts DNS and the pod's own namespace, so the DNS and database
allows below are part of the deny, not extras:

```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: news
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: default-deny-ingress, namespace: news }
spec: { podSelector: {}, policyTypes: [Ingress] }
---
# intra-namespace (app -> its database)
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-intra-namespace, namespace: news }
spec:
  podSelector: {}
  policyTypes: [Ingress]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: news }
---
# Traefik -> the UI (Traefik lives in the platform namespace)
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-from-traefik, namespace: news }
spec:
  podSelector: {}
  policyTypes: [Ingress]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: tockmox-platform }
          podSelector:
            matchLabels: { app.kubernetes.io/name: traefik }
---
# Prometheus -> /metrics
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-prometheus-scrape, namespace: news }
spec:
  podSelector: {}
  policyTypes: [Ingress]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: tockmox-monitoring }
          podSelector:
            matchLabels: { app.kubernetes.io/name: prometheus }
---
# CNPG operator -> every database pod in this namespace (skip if no database).
# Not one database by name: a restored copy has a name of its own.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-cnpg-operator, namespace: news }
spec:
  podSelector:
    matchLabels: { cnpg.io/podRole: instance }
  policyTypes: [Ingress]
  ingress:
    - from:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: tockmox-platform }
      ports:
        - { protocol: TCP, port: 8000 }
        - { protocol: TCP, port: 5432 }
---
# Outgoing traffic is denied for every pod in the namespace. The allows below
# are the only ways out. Add one only if the application needs it.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: default-deny-egress, namespace: news }
spec: { podSelector: {}, policyTypes: [Egress] }
---
# DNS, to the cluster's resolver. Every pod needs it.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-egress-dns, namespace: news }
spec:
  podSelector: {}
  policyTypes: [Egress]
  egress:
    - to:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: kube-system }
          podSelector:
            matchLabels: { k8s-app: kube-dns }
      ports:
        - { protocol: UDP, port: 53 }
        - { protocol: TCP, port: 53 }
---
# Sign-in. The application fetches the sign-in server's discovery document through
# Traefik. Keep this only if the application uses single sign-on. The rule names
# Traefik's pods and their own ports, 8000 and 8443: the Service's 80 and 443 are
# already translated when the rule is checked, so a rule on 80 and 443, or on the
# load balancer's address, blocks the sign-in.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-egress-sign-in, namespace: news }
spec:
  podSelector:
    matchLabels: { app.kubernetes.io/name: miniflux }
  policyTypes: [Egress]
  egress:
    - to:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: tockmox-platform }
          podSelector:
            matchLabels: { app.kubernetes.io/name: traefik }
      ports:
        - { protocol: TCP, port: 8000 }
        - { protocol: TCP, port: 8443 }
---
# The internet, on the web ports only. This example reads news feeds, so it needs
# it. Leave it out for an application that does not. Fill in the except list with
# your own ranges, or this rule opens your network too. The cluster refuses the
# rule until you do.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-egress-internet, namespace: news }
spec:
  podSelector:
    matchLabels: { app.kubernetes.io/name: miniflux }
  policyTypes: [Egress]
  egress:
    - to:
        - ipBlock:
            cidr: 0.0.0.0/0
            except: ["<your LAN range>", "<your pod range>", "<your service range>"]
      ports:
        - { protocol: TCP, port: 80 }
        - { protocol: TCP, port: 443 }
---
# The application to its database. Keep this only for an application that has
# one. The database's ingress side is already open to the namespace by
# allow-intra-namespace.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-egress-database-link, namespace: news }
spec:
  podSelector:
    matchLabels: { app.kubernetes.io/name: miniflux }
  policyTypes: [Egress]
  egress:
    - to:
        - podSelector:
            matchLabels: { cnpg.io/podRole: instance }
      ports:
        - { protocol: TCP, port: 5432 }
---
# The database's own pods, which need two things: the Kubernetes API (the
# instance manager talks to it) and the object store for WAL and backups. Keep
# this only for an application with a database. Replace the example address with
# the address of your API server.
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata: { name: allow-egress-database, namespace: news }
spec:
  # Every database pod, also the ones that create or restore a database: those
  # carry no cnpg.io/podRole label.
  podSelector:
    matchExpressions:
      - { key: cnpg.io/cluster, operator: Exists }
  policyTypes: [Egress]
  egress:
    - to:
        - ipBlock: { cidr: 192.0.2.10/32 }   # your API server
      ports:
        - { protocol: TCP, port: 443 }
        - { protocol: TCP, port: 6443 }
    - to:
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: tockmox-platform }
          podSelector:
            matchLabels: { app.kubernetes.io/name: tockmox-garage }
      ports:
        - { protocol: TCP, port: 3900 }
```

## 2. A managed database (CNPG), with backups from day one

The platform ships the CloudNativePG operator; a database is one CR. Wire
backups in the same commit ... see
[backup-restore](../operations/backup-restore.md) for the ObjectStore CR and
where the S3 credentials come from.

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata: { name: miniflux-db, namespace: news }
spec:
  instances: 1              # 3 on a multi-node cluster
  storage: { size: 2Gi }
  bootstrap:
    initdb: { database: miniflux, owner: miniflux }
  plugins:
    - name: barman-cloud.cloudnative-pg.io
      enabled: true
      isWALArchiver: true
      parameters: { barmanObjectName: miniflux-db-store }
---
apiVersion: postgresql.cnpg.io/v1
kind: ScheduledBackup
metadata: { name: miniflux-db-nightly, namespace: news }
spec:
  schedule: "0 0 3 * * *"
  immediate: true           # one backup now, so you learn at once whether it works
  backupOwnerReference: self
  cluster: { name: miniflux-db }
  method: plugin
  pluginConfiguration: { name: barman-cloud.cloudnative-pg.io }
```

**One instance blocks a node drain.** With `instances: 1` there is no second pod
to move to, so a drain of the database's node waits on that pod. Run three
instances on a multi-node cluster. On a single node, open a maintenance window
for the drain with `nodeMaintenanceWindow` in the `Cluster` spec, and close it
afterwards.

**Let the namespace reach the backup store.** The shipped object store refuses a
namespace it was not told about. The database then runs and reads healthy while
nothing is backed up. Name yours in both files:

**SITE REPO**

```yaml
# site/values/platform.yaml ... copies the store's credentials to your namespace
garage:
  credentialsNamespaces: [tockmox-ai, tockmox-authentik, news]
```

```yaml
# site/values/policy.yaml ... lets your namespace connect to the store
platformNetpol:
  extraS3ClientNamespaces: [news]
```

- A list here replaces the shipped one, so keep the entries that are already there.
- The namespace must exist before the platform layer syncs the first list. On a
  new install, use `garage.createCredentialsNamespaces` as well; the comment on it
  in the platform chart's values says how.
- If you sealed a key of your own instead of using the shipped credentials, skip
  the first list. **You still need the second.**

**Success condition.** The `ContinuousArchiving` condition on the `Cluster` reads
`True`, and an on-demand `Backup` completes. A healthy `Cluster` proves neither.

**The first backup can fail.** `immediate: true` starts a backup as soon as the
`ScheduledBackup` exists. If the backup key has not reached the namespace yet,
that backup fails, and the nightly one is the next try. Look at the first
`Backup` object:

```sh
kubectl get backups.postgresql.cnpg.io -n news
```

If it shows `phase: failed`, apply one more `Backup`, once the key is in place:

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Backup
metadata: { name: miniflux-db-retry, namespace: news }
spec:
  cluster: { name: miniflux-db }
  method: plugin
  pluginConfiguration: { name: barman-cloud.cloudnative-pg.io }
```

CNPG mints `miniflux-db-app` with a ready-made connection `uri` key ... your
app never sees a hand-managed database password.

### If the application keeps its data in SQLite

Skip the `Cluster` and the `ScheduledBackup`. The example here is an application
called `notes`, with its database file on the claim `notes-data`.

Run one replica, `replicas: 1`, with `strategy: { type: Recreate }`. The claim is
`ReadWriteOnce`, so two pods cannot both mount it. `Recreate` stops the old pod
before the new one starts. Give the copies a claim of their own, `notes-backup`,
sized for several days of copies.

The backup job copies the file with SQLite's online backup, which is safe while
the application writes, and then checks the copy. The job mounts the application's
claim, so it must run on the same node as the application's pod. The
`podAffinity` below keeps it there.

```yaml
apiVersion: batch/v1
kind: CronJob
metadata: { name: notes-sqlite-backup, namespace: notes }
spec:
  schedule: "30 3 * * *"
  concurrencyPolicy: Forbid
  jobTemplate:
    spec:
      backoffLimit: 2
      template:
        spec:
          restartPolicy: Never
          affinity:
            podAffinity:
              requiredDuringSchedulingIgnoredDuringExecution:
                - topologyKey: kubernetes.io/hostname
                  labelSelector:
                    matchLabels: { app.kubernetes.io/name: notes }
          containers:
            - name: backup
              image: "<sqlite-image>@sha256:<digest>"   # an image with the sqlite3 command
              command:
                - sh
                - -c
                - |
                  set -e
                  out="/backup/notes-$(date +%Y%m%d%H%M).db"
                  sqlite3 /data/notes.db ".backup $out"
                  sqlite3 "$out" "PRAGMA integrity_check;" | grep -qx ok
              volumeMounts:
                - { name: data, mountPath: /data }
                - { name: backup, mountPath: /backup }
          volumes:
            - name: data
              persistentVolumeClaim: { claimName: notes-data }
            - name: backup
              persistentVolumeClaim: { claimName: notes-backup }
```

The last line of the script fails the job unless `PRAGMA integrity_check` returns
`ok`, so a bad copy shows as a failed run. If the application's pod is not running
when the job starts, the job pod stays `Pending` until the two share a node.

## 3. The application, consuming everything by reference

```yaml
apiVersion: apps/v1
kind: Deployment
metadata: { name: miniflux, namespace: news }
spec:
  replicas: 1
  selector: { matchLabels: { app.kubernetes.io/name: miniflux } }
  template:
    metadata: { labels: { app.kubernetes.io/name: miniflux } }
    spec:
      enableServiceLinks: false   # no service variables in the environment
      securityContext:
        runAsNonRoot: true
        runAsUser: 65534          # read from the image's user, not assumed
        seccompProfile: { type: RuntimeDefault }
      containers:
        - name: miniflux
          image: miniflux/miniflux:2.3.3@sha256:<digest>
          securityContext:
            allowPrivilegeEscalation: false
            capabilities: { drop: [ALL] }
            readOnlyRootFilesystem: true
          resources:                # example values; measure your own
            requests: { cpu: 50m, memory: 64Mi }
            limits: { cpu: 500m, memory: 256Mi }
          # 8080, not 80: a non-root process cannot bind below 1024. The Service maps 80 to it.
          ports: [{ name: http, containerPort: 8080 }]
          env:
            - name: DATABASE_URL
              valueFrom: { secretKeyRef: { name: miniflux-db-app, key: uri } }
            - { name: RUN_MIGRATIONS, value: "1" }
            - { name: BASE_URL, value: "https://news.int.example.com/" }
            # local break-glass admin, from a secret you sealed
            - { name: CREATE_ADMIN, value: "1" }
            - name: ADMIN_USERNAME
              valueFrom: { secretKeyRef: { name: miniflux-oauth, key: admin-username } }
            - name: ADMIN_PASSWORD
              valueFrom: { secretKeyRef: { name: miniflux-oauth, key: admin-password } }
            # single sign-on (section 5)
            - { name: OAUTH2_PROVIDER, value: "oidc" }
            - { name: OAUTH2_CLIENT_ID, value: "tockmox-miniflux" }
            - name: OAUTH2_CLIENT_SECRET
              valueFrom: { secretKeyRef: { name: miniflux-oauth, key: client-secret } }
            - { name: OAUTH2_OIDC_DISCOVERY_ENDPOINT, value: "https://auth.int.example.com/application/o/tockmox-miniflux/" }
            - { name: OAUTH2_REDIRECT_URL, value: "https://news.int.example.com/oauth2/oidc/callback" }
            - { name: OAUTH2_USER_CREATION, value: "1" }
            # trust the certificate of the sign-in address (section 4)
            - { name: SSL_CERT_FILE, value: /etc/tockmox/ca/ca.crt }
            # metrics (section 6)
            - { name: METRICS_COLLECTOR, value: "1" }
            - { name: METRICS_ALLOWED_NETWORKS, value: "10.42.0.0/16" }
            # the site CA, from the certificate of section 4
            - { name: SSL_CERT_FILE, value: /etc/tockmox/ca/ca.crt }
          readinessProbe:
            httpGet: { path: /healthcheck, port: http }
          volumeMounts:
            - { name: tockmox-ca, mountPath: /etc/tockmox/ca, readOnly: true }
      volumes:
        - name: tockmox-ca          # from the certificate of section 4
          secret:
            secretName: miniflux-tls
            items: [{ key: ca.crt, path: ca.crt }]
---
apiVersion: v1
kind: Service
metadata:
  name: miniflux
  namespace: news
  labels: { app.kubernetes.io/name: miniflux }
spec:
  selector: { app.kubernetes.io/name: miniflux }
  ports: [{ name: http, port: 80, targetPort: http }]
```

**Open the first-run page at once.** As soon as the address works (section 4),
open it yourself, before anyone else does. Some applications hand the admin
account to the first visitor to their first-run page. If yours does, sign in
first and claim the account, or close the page. The example sets `CREATE_ADMIN`
above, so its admin comes from your sealed secret and not from the first visitor.

## 4. The way in ... Ingress + DNS

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: miniflux
  namespace: news
  annotations:
    cert-manager.io/cluster-issuer: tockmox-ca   # your global.certIssuer
spec:
  tls:
    - hosts: [news.int.example.com]
      secretName: miniflux-tls
  rules:
    - host: news.int.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend: { service: { name: miniflux, port: { number: 80 } } }
```

No `ingressClassName` ... the shipped Traefik is the cluster default. Add
`news.<internalDomain>` to your LAN DNS (it must resolve from workstations
AND from inside the cluster; the OIDC discovery fetch is server-side).
The annotation and the `tls` block get a certificate from `tockmox-ca`, as the
shipped addresses do. The application waits until that certificate exists. It
also has to trust it, because it asks the sign-in service itself: that is what
`SSL_CERT_FILE` does for a Go program such as Miniflux
([other languages](tls-and-trust.md#trust-inside-the-cluster)).

**Two sites differ.** With an issuer whose certificates computers trust already, such
as Let's Encrypt, leave out `SSL_CERT_FILE`, `volumeMounts` and `volumes`. With
`global.certIssuer` empty, leave those out too, with the annotation and the `tls`
block, and write `http` in every address on this page.

## 5. Single sign-on

Two ways to register the app with Authentik. Same result; pick by taste.

**Quick (admin UI or API):** Authentik admin interface ->
Applications -> Providers -> create an OAuth2/OpenID provider:
confidential client, client ID `tockmox-miniflux`, your generated client
secret, redirect URI `https://news.<internalDomain>/oauth2/oidc/callback`,
the default authorization + invalidation flows, the self-signed signing key,
the openid/email/profile scope mappings ... **and explicit grant types
`authorization_code` + `refresh_token`** (a provider created without them
rejects every login). Then create an Application wrapping the provider.

**Declarative (blueprint in your site repo):** ship a ConfigMap in the identity
namespace. This one is complete. It registers the application, gives it a tile,
and lets the members of `tockmox-admins` and `tockmox-users` open it:

```yaml
apiVersion: v1
kind: ConfigMap
metadata: { name: miniflux-sso-blueprint, namespace: tockmox-authentik }
data:
  miniflux.yaml: |
    version: 1
    metadata:
      name: site-app-miniflux
    entries:
      - model: authentik_providers_oauth2.oauth2provider
        state: present
        id: provider-miniflux
        identifiers:
          name: tockmox-miniflux
        attrs:
          client_type: confidential
          client_id: tockmox-miniflux
          client_secret: !Env MINIFLUX_CLIENT_SECRET
          grant_types:              # leave these out and every sign-in is rejected
            - authorization_code
            - refresh_token
          authorization_flow: !Find [authentik_flows.flow, [slug, default-provider-authorization-implicit-consent]]
          invalidation_flow: !Find [authentik_flows.flow, [slug, default-provider-invalidation-flow]]
          signing_key: !Find [authentik_crypto.certificatekeypair, [name, authentik Self-signed Certificate]]
          property_mappings:
            - !Find [authentik_providers_oauth2.scopemapping, [managed, goauthentik.io/providers/oauth2/scope-openid]]
            - !Find [authentik_providers_oauth2.scopemapping, [managed, goauthentik.io/providers/oauth2/scope-email]]
            - !Find [authentik_providers_oauth2.scopemapping, [managed, goauthentik.io/providers/oauth2/scope-profile]]
          redirect_uris:
            - matching_mode: strict
              url: "https://news.int.example.com/oauth2/oidc/callback"
      - model: authentik_core.application
        state: present
        id: app-miniflux
        identifiers:
          slug: tockmox-miniflux
        attrs:
          name: Miniflux
          provider: !KeyOf provider-miniflux
          meta_launch_url: "https://news.int.example.com"
          meta_description: "Feed reader"
          meta_icon: "https://news.int.example.com/icon/tile/icon-192.png"
          group: "Apps"             # a heading on the dashboard; it grants nothing
          open_in_new_tab: true
      # Who may open it: one group entry and one binding for each group.
      - model: authentik_core.group
        state: present
        id: group-admin-miniflux
        identifiers:
          name: tockmox-admins
        attrs:
          is_superuser: false
      - model: authentik_policies.policybinding
        state: present
        identifiers:
          target: !KeyOf app-miniflux
          group: !KeyOf group-admin-miniflux
        attrs:
          order: 0
          enabled: true
      - model: authentik_core.group
        state: present
        id: group-user-miniflux
        identifiers:
          name: tockmox-users
        attrs:
          is_superuser: false
      - model: authentik_policies.policybinding
        state: present
        identifiers:
          target: !KeyOf app-miniflux
          group: !KeyOf group-user-miniflux
        attrs:
          order: 1
          enabled: true
```

The picture on the tile is the one Miniflux serves itself, so nothing is fetched
from the internet. For another application, use the address of its own icon, or
leave `meta_icon` out.

Add your key (`MINIFLUX_CLIENT_SECRET`) to the `tockmox-sso` Secret so `!Env`
resolves, and add your ConfigMap to the identity chart's blueprint list in site
values ... **lists replace rather than merge in Helm, so restate the shipped
entry**:

```yaml
# site/values/identity.yaml
authentik:
  blueprints:
    configMaps:
      - tockmox-sso-blueprints   # restate the shipped one
      - miniflux-sso-blueprint   # yours
```

Restart the Authentik worker after adding the Secret key (envFrom is read at
pod start), and check Blueprints in the admin UI shows yours `successful`.

**Choose who may open it, either way.** An application with no group bound to it
is open to everyone: any person who can sign in to your site can open it,
including one who is in neither group. The console's Status page warns about it
until you decide.

| You want | Do this |
|---|---|
| Admins and users | Keep both bindings above |
| Admins only | Set the second binding's `state` to `absent`. Keep the entry, so a binding an earlier version made is removed |
| Everyone who can sign in | Set both bindings' `state` to `absent`, and name the application in `sso.access.everyone`, below. The warning then stops, because you said so |

```yaml
# site/values/identity.yaml ... only for an application you want open to everyone
sso:
  access:
    everyone:
      - tockmox-miniflux         # its slug in Authentik
```

Naming it there opens nothing by itself
([identity](identity.md#applications-open-to-every-signed-in-user)). If you
registered the application in the admin interface, bind the groups under its
**Policy / Group / User Bindings** tab.

Users need no per-app setup: anyone in `tockmox-admins` or `tockmox-users`
signs in; `OAUTH2_USER_CREATION=1` provisions their Miniflux account on
first login.

## 6. Metrics + a dashboard

**Skip this section if your site declines observability**
(`profiles/observability-off.yaml`). That cluster has no ServiceMonitor or
PodMonitor kind, and either one in `apps/` stops `site-apps` from syncing with
"could not find monitoring.coreos.com/ServiceMonitor" (seen on the 0.7.1-rc2
gate). Leave both objects out, and `METRICS_COLLECTOR` with them if nothing will
scrape it. Nothing warns about the database then: the alert below is part of
observability too.

Prometheus discovers any ServiceMonitor and any PodMonitor in any namespace
(deliberate):

```yaml
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: miniflux
  namespace: news
  labels: { app.kubernetes.io/name: miniflux }
spec:
  selector:
    matchLabels: { app.kubernetes.io/name: miniflux }
  endpoints:
    - { port: http, path: /metrics, interval: 30s }
---
# The database (skip if no database). THE NAME MUST BE THE CLUSTER'S NAME.
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: miniflux-db
  namespace: news
  labels: { app.kubernetes.io/name: miniflux }
spec:
  selector:
    matchLabels: { cnpg.io/cluster: miniflux-db, cnpg.io/podRole: instance }
  podMetricsEndpoints:
    - { port: metrics }
```

**Each database needs its own PodMonitor, named after its `Cluster`.** Without
it the database runs and reads healthy while nobody watches it, and after half an
hour `TockmoxCNPGScrapeTargetAbsent` says so. The `allow-prometheus-scrape`
policy of [step 1](#1-namespace--network-policy) already lets Prometheus in: it
covers every pod in the namespace, on every port.

Both targets appear in Prometheus within a scrape interval. For a dashboard, use
the documented extension point: any ConfigMap labelled
`grafana_dashboard: "1"` in any namespace is discovered by Grafana.

## 7. Alerts

A PrometheusRule in your namespace joins the same discovery:

```yaml
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: miniflux
  namespace: news
  labels: { prometheus: kube-prometheus-stack, role: alert-rules }
spec:
  groups:
    - name: miniflux
      rules:
        - alert: MinifluxDown
          expr: absent(up{job="miniflux"} == 1)
          for: 10m
          labels: { severity: warning }
          annotations:
            summary: "Miniflux target has disappeared"
```

## Variant: card-only applications

Not everything you want in the Authentik library speaks OIDC. A static site,
an appliance UI, a wiki you have not wired up yet ... any of these can still
get a launch tile: create an Application **without a provider**. It renders
as a card with a launch URL and nothing else.

Visibility is controlled per-card by binding a group to the Application.
Bound to `tockmox-admins`, the card appears only for admins; unbound, it
appears for everyone, and the console's Status page lists it under **Open
applications** unless you name it in `sso.access.everyone`. Declaratively,
for admins only:

```yaml
- model: authentik_core.application
  state: present
  id: app-admin-docs
  identifiers:
    slug: admin-docs
  attrs:
    name: Admin Documentation
    meta_launch_url: "https://admin-docs.int.example.com/"
- model: authentik_core.group
  state: present
  id: group-admin-admin-docs
  identifiers:
    name: tockmox-admins
  attrs:
    is_superuser: false
- model: authentik_policies.policybinding
  state: present
  identifiers:
    target: !KeyOf app-admin-docs
    group: !KeyOf group-admin-admin-docs
  attrs:
    order: 0
    enabled: true
```

This is the shipped blueprints' shape. The group is restated in the same
blueprint and bound with `!KeyOf`, not `!Find`: a `!Find` resolves against
whatever exists when the blueprint applies, and on a first boot that can be
nothing ... a binding with no group puts the blueprint in `error`, and one
blueprint in `error` poisons discovery for all of them. The binding is
identified by application and group, never by `order`, which would match and
rewrite whatever else sits at that order. `tools/check-sso-bindings.sh` holds
the shipped set to these rules.

Two things to know. Group-membership changes take up to the policy-cache
TTL to show in the library; force it with
`POST /api/v3/policies/all/cache_clear/` if you need it now. And **hiding
the card does not protect the destination** ... the target is exactly as
reachable as its own authentication makes it. For a card-only app that
must actually be restricted, put forward-auth in front of its hostname; a
provider-less Application is a menu entry, not a lock.

## The checklist

| Wiring | Mechanism | Proof |
|---|---|---|
| Namespace + netpol | your manifests, deny-by-default recipe | app reachable ONLY via Traefik |
| Database | CNPG `Cluster` CR | `miniflux-db-app` secret; cluster `healthy` |
| Backups | `ObjectStore` + `plugins:` + `ScheduledBackup`, and the namespace in both lists of section 2 | `ContinuousArchiving` is `True`; on-demand `Backup` completes; objects in the bucket |
| Ingress | plain Ingress, default class | hostname serves through Traefik |
| SSO | Authentik provider + app (UI or blueprint) | group member signs in, account auto-created |
| Who may open it | a group binding, or the slug in `sso.access.everyone` | the application is not under **Open applications** on Status within ten minutes, or is there without a warning |
| Metrics | ServiceMonitor, and a PodMonitor with the database's name | both targets `up` in Prometheus |
| Alerts | PrometheusRule | rule visible in Prometheus |
| Dashboard | labelled ConfigMap | appears in Grafana |
| Egress | `default-deny-egress`, then only the allows the application needs | a test pod cannot reach an address outside the allows; the application still signs in and reaches its database |
| Node drain | three instances, or a `nodeMaintenanceWindow` for the drain | you know whether a drain of the database's node waits on the database |
| First backup | `immediate: true` on the ScheduledBackup | the first `Backup` completes; if it failed, the retry `Backup` completes |
| SQLite backup (SQLite only) | one replica, `Recreate`, and the `CronJob` | the last run completes, and its copy passes `PRAGMA integrity_check` |
| Pod hardening | `enableServiceLinks: false`, requests and limits, a port above 1024 | the pod runs with the values set, and its environment has no service variables |
| First-run page | open it at once; claim the admin or close the page | a visitor who was not you cannot make themselves the admin |
| Restore proven | a test `Cluster` recovered from the bucket, as in [backup-restore](../operations/backup-restore.md) | the recovered `Cluster` reaches `healthy`, and a row count matches the source |

## Proof and what changes next

**How far this page is proven.** The Miniflux app it builds ran on two release
candidates' lab installs, and its database is what the CNPG backup-health alert
rule was written against. A static test keeps the database, its PodMonitor, the
network policies and the blueprint in step. The PodMonitor, the group
bindings, the egress policies, the drain note and the SQLite job as printed here
have not been applied to a cluster yet. The page itself
is not in the executed-docs harness, so an edit to it is not re-run as written; treat each step as a worked example
and check its success condition on your own cluster.

**How you add your own applications will change in 0.10.0.** They will get a
place of their own, apart from the platform. An application you add now will
need one documented step to move.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.1 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
