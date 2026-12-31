# Vaultwarden: your passwords, on your own machine

Vaultwarden is a password manager. It works with the Bitwarden apps and browser extensions.

**It is off until you turn it on.** Nothing here runs on its own.

> **This is new.** Turning it on, signing in, both backups, a restore and the alert were tested on a throwaway
> machine. The commands of steps 1 to 3 below were not: the test applies the same files directly. **Keep your old
> password manager until you have done [Try a restore](#try-a-restore).**

## Two passwords, and what each one does

| | Your sign-in | Your master password |
|---|---|---|
| **What it is** | The one you use for everything here | A new one, only for your vault |
| **What it does** | Lets you in to Vaultwarden | Opens your vault, on your own device |
| **If you forget it** | An administrator gives you a new one | **Nobody can help. The vault is lost** |

- **The master password never leaves your device.** The server keeps locked data. An administrator cannot simply
  read your passwords, but can lock you out or change the pages your browser loads. Use a server you trust.
- **Write the master password down and keep the paper somewhere safe.** It is the only way back.
- **Do not keep the only copy of your sign-in password in here.** You need it to get in.

## Before you start

| You need | Why |
|---|---|
| Tockmox 0.10.0 or later, with https, sign-in and backups on | Vaultwarden uses all three |
| `kubectl`, `kubeseal` and `openssl` on your computer | For the commands below |
| Your site repository on your computer | You turn Vaultwarden on by adding a file to it |
| About 5 GB of free disk | 2 GB for the vaults, 2 GB for attachments, and room for backups |
| The name `vaultwarden.<your domain>` in your home DNS, pointing where your other Tockmox names point | Your computers and the cluster itself both look it up |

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
  -e "s|FILL_IN_SITE_REPO|$site|" "$TOCKMOX/apps/vaultwarden/site/vaultwarden.yaml" > "$SITE_REPO/apps/vaultwarden.yaml"
grep -E 'repoURL|targetRevision' "$SITE_REPO/apps/vaultwarden.yaml"
```

**Check:** four lines, and none of them says `FILL_IN`.

Open `apps/vaultwarden.yaml` and change two lines:

- `enabled: false` becomes `enabled: true`. **That line is the switch.**
- `firstAccount:` gets your own e-mail address, exactly as the identity provider has it. **Only this address
  can make the first account.**

Send the change, wait a few minutes, then look:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" get namespace vaultwarden
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get configmap vaultwarden-sso-blueprint
```

**Check:** both are found. Vaultwarden itself waits for step 2.

### 2. Make its secrets

This makes two random values and seals them, so that only your cluster can read them. Nothing is shown.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
seal() { kubeseal --context "$KUBE_CONTEXT" --format yaml --controller-name sealed-secrets --controller-namespace kube-system "$@"; }
client_secret="$(openssl rand -hex 32)"
kubectl --context "$KUBE_CONTEXT" create secret generic vaultwarden-app --namespace vaultwarden \
  --from-literal=backup-key="$(openssl rand -hex 32)" --from-literal=client-secret="$client_secret" \
  --dry-run=client -o yaml | seal > "$SITE_REPO/secrets/vaultwarden-app.sealed.yaml"
kubectl --context "$KUBE_CONTEXT" create secret generic tockmox-sso --namespace tockmox-authentik \
  --from-literal=VAULTWARDEN_CLIENT_SECRET="$client_secret" \
  --dry-run=client -o yaml | seal --merge-into "$SITE_REPO/secrets/sso.sealed.yaml"
unset client_secret
grep -c 'kind: SealedSecret' "$SITE_REPO/secrets/vaultwarden-app.sealed.yaml"
grep -c 'VAULTWARDEN_CLIENT_SECRET' "$SITE_REPO/secrets/sso.sealed.yaml"
```

**Check:** both numbers are 1 or more. Run this block **once**. A second run makes a new backup
key, which cannot open the file backups made before it.

**Keep two copies, so a restore is possible after you lose the cluster:**

- a copy of `secrets/vaultwarden-app.sealed.yaml` from your site repository, and
- the sealing key backup, made as described in [escrow the sealed-secrets key](../../docs/operations/sealed-secrets-key-escrow.md).

Keep both outside this cluster and outside Vaultwarden. The sealed file holds the backup key, and only the
sealing key backup can open it.

### 3. Let it use the backup store and sign-in

Add `vaultwarden` to three lists. **A list replaces the one before it, so keep every entry that is there.** If
a file does not have the list yet, add it as shown.

```yaml
# site/values/platform.yaml
garage:
  credentialsNamespaces: [tockmox-ai, tockmox-authentik, vaultwarden]
```

```yaml
# site/values/policy.yaml
platformNetpol:
  extraS3ClientNamespaces: [vaultwarden]
```

```yaml
# site/values/identity.yaml
authentik:
  blueprints:
    configMaps:
      - tockmox-sso-blueprints
      - vaultwarden-sso-blueprint
```

Send steps 2 and 3 together. When they have arrived, restart the part that reads the new sign-in value:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik rollout restart deployment \
  -l app.kubernetes.io/name=authentik,app.kubernetes.io/component=worker
```

### 4. Open it

1. Go to `vaultwarden.<your domain>`, or press the Vaultwarden tile.
2. Type the e-mail address from step 1 and choose **Use single sign-on**. Sign in as you do everywhere else.
3. **Choose your master password.** Long is better than complicated: four or five random words.

**Check:** you see an empty vault. Add an entry, lock the vault, and open it again with the master password.

In a Bitwarden app or browser extension, choose **Self-hosted** before you sign in, and give it the same address.

### 5. Let others in

**Nobody can sign up.** People come in by invitation, from inside Vaultwarden:

1. Make an organization: **New organization**. A family can share entries there.
2. Open it, then **Members > Invite member**, and give the e-mail address that the identity provider has.
3. They open Vaultwarden, use single sign-on, and choose a master password of their own. No mail is sent, so
   tell them yourself.
4. Go back to **Members** and confirm them.

They also have to be in a group that may open Vaultwarden: `tockmox-users` or `tockmox-admins`.

**Do not let people change their own e-mail address in the identity provider.** Vaultwarden trusts that address.
Somebody who could take an invited person's address could take the invitation.

### 6. Check the first backup

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n vaultwarden get backups.postgresql.cnpg.io
kubectl --context "$KUBE_CONTEXT" -n vaultwarden create job first-files --from=cronjob/vaultwarden-files-backup
kubectl --context "$KUBE_CONTEXT" -n vaultwarden wait job/first-files --for=condition=Complete --timeout=10m
kubectl --context "$KUBE_CONTEXT" -n vaultwarden logs job/first-files
```

**Check:** one backup says `completed`, and the last line starts with `OK:`. If the first backup says
`failed`, wait: another one starts every ten minutes until one completes.

## Your data and its backups

| What | Where it is | Backed up | What you can lose |
|---|---|---|---|
| Vaults, accounts, organizations | The database `vaultwarden-db` | All the time, and in full every night. Kept 14 days | A few minutes |
| Attachments, Sends, the server's signing key | The volume `vaultwarden-files` | Every six hours. Each file is read back and compared | Six hours of new attachments |
| Settings and the two secrets | Your site repository, the secrets sealed | With your repository and the cluster's sealing key | Nothing |

**Who can read a backup?**

- **Entries and attachments stay locked** with each person's master password.
- **The file backup is locked once more,** with the backup key of step 2. Without that key it cannot be restored.
- **The database backup is not locked as a whole.** Somebody who gets it cannot open a vault, but sees e-mail
  addresses, times of changes and the secrets of two-step login, and can try to guess weak master passwords. The
  store in your cluster cannot encrypt it. If you use a store somewhere else, choose one that does.
- **The backups are in the same cluster.** They do not help when the machine is lost. For that, name a store
  somewhere else ([Settings](#settings)).
- **You get an alert** when Vaultwarden does not answer for five minutes (`VaultwardenDown`), and when no recent
  backup has been seen for ten hours (`VaultwardenBackupOld`).

### Try a restore

This restores the newest backup beside your Vaultwarden, which is only read. It needs `python3`.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/vaultwarden/rehearse-restore.sh" start "$KUBE_CONTEXT" vaultwarden-rehearsal
```

The numbers should match, except for what you added since the last backup. **Now open an entry, because numbers
do not prove that it opens:**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" -n vaultwarden-rehearsal port-forward deployment/vaultwarden 8080:8080
```

Open `http://localhost:8080`, and sign in with your e-mail address and **master password**. The copy has no single
sign-on. **Check:** an entry you know is there and shows its password.

**Then remove the copy. It holds everybody's vault.** Stop the command above with Ctrl-C first:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
"$TOCKMOX/apps/vaultwarden/rehearse-restore.sh" remove "$KUBE_CONTEXT" vaultwarden-rehearsal
```

### Restore for real

Change `apps/vaultwarden.yaml` in your site repository. The restored database gets a new name, so that its own
backups never mix with the ones it came from.

```yaml
          vaultwarden:
            enabled: true
            database: { name: vaultwarden-db-2 }
            restore: { enabled: true, serverName: vaultwarden-db }
```

- **Leave these lines there afterwards.** They describe the database you now have.
- **It needs the backup key** the backup was made with. The Secret from your site repository has it.
- **The old database is not deleted.** Remove it yourself when you are sure.
- **Files come back only into an empty volume.** If files are there, they are left as they are.
- **If you need it a second time,** use `vaultwarden-db-3`, with `serverName: vaultwarden-db-2`.

**Check:** sign in and open an entry you know.

## Bring your passwords from somewhere else

See [Import](IMPORT.md). **Read it first: the file you export is not locked.**

## The admin page

**It is off, and you rarely need it.** If you want it for a while:

1. Make a password for it and its hash. Only the hash is kept:

   ```bash
   docker run --rm -it vaultwarden/server:1.38.0-alpine /vaultwarden hash
   ```

   The value is what stands between the quotes, from `$argon2id$` on.
2. Add it to `secrets/vaultwarden-app.sealed.yaml` as the key `admin-token-hash`, as in step 2, with `--merge-into`.
3. Set `adminPage: { enabled: true }`, send both changes, and open `vaultwarden.<your domain>/admin`.

- **Vaultwarden does not start with a password that is not hashed.**
- **What you change on that page is gone at the next start.** The file in your site repository decides.
- **Everybody who reaches the address can try passwords there.** Turn it off again when you are done.

## Turn it off

Set `enabled: false` in `apps/vaultwarden.yaml`. **Vaultwarden stops, and your passwords stay.** The database keeps
running and keeps being backed up. Set it back to `true` and everything is there again. While it is off,
Argo CD shows Vaultwarden as out of sync: that is the data it was told to keep. The tile stays too, and leads
nowhere.

### Remove it for good

**This deletes everybody's passwords.** Let each person export theirs first.

1. In `site/values/identity.yaml`, take `vaultwarden-sso-blueprint` out of the list. **Do this first and let it
   arrive.** Sign-in for everything cannot restart while the list names something that is gone.
2. Delete `apps/vaultwarden.yaml` and `secrets/vaultwarden-app.sealed.yaml`, and send the change.
3. Delete what was kept:

   ```bash
   : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
   kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik delete configmap vaultwarden-sso-blueprint
   kubectl --context "$KUBE_CONTEXT" delete namespace vaultwarden
   ```

4. Now take `vaultwarden` out of the lists in `platform.yaml` and `policy.yaml`. Not earlier: the database sends its
   last log to the store when it stops, and it waits for minutes if it cannot.
5. In the identity provider's admin page, delete the application and the provider `tockmox-vaultwarden`, and the
   scope mapping `tockmox-vaultwarden-email`.

The backups stay in the store until you delete them there. **If you turn Vaultwarden on again after this, set
`backup.folder` to a new name.** A new database refuses a folder that holds another one's backups, and then
nothing is backed up.

## Settings

Put these under `vaultwarden:` in `apps/vaultwarden.yaml`, beside `enabled`. The full list, with every default, is
in [chart/values.yaml](chart/values.yaml).

| Setting | What it does | Default |
|---|---|---|
| `firstAccount` | The address that may make the first account | None. You have to set it |
| `signIn.groups` | Who may open it | `[tockmox-admins, tockmox-users]` |
| `signIn.only` | `false` also allows e-mail and master password alone | `true` |
| `adminPage.enabled` | Vaultwarden's own admin page | `false` |
| `iconDownloads` | Fetches website icons. Those websites then learn that they are in a vault here | `false` |
| `files.size` | Room for attachments and Sends | `2Gi` |
| `backup.endpoint`, `backup.bucket`, `backup.credentialsSecret`, `backup.extraEgress` | A backup store somewhere else | The one in your cluster |
| `backup.folder` | A folder inside the store. Needs a new name when you start again after removing Vaultwarden for good | None |
| `privateCA` | Set `false` if your certificates come from a public issuer | Follows your site |
| `monitoring.enabled` | Set `false` if you turned observability off | `true` |

If you take a group out of `signIn.groups`, also remove it from the application in the identity provider.

**Vaultwarden reaches nothing outside your cluster.** So it cannot check passwords against public leaks, send mail,
or wake the phone apps. The apps still update when you open them.

## If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| "Signups are disabled. You will need an invitation" | Nobody invited this address | Compare it with `firstAccount`, or invite it ([step 5](#5-let-others-in)) |
| The identity provider is broken and you need a password now | Sign-in goes through it | Your apps still open what they have. To sign in again, set `signIn: { only: false }`, and use e-mail and master password |
| The pod says `CreateContainerConfigError` or waits at `Init` | Its secret or your site's certificate has not arrived | Do step 2. If you use a public issuer, set `privateCA: false` |
| The button leads to an error at the identity provider | Sign-in does not know Vaultwarden yet | Check step 3, then restart the worker as shown there |
| Every backup says `failed` | The store does not let Vaultwarden in | Check the lists in `platform.yaml` and `policy.yaml` |
| A restore says that the backup key does not open the backup | The Secret has another key than the one it was made with | Use the copy of `secrets/vaultwarden-app.sealed.yaml` you kept in step 2, with the sealing key backup it was made with ([escrow](../../docs/operations/sealed-secrets-key-escrow.md)) |

## What Vaultwarden is

[Vaultwarden](https://github.com/dani-garcia/vaultwarden) is made by its own project, not by Tockmox and not by
Bitwarden. Its licence is the GNU AGPL, version 3. Tockmox runs it unchanged.
