<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Actual Budget: your household budget, on your own machine

Actual keeps your accounts and your budget. This page turns it on, shows you where your data is, and gets it back if
something breaks.

**It is off until you turn it on.** Nothing here runs on its own.

> **This is new.** Turning it on, signing in, a backup, a restore and the alert `ActualDown` were tested on one throwaway
> machine, with made-up data. **Not tested:** step 1 as you run it, because there the app came from a copy inside that
> machine and not from a release, the alert `ActualBackupOld`, the list of backups, and other settings than the defaults.
> Do not make it the only place for your budget until you have done [Try a restore](#try-a-restore).

## Before you start

| You need | Why |
|---|---|
| Tockmox 0.10.0 or later, with https, sign-in and backups on | Actual uses all three |
| `kubectl`, `kubeseal` and `openssl` on your computer | For the commands below |
| Your site repository on your computer | You turn Actual on by adding a file to it |
| About 4 GB of free disk | 2 GB for Actual, and room for backups |
| The name `actual.<your domain>` in your home DNS, pointing where your other Tockmox names point | Your computers and the cluster itself both look it up |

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
  -e "s|FILL_IN_SITE_REPO|$site|" "$TOCKMOX/apps/actual/site/actual.yaml" > "$SITE_REPO/apps/actual.yaml"
grep -E 'repoURL|targetRevision' "$SITE_REPO/apps/actual.yaml"
```

**Check:** four lines, and none of them says `FILL_IN`.

Open `apps/actual.yaml` and change `enabled: false` to `enabled: true`. **That line is the switch.** Send the change,
wait a few minutes, then look:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" get namespace actual
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get configmap actual-sso-blueprint
```

**Check:** both are found. Actual itself waits for steps 2 and 3.

### 2. Make its secret

This makes one random value and seals it, so that only your cluster can read it. Nothing is shown.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
seal() { kubeseal --context "$KUBE_CONTEXT" --format yaml --controller-name sealed-secrets --controller-namespace kube-system "$@"; }
client_secret="$(openssl rand -hex 32)"
kubectl --context "$KUBE_CONTEXT" create secret generic actual-app --namespace actual \
  --from-literal=client-secret="$client_secret" \
  --dry-run=client -o yaml | seal > "$SITE_REPO/secrets/actual-app.sealed.yaml"
kubectl --context "$KUBE_CONTEXT" create secret generic tockmox-sso --namespace tockmox-authentik \
  --from-literal=ACTUAL_CLIENT_SECRET="$client_secret" \
  --dry-run=client -o yaml | seal --merge-into "$SITE_REPO/secrets/sso.sealed.yaml"
unset client_secret
grep -c 'kind: SealedSecret' "$SITE_REPO/secrets/actual-app.sealed.yaml"
grep -c 'ACTUAL_CLIENT_SECRET' "$SITE_REPO/secrets/sso.sealed.yaml"
```

**Check:** both numbers are 1 or more. Run this block **once**. A second run makes a new value.

### 3. Let it use the backup store and sign-in

Add `actual` to three lists. **A list replaces the one before it, so keep every entry that is there.**

```yaml
# site/values/platform.yaml
garage:
  credentialsNamespaces: [tockmox-ai, tockmox-authentik, actual]
```

```yaml
# site/values/policy.yaml
platformNetpol:
  extraS3ClientNamespaces: [actual]
```

```yaml
# site/values/identity.yaml
authentik:
  blueprints:
    configMaps:
      - tockmox-sso-blueprints
      - actual-sso-blueprint
```

Send steps 2 and 3 together. When they have arrived, restart the part that reads the new sign-in value:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik rollout restart deployment \
  -l app.kubernetes.io/name=authentik,app.kubernetes.io/component=worker
```

### 4. Sign in first

**The first person to sign in owns the server.** So do this yourself, as soon as it is up. Only members of
`tockmox-admins` can get in until you change that.

Go to `actual.<your domain>`, or press the Actual Budget tile. Press **Start using OpenID**, and sign in as you do
everywhere else.

**Check:** you see Actual's welcome page. Press **Start budgeting** to make your first budget.

**To let others in,** add `tockmox-users` to `signIn.groups` ([Settings](#settings)) after you have signed in, and add
each person inside Actual, under **Server online > User Directory**, with the user name they sign in with here. Actual
refuses anybody it does not know.

**To take somebody out again,** do both: take them out of the group in the identity provider, and in Actual open
**Server online > User Directory**, press **Edit** beside their name and switch **Enabled** off. Either one stops the next
sign-in. **It may not end a sign-in that is already there:** Actual keeps its own, and how long that lasts was not tested.
A device also keeps its own copy of the budgets it opened.

### 5. Check the first backup

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
job="backup-$(date +%s)"
kubectl --context "$KUBE_CONTEXT" -n actual create job "$job" --from=cronjob/actual-backup
kubectl --context "$KUBE_CONTEXT" -n actual wait "job/$job" --for=condition=Complete --timeout=10m
kubectl --context "$KUBE_CONTEXT" -n actual logs "job/$job"
```

**Check:** the last line starts with `OK: backup`.

## Your data and its backups

Everything is on one volume, `actual-data`: the accounts and the budgets.

- **Every six hours** it is all copied to the backup store. Each database is copied with SQLite's own backup, which is
  safe while Actual writes, and the copy is checked. The archive is read back from the store and compared.
- **You can lose** up to six hours of changes.
- **Backups are kept for 14 days.**
- **The backups are in the same cluster.** They do not help when the machine is lost. For that, name a store somewhere
  else ([Settings](#settings)).
- **The backups are not encrypted.** Whoever can read the store can read your budgets. Every application with backups in
  this cluster uses the same key to the store, so each of them could read, change or delete the backups of all others.
- **If you turn on end-to-end encryption inside Actual, keep that password somewhere else.** A backup is useless
  without it.
- **You get an alert** when Actual has not answered for five minutes (`ActualDown`), and when no backup has worked for
  thirteen hours (`ActualBackupOld`).

### Try a restore

This restores the newest backup beside your Actual, which is only read, and counts what came back. It needs `python3`.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/actual/rehearse-restore.sh" start "$KUBE_CONTEXT" actual-rehearsal
```

**Check:** both lines show the same number of budget files, except for budgets you made since the last backup. Then
remove the copy:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/actual/rehearse-restore.sh" remove "$KUBE_CONTEXT" actual-rehearsal
```

### Restore for real

**A restore goes only into an empty volume.** If a database is there, it is left as it is.

1. **First see that there is a backup,** while Actual is still switched on. This shows the time of each one, the newest
   last:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
   "$TOCKMOX/apps/actual/rehearse-restore.sh" list "$KUBE_CONTEXT"
   ```

   **Go on only if the last line starts with `OK:`** and you see the time you want. Then
   [try that restore](#try-a-restore) if you can: it reads the newest backup and changes nothing.
2. In `apps/actual.yaml`, add this under `actual:` and set `enabled: false`. Send the change, and wait until Actual has
   stopped.

   ```yaml
             actual:
               enabled: false
               restore: { enabled: true }
   ```

   For an older backup than the newest, add its time from the list:
   `restore: { enabled: true, backup: "20270131T065000Z" }`.
3. **This deletes what Actual holds now.** Delete the old volume:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
   kubectl --context "$KUBE_CONTEXT" -n actual delete pvc actual-data
   ```

4. Set `enabled: true`, and send the change. You can leave the `restore` line there.

**Check:** open Actual and look at a balance you know.

## Bring your budget from another Actual

See [Import](IMPORT.md).

## Turn it off

Set `enabled: false` in `apps/actual.yaml`. **Actual stops, and your data stays.** There are no new backups while it is
off. Set it back to `true` and everything is there again. The tile stays too, and leads nowhere.

### Remove it for good

**This deletes your data.**

1. In `site/values/identity.yaml`, take `actual-sso-blueprint` out of the list. **Do this first and let it arrive.**
   Sign-in for everything cannot restart while the list names something that is gone.
2. Delete `apps/actual.yaml` and `secrets/actual-app.sealed.yaml`, and take `actual` out of the lists in
   `platform.yaml` and `policy.yaml`.
3. Delete what was kept:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
   kubectl --context "$KUBE_CONTEXT" -n argocd delete applications.argoproj.io actual --ignore-not-found
   kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik delete configmap actual-sso-blueprint
   kubectl --context "$KUBE_CONTEXT" delete namespace actual
   ```

4. In the identity provider's admin page, delete the application and the provider `tockmox-actual`.

The backups stay in the store until you delete them there.

## Settings

Put these under `actual:` in `apps/actual.yaml`, beside `enabled`. The full list, with every default, is in
[chart/values.yaml](chart/values.yaml).

| Setting | What it does | Default |
|---|---|---|
| `host` | Another web address | `actual.<your domain>` |
| `signIn.groups` | Who may open it | `[tockmox-admins]` |
| `data.size` | Room for everything Actual keeps | `2Gi` |
| `privateCA` | Set `false` if your certificates come from a public issuer | `true` |
| `backup.endpoint`, `backup.bucket`, `backup.credentialsSecret`, `backup.extraEgress` | A backup store somewhere else | The one in your cluster |
| `backup.folder` | A folder inside the store. Give a name when you start again after removing Actual for good | None |
| `backup.keepDays` | How long backups are kept | `14` |
| `monitoring.enabled` | Set `false` if you turned observability off | `true` |

**Actual reaches nothing outside your cluster.** So it cannot connect to a bank.

## If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| Actual's pod says `CreateContainerConfigError` | Its secret has not arrived | Do step 2, and check that the change was sent |
| Actual's pod waits at `Init` | The sign-in does not answer yet, or your certificate is not there | Check step 3. With a public issuer, set `privateCA: false` |
| The browser shows **Fatal Error** | It does not trust your certificate. Clicking past the warning is not enough for Actual | [Install your certificate authority](../../docs/administration/tls-and-trust.md) on that computer |
| Actual's pod runs, and does not get ready | It started while the sign-in did not answer. It lets nobody in like that | Wait. It starts again by itself after three minutes |
| The backup says that the store does not answer, or refused | The store does not let Actual in | Check the lists in `platform.yaml` and `policy.yaml` |
| `could not find monitoring.coreos.com/...` in Argo CD | Observability is off | Set `monitoring.enabled: false` |

## What Actual is

[Actual Budget](https://github.com/actualbudget/actual) is made by its own project, not by Tockmox, and its licence is
MIT. Tockmox runs the image unchanged.
