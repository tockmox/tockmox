# Tandoor: your recipes, on your own machine

Tandoor keeps your recipes, plans your meals and writes your shopping list. This page turns it on, shows
you where your data is, and gets it back if something breaks.

**It is off until you turn it on.** Nothing here runs on its own.

> **This is new.** Turning it on, signing in, both backups, a restore and the alert were tested on one throwaway
> machine on 2026-12-27. The commands of steps 1 to 3 below were not: the test applies the same files directly.
> Do not make it the only place for your recipes until you have done [Try a restore](#try-a-restore).

## Before you start

| You need | Why |
|---|---|
| Tockmox 0.10.0 or later, with sign-in and backups on | Tandoor uses both |
| `kubectl`, `kubeseal` and `openssl` on your computer | For the commands below |
| Your site repository on your computer | You turn Tandoor on by adding a file to it |
| About 8 GB of free disk | 5 GB for photos, 2 GB for the recipes, and room for backups |
| The name `tandoor.<your domain>` in your home DNS, pointing where your other Tockmox names point | Your computers and the cluster itself both look it up |

Set these once, with your own values. `TOCKMOX` is your copy of the Tockmox repository.

```bash
export KUBE_CONTEXT=YOUR_CONTEXT
export SITE_REPO=YOUR_SITE_REPOSITORY_FOLDER
export TOCKMOX=YOUR_TOCKMOX_FOLDER
```

## Turn it on

You make two changes to your site repository, one after the other. Send each one the way you always do
([changing your site](../../docs/administration/site-forge.md#changing-your-site)).

### 1. Add the switch

This copies one file and fills in three addresses that your site already uses.

```bash
from="$SITE_REPO/bootstrap/applications/tockmox-platform.yaml"
product="$(awk '$2 == "repoURL:" { print $3; exit }' "$from")"
version="$(awk '$1 == "targetRevision:" { print $2; exit }' "$from")"
site="$(awk '$2 == "repoURL:" { last = $3 } END { print last }' "$from")"
sed -e "s|FILL_IN_TOCKMOX_REPO|$product|" -e "s|FILL_IN_TOCKMOX_VERSION|$version|" \
  -e "s|FILL_IN_SITE_REPO|$site|" "$TOCKMOX/apps/tandoor/site/tandoor.yaml" > "$SITE_REPO/apps/tandoor.yaml"
grep -E 'repoURL|targetRevision' "$SITE_REPO/apps/tandoor.yaml"
```

**Check:** four lines, and none of them says `FILL_IN`.

Open `apps/tandoor.yaml` and change `enabled: false` to `enabled: true`. **That line is the switch.** Send
the change, wait a few minutes, then look:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" get namespace tandoor
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get configmap tandoor-sso-blueprint
```

**Check:** both are found. Tandoor itself waits for step 2.

### 2. Make its secrets

This makes two random values and seals them, so that only your cluster can read them. Nothing is shown.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
seal() { kubeseal --context "$KUBE_CONTEXT" --format yaml --controller-name sealed-secrets --controller-namespace kube-system "$@"; }
client_secret="$(openssl rand -hex 32)"
kubectl --context "$KUBE_CONTEXT" create secret generic tandoor-app --namespace tandoor \
  --from-literal=secret-key="$(openssl rand -hex 32)" --from-literal=client-secret="$client_secret" \
  --dry-run=client -o yaml | seal > "$SITE_REPO/secrets/tandoor-app.sealed.yaml"
kubectl --context "$KUBE_CONTEXT" create secret generic tockmox-sso --namespace tockmox-authentik \
  --from-literal=TANDOOR_CLIENT_SECRET="$client_secret" \
  --dry-run=client -o yaml | seal --merge-into "$SITE_REPO/secrets/sso.sealed.yaml"
unset client_secret
grep -c 'kind: SealedSecret' "$SITE_REPO/secrets/tandoor-app.sealed.yaml"
grep -c 'TANDOOR_CLIENT_SECRET' "$SITE_REPO/secrets/sso.sealed.yaml"
```

**Check:** both numbers are 1 or more. Run this block **once**. A second run makes new values, and everybody
has to sign in again.

### 3. Let it use the backup store and sign-in

Add `tandoor` to three lists. **A list replaces the one before it, so keep every entry that is there.** If
a file does not have the list yet, add it as shown.

```yaml
# site/values/platform.yaml
garage:
  credentialsNamespaces: [tockmox-ai, tockmox-authentik, tandoor]
```

```yaml
# site/values/policy.yaml
platformNetpol:
  extraS3ClientNamespaces: [tandoor]
```

```yaml
# site/values/identity.yaml
authentik:
  blueprints:
    configMaps:
      - tockmox-sso-blueprints
      - tandoor-sso-blueprint
```

Send steps 2 and 3 together. When they have arrived, restart the part that reads the new sign-in value:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik rollout restart deployment \
  -l app.kubernetes.io/name=authentik,app.kubernetes.io/component=worker
```

### 4. Open it

Go to `tandoor.<your domain>`, or press the Tandoor tile. **The first visit shows one button. Press it, and
sign in as you do everywhere else.** That makes your account.

**Check:** you see Tandoor. Add a recipe with a photo.

- **Who can open it:** members of `tockmox-users` and `tockmox-admins`. To change that, see
  [Settings](#settings).
- **Each person starts with a space of their own.** To share recipes, invite the others from the space
  settings inside Tandoor.

### 5. Check the first backup

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n tandoor get backups.postgresql.cnpg.io
kubectl --context "$KUBE_CONTEXT" -n tandoor create job first-photos --from=cronjob/tandoor-media-backup
kubectl --context "$KUBE_CONTEXT" -n tandoor wait job/first-photos --for=condition=Complete --timeout=10m
kubectl --context "$KUBE_CONTEXT" -n tandoor logs job/first-photos
```

**Check:** one backup says `completed`, and the last line starts with `OK:`. If the first backup says
`failed`, wait: Tandoor starts another one every ten minutes until one completes.

## Your data and its backups

| What | Where it is | Backed up | What you can lose |
|---|---|---|---|
| Recipes, plans, lists, accounts | The database `tandoor-db` | All the time, and in full every night. Kept 14 days | A few minutes |
| Photos and uploads | The volume `tandoor-media` | Every six hours. Each photo is read back and compared | Six hours of new photos |

- **The backups are in the same cluster.** They help when something is deleted or damaged. They do not help
  when the machine is lost. For that, name a store somewhere else ([Settings](#settings)).
- **Photos you delete stay in the backup store,** so an old backup is always complete. The store grows
  slowly. It has 10 GB unless you gave it more.
- **You get an alert** when Tandoor does not answer for five minutes (`TandoorDown`), and when no recent
  backup has been seen for ten hours (`TandoorBackupOld`).

### Try a restore

A backup you never restored is a hope. This restores the newest one beside your Tandoor and counts what came
back. Your Tandoor is only read. It needs `python3`.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/tandoor/rehearse-restore.sh" start "$KUBE_CONTEXT" tandoor-rehearsal
```

**Check:** the recipe numbers match, and so do the photos, except for what you added since the last photo
backup. Then remove the copy:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/tandoor/rehearse-restore.sh" remove "$KUBE_CONTEXT" tandoor-rehearsal
```

### Restore for real

Change `apps/tandoor.yaml` in your site repository. The restored database gets a new name, so that its own
backups never mix with the ones it came from.

```yaml
          tandoor:
            enabled: true
            database: { name: tandoor-db-2 }
            restore: { enabled: true, serverName: tandoor-db }
```

- **Leave these lines there afterwards.** They describe the database you now have.
- **The old database is not deleted.** Remove it yourself when you are sure.
- **Photos come back only into an empty photo volume.** If photos are there, they are left as they are.
- **If you need it a second time,** use `tandoor-db-3`, with `serverName: tandoor-db-2`.

**Check:** open Tandoor and look for a recipe you know, with its photo.

## Bring recipes from another Tandoor

See [Import](IMPORT.md).

## Turn it off

Set `enabled: false` in `apps/tandoor.yaml`. **Tandoor stops, and your recipes stay.** The database keeps
running and keeps being backed up. Set it back to `true` and everything is there again. While it is off,
Argo CD shows Tandoor as out of sync: that is the data it was told to keep. The tile stays too, and leads
nowhere.

### Remove it for good

**This deletes your recipes.** Take a backup first ([step 5](#5-check-the-first-backup)).

1. In `site/values/identity.yaml`, take `tandoor-sso-blueprint` out of the list. **Do this first and let it
   arrive.** Sign-in for everything cannot restart while the list names something that is gone.
2. Delete `apps/tandoor.yaml` and `secrets/tandoor-app.sealed.yaml`, and send the change.
3. Delete what was kept:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
   kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik delete configmap tandoor-sso-blueprint
   kubectl --context "$KUBE_CONTEXT" delete namespace tandoor
   ```

4. Now take `tandoor` out of the lists in `platform.yaml` and `policy.yaml`. Not earlier: the database sends its
   last log to the store when it stops, and it waits for minutes if it cannot.
5. In the identity provider's admin page, delete the application and the provider `tockmox-tandoor`.

The backups stay in the store until you delete them there. **If you turn Tandoor on again after this, set
`backup.folder` to a new name.** A new database refuses a folder that holds another one's backups, and then
nothing is backed up.

## Settings

Put these under `tandoor:` in `apps/tandoor.yaml`, beside `enabled`. The full list, with every default, is in
[chart/values.yaml](chart/values.yaml).

| Setting | What it does | Default |
|---|---|---|
| `host` | Another web address | `tandoor.<your domain>` |
| `signIn.groups` | Who may open it | `[tockmox-admins, tockmox-users]` |
| `webImport` | Lets Tandoor fetch a recipe from a public web page. It can never reach your own network | `true` |
| `media.size` | Room for photos | `5Gi` |
| `database.instances` | Copies of the database. Use 3 if you have three machines or more | `1` |
| `backup.endpoint`, `backup.bucket`, `backup.credentialsSecret`, `backup.extraEgress` | A backup store somewhere else | The one in your cluster |
| `backup.folder` | A folder inside the store. Needs a new name when you start again after removing Tandoor for good | None |
| `privateCA` | Set `false` if your certificates come from a public issuer | Follows your site |
| `monitoring.enabled` | Set `false` if you turned observability off | `true` |

If you take a group out of `signIn.groups`, also remove it from the application in the identity provider:
taking it out of the list does not remove a permission that was already given.

## If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| Tandoor's pod says `CreateContainerConfigError` | Its secret has not arrived | Do step 2, and check that the change was sent |
| Tandoor's pod waits at `Init` | It waits for your site's certificate | Wait five minutes. If you use a public issuer, set `privateCA: false` |
| The button leads to an error at the identity provider | Sign-in does not know Tandoor yet | Check step 3, then restart the worker as shown there |
| Every backup says `failed` | The store does not let Tandoor in | Check the lists in `platform.yaml` and `policy.yaml` |
| The database never starts | It cannot reach the Kubernetes API | Set `apiServerCIDRs` to your API server's address |
| `could not find monitoring.coreos.com/...` in Argo CD | Observability is off | Set `monitoring.enabled: false` |
| You restart the machine that runs the database, and draining it never ends | There is one copy of the database | [Allow it for the restart](../../docs/administration/adding-an-application.md#2-a-managed-database-cnpg-with-backups-from-day-one) |

## What Tandoor is

[Tandoor Recipes](https://github.com/TandoorRecipes/recipes) is made by its own project, not by Tockmox. Its
license is the AGPL v3 with the Commons Clause: you may use it, but you may not sell it or charge for hosting it.
Tockmox runs it unchanged.
