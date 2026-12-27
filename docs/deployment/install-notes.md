---
okf_version: "0.2"
type: Reference
title: "Why the installation works this way"
description: "The reasons behind the installation steps: the site repository, the credentials, the network rules, what is normal in the first hour, and what was measured."
tags: [deployment, installation, explanation, sealed-secrets, forge]
status: stable
generated:
  by: hand
  at: 2026-12-23
tockmox:
  classification: public
  audience: [operator]
---

# Why the installation works this way

[Install Tockmox](install.md) gives the steps. This page gives the reasons, the less common choices and what was measured. You do not need it to finish the installation.

## The values you set once

`kubectl --context=` with an empty value does not fail. It uses your current context. So each command starts with a line that stops it when `KUBE_CONTEXT` is empty:

```
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
```

`SITE_REPO_URL` is set once for a similar reason. ArgoCD compares the address letter by letter, and typing it three times is three chances to type it differently.

[Day-2 operations](../operations/day-2.md#before-you-begin), [troubleshooting](../operations/troubleshooting.md) and [backup and restore](../operations/backup-restore.md) use the same names.

## Two repositories

Every part of Tockmox reads two sources. Source 1 is the Tockmox repository, with the charts. Source 2 is your site repository, with your settings. ArgoCD combines them, so an upgrade cannot overwrite your settings. See [three repositories, not one](../architecture.md#three-repositories-not-one).

**When source 1 cannot be read,** nothing fails until the end. The check in step 1b only warns, because it cannot tell a missing repository from one that is kept offline on purpose. Then all nine layers say:

```
ComparisonError: Failed to load target state: failed to generate manifest for
source 1 of 2: rpc error: code = Unknown desc = failed to list refs:
authentication required: Repository not found.
```

`source 1 of 2` is the useful part. A release name that does not exist gives the same message, so the fix is the address or the release and never a password. `root`, `site-apps` and `site-secrets` read only your own repository, so they are not affected.

## What the installer writes

```
tockmox-site/
├── README.md
├── .gitignore
├── bootstrap/
│   ├── root.yaml            the only file you apply by hand
│   └── applications/        one for each layer, plus site-apps and site-secrets
├── site/values/
│   ├── global.yaml          settings that every layer reads
│   ├── platform.yaml        settings for one layer
│   └── ... one for each layer
├── apps/                    your own applications
└── secrets/                 your encrypted credentials
```

**With the built-in Git server,** every application names the same address inside the cluster. [The built-in site forge](../administration/site-forge.md#a-prerequisite-not-a-layer) gives it, in the row "Its address". It is the same on every site and after every rebuild, so it needs no DNS record and no certificate.

**With your own Git server,** the installer writes `PLACEHOLDER_SITE_REPO_URL` and prints how many files have it. It counts them, so the number is right when you turn a layer off. It includes the `README.md` of the site. [ArgoCD](../administration/argocd.md#pointing-the-generated-applications-at-your-site-repository) says why it does not ask for the address.

**What the checks cover.** `--dry-run` checks your settings and that the release exists. It does not look at the cluster. The normal run **stops** if the `argocd` namespace or ArgoCD's definitions are missing. It only **warns** about missing sealed-secrets, and about no default storage class or more than one.

## Certificates

`tockmox-ca` is a certificate authority that Tockmox makes for you. It needs no internet, no public domain and no account. The price is that every computer has to be told once to trust it: see [TLS and trust](../administration/tls-and-trust.md). To use your own, put your issuer's name in `global.certIssuer`. Nothing else changes.

With an empty value, the consoles use plain HTTP, and single sign-on fails. The installation still reports `Synced` and `Healthy`.

[Configuration](../administration/configuration.md#why-those-three-are-required) explains why the other settings are required.

## Three or more nodes

One copy on one node protects nothing. `replicaSoftAntiAffinity: true`, which is right for one node, also lets three copies land on the same node. So both change together. The two counts cover different volumes: those from Tockmox's storage class, and all others.

`defaultSettings` are Longhorn's defaults for a new installation. On a cluster where Longhorn has already started, changing them may not change the running setting. Read the running setting as well. See [Longhorn replica count](../administration/storage.md#longhorn-replica-count).

## The network rules and your nodes

Tockmox blocks traffic to its platform namespace unless a rule allows it. Traffic from a node's own processes arrives with the node's internal addresses, so the rules need to know them. Step 1f lists them: one `/31` for each node, and the node's own address as `nodeAddresses`. Before 0.8.0, the rules let every pod in the cluster reach every platform pod. Now the policy layer refuses to start without the list.

[Narrowing the default network rules](../administration/external-integrations.md#narrowing-the-default-network-rules) has more.

### When the node list cannot be made

`no IPv4 podCIDR on node(s)` means that your cluster's network does not give each node its own range. You can turn the platform rules off: add `platform_netpol: { enabled: false }` under `apps:` in `site/values/policy.yaml`. **The platform namespace then has no network protection,** which is a real loss. [External integrations](../administration/external-integrations.md) says what it costs.

### Your own databases

If a database of yours backs up to Tockmox's object storage, name its namespace twice:

- in `site/values/platform.yaml`, under `garage.credentialsNamespaces` or `createCredentialsNamespaces`;
- in `site/values/policy.yaml`, under `platformNetpol.extraS3ClientNamespaces`.

**With only the first, the database keeps running and its backups stop, with no message.** `./install/tockmox-install.sh --lint "$SITE_REPO"` names any that are missing.

## Credentials

**Tockmox creates no credentials by itself,** and it cannot tell you that one is missing: ArgoCD says `Synced`, and the workload waits. [Secrets](../administration/secrets.md#argocd-reports-synced-anyway-and-that-is-designed) explains why it was designed that way.

**Why the scripts and not by hand.** Four of the credentials exist in two namespaces and have to match.

**Which scripts, and why three steps.** `mint-secrets.sh` creates and encrypts the credentials. `bootstrap-secrets --mode reuse` then writes an encrypted copy of the cluster's key, which the recovery kit needs. The plain copy you made while preparing the cluster is not accepted there. This is also the order the project's own installation test uses. `bootstrap-secrets` can do both jobs in one run, and it is the shorter way on a cluster with no sealed-secrets:

| `--mode` | For | What it does |
|---|---|---|
| `new` | A cluster with no sealed-secrets and no key | Installs it (chart 2.20.0, controller 0.40.0), writes the encrypted key backup, creates the credentials. **Refuses if one is already there,** because two keys would lock you out of half your credentials |
| `recover` | A rebuilt cluster, when you have the encrypted key backup | Restores the key before sealed-secrets starts, so your old files still open |
| `reuse` | A cluster that already runs it | Uses it after you confirm which one it found. Installs nothing and never makes a second key |

**Running a script again** is safe. Files that exist are kept, and listed under `ALREADY PRESENT, LEFT ALONE`. If only half of a matching pair exists, the script stops before it changes anything.

**`secrets/sealed-secrets-cert.pem`** can appear in your site repository. It is the public half of the key and is safe in Git.

**Without a terminal,** as in an automated run: `mint-secrets.sh` needs `--yes`. The other two need `--yes-context` and `--yes-server`, and `reuse` also `--yes-adopt`. Each has to equal what the script shows, so none of them is a blanket yes.

**The alert password** needs the ntfy program. The script uses Docker, Podman or nerdctl if one is running, and otherwise starts a short-lived pod on your cluster.

[Secrets](../administration/secrets.md#secrets-the-platform-expects-you-to-create) lists every credential, and [rotation](../administration/secrets.md#rotation) says how to change one later.

**Sites made before 2026-09-12** have no `bootstrap/applications/site-secrets.yaml`, so nothing delivers the credentials. Generate a new site with the current installer, and copy that one file across.

## The built-in Git server

`bootstrap-forge` does six things, and stops at the first that fails:

1. It installs Forgejo in the namespace `tockmox-forge`, with network rules that admit only ArgoCD, the console's actions service, the model watcher and its own copy job.
2. It creates the private repository `tockmox/site` and sends your site repository to it.
3. It protects `main`: nobody can push to it directly, and a change needs one approval from the `approvers` team. That team is your administrators.
4. It gives ArgoCD a credential that can only read. The console and the model watcher get one that can propose changes and cannot approve them. You never see these.
5. It sets up the off-site copy, if you gave a destination.
6. It writes the recovery kit.

**The sign-in comes later,** because it needs Authentik, which phase 3 installs. After it is connected, the Git server starts even if Authentik is down.

**The recovery kit and the off-site copy belong in different places.** With both, someone can rebuild your site and has what your credentials are locked with. The kit is encrypted, and one leaked bucket password should still not hand over both.

**With an off-site copy,** each merge is copied within about a minute, and pull requests and comments are copied every night.

[The built-in site forge](../administration/site-forge.md) has everything else.

## The waves

`site-secrets` runs in wave 1, before anything that uses a credential. [Sync waves](../architecture.md#sync-waves) has the order and what each layer brings.

**Why the readiness check runs twice.** A defect once made a job start again every five minutes, and a release test looked at the healthy moment each time. Three minutes is ArgoCD's normal checking period.

**Why `site-apps` is left out.** It holds your own applications. One of yours with a missing credential does not mean that Tockmox is broken.

`Progressing` counts as not ready. If it lasts more than a few minutes, read the application's conditions instead of waiting longer.

### What the console shows while it waits for its key

Until the gateway is up, the chat pod says `CreateContainerConfigError`, with `secret "tockmox-openwebui-gateway" not found`. The gateway's database can take ten minutes or more on a new cluster.

### Restarts in the first hour

A program that starts before the thing it needs stops, and Kubernetes starts it again. These numbers come from one installation, so read them as a guide:

| Workload | Restarts | Why |
|---|---|---|
| `tockmox-devops-argo-workflows-server` | Up to about six | It stops when the certificate bundle or the sign-in service is not ready. Its last log lines can then be a piece of HTML |
| `tockmox-ai-litellm` | About four | It waits for its database |
| `tockmox-ai-litellm-migrations` | About four, then `Completed` | The same. `Completed` is correct |
| `tockmox-identity-authentik-server` | About four | Most likely its database |
| `longhorn-manager` | About two | It waits for its own webhook |

On that installation, all restarts happened in about the first half hour, and none in the thirteen hours after.

`coredns`, `local-path-provisioner` and `metrics-server` with exit code 255 mean that the node was restarted before Tockmox existed.

**Traefik prints about forty errors when it starts,** such as `Error while updating ingress status error="missing service: tockmox-platform/tockmox-platform-traefik"`. They stop within seconds, when its Service appears. If one appears after the installation has settled, look into it.

### The Argo Workflows server

It reads its sign-in credential when it starts, and stops if there is none. It also looks up your sign-in address by name, which is why it needs the DNS record. Both were measured on new installations on 2026-09-12. Kubernetes waits longer between each try, up to five minutes, so the restart count can look alarming when nothing is wrong.

It is not certain that the missing-credential message can still happen when you follow the page in order. If you see it after step 3b was fine, please report it.

## DNS

The test uses a made-up name because only a wildcard record can answer it. A record you made by hand cannot. The 12 seconds of waiting are there because a new pod's network traffic can be dropped for the first few seconds, until the network rules know about the pod.

## The chat key

The gateway makes the key, so it cannot exist before the gateway runs. It is a limited key and not the gateway's master key: see [the console's model-gateway key](../administration/secrets.md#the-consoles-model-gateway-key-is-a-post-install-step).

If you set `modelLifecycle.productionKeys.defaultModels`, the key sees only those models, and others do not appear in chat. Add `\"models\":[...]` to the request, or add the models to the default list. The job takes the same through `modelGateway.consoleKey.generateExtra`.

## Models for everyone

Open WebUI shows a model to a person who is not an administrator only if access was granted. Models that come from the gateway have no grant. The command signs in as the first administrator that phase 2.5 created, and grants read access to everyone on each model that has no saved settings yet. A model that already has settings keeps them, because the call that grants access replaces the whole access list. The command leaves out Open WebUI's own arena model.

On a site **upgraded from 0.7.x**, chat already had accounts and never created that administrator, so the command stops with `STOP: the bootstrap administrator cannot sign in (HTTP 400)`. On a site made before 0.8.0 it says `STOP: no bootstrap administrator in this pod`. See [the first Open WebUI account](../administration/identity.md#the-first-open-webui-account-is-an-administrator).

## Alerts

ntfy refuses messages without a token. The answer is `403 Forbidden` with none and `401 Unauthorized` with a wrong one, and neither names the topic. The token in the test can only send, and only to `alerts`.

`ntfy_subscribers_total` counts open connections. It is 1 while a browser tab is open and 0 after you close it. It is read on port 9090, because the normal port answers with a web page.

## The policy layer's numbers

The list on the installation page was made from the charts on 2026-11-06, and three of its lines are checked by the project's tests. On the same day, a live 0.8.3 cluster matched that release's list exactly: 43 NetworkPolicy, 8 ServiceAccount and 7 Namespace. The most reliable check is to count your own copy.

## Labels

`app.kubernetes.io/part-of=tockmox` finds what Tockmox wrote itself. Objects from other projects' charts have those projects' labels, and you recognise them by the `tockmox-` namespace. See [labels](../architecture.md#labels-and-the-reserved-namespace-prefix).

## Why some commands look odd

- **`git init -b main`:** plain `git init` may name the branch `master`, and then the push fails.
- **`printf` and `read -rs` to ask for a token:** in zsh, `read -p` means something else, and the token would be empty.
- **`git grep` with a loop to replace the placeholder:** `grep -r` would also search Git's own files. `sed -i` works differently on macOS and Linux.
- **No `#` comments in commands:** zsh on macOS does not treat them as comments.

## History

- **2026-08-19:** applying the credentials by hand before phase 3 failed with `namespaces not found`. Since 2026-09-12, ArgoCD delivers them in wave 1.
- **2026-09-12:** `kubeseal` 0.39.1 beside controller 0.40.0 was found by the version check, before anything was encrypted.
- **2026-09-12:** two repository credentials were created with an empty password, because of `read -p` in zsh. That is why the page counts the characters.
- **2026-09-12:** the page said that `local-path` stops being the default storage class. It does not.
- **2026-09-12:** three places gave three different definitions of a finished installation. There is now one.
- **2026-09-14:** the first full run found that a failed push could go unnoticed. The check now looks for `## main...origin/main`.
- **2026-11-06:** the command that counts the policy objects had not worked from a fresh clone since 0.8.0. It was fixed.
- **2026-12-23:** the page was shortened, and the reasons moved here. The DNS record and the administrator password now come before the readiness check, which needs the first of them. The page also recommended a way to create credentials that refuses on a cluster prepared with these pages. It now gives the order that works.

### The sign-in page

- **2026-12-23, later:** a tester who knew nothing about Tockmox followed the page on clean machines. The certificate steps for Chrome on Linux, the help for a console that does not start, the missing `api_key` line and the username for a new user come from that walk.
- **2026-12-23:** the page was rewritten after an administrator followed it on 0.9.0-rc3 and got stuck at a missing click on **Admin interface**. That walk also showed that a new user **does** appear in the list at once, which the page had denied, and that chat opens on a **What's New** window. The measurements that were here are in [identity](../administration/identity.md#day-to-day-administration).
- **2026-09-01:** the page once said that the first password came from the `tockmox-authentik` Secret. It never did.
- **2026-12-25:** trusting the certificate and creating the administrator moved from the sign-in page to a page of their own, so that the sign-in page is read once, from start to end.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
