---
okf_version: "0.2"
type: HowTo
title: "Removing an application"
description: "Take an application you added under apps/ back out of a running Tockmox, including the four things the site-apps prune leaves behind: backups, site values, Authentik objects and the DNS record. Miniflux is the worked example."
tags: [site-apps, argocd, cloudnative-pg, authentik, backups, dns]
status: draft
generated:
  by: hand
  at: 2026-10-02
tockmox:
  classification: public
  audience: [operator]
---

# Removing an application

This page takes an application out of Tockmox, using the [Miniflux example](adding-an-application.md).
Do the steps in order, so that the data goes last.

**This page has not been run end to end on a cluster.** See [What is not certified here](#what-is-not-certified-here).

Deleting an app's files from `apps/` removes it from the cluster. **Four things stay behind**, and these steps remove them:

| Stays behind | Removed in |
|---|---|
| The Authentik application and provider | Step 2 |
| Site values that name the application | Step 3 |
| The DNS record | Step 4 |
| Backups in the object store | Step 5 |

Set `KUBE_CONTEXT` as in [install](../deployment/install.md#set-these-once) and
confirm the server behind it before deleting anything:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl config view --minify --context="$KUBE_CONTEXT" \
  -o jsonpath='{.clusters[0].cluster.server}'; echo
```

## 1. Take a final backup

Deleting the namespace deletes the database volume. If you want the data, back
it up first and wait for the backup to read `completed`:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" apply -f - <<'YAML'
apiVersion: postgresql.cnpg.io/v1
kind: Backup
metadata: { name: miniflux-db-final, namespace: news }
spec:
  cluster: { name: miniflux-db }
  method: plugin
  pluginConfiguration: { name: barman-cloud.cloudnative-pg.io }
YAML
kubectl --context="$KUBE_CONTEXT" -n news get backup miniflux-db-final \
  -o jsonpath='{.status.phase}'; echo
```

**Success condition:** the second command prints `completed`. Run it again
until it does; a backup that is still `started` has not finished writing to the
object store.

## 2. Remove the single sign-on registration

Authentik keeps a blueprint's objects after the blueprint is gone, and the
provider keeps accepting its client secret. Either set both entries in the
blueprint (the application and the `tockmox-miniflux` provider) to
`state: absent` and let it apply once, or delete the application and the
provider in the Authentik admin interface.

**Success condition:** the Authentik admin interface lists neither the
application nor the provider.

## 3. Remove the files and push

**On the built-in forge** (the default), `main` takes no direct push: make the change on a branch, push the branch, and open a pull request for an approver ([changing your site](site-forge.md#changing-your-site)).

Do this in one commit:

- Delete the app's files from `apps/`: the manifests, the sealed `miniflux-oauth`
  Secret and the `miniflux-sso-blueprint` ConfigMap.
- In `site/values/identity.yaml`, drop `miniflux-sso-blueprint` from
  `authentik.blueprints.configMaps`. **Keep `tockmox-sso-blueprints`:** Helm
  replaces a list rather than merging it, so the shipped entry has to stay in
  the list you leave behind.
- In `site/values/platform.yaml`, drop `news` from `garage.credentialsNamespaces`
  if you added it there. The same list replaces, so keep the entries you did not
  add (the chart's own default names `tockmox-ai` and `tockmox-authentik`).
- Remove `MINIFLUX_CLIENT_SECRET` from the `tockmox-sso` Secret, then restart the
  Authentik worker after the sync, because it reads the Secret at pod start.

ArgoCD then prunes the namespace and everything in it.

## 4. Remove the DNS record

Delete `news.<internalDomain>` from your LAN DNS.

## 5. Delete the backups, when you are sure

Nothing above deletes the backup objects. When your retention allows it, delete
them from the bucket the app's `ObjectStore` named. **This cannot be undone**,
and it includes the final backup from step 1.

## 6. Check

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get namespace news
kubectl --context="$KUBE_CONTEXT" -n argocd get application site-apps \
  -o jsonpath='{.status.sync.status} {.status.health.status}'; echo
```

**Success condition:** the first command answers `NotFound`, and `site-apps`
reports `Synced`. Its health depends on what else is left in `apps/`; an
application that is `Degraded` for a reason of its own is not this procedure's
doing.

Authentik lists neither the application nor the provider, and Prometheus no
longer shows the `miniflux` target or the `MinifluxDown` rule.

## If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| The backup still reads `started` | It has not finished | Run the second command in step 1 again |
| The application still signs users in | Authentik keeps the objects after the blueprint is gone | Delete them as in step 2 |
| Another application lost its blueprint or credentials | A list in your values replaces the whole list | Restore the entries you removed (step 3) |
| `site-apps` is `Degraded` after step 6 | Another application in `apps/` has its own problem | Open `site-apps` in Argo CD and fix that application |

## What is not certified here

**This page has not been run against a cluster.** It is the removal counterpart
of the wiring on the adding page, written from that wiring. The steps that
depend on behaviour this repository does not itself pin are the ones to watch:
that an Authentik blueprint entry set to `state: absent` removes the provider as
well as the application, and that the restarted worker no longer holds the
removed client secret. If either does not hold on your install, delete the
objects in the admin interface, which is the other route step 2 offers.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
