---
okf_version: "0.2"
type: HowTo
title: "Upgrade to a new release"
description: "Move a running cluster from one Tockmox tag to the next: what to back up first, how to move the revision, how to prove every layer landed, and how to roll back."
tags: [upgrade, release, argocd, rollback, gitops, versioning]
status: stable
generated:
  by: hand
  at: 2026-10-27
tockmox:
  classification: public
  audience: [operator]
---

# Upgrade to a new release

<a id="from-091-to-092"></a>

## From 0.9.1 to 0.9.2, do these

**After this upgrade, backups of the model gateway's database older than 14 days are deleted
for good.** This stops those backups from filling the backup store. It does not repair a store
that is already full.

**To keep them longer,** add the setting to `site/values/ai.yaml` before you upgrade, or in the
same change. It is `retentionPolicy`, under `modelGateway`, `database`, `backup`,
`objectStore`. A value such as `365d` keeps a year. An empty value (`""`) keeps every backup. A
longer time takes more of the store, and the shipped store holds 10 GiB. If you named a store of
your own in `objectStoreName`, the upgrade does not touch it.

If you set your own values under `objectStore` and leave `create` at `true`, the chart still
makes the store, and the 14 days apply to it too, unless you set `retentionPolicy` there. With
`create` set to `false`, the chart makes no store from those values, so a `retentionPolicy`
there does nothing; the store you wrote yourself keeps the retention in its own resource.

**You are on 0.9.0 or older?** Read the list below for 0.9.0 to 0.9.1 as well.

1. **Set the values once,** with [the first block](#before-you-begin): `CURRENT_REVISION` is `v0.9.1`, and `TARGET_REVISION` is `v0.9.2`.
2. **Check that all is well now:** [step 0](#0-write-down-what-you-are-on-now). Every part is `Synced` and `Healthy`.
3. **Check the release's signature:** [verify what you downloaded](verify.md).
4. **Decide how long backups stay** (above).
5. **Take a [full backup](#before-you-upgrade-take-a-full-backup) if you want a way back.** Going back from 0.9.2 was not tested.
6. **Move the revision:** [step 5](#5-move-the-revision).
7. **Check it:** [step 6](#6-confirm-every-layer-landed-on-the-new-revision), and then [step 7](#7-confirm-the-workloads-actually-came-up).

**Success condition:** step 6 shows `v0.9.2`, `Synced` and `Healthy` for every part, and chat answers.

<a id="from-090-to-091"></a>

## From 0.9.0 to 0.9.1, do these

**You are on 0.9.0?** This list sends you to the parts of this page that you need. The rest is for older versions, or for when something goes wrong.

**Choose a moment when nobody needs chat.** On one test cluster with one machine, every part was healthy again about 4 minutes after the change, on 2026-12-28.

1. **Set the values once,** with [the first block](#before-you-begin): `CURRENT_REVISION` is `v0.9.0`, and `TARGET_REVISION` is `v0.9.1`.
2. **Check that all is well now:** [step 0](#0-write-down-what-you-are-on-now). Every part is `Synced` and `Healthy`.
3. **Check the release's signature:** [verify what you downloaded](verify.md).
4. **Take a [full backup](#before-you-upgrade-take-a-full-backup) if you want a way back.** Going back from 0.9.1 to 0.9.0 by changing the revision was [tested on one node](#roll-back), and it kept all data. A copy of the whole disk, made while the machine is off, is still the safest way back we know: it also helps when the cluster itself is broken.
5. **Write down your volumes,** with the command block in [step 2](#2-back-up-what-a-rollback-will-not-bring-back). Step 7 compares them. You can skip the rest of step 2.
6. **Look at the table below.** Does a line fit your site? Do what it says.
7. **Move the revision:** [step 5](#5-move-the-revision). It changes one line in several files.
8. **Check it:** [step 6](#6-confirm-every-layer-landed-on-the-new-revision), and then [step 7](#7-confirm-the-workloads-actually-came-up).

| If | Then |
|---|---|
| Your backups are on, which is the default | Your chats are backed up every night from now on. That uses up to 3.5 GiB of the store that holds your backups. To say no, set `modelGateway.chatsExport.enabled: false` in the same change |
| You use the store that comes with Tockmox | It restarts once, and does not answer while it does |
| You repaired or rebuilt the built-in Git server on 0.9.0 | After the upgrade, run `bootstrap-forge` once more, **before** you ever repair it again. [Why](../administration/site-forge-recovery.md#what-a-rebuild-can-lose) |
| Your settings name a version of the sign-in service, in `authentik.global.image.tag` | Do not change it in the same step. Move to 0.9.1 first, and change it afterwards |

**You can skip** the upgrade of the built-in Git server: 0.9.1 uses the same version of it as 0.9.0.

**Success condition:** step 6 shows `v0.9.1`, `Synced` and `Healthy` for every part, and chat answers.

## What an upgrade does, and notes for older versions

**The edit is one line. The blast radius is the whole cluster.** Changing
`targetRevision` hands ArgoCD a different set of manifests for every layer at
once, and `prune: true` means anything the new release stops declaring is
deleted rather than left behind.

That is why this page is a procedure with a backup step rather than a one-liner.
The one-liner still exists ... it is [step 5](#5-move-the-revision) ... and
everything around it is there so you can undo it where it can be undone. Rollback
is symmetric where it can be and not absolutely, and
[step 2](#2-back-up-what-a-rollback-will-not-bring-back) names the cases where it
is not.

**An upgrade never edits your site repository's `site/values/`.** The revision
points at the *Tockmox* repository. Your values, your `apps/` and your
`secrets/` are yours and stay where they are. That is not the same as saying
they stay correct: a release can need a value you have not set yet, and the
release notes say which.

**For 0.8.6 and later, set `platformNetpol.nodeAddresses` in the same commit
as the bump.** Until it is set, the platform namespace's
`allow-from-node-network` rule admits your whole `global.lanCIDR` to every port
of every platform pod, including the Longhorn manager API and UI, which have no
authentication. Print the list with
`install/tockmox-install.sh --print-netpol-node-sources --context <yours>` (it
prints `nodeAddresses` next to `nodeOriginSources`) and add it to
`site/values/policy.yaml`; [external integrations](../administration/external-integrations.md#narrowing-the-default-network-rules)
explains the rule. Leaving it empty keeps the 0.8.5 behaviour, so nothing breaks
if you do not, but the hole stays open.

**For 0.9.0, if Private AI is off in your site, check before you upgrade.** Your chats
may still be there. If you still use it or want to keep the chats, turn Private AI back
on first. See
[the steps](#private-ai-you-turned-off-earlier-check-before-you-upgrade-090).

**For 0.9.0, decide where Authentik's database lives before you push the
revision.** A fresh 0.9.0 install runs Authentik on a CloudNativePG cluster and
no longer renders the bundled PostgreSQL. An install that runs the bundled
server keeps it by adding two keys to `site/values/identity.yaml` in the same
commit as the bump, which renders exactly the 0.8 shape:

```yaml
# site/values/identity.yaml ... keep the bundled PostgreSQL through the 0.9.0 bump
identity:
  database:
    enabled: false
authentik:
  postgresql:
    enabled: true
```

Without them the identity layer's sync fails before anything is applied: the
PreSync Job `tockmox-authentik-db-upgrade-guard` finds the bundled server's
volume and refuses, naming the two keys, rather than starting Authentik on an
empty database. Moving the data across is a separate window, and the procedure
is [below](#move-authentiks-database-to-cloudnativepg). You can stay on the
bundled server and move later.

**For 0.8.0, three values are required before you push the revision (one only on
a site that backs up a database of its own to the shipped object store, one only
on a site that copied a 0.7.x profile), and two Secrets are required unless you
turn the model gateway off:**

- **`platformNetpol.nodeOriginSources`, unless you have turned
  `apps.platform_netpol` off.** Optional in 0.7.x; from 0.8.0 the policy layer
  refuses to render without it, and `tockmox-policy` sits in
  `ComparisonError` until it is set. Generate it with
  `install/tockmox-install.sh --print-netpol-node-sources --context <yours>`
  and add the block to `site/values/policy.yaml`;
  [install § 1f](install.md#1f-name-each-nodes-gateway-address-for-the-policy-layer)
  has the commands. If your `global.lanCIDR` contains the pod network (a
  `10.0.0.0/8` LAN against k3s's `10.42.0.0/16`), narrow it in the same commit:
  the list refuses a lanCIDR that would re-admit every pod.
- **`platformNetpol.extraS3ClientNamespaces`, for every namespace of your own
  in `garage.credentialsNamespaces`.** Setting `nodeOriginSources` (above) drops
  the 0.7.x rule that admitted the whole pod network to the platform namespace.
  From then on the object store's S3 port admits only the AI and identity
  namespaces and the ones listed in `platformNetpol.extraS3ClientNamespaces` in
  `site/values/policy.yaml`. A database of your own that backs up to the shipped
  Garage from its own namespace (the namespace you added to
  `garage.credentialsNamespaces`, or to `createCredentialsNamespaces`, in
  `platform.yaml`) is otherwise refused, and nothing looks wrong: the Cluster
  reads healthy, and only its `ContinuousArchiving` condition goes `False`, with
  "Can't connect to cloud provider" in the barman plugin's log. List the same
  namespaces in both keys, in the same commit as `nodeOriginSources`.
  Run `install/tockmox-install.sh --lint` against your site repository: it names
  any namespace in the first key that is missing from the second. Measured on the 0.8.0-rc1 lab
  greenfield, where a Miniflux database in `news` stopped archiving.
- **`kube-prometheus-stack.grafana.persistence.storageClassName`, if you built
  your site by copying the `minimal` or `household-sso` profile from 0.7.x and
  your `global.storageClass` is not `longhorn`.** The 0.8.0 profiles carry
  `storageClassName: local-path` under `kube-prometheus-stack.grafana.persistence`;
  a copied 0.7.2 profile does not. From 0.8.0 `tockmox-observability`
  refuses to render that mismatch, and sits in `ComparisonError`
  naming the key until you set it to your `global.storageClass`. Measured on a
  lab upgrade that dropped the line. A site that set the literal itself is
  unaffected.
- **The model gateway is on by default from 0.8.0, and the console goes
  through it**. `apps.litellm` follows
  `capabilities.aiPlane` where it shipped `false`, and `open-webui` ships
  pointed at `http://<release>-litellm:4000/v1` on the key in
  `tockmox-openwebui-gateway`, which the AI layer's console-key Job now mints.
  What that needs from you depends on where the site is today:

  | Your 0.7.x site | Before the bump |
  |---|---|
  | Runs the gateway, console pointed at it (install.md's "Mint the console's model-gateway key" done) | Nothing. `tockmox-litellm`, `tockmox-litellm-db` and `tockmox-openwebui-gateway` exist; the Job finds the console's Secret, confirms the gateway still accepts its key, and exits (a key the gateway rejects is replaced and the console restarted on it). Keep `apps.litellm.enabled: true` in `global.yaml` (below) or drop it; both render the same |
  | Gateway off, console pointed at a model host directly in `ai.yaml` | Seal `tockmox-litellm` and `tockmox-litellm-db` (`mint-secrets.sh` mints both by default now) and commit them, or `tockmox-ai` goes Degraded on the sync with the proxy in `CreateContainerConfigError`. Your `openaiBaseApiUrl` wins, so the console keeps talking to the host directly, and the gateway runs beside it with an empty model list. **On your site the console then bypasses the gateway**; move the host into `litellm.proxy_config.model_list` (plus `aiEgress.litellm.extraEgress` for a LAN host) and delete the console's `openaiBaseApiUrl` when you are ready, and the console-key Job mints the key on the next sync |
  | Gateway off, console at nothing | Same two Secrets, or turn the gateway off deliberately: `apps.litellm.enabled: false` in `site/values/global.yaml` (every layer reads it, so the exporters layer stops probing it) and `open-webui.enableOpenaiApi: false` in `ai.yaml`. The render refuses the first without the second, naming both |

  Nothing is minted for you on a cluster: the two Secrets are sealed files in
  your site repository, and the Job needs the master key one to run. The order
  is Secrets first, then the revision bump, in two commits if you want the
  first one proven (`kubectl -n tockmox-ai get secret tockmox-litellm`) before
  the second.

  On this path `mint-secrets.sh` also mints a third file,
  `tockmox-openwebui-bootstrap-admin`, that no row above asks for.
  It is harmless on a console that already has accounts: Open WebUI creates
  that administrator only while it has no accounts, so the Secret goes unused
  and your users keep theirs. The consequence is on the model list: with no
  bootstrap administrator,
  [install § let everyone in the console see the models](install.md#let-everyone-in-the-console-see-the-models)
  stops with a sign-in error, and until someone grants the models, a
  `tockmox-users` member sees an empty model picker while everything reads
  green. After the upgrade, sign in as a `tockmox-admins` member and make each
  model public under **Admin Settings ... Models**.
- **`apps.litellm.enabled` belongs in `site/values/global.yaml` (or
  `exporters.yaml`), whichever way you set it.** The exporters layer probes the
  gateway's console as its own values files say, and it does not read
  `ai.yaml`. Through 0.8.0's lab upgrade from 0.7.2, a site that set
  `apps.litellm.enabled: true` only in `ai.yaml` lost the gateway's uptime
  probe; with the gateway on by default that site is probed again
  with no edit. The case that now needs the global file is the other one: a
  site that turns the gateway off only in `ai.yaml` keeps a probe for a host
  nothing serves, and `TockmoxConsoleUnreachable` pages for it.

Upgrading a pre-public install to 0.7.0 needed these:

- **`aiEgress.litellm.extraEgress`, required if your model host is on the LAN,
  in another namespace or on a port other than 443.** The AI namespace is
  default-deny for egress from 0.7.0, and without the entry the gateway's
  requests to that host time out. A backup to your own S3 endpoint needs
  `aiEgress.cnpg.extraEgress` in the same way. (Found on the lab upgrade,
  2026-09-30: the site's model host on the LAN needed exactly one entry, its
  address and ports.) Both keys belong to the policy layer, so they go in
  `site/values/policy.yaml`, and each entry is a NetworkPolicy egress rule
  (`to` and `ports`), not `providerAllow`'s `{cidr, ports}`:

  ```yaml
  # site/values/policy.yaml
  aiEgress:
    litellm:
      extraEgress:
        - to: [{ipBlock: {cidr: 192.0.2.10/32}}]
          ports: [{protocol: TCP, port: 11434}]
  ```
- **`podSecurity`**, only if you run your own workloads in one of the five
  namespaces that now enforce a Pod Security level.
- **`platformNetpol.nodeOriginSources`** is optional hardening in 0.7.x.
  Leaving it empty keeps the previous behaviour there; from 0.8.0 it is
  required (above).
- Loki mirror lists, for air-gapped sites (see the [air-gap
  guide](airgap.md)).
- **Leave `garage.createCredentialsNamespaces` empty.** It is new in 0.7.0 and
  it is for a new site, whose namespace does not exist yet. On an existing
  install, moving a namespace you already run into it can delete that namespace
  and everything in it; see [below](#do-not-move-an-existing-namespace-into-garagecreatecredentialsnamespaces).

Read [step 1](#1-read-the-release-notes) before you push the revision, and make
these edits in the same commit as the bump.

**This page moves Tockmox. It does not move what Tockmox runs on.** ArgoCD and
k3s are yours to upgrade, in their own window and ahead of a revision bump; the
order and the procedures are in
[upgrading ArgoCD and k3s](upgrade-foundations.md).

## Before you begin

| What you need | Why | How to check |
|---|---|---|
| A clone of your **site repository**, with push access, exported as `SITE_REPO` | The revision lives in `bootstrap/applications/*.yaml` there. Every change on this page is a commit | After the export below, `git -C "$SITE_REPO" push --dry-run` succeeds |
| Every layer already `Synced` and `Healthy` | Upgrading a red cluster means you cannot tell the release from the fault that was already there | `kubectl -n argocd get applications` shows no `OutOfSync` and no `Degraded` |
| The revision you are on now, written down | This is the rollback target. Reading it off a broken cluster later is harder than writing it down now | [Step 0](#0-write-down-what-you-are-on-now) below prints it |
| A database backup you have restored at least once | An upgrade that deletes a PVC is recoverable only from a backup that works. An untested backup is not a backup | [backup and restore](../operations/backup-restore.md) has the drill |
| The release notes for every version between here and there | Breaking changes are per-release and do not accumulate into the latest one | [CHANGELOG.md](../../CHANGELOG.md) opens |
| A Tockmox clone on this machine, exported as `TOCKMOX` | Step 1 verifies the release tag in it, and later steps run its installer | After the export below, the block prints its path |
| The cluster's kubeconfig context, exported as `KUBE_CONTEXT` | Every success condition on this page reads cluster state, and every block names the cluster rather than trusting the current context | After the export below, the printed API server is the cluster you mean |

**On the built-in forge** (the default), `main` takes no direct push, so every "commit and push" on this page means: start a branch, commit, push the branch, and open a pull request for an approver, as in [changing your site](../administration/site-forge.md#changing-your-site). `SITE_REPO` is then your clone from the forge. If you are the only admin, read [if you are the only admin](../administration/site-forge.md#if-you-are-the-only-admin) first: you cannot approve your own pull request. An upgrade is then one pull request, and a rollback another.

**YOU SUPPLY:** five values, once, exported so that every block below is
pasteable as printed. `KUBE_CONTEXT` is the kubeconfig context of the cluster
you are upgrading. `SITE_REPO` is the clone **on this machine**, not the URL.
`TOCKMOX` is the path of your Tockmox clone.
`TARGET_REVISION` is the tag you are moving to and `CURRENT_REVISION` is the tag
you are on now. Tags come from the project's releases page, or from
`git ls-remote --tags` against the Tockmox repository. Neither revision is a
value this page can supply, because the right answer changes every release, and
[step 0](#0-write-down-what-you-are-on-now) is what prints the one you are on if
you do not already know it.

**WORKSTATION**

```bash
export KUBE_CONTEXT=YOUR_KUBE_CONTEXT
export SITE_REPO=YOUR_SITE_REPO_PATH
export TOCKMOX=YOUR_TOCKMOX_CLONE_PATH
export CURRENT_REVISION=YOUR_CURRENT_REVISION
export TARGET_REVISION=YOUR_TARGET_REVISION
kubectl config view --minify --context="$KUBE_CONTEXT" -o jsonpath='{.clusters[0].cluster.server}{"\n"}'
test -f "$SITE_REPO/bootstrap/root.yaml" && echo "SITE_REPO: $SITE_REPO"
test -f "$TOCKMOX/install/tockmox-install.sh" && echo "TOCKMOX: $TOCKMOX"
echo "moving from $CURRENT_REVISION to $TARGET_REVISION"
```

Every block that reads one of these starts with a guard line, so a block pasted
into a shell that has not run this one stops with a message rather than running
against your home directory, writing a record file named after an empty
revision, or addressing whatever cluster your current context happens to be
(`kubectl --context=` with an empty value falls back to it silently).

**Estimate, not a measurement: 20 to 40 minutes** for a patch release on a
healthy cluster, most of it waiting for layers to reconcile. A major bump takes
as long as its migration notes say.

## Where each command runs

| Marked | Runs on |
|---|---|
| **WORKSTATION ... SITE REPO** | Inside your clone of the site repository, on that same machine. These commands write files you then commit |
| **WORKSTATION** | Your own machine, against the cluster's kubeconfig |

**The marker sits in the prose immediately above each block, in bold, not inside
it.** A `#` line inside a block is the one piece of routing every "copy" control
strips, and on a stock macOS zsh it is not a comment either: `INTERACTIVE_COMMENTS`
is off in an interactive zsh, so a pasted `# SITE REPO` returns
`zsh: command not found: #`.

## Decide which kind of bump this is

It changes how much of this page applies.

| Bump | Example | What this page requires |
|---|---|---|
| **Patch** | `v0.1.0` to `v0.1.1` | Steps 0, 1, 5, 6, 7, and step 2 when the release notes move a bundled application that migrates its own database (Open WebUI, LiteLLM, Authentik, Grafana). Fixes and dependency updates, no new capability |
| **Minor** | `v0.1.0` to `v0.2.0` | All of the above plus steps 2 and 3. New capability, values compatible |
| **Major** | `v0.x` to `v1.0` | Every step, and the migration notes in the release section |

**While the major version is zero, that ladder is a statement of intent rather
than a guarantee.** [Semantic Versioning](https://semver.org/) treats major
version zero as explicitly unstable. Which values keys *are* public contract is
declared in [the values contract](../administration/values-contract.md) ... it
says which keys the version number covers, which it does not, what counts as a
breaking change, and what happens when an upstream chart moves something
underneath us. Read it, plus
[configuration § pre-1.0 stability](../administration/configuration.md#pre-10-stability),
before you plan an upgrade path around a values key. Where a tag comes from, and
what it has passed before it exists, is in
[architecture § revision channels](../architecture.md#revision-channels).

## 0. Write down what you are on now

**Required.** This is the rollback target, and the cheapest moment to capture it
is before anything moves.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n argocd get applications -o \
  custom-columns='LAYER:.metadata.name,REVISION:.spec.sources[0].targetRevision,SYNC:.status.sync.status,HEALTH:.status.health.status'
```

**Success condition:** every layer prints the **same** revision, and every row
reads `Synced` and `Healthy`. Save that output somewhere outside the cluster.

Layers on different revisions before you start is not a reason to stop, but it
means you are resuming a partial upgrade rather than starting a clean one, and
your rollback target is per-layer rather than one value. Anything not `Synced`
and `Healthy` is a reason to stop: fix it first, at
[troubleshooting](../operations/troubleshooting.md).

## 1. Read the release notes

**Required, for every bump including a patch.**

[CHANGELOG.md](../../CHANGELOG.md) puts breaking changes at the top of their
release section with the action required, rather than buried in a list. Read
**every** section between your current revision and the target, not just the
target's: breaking changes are per-release and do not accumulate forward.

**Success condition:** you can name, out loud, every action the notes ask for
between the two revisions, or say that there are none. If you cannot, you have
not finished this step.

**Required, and it belongs here rather than later:** verify the tag itself
before you point a cluster at it. ArgoCD follows the tag by name and checks no
signature, so this is the only check that the tree it is about to render is
the one the maintainer signed, and the only chance to make it before that tree
is live. The procedure is [verifying what you downloaded](verify.md), in a
clone exported as `TOCKMOX`; [step 6](#6-confirm-every-layer-landed-on-the-new-revision)
reads that clone again, to confirm ArgoCD synced the commit you verified. What
the signature does not cover is listed there too
([verify § what a signed tag does not cover](verify.md#what-a-signed-tag-does-not-cover)).

## 2. Back up what a rollback will not bring back

**Required for a minor or major bump, and for a patch whose release notes move
one of the bundled applications in the last row below** (Open WebUI, LiteLLM,
Authentik, Grafana): a patch may carry a dependency update that moves one of
them, and their database migrations only go forward. **Optional for any other
patch**, and cheap enough that skipping it buys you very little.

**From 0.8 to 0.9.0, take a [full backup](#before-you-upgrade-take-a-full-backup)
as well.** It is the only way back this page gives.

Rollback is symmetrical where it can be, not absolutely, and this page does not
claim otherwise. Tockmox itself ships declarative manifests and no schema
migrations of its own (the bundled applications run theirs; LiteLLM's runs in a
Job the chart renders), so for a change that touches none of the rows below, and
if the release notes say that going back was tested, you change the revision back
and sync. **Four things break that symmetry**, and they are why this step exists:

| What | Why a rollback does not undo it | What to do first |
|---|---|---|
| **A deleted PersistentVolumeClaim** | ArgoCD's `prune: true` deletes a PVC the new release stops declaring. Putting the declaration back creates an empty volume | Prove a database backup, and record the PVC list below |
| **A CRD schema change** | Removing a field from a CRD removes the data in it. Restoring the CRD does not restore the data | The release notes name these. Treat one as a major bump regardless of the version number |
| **A namespace rename** | Deleting a namespace deletes everything inside it. Tockmox never does this automatically, for exactly that reason | Nothing automatic. Follow the migration notes by hand |
| **A bundled application that migrates its own database schema** | Tockmox does not run these migrations, the applications do: LiteLLM in its migrations Job (see [below](#the-litellm-migrations-job-gets-a-new-name-on-upgrade-to-080)), and, on the upstream applications' own behaviour, Authentik, Open WebUI and Grafana (when it runs on its Postgres database) when a newer version starts. Pointing the revision back runs the older application against a schema the newer one already changed, and an older version cannot be relied on to read it | Restore the database backup you took before upgrading, then move the revision back. For the model gateway, the restore must [stop before the upgrade](../operations/backup-restore.md#restore-to-before-an-upgrade), or it replays the migrations too. Read the release notes for any bump that moves one of these applications' versions, and do not expect the rollback alone to be enough |

**WORKSTATION** ... record what exists now, so you can diff it afterwards

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${CURRENT_REVISION:?export CURRENT_REVISION first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" get pvc -A -o \
  custom-columns='NS:.metadata.namespace,NAME:.metadata.name,STATUS:.status.phase' \
  | tee ~/"tockmox-pvc-before-$CURRENT_REVISION.txt"
```

**Success condition:** the file exists, is non-empty, and lists a PVC for each
stateful workload you expect. **And** a database backup taken from this cluster
has been restored at least once, per
[backup and restore](../operations/backup-restore.md). A backup nobody has
restored is a claim, not a backup.

### On the built-in forge: upgrade the forge first

**Only for a site on the built-in forge** (`site.forge: built-in`, the default
from 0.9.0). Each Tockmox release pins one Forgejo on its long-term-support line,
and the installer upgrades the forge, never Argo CD. Run it from a Tockmox clone
checked out at the revision you are moving to, so it carries that release's pin.
It takes a fresh off-site copy and waits for it to succeed, upgrades the forge's
Helm release to the pinned chart and image with the values it already has, and
checks the forge answers at the pinned version. It refuses a site with no off-site
copy unless you pass `--without-copy`.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${TOCKMOX:?export TOCKMOX first: a Tockmox clone checked out at TARGET_REVISION}"
git -C "$TOCKMOX" describe --tags --always
"$TOCKMOX/install/tockmox-install.sh" upgrade-forge --context "$KUBE_CONTEXT"
```

**Success condition:** `git describe` prints the revision you are moving to, and
the upgrade ends with `the forge answers as Forgejo <version>`, or says the forge
already runs the pinned one. **If it fails, do not move the revision.** When the
forge does not come back, or runs another version, its data may already be
migrated forward, so the way back is a forge repair from the copy the command took
first
([repair only the forge](../administration/site-forge-recovery.md#repair-only-the-forge)),
which the error message spells out. When the message says only that the version
could not be read, do not repair: sign in to the forge as an administrator and
check the version it runs. A Forgejo **major** moves only in a Tockmox
minor, and that release's notes name it in their first section.

## 3. Check your customisations

**Conditional. Run this if** you use Kustomize patches, which is rung 3 of the
[customisation ladder](../administration/customising.md):

**WORKSTATION ... SITE REPO**

```bash
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
find "$SITE_REPO" -name 'kustomization.yaml' | head
```

Any output means this step applies. No output means skip it.

A patch whose base moved fails the sync. **That is deliberate**, and it is the
better of the two available failures: a patch that silently stops applying is
discovered at the worst possible moment, by the thing it was patching.

**Success condition:** for each kustomization you found, you have read the
release notes for changes to the files it patches, and either the base is
unchanged or you have updated the patch in the same commit as the revision bump.

## 4. Diff the render before you commit

**Optional.** What you get: you see what the new release changes before the
cluster does. What you lose by skipping it: nothing that steps 6 and 7 will not
catch afterwards, at the cost of catching it afterwards.

This needs a clone of the Tockmox repository at the target revision, which is a
separate checkout from your site repository:

**WORKSTATION** ... from a clone of the Tockmox repo checked out at `$TARGET_REVISION`

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
helm template t charts/tockmox-policy \
  -f "$SITE_REPO/site/values/global.yaml" \
  -f "$SITE_REPO/site/values/policy.yaml" > /tmp/new.yaml

kubectl --context="$KUBE_CONTEXT" get -f /tmp/new.yaml -o yaml > /tmp/current.yaml 2>/dev/null
diff /tmp/current.yaml /tmp/new.yaml
```

**Success condition:** `diff` runs and its output contains no deletion of an
object you rely on. `tockmox-policy` is one layer; repeat for any other layer
whose notes mention a change.

> **Unverified.** The `kubectl get -f` side of that diff reports live objects in
> the same order the template emits them only by coincidence, so the output is
> noisier than a real diff tool would produce. Treat it as a way to spot a
> missing object, not as a change list. Nobody has recorded this comparison
> being run across all nine layers on a real upgrade.

## 5. Move the revision

**Required.** This is the whole upgrade.

**The model gateway does not answer for about 3 minutes** while its database
restarts, on an upgrade to 0.9.0. Chat gets no answers in that time. It comes back by
itself. The time was measured on one test cluster with one node, so choose a moment
when nobody needs chat.

**WORKSTATION ... SITE REPO**

```bash
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
cd "$SITE_REPO"
grep -rn 'targetRevision' bootstrap/applications/
```

The lines naming `$CURRENT_REVISION` are the ones to change. **Leave the lines
reading `targetRevision: main` alone** ... those are the second source, which is
this repository, and they must keep tracking your default branch.

**On the built-in forge**, start a branch first and push it instead of `main` ([changing your site](../administration/site-forge.md#changing-your-site)); the change applies once an approver merges it.

**Or let the console open it.** With the console's `changes` actions on,
**Platform › Updates** offers **Open the upgrade as a change** once the feed is
verified, its preflight is green and no release on the way lists a breaking
change. It makes exactly the edit below, as one change waiting for an approval,
and lists in its description what only you can check (steps 1 and 2, and steps
3 and 4 for the kinds of bump that need them). Do those before you approve, then
carry on at step 6
([site forge, "Saving a change from a page"](../administration/site-forge.md#opening-a-change-from-a-page)).

**WORKSTATION ... SITE REPO**

```bash
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
: "${CURRENT_REVISION:?export CURRENT_REVISION first, see Before you begin}"
: "${TARGET_REVISION:?export TARGET_REVISION first, see Before you begin}"
cd "$SITE_REPO"
sed -i.bak "s|targetRevision: $CURRENT_REVISION|targetRevision: $TARGET_REVISION|" \
  bootstrap/applications/*.yaml
rm -f bootstrap/applications/*.bak

git diff --stat
git commit -am "upgrade Tockmox to $TARGET_REVISION"
git push
```

**`sed -i.bak` rather than `sed -i`.** GNU sed and BSD sed disagree about
whether `-i` takes an argument, and the form above is the one that works on both
Linux and macOS.

**Double quotes around the `sed` expression, not single.** The two revisions are
shell variables now, and single quotes would hand `sed` the literal strings
`$CURRENT_REVISION` and `$TARGET_REVISION`, which match nothing and report
nothing.

**Success condition:** the diff touched only `targetRevision` lines, and only
the ones that named the old revision:

**WORKSTATION ... SITE REPO**

```bash
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
: "${CURRENT_REVISION:?export CURRENT_REVISION first, see Before you begin}"
: "${TARGET_REVISION:?export TARGET_REVISION first, see Before you begin}"
cd "$SITE_REPO"
git show --stat HEAD
grep -rc "targetRevision: $TARGET_REVISION" bootstrap/applications/ | sort
grep -rn "targetRevision: $CURRENT_REVISION" bootstrap/applications/ \
  || echo "no old revision left: correct"
```

Every enabled layer's file carries the new revision, and the last command prints
the "correct" line rather than a match.

## 6. Confirm every layer landed on the new revision

**Required.** ArgoCD picks the commit up on its next reconciliation. Waiting is
normal; not landing is not.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${TARGET_REVISION:?export TARGET_REVISION first, see Before you begin}"
: "${TOCKMOX:?export TOCKMOX first: the clone you verified the tag in, step 1}"
kubectl --context="$KUBE_CONTEXT" -n argocd get applications -o \
  custom-columns='LAYER:.metadata.name,REVISION:.spec.sources[0].targetRevision,SYNC:.status.sync.status,HEALTH:.status.health.status'
verified="$(git -C "$TOCKMOX" rev-parse "${TARGET_REVISION}^{commit}")"
echo "verified commit: $verified"
kubectl --context="$KUBE_CONTEXT" -n argocd get applications --no-headers -o \
  custom-columns='LAYER:.metadata.name,REVISION:.spec.sources[0].targetRevision,COMMIT:.status.sync.revisions[0]' \
  | awk -v rev="$TARGET_REVISION" -v want="$verified" '$2 == rev { print $1, ($3 == want ? "synced the verified commit" : "DIFFERENT COMMIT " $3) }'
```

**Success condition:** every row of the first table shows `$TARGET_REVISION`,
`Synced` and `Healthy`. Compare it against the output you saved in
[step 0](#0-write-down-what-you-are-on-now); the only column that should have
changed is the revision. Then every layer in the last lines reads `synced the
verified commit`.

**`DIFFERENT COMMIT` on any layer means stop.** ArgoCD resolved the tag name to
a commit other than the one you verified in step 1, so the tag moved after you
checked it, or your clone and the cluster read different repositories. Do not
roll forward or back on that layer until you know which; report it as a
security issue ([SECURITY.md](../../SECURITY.md)). On a site whose Applications
read a `-vendored` tag ([air-gap step 3](airgap.md#3-vendor-the-upstream-helm-subcharts--required)),
`TARGET_REVISION` is that tag and `TOCKMOX` the clone you made it in.

**Two partial results, and they mean different things:**

- **Some layers on the new revision, some on the old, all `Synced`.** Each layer
  polls independently, so for a few minutes this is correct rather than broken.
  If it persists, force the laggards with
  [day-2 § check which revision each layer is running](../operations/day-2.md#check-which-revision-each-layer-is-running).
- **The revision is new and the sync status is not `Synced`.** The release is
  applied to the Application object and not to the cluster. Go to
  [troubleshooting § application stuck OutOfSync](../operations/troubleshooting.md#application-stuck-outofsync).

## 7. Confirm the workloads actually came up

**Required, and it is a different question from step 6.** `Synced` says ArgoCD
applied the manifests. It says nothing about whether the containers started.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${CURRENT_REVISION:?export CURRENT_REVISION first, see Before you begin}"
: "${TARGET_REVISION:?export TARGET_REVISION first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" get pods -A | grep -Ev 'Running|Completed' || echo "all pods settled"
kubectl --context="$KUBE_CONTEXT" get pvc -A -o \
  custom-columns='NS:.metadata.namespace,NAME:.metadata.name,STATUS:.status.phase' \
  > ~/"tockmox-pvc-after-$TARGET_REVISION.txt"
diff ~/"tockmox-pvc-before-$CURRENT_REVISION.txt" \
     ~/"tockmox-pvc-after-$TARGET_REVISION.txt" \
  || echo "PVC set changed: read the diff above against the release notes"
```

**Success condition**, all three:

- No pod outside `Running` or `Completed`, or the first command prints its
  "all pods settled" line.
- The PVC diff is empty, **or** every difference is one the release notes told
  you to expect. A PVC that disappeared and was not in the notes is a prune you
  did not intend, and [step 2](#2-back-up-what-a-rollback-will-not-bring-back)
  is why you can still recover it.
- The consoles you use load and you can log in. There is no substitute for
  opening one. `kubectl` cannot tell you that SSO still works, because the token
  exchange happens between the console and Authentik and not through the API
  server. If a login fails after an upgrade, start at
  [troubleshooting § SSO login dies at the token step](../operations/troubleshooting.md#sso-login-dies-at-the-token-step-with-a-certificate-verify-failure).

**If a StatefulSet pod is stuck on the old revision**, that is a known shape with
a known fix: [when a broken pod blocks its own fix](#when-a-broken-pod-blocks-its-own-fix).

### The Tockmox UI turns on, on upgrade to 0.9.0

**Read this before you move the revision.** The AI layer's chart turns the
Tockmox UI on by default from 0.9.0, on the image the project publishes
(`ghcr.io/tockmox/tockmox-ui:0.9.0`). What that does to your site depends on
what your `site/values/ai.yaml` says today:

| Your `tockmoxUi.enabled` | After the upgrade |
|---|---|
| `false` | Unchanged: the UI stays off. |
| `true`, with `image` set | Unchanged: your image, as written. Move its tag to 0.9.0 as before, or delete `image` to run the published one. |
| not set (the 0.8 default) | **The UI turns on.** |

If it is not set, choose one before you move the revision:

- **Keep it off.** Add `tockmoxUi: {enabled: false}` to `site/values/ai.yaml`
  (merge it into a `tockmoxUi:` block if you have one) and commit it with the
  revision change. Nothing else to do.
- **Take it.** The pod needs its two Secrets in the AI namespace, or it waits
  in `ContainerCreating` (no other workload is affected). Mint them from your
  site repository with
  `tools/mint-secrets.sh --context "$KUBE_CONTEXT" --only tockmoxui`, commit
  the sealed files with the revision change, then set up its sign-in:
  [the Tockmox UI § Turn it off, or set it up by hand](../administration/tockmox-ui.md#turn-it-off-or-set-it-up-by-hand)
  and [§ Register the UI with Authentik](../administration/tockmox-ui.md#register-the-ui-with-authentik),
  in that page's order. Until the sign-in is set, the UI starts but nobody
  can sign in to it.

**On a disconnected site,** mirror `ghcr.io/tockmox/tockmox-ui:0.9.0` first,
the same way as the other images ([airgap](airgap.md)): with
`global.imageRegistry` set the chart pulls it through your mirror.

**Success condition:** `kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get deploy tockmox-ui`
prints nothing (kept off) or shows `1/1` ready (taken).

### Move Authentik's database to CloudNativePG

**Run on a single-node test cluster,** on 2026-12-28, on 0.9.1-rc1 and the built-in
forge: the move, going back, and the move again. Every account, password and group
was the same after each, and a user from before could sign in. The test had six users.
**Not tested:** an install that began on 0.8, a session that stays signed in across the
move, and step 6.

**Only for an install that runs Authentik on the bundled PostgreSQL**, kept
through the 0.9.0 bump with the two keys at the [top of this
page](#upgrade-to-a-new-release). A fresh 0.9.0 install is already on
CloudNativePG.

**It needs a write freeze.** Authentik is stopped from step 1 to step 5, and
nobody can sign in to any console through it in that window; the consoles'
[break-glass](../administration/identity.md#break-glass-deliberately) logins
still work. **On the built-in forge, two of the changes below need another way to be
approved:** see [approve while sign-in is down](#approve-while-sign-in-is-down). Allow 30 minutes for a
small install. Most of it is waiting for three syncs.

**Before you begin:**

- `tockmox-authentik-db` is sealed and committed
  ([secrets § an install minted before 0.9.0](../administration/secrets.md#an-install-minted-before-090)).
- You took [step 2](#2-back-up-what-a-rollback-will-not-bring-back)'s backup
  of the bundled server's volume. Step 2 below makes a second copy; this one is
  the copy that does not depend on this procedure being right.
- `export KUBE_CONTEXT=YOUR_CONTEXT`, as in [Before you begin](#before-you-begin).
- **If you set `sso.adminUsers`, take it out for the move** and put it back in
  step 5. Its PostSync Job runs Authentik's own code against the database on
  every sync, and on step 3's sync that database is the new, empty one; nothing
  should write to it before step 4 has.

<a id="approve-while-sign-in-is-down"></a>

**Approve while sign-in is down (built-in forge only).** Every change to your site
needs an approval, and approvers sign in through Authentik. Step 1's change is
approved as usual, because Authentik still runs then. The changes of **steps 3 and
5** come while it is stopped, and so does a rollback. Merge those as the forge's own
administrator:

- **The way is [merge a change when nobody can approve
  it](../administration/site-forge-recovery.md#emergency-only-merge-a-change-when-nobody-can-approve-it).**
  It uses the password in the cluster's Secret `tockmox-forge-admin`, and not Authentik.
  Do its three steps once for each change, and make the edit from this page in its step 2.
  Before each new use, move the folder `tockmox-site-recovery` out of the way, because
  the commands make it again.
- **Check it before step 1,** while sign-in still works: do that section's step 1 only, and then
  run `unset FORGE_PASS; kill "$FORGE_FORWARD"`. If the clone worked, you have your way in.
  If it did not, do not stop Authentik.
- **It skips the review.** Ask a second person to read both changes before you start, and
  again in the forge after step 5.
- With your own Git server you sign in there as always, and need none of this.

**Tested for this move,** on 2026-12-28, on a single-node test cluster: these commands merged
the changes of steps 3 and 5 while Authentik was stopped. The console cannot approve them
then: it says that sign-in is unavailable, and does nothing. Signing in to the forge through
Authentik fails too.

**1. Stop Authentik.** Add the replica counts to the block that keeps the
bundled server, commit and push.

```yaml
# site/values/identity.yaml ... added to the two keys that keep the bundled server
authentik:
  server:
    replicas: 0
  worker:
    replicas: 0
```

**Success condition:** after the sync, no Authentik pod is left.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik get pods \
  -l app.kubernetes.io/name=authentik
```

prints `No resources found`. The bundled server is still running.

**2. Dump the bundled server to your workstation, and count its users.** Plain
SQL, the same format as the nightly bridge, whose restore was drilled.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik exec tockmox-identity-postgresql-0 -- \
  sh -c 'PGPASSWORD="$(cat "$POSTGRES_PASSWORD_FILE")" pg_dump -h 127.0.0.1 -U authentik -d authentik' \
  > authentik-move.sql
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik exec tockmox-identity-postgresql-0 -- \
  sh -c 'PGPASSWORD="$(cat "$POSTGRES_PASSWORD_FILE")" psql -h 127.0.0.1 -U authentik -d authentik -tAc "SELECT count(*) FROM authentik_core_user"'
```

**Success condition:** `authentik-move.sql` is megabytes, not bytes (`ls -l
authentik-move.sql`; the nightly bridge's gzip of a six-user instance was 4.7 MB
on 2026-10-10, and this file is not compressed), and the second command prints
a number. **Write the number down**: step 4 must print the same one. The pod name
assumes the identity Application is named `tockmox-identity`, as a generated
site repository names it.

**3. Turn the CloudNativePG database on, with Authentik still stopped.** Replace
the two keys that kept the bundled server with the guard's acknowledgement,
keep the replica counts, commit and push.

```yaml
# site/values/identity.yaml ... during the move
identity:
  database:
    upgrade:
      bundledDataMigrated: true
authentik:
  server:
    replicas: 0
  worker:
    replicas: 0
```

The sync creates `tockmox-authentik-db`, empty, owned by `authentik`, and
prunes the bundled server's StatefulSet and its `pg_dump` CronJob.
`bundledDataMigrated: true` is what lets this sync past the upgrade guard: it
says you hold the data, which after step 2 you do.

**Success condition:** the cluster is healthy and the bundled server's volume
is still there. Kubernetes keeps a StatefulSet's volume claims when the
StatefulSet is deleted, and the bundled chart does not ask otherwise; that
volume is your rollback until step 6.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik get cluster.postgresql.cnpg.io tockmox-authentik-db
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik get pvc data-tockmox-identity-postgresql-0
```

The first reads `Cluster in healthy state`; the second lists the claim `Bound`.

**4. Restore the dump into the new cluster, in one transaction.** PostgreSQL 18
reads a PostgreSQL 17 dump; `ON_ERROR_STOP` and `--single-transaction` mean an
error leaves the database as empty as it was, not half restored.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik exec -i tockmox-authentik-db-1 -c postgres -- \
  psql -U postgres -d authentik -v ON_ERROR_STOP=1 --single-transaction -q < authentik-move.sql
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik exec tockmox-authentik-db-1 -c postgres -- \
  psql -U postgres -d authentik -tAc 'SELECT count(*) FROM authentik_core_user'
```

**Success condition:** the first command prints no `ERROR`, and the second
prints the number you wrote down in step 2. If the restore stopped on an error,
the database is still empty: read the error, and either fix it and run step 4
again or roll back (below).

**5. Start Authentik on the new database.** Delete the replica counts, keep
`bundledDataMigrated: true`, commit and push. Authentik connects to
`tockmox-authentik-db-rw`; the schema is the one it left, so it has no
migration to run.

**Success condition:** sign in to a console through Authentik as a user that
existed before step 1. A green pod is not this condition: an Authentik on an
empty database is healthy too, and only an existing user signing in tells the
two apart. Then confirm the first base backup and the archive in
[backup and restore § 4](../operations/backup-restore.md#4-prove-a-backup-now-not-at-0300--required),
reading `tockmox-authentik` and `tockmox-authentik-db` for the namespace and
cluster.

**6. After a release on the new database, delete the old volume.** Until then
it is the rollback. Remove it when you no longer want to go back:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik delete pvc data-tockmox-identity-postgresql-0
```

`bundledDataMigrated: true` can stay; with no bundled volume left the guard
passes either way. The bridge's last seven dumps stay in the object store under
`authentik-db/` until you delete them.

**Rolling back, before step 6.** Put the two keys that keep the bundled server
back in place of `bundledDataMigrated` and push. The bundled StatefulSet is
recreated under its old name and binds its old volume, with the data as it was
at step 1; anything Authentik wrote after step 5 is not in it. Argo CD leaves the
CNPG cluster running.

**Before you try the move again,** do two things:

1. Delete the CNPG cluster, because the move needs an empty one:
   `kubectl -n tockmox-authentik delete clusters.postgresql.cnpg.io tockmox-authentik-db`.
2. In step 3, give the new cluster a new archive name, and keep it afterwards. Use one
   you have not used before:

   ```yaml
   # site/values/identity.yaml ... only on a second try, beside `upgrade:`
   identity:
     database:
       backup:
         serverName: tockmox-authentik-db-r1
   ```

**Without the new name the new database has no backups.** The first cluster's archive is
still in the object store, and the new one cannot write to the same place. Sign-in works
and Argo CD shows `Healthy`, so only the backup check in step 5 shows it. If you
are already there, add the name now: on the test cluster archiving began within minutes, and
the backup in step 5 then completed.

### The LiteLLM migrations Job becomes an Argo CD hook, and a backup runs first, on upgrade to 0.9.0

**Only if you run the model gateway (`apps.litellm`).** Two things change in
`tockmox-ai`, and neither needs an edit in your site repo.

**1. The migrations Job is LiteLLM's own, as a `Sync` hook.** Until 0.9.0
`tockmox-ai` rendered its own copy, named after its pod template
(`tockmox-ai-litellm-migrations-<10 hex>`, see the 0.8.0 section below). From
0.9.0 the vendored `litellm-helm` renders it, under the fixed name
`tockmox-ai-litellm-migrations`, with the annotations
`argocd.argoproj.io/hook: Sync` and
`argocd.argoproj.io/hook-delete-policy: BeforeHookCreation`. Argo CD deletes the
previous Job and creates a new one on every sync, so a LiteLLM image bump re-runs
the migrations without the `field is immutable` failure. It is a `Sync` hook, not
`PreSync`, because a `PreSync` Job would run before the sync phase creates the
CNPG Cluster it needs, which deadlocked on the 2026-08-15 install.
`tools/check-upgrade-safety.sh` F1 asserts the shape on every render, and the
chart refuses `litellm.migrationJob.enabled: false` and the subchart's own hook
switches.

On this upgrade ArgoCD creates the new Job and prunes the old hash-named one. If
you sync without prune the old one stays, `Completed` and inert; delete it:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get jobs -o name \
  | grep -E '^job\.batch/tockmox-ai-litellm-migrations-[0-9a-f]{10}$' \
  | xargs -r kubectl --context="$KUBE_CONTEXT" -n tockmox-ai delete
```

If you install with plain `helm upgrade` and not Argo CD, the Job is an ordinary
object with a fixed name, and a LiteLLM image bump fails on `field is immutable`
until you delete it (`kubectl -n tockmox-ai delete job tockmox-ai-litellm-migrations`).
The hash name protected that path; the hook annotations are what protect the
Argo CD path, and Tockmox's supported install is Argo CD.

**2. A version change takes a database backup before it is applied.** A
`PreSync` hook Job, `tockmox-pre-upgrade-backup`, compares the version running in
the cluster with the version the new render is about to run. If LiteLLM's differs
it creates a CloudNativePG `Backup` of the gateway's database
(`tockmox-litellm-db-pre-<version>-<timestamp>`), waits until it is `completed`,
and only then lets the sync go on. A `Backup` that fails is taken again after 30
seconds, six tries in all, because the same upgrade can restart the backup store.
If none has completed after six tries, or in
`modelGateway.upgradeBackup.timeoutSeconds` (900), the Job fails, the sync fails,
and nothing of the new version is applied: the old pods keep running. On a first
install, or when the version has not changed, the Job logs that and does nothing.

Read what it did:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get backups.postgresql.cnpg.io \
  -l tockmox.com/pre-upgrade-backup=true
```

To go back to this backup, follow
[restore to before an upgrade](../operations/backup-restore.md#restore-to-before-an-upgrade).
A restore with no recovery target replays the archive to its end, this release's
migrations included.

**Success condition.** One `Backup` per upgraded database, `completed`. A `failed`
one beside it is an earlier try. The hook
Job's own log (`kubectl -n tockmox-ai logs job/tockmox-pre-upgrade-backup` while it
runs) ends `pre-upgrade backup: done.`

Open WebUI's shipped database is a SQLite file on its volume, which a CNPG
`Backup` cannot capture. When Open WebUI's version differs, the same Job copies
that file inside the console's running pod, opens the copy, checks every page of
it, and refuses the upgrade if any of that fails. The console keeps working while
it runs. The copy stays on the console's volume, in `pre-upgrade/`, so the volume
needs free space for one more copy of the database; the Job says so when there is
not enough. Two copies are kept (`modelGateway.upgradeBackup.openWebuiFile.keep`).
Going back to one:
[restore the console's database](../operations/backup-restore.md#restore-the-consoles-database).

A site that moved Open WebUI's database to CNPG names the Cluster in
`modelGateway.upgradeBackup.openWebuiClusterName` and gets the CNPG step. If you
moved it and name nothing, the Job refuses the upgrade and says so.

**Authentik's database gets the same backup** before a new Authentik version starts, by a
Job of the same name in `tockmox-authentik`. It applies while that database is on
CloudNativePG with its backups on. With backups off there is no Job and no backup, and the
`TockmoxIdentityDatabaseUnbacked` alert is already firing. The bundled PostgreSQL server
is not covered: its nightly dump is.

**Do you name Authentik's version yourself**, in `authentik.global.image.tag`? Then do not
change it in the same commit as the move to 0.9.1. Argo CD can apply your new settings with
the old chart first, and the old chart has no such Job. Move to 0.9.1, wait until
`tockmox-identity` is `Synced` and `Healthy`, and then change the version.

To upgrade without the hook, for databases covered some other way or while the
object store is down, set `modelGateway.upgradeBackup.enabled: false`, or
`identity.database.upgradeBackup.enabled: false` for Authentik's. To upgrade
without the console's copy only, for a console that no longer starts, set
`modelGateway.upgradeBackup.openWebuiFile.enabled: false`, after backing up its
volume.

### Open WebUI 0.14 does not go back without a restore (0.9.0)

Three things change for you and the people who use the console:

- **It is one way.** 0.14 changes the database when it first starts, and an older
  Open WebUI does not start on the result. The way back is the full backup you took
  before the upgrade ([roll back](#roll-back)). The copy taken for you, as above, is
  a second line of defence: it is on the console's own volume and does not survive
  losing it.
- **Everyone signs in again.** Browser sessions from before the upgrade end. A
  script that used a token copied from a browser session needs an API key instead.
- **"Open WebUI Access" is off for connected machines that never saved a choice.**
  With it off, commands and coding agents on that machine cannot act as your Open
  WebUI account. An admin turns it on per machine connection.

If you run more than one replica of the console, scale it to one before the
upgrade: two versions must not run on one database.

### Moving from an earlier 0.9.0 release candidate

**Only if you run a candidate, such as `v0.9.0-rc3`.** Coming from 0.8.7, skip this.

1. **Restart the chat console once,** after every layer is `Synced` and `Healthy`.
   Until you do, administrators can still open other people's chats. The setting
   that closes them is read only when the console starts, and an upgrade from a
   candidate may not restart it:
   `kubectl -n tockmox-ai rollout restart statefulset/tockmox-ai-open-webui`.
   Then wait until
   `kubectl -n tockmox-ai rollout status statefulset/tockmox-ai-open-webui`
   finishes.
2. **Check it:**
   `kubectl -n tockmox-ai exec tockmox-ai-open-webui-0 -c open-webui -- printenv ENABLE_ADMIN_CHAT_ACCESS`
   prints `false`. If it prints nothing, you set `open-webui.extraEnvFrom` yourself:
   add the ConfigMap `tockmox-ai-openwebui-env` to your list, and restart again.
   If you turned `openWebUI.adminChatAccess.enabled` on, it prints `true`.
3. **Change the Tockmox console's image,** if you set `tockmoxUi.image` for the
   candidate. Name the new candidate, or remove the line for the final release. Do
   it in the same change as the new revision.

[What a chat administrator can see](../administration/identity.md#what-a-chat-administrator-can-see-of-other-peoples-chats)
says what this setting does not cover.

### Longhorn 1.13.1 is one way, and moves your volumes' engines (0.9.0)

0.8.7 ships Longhorn 1.13.0. **Do not go back to it by changing the revision:**
Longhorn does not support a downgrade. The way back is the
[full backup](#before-you-upgrade-take-a-full-backup).

**Before you upgrade,** check that no volume is `degraded` or `faulted`:

**WORKSTATION ... CLUSTER**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-platform get volumes.longhorn.io \
  -o custom-columns='VOLUME:.metadata.name,STATE:.status.state,HEALTH:.status.robustness,ENGINE:.status.currentImage'
```

A detached volume shows `unknown`, which is fine.

**After the upgrade,** each volume moves to the new engine by itself, one at a time
on each node. An attached, healthy volume stays in use while it moves.

**Success condition:** the same command shows `longhorn-engine:v1.13.1` for every
volume. One that still shows `v1.13.0` works, but does not have the fix yet. It
moves once it is healthy or detached. A volume with `strict-local` data locality
moves only while it is detached.

**To choose the moment yourself,** set this in your platform values before you
upgrade, then upgrade each volume's engine in the Longhorn console:

```yaml
longhorn:
  defaultSettings:
    concurrentAutomaticEngineUpgradePerNodeLimit: 0
```

### Private AI you turned off earlier: check before you upgrade (0.9.0)

**Required if Private AI is off in your site.** That means `capabilities.aiPlane.enabled` is `false`, or both `apps.openWebui.enabled` and `apps.litellm.enabled` are `false`. Otherwise skip this section.

On 0.8.7, with the Tockmox UI off, turning Private AI off did nothing: Argo CD refused to empty the layer, and the chat console kept running. 0.9.0 turns the Tockmox UI on, so the switch takes effect. The first sync would delete your chats and the model gateway's database, so the layer stops before it changes anything ([what to do then](#a-layer-stopped-on-a-keep-data-job-090)). The steps below avoid that stop.

**If Private AI is off during the upgrade, its databases later move to the new version with no backup first.** So turn it on before you upgrade if you want to keep it.

1. **Before you upgrade,** see whether anything is left:

    **WORKSTATION ... CLUSTER**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
    kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get pvc,clusters.postgresql.cnpg.io
    ```

    If the list shows neither `tockmox-ai-open-webui` (your chats) nor `tockmox-litellm-db` (the gateway's database), there is nothing to save. Leave Private AI off, skip the steps below, and upgrade.

2. If it shows either one and you want to keep it, turn Private AI back on: set `capabilities.aiPlane.enabled: true`, and remove the two `apps` lines above if you set them. Apply the change.

3. Wait until `tockmox-ai` is `Synced` and `Healthy` in Argo CD. It reads `OutOfSync` until Argo CD has seen your change. **Do not upgrade before that.**

4. Upgrade, with Private AI still on.

5. To turn it off again afterwards, first check that both are protected:

    **WORKSTATION ... CLUSTER**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
    kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get \
      pvc/tockmox-ai-open-webui clusters.postgresql.cnpg.io/tockmox-litellm-db \
      -o custom-columns='NAME:.metadata.name,KEPT:.metadata.annotations.argocd\.argoproj\.io/sync-options'
    ```

    Both lines must say `Prune=false`. If one says `<none>`, leave Private AI on: that sync has not finished. When both say it, you can turn Private AI off, and your chats and the database stay.

**Not checked:** a volume or database you added yourself through a chart's `extraResources`, or by turning on Ollama or Pipelines. The layer does not stop for it, and it gets no protection of its own. Mark each one yourself **before you upgrade** with Private AI off, and before you turn it off later: `kubectl -n tockmox-ai annotate --overwrite pvc/YOUR_VOLUME_CLAIM argocd.argoproj.io/sync-options=Prune=false argocd.argoproj.io/compare-options=IgnoreExtraneous`. For a database, put `clusters.postgresql.cnpg.io/YOUR_DATABASE` in place of the volume.

**Tested once,** on 2026-12-23, on a single-node test cluster, from 0.8.7 to a 0.9.0 pre-release. With these steps, a marked chat survived the upgrade, and survived turning Private AI off and on again. Without them, that pre-release deleted the chats' claim and the gateway's database within a minute. The stop was added after that, and tested on 2026-12-24 on two single-node test clusters. Both layers stopped, nothing was deleted, and the printed commands kept the chat, the gateway's keys and the saved workflow.

**Did you already upgrade, and your chats are gone?** Do not reinstall, and delete nothing unless a step here tells you to. Your chats' volume is probably still there. A volume on the `longhorn` class that was made on 0.7.1 or later is kept when its claim is deleted, unless you changed `longhorn.persistence.reclaimPolicy`. An older one, or one on `local-path`, is not. If you use another storage class, step 1 below shows it.

1. Leave Private AI off for now. Follow [a volume was deleted](../operations/backup-restore.md#a-volume-was-deleted), steps 1 to 3, for the claim `tockmox-ai-open-webui` in the namespace `tockmox-ai`. Step 1 shows whether the volume was kept. **If step 2 there shows a claim,** stop after it and go to "Did you turn Private AI back on" below.
2. Turn Private AI back on, as in step 2 of the list above. Argo CD makes the claim again, and it takes your old volume. This replaces step 4 there.
3. Do step 5 there, and open one of your old chats.

**Did you turn Private AI back on before you read this?** Then there is a new, empty claim. Keep Private AI on, or turn it on if it is off, and follow all five steps there instead. Pick the older volume, which reads `Released`. In step 4 the pod is `tockmox-ai-open-webui-0`. Chats written since then stay on the newer volume, which is kept too.

The first way was tested in the same run, and the marked chat came back. The second way was not tested. The gateway's database starts empty, without its keys and spending. To get those back, see [the gateway's database](../operations/backup-restore.md#the-gateways-database-is-lost-or-damaged).

### A layer stopped on a keep-data Job (0.9.0)

**You are in this case if** the sync of `tockmox-ai` or `tockmox-devops` failed on a Job whose name ends in `-keep-data`. Private AI or Workflow automation is off, and going on would delete what it saved. Nothing in that layer was changed.

On 0.8.7, turning Workflow automation off did nothing either: Argo CD refused to empty the layer. The first sync of 0.9.0 carries it out, and stops first if there are workflows that are not marked to be kept.

The Job says what it found, and prints the command that keeps it:

- Private AI: `kubectl -n tockmox-ai logs job/tockmox-ai-keep-data`
- Workflow automation: `kubectl -n tockmox-devops logs job/tockmox-devops-keep-data`

Then choose:

- **To keep what you saved,** run the command it prints, then press **Sync** with **Prune** ticked on that application in Argo CD. The programs go and your data stays.
- **To keep using it,** turn the capability on again.
- **To delete it,** delete it yourself, then press **Sync** with **Prune** ticked.

### The restore-drill register moved out of the ConfigMap (0.9.0)

**Only if you run a restore drill** (`modelGateway.database.backup.restoreDrill`,
and the identity database's, both on by default with backups). Nothing needs an
edit in your site repo, and old rows are **not** carried across.

Until 0.9.0 each drill wrote its dated PASS or FAIL row into a ConfigMap,
`tockmox-restore-drill-register`, in its own namespace, cut to the last 24 rows.
From 0.9.0 each run writes one JSON object to the `tockmox-drill-register` bucket
of the shipped Garage and reads it back ([backup and restore](../operations/backup-restore.md#the-scheduled-drill-repeats-this-weekly)
describes the object). It is a hard cut: the drills do not write the ConfigMap any
more, nothing in the product reads it, and the drills' Role no longer grants
access to ConfigMaps.

What happens on the upgrade:

1. The platform sync's bootstrap Job (a PostSync hook) creates the bucket, a key
   with read and write on that bucket only, and the Secret
   `tockmox-drill-register-credentials`, and copies the Secret to `tockmox-ai` and
   `tockmox-authentik`. It never overwrites a Secret that exists. It runs after the
   platform layer syncs, so a drill that starts between the AI or identity layer
   syncing and that Job finishing has no Secret to mount: its pod does not start
   and the Job fails at its deadline, which `TockmoxRestoreDrillFailed` reports.
   The drills run weekly (Mondays), so this needs a coincidence; if it happens,
   delete the failed Job and run the CronJob once by hand.
2. The model gateway's network policy gains one rule, allowing the drill pod to
   reach Garage's S3 port. The identity namespace has no egress policy.
3. The first drill after the upgrade writes the first object. Until then the
   register is empty, so a script or a habit that looked for the latest PASS in
   the ConfigMap finds the old rows and nothing newer.

The old rows stay where they are, in the ConfigMaps of `tockmox-ai` and
`tockmox-authentik`, unchanged and no longer updated. Argo CD does not prune them
(the chart never rendered them; the drill created them at run time). To keep the
history, save each with `kubectl -n <namespace> get configmap
tockmox-restore-drill-register -o yaml` into the site repository's records before
removing it with `kubectl -n <namespace> delete configmap
tockmox-restore-drill-register`; to drop it, delete it. A register object is
read with the command in [backup and restore](../operations/backup-restore.md#the-scheduled-drill-repeats-this-weekly).

A site that keeps its own S3 and declined Garage (`capabilities.dataProtection`
off, or `garage.drillRegister.enabled: false`) has no register bucket or Secret
from the platform layer. Point `restoreDrill.register.endpoint`, `.bucket` and
`.credentialsSecretName` at the store and create the Secret
(`ACCESS_KEY_ID`, `ACCESS_SECRET_KEY` and `REGION`, the region the store signs
for) yourself; a drill with no Secret to mount fails its Job.

### The Garage bootstrap deletes keys no Secret holds (0.9.0)

From 0.9.0 the platform layer's bootstrap Job (a PostSync hook, so on every
platform sync) keeps one Garage key per name: `tockmox-backups` and
`tockmox-drill-register`. It deletes every key of those names that the Secret in
the platform namespace does not hold, and it brings each copy of a Secret
(`tockmox-garage-credentials` and `tockmox-drill-register-credentials` in their
copy namespaces, and `tockmox-longhorn-backup`) to the key in its source.

On the first sync after the upgrade that means:

- A key left by an earlier rotation, or by a bootstrap run that died between
  creating the key and writing the Secret, is deleted. Each deletion is a line in
  the Job's log (`deleted key ... no Secret holds it`). Before 0.9.0 those keys
  kept read and write on their bucket.
- A copy that holds a different key from its source (a source Secret that was
  deleted and re-minted by hand) is updated to the source's key. A drill Job reads
  its Secret when it starts. Whether a running database backup picks up a changed
  Secret without a restart is not proven here; take a backup by hand after the
  sync ([backup and restore § 4](../operations/backup-restore.md#4-prove-a-backup-now-not-at-0300--required)).
- Anything outside the cluster that holds one of the deleted keys stops working.
  If you gave a `tockmox-backups` or `tockmox-drill-register` key to a tool
  outside the cluster, mint that tool a key of its own under another name before
  you upgrade.

Rotating one of these keys is unchanged: delete the Secret in the platform
namespace and sync the platform layer
([backup and restore](../operations/backup-restore.md#rotating-the-shipped-stores-keys)).

### The LiteLLM migrations Job gets a new name on upgrade to 0.8.0

**Only if you run the model gateway (`apps.litellm`). Nothing to do if your
`tockmox-ai` Application prunes**, which the generated site repo's does.

From 0.8.0 the migrations Job is rendered by `tockmox-ai` itself and named after
its own pod template: `tockmox-ai-litellm-migrations-<10 hex>`. A change to the
template, including a LiteLLM image bump, is a new Job with a new name, so it can
no longer fail with `field is immutable` the way the 0.7.0 upgrade below did, and
a LiteLLM bump's schema migrations run on their own. On this upgrade ArgoCD
creates the new Job, the migration runs (on an unchanged schema it applies
nothing and exits), and the old `tockmox-ai-litellm-migrations` is pruned.

If you sync `tockmox-ai` by hand without prune, the old Job stays, `Completed`
and inert, and the Application shows it as needing a prune. Sync once with
prune, or delete it:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai delete job \
  tockmox-ai-litellm-migrations --ignore-not-found
```

**Success condition.** One migrations Job, `Complete`:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get jobs \
  -l app.kubernetes.io/component=migrations
```

The same release runs the gateway and the Job as uid 1000 on a read-only root
filesystem, so the gateway restarts once on this sync. If you mount
[your own gateway hooks](../usage/ai-plane.md#load-your-own-gateway-hooks) and
one of them writes to the container filesystem, it now fails with `Read-only
file system`; write under `/scratch` instead.

### A Job's `ttlSecondsAfterFinished` does not change on an upgrade

**Only if you run the model gateway (`apps.litellm`), and only when upgrading
from 0.6.0-rc2 or earlier.**

`ttlSecondsAfterFinished` is immutable on an existing Job. The chart stopped
setting a TTL on the LiteLLM migrations Job, because a GitOps-managed Job with
ANY finite TTL churns forever: the TTL deletes it, ArgoCD sees an object in
desired state and absent from the cluster, `selfHeal` recreates it, it runs
again. Measured at twelve recreations in 55 minutes.

**The new chart cannot apply that change to a Job that already exists**, so on an
upgrade the fix is correct in the repo and inert on the cluster. Delete the Job
once; ArgoCD recreates it from the new manifest with no TTL.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai delete job \
  tockmox-ai-litellm-migrations --ignore-not-found
```

**Success condition.** After ArgoCD's next sync the Job exists again and the
field is gone.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get job \
  tockmox-ai-litellm-migrations \
  -o jsonpath='{.spec.ttlSecondsAfterFinished}{"\n"}'
```

Prints an empty line. If it prints `120` the old Job is still there, or the
repo-server has not re-rendered yet.

**Read this from `events`, not from `get jobs`.** While it is churning the Job
exists for roughly thirty seconds in every three hundred, so a single `get`
lands in the gap nine times out of ten and reports the problem gone.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get events \
  --field-selector involvedObject.name=tockmox-ai-litellm-migrations \
  --sort-by=.lastTimestamp | tail -5
```

Repeated `SuccessfulCreate` lines on a ~300-second spacing are the churn. One
`SuccessfulCreate` followed by one `Completed`, and nothing after, is settled.

### The LiteLLM migrations Job must be deleted once on upgrade to 0.7.0

**Only if you run the model gateway (`apps.litellm`), and only when upgrading
from 0.6.2 or earlier.**

Upgrading from 0.6.2 straight to 0.8.0 or later does not need this step: the
0.8.0 Job has a new name, so the old one is pruned rather than patched (see
[the section above](#the-litellm-migrations-job-gets-a-new-name-on-upgrade-to-080)).
That path was not itself measured; the 0.7.2 to 0.8.0 upgrade was.

The 0.7.0 chart adds one optional volume (`tockmox-hooks`, for
[site LiteLLM hooks](../usage/ai-plane.md#load-your-own-gateway-hooks)) to the
migrations Job's pod template, even when you have no hooks. A Job's
`spec.template` is immutable once the Job exists, so ArgoCD reports
`field is immutable` on `tockmox-ai-litellm-migrations`, retries five times and
stops: the layer sits `OutOfSync` with the operation `Failed`. Nothing is lost;
the proxy keeps running. Measured on a lab upgrade from 0.6.2, 2026-09-30.

**The chart cannot do this for you.** The vendored litellm-helm subchart (re-read at 1.105.1)
puts no parent-settable annotation on the Job's own metadata (its
`migrationJob.annotations` land on the pod template), so `Replace=true` cannot
be attached without forking a template. Its ArgoCD hook switch would make the
Job a PreSync hook, and that deadlocks against the database this same
Application creates (see the comment on `migrationJob` in
`charts/tockmox-ai/values.yaml`). What the repository does instead is refuse to
change the Job's shape silently: `tools/check-upgrade-safety.sh` fails when the
rendered pod template moves, until this step is revisited.

**Do the delete AFTER you push the new revision, not before.** With `selfHeal` on
(the default in the generated site repo), ArgoCD recreates a deleted Job from
the revision it currently has. Deleting before the push gets you the OLD
template back within about a second (measured 2026-09-30: recreated 1 s
later), and the sync that follows the push fails exactly as if you had done
nothing. Once ArgoCD has the new revision, the same recreation uses the NEW
template, so the delete works. The moment to delete is the first failure, and
that is also the cheapest procedure that is correct under `selfHeal`: it needs
no second commit and does not touch the Application's sync policy. (Pausing
`selfHeal` on `tockmox-ai` around the delete also works, but costs two commits
to the site repo and a wait for each.) The Job is idempotent; the new one runs
the migration again and exits.

After you have pushed the new revision (section 5), run the block below: it
waits for `tockmox-ai` to report the immutable-Job error, then deletes the Job.
ArgoCD polls the repository on an interval, so allow up to about five minutes
after the push before the first error appears. Measured on the lab, 2026-09-30:
4 m 53 s from the push to the first operation (an earlier push there was picked
up in about one minute). The block simply waits, so a slow pickup costs you
nothing but time.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
until kubectl --context="$KUBE_CONTEXT" -n argocd get application tockmox-ai \
  -o jsonpath='{.status.operationState.message}' | grep -q 'field is immutable'
do sleep 10; done
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai delete job \
  tockmox-ai-litellm-migrations --ignore-not-found
```

The operation is still retrying at that point, so the next attempt creates the
Job from the new template and the Application goes `Synced` without another
command.

What you will see, as measured on the lab on 2026-09-30: the operation makes
five retries in the first 2 m 38 s, then waits about 2 m 40 s before one more
attempt, so it is still trying for a little over five minutes after the first
error. The wait loop above ends at the first poll that finds
`field is immutable` in the operation message. In the lab the message was still
there after the fifth retry, while the operation waited for its next attempt, so
the loop also ended when it was started late (seen once). In the lab the delete ran
after the fifth retry and the extra attempt, about 2 m 10 s later, created the
Job from the new template and the operation `Succeeded`. **Do not plan on that
extra attempt.** It was seen once, and what the operation does when nothing is
deleted at all (whether it ends `Failed`, and when) was not observed. Delete
promptly.

Timings for the whole layer, from the same run: the layer was `Synced` and
`Healthy` 10 m 46 s after the push, of which 4 m 53 s was ArgoCD noticing the
push and 2 m 9 s was waiting for that last attempt after the delete. The
"under three minutes" measured earlier is the case where the delete lands during
the fast retries. In the lab (2026-09-30) the
Job was recreated 10 seconds after the delete, the operation read `Succeeded`
4 seconds after that, and the whole upgrade of the layer finished under three
minutes after the push.

**If the operation already shows `Failed`** (you were away for more than five
minutes; this `patch operation` fallback is for a `Failed` operation only, not
for one that is still retrying), the delete alone does nothing: ArgoCD does not retry a Failed
operation by itself, and did not in the lab for the 60 seconds we watched.
Start a sync after the delete:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n argocd patch application tockmox-ai \
  --type merge -p '{"operation":{"sync":{"prune":true}}}'
```

(`argocd app sync tockmox-ai` or the UI's Sync button do the same.) In the lab
this recreated the Job within a second and the layer was `Synced` and `Healthy`
in 41 seconds.

**Success condition.** `tockmox-ai` is `Synced` and `Healthy`, its operation
`Succeeded`, and the Job exists and shows `Complete`.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context="$KUBE_CONTEXT" -n argocd get application tockmox-ai \
  -o jsonpath='{.status.sync.status} {.status.health.status} {.status.operationState.phase}{"\n"}'
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get job \
  tockmox-ai-litellm-migrations \
  -o jsonpath='{.status.succeeded}{"\n"}'
```

Prints `Synced Healthy Succeeded`, then `1`.

### The Loki gateway on an upgrade to 0.7.0

**Only on a single-node cluster, and only if you take a chart older than this
fix.** The Loki chart's gateway Deployment defaulted to a required
`podAntiAffinity` on hostname and a `RollingUpdate` strategy that surges. On
one node the surge pod cannot schedule beside the old one, so the rollout never
finishes. In the same release the gateway Service's port was renamed
(`http-metrics` to `http`), so the old pod stops being an endpoint: the Service
had no endpoints for about 34 minutes in the first lab run, Alloy logged
`no retries left, dropping data`, and `tockmox-observability` went Degraded.

The chart now keeps `RollingUpdate` but sets `maxSurge: 0` and
`maxUnavailable: 1`, so the old pod is removed before the new one is scheduled,
and makes the anti-affinity *preferred* rather than required
(`charts/tockmox-observability/values.yaml`, `loki.gateway`). A single-node
upgrade completes and a multi-node install still spreads replicas. Both changes
are needed: setting `loki.gateway.affinity: null` alone is not enough, because
the old pod still carries the required rule and repels the new one.

**Why not `Recreate`.** The first fix for this used `strategy.type: Recreate`.
Applied over a live 0.6.2 Deployment it is rejected by the API server under
ArgoCD's ServerSideApply (`spec.strategy.rollingUpdate: Forbidden: may not be
specified when strategy type is 'Recreate'`), because the live object still
carries the `rollingUpdate` block it was defaulted with, and the chart cannot
send a `null` to clear it (Helm 3 drops the key before it renders). The
Deployment then never rolled, the renamed Service port had no endpoint, and
the gateway was down for 9 min 25 s until the Deployment was deleted by hand.
Changing only the two numbers of a `RollingUpdate` strategy is an ordinary
field update and applies cleanly. If you run the first fix (`Recreate`) and it
is stuck, delete the gateway Deployment by name once; ArgoCD recreates it.

**What you will see.** Measured on a lab cluster (2026-09-30), from a
Deployment staged in the 0.6.2 shape (25% surge, required anti-affinity,
old port name): no manual action, `tockmox-observability` operation
`Succeeded`, and the gateway Service answered nothing for about 38 seconds
(the old pod's shutdown plus the new pod's start, sampled once a second from a
pod in the namespace). Logs sent in that window are retried by Alloy for a
gap this short (INFERRED, not measured). A multi-node cluster with
`gateway.replicas` above 1 loses one gateway at a time instead of surging.
If you want surging back, set `loki.gateway.deploymentStrategy.rollingUpdate.maxSurge`
and restore the required rule in your own values.

The staged run approximated the 0.6.2 object with a test port name. The 0.7.0
release gate then ran the whole upgrade over a restored 0.6.2 install
(2026-10-01): `tockmox-observability` converged with no retry and no manual
step, and the Loki volume kept its ID. **Not measured:** whether log ingestion
paused while the gateway rolled on that run.

### Do not move an existing namespace into `garage.createCredentialsNamespaces`

**Only if you are tempted to set the key on an install that already runs the
application.** 0.7.0 adds `garage.createCredentialsNamespaces` to the platform
layer: a namespace named there is created by `tockmox-platform` early in the
install, so the object-store credentials can be copied into it before your
application syncs. Its comment in `charts/tockmox-platform/values.yaml` tells
you to delete the Namespace object from your application's own manifests,
because two Applications that both declare one Namespace fight over it.

On a new site that is right. **On an existing install it deletes the
namespace.** The Application that used to declare the Namespace prunes, so when
the Namespace leaves its manifests ArgoCD deletes it, and everything in it goes
with it, volumes included. Measured on a lab cluster (2026-10-01): a restored
0.6.2 install synced a site whose `news` Namespace manifest had been removed for
this key, and about 25 s after the API answered, `site-apps` pruned
Namespace/news and it went `Terminating` with Miniflux and its database inside.

**What to do:** nothing. Leave the key empty, which is its default, and keep the
Namespace in your application's manifests; the namespace already exists, so the
credentials reach it as they did on 0.6.2. The upgrade leg of the 0.7.0 release
gate did exactly that, and the namespace, its pods and their restart counts were
unchanged.

**If you want the platform layer to own a namespace you already run anyway,**
make the application stop pruning it first, in two separate syncs:

1. Add the annotation `argocd.argoproj.io/sync-options: Prune=false` to that
   Namespace in your application's manifests, push, and wait until the
   Application reads `Synced`.
2. Only then remove the Namespace from the manifests and add its name to
   `garage.createCredentialsNamespaces`, in one commit.

**Success condition:** after the second sync,
`kubectl --context="$KUBE_CONTEXT" get namespace <name>` prints `Active` and the
same `AGE` as before. **Not measured:** this two-sync handover itself; the lab
measured the failure and the leave-it-alone path, not the move.

### The docs need one command after an upgrade, and a site sync is a CronJob

**After the `tockmox-platform` Application is `Synced` and `Healthy` at the new
revision, publish the product documentation from a checkout at the new tag.** The
docs are not in a container image and no
Application carries them; `tools/publish-docs.sh` builds them from your checkout
and copies them into the docs bucket through a short-lived pod. Until you run
it, the docs site serves the previous version (or, on a cluster that never had
them, a one-page placeholder). Stale documentation is cosmetic: no data and no
function depends on it.

**WORKSTATION ... TOCKMOX CHECKOUT**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${TARGET_REVISION:?export TARGET_REVISION first, see Before you begin}"
git checkout "$TARGET_REVISION"
./tools/publish-docs.sh --context "$KUBE_CONTEXT" --config tockmox.yaml --wait 600
```

`tockmox.yaml` is the installer config your site was generated from (it names
`tockmox.revision`); without it, pass `--revision "$TARGET_REVISION"`. The script
refuses a checkout that is not that revision. **To see whether the docs are
current**, read the marker the last publish wrote and compare its `ref` with the
revision you run:

```sh
curl -fsS https://docs.int.example.com/.tockmox-docs-version
```

It prints `{"ref":...,"commit":...,"tree_sha256":...}`, and no such object
means the docs were never published (the placeholder is showing). The procedure,
what the script refuses, and the air-gapped variant (`--site DIR`) are in
[Publishing the product documentation](../administration/serving-static-sites.md#publishing-the-product-documentation).

**If you ran a 0.7.0 candidate that served the docs from an image**, nothing of
that remains to clean up except possibly an old Job: no Tockmox image was ever
published, so no cluster pulled one, and the key that named it
(`garage.web.docs.image`, `content.docs`) is gone. A values file that still sets
either is refused by the chart's schema; delete the key. If your install carried
a `tockmox-garage-sync-docs` CronJob or Job from a candidate, delete it by name
(`kubectl -n tockmox-platform delete cronjob tockmox-garage-sync-docs`); the
bucket and its contents stay.

The rest of this section applies to a site of your own with a `content.image`.
Each such site is filled by a CronJob, `tockmox-garage-sync-<name>`
(`garage.web.syncSchedule`, hourly at minute 23 by default). A sync whose image
cannot be pulled ends in `ImagePullBackOff`, which does not fail a Pod, so each
run fails only when its `activeDeadlineSeconds: 900` expires.

**That failure is not a sync failure.** In 0.7.0 candidates before this change
the sync was a PostSync hook Job. A failed hook fails the whole ArgoCD sync
operation, ArgoCD retried it five times with a full re-sync of the platform
Application each time, and the operation stayed `Running` for about 100 minutes
(03:38 to 05:18 UTC in the lab) before it ended `Failed`; no other operation on
`tockmox-platform` could start meanwhile. As a CronJob, the Application is
`Synced` and `Healthy` as soon as the CronJob exists, the operation `Succeeded`
in about a minute in the lab, and a run that cannot pull its image shows up as
a failed Job in `tockmox-platform` and nowhere in ArgoCD.

**Make sure your content image exists BEFORE you list the site.** Check that the
tag resolves first (`docker buildx imagetools inspect <image>:<tag>`). If it
does not, the site stays empty and every scheduled run, and the run started at
install, fails at its 15-minute deadline (lab, 2026-09-30: the Job pod sat in
`Init:ImagePullBackOff`).

Content reaches the bucket at the next scheduled run, not at sync time, with
one exception. The `tockmox-garage-bootstrap` Job also starts one run of each
such site's CronJob when it finishes (`garage.web.syncAtInstall`, on by
default), in a Job named `tockmox-garage-sync-<name>-<chart version>`, once per
chart version; you will see it in `tockmox-platform` after an upgrade if you have
a site with a content image. It is best effort and never fails the bootstrap
Job. To publish one now (shown for a site named `handbook`):

**WORKSTATION**

```sh
kubectl --context YOUR_KUBECONTEXT -n tockmox-platform create job \
  --from=cronjob/tockmox-garage-sync-handbook sync-now
```

**Changing any `garage.web` value restarts `tockmox-garage-0`.** On the lab
(2026-09-30) each change to those keys rolled the single Garage pod, and the
object store answers nothing while it restarts; the restart was not timed, and
which keys cause it was not tested one by one. Make those edits in a quiet moment, and
not in the same commit as a bump you are watching.

### Admin Settings changes reset on every restart and upgrade

The console (Open WebUI) runs with persistent config off, so a setting changed
in its Admin Settings lasts only until the pod restarts, and an upgrade
restarts it. API keys are the one people meet: turned on in Admin Settings,
they answer `403 Use of API key is not enabled` after the upgrade, although the
keys, chats and users are all intact. Set what you need to keep through values
instead. For API keys that is `openWebUI.apiKeys.enabled: true`, then restart
the console:
`kubectl -n tockmox-ai rollout restart statefulset/tockmox-ai-open-webui`. See
[Admin Settings changes reset on every restart](../administration/knowledge-mode.md#admin-settings-changes-reset-on-every-restart-api-keys-among-them).

## Roll back

**The safe way back from an upgrade is to restore a full backup you took before
it.** Take one before every minor or major upgrade. A patch's release notes say
when changing the revision back is enough.

**Going back from 0.9.1 to 0.9.0 by changing the revision was tested on one node,**
on 2026-12-29. To do it, follow [step 5](#5-move-the-revision) with the two versions
the other way round. Everything from before the upgrade was still there, and so was
what was written on 0.9.1: chats, a file, keys and rows in both databases. A new
database backup, and a restore from it, worked afterwards.

**Not tested:** several nodes, a busy cluster, going back after many days, and the
restore of a full backup. Take the full backup if you cannot do without the cluster.

**Going back from 0.9.0 to 0.8 by changing the revision was not tested, so do not
do it.** Three things are known to go wrong:

- **It opens consoles.** 0.8.7 ignores the setting that puts Prometheus,
  Alertmanager and Longhorn behind sign-in. If you turned those addresses on, it
  publishes them with **no sign-in**.
- **The chat console does not start.** 0.9.0 changes its database when it first
  runs, and the older version cannot read the result.
- **Storage goes back to a version its volumes have already left.** 0.9.0 brings
  Longhorn 1.13.1, and Longhorn does not support a downgrade.

### Before you upgrade: take a full backup

1. Check that every layer is `Synced` and `Healthy`.
2. Write down your site repository's commit: `git -C "$SITE_REPO" rev-parse HEAD`.
3. Shut down every node of the cluster.
4. Copy each node's whole disk with your hypervisor or a disk imaging tool, all of
   them while the cluster is down. Keep the copies off those machines.
5. Start the nodes again, and wait for `Synced` and `Healthy` before you upgrade.

**We have not run this restore from 0.9.0.** It is the safe way because it brings
back the old state whole, instead of running old software on newer data.

**If you cannot copy the disks,** you can still upgrade, but the way back is a new
cluster on the old version, restored from your own backups
([the whole-cluster story](../operations/backup-restore.md#7-the-whole-cluster-story-in-one-place)).

### To go back: restore it

You lose everything written since the backup: chats, accounts, keys, metrics and
settings.

**1. Shut down every node, and keep them down until step 3.** A running Argo CD
would act on step 2 at once, and that is the untested way back.

**2. Put the site repository back to the commit you wrote down.** Without this,
Argo CD upgrades the restored cluster again as soon as it starts. **YOU SUPPLY:**
the commit.

**If your site is in the built-in forge, skip this step:** the forge is on the
disks you restore next, so it comes back with them.

**WORKSTATION ... SITE REPO**

```bash
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
export BEFORE_COMMIT=YOUR_COMMIT_FROM_BEFORE_THE_UPGRADE
cd "$SITE_REPO"
git restore --source="$BEFORE_COMMIT" --staged --worktree .
git commit -m "go back to the site before the upgrade"
git push
```

**3. Restore every node's disk from the same backup, then start them.**

**Success condition:** every layer is on the old revision, `Synced` and `Healthy`
([step 6](#6-confirm-every-layer-landed-on-the-new-revision), reading
`$CURRENT_REVISION` where it says `$TARGET_REVISION`), and you can sign in to the
chat console and open an old chat.

**If your databases back up to storage outside the cluster,** check that
continuous archiving still works
([backup and restore § 4](../operations/backup-restore.md#4-prove-a-backup-now-not-at-0300--required)).
That storage still holds what the newer version wrote.

## Upgrade one layer at a time

**Optional, and a migration tactic rather than a resting state.** What you get:
a smaller blast radius per commit during a major bump. What you lose: you are
running a combination nobody tested.

Each layer is an independent Application, so the revisions can differ. The
angle brackets below stand for the two literal tags, written out: this is a file
on disk that ArgoCD reads, not a shell, so it holds no `$TARGET_REVISION`.

```yaml
# bootstrap/applications/tockmox-policy.yaml
    - repoURL: https://github.com/tockmox/tockmox.git
      targetRevision: <TARGET_REVISION>

# bootstrap/applications/tockmox-platform.yaml ... held
    - repoURL: https://github.com/tockmox/tockmox.git
      targetRevision: <CURRENT_REVISION>
```

**Mixing releases is supported and is not tested across arbitrary
combinations.** Sync waves order the first rollout only, so a held layer is not
protected from a moved one; they are simply two Applications with different
sources. Finish the migration rather than settling here.

**Success condition:** [step 6](#6-confirm-every-layer-landed-on-the-new-revision),
accepting a deliberate disagreement in the revision column. Every row must still
read `Synced` and `Healthy`, and you must be able to say which revision each
layer is meant to be on and why.

## When a broken pod blocks its own fix

**Conditional. Run this if** a StatefulSet pod is still on the old revision
after step 6 said the layer is `Synced`:

**WORKSTATION.** The first two lines are yours to fill in, once, and the two
blocks further down read them back.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
export NAMESPACE=YOUR_NAMESPACE
export STATEFULSET_NAME=YOUR_STATEFULSET_NAME
kubectl --context="$KUBE_CONTEXT" -n "$NAMESPACE" get statefulset "$STATEFULSET_NAME" -o \
  jsonpath='CURRENT={.status.currentRevision} UPDATE={.status.updateRevision}{"\n"}'
```

Two different values, with the pod not being replaced, means this applies.

StatefulSets in this platform (the chat console among them) run with
`podManagementPolicy: OrderedReady`, which will not replace pod-0 during a
rolling update until pod-0 is Ready. If the pod is crash-looping ... the exact
situation an upgrade is meant to fix ... the update that fixes it can never
proceed on its own. **Observed on a live cluster 2026-08-18:** generation and
`updateRevision` advanced, the pod stayed on the old revision with the restart
count climbing.

The resolution is one command and it does not fight GitOps, because the
desired state already IS the new revision; the controller just cannot get
there:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${NAMESPACE:?export NAMESPACE first, see the first block in this section}"
: "${STATEFULSET_NAME:?export STATEFULSET_NAME first, see the first block in this section}"
kubectl --context="$KUBE_CONTEXT" -n "$NAMESPACE" delete pod "$STATEFULSET_NAME-0"
```

**YOU SUPPLY:** the namespace and the StatefulSet name, both from the
`kubectl get statefulset -A` listing. They are exported on the first two lines
of the first block in this section, and every block after it reads them back
behind a guard, so a `delete pod` pasted into a fresh shell stops with a message
rather than resolving to a pod named `-0` in your current namespace.

**Success condition:** the two revisions above converge, and the pod is
`Running` on the new one:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${NAMESPACE:?export NAMESPACE first, see the first block in this section}"
: "${STATEFULSET_NAME:?export STATEFULSET_NAME first, see the first block in this section}"
kubectl --context="$KUBE_CONTEXT" -n "$NAMESPACE" get statefulset "$STATEFULSET_NAME" -o \
  jsonpath='CURRENT={.status.currentRevision} UPDATE={.status.updateRevision}{"\n"}'
kubectl --context="$KUBE_CONTEXT" -n "$NAMESPACE" get pods -l "app.kubernetes.io/name=$STATEFULSET_NAME"
```

`CURRENT` equals `UPDATE`, and the pod shows `Running` with a restart count that
has stopped climbing. If the pod recreates and crash-loops again, the upgrade
did not contain the fix you thought it did, and this was never the problem.

## What is not certified here

**This page has not been executed from top to bottom as written.** What is
verified is narrower and worth stating exactly:

- **Every 0.8 release was upgraded from the release before it** (for 0.8.0, the
  last private one), on one single-node lab: the revision pins moved, every layer converged, and checksums
  in two databases matched afterwards. That run does not cover your settings,
  several nodes or most skipped releases. "How this release was tested" in the
  [changelog](../../CHANGELOG.md) says what was run for each one. Read it for the
  release you are moving to. How a release is proven is in
  [architecture § revision channels](../architecture.md#revision-channels).
- **The StatefulSet block was observed on a live cluster on 2026-08-18**, and
  that date and scope are stated where the claim appears.
- **Going back by changing the revision was tested once:** from 0.9.1 to 0.9.0, on
  one node, on 2026-12-29. No other pair of versions was, and neither was the restore
  of the full backup that [roll back](#roll-back) describes. The exceptions in [step 2](#2-back-up-what-a-rollback-will-not-bring-back)
  are named from two sources: the LiteLLM migrations Job is rendered by the
  chart in this tree, and the Authentik, Open WebUI and Grafana cases are those
  applications' own behaviour as upstream documents it, not tested here.
- Everything else on this page ... the prune behaviour, the PVC diff, the
  rollback symmetry ... is derived from how the Applications are generated and
  from ArgoCD's documented behaviour. Reading a page cannot establish that it
  works; see the [testing standard](../testing-standard.md).

## Next

Ongoing changes are [day-2 operations](../operations/day-2.md), which uses the
same site repository and the same success conditions.

If the upgrade did not go the way this page describes, that is a documentation
defect worth reporting, and the useful form of the report is the command you ran
and the output you got rather than a summary of it.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
