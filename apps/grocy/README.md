<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Grocy: what is in the house

Grocy keeps your stock, shopping lists, recipes and chores. This page turns it on, shows you where your data is, and
gets it back if something breaks.

**It is off until you turn it on.** Nothing here runs on its own.

> **This is new.** Turning it on, signing in, a backup, a restore and the alert were tested on one throwaway machine. The
> commands below were not: the test applies the same files directly.

## Before you start

| You need | Why |
|---|---|
| Tockmox 0.10.0 or later, with https, sign-in and backups on | Grocy uses all three |
| `kubectl` on your computer | For the commands below |
| Your site repository on your computer | You turn Grocy on by adding a file to it |
| About 2 GB of free disk | 1 GB for Grocy, and room for backups |
| The name `grocy.<your domain>` in your home DNS, pointing where your other Tockmox names point | Your computers look it up |

Set these once, with your own values. `TOCKMOX` is your copy of the Tockmox repository.

```bash
export KUBE_CONTEXT=YOUR_CONTEXT
export SITE_REPO=YOUR_SITE_REPOSITORY_FOLDER
export TOCKMOX=YOUR_TOCKMOX_FOLDER
```

## Turn it on

Send each change to your site repository the way you always do
([changing your site](../../docs/administration/site-forge.md#changing-your-site)).

### 1. Add the switch

This copies one file and fills in three addresses that your site already uses.

```bash
from="$SITE_REPO/bootstrap/applications/tockmox-platform.yaml"
product="$(awk '$2 == "repoURL:" { print $3; exit }' "$from")"
version="$(awk '$1 == "targetRevision:" { print $2; exit }' "$from")"
site="$(awk '$2 == "repoURL:" { last = $3 } END { print last }' "$from")"
sed -e "s|FILL_IN_TOCKMOX_REPO|$product|" -e "s|FILL_IN_TOCKMOX_VERSION|$version|" \
  -e "s|FILL_IN_SITE_REPO|$site|" "$TOCKMOX/apps/grocy/site/grocy.yaml" > "$SITE_REPO/apps/grocy.yaml"
grep -E 'repoURL|targetRevision' "$SITE_REPO/apps/grocy.yaml"
```

**Check:** four lines, and none of them says `FILL_IN`.

Open `apps/grocy.yaml` and change `enabled: false` to `enabled: true`. **That line is the switch.** Send the
change, wait a few minutes, then look:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" get namespace grocy
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get configmap grocy-sso-blueprint
```

**Check:** both are found. Grocy itself waits for step 2.

### 2. Let it use the backup store

Add `grocy` to two lists. **A list replaces the one before it, so keep every entry that is there.**

```yaml
# site/values/platform.yaml
garage:
  credentialsNamespaces: [tockmox-ai, tockmox-authentik, grocy]
```

```yaml
# site/values/policy.yaml
platformNetpol:
  extraS3ClientNamespaces: [grocy]
```

### 3. Tell the sign-in about it

Add one line to a list, and keep every entry that is there:

```yaml
# site/values/identity.yaml
authentik:
  blueprints:
    configMaps:
      - tockmox-sso-blueprints
      - grocy-sso-blueprint
```

Send steps 2 and 3 together.

### 4. Let the sign-in answer for its address

One service in the identity provider, the **embedded outpost**, answers for pages that have no sign-in of their own.
It keeps a list of them. Which way you add Grocy depends on your site:

- **If one of the consoles under `sso.forwardAuth.apps` is on** (Prometheus, Alertmanager, Longhorn, Traefik), your
  site owns that list. When step 3 has arrived, add this to `site/values/identity.yaml`. Keep every name that is
  there:

  ```yaml
  # site/values/identity.yaml
  sso:
    forwardAuth:
      keepProviders: [tockmox-grocy]
  ```

  **Not before step 3 has arrived.** A name that does not exist yet stops the sign-in settings of every application.

- **If none of them is on,** do it by hand, once. In the identity provider's admin interface, open
  **Applications > Outposts**, edit the embedded outpost, and add `tockmox-grocy` to its applications. In its
  configuration, set `authentik_host` to `https://auth.<your domain>/` if it is empty.

### 5. Open it

Go to `grocy.<your domain>`, or press the Grocy tile, and sign in as you do everywhere else. **There is no second
login.** Your first visit makes your account in Grocy, with your name from the sign-in.

**Check:** you see the stock overview, and your own name at the top right.

- **Everybody who can open Grocy may change everything in it.** To limit somebody, use **Manage users** in Grocy.
- **An account named `admin` is there from the start.** Its well-known password does not work here, because Grocy's own
  login page is out of use. Leave the account alone.
- **Changing a person's user name in the identity provider** makes a new account in Grocy at the next visit.
- **The Grocy phone app cannot sign in,** because the sign-in stands in front of every address. Use the browser.

### 6. Check the first backup

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n grocy create job first-backup --from=cronjob/grocy-backup
kubectl --context "$KUBE_CONTEXT" -n grocy wait job/first-backup --for=condition=Complete --timeout=10m
kubectl --context "$KUBE_CONTEXT" -n grocy logs job/first-backup
```

**Check:** the last line starts with `OK: backup`.

## Your data and its backups

Everything is on one volume, `grocy-data`: the database, which is one SQLite file, the pictures and other uploads, and
Grocy's settings file.

- **Every six hours** it is all copied to the backup store. The database is copied with SQLite's own backup, which is
  safe while Grocy writes, and the copy is checked. Every file is read back from the store and compared.
- **You can lose** up to six hours of changes.
- **Backups are kept for 14 days.** Pictures you delete stay in the store, so an old backup is always complete.
- **The backups are in the same cluster.** They do not help when the machine is lost. For that, name a store somewhere
  else ([Settings](#settings)).
- **You get an alert** when Grocy has not answered for five minutes (`GrocyDown`), and when no backup has worked for
  thirteen hours (`GrocyBackupOld`). The first one asks Grocy inside the cluster, so it does not notice a problem with
  the web address or the sign-in.

### Try a restore

This restores the newest backup beside your Grocy, which is only read, and counts what came back. It needs `python3`.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/grocy/rehearse-restore.sh" start "$KUBE_CONTEXT" grocy-rehearsal
```

**Check:** the numbers match, except for what you added since the last backup. To look around in the copy, run this and
open `http://localhost:8080`:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n grocy-rehearsal port-forward deployment/grocy 8080:8080
```

Then stop that with Ctrl-C, and remove the copy:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/grocy/rehearse-restore.sh" remove "$KUBE_CONTEXT" grocy-rehearsal
```

### Restore for real

**A restore goes only into an empty volume.** If a database is there, it is left as it is.

1. In `apps/grocy.yaml`, add this under `grocy:` and set `enabled: false`. Send the change, and wait until Grocy has
   stopped.

   ```yaml
             grocy:
               enabled: false
               restore: { enabled: true }
   ```

   For an older backup than the newest, add its time: `restore: { enabled: true, backup: "20270131T065000Z" }`.
2. **This deletes what Grocy holds now.** Be sure that a backup is there ([step 6](#6-check-the-first-backup)), then
   delete the old volume:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
   kubectl --context "$KUBE_CONTEXT" -n grocy delete pvc grocy-data
   ```

3. Set `enabled: true`, and send the change. You can leave the `restore` line there.

**Check:** open Grocy and look for something you know.

## Bring your data from another Grocy

See [Import](IMPORT.md).

## Turn it off

Set `enabled: false` in `apps/grocy.yaml`. **Grocy stops, and your data stays.** There are no new backups while it is off.
Set it back to `true` and everything is there again. The tile stays too, and leads nowhere.

### Remove it for good

**This deletes your data.**

1. Take `tockmox-grocy` out of `keepProviders`, if it is there. When that has arrived, take `grocy-sso-blueprint` out of
   the list of step 3, and **let that arrive before you go on.** Sign-in for everything cannot restart while the list
   names something that is gone.
2. Take `grocy` out of the two lists of step 2, and delete `apps/grocy.yaml`.
3. Delete what was kept:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
   kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik delete configmap grocy-sso-blueprint
   kubectl --context "$KUBE_CONTEXT" delete namespace grocy
   ```

4. In the identity provider's admin interface, delete the application and the provider `tockmox-grocy`.

The backups stay in the store until you delete them there.

## Settings

Put these under `grocy:` in `apps/grocy.yaml`, beside `enabled`. The full list, with every default, is in
[chart/values.yaml](chart/values.yaml).

| Setting | What it does | Default |
|---|---|---|
| `host` | Another web address | `grocy.<your domain>` |
| `signIn.groups` | Who may open it | `[tockmox-admins, tockmox-users]` |
| `data.size` | Room for everything Grocy keeps | `1Gi` |
| `backup.endpoint`, `backup.bucket`, `backup.credentialsSecret`, `backup.extraEgress` | A backup store somewhere else | The one in your cluster |
| `backup.folder` | A folder inside the store. Give a name when you start again after removing Grocy for good | None |
| `backup.keepDays` | How long backups are kept | `14` |
| `monitoring.enabled` | Set `false` if you turned observability off | `true` |

**Grocy reaches nothing outside your cluster.** So it cannot look up a product by its barcode on the internet.

## If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| "Not found" from the identity provider at Grocy's address | It does not serve this address yet | Do step 4 |
| The backup says that the store does not answer, or refused | The store does not let Grocy in | Check the two lists of step 2 |
| The backup's pod says `CreateContainerConfigError` or waits for a volume | The store's keys have not arrived | Check `credentialsNamespaces` in step 2 |
| Grocy does not start after an update, and says "Downgrades are not supported" | The image is older than the one the data was made with | Go back to the newer version, or restore a backup |

## What Grocy is

[Grocy](https://github.com/grocy/grocy) is made by its own project, not by Tockmox, and its licence is MIT. **The
container image is made by one other person,** because the maker of Grocy no longer publishes one. If that person stops,
updates stop, and your data stays yours: it is one SQLite file and a folder. Tockmox runs the image unchanged.
