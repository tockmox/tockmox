---
okf_version: "0.2"
type: HowTo
title: "Rebuilding from the off-site copy"
description: "What the built-in forge keeps off the cluster (the off-site copy, the nightly forge dump, the recovery kit), the alerts that watch them, what a rebuild can lose, and the two commands: rebuild a lost cluster, or repair only its forge."
tags: [forge, recovery, rebuild, backup, off-site, recovery-kit]
status: stable
generated:
  by: hand
  at: 2026-11-04
tockmox:
  classification: public
  audience: [operator]
---

# Rebuilding from the off-site copy

The built-in forge is the Git server that holds your site's settings. If the cluster or the forge is lost,
you rebuild from two things kept off the cluster: **the off-site copy** and **the recovery kit**.

**This brings back your settings and review history, not your applications' data.**
For data, see [backup and restore](../operations/backup-restore.md).

## Choose

| What happened | Do this |
|---|---|
| Nothing yet. You want to be ready | [Check the copy and the kit](#check-the-copy-and-the-kit-without-a-cluster) |
| The cluster is gone | [Rebuild a lost cluster](#rebuild-a-lost-cluster) |
| The cluster runs, and nobody can approve a change (sign-in is down) | [Emergency only: merge a change when nobody can approve it](#emergency-only-merge-a-change-when-nobody-can-approve-it) |
| The cluster runs, but the forge is gone | [Repair only the forge](#repair-only-the-forge). **It deletes every other repository in the forge**, and stops to ask for an extra flag if there are any |
| A quarter has passed | [The drill](#rehearse-the-rebuild-the-drill), on a throwaway cluster |

## Get ready

1. Keep the recovery kit away from the cluster **and** away from the off-site copy.
2. Keep what opens the kit (your age key or passphrase) somewhere safe.
3. Set the values in [Set these once](#set-these-once).
4. Run the [check](#check-the-copy-and-the-kit-without-a-cluster). It changes nothing.

**Success condition:** the check reports `kit opened`, and the commit it names is one you know.

| What you see | Why | What to do |
|---|---|---|
| `TockmoxSiteRepositoryNoOffsiteCopy` | There is no off-site copy | [Set one up](../deployment/install.md#optional-keep-a-copy-of-your-site-repository-elsewhere) |
| `TockmoxSiteRepositoryCopyBehind` | The copy is more than 15 minutes behind | Check the off-site job and its destination |
| `TockmoxSiteRebuildDrillOverdue` | The drill failed or is due | Run [the drill](#rehearse-the-rebuild-the-drill) |
| `TockmoxForgeApproverOutsideGroup` or `TockmoxForgeApproversCheckDown` | Someone outside the admin group can approve changes, or the check for that has stopped | See [the approvers watcher](site-forge.md#the-approvers-watcher) |
| The check refuses the passphrase, bundle or checksum | The kit or copy is not usable as given | Fix it now, before you need it |
| Every layer shows `ComparisonError` | The forge is not answering | If its volume is intact, restart it. If its claim is gone, [look for a kept volume](../operations/backup-restore.md#a-volume-was-deleted) first. If it is lost, [repair](#repair-only-the-forge) |
| `HTTP 400` from a bucket, although the credentials are right | Your `curl` is too old to sign the request the way some stores need. Seen with curl 7.81 on Ubuntu 22.04 | Use a computer with a newer `curl`, or fetch the copy with another S3 tool and use [a copy on media](#the-copy-and-the-dump-on-media). Which `curl` is new enough was not tested |
| `--site-out ... already exists` | An earlier check or rebuild left its checked-out copy there | Name a new directory. Nothing was installed |

After a rebuild or a repair, **keep the new recovery kit**. See the step's success condition.

## About this page

What the forge is:
[the built-in site forge](site-forge.md). Setting the copy up:
[install § publish to the built-in forge](../deployment/install.md#publish-to-the-built-in-forge).

## What is kept off the cluster

| What | When | Where | What it holds |
|---|---|---|---|
| **The off-site copy** | Within about a minute of every merge | The destination you gave `bootstrap-forge`: an S3-compatible bucket (a git bundle, plus a pointer to the latest) or a git remote the forge mirrors `main` to | The site repository's full history on `main` |
| **The forge dump** | Every night at 21:15, the cluster's time zone, and once at install | The same destination | Every pull request, review, review comment and issue comment, as the forge returned them, and the repository's own record |
| **The recovery kit** | Written by `bootstrap-forge`, and again by every rebuild and repair | Wherever you put it: **not** the cluster, and not the off-site destination | The forge's own secrets (its `app.ini`, which a restore needs), the forge administrator's credential, and your sealing-key backup, in one encrypted file |

**Keep the kit apart from the copy.** One leaked bucket credential should not hand
over both the history and the keys that open it. The kit is encrypted to the age
key or passphrase you chose, and cannot hold what opens it.

**A bucket with versioning or object lock keeps every earlier copy**, so a
rewritten history is visible and recoverable. On a git remote, protect `main` from
force pushes: the forge's mirror then fails to rewrite it, and the lag alert
below fires.

**What the dump does not hold:** the forge's branch rule, its teams and its
sign-in. Reading them needs the forge's administrator, which the nightly job does
not hold, and it does not need them: the rebuild and the repair create all three
again from the installer's options. **So the installer owns those settings.**
Change them by re-running it with new options, never in the forge's own pages,
where a rebuild or a repair would put them back.

## What watches them

| Alert | Fires when |
|---|---|
| `TockmoxSiteRepositoryCopyBehind` | The off-site copy's latest commit has differed from the forge's for more than 15 minutes |
| `TockmoxSiteRepositoryNoOffsiteCopy` | The site has no off-site copy at all. It persists, and you can snooze or dismiss it like any other alert |
| `TockmoxSiteRebuildDrillOverdue` | The last [rebuild drill](#rehearse-the-rebuild-the-drill) failed, or passed more than 92 days ago, or the site is older than 92 days and has never had one. The daily `tockmox-forge-drill-check` job reads the drill's record from the destination; its log says which |

Both go wherever the site's other alerts go. A failed copy or dump job also leaves
a failed Job, which the platform's failed-Job alert reports.

## What a rebuild can lose

**A rebuild can lose the commits made since the last off-site copy (up to the 15
minutes the copy may fall behind before its alert fires), any change made by hand
to the forge's own settings, and the review history written since the last forge
dump (up to a day of it).** The review history in the dump comes back in a
different shape: each pull request returns as one closed issue labelled
`restored-from-dump`, holding its description, its reviews and its comments in
order, with who wrote each and when. They are a record to read, not pull requests
to reopen, and a rerun skips an issue already there. From 0.9.1 the next dump
carries these issues too, so a second rebuild or repair brings the same history
back. If the dump job cannot read them it fails, and the dump before it stays the
latest. **If you repaired or rebuilt the forge with 0.9.0,** the dumps made since then
lack the changes from before the repair, but the forge still has them. Run
`bootstrap-forge` again from 0.9.1, and let one dump finish, before you repair a
second time. In a bucket the older dumps also stay, under `dumps/`. The dump itself stays
readable in the destination, as the JSON the forge returned. Running workloads and
their data volumes are the business of
[backup and restore](../operations/backup-restore.md), as before.

## Set these once

**YOU SUPPLY:** where the off-site copy is, as you gave it to `bootstrap-forge`,
and what opens the recovery kit. They are exported once here, so every block
below is pasteable as printed.

**WORKSTATION**

```bash
export TOCKMOX=YOUR_TOCKMOX_CLONE_PATH
export S3_ENDPOINT=YOUR_S3_ENDPOINT
export S3_BUCKET=YOUR_BUCKET
export S3_CREDENTIALS="$HOME/tockmox-backup/offsite-credentials"
export KIT="$HOME/tockmox-backup/tockmox-recovery-kit.tar.age"
export AGE_IDENTITY=YOUR_AGE_IDENTITY_FILE
export AGE_PUBLIC_KEY=YOUR_AGE_PUBLIC_KEY
ls "$TOCKMOX/install/tockmox-install.sh" "$KIT" "$S3_CREDENTIALS" "$AGE_IDENTITY"
```

**Success condition:** `ls` lists all four files. `S3_CREDENTIALS` holds two
lines, the access key id and then the secret key. **On a git-remote copy**, in
every block below replace the three `--offsite-s3-*` flags with
`--offsite-git URL --offsite-git-credentials FILE`, plus `--offsite-git-ca FILE`
if the remote's certificate is from your own CA. **For a passphrase kit**,
replace `--age-identity "$AGE_IDENTITY"` with `--passphrase-file FILE`.

## Check the copy and the kit, without a cluster

**Do this now and then, and before you need it.** `--dry-run` fetches the copy and
checks it (its SHA-256, `git bundle verify`, the commit the pointer names, that the
tree is a built-in-forge site), opens the kit and checks it, names the copy's age,
and touches no cluster.

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${S3_ENDPOINT:?export S3_ENDPOINT first, see Set these once}"
: "${KIT:?export KIT first, see Set these once}"
"$TOCKMOX/install/tockmox-install.sh" --restore-from offsite \
  --offsite-s3-endpoint "$S3_ENDPOINT" --offsite-s3-bucket "$S3_BUCKET" \
  --offsite-s3-credentials "$S3_CREDENTIALS" \
  --kit "$KIT" --age-identity "$AGE_IDENTITY" \
  --kit-out "$HOME/tockmox-backup/tockmox-recovery-kit-new.tar.age" \
  --site-out ./tockmox-site-restored \
  --dry-run
```

**Success condition:** it reports the copy's `main` (commit, subject, age and
commit count) and `kit opened`, and changes nothing on any cluster. **It leaves the site
checked out in `./tockmox-site-restored`.** A later run refuses a directory that exists,
so delete this one after a routine check. In a real rebuild, keep it: you edit it. A copy older than
`--max-age-hours` (default 24) is called out by its age. **Every refusal comes
here, before any cluster is touched:** a wrong passphrase, a corrupt bundle, a
checksum that does not match, or a site generated for another forge.

**The checksum proves the copy arrived whole, not who wrote it.** It is kept
beside the copy, so anyone who can write to the off-site destination can replace
both. Give that destination credentials of its own, turn on versioning, and before
you rebuild, check that the `main` commit it reports is one you know.

## Rebuild a lost cluster

**Run once, on 2026-12-23,** on a single-node test cluster whose machine and disk were
deleted first. The site came from a copy on media, and both databases from an S3 store
outside the cluster. Every marked row and every account came back. The chats did not: their
volume had no backup outside the cluster. **Not tested:** reading the copy straight from a
bucket, restoring volumes, and a second site on another network.

**Use this when** the cluster is gone and your site was on the built-in forge.

**Have in hand:**

- a new cluster with ArgoCD installed and **nothing else**: follow
  [prepare a fresh cluster](../deployment/fresh-install.md) up to and including
  section 6, and stop before section 7;
- the off-site copy's address and credentials, the recovery kit, and what opens the kit;
- a Tockmox checkout at the revision your site runs;
- for each database that archived **outside** the lost cluster, the PostgreSQL image it
  ran ([readiness check 3](../operations/second-site-dr.md#before-the-disaster-the-readiness-check)).

**The rebuild command applies `bootstrap/root.yaml` itself.** From that moment each
database starts, and one that starts empty cannot be told to recover later. So the
recovery settings go into the copy **before** you rebuild. Steps 2 to 5 do that.

**1. Check the copy and the kit.** Set the values in [Set these once](#set-these-once), then
run [the check](#check-the-copy-and-the-kit-without-a-cluster). It leaves your site in
`./tockmox-site-restored`.

**Success condition:** `kit opened`, and a commit you know. Write its age down: later steps
make a newer commit, so only this run tells you how old your settings are.

**2. Decide whether each database can recover.** Look at where it archived:

**WORKSTATION**

```bash
grep -n -E 'endpoint:|objectStoreName:|serverName:|destinationPath:' \
  ./tockmox-site-restored/site/values/ai.yaml ./tockmox-site-restored/site/values/identity.yaml
```

| What you see | What to do |
|---|---|
| An `endpoint` outside the lost cluster, or an `objectStoreName` whose store is outside it | It can recover. Go on with step 3 for that database |
| Nothing, or an address containing `tockmox-garage` | Its archive was in the lost cluster and is gone. **Leave recovery off.** It starts empty |

If no database can recover and your network is unchanged, go to step 6 and use the
[short form](#the-short-form-no-database-to-recover).

**3. Turn recovery on in the copy.** Edit the files under
`./tockmox-site-restored/site/values/`. Merge these into the blocks that are there: a
second `modelGateway:` or `identity:` at the left margin would replace the first.
**YOU SUPPLY:** the PostgreSQL images. Leave out a database that cannot recover.

```yaml
# site/values/ai.yaml
modelGateway:
  database:
    imageName: YOUR_GATEWAY_POSTGRESQL_IMAGE
    recovery:
      enabled: true
      serverName: tockmox-litellm-db
    backup:
      serverName: tockmox-litellm-db-r1
```

```yaml
# site/values/identity.yaml
identity:
  database:
    imageName: YOUR_IDENTITY_POSTGRESQL_IMAGE
    recovery:
      enabled: true
      serverName: tockmox-authentik-db
    backup:
      serverName: tockmox-authentik-db-r1
```

- `recovery.serverName` is the name the lost database archived under. That is its
  `backup.serverName` if step 2 printed one, else the cluster's name, as above.
- `backup.serverName` must be **new**. The chart refuses the old one.
- **If you do not know a database's image, leave its `imageName` out.** The gateway's then
  takes the operator's default, and Authentik's the one the chart names. If the recovery
  fails and its log names an incompatible version, set the right image, delete that
  `Cluster`, and let ArgoCD make it again. The archive is only read.
- If the network changed, set `addressPool.range`, `global.lanCIDR` and the
  [node gateway addresses](../deployment/install.md#1f-name-each-nodes-gateway-address-for-the-policy-layer)
  now too.

**4. Check that the settings render as a recovery.** The first line fetches the charts'
parts and needs the internet.

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
"$TOCKMOX/tools/helm-deps.sh"
for layer in ai identity; do
  helm template t "$TOCKMOX/charts/tockmox-$layer" \
    -f ./tockmox-site-restored/site/values/global.yaml \
    -f "./tockmox-site-restored/site/values/$layer.yaml" \
    | grep -E '^    (recovery|initdb):$' | sed "s/^/$layer /"
done
```

**Success condition:** each database you are recovering prints `recovery:`. `initdb:` means
it would start empty: fix step 3 before you go on. Nothing after this point can.

**5. Commit it, and pack the copy again** with a checksum beside it:

**WORKSTATION**

```bash
git -C ./tockmox-site-restored diff --stat
git -C ./tockmox-site-restored add -A site/values
git -C ./tockmox-site-restored -c user.name="Site recovery" -c user.email="recovery@localhost.invalid" \
  commit -m "Recover the databases on this rebuild"
git -C ./tockmox-site-restored bundle create "$PWD/site-recovery.bundle" HEAD refs/heads/main
openssl dgst -sha256 -r site-recovery.bundle > site-recovery.bundle.sha256
cat site-recovery.bundle.sha256
```

**Success condition:** the `diff` names only the files you edited, and the last line starts
with 64 letters and digits.

**Optional: bring the review history too.** This route does not read the forge dump from
the destination by itself. For a bucket, fetch it first, and add
`--dump ./forge-dump.tar.gz` to the command in step 6. If you set a prefix or a region for
the bucket, use them here. Without it the rebuild warns and goes on, and the old dump
stays in the bucket.

**WORKSTATION**

```bash
: "${S3_ENDPOINT:?export S3_ENDPOINT first, see Set these once}"
: "${S3_BUCKET:?export S3_BUCKET first, see Set these once}"
: "${S3_CREDENTIALS:?export S3_CREDENTIALS first, see Set these once}"
fetch_copy() {
  printf 'user = "%s:%s"\n' "$(sed -n 1p "$S3_CREDENTIALS")" "$(sed -n 2p "$S3_CREDENTIALS")" \
    | curl -fsS -K - --aws-sigv4 "aws:amz:us-east-1:s3" -o "$2" "$S3_ENDPOINT/$S3_BUCKET/$1"
}
fetch_copy latest-dump latest-dump \
  && DUMP_KEY="$(awk '$1=="dump"{print $2; exit}' latest-dump)" \
  && fetch_copy "$DUMP_KEY" forge-dump.tar.gz \
  && fetch_copy "$DUMP_KEY.sha256" forge-dump.tar.gz.sha256 \
  && ls -l forge-dump.tar.gz forge-dump.tar.gz.sha256
```

**Success condition:** both files are listed. A `404` means the bucket holds no dump: go on
without it.

**6. Rebuild from the edited copy.** It opens the kit, restores your sealing key **before**
the sealed-secrets controller starts, installs the forge and seeds it from the copy,
creates the branch rule, teams and sign-in again, and applies the root Application. The
off-site flags are still needed: they set the new forge's own copy up.

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${S3_ENDPOINT:?export S3_ENDPOINT first, see Set these once}"
: "${KIT:?export KIT first, see Set these once}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first: the context of the NEW cluster}"
"$TOCKMOX/install/tockmox-install.sh" --restore-from file:./site-recovery.bundle \
  --offsite-s3-endpoint "$S3_ENDPOINT" --offsite-s3-bucket "$S3_BUCKET" \
  --offsite-s3-credentials "$S3_CREDENTIALS" \
  --kit "$KIT" --age-identity "$AGE_IDENTITY" \
  --kit-out "$HOME/tockmox-backup/tockmox-recovery-kit-new.tar.age" \
  --site-out ./tockmox-site-rebuilt \
  --context "$KUBE_CONTEXT"
```

**Success condition:** it ends with `rebuilt from the copy at <commit> (<age>)`, and that
commit is the one you made in step 5. Then ArgoCD syncs the layers from the new forge
([install § watch the waves](../deployment/install.md#3c-watch-the-waves)).

**For a minute or two the databases say `Cluster cannot proceed to reconciliation due to an
unknown plugin being required`.** That is normal: the backup program is still starting.

**It writes a new recovery kit** (`--kit-out`): the new forge has new secrets, so the old
kit no longer opens it. Keep the new one as you kept the old.

**7. Prove each database came back with its data,** with
[second location, step 5](../operations/second-site-dr.md#5-prove-the-databases-came-back-with-their-data--required).
A database that started empty reports healthy too.

**8. Finish.**

1. Once `tockmox-identity` is `Healthy`,
   [connect the forge's sign-in](../deployment/install.md#connect-the-built-in-forges-sign-in).
2. Restore the volumes you have backups for
   ([second location, step 6](../operations/second-site-dr.md#6-restore-the-volumes--conditional)).
3. Do [cut over and close the loop](../operations/second-site-dr.md#7-cut-over-and-close-the-loop--required):
   DNS, trust in the platform's CA, a new sealing-key export, and the old cluster's fate.
4. Leave the recovery settings in place. **For the next loss,** the archives are under the
   `-r1` names.

**What you lose:** see [what a rebuild can lose](#what-a-rebuild-can-lose) for your settings
and review history. Each database loses what its archive had not received, or everything if
its archive was in the cluster. Volumes come back only from a Longhorn backup kept outside
the cluster.

### The short form: no database to recover

Only when step 2 found no database that can recover. **Every database starts empty.** It
reads the copy from the destination, and restores the review history from the latest forge
dump by itself. Every Application already names the forge's in-cluster address, which is
the same on every cluster, so no URL is rewritten.

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${S3_ENDPOINT:?export S3_ENDPOINT first, see Set these once}"
: "${KIT:?export KIT first, see Set these once}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first: the context of the NEW cluster}"
"$TOCKMOX/install/tockmox-install.sh" --restore-from offsite \
  --offsite-s3-endpoint "$S3_ENDPOINT" --offsite-s3-bucket "$S3_BUCKET" \
  --offsite-s3-credentials "$S3_CREDENTIALS" \
  --kit "$KIT" --age-identity "$AGE_IDENTITY" \
  --kit-out "$HOME/tockmox-backup/tockmox-recovery-kit-new.tar.age" \
  --site-out ./tockmox-site-rebuilt \
  --context "$KUBE_CONTEXT"
```

Its success condition is step 6's, with the commit that step 1 reported. Then do step 8.

### No off-site copy, but you have a clone

A clone of the site, or the directory the installer wrote, can stand in for the copy if you
also hold the sealing-key backup (`sealed-secrets-key.enc`) and what opens it. You lose
every change merged after the clone was last updated.

1. Make the edits in step 3 in the clone, on `main`, and commit them.
2. Restore the key
   ([escrow § restore onto a rebuilt cluster](../operations/sealed-secrets-key-escrow.md#6-restore-onto-a-rebuilt-cluster--conditional)).
3. Run `bootstrap-forge` as on a first installation
   ([install § publish to the built-in forge](../deployment/install.md#publish-to-the-built-in-forge)),
   with a new `--kit-out` name. Give it an off-site destination this time.
4. Apply the root ([install § 3a](../deployment/install.md#3a-apply-the-root-application)),
   then go on with steps 7 and 8 above.

**With neither a copy nor a clone, or without the sealing key, the site cannot be rebuilt.**
Install again from the start.

### The copy and the dump on media

**A copy carried in on media** (a disconnected site, or a bucket you cannot reach):
`--restore-from file:PATH` in place of `offsite` and the destination flags. The
file is checked against `PATH.sha256` beside it, or the `--sha256 HEX` you give,
and refused if it does not match. Bring the forge dump on the same media and name
it with `--dump FILE`; it is checked the same way, against `FILE.sha256` or
`--dump-sha256 HEX`.

**An older curl.** A restore from a bucket signs its requests with `curl`. An
older `curl`, such as 7.81, passes the first check and can still fail to sign
requests to some S3 compatible stores: reading the copy then fails, for example
with HTTP 400. In that case fetch the copy yourself and use
`--restore-from file:PATH`.

**The forge dump is checked before anything touches the cluster**, beside the copy:
its checksum, its own counts, and that it is the dump of this site's repository.
A dump that fails a check stops the rebuild with nothing installed. With no dump
at the destination, the rebuild warns and goes on without the review history.
`--no-review-history` skips the dump on purpose. The repair below restores the
review history the same way.

## Repair only the forge

**When:** the cluster runs and the forge does not, because its volume or the node
it sat on was lost. **If only its claim was deleted and the volume was on the `longhorn`
class, the volume may still be there:** [reattach it](../operations/backup-restore.md#a-volume-was-deleted)
instead, and nothing is lost. ArgoCD shows `ComparisonError` on every layer, and your apps
keep running.

`repair-forge` reinstalls **only** the forge, seeds it from the copy and gives
ArgoCD its read credential again. Nothing else is touched, and ArgoCD reads the
same commit it read before. It needs no kit to open, because the cluster still
holds your sealing key; it writes a new kit, so give it your current sealing-key
backup to fold in.

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${S3_ENDPOINT:?export S3_ENDPOINT first, see Set these once}"
: "${AGE_PUBLIC_KEY:?export AGE_PUBLIC_KEY first, see Set these once}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first}"
"$TOCKMOX/install/tockmox-install.sh" repair-forge \
  --offsite-s3-endpoint "$S3_ENDPOINT" --offsite-s3-bucket "$S3_BUCKET" \
  --offsite-s3-credentials "$S3_CREDENTIALS" \
  --kit-out "$HOME/tockmox-backup/tockmox-recovery-kit-new.tar.age" --age-recipient "$AGE_PUBLIC_KEY" \
  --sealing-key-backup "$HOME/tockmox-backup/sealed-secrets-key.enc" \
  --context "$KUBE_CONTEXT"
```

**Success condition:** it ends with `the forge was repaired from the copy at
<commit> (<age>)`, after checking that every Application reads the same revision
and health against the new forge as before. An Application that reads differently
is read again 10 seconds later, and only one that differs on both reads is
reported: one caught mid-sync (`Progressing`) that settles is not a change. **It refuses a forge that answers**,
whether its `main` holds the copy's commit (there is nothing to repair) or is
older than it (a repair would still lose pull requests and reviews newer than the
last nightly dump); `--force` overrides that. It also refuses when the forge is down but its volume is intact, which is a
restart, not a repair.

**A repair deletes every other repository in the forge.** It replaces the forge's
whole volume and brings back only `tockmox/site`, because the off-site copy holds
nothing else. So it stops, names them and changes nothing when the forge holds
any other repository, one that you made or `tockmox/charts` on a disconnected
site. Clone the ones you want to keep, then add `--delete-other-repos`. Push the
charts repository again after the repair
([air gap](../deployment/airgap.md#serve-the-charts-repository-from-the-built-in-forge)).

**If the forge is dead and its volume is still there,** the repair cannot list
what the volume holds, so `--force` alone stops too. When you accept losing
everything on the volume, give both `--force` and `--delete-other-repos`.

## Emergency only: merge a change when nobody can approve it

**Use this only in an emergency, during a recovery,** when a change must reach `main` and no approver can
sign in: Authentik's database is down, or you are the only admin and need your own change
merged. It uses the forge administrator's credential, which can merge past the branch rule.
**It skips the review that protects your site,** so read your change twice. The merge stays
in the history.

**Have in hand:** `kubectl` access to the cluster, and the forge running.

**1. Open a way to the forge and clone the site.** This does not use Authentik. Keep this
terminal open until step 3.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-forge port-forward svc/tockmox-forge-http 3000:3000 >/dev/null 2>&1 &
FORGE_FORWARD=$!
sleep 3
FORGE_PASS="$(kubectl --context "$KUBE_CONTEXT" -n tockmox-forge get secret tockmox-forge-admin -o jsonpath='{.data.password}' | base64 -d)"
forge_git() {
  GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraHeader \
  GIT_CONFIG_VALUE_0="Authorization: Basic $(printf 'tockmox-admin:%s' "$FORGE_PASS" | base64 | tr -d '\n')" git "$@"
}
forge_git clone http://127.0.0.1:3000/tockmox/site.git "$HOME/tockmox-site-recovery"
git -C "$HOME/tockmox-site-recovery" switch -c recovery
```

**Success condition:** the clone finishes, and git reports the new branch `recovery`.

**2. Make the change** in `$HOME/tockmox-site-recovery`, as the page that sent you here
says. Then read what you are about to merge:

**WORKSTATION**

```bash
git -C "$HOME/tockmox-site-recovery" add -A
git -C "$HOME/tockmox-site-recovery" diff --cached
git -C "$HOME/tockmox-site-recovery" -c user.name="Site recovery" -c user.email="recovery@localhost.invalid" \
  commit -m "Recovery change, merged by the forge administrator"
```

**3. Push it, open the pull request and merge it.**

**WORKSTATION**

```bash
forge_api() { curl -sS -K <(printf 'user = "tockmox-admin:%s"\n' "$FORGE_PASS") -H 'Content-Type: application/json' "$@"; }
forge_git -C "$HOME/tockmox-site-recovery" push origin recovery
PR="$(forge_api -X POST -d '{"title":"Recovery change","head":"recovery","base":"main"}' \
  http://127.0.0.1:3000/api/v1/repos/tockmox/site/pulls | grep -o '"number":[0-9]*' | head -1 | cut -d: -f2)"
echo "pull request: $PR"
sleep 5
forge_api -o /dev/null -w '%{http_code}\n' -X POST -d '{"Do":"merge","force_merge":true,"delete_branch_after_merge":true}' \
  "http://127.0.0.1:3000/api/v1/repos/tockmox/site/pulls/$PR/merge"
unset FORGE_PASS
kill "$FORGE_FORWARD"
```

**Success condition:** a pull request number, then `200`. ArgoCD applies the change within
minutes. `000` means the forge did not answer, so the change may or may not be merged. For
any number but `200`, look at the newest commit on `main` before you try again: run step 1
with a new folder name, then `git -C YOUR_NEW_FOLDER log -1 origin/main`.

**Run once on a cluster,** on 2026-12-23, on a new installation of a 0.9.0 pre-release: the
merge returned `200`, and the change was live about three and a half minutes later.

When sign-in works again, read the merged change in the forge with a second person.

## Rehearse the rebuild: the drill

**Once a quarter, on a throwaway cluster.** The drill is the rebuild above, run for
real from the latest off-site copy and your real recovery kit, onto a cluster you
then throw away. Before the rebuild it proves the three refusals on the same copy
and kit, each as a dry run that touches no cluster: a stale copy is named as
stale, a corrupt bundle is refused, a wrong passphrase stops before anything is
installed. It then rebuilds, waits for every Application to be `Synced` and
`Healthy`, and writes its result next to the copy (`drill/latest` in the bucket,
or the `forge-drill` branch on a git remote). The site's daily
`tockmox-forge-drill-check` job reads that record, and
`TockmoxSiteRebuildDrillOverdue` fires when the drill failed or is due.

**The throwaway forge only reads the destination.** The drill rebuilds with
`--no-offsite-setup`, so the second forge never writes to the site's copy.
Delete the throwaway cluster when the drill ends.

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${S3_ENDPOINT:?export S3_ENDPOINT first, see Set these once}"
: "${KIT:?export KIT first, see Set these once}"
: "${DRILL_CONTEXT:?export DRILL_CONTEXT first: a THROWAWAY cluster with Argo CD and nothing else}"
"$TOCKMOX/install/tockmox-install.sh" rebuild-drill --restore-from offsite \
  --offsite-s3-endpoint "$S3_ENDPOINT" --offsite-s3-bucket "$S3_BUCKET" \
  --offsite-s3-credentials "$S3_CREDENTIALS" \
  --kit "$KIT" --age-identity "$AGE_IDENTITY" \
  --kit-out "$(mktemp -d)/drill-kit.tar.age" \
  --site-out "$(mktemp -d)/tockmox-site-drill" \
  --context "$DRILL_CONTEXT"
```

**Success condition:** it ends with `rebuild drill PASSED in <seconds> s from
<commit>; refusals proven: stale,corrupt,passphrase` and `record written to ...
and read back`. A drill that fails writes its record too, with the reason, so the
alert fires a day later instead of nobody knowing. The kit this run writes belongs
to the throwaway forge; it is not your site's kit, so it goes to a temporary
directory. `--drill-wait-minutes N` (default 45) is how long it waits for the
Applications. The record says pass only when every Application reads Synced and
Healthy on two reads in a row, ten seconds apart, so one caught Healthy for a
moment between two syncs does not count.

## What is not certified here

- **Rebuilding with database recovery turned on was run once,** on 2026-12-23, as described
  under [rebuild a lost cluster](#rebuild-a-lost-cluster). Reading the copy straight from a
  bucket and restoring volumes were not part of it.
- The rebuild has been proven on lab clusters with virtual clusters standing in
  for a lost one: a destroyed cluster came back `Synced` and `Healthy` at the
  copy's commit with every sealed file opening to its original value. It has not
  yet been run as a physical rebuild.
- The wrong-passphrase refusal was proven on the lab. The corrupt-bundle,
  tampered-file and stale-copy refusals are proven by the installer's tests, with
  real bundles and kits, not yet on the lab.
- The rebuild drill's refusals and its record are proven by the installer's tests
  with real bundles and kits; its rebuild and its wait for the Applications have
  not yet been run on the lab. Scheduling it is yours: the drill-check job and its
  alert only say when one is due. The disconnected variant, a copy carried in on
  media with the uplink cut, is not part of the drill yet.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
