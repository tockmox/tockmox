---
okf_version: "0.2"
type: HowTo
title: "Prove a backup by restoring it"
description: "Back up a CloudNativePG database to an S3 store and then prove the backup by bootstrapping a new cluster from it and reading a row back."
tags: [backup, restore, cloudnativepg, barman, s3, garage, drills]
status: stable
generated:
  by: hand
  at: 2026-10-27
tockmox:
  classification: public
  audience: [operator]
---

# Prove a backup by restoring it

**A green backup job proves an upload happened. Only a restore proves a
backup.** Every success condition on this page is therefore an assertion about
recovered data or stored bytes, never about a command exiting zero, and the
procedure ends with you reading a row out of a database that did not exist
twenty minutes ago.

The mechanism: **CloudNativePG databases archive to any S3-compatible object
store** via the Barman Cloud plugin, on a schedule you own, and restore is a
one-CR bootstrap.

**What this page proves, and what it does not yet.** Each restore here brings
back one database and checks its data. Rebuilding a whole site from its backups
(node, sealing key, every database and every volume) is written down in
[§ 7](#7-the-whole-cluster-story-in-one-place) and has never been rehearsed as
one exercise; [what is not certified here](#what-is-not-certified-here) says
exactly which parts have run.

**Tockmox does not encrypt what it backs up.** The database archives are
compressed, not encrypted, and so is the built-in forge's off-site copy. They hold
password hashes, tokens and signing keys. Use a bucket only you can read, with
encryption on at the store, versioning on, and an `https://` address for anything
off the cluster.

## If you need to restore now

**Before you change anything:**

1. **Do not delete the damaged database, its volume or the backup bucket.** A
   database restore on this page builds a new copy beside the old one.
2. **Do not uninstall, and do not turn a capability off.** That can
   [delete data for good](../administration/capabilities.md#what-happens-to-your-data).
3. **If a volume or a claim is gone, look before you restore:** `kubectl get pv`.
   A volume that reads `Released` still holds its data. Delete nothing in that list.

Then find your case and follow only that part:

| What happened | Go to | What you lose |
|---|---|---|
| A volume or its claim was deleted | [A volume was deleted](#a-volume-was-deleted) | Nothing, if the volume reads `Released`. Otherwise everything since its last backup |
| The model gateway's database is lost or damaged, and the cluster runs | [The gateway's database](#the-gateways-database-is-lost-or-damaged) | Lost: what the archive had not received. Damaged: everything since just before the damage |
| Authentik's database, on CloudNativePG (a fresh installation from 0.9.0) | [Authentik's database](#authentiks-database-is-lost-or-damaged) | The same |
| Authentik's database, on the bundled PostgreSQL | Restore the nightly dump ([the table in § 6](#6-what-else-wants-backing-up)) | Everything since that night |
| You rolled the gateway back and the older version will not run | [Restore to before an upgrade](#restore-to-before-an-upgrade). Try the older version first | Everything written since that backup |
| The chats are lost, and you have an exported bundle | [Restore the chats from a bundle](#restore-the-chats-from-a-bundle) | Everything written since the bundle |
| The console will not start on an older version | [Restore the console's database](#restore-the-consoles-database) | Chats, accounts and settings since the copy |
| The built-in forge (your site repository) is lost, and the cluster runs | [Repair only the forge](../administration/site-forge-recovery.md#repair-only-the-forge) | See that page |
| The whole cluster is gone | [If the whole cluster is gone](#if-the-whole-cluster-is-gone) | See the table there |

**The four parts below have not been run on a cluster as they are written here,
except the first:** on 2026-12-23 it brought a deleted chat volume back, in the case
where no new claim existed.
The settings of the others are rendered against the charts. What has been restored for real is
listed in [what is not certified here](#what-is-not-certified-here).

Set these once. Every command in these parts names its cluster, so a restore cannot
land on the wrong one. **YOU SUPPLY:** your cluster's context name.

**WORKSTATION**

```bash
export KUBE_CONTEXT=YOUR_CONTEXT
kubectl --context "$KUBE_CONTEXT" get nodes
```

**Success condition:** it lists the nodes of the cluster you mean.

### A volume was deleted

**Use this when** a claim (PVC) was deleted, or an application came back empty.
**Have in hand:** `kubectl` access. **Not for a database's volume** (a claim named
`tockmox-litellm-db-1` or `tockmox-authentik-db-1`): leave its `Released` volume
alone, use the database's own part below, and keep the volume until you have read
your data back.

Volumes made on the `longhorn` class are kept when their claim is deleted. Two kinds
are not: a volume on `local-path`, and a volume made before 0.7.1, whose own policy
still says `Delete`.

**1. Look for the kept volume.** This changes nothing.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
kubectl --context "$KUBE_CONTEXT" get pv --sort-by=.metadata.creationTimestamp \
  -o custom-columns='NAME:.metadata.name,STATUS:.status.phase,POLICY:.spec.persistentVolumeReclaimPolicy,CLASS:.spec.storageClassName,SIZE:.spec.capacity.storage,NAMESPACE:.spec.claimRef.namespace,CLAIM:.spec.claimRef.name,CREATED:.metadata.creationTimestamp'
```

| What you see | What to do |
|---|---|
| A `Released` row with your claim's name and `longhorn` | Go on with step 2. Your data is there |
| Two or more `Released` rows for that claim | Each is a separate volume. Usually the oldest holds your data and a later one is an empty replacement. Take the one whose `CREATED` date you recognise, and keep the others |
| No row, but `kubectl --context "$KUBE_CONTEXT" -n tockmox-platform get volumes.longhorn.io` still lists the volume | The data exists without its PersistentVolume. In Longhorn's console, open the volume and use **Create PV/PVC** with the old names. Not tested here |
| Neither | [Restore the volume from a backup](#restore-a-volume-from-a-longhorn-backup) |

**2. Name it, and keep a copy of its record.** **YOU SUPPLY:** the values from the
row you chose.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
export PV_NAME=YOUR_PV_NAME
export CLAIM_NS=YOUR_CLAIM_NAMESPACE
export CLAIM_NAME=YOUR_CLAIM_NAME
kubectl --context "$KUBE_CONTEXT" get pv "$PV_NAME" -o yaml > "$HOME/$PV_NAME.yaml"
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform get volumes.longhorn.io "$PV_NAME"
kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" get pvc "$CLAIM_NAME" --ignore-not-found
```

**Success condition:** Longhorn lists the volume and it is not `faulted`. The last
line shows whether something has already made a new, empty claim of that name.

**3. Reserve the volume for its old claim.** This clears the old claim's identity and
keeps its name, so only a claim of that name can take the volume.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
: "${PV_NAME:?export PV_NAME first, see step 2}"
kubectl --context "$KUBE_CONTEXT" patch pv "$PV_NAME" --type=merge \
  -p '{"spec":{"persistentVolumeReclaimPolicy":"Retain","claimRef":{"uid":null,"resourceVersion":null}}}'
kubectl --context "$KUBE_CONTEXT" get pv "$PV_NAME"
```

**Success condition:** it reads `Available`, or `Bound` if the claim was waiting for
it, with your claim's name still in the `CLAIM` column. `Bound` means go to step 5.

**4. Let the claim take it.**

- **If step 2 showed a new claim,** remove that one, so that it is made again and
  takes your volume. **Whatever was written since the loss is on the new claim's
  volume.** The block below refuses unless that volume is kept too.
  **YOU SUPPLY:** the pod that uses the claim.

  **WORKSTATION**

  ```bash
  : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
  : "${PV_NAME:?export PV_NAME first, see step 2}"
  : "${CLAIM_NS:?export CLAIM_NS first, see step 2}"
  : "${CLAIM_NAME:?export CLAIM_NAME first, see step 2}"
  export POD_NAME=YOUR_POD_NAME
  NEW_PV="$(kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" get pvc "$CLAIM_NAME" -o jsonpath='{.spec.volumeName}')"
  POLICY="$(kubectl --context "$KUBE_CONTEXT" get pv "$NEW_PV" -o jsonpath='{.spec.persistentVolumeReclaimPolicy}')"
  if [ -n "$NEW_PV" ] && [ "$NEW_PV" != "$PV_NAME" ] && [ "$POLICY" = Retain ]; then
    kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" delete pvc "$CLAIM_NAME" --wait=false
    kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" delete pod "$POD_NAME"
  else
    echo "STOP: nothing was deleted. The claim's volume is '$NEW_PV' with policy '$POLICY'"
  fi
  ```

- **If there was no claim,** ArgoCD makes again every claim that a Tockmox layer or
  your `apps/` directory describes, and a StatefulSet makes its own. Wait two
  minutes. If none appears, apply this one. **YOU SUPPLY:** the names, and the size
  and access mode from the file you saved in step 2.

  ```yaml
  apiVersion: v1
  kind: PersistentVolumeClaim
  metadata: { name: YOUR_CLAIM_NAME, namespace: YOUR_CLAIM_NAMESPACE }
  spec:
    accessModes: [ReadWriteOnce]
    storageClassName: longhorn
    volumeName: YOUR_PV_NAME
    resources: { requests: { storage: YOUR_SIZE } }
  ```

**5. Check it, then read your data.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
: "${CLAIM_NS:?export CLAIM_NS first, see step 2}"
: "${CLAIM_NAME:?export CLAIM_NAME first, see step 2}"
kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" get pvc "$CLAIM_NAME" \
  -o jsonpath='{.status.phase}{"  "}{.spec.volumeName}{"\n"}'
kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" get pods
```

**Success condition:** the first line reads `Bound` and names **your** volume, the
pod runs, and the application shows data you recognise. If the pod stays `Pending`,
delete it once more so that it is made again.

**What you lose:** what the application wrote to the replacement volume after the
loss. That volume is kept as `Released`. Delete it only when you are sure:
[uninstall § 3b](uninstall.md#3b-delete-released-volumes-the-longhorn-storageclass-retains-them)
shows how.

### Restore a volume from a Longhorn backup

**Use this when** no volume is left to reattach, or the cluster is new.
**Have in hand:** a Longhorn backup. **Nothing makes one on a schedule**: it exists
only if someone took a `VolumeSnapshot` through the `longhorn-backup` class. It also
survives the loss of the cluster only if Longhorn's backup target is
[outside it](#longhorn-backups-into-the-shipped-garage-are-circular).

**1. Find the backup.** The last column names the claim it was taken from.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform get backups.longhorn.io \
  -o custom-columns='BACKUP:.metadata.name,VOLUME:.status.volumeName,STATE:.status.state,MADE:.status.backupCreatedAt,BYTES:.status.volumeSize,CLAIM:.status.labels.KubernetesStatus'
```

**Success condition:** a row reads `Completed` for your claim. No row means this
volume has no backup that this cluster can see, and its data cannot be restored.

**2. Restore it under a temporary name.** Save this as `volume-restore.yaml`.
**YOU SUPPLY:** the claim's namespace, the volume and backup names from step 1, and
the size, which must match the backup's: use the number in the `BYTES` column.

```yaml
apiVersion: snapshot.storage.k8s.io/v1
kind: VolumeSnapshotContent
metadata: { name: recovered-volume }
spec:
  deletionPolicy: Retain
  driver: driver.longhorn.io
  volumeSnapshotClassName: longhorn-backup
  source: { snapshotHandle: "bak://YOUR_VOLUME/YOUR_BACKUP" }
  volumeSnapshotRef: { name: recovered-volume, namespace: YOUR_CLAIM_NAMESPACE }
---
apiVersion: snapshot.storage.k8s.io/v1
kind: VolumeSnapshot
metadata: { name: recovered-volume, namespace: YOUR_CLAIM_NAMESPACE }
spec:
  volumeSnapshotClassName: longhorn-backup
  source: { volumeSnapshotContentName: recovered-volume }
---
apiVersion: v1
kind: PersistentVolumeClaim
metadata: { name: recovered-volume, namespace: YOUR_CLAIM_NAMESPACE }
spec:
  accessModes: [ReadWriteOnce]
  storageClassName: longhorn
  dataSource: { apiGroup: snapshot.storage.k8s.io, kind: VolumeSnapshot, name: recovered-volume }
  resources: { requests: { storage: YOUR_SIZE } }
```

Apply it with `kubectl --context "$KUBE_CONTEXT" apply -f volume-restore.yaml`. Do not
commit it.

**3. Hand the restored volume to the real claim.** **YOU SUPPLY:** the claim's
namespace and its real name. This waits for the restore, releases the temporary claim
and reserves its volume for the real one.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
export CLAIM_NS=YOUR_CLAIM_NAMESPACE
export CLAIM_NAME=YOUR_CLAIM_NAME
kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" wait pvc/recovered-volume --for=jsonpath='{.status.phase}'=Bound --timeout=60m
export PV_NAME="$(kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" get pvc recovered-volume -o jsonpath='{.spec.volumeName}')"
POLICY="$(kubectl --context "$KUBE_CONTEXT" get pv "$PV_NAME" -o jsonpath='{.spec.persistentVolumeReclaimPolicy}')"
if [ -n "$PV_NAME" ] && [ "$POLICY" = Retain ]; then
  kubectl --context "$KUBE_CONTEXT" -n "$CLAIM_NS" delete pvc recovered-volume
  kubectl --context "$KUBE_CONTEXT" patch pv "$PV_NAME" --type=merge \
    -p "{\"spec\":{\"claimRef\":{\"name\":\"$CLAIM_NAME\",\"namespace\":\"$CLAIM_NS\",\"uid\":null,\"resourceVersion\":null}}}"
  kubectl --context "$KUBE_CONTEXT" get pv "$PV_NAME"
else
  echo "STOP: nothing was changed. The volume is '$PV_NAME' with policy '$POLICY'"
fi
```

**Success condition:** the volume reads `Available` with the real claim's name. Then do
[steps 4 and 5 above](#a-volume-was-deleted). `PV_NAME`, `CLAIM_NS` and `CLAIM_NAME`
are already set.

**What you lose:** everything written since that backup. When you are sure of the result,
delete the `recovered-volume` VolumeSnapshot and VolumeSnapshotContent. The backup itself
stays.

### The gateway's database is lost or damaged

**Use this when** the cluster runs and `tockmox-litellm-db` is gone, empty or damaged.
If its pod is only `Pending`, or its node is down, fix that first: nothing is lost yet.
**Have in hand:** `kubectl` access, your site repository, and a way to get a change
approved. If nobody can approve one, use
[merge a change when nobody can approve it](../administration/site-forge-recovery.md#emergency-only-merge-a-change-when-nobody-can-approve-it).

**A deleted database comes back empty.** ArgoCD makes the `Cluster` again, and it
reports healthy with nothing in it. Do not take that for a recovery.

**1. Check that there is something to restore from.** The first command lists finished
backups. The second shows whether the shipped store holds anything. Use your own
store's listing if you send backups elsewhere.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get backups.postgresql.cnpg.io
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform exec tockmox-garage-0 -- \
  /garage bucket info tockmox-backups
```

A row reading `completed` is a backup to restore from. **An empty first list does not
prove there is none:** those records can be deleted with the database while the archive
stays in the bucket. The [drill register](#the-scheduled-drill-repeats-this-weekly)
says when a backup was last proved. An empty bucket means there is nothing to restore.

**2. Restore a copy beside it,** with the manifest and checks in
[§ 5](#5-restore-the-part-everyone-skips-until-it-matters--required). **If the data was
damaged, not lost, add a time from before the damage to the manifest first**
([how](#if-the-data-was-damaged-not-lost)). Without it the restore replays the damage.

**Success condition:** you read your own data from `tockmox-litellm-db-restore`.

**3. Put the copy into service,** with
[put a restored copy into service](#put-a-restored-copy-into-service).

**Success condition:** the gateway answers with a key made before the loss.

**What you lose:** what was written after the last log segment reached the archive.
That is usually minutes, and more if archiving had stalled
(`TockmoxWalArchiveBacklog`). For damaged data: everything after the time you chose.

### Authentik's database is lost or damaged

**Use this when** `tockmox-authentik-db` is gone, empty or damaged and the cluster
runs. For the bundled PostgreSQL, use the nightly dump
([§ 6](#6-what-else-wants-backing-up)).

**Nobody can sign in while this database is down,** to the consoles or to the built-in
forge. So **have in hand:** `kubectl` access, and
[the way to merge a change without sign-in](../administration/site-forge-recovery.md#emergency-only-merge-a-change-when-nobody-can-approve-it).
The consoles' [break-glass logins](../administration/identity.md#break-glass-deliberately)
still work.

**A deleted database comes back empty,** and an empty Authentik reports healthy. **Do
not finish the setup screen it shows.**

**1. Check that there is something to restore from,** and read the PostgreSQL image.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get backups.postgresql.cnpg.io
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get cluster.postgresql.cnpg.io tockmox-authentik-db \
  -o jsonpath='{.spec.imageName}{"\n"}'
```

A row reading `completed` is a backup to restore from. An empty list does not prove
there is none, for the reason given in the gateway's step 1.

**2. Restore a copy beside it.** Save this as `authentik-restore.yaml`. **YOU SUPPLY:**
the image from step 1, and `size` and `storageClass` if you changed them. **If the data was
damaged, not lost, add a time from before the damage first**: `recoveryTarget:` with
`targetTime: "2026-01-31T14:25:00Z"` under `recovery`, beside `source`
([how to choose it](#if-the-data-was-damaged-not-lost)). Without it the restore replays the
damage.

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata: { name: tockmox-authentik-db-restore, namespace: tockmox-authentik }
spec:
  instances: 1
  imageName: YOUR_POSTGRESQL_IMAGE
  storage: { size: 8Gi, storageClass: longhorn }
  bootstrap:
    recovery:
      source: tockmox-authentik-db-restore-origin
      database: authentik
      owner: authentik
      secret: { name: tockmox-authentik-db }
  externalClusters:
    - name: tockmox-authentik-db-restore-origin
      plugin:
        name: barman-cloud.cloudnative-pg.io
        parameters:
          barmanObjectName: tockmox-authentik-db-store
          serverName: tockmox-authentik-db   # the ORIGINAL cluster's name
```

Apply it with `kubectl --context "$KUBE_CONTEXT" apply -f authentik-restore.yaml`. Do
not commit it: in step 4 the identity layer takes this cluster over.

**3. Read the users back.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see If you need to restore now}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik wait cluster.postgresql.cnpg.io/tockmox-authentik-db-restore \
  --for=condition=Ready --timeout=30m
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik exec tockmox-authentik-db-restore-1 -c postgres -- \
  psql -U postgres -d authentik -tAc "SELECT count(*) FROM authentik_core_user;"
```

**Success condition:** it prints the number of users you had. The identity database's
[drill register](#the-scheduled-drill-repeats-this-weekly) records that number as
`users=<n>`. If it prints `0` or a number you cannot explain, stop: nothing live has been
changed yet.

**4. Put the copy into service.** Commit this to your site repository. All four keys go
together; the chart refuses to render if the host does not match the name.

```yaml
# SITE REPO: site/values/identity.yaml ... merge into the blocks you have
identity:
  database:
    name: tockmox-authentik-db-restore
    recovery:
      enabled: true
      serverName: tockmox-authentik-db
authentik:
  authentik:
    postgresql:
      host: tockmox-authentik-db-restore-rw
```

**Keep these values** for as long as that cluster lives.

**The old database keeps running,** because Argo CD does not delete a database. Once you
are sure of the restored one, delete the old one by hand:
`kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik delete clusters.postgresql.cnpg.io tockmox-authentik-db`.
On the `longhorn` class its volume is still kept after that, as `Released`.

**Success condition:** a person who had an account before the loss signs in.
`kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get cluster.postgresql.cnpg.io`
lists the restored cluster as `Cluster in healthy state`. Then
[take a backup](#4-prove-a-backup-now-not-at-0300--required): the restored cluster has
none of its own yet.

**What you lose:** what was written after the last log segment reached the archive:
new accounts, password changes and group changes. For damaged data: everything after the
time you chose.

**If you lose it a second time,** the backups are now under the name
`tockmox-authentik-db-restore`. Use that as `serverName`, and a third name for the new
cluster.

### If the whole cluster is gone

**This order was run once, on 2026-12-23, for the built-in forge only,** and without
restoring volumes. With a forge of your own nobody has run it, so expect to have to stop
and think. What comes back depends on what was
outside the cluster before it was lost:

| What | Comes back if | On a default installation |
|---|---|---|
| Your settings, on the built-in forge | You hold the [off-site copy](../administration/site-forge-recovery.md#what-is-kept-off-the-cluster) and the recovery kit, or a clone of the site and the sealing-key backup | Only if you gave the installer an off-site destination, or kept a clone |
| Your settings, on your own forge | Its server was not in the lost cluster, and you hold the sealing-key backup | Yes, with that backup |
| The gateway's and Authentik's databases | They archived to a store **outside** the cluster | **No.** The default store is inside the cluster and is lost with it |
| The same two, from last night | You turned on the [copy off the cluster](#copy-the-databases-off-the-cluster), and you hold its private key | **No.** It is off until you name a store |
| Volumes: chats, accounts and files in chat | A Longhorn backup exists on a target **outside** the cluster | **No.** Nothing takes a volume backup for you, and the default target is inside the cluster |
| Chats, accounts and files in chat, without a volume backup | You named a store for the [copy off the cluster](#copy-the-chats-off-the-cluster), and you hold its private key | **No.** The nightly backup is in the store inside the cluster until you name another |
| Metrics, logs, alert silences | Never | No |

**If you hold exported bundles,** follow
[restore a whole site from an export](#restore-a-whole-site-from-an-export).

If a database's only archive was in the lost cluster, **leave recovery off for it**. It
starts empty, and turning recovery on would leave it waiting for a store that is empty.

**The order that works.** One rule decides it: **database recovery must be in the site
repository before `bootstrap/root.yaml` is applied.** A database that has already
started empty ignores a recovery setting added later.

| Your site repository was on | Follow |
|---|---|
| **The built-in forge** (the default) | [Rebuild a lost cluster](../administration/site-forge-recovery.md#rebuild-a-lost-cluster). The rebuild command applies `bootstrap/root.yaml` itself, so that page has you add the recovery settings to the copy first |
| **A forge of your own** | [Restore a site at a second location](second-site-dr.md), also when the new cluster is in the same place |

1. Find the sealing-key backup or recovery kit, and what opens it. Without the key, no
   sealed secret can be read.
2. Build the new cluster, and install ArgoCD and nothing else. The key must be restored
   **before the sealed-secrets controller first starts**.
3. Turn on database recovery in the site repository, or in the copy.
4. Bring the site back, which applies `bootstrap/root.yaml`.
5. Read your own data back from each database, then
   [restore the volumes](#restore-a-volume-from-a-longhorn-backup).

**Success condition:** you read data you recognise from each restored part. A healthy
status alone is not proof.

### Problems during a restore

| What you see | Why | What to do |
|---|---|---|
| The restore reports a missing base backup | `serverName` is not the original cluster's name | Use the original name ([§ 5](#5-restore-the-part-everyone-skips-until-it-matters--required)) |
| The restored database never becomes ready, and its log names an incompatible version | The new cluster runs another PostgreSQL major version than the backup | Set `imageName` to the image the lost database ran ([§ 5](#5-restore-the-part-everyone-skips-until-it-matters--required)) |
| `Expected empty archive`, and the cluster stays in `Setting up primary` | The new cluster would archive where another cluster's backups already are | Give it a new name, or a new `backup.serverName` |
| `Instance Status Extraction Error: HTTP communication issue` | A network policy in your own namespace blocks the operator | Fix the `allow-cnpg-operator` selector ([§ 5](#5-restore-the-part-everyone-skips-until-it-matters--required)) |
| ArgoCD shows `ComparisonError` with `They must match` | The endpoint or host names a database the chart does not render | Change the database's `name` in the same commit ([put a restored copy into service](#put-a-restored-copy-into-service)) |
| The restored database shows the same damage | The restore replayed the whole archive | Delete the restored copy and restore again with [a time from before the damage](#if-the-data-was-damaged-not-lost) |
| The restored database is healthy and empty | It started without recovering | Read the data before trusting it, and check the recovery settings |

The rest of this page sets backups up and rehearses a restore. Do that before the
day you need it.

## Before you begin

| What you need | Why | How to check |
|---|---|---|
| **The cluster's context name**, exported | Every command names its cluster, so none lands on the wrong one | `export KUBE_CONTEXT=YOUR_CONTEXT`, then `kubectl --context "$KUBE_CONTEXT" get nodes` lists your nodes |
| A running CNPG **operator** and the **Barman Cloud plugin**, in the same namespace | The plugin injects a sidecar into each database pod. In a different namespace it injects nothing and says nothing | `kubectl get crd clusters.postgresql.cnpg.io objectstores.barmancloud.cnpg.io` returns both |
| A **database to back up**, already running | Everything below is per database | `kubectl get cluster.postgresql.cnpg.io -A` lists it as `Cluster in healthy state` |
| An **S3 endpoint**, or the shipped object store | Somewhere for the base backup and the WAL to land | Shipped store: `kubectl -n tockmox-platform get svc tockmox-garage`. Your own: `curl -fsS -o /dev/null ENDPOINT_URL && echo reachable` from inside the cluster |
| **Write access to your site repository** | Every CR below is GitOps-managed. Applied by hand it survives until ArgoCD's next reconcile and no longer | `export SITE_REPO=YOUR_SITE_REPO_PATH`, then `git -C "$SITE_REPO" push --dry-run` succeeds |
| **A row you can name in advance** | This is the actual test. "The restore finished" is not a success condition; "the row I wrote at 03:18 is present" is | You can write down a table, a column, and a value that must survive |
| **Spare capacity for a second copy** of the database | The rehearsal restore is a NEW cluster beside the original, not an in-place operation | `kubectl get pvc -A` against your node's free space, at the size in the `Cluster`'s `storage` |

**Estimate, not a measurement: 30 to 60 minutes** for the first time through,
most of it waiting for a base backup and a bootstrap.

## Where each command runs

Two surfaces, and confusing them is the most common way this comes undone:

| Marked | Runs where |
|---|---|
| **SITE REPO** | A file you commit and push (on the built-in forge, a branch and a pull request: [changing your site](../administration/site-forge.md#changing-your-site)). ArgoCD applies it. Every YAML block on this page is one of these, apart from the exceptions below |
| **WORKSTATION** | `kubectl` against the cluster, for the assertions. These read; they do not configure, except in [If you need to restore now](#if-you-need-to-restore-now), where each one that writes says so |

**Do not `kubectl apply` the YAML on this page directly.** ArgoCD's `selfHeal`
reverts it on the next reconcile, and you get a backup configuration that works
until it silently does not. Commit it.
The exceptions are the manifests that restore a copy beside the live one, in
[§ 5](#5-restore-the-part-everyone-skips-until-it-matters--required),
[restore to before an upgrade](#restore-to-before-an-upgrade) and
[If you need to restore now](#if-you-need-to-restore-now). Each says so.

## What ships, and what you still decide

A fresh installation has these:

| Piece | State on a fresh install | Your decision |
|---|---|---|
| CNPG operator | ships in the platform layer | none |
| Barman Cloud plugin | `apps.barmanPlugin`, **on** by default | turn it off only if you run CNPG yourself |
| An object store to write to | `apps.garage`, **on** by default | keep it, or bring your own S3 |
| The `ObjectStore` CR for the model gateway | rendered when `modelGateway.database.backup.objectStore.create` is true | which store it points at |
| **Backups themselves** | `modelGateway.database.backup.enabled` is unset, which **follows `capabilities.dataProtection` (on)** from 0.7.1; it was `false` before | leave it, or set `false` to opt out (an alert then fires until you turn it back on or silence it) |
| How long the gateway's backups stay | 14 days from 0.9.2, in `modelGateway.database.backup.objectStore.retentionPolicy`. **On 0.9.1 and earlier they stay for ever, and [the store fills](#keep-the-store-from-filling)** | leave it. A longer time takes more of the store |
| The weekly restore drill | `modelGateway.database.backup.restoreDrill.enabled` is `true`, and takes effect once backups are on | leave it on |
| **The identity database** (Authentik's), from 0.9.0 | a CNPG cluster, `tockmox-authentik-db` in `tockmox-authentik`, on a fresh install; `identity.database.backup.enabled` is unset and follows `dataProtection`, archiving WAL to `s3://tockmox-backups/cnpg/authentik` with a nightly base backup and 30 days' retention, plus its own weekly drill. An install that keeps the bundled PostgreSQL keeps the nightly `pg_dump` bridge instead ([§ 6](#6-what-else-wants-backing-up)) | leave it; `identity.database.backup.enabled: false` opts out, and `TockmoxIdentityDatabaseUnbacked` then fires until you turn it back on or silence it |

**The model gateway's database backs up by default**, to the Garage in the
platform layer. The default assumes the platform layer's Garage and Barman plugin
are on and its bootstrap has copied the credentials into `tockmox-ai`. If you
declined `dataProtection` or set `modelGateway.database.backup.enabled` to
`false`, the chart renders the alert `TockmoxModelGatewayDatabaseUnbacked` for as
long as the database has no backup. A green backup proves nothing until you have
restored one (the drill below).

The shipped object store is one Garage node inside the cluster it protects.
What that covers, what it does not, and why raising `replicationFactor` cannot
help, is
[storage § the shipped object store](../administration/storage.md#the-shipped-object-store-and-what-one-copy-covers).

## The proof chain

Each link asserts on an artifact rather than on the step before it, which is
why there are four of them and not one:

![The proof chain of a backup, in four links: the job ran; there are bytes in the bucket; a new cluster started from the store; your own row was read back after the source was deleted.](../diagrams/rendered/backup-proof-chain.svg)

Text equivalent: a backup job running is not evidence; bytes in the bucket are
weak evidence; a cluster that bootstraps from those bytes is strong evidence;
and reading your known row out of that cluster **after deleting the source** is
the only link that cannot pass for the wrong reason.

### Keep the store from filling

**Do this if** you run 0.9.1 or earlier. Those versions never delete the backups of the model
gateway's database, so the shipped store (10 GiB) fills with time. When it is full, no new
backup is made, and the databases can run out of disk and stop. From 0.9.2 the backups stay
14 days, and you do not need this. **The upgrade to 0.9.2 deletes older backups for good.** To
keep them longer, [set the time first](../deployment/upgrade.md#from-091-to-092).

**1. See how full the store is.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform exec tockmox-garage-0 -- /garage status
```

**Success condition:** one line for the store. `DataAvail` is what is still free.

**2. Keep 14 days.** **This deletes every older backup of the gateway's database, and you cannot
get those back.** Your own data does not change.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai patch objectstores.barmancloud.cnpg.io \
  tockmox-litellm-db-store --type merge -p '{"spec":{"retentionPolicy":"14d"}}'
```

**3. Check it, after ten minutes.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai logs tockmox-litellm-db-1 \
  -c plugin-barman-cloud --since=10m | grep 'retention policy'
```

**Success condition:** the last line says `Applying backup retention policy`. If it says
`Skipping`, wait five minutes and look again.

Argo CD leaves this setting alone. It is not in your site repository, so set it again if you
build the cluster again on one of those versions.

**Tested on a single-node cluster** on 2026-12-29, with its clock moved forward 40 days: the older
backups were gone in less than two minutes, and Argo CD left the setting alone. After 20 days
without a new backup, the newest good one was still there, and a restore from it worked.

**The store is already full, and chat or sign-in has stopped?** Room in the store alone does not
bring them back. On the same cluster both databases stayed stopped, because their own disks were
full. We have not tested a way out yet. Do not delete anything, and
[ask for help](https://github.com/tockmox/tockmox/issues).

## 1. Choose a target: any S3 endpoint ... Required

**Decide before you write any CR**, because the next three sections differ by
which branch you took:

| Target | Choose it when | What you do here |
|---|---|---|
| **The shipped store** (recommended to start) | You have nowhere else yet. Bucket, key and credentials already exist | Nothing. Skip to [step 2](#2-turn-on-the-barman-cloud-plugin--conditional) |
| **Your own S3** | You have a NAS, a MinIO, another cluster's Garage, or a cloud bucket | Create a bucket and a scoped key, and seal the credentials. Below |

**A backup that lives on the same storage as the thing it protects is a copy,
not a backup.** The shipped store is shown because it demonstrates the full
mechanism with zero external dependencies. Point at storage that survives the
cluster for anything you care about. The reference site backs its in-cluster
object store onto a separate NAS for exactly this reason.

**For the model gateway's own database, the branch is one key each way, and you
may not set both.** Either leave
`modelGateway.database.backup.objectStore.create` true and let the chart render
an `ObjectStore` against the shipped Garage, or set
`modelGateway.database.backup.objectStoreName` to a CR you wrote yourself and
turn `create` off. A guard in `charts/tockmox-ai/templates/litellm-db.yaml`
refuses the combination where both are supplied, because only one would be used
and nothing would say which. A second guard refuses `backup.enabled: true` with
neither, on the grounds that a backup with no destination is not a backup. Both
fail the render, before anything reaches your cluster.

### If you brought your own S3

**Open the way to it first.** The policy layer blocks the gateway's database pods from any
store but the shipped one. In `site/values/policy.yaml` add your endpoint's address and
port under `aiEgress.cnpg.extraEgress`, or every backup to it fails, and so does a later
recovery from it:

```yaml
# SITE REPO: site/values/policy.yaml
aiEgress:
  cnpg:
    extraEgress:
      - to: [{ ipBlock: { cidr: YOUR_S3_ADDRESS/32 } }]
        ports: [{ protocol: TCP, port: 443 }]
```

**The chart can write the `ObjectStore` for you:** set `endpoint`, `region`, `bucket`,
`credentialsSecretName` and `destinationPath` under `backup.objectStore`
([profiles](../deployment/profiles.md#name-the-target-in-each-layers-own-values--required)
shows both databases). It then arrives with the database, which is what a rebuild needs.

**YOU SUPPLY:** the bucket name, the key name, `DB_NAME`, and `DB_NAMESPACE`.
The commands below use a Garage you run yourself; the pod name and namespace are
**yours**, not the shipped store's. On a stock install, backing up the database
that ships, `DB_NAME` is `tockmox-litellm-db` and `DB_NAMESPACE` is
`tockmox-ai`:

**WORKSTATION** ... against YOUR OWN Garage, not the shipped one. The first two
lines are where you substitute, once, and the three commands below them read
what you set rather than asking you to spell your pod name three times.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
export GARAGE_NS=YOUR_GARAGE_NS
export GARAGE_POD=YOUR_GARAGE_POD
kubectl --context "$KUBE_CONTEXT" -n "$GARAGE_NS" exec "$GARAGE_POD" -- /garage bucket create cnpg-backups
kubectl --context "$KUBE_CONTEXT" -n "$GARAGE_NS" exec "$GARAGE_POD" -- /garage key create cnpg-backup-key
kubectl --context "$KUBE_CONTEXT" -n "$GARAGE_NS" exec "$GARAGE_POD" -- \
  /garage bucket allow --read --write cnpg-backups --key cnpg-backup-key
```

Seal the key into the **database's** namespace. A CNPG `ObjectStore` reads its
Secret from its own namespace, so a credential elsewhere is invisible to it:

**WORKSTATION**, and it is the one command here that **writes a file rather than
reading one**. The file lands in your **SITE REPO**, and you then commit it ...
nothing on this page applies it by hand.

**YOU SUPPLY:** the database name and namespace, and the two key values printed
by the command above. The keys arrive through `read -rs` so neither the access
key nor the secret lands in your shell history. **Each prompt prints the byte
count it read; a `0` means the paste did not reach the variable**, and the
sealed file below would then carry an empty credential that seals, commits and
syncs without complaint and fails at the first archive. The prompt is `printf`
then `read -rs` rather than `read -p` because zsh, the shell macOS ships, has
no `-p` prompt flag on `read` ... it prints `read: -p: no coprocess` and
continues with the variable unset.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
export DB_NAME=YOUR_DB_NAME
export DB_NAMESPACE=YOUR_DB_NAMESPACE
printf 'ACCESS_KEY_ID from the command above: '; read -rs GARAGE_KEY_ID; echo
printf 'bytes read: %s\n' "$(printf '%s' "$GARAGE_KEY_ID" | wc -c | tr -d ' ')"
printf 'ACCESS_SECRET_KEY from the command above: '; read -rs GARAGE_SECRET; echo
printf 'bytes read: %s\n' "$(printf '%s' "$GARAGE_SECRET" | wc -c | tr -d ' ')"
[ -n "$GARAGE_KEY_ID" ] && [ -n "$GARAGE_SECRET" ] || echo "STOP: a key was empty, nothing will be sealed"
[ -n "$GARAGE_KEY_ID" ] && [ -n "$GARAGE_SECRET" ] \
&& printf '%s\n' "ACCESS_KEY_ID=$GARAGE_KEY_ID" "ACCESS_SECRET_KEY=$GARAGE_SECRET" \
| kubectl --context "$KUBE_CONTEXT" -n "$DB_NAMESPACE" create secret generic "$DB_NAME-garage-backup" \
  --from-env-file=/dev/stdin \
  --dry-run=client -o yaml \
| kubeseal --context "$KUBE_CONTEXT" --format yaml \
    --controller-name sealed-secrets \
    --controller-namespace kube-system \
  > "$SITE_REPO/secrets/$DB_NAME-garage-backup.sealed.yaml"
unset GARAGE_KEY_ID GARAGE_SECRET
```

**The redirect names `$SITE_REPO` explicitly** rather than a bare `secrets/`,
because this block writes a file and a relative path writes it wherever you
happen to be standing ... which is how a sealed credential ends up in the
Tockmox checkout instead of the site repository.

The `--controller-*` flags name the sealed-secrets Service the documented
install creates; kubeseal's own default (`sealed-secrets-controller`) does not
match it, and without them the `>` redirect leaves a **zero-byte file that
looks minted**. See [secrets § sealing one](../administration/secrets.md#sealing-one).
Worth naming twice on a recovery page: a seal that produced nothing is
discovered at the moment you need the restore.

**Success condition:**

**WORKSTATION** ... after committing and letting ArgoCD sync

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n DB_NAMESPACE get secret DB_NAME-garage-backup \
  -o jsonpath='{.data.ACCESS_KEY_ID}' | base64 -d | wc -c
```

Prints a non-zero byte count in the **database's** namespace. A sealed secret
that never decrypted is absent here, not empty, and the workload that wants it
sits in `CreateContainerConfigError` rather than failing loudly.

## 2. Turn on the Barman Cloud plugin ... Conditional

**If** `kubectl get crd objectstores.barmancloud.cnpg.io` returns the CRD, the
plugin is already running and you can skip this section. It is on by default
(`apps.barmanPlugin` in the platform layer).

This section is for people who turned it off, or who run CNPG outside Tockmox.
The plugin is the CloudNativePG project's own chart, adopted rather than
authored. Install it as an Argo Application in your site repository's `apps/`,
into the **same namespace as the CNPG operator** (the platform namespace on a
stock install):

```yaml
# SITE REPO: apps/cnpg-barman-plugin.yaml
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata: { name: cnpg-barman-plugin, namespace: argocd }
spec:
  project: default
  source:
    chart: plugin-barman-cloud
    repoURL: https://cloudnative-pg.github.io/charts
    targetRevision: 0.7.0
  destination:
    server: https://kubernetes.default.svc
    namespace: tockmox-platform
  syncPolicy:
    automated: { prune: true, selfHeal: true }
    syncOptions: [ServerSideApply=true]
```

It brings the `ObjectStore` CRD and a sidecar-injecting controller; its mTLS
certificates come from the cert-manager the platform already runs.

> **If that `repoURL` fails to resolve, it is not your cluster.**
> `cloudnative-pg.github.io/charts` answers a 301 to `cloudnative-pg.io`, and
> that apex domain has had outages ... it stopped resolving entirely on
> 2026-09-02. The same charts are published to the project's own registry at
> `ghcr.io/cloudnative-pg/charts`, which is where Tockmox's own dependency on
> them now points. The ArgoCD spelling for an OCI Helm source differs by
> ArgoCD version, so check yours rather than copying a form from here.

**Success condition:**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" get crd objectstores.barmancloud.cnpg.io
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform get deploy -l app.kubernetes.io/name=plugin-barman-cloud \
  -o jsonpath='{.items[*].status.readyReplicas}'
```

The CRD exists and the controller reports at least one ready replica. **A
plugin in the wrong namespace passes neither of these and produces no error
anywhere else** ... the database comes up healthy and archives nothing.

## 3. Point the database at the store ... Required

Two objects: an `ObjectStore` naming the destination, and changes on the
`Cluster` that enable the plugin as WAL archiver.

**Which database are you backing up?** The rest of this page is written against
**`tockmox-litellm-db` in `tockmox-ai`**, the model gateway's database, because
that is the one a stock install actually has. Everything still applies to a
database you added yourself; only the names change.

| Your database | What you do in this section |
|---|---|
| **`tockmox-litellm-db`** (ships with the AI layer) | Set one values key. The chart renders both objects for you ... jump to [3a](#3a-the-shipped-database-one-values-key) |
| **`tockmox-authentik-db`** (ships with the identity layer from 0.9.0) | Nothing on a fresh install: backups are on by default and the chart renders both objects. The keys are the same as 3a's under `identity.database.backup` in `charts/tockmox-identity/values.yaml`; read every name below with `tockmox-authentik` for the namespace and `tockmox-authentik-db` for the cluster |
| **A database you added** (a site app) | Write both objects yourself ... [3b](#3b-a-database-you-added-write-both-objects) |
| **You declined the AI capability** and added no database | There is nothing to back up yet and nothing here to run. Come back when you add one; §6 still applies, and so does the sealed-secrets controller key, which is the row you cannot regenerate |

### 3a. The shipped database: one values key

`modelGateway.database.backup.enabled` is unset on a fresh install, which means
it follows the `dataProtection` capability and is on. Through 0.7.0 it was
`false`, which is why a cluster from that era archives nothing until you set it
in your site's `site/values/ai.yaml`; setting it explicitly stays valid, and
pins it on whatever the capability says:

```yaml
# SITE REPO
modelGateway:
  database:
    backup:
      enabled: true
```

That renders the `ObjectStore` (`tockmox-litellm-db-store`, writing to
`s3://tockmox-backups/litellm-db` in the shipped Garage), the plugin wiring on
the `Cluster`, and the nightly `ScheduledBackup` ... the same three things 3b
writes by hand. To send it somewhere other than the shipped store, set
`objectStoreName` to an `ObjectStore` you created and leave
`objectStore.create` off. Defaults are in `charts/tockmox-ai/values.yaml` under
`modelGateway.database.backup`.

Then go to the success condition at the end of this section.

### 3b. A database you added: write both objects

`myapp-db` in `myapp` below is a placeholder. **Substitute your own names
throughout** ... the CR names, the namespace, the `destinationPath` prefix and
the Secret. A worked example of a site app with a database is in
[adding an application](../administration/adding-an-application.md).

```yaml
# SITE REPO
apiVersion: barmancloud.cnpg.io/v1
kind: ObjectStore
metadata: { name: myapp-db-store, namespace: myapp }
spec:
  configuration:
    # The bucket the shipped Garage creates (`garage.bucket`, default
    # `tockmox-backups`). Change it here only if you changed it there.
    destinationPath: s3://tockmox-backups/myapp-db
    # The shipped Garage's S3 endpoint. The Service is always `tockmox-garage`;
    # the NAMESPACE is wherever you installed the platform layer, which is
    # `tockmox-platform` on a stock install. Point this at your own S3 endpoint
    # instead if you brought one.
    endpointURL: http://tockmox-garage.tockmox-platform.svc.cluster.local:3900
    s3Credentials:
      # Shipped store: `tockmox-garage-credentials`, copied into this namespace
      # by the Garage bootstrap Job. Your own S3: the sealed Secret from step 1.
      accessKeyId:     { name: myapp-db-garage-backup, key: ACCESS_KEY_ID }
      secretAccessKey: { name: myapp-db-garage-backup, key: ACCESS_SECRET_KEY }
    wal:  { compression: gzip }
    data: { compression: gzip }
  retentionPolicy: "14d"
  instanceSidecarConfiguration:
    env:
      # Garage/MinIO-style endpoints; harmless for AWS
      - { name: AWS_REGION, value: garage }
      - { name: AWS_DEFAULT_REGION, value: garage }
      - { name: AWS_REQUEST_CHECKSUM_CALCULATION, value: when_required }
      - { name: AWS_RESPONSE_CHECKSUM_VALIDATION, value: when_required }
```

**YOU SUPPLY:** `namespace`, the `destinationPath` prefix, and the Secret name.

On the `Cluster`, enable the plugin as WAL archiver and add a schedule:

```yaml
# SITE REPO ... on the Cluster resource that is already there
spec:
  plugins:
    - name: barman-cloud.cloudnative-pg.io
      enabled: true
      isWALArchiver: true
      parameters: { barmanObjectName: myapp-db-store }
---
apiVersion: postgresql.cnpg.io/v1
kind: ScheduledBackup
metadata: { name: myapp-db-nightly, namespace: myapp }
spec:
  schedule: "0 0 3 * * *"        # six fields; this is 03:00 daily
  backupOwnerReference: self
  cluster: { name: myapp-db }
  method: plugin
  pluginConfiguration: { name: barman-cloud.cloudnative-pg.io }
```

**The schedule field takes SIX fields, not five.** CNPG includes seconds. A
five-field entry is either rejected or means something other than what you
intended, and the shipped `restoreDrill.schedule` next to it is a Kubernetes
CronJob taking five, which is exactly how the mistake happens.

**Success condition** (either path). Substitute your own names if you took 3b:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get cluster.postgresql.cnpg.io tockmox-litellm-db \
  -o jsonpath='{.status.conditions[?(@.type=="ContinuousArchiving")].status}'
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get cluster.postgresql.cnpg.io tockmox-litellm-db \
  -o jsonpath='{.status.lastSuccessfulBackup}{"\n"}'
```

`ContinuousArchiving` reports `True`. WAL segments start archiving immediately;
base backups follow the schedule, so `lastSuccessfulBackup` is empty until step
4 or 03:00, whichever comes first. **`True` with no archived WAL is the
failure to watch for**, and the next step is what catches it.

## 4. Prove a backup now, not at 03:00 ... Required

```yaml
# SITE REPO
apiVersion: postgresql.cnpg.io/v1
kind: Backup
metadata: { name: tockmox-litellm-db-demo, namespace: tockmox-ai }
spec:
  cluster: { name: tockmox-litellm-db }
  method: plugin
  pluginConfiguration: { name: barman-cloud.cloudnative-pg.io }
```

**Force a WAL switch first.** A row committed seconds ago lives in a WAL
segment that has not been archived yet, so a backup taken without this can
silently miss the very row you are about to look for:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai exec tockmox-litellm-db-1 -c postgres -- \
  psql -U postgres -c 'SELECT pg_switch_wal();'
```

**Success condition ... assert on the artifact, not the exit code:**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get backups.postgresql.cnpg.io tockmox-litellm-db-demo \
  -o jsonpath='{.status.phase}{"\t"}{.status.backupId}{"\n"}'
```

**Qualify the kind. `backup` on its own is the wrong CRD on every Tockmox
install.** The platform layer installs Longhorn, which registers
`backups.longhorn.io`, and that is what an unqualified `kubectl get backup`
resolves to. Reproduced 2026-09-10 against a backup that existed and had
completed:

```
Error from server (NotFound): backups.longhorn.io "..." not found
```

**That `NotFound` reads as "the backup was never created"**, which sends you to
debug a backup path that is working. On a page whose central warning is that a
completed phase can hide an empty bucket, this is the one error message most
likely to be believed. `backups.postgresql.cnpg.io` returned the phase and the
`backupId` immediately.

**WORKSTATION** ... then look in the store itself. The block below reads the
**shipped store**. If you brought your own S3, the equivalent is whatever lists
objects on it, run against **your** bucket rather than this one:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform exec tockmox-garage-0 -- \
  /garage bucket info tockmox-backups
```

`phase: completed` with a `backupId`, **and** the bucket reporting real bytes
and a non-zero object count. On the 2026-08-15 drill that was `Size: 7.4 MiB`
across 6 objects for a small database.

**A completed phase with an empty bucket is the whole reason this page
exists.** It means the sidecar reported success against a destination that
accepted nothing, and nothing else in the cluster will tell you.

## 5. Restore, the part everyone skips until it matters ... Required

Recovery is a **new** cluster bootstrapped from the store, never an in-place
operation. Rehearse it beside the original; the same procedure moves a database
between clusters.

**The manifest below restores the newest state in the archive, not the state at
a backup.** With no recovery target, CloudNativePG replays every archived WAL
segment after the base backup
([its recovery page](https://cloudnative-pg.io/docs/1.30/recovery)). That is
what you want after losing a database. It is wrong for undoing an upgrade,
because the replay runs the upgrade's migrations again:
use [restore to before an upgrade](#restore-to-before-an-upgrade) for that.

**Read the PostgreSQL image first.** A physical backup restores only onto the same
PostgreSQL major version. With no `imageName`, a new cluster takes the operator's
current default, which can be newer than the one your database was made with.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get cluster.postgresql.cnpg.io tockmox-litellm-db \
  -o jsonpath='{.spec.imageName}{"\n"}'
```

If the database was lost and has been made again, that is the new one's image. The
newest `image` in the [drill register](#the-scheduled-drill-repeats-this-weekly) names
the lost one's.

Save this as `restore.yaml` on your workstation. **YOU SUPPLY:** the image, and `size`
and `storageClass` if you changed them for the gateway's database
(`modelGateway.database.storage`). `size` must be at least the original's.

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata: { name: tockmox-litellm-db-restore, namespace: tockmox-ai }
spec:
  instances: 1
  imageName: YOUR_POSTGRESQL_IMAGE
  storage: { size: 8Gi, storageClass: longhorn }
  bootstrap:
    recovery:
      source: tockmox-litellm-db-restore-origin
      database: litellm
      owner: litellm
      secret: { name: tockmox-litellm-db }
  externalClusters:
    - name: tockmox-litellm-db-restore-origin
      plugin:
        name: barman-cloud.cloudnative-pg.io
        parameters:
          # The ObjectStore the AI layer renders when backups are on. If you
          # took 3b, this is the ObjectStore you wrote.
          barmanObjectName: tockmox-litellm-db-store
          serverName: tockmox-litellm-db   # the ORIGINAL cluster's name
```

Apply it with `kubectl --context "$KUBE_CONTEXT" apply -f restore.yaml`, and do not commit it to your site
repository: if you [put it into service](#put-a-restored-copy-into-service) the AI
layer takes this cluster over, and two Applications must not own one object. The names
are the ones the chart will render then.

**After a rehearsal, delete the copy** with
`kubectl --context "$KUBE_CONTEXT" -n tockmox-ai delete cluster.postgresql.cnpg.io tockmox-litellm-db-restore`.
Check the name twice: the live database is `tockmox-litellm-db`.

**`serverName` is the original cluster's name, not the new one.** It is the
prefix the backup was written under. Get it wrong and the bootstrap looks for a
backup that does not exist and reports a missing base backup rather than a
naming error.

**In a namespace of your own, let the operator reach the new cluster.** The
namespaces Tockmox ships already do. In one you added, the
`allow-cnpg-operator` policy must select `cnpg.io/podRole: instance`, as
[adding an application](../administration/adding-an-application.md) shows. That
page named one database before 0.9.0 (`cnpg.io/cluster: miniflux-db`), and a
policy like that leaves the restored cluster at `Instance Status Extraction
Error: HTTP communication issue`, with its data restored. Change the selector in
your site repository.

**Success condition ... read the data, not the status:**

**WORKSTATION** ... the row you named in "before you begin"

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai exec tockmox-litellm-db-restore-1 -c postgres -- \
  psql -U postgres -d litellm -c 'SELECT ...your table, your column...;'
```

The row you wrote down before you started is present, with its original values.
**`phase: Cluster in healthy state` on the restored cluster is not the success
condition** ... an empty database that bootstrapped cleanly reports exactly
that.

**If the database is the shipped one you have no row of your own in it**, and
writing into the model gateway's schema to make one is a bad trade. Assert that
the schema came back with substance instead ... the same check the weekly drill
makes, and it fails on exactly the empty-but-healthy cluster the paragraph above
warns about:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai exec tockmox-litellm-db-restore-1 -c postgres -- \
  psql -U postgres -d litellm -tAc \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema='public';"
```

**Then count the gateway's keys, and see when the newest was made:**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai exec tockmox-litellm-db-restore-1 -c postgres -- \
  psql -U postgres -d litellm -tAc \
  'SELECT count(*), max(created_at) FROM "LiteLLM_VerificationToken";'
```

The first command prints a count in the dozens, not `0`. The second prints the number of
keys you expect. On the 2026-09-10 greenfield the drill recorded
`in_recovery=f public_tables=77`. **This is weaker evidence than your own named
row** ... a table count proves the schema restored, not that your data did ...
so use it for the shipped database and use the row for anything you own.

### If the data was damaged, not lost

**The manifests above replay everything in the archive, so they bring the damage back too.**
If something deleted or changed data by mistake, stop the replay before that moment. Add
`recoveryTarget` under `bootstrap.recovery`, at the same level as `source`:

```yaml
  bootstrap:
    recovery:
      source: tockmox-litellm-db-restore-origin
      recoveryTarget:
        targetTime: "2026-01-31T14:25:00Z"
      database: litellm
      owner: litellm
      secret: { name: tockmox-litellm-db }
```

- **Use a time shortly before the damage,** with its time zone: `Z` for UTC, or an offset
  such as `+02:00`. CloudNativePG starts from the last base backup that finished before it.
- A base backup must have finished before that time. The restore also fails if the archive
  holds nothing written after it: then leave `recoveryTarget` out
  ([its recovery page](https://cloudnative-pg.io/docs/1.30/recovery)).
- **Not sure when it happened?** Choose a time, read the data, and if the damage is there
  delete the restored copy (never the live database) and try an earlier time.

**What you lose:** everything written after that time. To land before an upgrade, use the
upgrade's own backup instead of a time, below. **Not yet run on a cluster.**

**Before a *planned* move to the copy,** run the same `pg_switch_wal()` from
[step 4](#4-prove-a-backup-now-not-at-0300--required) against the source first, and
restore after that: WAL archived after the last switch may be minutes behind.

### Put a restored copy into service

**Conditional. Do this if** the restored copy must replace the live database. Read your
data back from the copy first.

**You cannot only point the gateway at the copy.** The chart refuses an endpoint that is
not its own database's. So rename the database instead, and commit this to your site
repository:

```yaml
# SITE REPO: site/values/ai.yaml ... merge into the blocks you have
modelGateway:
  database:
    name: tockmox-litellm-db-restore
    imageName: YOUR_POSTGRESQL_IMAGE
    recovery:
      enabled: true
      serverName: tockmox-litellm-db
litellm:
  db:
    endpoint: tockmox-litellm-db-restore-rw
```

The sync points the gateway at the restored cluster and archives it under its own name.
**Keep these values** for as long as that cluster lives: they describe how it was made.

**If you chose a time with `recoveryTarget`,** these values do not hold it. That is fine
while the cluster lives. If ArgoCD ever has to make the cluster again, it would replay the
whole archive, damage included: restore by hand instead.

**The old database keeps running,** because Argo CD does not delete a database. Once you
are sure of the restored one, delete the old one by hand:
`kubectl --context "$KUBE_CONTEXT" -n tockmox-ai delete clusters.postgresql.cnpg.io tockmox-litellm-db`.
On the `longhorn` class its volume is still kept after that, as `Released` (a volume made
before 0.7.1 may not be).

**Success condition:** the gateway answers with a key made before the loss, and
`kubectl -n tockmox-ai get cluster.postgresql.cnpg.io` lists the restored cluster as
`Cluster in healthy state`. Then
[take a backup](#4-prove-a-backup-now-not-at-0300--required): the restored cluster has
none of its own yet.

**If you lose it a second time,** its backups are under the name
`tockmox-litellm-db-restore`. Use that as `serverName`, and a third name for the new
cluster.

**A database you added yourself** has no such guard. Point its application at the restored
cluster's `-rw` Service, with the Secret your manifest names under `recovery`.

### Restore to before an upgrade

**Conditional. Do this if** you are rolling the model gateway back and its older
version does not run on the database the newer one migrated. Try the older
version first: a restore loses everything written since the backup.

From 0.9.0 the AI layer takes a backup before it applies a new gateway version
([upgrade](../deployment/upgrade.md#the-litellm-migrations-job-becomes-an-argo-cd-hook-and-a-backup-runs-first-on-upgrade-to-090)).
From 0.9.2 it is deleted after about 14 days, like every backup of this database
([how long backups stay](#what-ships-and-what-you-still-decide)).
That backup finishes before the migrations start, so it is the point to stop at.
Two fields say so, and it takes both:

- `backupID` picks the base backup to start from. Alone, it does not stop the
  replay.
- `targetImmediate: true` stops the replay where that backup ended.

**1. Read the backup's ID.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get backups.postgresql.cnpg.io \
  -l tockmox.com/pre-upgrade-backup=true -o \
  custom-columns='NAME:.metadata.name,PHASE:.status.phase,ID:.status.backupId,STOPPED:.status.stoppedAt'
```

**Success condition:** one row reads `completed`, its name carries the version
you upgraded to, and it has an ID such as `20260815T031836`. A `failed` row
beside it is an earlier attempt; ignore it. No `completed` row means there is
nothing to restore to: stop here.

**2. Restore it beside the live database.** Save this as `restore.yaml` on your
workstation. **YOU SUPPLY:** the ID, the image the live database runs
([how to read it](#5-restore-the-part-everyone-skips-until-it-matters--required)), and
`size` and `storageClass` if you changed them for the gateway's database.

```yaml
apiVersion: postgresql.cnpg.io/v1
kind: Cluster
metadata: { name: tockmox-litellm-db-restore, namespace: tockmox-ai }
spec:
  instances: 1
  imageName: YOUR_POSTGRESQL_IMAGE
  storage: { size: 8Gi, storageClass: longhorn }
  bootstrap:
    recovery:
      source: tockmox-litellm-db-restore-origin
      database: litellm
      owner: litellm
      secret: { name: tockmox-litellm-db }
      recoveryTarget:
        backupID: "YOUR_BACKUP_ID"
        targetImmediate: true
  externalClusters:
    - name: tockmox-litellm-db-restore-origin
      plugin:
        name: barman-cloud.cloudnative-pg.io
        parameters:
          barmanObjectName: tockmox-litellm-db-store
          serverName: tockmox-litellm-db   # the ORIGINAL cluster's name
```

Apply it with `kubectl --context "$KUBE_CONTEXT" apply -f restore.yaml`, and do not commit it to your site
repository: in step 4 the AI layer takes this cluster over, and two Applications
must not own one object. The names are the ones the chart will render then.

**3. Prove that it stopped before the migrations.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
for db in tockmox-litellm-db-1 tockmox-litellm-db-restore-1; do
  kubectl --context "$KUBE_CONTEXT" -n tockmox-ai exec "$db" -c postgres -- \
    psql -U postgres -d litellm -tAc \
    "SELECT count(*), max(migration_name) FROM _prisma_migrations;"
done
```

**Success condition:** the second line has a **lower** count and an older newest
migration than the first. The same answer twice means the restore replayed the
upgrade: check both fields under `recoveryTarget`, delete the
`tockmox-litellm-db-restore` cluster and start again at step 2. The pod names
assume one instance and no failover.

**4. Put it into service, in the same commit that moves the revision back.** Use the
values in [put a restored copy into service](#put-a-restored-copy-into-service), and
read its notes on what you must keep and on the old database, which keeps running.

If the older revision is 0.9.0 or later, expect its pre-upgrade hook to refuse the sync:
it asks the restored cluster for a backup, and that cluster has no archive until the sync
has run. Add `modelGateway.upgradeBackup.enabled: false` to the same commit (for Authentik's
database, `identity.database.upgradeBackup.enabled: false`), and take it
out in the next one. **That also skips the copy of the console's database for this one
sync,** so take a `VolumeSnapshot` of the console's volume first
([below](#every-volume-the-database-backups-do-not-cover)). This is read from the hook's
script, not run.

**Success condition:** the gateway answers with a key made before the upgrade,
and `kubectl -n tockmox-ai get cluster.postgresql.cnpg.io` lists the restored
cluster as `Cluster in healthy state`. Then
[take a backup](#4-prove-a-backup-now-not-at-0300--required): the restored
cluster has none of its own yet.

**Not yet run on a cluster.** The manifest is checked against CloudNativePG's
schema and the values render on 0.8.7 and 0.9.0. The restore, the stop before
the migrations and the change of database have not been exercised.

### Restore the console's database

**Conditional. Do this if** you are going back to an older Open WebUI after a
newer one has started. The newer version changes the database when it starts, and
the older one stops at a schema it does not know. A restore loses everything
written since the copy: chats, accounts and settings.

By default Open WebUI keeps its database in a SQLite file on its own volume. From
0.9.0 the AI layer copies that file before it applies a new Open WebUI version,
and refuses the upgrade if it cannot make a copy that reads back
([upgrade](../deployment/upgrade.md#the-litellm-migrations-job-becomes-an-argo-cd-hook-and-a-backup-runs-first-on-upgrade-to-090)).
The copies are in `pre-upgrade/` on the same volume, so they undo an upgrade and
**do not survive losing the volume**: for that, take a `VolumeSnapshot`
([below](#every-volume-the-database-backups-do-not-cover)).

**If your console's database is on CloudNativePG**, use
[restore to before an upgrade](#restore-to-before-an-upgrade) instead, with your
Cluster's name, database, owner, Secret and object store in place of the
gateway's. In step 3 compare `SELECT version_num FROM alembic_version;`, which
must differ. In step 4 point the console's `DATABASE_URL` at the restored
Cluster and name it in `modelGateway.upgradeBackup.openWebuiClusterName`.

**1. Find the copy.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai logs job/tockmox-pre-upgrade-backup \
  | grep 'is complete and readable'
```

**Success condition:** one line names a file such as
`console-v0.13.4-0123456789ab-20261222031500.db`; the first part is the version
you are going back to. No line means a later sync has replaced that log. Go on
with any name in step 2: the restore refuses it, touches nothing, and step 3's log
lists the copies it found.

**2. Restore it in the same commit that moves the revision back.** The console's
own init container does it, before the older version starts, so there is nothing
to stop or scale by hand. **YOU SUPPLY:** the file name.

```yaml
# SITE REPO: site/values/ai.yaml ... merge into the blocks you have
open-webui:
  copyAppData:
    command: ["python3", "/tmp/app-data/pre-upgrade/console_db.py"]
    args: ["restore", "YOUR_COPY"]
```

If the older revision is 0.9.0 or later and the console does not start, add
`modelGateway.upgradeBackup.openWebuiFile.enabled: false` to that commit: the
hook cannot ask a console that is down for a copy, and would refuse this change
too. A StatefulSet also keeps a pod that never became ready, so after the sync
delete it once: `kubectl -n tockmox-ai delete pod tockmox-ai-open-webui-0`.

**3. Check it.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai logs tockmox-ai-open-webui-0 -c copy-app-data
```

**Success condition:** the log reads `restored` with your file's name (`was
already restored` after a restart of the pod), the console runs the older
version, and a chat from before the upgrade opens. Files uploaded since the copy
stay on the volume, but the console no longer lists them.

**4. Take the `copyAppData` block out again** in a later commit, with
`openWebuiFile.enabled: false` if you set it. The database that was replaced is
kept whole in `pre-upgrade/replaced-<time>/`; delete it once you are sure, because
it takes as much room as the live one.

**Not yet run on a cluster.** The copy and the restore are run against a real
SQLite file on every change to the chart, and these values render on 0.8.7 and
0.9.0. An older console starting on a restored file has not been exercised.

One manual drill has also run with the source cluster deleted first:
[the record](#a-drill-that-actually-destroyed-something). Run
`pg_switch_wal()` before a backup you mean to rely on: a row written seconds
earlier is not archived yet.

### The scheduled drill repeats this weekly

Since 0.5.0 (2026-08-19) a weekly CronJob automates exactly the sequence above:
it bootstraps a fresh cluster from the store, asserts recovery finished and
that the schema has substance, writes a dated PASS or FAIL row to the drill
register, and tears itself down. It never touches the live database. On by
default once backups are on (`modelGateway.database.backup.restoreDrill`).

**The register is one JSON object per run** (from 0.9.0), in a bucket of its own,
`tockmox-drill-register`, in the shipped Garage, under the database's name:
`tockmox-litellm-db/<UTC stamp>-<PASS|FAIL>.json`. Nothing trims it, so every
run since the install is still there. Before 0.9.0 the row went into the
`tockmox-restore-drill-register` ConfigMap, cut to its last 24 rows; see
[upgrade](../deployment/upgrade.md#the-restore-drill-register-moved-out-of-the-configmap-090).
The platform layer's bootstrap Job creates the bucket and a key that can read and
write that bucket and nothing else, and copies the key's Secret
(`tockmox-drill-register-credentials`) to `tockmox-ai` and `tockmox-authentik`.

**A drill that cannot record its row has failed.** The drill writes the object,
reads it back and compares a SHA-256 of what it wrote with what it read. If the
write is refused, the store cannot be reached, the signing region is wrong, the
object comes back different or the read fails, the Job exits non-zero whatever
the restore itself found, the reason is the last line of its log and of its pod's
termination message, and `TockmoxRestoreDrillFailed` pages. A PASS that was never
recorded cannot look like a PASS.

**WORKSTATION.** Lists the model gateway's register and prints the newest row.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
AK=$(kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get secret tockmox-drill-register-credentials -o jsonpath='{.data.ACCESS_KEY_ID}' | base64 -d)
SK=$(kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get secret tockmox-drill-register-credentials -o jsonpath='{.data.ACCESS_SECRET_KEY}' | base64 -d)
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform port-forward svc/tockmox-garage 3900:3900 >/dev/null 2>&1 & PF=$!
sleep 3
LATEST=$(curl -s --aws-sigv4 "aws:amz:garage:s3" -K <(printf 'user = "%s:%s"\n' "$AK" "$SK") \
  "http://127.0.0.1:3900/tockmox-drill-register?list-type=2&prefix=tockmox-litellm-db/" \
  | grep -o '<Key>[^<]*' | sed 's/<Key>//' | sort | tail -1)
curl -s --aws-sigv4 "aws:amz:garage:s3" -K <(printf 'user = "%s:%s"\n' "$AK" "$SK") "http://127.0.0.1:3900/tockmox-drill-register/$LATEST"; echo
kill "$PF"
```

The register's first three rows on the reference install read **FAIL, PASS,
PASS**. The FAIL is the point: the drill's very first run caught a backup
destination that had been silently broken since a reinstall. That is the entire
argument for drills that run on a schedule and complain. (Those three rows were
ConfigMap rows, written before 0.9.0.)

**Reading a row.** An object carries the fields `time`, `verdict`, `db`,
`backupId`, `serverName`, `image`, `durationSeconds`, `detail`, `job`,
`chartVersion` and `schema` (1), plus what the drill measured: `inRecovery` and
`publicTables`, and `users` on the identity database's. `row` holds the same
line the drill prints in its log, `<UTC time> <PASS|FAIL> <detail>
backup=<backupId>`; read it as the time first and the verdict second, then pick
the rest out by key: on a PASS the detail is `in_recovery=f public_tables=<n>`, on a
FAIL it is the failing step's own words, so never match on position. From 0.9.0
a refusal reads `apply refused: <the API server's message>` and a cluster that
did not come up reads `cluster never became Ready (phase: <phase>): <the wait's
message>`, each on one line and cut at 240 characters, because a drill that
fails in seconds is gone before the log collector reads its pod and the row is
then the only record of why (when the row itself could not be written, the
termination message of the failed pod carries the reason instead). `backup=` names the
base backup the drill restored: it pins the newest completed `Backup` of the
live cluster, so the row says exactly what was proved. `backup=none` means no
completed `Backup` was visible to the drill and the recovery took the newest
base backup in the store. Rows written before 0.7.1 have no `backup=` field.

**A PASS leaves error-level lines behind, and they are expected.** Three come
from the drill cluster being created and deleted inside a minute, and none
means a failed backup or restore:

- At create, the barman-cloud plugin logs `Error while handling GRPC request`
  for `ReconcilerHooks/Pre` with `Role.rbac.authorization.k8s.io
  "<cluster>-drillcheck-barman-cloud" not found`, and the operator logs
  `Pre-reconcile hook stopped the reconciliation loop`. The plugin asks for its
  per-cluster Role before anything has created it, and the next reconcile finds
  it.
- At teardown, the CloudNativePG operator logs `Reconciler error` with
  `cannot update the resource status: clusters.postgresql.cnpg.io
  "<cluster>-drillcheck" not found`. The drill deletes the Cluster while the
  operator is mid-reconcile on it.
- While the drill Cluster has no `status` yet, kube-state-metrics logs
  `got nil while resolving path` for `tockmox_cnpg_cluster_ready_instances` and
  `tockmox_cnpg_cluster_condition`, once per scrape, until the status appears.
  Any new CloudNativePG Cluster does the same in its first seconds.

A real failure shows up in the register as a FAIL object and in
`TockmoxRestoreDrillFailed`, not only in these lines.

Three alerts watch the drill itself, so a drill that stops running, never ran,
or ran and failed is a paged event rather than a quiet one:
[monitoring § why the restore drill is itself alerted on](monitoring.md#why-the-restore-drill-is-itself-alerted-on).

A fourth, `TockmoxWalArchiveBacklog`, watches the archive rather than the
drill: WAL segments waiting in `pg_wal/archive_status` for more than 15
minutes mean the archiver has stalled, which is the failure that shows no
symptom until a restore needs WAL that never left the node. It reads
`cnpg_collector_pg_wal_archive_status{value="ready"}` and not the last-backup
timestamp, because that metric is deprecated in CloudNativePG since 1.26 and
reports 0 under the barman-cloud plugin path this platform uses, backup or no
backup.

**The identity database has a drill of its own** (from 0.9.0, wherever
Authentik runs on `tockmox-authentik-db`): the same script against the identity
store, Mondays at 04:45, after the model gateway's, so the two never hold a
drill cluster at once. It writes to the same register bucket, under
`tockmox-authentik-db/`, with the same writer, and its rows carry one more field
before `backup=`: `users=<n>`, the row count of Authentik's user table in the
restored database. A restore whose schema came back with no users is a FAIL, because
nobody could sign in to it. On by default with the database's backups
(`identity.database.backup.restoreDrill`).

**WORKSTATION.** Lists the identity database's register and prints the newest row.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
AK=$(kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get secret tockmox-drill-register-credentials -o jsonpath='{.data.ACCESS_KEY_ID}' | base64 -d)
SK=$(kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get secret tockmox-drill-register-credentials -o jsonpath='{.data.ACCESS_SECRET_KEY}' | base64 -d)
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform port-forward svc/tockmox-garage 3900:3900 >/dev/null 2>&1 & PF=$!
sleep 3
LATEST=$(curl -s --aws-sigv4 "aws:amz:garage:s3" -K <(printf 'user = "%s:%s"\n' "$AK" "$SK") \
  "http://127.0.0.1:3900/tockmox-drill-register?list-type=2&prefix=tockmox-authentik-db/" \
  | grep -o '<Key>[^<]*' | sed 's/<Key>//' | sort | tail -1)
curl -s --aws-sigv4 "aws:amz:garage:s3" -K <(printf 'user = "%s:%s"\n' "$AK" "$SK") "http://127.0.0.1:3900/tockmox-drill-register/$LATEST"; echo
kill "$PF"
```

**This page remains the manual procedure the drill automates. Run it yourself
once anyway**, because the day you need it is not the day to learn it.

## 6. What else wants backing up

Everything above covers CNPG databases. Five other things hold state, and they
are covered by five different mechanisms:

| Data | Mechanism | Status |
|---|---|---|
| CNPG databases, including Authentik's from 0.9.0 | this page | **drilled** 2026-08-15, source cluster destroyed and restored from the store. The identity database's own drill is new in 0.9.0 and **has not yet passed on a cluster** ([below](#what-is-not-certified-here)) |
| The chat console's chats, accounts and uploaded files, from 0.9.1 | [nightly bundle](#the-nightly-backup-of-the-chats) to the shipped store, 7 days, and an encrypted copy off the cluster if you name a store | **ships**, on by default; restored and read back weekly by its own check. Both have run on a single-node test cluster, 2026-12-27 |
| Volume snapshots (CSI) | `VolumeSnapshot` with class `longhorn-snapshot` (in-cluster) or `longhorn-backup` (off-volume) | **ships.** The snapshot-controller and its CRDs arrive with `dataProtection`, and the platform layer provides two classes, neither marked default. `longhorn-snapshot` (type `snap`) is seconds, local to the volume's replicas, and gone with the volume: not a backup. `longhorn-backup` (type `bak`, deletion policy `Retain`) is minutes, is uploaded to Longhorn's BackupTarget, and survives losing the volume. For a volume with no application-level backup it is the only protection the chart offers; databases keep using this page's barman path. Longhorn's own `snapshots.longhorn.io` remains a different, storage-internal interface |
| Longhorn volumes | Longhorn's default BackupTarget: the shipped store (`s3://tockmox-backups@garage/longhorn`) unless the site names another | **ships** (0.5.0, 2026-08-19); **restored once in production** (2026-10-01, every volume of one cluster through the shipped `longhorn-backup` class from an off-cluster target) and **drilled** 2026-10-10 (one volume backed up through `longhorn-backup` to the shipped store, its claim, PV and Longhorn volume deleted, a new claim restored from the VolumeSnapshot and read back byte for byte; see [what is not certified here](#what-is-not-certified-here)): the Garage bootstrap Job mints a Longhorn-format credential and wires the default BackupTarget to the shipped store, unless the site set `longhorn.defaultBackupStore.backupTarget` or an operator already pointed it somewhere, both of which are respected. The shipped store is circular, see [the warning below](#longhorn-backups-into-the-shipped-garage-are-circular) |
| Authentik's bundled (Bitnami) Postgres, on an install that keeps it | nightly `pg_dump` CronJob to the shipped store, seven-weekday rotation (`authentik-db/authentik-<dow>.sql.gz`), upload byte-verified, freshness-alerted. Rendered only while `authentik.postgresql.enabled` is true: from 0.9.0 a fresh install runs Authentik on CNPG (row above) and has no bridge | **ships** (0.5.0, 2026-08-19) as the bridge for the bundled server; **drilled** 2026-10-10 (that night's dump restored with the command below into a fresh database, a second Authentik started on it, and a user created before the dump signed in; see [what is not certified here](#what-is-not-certified-here)). Restore: `gunzip < dump \| psql -U authentik -d authentik` against a fresh database, then start Authentik. Seven-day window, stated plainly |
| Your site repo and the sealed-secrets controller key | git remote plus the key backup in [secrets](../administration/secrets.md#back-up-the-controller-key-now) | do this **today** ... the controller key is the one item that cannot be regenerated |

**Success condition for the last row, and it is the only one you can check
right now:**

**WORKSTATION.** **YOU SUPPLY:** the path to the key backup, on the first line.

```bash
export KEY_BACKUP=YOUR_KEY_BACKUP_PATH
grep -c 'tls.key' "$KEY_BACKUP"
```

At least 1, on a copy that is not on the machine that built the cluster.

### Every volume the database backups do not cover

The CNPG backups on this page cover the model gateway's database, Authentik's
database on CloudNativePG and, when `grafanaDatabase.enabled` is on, Grafana's.
Every other claim below holds data those backups never see. The charts' own
templates write five claims of their own; the upstream charts and the built-in
forge write the rest.

**Nothing backs up a Longhorn volume on a schedule.** The chart wires Longhorn's
BackupTarget and ships the `longhorn-backup` snapshot class, but it does not
wire Longhorn recurring jobs, so a Longhorn volume has a backup only when
someone takes a `VolumeSnapshot` through that class. Each row therefore names
the path that exists and either the run that proved it or what is lost without
it. A volume on `local-path` cannot use the class at all: the class's driver is
Longhorn's.

| Claim | When it exists | What it holds | Backup path | Proved by, or lost without it |
|---|---|---|---|---|
| Open WebUI's data volume (upstream chart) | `aiPlane` on | The console's own database (the chart sets no `DATABASE_URL`, so the upstream default holds it on this volume): accounts, chats, uploads | From 0.9.1, the [nightly backup of the chats](#the-nightly-backup-of-the-chats) to the shipped store, on by default, 7 days kept, restored and read back every week. For the whole volume, a `VolumeSnapshot` through `longhorn-backup`, taken by you. The copy an upgrade takes is on this same volume and [only undoes the upgrade](#restore-the-consoles-database) | **Restored** 2026-10-01 in the production migration, with its restore drill passing afterwards ([below](#what-is-not-certified-here)): the volume. The nightly backup and its weekly check have run on a single-node test cluster, 2026-12-27; a bundle has **not yet been put back into a console on a cluster** |
| Garage `meta` and `data` (`tockmox-platform`) | `dataProtection` on | Every object in the shipped store: database archives sent to it, Longhorn backups sent to it, the drill register | `VolumeSnapshot` through `longhorn-backup` to an off-cluster BackupTarget, never into Garage itself ([circular](#longhorn-backups-into-the-shipped-garage-are-circular)) | **Restored**, the metadata volume, 2026-10-01, with its restore drill passing afterwards. Without a copy off the cluster, losing the cluster loses every backup held only here and the register's history |
| Grafana's volume (upstream chart) | observability on, `grafanaDatabase.enabled` off (the default) | Grafana's own database: preferences, annotations, local accounts, anything built in the UI | `VolumeSnapshot` through `longhorn-backup`, or move Grafana onto its CNPG database ([monitoring](monitoring.md)) | **Lost without it:** everything not in git. Dashboards come back from their ConfigMaps, SSO users on their next sign-in, the admin from its Secret |
| Alertmanager's volume (upstream chart) | observability on | Silences and the notification log | `VolumeSnapshot` through `longhorn-backup` | **Lost without it:** every silence, so each deliberately quieted alert fires again; the notification log rebuilds within one repeat interval |
| `tockmox-ntfy` (`tockmox-observability`) | notifications on, ntfy on | The message cache (24 hours by default), attachments, and the auth database | `VolumeSnapshot` through `longhorn-backup` | **Lost without it:** the topic's recent messages and attachments. Users, access rules and tokens come back, because they are provisioned from the `tockmox-ntfy-auth` Secret at start |
| Prometheus TSDB (upstream chart) | observability on | Metric history | None: `local-path`, by the [storage policy](../administration/storage.md) | **Lost without it:** all metric history, and a rescheduled pod starts empty as well |
| Loki's volume (upstream chart) | observability on | Log history | None: `local-path`, by the storage policy | **Lost without it:** all log history |
| `tockmox-model-watch-report` (`tockmox-ai`) | the model watcher on (off by default) | The latest watch report | None | **Lost without it:** the last report, until the next scheduled run writes a new one |
| `tockmox-eval-runner-status` (`tockmox-ai`) | the eval runner on (off by default) | Run progress, and the results and verdicts the runs write | `evidence.pullRequests: true` also puts the evidence in the site repository | **Lost without it:** run progress and every result or verdict kept only here |
| The Context Analyzer's database (`tockmox-ai`, a CNPG cluster) | `apps.contextAnalyzer.enabled` (off by default) | What each gateway request carried | None: its Cluster has no object store or scheduled backup | **Lost without it:** the Analyzer's whole record |
| Authentik's bundled Postgres (upstream chart) | `authentik.postgresql.enabled`, on an install that keeps it | Authentik's database | The nightly `pg_dump` in the table above | **Restored** 2026-10-10 on a lab, with a sign-in afterwards |
| The built-in forge's volume | the built-in forge | The site repository, its pull requests and reviews | The off-site copy, the nightly forge dump and the recovery kit ([rebuilding from the off-site copy](../administration/site-forge-recovery.md)) | **Rebuilt** on lab clusters; what a rebuild can lose is stated on that page |
| `posture-probe-reports` (the Posture Probe add-on) | the add-on installed | The kept reports | None | **Lost without it:** the kept reports, until the next run writes one |

To see which of these a site actually has, `kubectl get pvc -A` lists every
claim with its class. A claim that is neither a row above nor a database this
page backs up is one you added; give it a row of your own.

### The nightly backup of the chats

**On by default from 0.9.1, whenever backups are on.** Every night at 02:15 a job copies the
chat console's accounts, chats and uploaded files into one bundle and stores it in the
[object store that ships](../administration/storage.md#the-shipped-object-store-and-what-one-copy-covers),
the one the databases back up to. The console keeps running. The job reads the bundle back
before it stores the manifest beside it.

| | |
|---|---|
| **How long copies stay** | 7 days, one bundle for each (`modelGateway.chatsExport.shippedStore.keepDays`). A new night replaces the oldest |
| **If a night is missed** | `TockmoxChatsExportOverdue` fires when no backup has succeeded for 30 hours |
| **Whether it restores** | Every Monday at 05:40 a second job restores the newest bundle into an empty directory and reads a known chat. `TockmoxChatsRestoreCheckFailed` fires when that fails |
| **How large** | A bundle holds at most 4900 MiB before compression. The shipped store takes at most 500 MiB a night after it (`shippedStore.maxBundleMiB`), so that a week of bundles does not fill it. Above either limit the job fails and the alert fires |
| **Encryption** | None in the shipped store, as for the databases there. Whoever can read that store can read the chats |
| **What it does not survive** | **Losing the cluster.** The store is inside it. For that, [copy the chats off the cluster](#copy-the-chats-off-the-cluster) too |

**A bundle does not hold** the model gateway's or Authentik's database, which have
[a copy of their own](#copy-the-databases-off-the-cluster), your site repository,
or the search index of your documents. After a restore the console has to index them again,
which has not been tried here.

**If the databases back up to a store of your own,** this job does not use it, because chats
leave the cluster only when you say how they are protected. `TockmoxChatsUnbacked` then fires
until you name a destination in the next section, or set `modelGateway.chatsExport.enabled:
false`. It fires too when the console runs without its own volume.

**Run it once now, and then the check.** You do not have to wait for the night.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
for CRON in tockmox-chats-export tockmox-chats-restore-check; do
  JOB="$CRON-$(date +%s)"
  kubectl --context "$KUBE_CONTEXT" -n tockmox-ai create job "$JOB" --from="cronjob/$CRON"
  kubectl --context "$KUBE_CONTEXT" -n tockmox-ai wait "job/$JOB" --for=condition=Complete --timeout=30m || break
  kubectl --context "$KUBE_CONTEXT" -n tockmox-ai logs "job/$JOB" --all-containers
done
```

**Success condition:** the last line reads `restore check: PASS`, with a number of chats you
believe. If it stops at `timed out`, read why with the command that the alert prints.

**Fetch the newest bundle** from the shipped store, to restore it or to keep it somewhere
else. **It is not encrypted.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
AK=$(kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get secret tockmox-garage-credentials -o jsonpath='{.data.ACCESS_KEY_ID}' | base64 -d)
SK=$(kubectl --context "$KUBE_CONTEXT" -n tockmox-ai get secret tockmox-garage-credentials -o jsonpath='{.data.ACCESS_SECRET_KEY}' | base64 -d)
kubectl --context "$KUBE_CONTEXT" -n tockmox-platform port-forward svc/tockmox-garage 3900:3900 >/dev/null 2>&1 & PF=$!
sleep 3
get() { curl -sf --aws-sigv4 "aws:amz:garage:s3" -K <(printf 'user = "%s:%s"\n' "$AK" "$SK") -o "$1" "http://127.0.0.1:3900/tockmox-backups/chats/$1"; }
for DAY in 00 01 02 03 04 05 06; do get "chats-day-$DAY.manifest.json"; done
NAME=$(grep -H '"created"' chats-day-*.manifest.json | sort -t'"' -k4 | tail -n 1 | cut -d. -f1)
( umask 077; get "$NAME.tar.gz" ) && ls -l "$NAME.tar.gz" "$NAME.manifest.json"
kill "$PF"; unset AK SK
```

**Success condition:** it lists two files, `chats-day-<n>.tar.gz` and its manifest. Go on with
[restore the chats from a bundle](#restore-the-chats-from-a-bundle).

### Copy the chats off the cluster

**Optional, and the only copy that outlives the cluster.** The same nightly job then also
encrypts the bundle with [age](https://age-encryption.org) and stores it in a bucket you name
on another machine. From 0.9.1.

**Before you begin,** have in hand: an S3-compatible bucket on a machine outside this
cluster, a key for it that can read and write objects, `age`, `kubeseal`, and your site
repository.

**1. Make a key pair.** Only the private half opens a bundle.

**WORKSTATION**

```bash
mkdir -p "$HOME/keys"
( umask 077; age-keygen -o "$HOME/keys/chats-export.agekey" )
age-keygen -y "$HOME/keys/chats-export.agekey"
```

**Success condition:** the last line starts with `age1`. That is the public key, for step 3.

**Keep the file `chats-export.agekey` in two places outside this cluster,** such as a
password manager and a drive. Never put it in the cluster or in the site repository. If you
lose it, nobody can open the bundles.

**2. Seal the bucket's key.** **YOU SUPPLY:** the path of your site repository on the first
line, and the two halves of the key when asked.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
export SITE_REPO=YOUR_SITE_REPO_PATH
printf 'Access key ID: '; read -r S3_ID
printf 'Secret key (not shown): '; stty -echo; read -r S3_SECRET; stty echo; echo
printf '%s\n' "ACCESS_KEY_ID=$S3_ID" "ACCESS_SECRET_KEY=$S3_SECRET" \
  | kubectl --context "$KUBE_CONTEXT" -n tockmox-ai create secret generic tockmox-chats-export-s3 \
      --from-env-file=/dev/stdin --dry-run=client -o yaml \
  | kubeseal --context "$KUBE_CONTEXT" --format yaml \
      --controller-name sealed-secrets --controller-namespace kube-system \
  > "$SITE_REPO/secrets/chats-export-s3.sealed.yaml"
unset S3_ID S3_SECRET
grep -c '^kind: SealedSecret' "$SITE_REPO/secrets/chats-export-s3.sealed.yaml"
```

**Success condition:** it prints `1`.

**3. Turn it on.** Commit this together with the sealed file. **YOU SUPPLY:** the public
key, the address and the bucket.

```yaml
# SITE REPO: site/values/ai.yaml ... merge into the blocks you have
modelGateway:
  chatsExport:
    encryption:
      agePublicKey: YOUR_AGE_PUBLIC_KEY
    destination:
      endpoint: https://s3.example.com
      bucket: YOUR_BUCKET
      credentialsSecret: tockmox-chats-export-s3
```

| If | Also set, under `modelGateway.chatsExport` |
|---|---|
| The store is on your own network | `destination.cidrs`, with its address, such as `["192.0.2.10/32"]`. Without it the job may reach the internet only |
| Its certificate comes from a private CA | `destination.caSecret`, a Secret in `tockmox-ai` with `ca.crt` |
| The store has its own region name | `destination.region` |
| You cannot use an age key, and the store encrypts what it holds | `encryption.destinationIsEncrypted: true` in place of the key. **Nothing checks that this is true.** Whoever can read the bucket can then read the chats |

With neither a key nor that statement, the AI layer does not render.

**The job needs the Tockmox UI image of 0.9.1 or later,** which has the `age` program. If
`tockmoxUi.image` names your own build, build it again first. With an older image the copy in
the cluster is still made, and the job fails and says that there is no `age`.

**4. Run it once now.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
JOB="tockmox-chats-export-$(date +%s)"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai create job "$JOB" --from=cronjob/tockmox-chats-export
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai wait "job/$JOB" --for=condition=Complete --timeout=30m
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai logs "job/$JOB" --all-containers
```

**Success condition:** the last line starts with `export: offsite:` and ends with `are stored
and read back the same`. The bucket has two new objects under `chats/`: `chats-<time>.tar.gz.age` and
`chats-<time>.manifest.json`.

**5. Decide how long bundles stay.** The job never deletes or replaces anything there, so that
a stolen key cannot delete your copies either. Set a lifecycle rule on the bucket that removes objects under
`chats/` after, for example, 30 days, and do not give the job's key the right to delete.

**6. Open one, and do it again every few months.** Download the newest pair with the tool
you use for that store. **YOU SUPPLY:** the time in the two file names. Run this from a
checkout of Tockmox at your version.

**WORKSTATION**

```bash
export STAMP=YOUR_BUNDLE_TIME
python3 install/restore-chats.py --check --identity "$HOME/keys/chats-export.agekey" \
  --bundle "chats-$STAMP.tar.gz.age" --manifest "chats-$STAMP.manifest.json"
```

**Success condition:** `the bundle is whole`, with a number of chats you believe. It
changes nothing. The weekly check in the cluster cannot do this for you, because your private
key is not there.

**The alerts are the same two.** The nightly job succeeds only when both copies are stored, so
`TockmoxChatsExportOverdue` also fires when only this one fails.

#### Restore the chats from a bundle

**Use this when** the console's volume is lost, or on a new cluster. For a bundle of the
shipped store, leave out `--identity` and give the two file names you fetched. The console must be
running, at the version the bundle names or a later one. **Its present chats are replaced**
in step 2, and kept beside the restored ones until you delete them.

**1. Put the files on the console's volume.** It asks for the context's name first, and
replaces no file.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
export STAMP=YOUR_BUNDLE_TIME
python3 install/restore-chats.py --context "$KUBE_CONTEXT" --identity "$HOME/keys/chats-export.agekey" \
  --bundle "chats-$STAMP.tar.gz.age" --manifest "chats-$STAMP.manifest.json"
```

**Success condition:** it says how many files it placed, and prints a `copyAppData` block.

**2. Commit that block,** and go on with step 3 of
[restore the console's database](#restore-the-consoles-database).

**Success condition:** a person who had an account signs in and opens a chat you know.

**What you lose:** everything written since the bundle was made.

**Run on a single-node test cluster, 2026-12-27:** the backup, the weekly check with a good and a
damaged bundle, its alert, and the copy off the cluster with a stand-in store over `http`. The
`age` program was added by hand, because the image of that day had none. **Not yet run on a
cluster:** putting a bundle back into a console, and a store over `https`. On every change, all
of it runs against a real SQLite file, the real `age` and a stand-in store.

### Copy the databases off the cluster

**Optional.** You get last night's copy of the gateway's keys, teams and spend, and of
Authentik's people, groups and sign-in settings, outside the cluster. From 0.9.1. It uses
the store and the encryption of the [copy of the chats](#copy-the-chats-off-the-cluster),
so do steps 1 and 2 there first, and set `destination` and `encryption` from its step 3.

**Why a second copy, when section 3 already backs both up.** Those backups go to the store
inside this cluster unless you moved it. They bring back a whole database server, on the
same major version of PostgreSQL, to any minute. This one is a dump: one encrypted file for
each database, which goes into a new database beside the one in use. You lose up to a day.
If you have an S3 store outside the cluster and want the minutes too, point section 3 at it.

**The job can read and not write.** CloudNativePG keeps a role `tockmox_export` for it,
which reads every table. It cannot change a row, and cannot run anything in a database's pod.

**1. Make its passwords.** **YOU SUPPLY:** the path of your site repository.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
export SITE_REPO=YOUR_SITE_REPO_PATH
tools/mint-secrets.sh --context "$KUBE_CONTEXT" --only dbexport --out "$SITE_REPO/secrets"
```

**Success condition:** `MINTED (3)`.

**2. Turn it on.** Commit both files together with the three sealed files.

```yaml
# SITE REPO: site/values/ai.yaml ... merge into the blocks you have
modelGateway:
  databasesExport:
    enabled: true
```

```yaml
# SITE REPO: site/values/identity.yaml ... merge into the blocks you have
identity:
  database:
    exportRole:
      enabled: true
```

| If | Set in `site/values/ai.yaml`, under `modelGateway.databasesExport` |
|---|---|
| Authentik is off, or its database is not on CloudNativePG | `signIn.enabled: false`, and leave `identity.yaml` alone |
| You renamed Authentik's database or its Cluster | `signIn.database`, `signIn.cluster` |
| A server runs a newer major version than PostgreSQL 18 | `imageName`, an image at least as new |

**3. Run it once now.**

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
JOB="databases-export-$(date +%s)"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai create job "$JOB" --from=cronjob/tockmox-databases-export
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai wait "job/$JOB" --for=condition=Complete --timeout=30m
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai logs "job/$JOB" --all-containers
```

**Success condition:** the log says `gateway: copied` and `signin: copied`. The bucket has
two new pairs under `databases/`: `gateway-<time>` and `signin-<time>`, each a bundle and
its manifest.

**4. Open one.** Download a pair. **YOU SUPPLY:** the time in its file names. Do the same
for `signin`, and again every few months.

**WORKSTATION**

```bash
export STAMP=YOUR_BUNDLE_TIME
python3 install/restore-databases.py --check --identity "$HOME/keys/chats-export.agekey" \
  --bundle "gateway-$STAMP.tar.gz.age" --manifest "gateway-$STAMP.manifest.json"
```

**Success condition:** `the bundle is whole`, with a number of keys or accounts you believe.

**When one database cannot be copied,** the other still is, and the job counts as failed.
`TockmoxDatabasesExportOverdue` fires once no run has succeeded for 30 hours. Each bundle
holds at most 4900 MiB. Above that the job stops for that database.

**Turning it off** stops the job and closes its way in. The role stays in the database,
unable to write, until you drop it: `DROP ROLE tockmox_export;`.

### Restore a whole site from an export

**Use this when** the cluster is gone and you hold four things: the sealing-key backup or
the recovery kit, your site repository or its off-site copy, the newest bundles of
`gateway`, `signin` and `chats`, and the private age key that opens them. **What you lose:**
everything written since the bundles were made.

**The order matters, and each step needs the one before it:**

| Step | Why it is here |
|---|---|
| 1. The sealing key | Without it no sealed Secret opens. The databases need those Secrets too: the gateway encrypts the credentials it stores with its master key, and Authentik signs with its secret key |
| 2. The site repository | It brings every setting back, **and the gateway's model list**, which is `litellm.proxy_config.model_list` in `site/values/ai.yaml`. The models themselves are on your model hosts |
| 3. The applications, started once and empty | They create the database servers and the roles that own the data |
| 4. The databases, then the chats | Each goes beside what is in use |
| 5. One commit | It switches all three over |
| 6. The console's own key | The one made in step 3 is not in the restored database |

**1 and 2. Bring the site up without its data.** Follow
[rebuild a lost cluster](../administration/site-forge-recovery.md#rebuild-a-lost-cluster)
if your site was on the built-in forge, or [restore a site at a second
location](second-site-dr.md) if it was on your own. Leave database recovery **off** for a
database whose archive was in the lost cluster. **Before the first sync, pause both
exports** in the copy of the site, so that tonight's run does not store an empty site as
your newest bundle:

```yaml
# SITE REPO: site/values/ai.yaml ... merge into the blocks you have
modelGateway:
  chatsExport:
    suspend: true
  databasesExport:
    suspend: true
```

`TockmoxChatsExportOverdue` and `TockmoxDatabasesExportOverdue` fire after 30 hours of that.
They are right to: step 5 turns the exports on again.

**3. Wait until `tockmox-ai` and `tockmox-identity` are `Healthy`.** Do not hand the site to
people yet: what they write now is left behind in step 5.

**4. Restore beside what is in use.** **YOU SUPPLY:** the time in each pair of file names.
Each command asks for the context's name first.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
export GATEWAY_STAMP=YOUR_GATEWAY_BUNDLE_TIME
export SIGNIN_STAMP=YOUR_SIGNIN_BUNDLE_TIME
export CHATS_STAMP=YOUR_CHATS_BUNDLE_TIME
export AGE_KEY="$HOME/keys/chats-export.agekey"
python3 install/restore-databases.py --context "$KUBE_CONTEXT" --identity "$AGE_KEY" \
  --bundle "gateway-$GATEWAY_STAMP.tar.gz.age" --manifest "gateway-$GATEWAY_STAMP.manifest.json"
python3 install/restore-databases.py --context "$KUBE_CONTEXT" --identity "$AGE_KEY" \
  --bundle "signin-$SIGNIN_STAMP.tar.gz.age" --manifest "signin-$SIGNIN_STAMP.manifest.json"
python3 install/restore-chats.py --context "$KUBE_CONTEXT" --identity "$AGE_KEY" \
  --bundle "chats-$CHATS_STAMP.tar.gz.age" --manifest "chats-$CHATS_STAMP.manifest.json"
```

**Success condition:** the first two say `every row count equal`, the third how many files
it placed, and each prints a block of values. **If one stops,** it says why and removes what
it made. Nothing in use has changed.

**5. Commit the three blocks together,** and take the two `suspend: true` lines out in the
same commit. When it is applied, each application starts on its restored data.

**Success condition:** a person of the old site signs in, and opens a chat you know.

**6. Give the console a key again.** Its key was made before the restore. Delete the Job
that makes it, and let ArgoCD make the Job again:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you begin}"
kubectl --context "$KUBE_CONTEXT" -n tockmox-ai delete job -l app.kubernetes.io/name=tockmox-gateway-key
```

**Success condition:** after `tockmox-ai` has synced, the console lists its models and
answers. A gateway key from the old site is accepted too.

**7. Finish.** Take the `copyAppData` block out again, as in
[restore the console's database](#restore-the-consoles-database). Run both exports once by
hand, and open the new bundles. Keep the empty databases, `litellm` and `authentik`, until
you are sure.

**To go back,** revert the commit of step 5. The applications return to the databases they
had. **For Authentik's database, keep the name you committed** in both files: the export
stops when Authentik is on another database than the one it is told to copy.

**Run on a single-node test cluster, 2026-12-27:** the export of both databases and the restore of
each into a new database, with every table's row count equal. **Not yet run on a cluster:** the
gateway and Authentik starting on a restored database, and the order above from one site to
another. On every change, the export and the restore run between two real PostgreSQL servers. `tests/site-restore/prove.sh` is the proof between two real
clusters: it compares the accounts, the chats and the keys of both.

## 7. The whole-cluster story, in one place

Everything above protects data inside a cluster that still exists. Losing the
cluster itself ... the node dies, the disk dies, the VM host eats it ... is a
different failure, and Tockmox's answer is assembled from five planes:

| Plane | Protected by | Where it must live |
|---|---|---|
| Cluster configuration | **your site repo.** GitOps is the manifest backup: every Tockmox resource is reconstructed by pointing ArgoCD back at it. There is nothing to export | your git remote, off this machine |
| Secrets | the SealedSecrets in that repo plus **the controller key backup** | key backup off this machine, per [secrets](../administration/secrets.md#back-up-the-controller-key-now); the procedure and its restore drill are [escrow the sealed-secrets key](sealed-secrets-key-escrow.md) |
| Databases | CNPG plus Barman to S3 (this page) | an S3 endpoint ... off this machine the moment you have one |
| Volumes | Longhorn backups to a BackupTarget | same |
| The substrate | **your Kubernetes distribution's own state backup**, which is outside Tockmox. On k3s that is etcd snapshots: `etcd-snapshot-schedule-cron` plus `etcd-s3` to an endpoint | **off this cluster, without exception** |

**The circular dependency to refuse.** The shipped Garage runs IN the cluster,
so pointing the substrate row at it means the backup of the cluster dies with
the cluster. A NAS, another machine's MinIO or Garage, or a directory an
off-cluster cron rsyncs are all fine answers; the shipped Garage is not. The
full reasoning is
[storage § the shipped object store](../administration/storage.md#the-shipped-object-store-and-what-one-copy-covers).

### Longhorn backups into the shipped Garage are circular

The chart's own Garage stores its data on a Longhorn volume, in the same
cluster. Backing Longhorn up into it therefore does not survive losing the
cluster, or losing Longhorn itself: the backups go down with the thing they
protect. That is fine for an evaluation install and it is not fine for data you
care about. Point Longhorn at an off-cluster target.

NFS is the recommended choice, because it needs no credentials and a NAS is the
usual thing a site already has. In your site values:

```yaml
longhorn:
  defaultBackupStore:
    backupTarget: nfs://nas.int.example.com:/volume1/longhorn-backup
```

An external S3 works too: set `backupTarget: s3://BUCKET@REGION/longhorn` and
`backupTargetCredentialSecret` to a Secret you create in the Longhorn namespace
holding `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and, for a non-AWS endpoint,
`AWS_ENDPOINTS`. When `backupTarget` is set the Garage bootstrap Job does not
render its Longhorn step at all, so it cannot contest your choice.
`garage.bootstrap.wireLonghornBackupTarget: false` skips that step without
naming a target.

Two things this page does not prove. Longhorn reads `defaultBackupStore` when it
creates the default BackupTarget, so treat it as a fresh-install setting: on a
cluster that already has a target, change it in the Longhorn UI or by patching
the `default` BackupTarget. And the NFS and external-S3 routes have been
rendered, not restored from; only the render of the wiring is checked.

**Restore order, when the worst happens.** Each step depends on the one before
it, which is why this is a list and not a table. The commands are on the page for your
kind of repository: [if the whole cluster is gone](#if-the-whole-cluster-is-gone).

1. Rebuild the node and the Kubernetes distribution, or restore its etcd
   snapshot if you kept one and want the cluster's exact prior state.
2. Install ArgoCD. **Restore the sealing key before the sealed-secrets controller
   first starts** ... a controller that generates its own key first makes every sealed
   secret in your repository unreadable.
3. **First turn on database recovery in the site repository, or in the copy you rebuild
   from.** Databases start empty unless recovery is set before `bootstrap/root.yaml` is
   applied. Then bring back the built-in forge, or give ArgoCD its repository
   credentials, and apply the site repo's `bootstrap/root.yaml` and your sealed secrets.
4. Databases: each CNPG cluster bootstraps from its object store. Read your data back.
5. Volumes: restore from the Longhorn BackupTarget where one was configured.

**Rehearse step 4 before you need step 1.** [§ 5](#5-restore-the-part-everyone-skips-until-it-matters--required)
is the rehearsal.

**To run this order at another location,** with the decisions it leaves open
filled in (what the second site's values are, how the databases are told to
recover, what to do about the volumes), see
[restore a site at a second location](second-site-dr.md).

**One more thing lives only in the cluster: the chart's own CA key.** It is not in
any of the five planes above, so a rebuilt cluster mints a new CA and every
machine that trusted the old one must trust the new. A CA you supply and seal
into the site repository rides the secrets plane instead
([bring your own CA](../administration/bring-your-own-ca.md)).

### Rotating the shipped store's keys

The platform layer's bootstrap Job mints two Garage keys: `tockmox-backups`
(read and write on the backup bucket, in `tockmox-garage-credentials`) and, with
the drill register on, `tockmox-drill-register` (read and write on the register
bucket, in `tockmox-drill-register-credentials`). To rotate one, delete its Secret
in the platform namespace and sync the platform layer. The Job, in this order:

1. deletes every Garage key of that name, so the old key stops working before the
   new one exists;
2. mints a new key and writes the Secret;
3. grants the new key read and write on its bucket;
4. updates each copy of the Secret (in the namespaces listed in
   `garage.credentialsNamespaces`, the drill namespaces, and Longhorn's
   `tockmox-longhorn-backup`) to the new key.

Between step 1 and step 4, a backup or drill that starts fails with an access
error and succeeds on its next run. Every run of the Job also deletes any key of
those two names that the Secret does not hold, so a run that died between
minting a key and writing the Secret leaves nothing with access to a bucket.
Delete only the Secret in the platform namespace: a copy is brought to its source
on every run, and deleting a copy alone changes nothing.

### Adopting an existing Garage

If you point the platform layer at a Garage metadata volume that another install wrote, check which metadata
engine wrote it first. Garage does not record its engine in the data. This chart runs `db_engine = "sqlite"`
by default (`garage.dbEngine`), while upstream Garage defaulted to LMDB for a long time, so most existing stores
are LMDB. Started on an LMDB directory, a sqlite Garage opens an empty database beside the real one: the
bootstrap then creates fresh buckets and keys, every check reports success, and your objects are unreachable.

The Garage pod runs an engine guard before Garage starts and refuses that combination with a message naming
both ways out:

- keep LMDB: set `garage.dbEngine: lmdb` in your platform values, or
- convert once, with Garage stopped, from a pod that mounts the metadata volume:
  `garage convert-db -a lmdb -i <meta>/db.lmdb -b sqlite -o <meta>/db.sqlite`
  (Garage v2 takes only these short flags). Keep `db.lmdb` until the converted store has served a backup.

Changing `garage.dbEngine` on a store that already holds data is that same conversion, not a setting.

Upgrading to a release with the guard restarts the Garage pod once, because the pod gains the init container; the config checksum is unchanged at the default engine.

## What is not certified here

![Recovery evidence, row by row. Model-gateway database: backed up by default from 0.7.1, restored on 2026-08-19 and in production on 2026-10-01, drilled weekly. Longhorn volumes, including the chat console's: backed up to the BackupTarget, restored in production on 2026-10-01 and on a lab on 2026-10-10, no scheduled drill. Authentik's bundled Postgres: nightly dump, restored on a lab on 2026-10-10 with a login after, no scheduled drill. Sealed-secrets controller key: exported by you, restored onto a fresh controller on a lab on 2026-10-04, its drill not yet run. The whole cluster: never rebuilt and restored as one exercise.](../diagrams/rendered/recovery-evidence.svg)

The list below is the text equivalent, with the detail of each run; the
sealed-secrets row comes from
[escrow the sealed-secrets key](sealed-secrets-key-escrow.md#what-is-not-certified-here).

The dated results on this page are measurements of specific runs, not of this
page:

- **2026-08-15**, `tockmox-ai`: the destroy-and-restore drill in
  [the drill record](#a-drill-that-actually-destroyed-something), against a purpose-made
  drill database.
- **2026-08-15**: the shipped object store's own end-to-end verification
  (layout, bucket, key, S3 PUT and GET), recorded in
  [storage](../administration/storage.md#the-shipped-object-store-and-what-one-copy-covers).
- **2026-08-19**: the clean-install path, executed end to end.
- **2026-08-19**, the overnight rehearsal on the maintainer's lab: a base
  backup taken and the store's objects copied aside; the nine Tockmox layers
  torn down to bare k3s, ArgoCD and sealed-secrets; reinstalled from
  `bootstrap/root.yaml` with the operator Secrets re-applied; the LiteLLM
  database bootstrapped from the preserved store into a **second** CNPG
  cluster beside the live one and checked against anchors recorded before
  the teardown (row counts, newest key alias, 77 tables); then the shipped
  drill passing on the rebuilt system. That is steps 3 and 4 of the restore
  order, back to back, for one database.
- **2026-10-01**, the maintainer's production homelab, during its migration
  onto the `v0.7.0` chart (rehearsed beforehand on throwaway clusters): every
  Longhorn volume backed up to an off-cluster NFS BackupTarget, the Tockmox
  layers installed from the site repository, and **all 19 volumes restored
  from those backups** under their original claim names through the shipped
  `longhorn-backup` VolumeSnapshotClass, at three replicas, in about 34
  minutes. Every volume in the hash scope (nine of them, chosen before the
  window) read back with an identical whole-tree hash before any workload
  started. Restore drills then passed on the new install for the model
  gateway's database, the chat console's volume and the object store's
  metadata volume. That is step 5 of the restore order, for every volume, on
  a six-node cluster in daily use.
- **2026-10-10**, the maintainer's single-node lab, two drills:
  - **Authentik's `pg_dump`.** The shipped backup CronJob was run once by
    hand (`authentik-db/authentik-sat.sql.gz`, 4,765,419 bytes, local and
    remote byte counts equal). The dump was fetched into a fresh PostgreSQL 17
    with an empty `authentik` database and restored with the command in
    [§ 6](#6-what-else-wants-backing-up) exactly as printed: 2,300 lines of
    `psql` output, no `ERROR`, 230 tables, the six users the live instance
    held. A second Authentik server of the same image and secret key, pointed
    at that database, came up ready; a user created on the live instance
    before the dump then signed in through the default authentication flow's
    API (identification, then password) and `GET /api/v3/core/users/me/`
    answered with that user. The same sign-in with a wrong password was
    refused. The live instance was not touched beyond that one user, deleted
    afterwards.
  - **A Longhorn volume from a VolumeSnapshot.** 64 MiB of random data plus
    200 small files written to a `longhorn` claim; a VolumeSnapshot through
    the shipped `longhorn-backup` class (Longhorn backup `Completed`, in the
    shipped store); the claim, its PV and the Longhorn volume deleted; a new
    claim with the VolumeSnapshot as its `dataSource`. The restored volume
    read back 201 files whose combined `sha256sum` matched the original's.
    The shipped store is the circular one
    ([below](#longhorn-backups-into-the-shipped-garage-are-circular)), so this
    proves the restore path, not survival of the cluster.

**The full sequence 1-through-5 in [§ 7](#7-the-whole-cluster-story-in-one-place)
has never been rehearsed as one exercise.** The 2026-08-19 run did not rebuild
the node or the Kubernetes distribution (step 1), did not reinstall
sealed-secrets or restore its key into a fresh controller (step 2 ... the
controller never left), restored one database rather than every CNPG cluster
(step 4), and touched no volume (step 5). The 2026-10-01 production
migration has since run step 5 for every volume, but it did not rebuild a node
or restore the sealed-secrets key into a fresh controller either. The run of
2026-12-23 did steps 1, 2 and 4 on a new machine, for a site on the built-in
forge, but it restored no volume. The 0.5.0 release notes describe the
2026-08-19 run as "total cluster loss, reinstall, restore"; the loss was the Tockmox
layers, not the cluster, and the correction is in the changelog. The sequence
is assembled from parts that were each run separately, which is a weaker
claim, and this page will say otherwise only when it has been run rather than
described.

**The register writer has not yet written a row on a cluster.** The drill's
register moved to the object store in 0.9.0. The writer is run by the repository's
gates against a stand-in S3 that verifies SigV4 as Garage does, and was run once
against a real Garage v2.4.1 release binary on 2026-10-29, with the rendered
bootstrap script and both rendered drill scripts (the restore itself stubbed): the
bootstrap created the bucket and key and was a no-op on its second run, the
register key could not write the backup bucket and the backup key could not write
the register, each drill recorded a PASS and a FAIL row that were read back and
checksummed, and a bad key, a wrong signing region, an empty REGION, a missing
bucket, an unreachable store and an object changed between the write and the read
each ended the run non-zero with the reason in the log. No scheduled drill
has yet written its row to the Garage of a running cluster, so the bucket and key
the bootstrap Job creates, the Secret copy into the two drill namespaces and the
drill pod's route to Garage are proved to render and not yet to work. **The
register is as durable as the backups it describes**: the shipped Garage is in the
cluster and its volume rides the same Longhorn backups, so losing the cluster
loses the register unless Garage's data has left it
([storage](../administration/storage.md#the-shipped-object-store-and-what-one-copy-covers)).
Copying rows somewhere else, into version control for example, is a site's own
job and is not done by the drill.

**The identity database on CNPG (0.9.0) was restored once,** on 2026-12-23, on a test
cluster: every account came back, and a user signed in with her old password. Its
Cluster, ObjectStore, ScheduledBackup, drill and alerts are proved to render,
and the drill's script is run against a stub `kubectl` by
`tools/check-notify-and-drill.sh`, by the repository's gates. No scheduled drill
of it has been seen to pass on a cluster. A fresh install's first week should
show a PASS row in the register above; until one does, treat its backups as
configured, not proven. Moving an existing install's bundled database onto it
is written in
[upgrade](../deployment/upgrade.md#move-authentiks-database-to-cloudnativepg)
and is not proven either.

The Authentik `pg_dump` restore in [§ 6](#6-what-else-wants-backing-up) has
one drill behind it, the 2026-10-10 run above, on a lab whose Authentik held
six users; the production homelab still does not exercise it, because that
site runs Authentik's database on its own CloudNativePG cluster rather than
the bundled Postgres. The Longhorn BackupTarget restore path is the 2026-10-01
and 2026-10-10 measurements above, both through the snapshot-class route rather
than Longhorn's own `fromBackup` field.

Documented procedures are verified by running them, not by reviewing them. The
[testing standard](../testing-standard.md) says which paths are covered.

## History and corrections

Backup pieces have shipped since **0.5.0 (2026-08-19)**.

Values and defaults read from `charts/tockmox-ai/values.yaml` and
`charts/tockmox-platform/values.yaml` at the 0.6.0 tree on 2026-09-01.

**From 0.7.1 the model gateway's database backs up by default**, to the Garage
in the platform layer, because `modelGateway.database.backup.enabled` follows the
`dataProtection` capability. Through 0.7.0 it was `false` and a fresh install had
the whole mechanism present and backed nothing up. The default assumes the
platform layer's Garage and Barman plugin are on and its bootstrap has copied
the credentials into `tockmox-ai`; if you declined the capability or set the
key to `false`, the chart renders the alert `TockmoxModelGatewayDatabaseUnbacked`
for as long as the database has no backup. Still true on any version: a green
backup proves nothing until you have restored one (the drill below).

### A drill that actually destroyed something

Restoring beside a healthy original proves the mechanism but leaves one
question open: was the data read from the object store, or from something still
on the cluster? Run on 2026-08-15 in `tockmox-ai`, with the source cluster
**deleted** in between:

| Time (UTC) | What happened |
|---|---|
| 03:18:21 | a known row written to a drill database, then `pg_switch_wal()` |
| 03:18:47 | `Backup` reached `phase: completed`, `backupId 20260815T031836` |
| 03:19:03 | the entire source `Cluster` deleted, not just its data |
| 03:19:37 | a new `Cluster` bootstrapped from the store: `restore command execution completed without errors` |
| 03:19:5x | the row present in the restored cluster, original timestamp intact |

Garage held 7.0 MB across 7 objects at the end.

Two things that drill is worth repeating for. `pg_switch_wal()` before the
backup is not decoration ... a row committed seconds earlier lives in a WAL
segment that has not been archived yet, and a restore that silently misses it
is the failure mode you least want to discover during an incident. And deleting
the source is the only version of this test that cannot pass for the wrong
reason.

**Scope of that claim:** one drill database in one namespace on 2026-08-15. It
was **not** run against the model gateway's own data, and it is not a claim
about your database. Run it yourself once.

## Next

- [Storage](../administration/storage.md#the-shipped-object-store-and-what-one-copy-covers)
  ... what one copy covers, and the circular dependency to refuse
- [Monitoring](monitoring.md#why-the-restore-drill-is-itself-alerted-on)
  ... the alerts that watch the drill
- [Secrets](../administration/secrets.md#back-up-the-controller-key-now)
  ... the one backup that cannot be regenerated
- [Uninstalling](uninstall.md) ... what to take with you before you tear
  anything down

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
