# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning is [semantic](https://semver.org/spec/v2.0.0.html).

Breaking changes come first in their release, in their own section, each with
the action required beneath it. Entries are bullets: what changed and what it
costs you, with the reasoning in the documentation rather than here.

## [Unreleased]

### Added

- The installer writes each application's site file into `apps/`, switched off, so none needs copying by hand. A file the site already has is never changed.
- **tockmox-ai-node can run oMLX (experimental).** An `omlx` endpoint on an enrolled Mac now
  gets a pinned, hash-locked install of oMLX 0.8.9, one service per instance behind a guard that
  serves only its own model, health checks and the engine watch. It costs a source build on the
  node, disk for a per-instance prompt cache, and no per-request metrics. Nothing has run on a
  Mac yet (docs/administration/ai-nodes.md, "oMLX").

- **Each oMLX instance can have a memory ceiling of its own.** `engines.omlx.worstCaseGiB.<endpoint>` in
  `ai-node.yaml` is now the ceiling oMLX runs that instance with, in place of the shared `memoryGuardGiB`,
  so a small model can run beside a large one. **If you already set it for an oMLX endpoint,** that instance
  restarts once with the stated number (docs/administration/ai-nodes.md, "oMLX").

- **A swap window: a big candidate model runs in the place of a live one for a few hours at
  night, and the live one comes back by itself (experimental).** You book it in git, in
  `ai-nodes/<id>/window.yaml`; the node opens and closes it by its own clock and takes no
  command from outside. The engine a window stops answers nobody while it is open. A node with
  no `swap` block in `ai-node.yaml` never swaps. Pin a toolkit release that has it before you
  add the block, and rehearse it once: nothing has run on a Mac yet
  (docs/administration/ai-nodes.md, "Swap windows").

- **The eval runner and the model pull requests know swap windows.** On a node that swaps, the runner
  measures the live model before the window, tests the candidate inside it, and gives no verdict when the
  window closes early. A model pull request now also carries `desired.yaml`, and `window.yaml` for a
  candidate that needs a window. **For the operator:** run the watcher, the health watch and the runner
  from the same Tockmox UI build (docs/administration/model-lifecycle.md, "Nodes that swap").

- **Vaultwarden, a password manager, as an application, off by default.** It works with the Bitwarden apps. Sign-in
  goes through the identity provider, nobody can sign up without an invitation, and the admin page is off. With
  backups, a restore rehearsal and two alerts. It is new: read the note at the top of apps/vaultwarden/README.md first.

- **Tandoor, the first application Tockmox ships, off by default.** Recipes, meal plans and shopping lists,
  with sign-in, a database, backups of the recipes and the photos, a restore rehearsal and two alerts. You turn it
  on with one file in your site repository. It is new: read the note at
  the top of apps/tandoor/README.md first.

- **A board for the AI gateway's traffic and spend.** The observability chart
  ships `charts/tockmox-observability/dashboards/ai-gateway.json`, a Grafana board
  titled "Tockmox / AI Gateway and Spend". It shows the gateway's golden signals,
  errors, latency, request rate and error share, spend over the last 24 hours,
  spend by model and by key over seven days, spend per day by model, and key
  budgets. **For the operator:** open it in Grafana to see the gateway's traffic
  and cost in one place.

- **A security posture page.** `docs/operations/security-posture.md` lists six
  controls: the CIS benchmark run with kube-bench, the NSA/CISA hardening guidance,
  Pod Security restricted, the OpenSSF Scorecard, the SLSA level and an image scan
  summary. Each control has a status (`PASS`, `FAIL` or `NOT MEASURED`) and a
  reason. Today the page records one `FAIL`, from the kube-bench host run, and five
  controls that are not measured. **For the operator:** the page is a record of what
  has been measured, not a score. A control marked not measured has no run behind it
  yet.

- **Developer pages for people who write apps for a site.** `docs/developers/` says
  how an app developer pushes an app to a repository, and what the platform does and
  does not let that app do. It has an index and three pages: the user organisation,
  pushing an app, and what the project refuses. **The user organisation and the user
  project are planned for 0.10.0 and are not built.** On 0.9.0 a site administrator
  adds applications, as `docs/administration/adding-an-application.md` says.

- **The policy gate counts the requests it serves.** The gate exports
  `tockmox_gate_served_total`, which counts the requests it lets through, by request
  class, endpoint tier and outcome, in shadow and enforce mode alike. A refused
  request is not counted. **For the operator:** the counter shows the traffic the gate
  passed. It does not show how many requests were refused.

- **`tools/mirror-images.sh --missing-only` copies only what the mirror lacks.** With
  the flag, the script asks the mirror first. A destination that already holds an
  entry, at its recorded digest where one is recorded, is left alone without reading
  the source. The flag is off by default. **For the operator:** a re-run after a
  partial copy reads less from the source. A run without the flag is unchanged.

### Changed

- **The model gateway's database sends TCP keepalives by default.** The values in
  `charts/tockmox-ai/values.yaml` set three Postgres parameters, and
  `charts/tockmox-ai/templates/litellm-db.yaml` passes them to the database
  cluster: `tcp_keepalives_idle` 300, `tcp_keepalives_interval` 30 and
  `tcp_keepalives_count` 3. An idle connection sends probes after 300 seconds, not
  the operating system's 7200, so a NAT or conntrack entry between the gateway and
  its database does not expire under it. **For the operator:** nothing to do. Override
  one key and the other two keep their values. Set `parameters: null` to render no
  block at all.

### Fixed

- **The backup store no longer fills by itself.** In 0.9.1 and earlier, backups of the model
  gateway's database were never deleted, so the shipped store (10 GiB) filled with time. A full
  store takes no new backup, and the databases can then run out of disk and stop. These backups
  now stay 14 days. **The upgrade deletes the older ones for good, also in a store of your own** if
  you named it in `modelGateway.database.backup.objectStore`. A store that you named in
  `objectStoreName` is not touched. **Action:** none for most sites. **If you kept long backups on
  purpose,** set `modelGateway.database.backup.objectStore.retentionPolicy` in the same change as
  the new version, for example to `365d`. An empty value keeps every backup. On 0.9.1 and earlier,
  one command sets the limit (docs/operations/backup-restore.md, "Keep the store from filling").
  This change does not repair a site whose databases have already stopped.
- **Going back from 0.9.1 to 0.9.0 was tested on one node.** What was there before the upgrade was
  still there, and so was what was written on 0.9.1. Going back from this release was not part of
  that test (docs/deployment/upgrade.md, "Roll back").
- **The Git server commands no longer stop at the start of their connection on a busy machine.**
  `bootstrap-forge`, `move-forge` and `move-in-forge` could end with only
  `sed: can't read ... pf.log`, because they read a file a moment before it existed. If you saw
  that message, run the same command again: it goes on.

## [0.9.1] ... 2026-12-29

An easier first install, with a page in your browser. Backups of your chats, and a copy of
them elsewhere that only you can open. Clearer messages, and fixes to 0.9.0.

### What taking this patch costs

- **Hand actions:** none beyond the nine `targetRevision` pins for most sites. A site that repaired
  or rebuilt its built-in Git server on 0.9.0 runs `bootstrap-forge` once more afterwards. A site
  that names a version of Authentik in its settings leaves it alone in this step.
- **What starts by itself:** the nightly backup of the chats, where backups are on. It can use up
  to 3.5 GiB of the store (docs/deployment/upgrade.md, "From 0.9.0 to 0.9.1, do these").
- **What stops for a moment:** the object store restarts once, and does not answer while it does.
- **Rollback:** no application that changes its own database gets a new version. Going back from
  0.9.1 to 0.9.0 was not run for this release, neither by the revision nor from a full backup.
  The safe way back is a full backup that you take before the upgrade
  (docs/deployment/upgrade.md, "Roll back").
- **Images:** three references in `images.txt` move, listed under Component versions; the count
  stays at 62, and the SBOM changes in those versions and the Tockmox version it names.
- **Contract:** no `stable` values key moved, and no immutable field differs between the 0.9.0
  and 0.9.1 renders.
- **Air-gap:** a disconnected install was skipped for this release. The last one ran on 2026-11-25.

### Added

- **You can choose which alerts reach your phone.** Each alert is `page`, `digest` or
  `silent`, from its severity or from a `tier` label on its rule. All three are sent, as
  before; `notifications.bridge.sendTiers: [page]` sends only what is urgent. An alert
  that is held back still shows on Status and is counted
  (docs/operations/monitoring.md, "Choosing which alerts reach you").
- **Authentik's database is backed up before a new Authentik version starts.** A Job
  takes the backup, waits for it, and tries again if it fails. If none completes, the
  sync fails, nothing of the new version is applied, and sign-in keeps running as it is.
  It applies while that database is on CloudNativePG with its backups on. A first install
  passes straight through. `identity.database.upgradeBackup.enabled: false` turns it off
  (docs/deployment/upgrade.md).
- **Seven installer commands** replace blocks you pasted by hand: `install-argocd`,
  `add-model`, `write-node-sources`, `apply`, `test-dns`, `share-models`, `test-alert`.
  Each asks you to confirm the cluster before it writes. The hand steps still work.
- **A page in your browser for the first install.** `tockmox-kit ui` asks four questions
  and runs the installer's commands in order. It is new. A script has followed it from
  start to finish on single-node test clusters, and no person on a machine of their own yet.
- **A short way to install on one machine.** Two pages take you from a bare machine to
  a running Tockmox. The long pages stay, with every choice.
- **A guide to tracing.** Connect a tracing tool of your own to the model gateway.
  Diagrams are pictures on every page, and most commands in the documentation no longer
  put a key where other programs can see it.
- **Your chats are backed up every night.** Accounts, chats and uploaded files go to the same
  store as the databases, and 7 days stay. Every week the newest copy is restored and a known
  chat is read back. Alerts fire when a night is missed or a restore fails. It is on when
  backups are on, so **it starts on upgrade** and can use up to 3.5 GiB of the store;
  `modelGateway.chatsExport.enabled: false` turns it off. It has run on a
  single-node test cluster (docs/operations/backup-restore.md, "The nightly backup of the chats").
- **Your chats can also be copied off the cluster.** Name a bucket on another machine and an
  `age` public key, and the same job stores an encrypted copy there every night. Only your
  private key opens it: `install/restore-chats.py` checks a bundle and brings it back
  (docs/operations/backup-restore.md, "Copy the chats off the cluster").
- **The model gateway's and Authentik's databases can be copied off the cluster every
  night,** to the same store and with the same encryption as the chats. A role that can
  read and not write makes the copy. `install/restore-databases.py` checks a bundle, or
  loads it into a new database beside the one in use, and the switch is a commit. With the
  chats, the sealing key and the site repository, that brings a whole site back
  (docs/operations/backup-restore.md, "Restore a whole site from an export"). It is off by
  default. Both databases were restored this way on a single-node test cluster, and
  the applications ran on them.

### Changed

- **Garage is 2.6.0, from 2.5.0.** Its pod restarts once on the upgrade, and the object
  store does not answer while it does. Garage's admin port now also serves a web page.
  The page needs the admin token for everything it shows, and the network rules on that
  port are unchanged.
- **kube-bench is 0.17.0, from 0.16.0.** The weekly check is still off until you turn it
  on. Some checks in the default benchmark now ask for a manual look instead of passing
  or failing, so a report can differ from the last one on the same host
  (docs/operations/kube-bench.md).
- **The Tockmox UI, the install kit and the documentation site are built on newer
  packages.** Nothing to do.

### Fixed

- **Install guide: a host name of more than 63 characters.** k3s then never reached
  `Ready`. The preparation page now has a check for it, and gives the commands that install
  the workstation tools on Rocky Linux and openSUSE Leap, and refreshes the package list
  first on Debian and Ubuntu.
- **`mint-secrets.sh` with podman.** It names the registry of the ntfy image, and says why
  when the image does not run. Before, it could end without a message.
- **The built-in Git server holds changes your folder does not.** Publishing still refuses
  and pushes nothing. It now says how to get a current clone and run the command again.
- **A restore from a bucket with an older curl.** When the copy cannot be read, the message
  names the curl version you have, and `--restore-from file:PATH` as the way round.
- **A second repair of the built-in Git server keeps the change history.** A repair brings
  the older changes back as closed issues, and the nightly dump did not read those, so a
  second repair would have lost them. The dump now carries them. If you repaired or rebuilt
  with 0.9.0, run `bootstrap-forge` again before you repair a second time
  (docs/administration/site-forge-recovery.md, "What a rebuild can lose").
- **The console says things once, in plain words.** When a source is silent, Home and
  Status say so in one sentence and link to help. Status has no wave numbers, and a
  switch you left off reads Off.
- **Settings shows a reverted switch as it is.** After a revert to the default it could
  show the old value until the console restarted.
- **A key backup sealed with a passphrase works on a Mac.** Setting up or repairing the
  built-in Git server could stop there with `Illegal byte sequence`.
- **Moving Authentik's database to CloudNativePG could leave the identity layer
  `Degraded`, and its last sync could run out of tries.** The job that lists open
  applications ran on the new, still empty database and failed. That job, and the one behind
  the console's identity actions, no longer exist while Authentik is stopped
  (`authentik.server.replicas: 0`). The guide for the move has now been run on a test
  cluster. It also says what a second try needs: a new archive name, or the new
  database has no backups (docs/deployment/upgrade.md, "Move Authentik's database to
  CloudNativePG").
- **The Organization page says what each role's agent really did.** With a specialist
  host connected, a role's agent now shows when its specialists last ran, how that ended
  and whether the schedule or a person started it. Before, a connected agent ledger hid
  this and nearly every role read "Never run". The host's own schedules count as
  scheduled work, so a role that has one is no longer under "Not started". The shipped
  catalog names the specialists that are built now and gains the Data and Privacy
  Steward. **For the operator:** a role can now read Failing or Needs a look where it
  said nothing before. It needs no new setting and no new permission
  (docs/administration/platform-management.md, "How the page decides").
- **The first install is clearer about size, and about what to do without a cluster.** The
  installer page called every machine ready. It now warns when one is below the documented
  size, says what will go wrong, and lets you go on. Without a cluster it links the page
  that makes one, and names the file that page saves. The short and the long installation
  pages now install sealed-secrets chart 2.20.0, the version that the installer uses, and
  the short preparation page says where to get openSUSE MicroOS.
- **Sign-in to the console when the DNS server denies the IPv6 name.** Some DNS servers say
  "no such name" when asked for an IPv6 address of a name that exists, such as dnsmasq with
  `local=` on the domain above yours. The console then said "Sign-in is unavailable" for good,
  although every check was green. It now uses the IPv4 answer. `test-dns` names this when it
  sees it, and says what to change (docs/administration/external-integrations.md, "DNS").
- **A new install leaves no failed pods from the job that lists open applications.** It ran
  before sign-in had its database, and failed. It now waits quietly on a new install, for up
  to an hour (docs/administration/identity.md).
- **The installer page: four small things.** "Send a test alert" is still there after you close
  the browser on the way, as the page asks. A step no longer reads Done before it began. The
  list of models stays hidden when there is nothing to choose. And `tockmox-kit build` works
  from any folder of a clone.

### Component versions

Against 0.9.0, from the layers' `Chart.lock` files and `images.txt`.

- tockmox-common chart 0.9.0 -> 0.9.1 (Tockmox's shared chart, pinned in every layer)
- `garage` v2.5.0 -> v2.6.0
- `kube-bench` v0.16.0 -> v0.17.0
- Tockmox UI 0.9.0 -> 0.9.1
- Install kit: Alpine 3.24 -> 3.25 (it runs on your computer, not in the cluster)
- No other chart or image moved.

### How this release was tested

On single-node test clusters. Each line names the version it ran on.

- **Fresh install**, run by a machine from the install page with the built-in forge, on the
  last candidate, on 2026-12-28: 200 of 208 checks passed, none failed, and 8 failed as expected.
  Both databases were backed up and restored, faults that we planted raised their alerts, and
  the network rules held.
- **Upgrade from 0.9.0**, with data, on the last candidate, on 2026-12-28, on two machines. Every
  part was healthy, after 5 minutes on one machine and 6 on the other, 3 of them spent watching.
  40 checks passed and 1 failed on the first, 48 passed and none failed on the other. The eight
  checks that compare before and after passed on both: every part started on
  0.9.0, only the documented edits, every part healthy, the same people, chats, upload, key and
  5,001 rows in each of two databases, one default StorageClass, a sealed secret that still opens,
  no volume replaced, unchanged settings. The check that failed
  asks that no pod is in error: a job of the 0.9.0 installation had run too early and left two
  failed pods.
- **Backups**, on the last candidate, on 2026-12-28: a store over https, and a certificate of an
  unknown authority refused. The chats and both databases left the cluster encrypted and came
  back beside the live ones. Everything ran on the restored data, and again on the old data
  after a revert. The alert for a missed night went on and off, with a shorter limit.
- **The move of Authentik's database to CloudNativePG**, on the first candidate with this
  release's change to two templates, on 2026-12-28: accounts, passwords and groups were kept,
  a person signed in, and the way back worked.
- **The repair history of the built-in forge**, with the scripts on a real Forgejo 15.0.15: the
  dump after a repair held the three older changes, and a second repair brought them back.
- **The install page in the browser**, on the last candidate, on 2026-12-29: from opening the page
  to a console that says "Everything is running" in 11 minutes, with every part healthy and an
  answer in chat. A script did the clicking and typing in Chrome, on one virtual machine with
  Ubuntu 22.04, with a stand-in model. It created the administrator, and a script made the everyday
  account. All 39 checks passed.
- **Static checks** on the last candidate: 165 passed, 12 were skipped and none failed.

### Known issues

The known issues of 0.9.0 still stand, except the two that this release changes: the chats are
backed up now, and Settings shows a reverted switch as it is.

- **A site that repaired or rebuilt its built-in forge on 0.9.0** has to run
  `bootstrap-forge` once more before it repairs again
  (docs/administration/site-forge-recovery.md).
- **By default, your backups stay inside the cluster,** the chats included. If you lose the
  whole cluster, you lose them. Name a store on another machine
  (docs/operations/backup-restore.md).
- **Not run for this release:** a whole site brought back on a second cluster, a store with a
  publicly trusted certificate, `repair-forge` twice in a row as whole commands, more than one
  page of restored changes, an alert read on a phone, and the console action that moves a site to
  another Git server.
- **A disconnected install was skipped for this release.** The last one ran on 2026-11-25, on an
  earlier commit (docs/deployment/airgap.md).
- **The release tests run on one node.** They do not show how Tockmox behaves with several nodes
  or when a node fails.

## [0.9.0] ... 2026-12-27

### Breaking

- **Breaking: the Tockmox UI turns on when you upgrade, unless you turned it
  off.** The AI layer now defaults `tockmoxUi.enabled` to `true` and runs the
  image the project publishes for this release,
  `ghcr.io/tockmox/tockmox-ui:0.9.0`. A site that sets `tockmoxUi.enabled:
  false` keeps it off, and a site that names its own `tockmoxUi.image` keeps
  that image. **Action, for a site that never set the key:** before you move the
  revision, either add `tockmoxUi: {enabled: false}` to `site/values/ai.yaml`,
  or take it: mint its Secrets with
  `tools/mint-secrets.sh --context CTX --only tockmoxui` and set up its sign-in.
  Until the Secrets exist the UI's pod waits, and nothing else is affected. A
  disconnected site mirrors the image first
  (docs/deployment/upgrade.md, "The Tockmox UI turns on, on upgrade to 0.9.0").

- **Breaking: a Private AI you turned off on 0.8 is now really removed.** On 0.8.7 that
  switch did nothing while the Tockmox UI was off, and 0.9.0 turns the UI on. If the
  chats or the model gateway's database are still there and not protected, the AI layer
  stops before it deletes them, and prints the command that keeps them. It does not check
  volumes you added yourself. **Action, if Private AI is off in your site:** check
  whether anything is left. If you still use it or want to keep the chats, turn Private
  AI back on before you upgrade (docs/deployment/upgrade.md, "Private AI you turned off
  earlier: check before you upgrade").

- **Breaking: the installer's default is the built-in forge.** `site.forge` now
  defaults to `built-in`, in a config file that omits it and at the interactive
  prompt, and the install pages lead with that route: there is no repository to
  create, no placeholder to replace and no token to type; `bootstrap-forge`
  publishes the site after the credentials are sealed
  (docs/deployment/install.md, "Publish to the built-in forge"). The built-in
  forge is supported from this release, not experimental. A new page covers the
  off-site copy, the recovery kit, the rebuild, the forge repair and what a
  rebuild can lose (docs/administration/site-forge-recovery.md). Bringing your
  own forge is unchanged and stays supported (`site.forge: external`; install.md,
  "Bring your own forge"). **Action, for a site on your own forge:** add
  `forge: external` under `site:` in your `tockmox.yaml` before you run the
  installer again, or a regenerated site names the built-in forge instead of your
  repository. A site you do not regenerate is not affected. On the built-in
  forge `main` takes no direct push, so every page that says "commit and push"
  after install (day 2, upgrade and rollback, adding and removing an
  application, troubleshooting, kube-bench) now says to push a branch and open
  a pull request for an approver instead, and the forge page says how to clone
  the site from the forge to do it (docs/administration/site-forge.md,
  "Changing your site").

- **Breaking: the restore drill's register moved from a ConfigMap to the shipped
  object store, a drill that cannot record its row now fails, and old rows are
  not carried over.** The model-gateway drill (`tockmox-ai`) and the Authentik
  drill (`tockmox-identity`) now write one JSON object per run to a bucket of
  their own, `tockmox-drill-register` (`<database>/<time>-<PASS|FAIL>.json`),
  read it back and compare its checksum, through one writer shared from
  `tockmox-common`. A run whose row cannot be written or read back exits
  non-zero with the reason in the log and in the pod's termination message, so
  `TockmoxRestoreDrillFailed` fires instead of a PASS that left no record. The
  `tockmox-restore-drill-register` ConfigMap, the Role rules that patched it,
  the `kubectl patch` and every `|| true` around the write are gone, with no
  dual write. `tockmox-platform`'s Garage bootstrap Job mints a key for that
  bucket alone (it cannot touch the backups) and copies its Secret
  `tockmox-drill-register-credentials` into `tockmox-ai` and
  `tockmox-authentik`; `tockmox-policy` lets the two drill pods reach Garage on
  :3900; the Garage pod is not restarted. New values: `garage.drillRegister.*`
  (platform) and `restoreDrill.register.*` (ai, identity). **Action:** sync
  `tockmox-platform` before `tockmox-ai` and `tockmox-identity` so the Secret
  exists when the next drill fires. Rows already in the old ConfigMaps are not
  migrated and the ConfigMaps are left in place, not pruned: save what you want
  to keep, then delete them. On a site that runs its own S3 instead of the
  shipped Garage, set `restoreDrill.register.*` in both charts to a bucket and
  Secret of your own (`docs/deployment/upgrade.md`, "The restore-drill register
  moved out of the ConfigMap").

- **Breaking: Authentik runs on CloudNativePG on a fresh install, and an
  install on the bundled PostgreSQL must choose before it upgrades.** The
  identity layer now renders Authentik's database as a CloudNativePG cluster,
  `tockmox-authentik-db` (PostgreSQL 18), with WAL archived to the shipped
  object store under `cnpg/authentik`, a nightly base backup kept 30 days, a
  weekly restore drill that checks Authentik's users came back, and
  `TockmoxIdentityDatabaseUnbacked` when its backups are off
  (`identity.database`, on by default). The vendored chart's bundled
  PostgreSQL (`authentik.postgresql.enabled`) is now off by default, and the
  nightly `pg_dump` bridge renders only while it is on. It needs a new Secret,
  `tockmox-authentik-db`, which `tools/mint-secrets.sh` writes on a fresh
  install. **Action, for an install that runs the bundled server:** add
  `identity.database.enabled: false` and `authentik.postgresql.enabled: true` to
  `site/values/identity.yaml` in the same commit as the bump, which renders the
  0.8 shape unchanged. Without them the identity sync fails before anything is
  applied, on a PreSync guard that finds the bundled server's volume, rather
  than starting Authentik on an empty database. Moving the data across later is
  `docs/deployment/upgrade.md`, "Move Authentik's database to CloudNativePG",
  **not yet proven on a populated install** (planned for 0.9.1); the new
  Secret's command for an install minted before 0.9.0 is in
  `docs/administration/secrets.md`. A site that brought its own PostgreSQL sets
  `identity.database.enabled: false` and keeps its host.

- **A subchart byte lock: a verified tag now vouches for the bytes of every upstream subchart you vendor.** `subcharts.sha256` records one sha256 per upstream subchart archive a `Chart.lock` pins. `tools/helm-deps.sh` refuses an archive whose bytes differ from its line, on its offline path and after a download alike, and never re-records it; `tools/helm-deps.sh --record` adds the line for a new or bumped subchart and drops lines no `Chart.lock` pins, and a new gate holds the file to every `Chart.lock`. Argo CD's own subchart download on a connected site is still not checked, and the verify page now says so. Verifying the tag is now Required in the upgrade procedure, and step 6 compares the commit Argo CD synced with the commit you verified (docs/deployment/verify.md, "What a signed tag does not cover"; docs/deployment/upgrade.md, steps 1 and 6). **Action, for anyone who bumps a subchart in a fork:** run `tools/helm-deps.sh --record` and commit `subcharts.sha256` with the `Chart.lock` change.

- **The LiteLLM migrations Job is LiteLLM's own, as an Argo CD `Sync` hook, and
  a version change takes a database backup first.** `tockmox-ai` no longer
  renders its own hash-named copy of the Job: the vendored `litellm-helm` renders
  `tockmox-ai-litellm-migrations` with `argocd.argoproj.io/hook: Sync` and
  `hook-delete-policy: BeforeHookCreation`, so a LiteLLM image bump re-runs the
  migrations without `field is immutable`, and the render refuses
  `litellm.migrationJob.enabled: false` and the subchart's own hook switches.
  A new `PreSync` hook, `tockmox-pre-upgrade-backup`, compares the running
  LiteLLM version (and Open WebUI's, when `modelGateway.upgradeBackup.openWebuiClusterName`
  names a CNPG Cluster) with the version being applied; if it differs it creates a
  CloudNativePG `Backup`, waits for `completed`, and fails the sync with nothing of
  the new version applied if it does not. A `Backup` that fails, for example because the
  same upgrade restarts the backup store, is taken again, six tries in all within
  `modelGateway.upgradeBackup.timeoutSeconds`. A first install and an unchanged version
  do nothing. Open WebUI's default SQLite database is covered too: see "An Open WebUI
  version change copies its database first" below.
  `modelGateway.upgradeBackup.enabled: false` removes it. **Action:**
  none with Argo CD, which prunes the old hash-named Job; with a sync that does not
  prune, delete it (`docs/deployment/upgrade.md`, "The LiteLLM migrations Job
  becomes an Argo CD hook"). A plain `helm upgrade` has no hook machinery: the Job
  is an ordinary fixed-name object there and must be deleted before a LiteLLM
  image bump.

- **An Open WebUI or LiteLLM bump no longer needs a site edit.** Open WebUI's
  trust-bundle initContainer learns whether a CA is coming from a new ConfigMap,
  `tockmox-ai-trust-env`, that renders whether or not SSO is on (`true` when
  `global.certIssuer` is set; `modelGateway.trustBundle.expectCA` overrides it), so
  a site with SSO off no longer restates the container, and its image, to set
  `TOCKMOX_EXPECT_CA`. A `build-ca-bundle` initContainer a site adds to LiteLLM
  may name its image `{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}`
  and then follows every bump; the render now refuses one that names any other
  image. **Action, if your site restates either container:** delete the Open WebUI
  `extraInitContainers` and `image.tag`, and give LiteLLM's `build-ca-bundle` the
  expression above and drop `litellm.image.tag`
  (`docs/administration/tls-and-trust.md`, "Trust inside the cluster").

- **The node agents run in a namespace of their own, and the monitoring namespace
  now enforces Pod Security `baseline`.** node-exporter, Alloy's log DaemonSet and
  the SMART exporter read the host (host network, host PID, `hostPath`, a
  privileged container), which no `securityContext` can make acceptable to a
  stricter level, so they moved out of `tockmox-monitoring` into
  `tockmox-node-agents` (new, `enforce: privileged`, ingress default-deny,
  `allow-from-prometheus`). What stays in `tockmox-monitoring` (Grafana, Loki, the
  blackbox and SNMP exporters) is checked against `baseline` and enforced there.
  Alloy pushes to Loki across namespaces, so a NetworkPolicy
  (`allow-from-node-agents`) admits exactly that and the push URL now names the
  Loki gateway's namespace. The name is `namespaces.node_agents` (policy layer),
  `namespaces.nodeAgents` (observability and exporters layers) and a literal
  `namespaceOverride` handed to node-exporter and Alloy; the observability
  preflight refuses a mismatch by name. **Action:** the first sync replaces the
  three DaemonSets (a few minutes without node metrics and logs). A dashboard or
  rule that selects these pods by `namespace="tockmox-monitoring"` needs the new
  name. A site that keeps its own layout sets the two `namespaceOverride` values to
  `""` and `podSecurity.enforce.monitoring: ""` in the policy layer, and sets
  `namespaces.nodeAgents: tockmox-monitoring` in the exporters layer, which
  restores the 0.8 placement.

- **A disconnected install's charts repository now carries the vendored subchart
  archives.** `.gitignore` keeps them out of every release commit, so ArgoCD read
  a commit without them and fetched every subchart from its chart repository,
  which a disconnected cluster cannot reach. `bootstrap-forge --charts-repo` now
  commits them under `TAG-vendored` (the release plus exactly the archives each
  `Chart.lock` names, made by the new `install/charts-vendored-tag.sh`) and pushes
  that tag beside the release tag; it refuses while an archive is missing, and it
  never moves either tag. An operator with their own git server runs the same
  script and pushes the tag. The air-gap lane serves that tag instead of forcing
  the archives into its snapshot (docs/deployment/airgap.md, steps 3, 5 and 8).
  **Action, for a site generated for `--charts-repo`:** set `tockmox.revision` to
  `TAG-vendored` and generate it again; `bootstrap-forge` refuses a site whose
  Applications read the charts at another tag.

### Added

- **The console's part cards link the part's own interface first.** In a Status part's Go to
  section the part's own interface (Argo CD, the model gateway, Grafana ...) comes before
  Grafana board and Runbook, at the address configured for it. A part with no interface of its
  own shows none. A part that shows a problem keeps a live link while its interface answers;
  when the console's blackbox probe says the interface does not answer, the link stays, greyed
  out and marked "not responding". An interface nothing probes stays live.
- **`garage.drillRegister.namespaces` stands on its own.** The register Secret is copied to every
  namespace listed there, with a copy-target Role of its own that names only that Secret, whether or not
  the namespace is in `garage.credentialsNamespaces`. A drill namespace listed only there holds the
  register key and not the backup key; a namespace in both lists is unchanged. The namespace must already
  exist, and a key rotation re-copies the Secret to it.
- **The specialist pages can read each specialist's tier, cell and recovery time from your values.**
  `tockmoxUi.specialistPlacement` (experimental) lists them, one line per specialist, and the AI layer
  renders the list as written into the UI's configuration; a line without a tier or a recovery time, a
  tier outside `t0`, `t1`, `t2`, an unknown key, the same id twice and the list with Platform Management
  off are refused at render. With no list nothing changes and the UI does not restart
  (docs/administration/platform-management.md, "Specialist placement").

- **Platform › Schedule shows how each Argo CronWorkflow's newest run ended.** The console reads the
  newest Workflow each CronWorkflow made and shows its phase (Succeeded, Failed, Running) with the
  time it finished or started, instead of "it ran, but its outcome is not visible here". When Argo has
  already deleted that run's Workflow, the job reads Unknown and says so, never Failed. The UI's
  ServiceAccount now also lists Argo Workflows while Platform Management is on. Jobs can be named by
  what they protect (`features.platform.protects`, or a CronWorkflow's `tockmox.com/protects`
  annotation), with the job name second; a deployed job can be linked to a planned task in the
  catalog (`features.platform.plannedTasks`), whose Planned row then gives way to it; work in a
  namespace under `features.platform.siteNamespaces` is listed as a site application's own, not as
  No owner; and the default catalog now owns the platform's health watch, gate freshness, GitHub
  token minters and improvement fetcher (docs/administration/platform-management.md).

- **Move a running site into the built-in forge.** `tockmox-install.sh
  move-in-forge` takes a site whose repository is on GitHub, GitLab or your own
  Forgejo into the built-in forge with its whole history: every `repoURL` that
  names your repository is rewritten to the forge's in-cluster address in one
  commit, the built-in forge's values are turned on, Argo CD is cut over, and the
  old repository becomes the off-site copy. It refuses before it writes anything
  (uncommitted changes, Argo CD reading another repository or revision, an
  unsettled Application, a forge holding other history), checks afterwards that
  every Application is Synced and Healthy with nothing pruned, and a re-run is a
  no-op (docs/administration/site-forge.md, "Move a running site in"). An old
  repository on a forge whose certificate a private CA signed takes `--from-ca
  FILE`: the command reads it with that CA before it writes anything, refuses
  without it naming the option, and passes it to `bootstrap-forge` as
  `--offsite-git-ca` so the push mirror trusts it.

- **Status names the Authentik applications open to every signed-in user.** An
  identity-layer CronJob lists every application with no group or user
  binding into one ConfigMap; the console's Status page shows each as a warning
  on the **Open applications** part, identity actions on or off. Name an
  application meant for everyone in `sso.access.everyone` and it does not warn. The Argo CD and adding-an-application pages now give the
  binding as blueprint entries to paste (docs/administration/identity.md,
  "Applications open to every signed-in user").

- **The executed-docs harness can install k3s from inside the boundary.**
  `TOCKMOX_K3S_ARTIFACTS_URL` names a server holding `VERSION/install.sh` and `VERSION/k3s`; the
  throwaway guest installs from there with the download skipped, refuses a binary of another
  version, and its beacon probes that URL instead of the internet. Unset, the guest installs from
  `get.k3s.io` exactly as before.

- **A kept executed-docs throwaway can be rebuilt.** With `TOCKMOX_KEEP_CLUSTER=1` the p09 lane keeps the
  VM until its keep-until (`TOCKMOX_KEEP_HOURS`, default 6), stores P09's recovery kit and the age identity
  that opens it as a Secret beside the VM (`throwaway-cluster.sh kit DIR` fetches them), and with
  `TOCKMOX_P09_OFFSITE=git` gives the install an off-site copy in a repository of its own that is deleted
  with the VM.

- **The executed-docs harness can wait for room on a full rig.** `throwaway-cluster.sh room`
  reads the capacity rule without creating anything and, with `TOCKMOX_CAPACITY_WAIT_S`, waits
  for a full rig to free up; `tests/executed-docs/lib/room-gate.sh` turns a rig still full at
  the bound into "not run: lab full", exit 0, for a workflow to skip the run on. A rig the
  check cannot read still fails.

- **An off-site git copy on a private CA.** `bootstrap-forge --offsite-git-ca FILE`,
  beside `--offsite-git`, gives the forge's push mirror and the copy job the CA
  that signed the remote's certificate; the rebuild and the forge repair take the
  same flag and pass it on. With any git remote the forge now allows that
  remote's host, and only that host, as a mirror target
  (`migrations.ALLOWED_DOMAINS`), so a remote on a private address works without
  opening the forge to every local network (docs/deployment/install.md,
  "Publish to the built-in forge").

- **Moving the site to a forge you own, from the console.** On a built-in-forge
  site, **Status › Site repository › "Move to my own forge…"** runs the same move as
  `tockmox-install.sh move-forge`. **Check the target** pushes nothing.
  **Start the move** follows a clean check and opens the change that repoints
  Argo CD, which an approver other than the requester merges. **Finish the move**
  then archives the built-in repository. Each step asks for a fresh sign-in, and
  its run page follows it to done or to the move's own refusal.
  `bootstrap-forge` installs the suspended CronJob `tockmox-forge-move`:
  `install/forge-move.sh --in-cluster`, in the `alpine/k8s` image the AI layer
  already pins. Its ServiceAccount can only read the forge's admin Secret, write
  Argo CD's one repository Secret and patch the one root Application.
  The push credential is never on a page, in a cookie, a log line or Activity.
  It goes once to the actions service, then into a Secret owned by the run's Job
  and deleted when the run ends. New admission policies admit only that Job, as
  its template wrote it, and only that Secret. `tockmoxUi.actions.moveForge`
  (on with the change kinds; `enabled: false` turns it off).
  [Site forge](docs/administration/site-forge.md#move-to-my-own-forge).

- **Switching a capability and opening a release upgrade from the
  console.** With `changes` on, **Platform › Settings** offers **Turn on**
  and **Turn off** for each capability: one change setting only
  `capabilities.<name>.enabled` in `site/values/global.yaml`, refused (naming
  the file) when a layer's own values file also sets it. Three are never turned off
  from the console: single sign-on, and Backups and restores and Network isolation, which
  read **Always on** with a link to how to do it in Git. A site that has one off is offered
  **Turn on**. Metrics, logs and alerts waits until Hardware telemetry is off, and Hardware
  telemetry waits until metrics are on. The service
  refuses the same. **Approve and apply** and **Revert** do not block such a change made in
  Git: the page says what it turns off. **Platform › Updates** offers **Open the upgrade
  as a change** when the release feed is verified, the preflight is green and no
  release on the way lists a breaking change: one change moving every layer's
  `targetRevision` from the running release to the target in
  `bootstrap/applications`, leaving the lines that track the site's own branch
  alone, refused when a layer is on a third release. Its description carries
  the preflight and lists what only a person can check (the release notes, the
  built-in forge upgraded first, and the guide's backup steps for the kind of
  bump). Both open as the change bot and need a fresh sign-in. For a
  capability, **Save** is the approval: the console approves and merges the
  change as the person who saved it (the forge's branch rule still decides who
  may), and the merge commit ends in `Approved-via: console save`. With
  `tockmoxUi.actions.changes.selfApproval: never` the button reads **Propose**
  and the change waits on Platform › Changes for another approver. The upgrade
  waits there for an approval
  (docs/administration/site-forge.md, "Changing a setting from the console" and
  "Saving a change from a page";
  docs/deployment/upgrade.md, step 5). Before a capability that holds something you
  saved is turned off, the console says what stays and what is deleted, reminds you
  to check your backup, and asks you to type the capability's name. Each Save has
  a branch of its own, deleted once its change is merged or closed, so the same
  switch can be turned on, off and on again.

- **Platform Management's switch and "Give to a role" from the console.** With
  `changes` on, **Platform › Settings** lists Platform Management under
  **Console features** with **Turn on** or **Turn off**, a change to
  `tockmoxUi.config.features.platform.enabled` in `site/values/ai.yaml`. A new
  key, `features.platform.assign` (job name to role id), gives scheduled work
  to a role ahead of the catalog's patterns, behind a `tockmox.com/practice`
  label; on **Platform › Overview**, each job with no owner has **Give to a
  role**, a change adding one entry. **Save** applies either
  (docs/administration/platform-management.md).

- **The only admin can approve their own pull request, in the console.** The forge
  lets nobody approve a pull request they opened, which left a site with one admin
  unable to merge a hand edit. **Platform › Changes** now lists it as opened by
  hand, and **Approve and apply** has the change bot open the same commit again,
  approves that as you and merges it, and closes yours with a pointer. The merge
  ends in `Self-approved: sole approver`. With a second approver, or with
  `selfApproval: never`, someone else still approves
  (docs/administration/site-forge.md, "If you are the only admin").

- **Save means saved on every console page that edits the site.** A models or
  inference-node change (**Review and save**), **Make an administrator**,
  Platform Management's switch and **Give to a role** no longer open a change you
  then approve on another page: **Save** opens it, approves it as you and merges
  it, as it does for a capability, after a sign-in from the last five minutes.
  This holds on a site with several approvers too, except for **Make an
  administrator**, which then waits for another approver. To keep two people for every
  change, set `tockmoxUi.actions.changes.selfApproval: never`: the button reads
  **Propose** and the change waits. An upgrade and a revert still wait on
  Platform › Changes. An open change that is only behind `main` no longer blocks a
  Save of a setting it does not touch (docs/administration/site-forge.md, "Saving
  a change from a page").

- **Turning something on is one short question, and you can watch it happen.** The
  panel says what it adds and whether you can turn it off again here, with **Turn on** and **Cancel**; the
  exact edit and the rest are under **Details**. Turning something off is as short: what it
  removes, what happens to what you saved, and how to get it back. What is deleted or stops
  working stays in view, one line each. A Save now starts at once, because the console tells Argo CD's webhook, inside
  the cluster and with no credential, that the site repository changed. This opens one new
  network path, from `tockmox-actions` to `argocd-server`, only while `changes` is on. If Argo
  CD does not answer, the Save still counts and can take up to 4 minutes to start. The
  setting's row reads **Turning on** until the platform matches, and a line at the top of
  each page says **Applying changes...**, then that it is on, or what to look at when it is not
  done in ten minutes. **Activity** says **Turned Hardware telemetry on**, in your own time
  zone, with the commit under **Details** (docs/administration/site-forge.md, "Changing a
  setting from the console").

- **Profile pictures no longer ask Gravatar.** Authentik and Grafana sent a hash of each
  person's email address to gravatar.com to look for a picture. Authentik now draws initials
  and Grafana a plain picture. An Authentik that already runs is changed after the upgrade,
  unless you chose another avatar setting in it. To use Gravatar again, set
  `authentik.authentik.avatars: gravatar,initials` (identity) or `disable_gravatar: false`
  (Grafana, under `grafana.ini` `security`). `tools/check-cloud-egress.sh` fails if one comes
  back, in the built-in forge too, which never asked (docs/administration/identity.md,
  "Profile pictures").

- **Fewer steps to sign in for a Save, and a narrower permission.** You sign in to
  Authentik first, only if your last sign-in is more than four minutes old, and the forge
  then signs you in from that session, without its own page with one button. The checks are
  the same. The forge still asks you once to authorize the console; it has no setting
  to skip that. The console now asks only to read who you are and to work with repositories
  and comments. **Action, if you want the narrower permission and allowed the console
  before:** in the forge, open **Settings › Applications**, revoke `tockmox-console`, and
  allow it again at your next Save.

- **Approving the site's changes in the console (Platform › Changes).** On by
  default on a built-in-forge site (the installer now writes
  `global.siteForge: built-in` into `global.yaml`; an explicit
  `tockmoxUi.actions.changes.enabled` wins either way), every change
  waiting on `main` is listed with its summary, its checks and the diff behind a
  fold, with **Approve and apply**, **Decline** and, for an applied change,
  **Revert**. Approve and Decline go through the forge as the person (a fresh
  Authentik sign-in bound to that one action, then the forge's own sign-in),
  approve exactly the commit shown, and merge with a merge commit that ends in
  `Approved-by:` naming them. Revert opens the opposite change as the change
  bot. No service holds a forge admin credential; `tools/check-actions.py`
  fails the render if a pod names one. A forge that does not answer reads
  **Changes paused**. `bootstrap-forge` writes the two Secrets it needs
  (`--console-host` if the console is not at `tockmox.<internalDomain>`)
  (docs/administration/site-forge.md, "Approving in the console").

- **Moving the site to a forge you own ("Move to my own forge").**
  `tockmox-install.sh move-forge --to URL` pushes the
  site repository's whole history (every branch and tag) from the built-in forge
  to an empty repository you own, gives Argo CD a read credential for it, and
  opens one change on the built-in forge that names the new repository wherever
  the site named the forge. Once an approver merges it, the command pushes the
  merged `main`, re-applies the root Application from the new repository and
  archives the built-in forge's repository (read-only, nothing deleted). A
  repository that is not empty is refused (docs/administration/site-forge.md,
  "Move to my own forge").

- **Forge upgrades for the built-in forge.** `tockmox-install.sh upgrade-forge`
  takes a fresh off-site copy and waits for it, moves the forge to the chart and
  Forgejo image this release pins with the values it already has, and checks the
  forge answers at that version; a failure names the `repair-forge` command for
  the copy it took (docs/deployment/upgrade.md, "On the built-in forge: upgrade
  the forge first"). Renovate now proposes the forge's pin like any other image.
  The forge's in-cluster address, the approvers mapping, the `Approved-by:` line
  and the off-site copy's format are declared `stable`
  (docs/administration/values-contract.md).

- **The rebuild drill for the built-in forge.** `tockmox-install.sh rebuild-drill`
  runs the real rebuild from the latest off-site copy and your recovery kit onto a
  throwaway cluster. Before it, on the same copy and kit, it proves the three
  refusals a rebuild promises (a stale copy named, a corrupt bundle refused, a
  wrong passphrase stopping first), then waits for every Application to be
  Synced and Healthy and writes its result beside the copy. The throwaway forge
  is never set up to write to the site's destination. A daily
  `tockmox-forge-drill-check` job reads that result, and the new
  `TockmoxSiteRebuildDrillOverdue` alert fires when the last drill failed, is
  more than 92 days old, or has never run on a site older than that
  (docs/administration/site-forge-recovery.md, "Rehearse the rebuild: the drill";
  `siteForge.drillCheckHours`). Sites that already have an off-site copy get the
  job when `bootstrap-forge` runs again.

- **The install kit.** An optional container that carries the installer and every
  tool it needs (`kubectl`, `helm`, a `kubeseal` matching the controller, `git`,
  `openssl`, `age`, bash 5) at checksum-verified, pinned versions, so a
  workstation needs only a running container runtime: Docker, Podman or
  nerdctl. You build it yourself from the release's source; no image is
  published. `install/kit/tockmox-kit` runs the same installer with the same
  arguments (docs/deployment/install-kit.md). The native route is unchanged.

- **Feature pages (experimental).** A feature under the Tockmox UI's
  `features.<id>` can contribute pages, in a top-bar section of its own or a
  group in the AI or Platform rail, served by its own read API as JSON page
  documents (`tockmox.page/v1`: figures, charts, tables, lanes and notes) that
  the console draws with its own components; nothing a feature ships runs in
  the console's origin, and a document outside the format reads as Unknown with
  the path of the first thing wrong. `origin: private` shows the Private
  release marker. No change for a site that names no `contributes`
  (docs/administration/feature-pages.md).

- **The console has a feature registry, and an add-on can contribute to it
  (experimental).** The Tockmox UI ships a registry of its own features
  (`tockmox-ui/app/features.yaml`: each one's name, `stability`, the release
  that first ships it and what it contributes), read and checked at start-up. A
  feature, or an add-on through a new data-only `adminUi.contributes` block in
  `addon.yaml`, can add rail pages, at most two top-bar sections, a part on
  Status with alerts that count toward the health pill, a help page and a Home
  tile to retire; turning the feature off removes all of it. A `contributes`
  block that names a field the format does not is refused, by the console at
  start-up and by `tools/check-addon-manifest.sh`, whose selftest plants each
  fault. Pages and Home tiles carry at most one release marker, Private, Preview
  or Experimental. Preview is computed from the CHANGELOG the UI image bundles:
  it marks a feature the running build has and no tagged release lists, so it
  never shows on a tagged build. Platform > Settings lists experimental
  features in an Experimental section of their own. No change for a site that
  names no `contributes` (docs/administration/feature-pages.md, "Release
  markers"; addons/README.md).

- **The Context Analyzer add-on, off by default (experimental).**
  `apps.contextAnalyzer.enabled: true` in the AI layer renders the Analyzer (a
  Deployment and a Service), its own CNPG database, a NetworkPolicy that admits
  only the gateway's pods and Prometheus, a scrape, alert rules and a Grafana
  dashboard, and loads its hook into the model gateway through the existing
  hooks ConfigMap, so it records what each request carried, its class and the
  route that served it. A default render is unchanged. Tockmox publishes no
  image for it: the site builds one from the Context Analyzer source and sets it
  under `contextAnalyzer`, and the render refuses, naming each missing item, a
  configuration that would capture nothing. Held below stable at 0.9.0
  (docs/administration/context-analyzer.md).

- **Fuzzing for the console's two input parsers.** ClusterFuzzLite (`.github/workflows/fuzz.yaml`, build in `.clusterfuzzlite/`) runs atheris targets in `tockmox-ui/fuzz/` against the short-path redirect and the cron evaluator: for five minutes on a pull request that changes the console's code, and weekly for twenty. Each target asserts properties, not only "no exception": a redirect never leaves the configured host, never carries a control character, space or dot segment; a cron answer is a real fire time on the right side of now, with none skipped. Nothing ships in the image. `tockmox-ui/fuzz/README.md`.

- **The console can send someone a password recovery link and change who is in the user group (experimental, off by default).** **Platform › Identity** lists the people Authentik knows. For a person who is not an administrator it makes a recovery link, good once for 1 hour, 24 hours or 3 days, shown to you once to send them and kept in no record or log line; and it adds a person to, or removes them from, the user group. Each asks for a fresh sign-in and lands in Activity. The bounds are Authentik's own: one service account, `tockmox-console-actions`, whose role sees users and nothing else globally, holds add and remove on the user group object only, and holds a recovery link only for the people a new CronJob, `tockmox-console-identity-grants`, grants it (active, a person, not a superuser, not in the admin group or a group under it), taking it back from everyone else and failing closed. Creating and deactivating users stay in Authentik's console, because Authentik 2026.8 cannot grant either without letting the account set a user's groups, the admin group included. Turn on with `tools/mint-secrets.sh --with-console-actions` (or the same flag on `install/bootstrap-secrets.sh`), then `sso.consoleActions.enabled` in the identity layer and `tockmoxUi.actions.identity.enabled` in the AI layer. docs/administration/identity.md, "From the console".
- **A recovery flow on the default brand.** Authentik ships none, so its own "Create recovery link" answered "No recovery flow set". The identity layer now ships `tockmox-recovery`: choose a password, twice, checked as the password-change flow checks it. It runs only from a link an administrator made, and it does not sign the person in, so a link is a password reset and never a way past a second factor. `sso.recoveryFlow: false` keeps a recovery flow of your own on the brand.

- **The console can act: silence a part's alerts, run a scheduled job now, restart a console, send a test alert, and with your Argo CD account refresh or sync (experimental).** A part's drawer on Status gains **Actions**, Help gains **Send a test alert to your phone**, and **Platform › Activity** lists what was done, by whom and how it ended. Every action opens a confirm panel naming the target, the effect and the undo. The UI stays write-free: confirming sends your browser through the identity provider with an OIDC nonce made from that one action, and a new Deployment, `tockmox-actions`, checks the issuer's token itself (signature, audience, freshness, the admin group, the nonce) before it acts with one narrow credential per kind: Alertmanager by NetworkPolicy; Jobs created only from allowlisted CronJobs; a patch of allowlisted Deployments and StatefulSets that ValidatingAdmissionPolicies bound to the `restartedAt` annotation; and an Argo CD account with get and sync only, which you provide. Sync and restart ask for a fresh sign-in after five minutes (`max_age`); an idempotency key, reserved before anything runs, makes a double click or a replay do nothing twice; one `tockmox.action` JSON line per attempt goes to the log, and the last 300 actions to a ConfigMap Activity reads. When Alertmanager, Argo CD, Authentik or the Kubernetes API refuses an action, the console and Activity show which one and its status code; the upstream's own error text goes to the `tockmox-actions` log only. A console silence keeps its alerts on Status, marked "Silenced by *name* until *time*"; a silence made in Alertmanager itself still hides them, as before. Switched per kind under `tockmoxUi.actions`, on by default for what Tockmox ships (silences and the test alert with observability; run-now for the AI layer's own CronJobs; restart for the gateway, the chat console and the UI) and off for Argo CD until you configure its account. Off means the button is absent. With the UI on, two things render that did not: the `tockmox-actions` Deployment, its Roles and three admission policies, and the policy layer's `allow-from-tockmox-actions` rule at Alertmanager. docs/administration/tockmox-ui.md, "Taking action".

- **The installer runs the site repository for you, on a forge inside the
  cluster.** With `site.forge: built-in` (the default, see Breaking) every
  Application names the forge's in-cluster address; `tockmox-install.sh
  bootstrap-forge` installs Forgejo 15 LTS, publishes the site, protects `main`
  (one approval, no direct pushes), gives ArgoCD a read-only token and writes an
  encrypted recovery kit. docs/administration/site-forge.md.

- **The built-in forge's off-site copy, and an alert when there
  is none.** `bootstrap-forge --offsite-s3-*` copies `main` as a git bundle to
  an S3-compatible bucket every minute, read back before it counts;
  `--offsite-git` uses a push mirror and checks it. Copies more than 15
  minutes behind fire `TockmoxSiteRepositoryCopyBehind`; no destination fires
  `TockmoxSiteRepositoryNoOffsiteCopy`, which the console's new Site repository
  part can silence. New key: `siteForge` (observability).

- **A nightly forge dump beside the off-site copy.** With an
  off-site destination set, `bootstrap-forge` also creates the CronJob
  `tockmox-forge-dump` (21:15, the cluster's time zone) and runs it once before
  it finishes, written and read back like the first copy. It dumps what git does
  not carry, as the forge's own JSON: pull requests, their reviews and review
  comments, the other comments, and the repository's settings as the forge reports
  them. A bucket gets a new object under `dumps/` and a `latest-dump` pointer
  (nothing is overwritten or deleted); a git remote gets a new commit on the
  branch `forge-dump`, pushed without force. A night that fails leaves a failed
  Job, which `KubeJobFailed` reports for a day. The machine user
  `tockmox-offsite` gains `read:issue` (it still cannot write); re-run
  `bootstrap-forge` to give an installed forge the new token.

- **A rebuild or a forge repair restores the review history from the forge
  dump.** `--restore-from` and `repair-forge` read the latest dump beside the
  copy, check its checksum, its counts and that it belongs to this site's
  repository before touching the cluster, and bring each pull request back as one
  closed issue labelled `restored-from-dump`, with its reviews and comments in
  order; a rerun skips what is already there. New options: `--dump FILE` and
  `--dump-sha256 HEX` for a dump carried in on media, and `--no-review-history`
  to skip it. A dump that fails a check stops the rebuild with nothing installed;
  no dump at all is a warning
  (docs/administration/site-forge-recovery.md, "What a rebuild can lose").

- **The built-in forge's image and chart in the air-gap list, and the
  charts repository served by the forge.** The forge's image,
  `code.forgejo.org/forgejo/forgejo:15.0.15-rootless`, is now pinned in
  `install/bootstrap-forge.sh` and appears in `images.txt` (45 images, was 44), so
  `tools/mirror-images.sh` carries it with the rest. `tools/gen-images.sh` and
  `tools/gen-sbom.sh` read the pin from the installer, so the list and the SBOM cannot
  say one thing while the installer pulls another; the SBOM also names the forge's
  chart. `bootstrap-forge --charts-repo DIR --charts-tag TAG` pushes your internal
  checkout of the Tockmox charts repository to the forge as `tockmox/charts`, reads
  it back, and writes the second Argo CD repository Secret, so a site with no route
  to GitHub needs no other git host for it. It refuses, before anything changes, a
  tag that is missing from the checkout, a checkout that is not the charts
  repository, a tag the forge already holds at another commit (a tag the
  Applications read is never moved), and a forge `main` the checkout does not
  contain; a re-run with the same inputs changes nothing. `docs/deployment/airgap.md`
  says all of this. Rebuild and repair of the forge do not reseed the charts
  repository yet.

- **People sign in to the built-in forge through Authentik, and
  only the admin group's approval merges a change.** `bootstrap-forge`
  gives the forge a browser address (`forge.<internalDomain>`, TLS from the
  platform's CA), and `bootstrap-forge --connect-sign-in`, run once
  `tockmox-identity` is Healthy, adds its sign-in source. People are registered
  at first sign-in; members of `tockmox-admins` join the forge's `approvers`
  team, the only approvals the rule on `main` counts. The change bot cannot
  approve, an Authentik name that matches a forge account is refused rather
  than linked, and nobody becomes a forge admin through sign-in. Taking someone
  out of the admin group takes them out of `approvers` only at a forge sign-in
  Authentik still allows, so remove them from the team by hand as well; the
  approvers watcher (below) alerts until you do.
  The model watcher can open its changes as the forge's change bot
  (`tockmox-forge-change-bot` in the AI namespace; Forgejo at an in-cluster
  `*.svc.cluster.local` address over plain http). New key:
  `sso.apps.forge` (identity, off unless the generator turns it on);
  `site.forge: built-in` sites get it on.

- **An alert when someone leaves the admin group but is still a forge
  approver.** On a site with sign-in, `bootstrap-forge` installs a read-only
  watcher in the forge's namespace. Every minute it compares the forge's
  `approvers` team with the active members of `tockmox-admins`, and
  `TockmoxForgeApproverOutsideGroup` (critical) names each person still in the
  team, with the open pull requests that carry their approval.
  `TockmoxForgeApproversCheckDown` fires when it cannot read either side, and a
  bad read judges nobody. It removes no one: you take them out of the team. It
  holds two read-only credentials: an Authentik service account that may view
  only the admin group, and a forge user in the organisation's Owners team
  (the forge shows a team's members only to that team and its owners) whose one
  token is scoped `read:organization` and `read:repository`, which the forge
  refuses on every write. The run turns on `siteForge.approverWatch`
  (observability) and `sso.apps.forge.approverWatch` (identity) in your site's
  values, leaving a value you set alone. **If tockmox-identity is already
  running**, restart the Authentik worker once after the first run so it applies
  the new blueprint (docs/administration/site-forge.md, "The approvers
  watcher").

- **Rebuild a built-in-forge site, or repair just its forge, from
  the off-site copy and the recovery kit.**
  `tockmox-install.sh --restore-from offsite|file:PATH` takes a cluster that
  has Argo CD and nothing else. It restores the sealing key before the
  controller starts, installs the forge, seeds it from the copy, and applies
  the root Application; no URL is rewritten. `tockmox-install.sh repair-forge`
  reinstalls only the forge from the copy while everything else keeps running,
  then waits for Argo CD to compare every Application against the new forge
  and checks each reads the same revision and health as before. Each refuses before touching a cluster:
  - a wrong passphrase, a sealing key backup that does not open, or a kit cut
    short;
  - a bundle whose SHA-256 does not match, one git will not read in full, or
    one whose commit is not the pointer's;
  - a file copy with no checksum, or a copy that is not a built-in-forge site.

  The copy's age is always named, and called out past `--max-age-hours`.
  `repair-forge` refuses a forge that answers and holds the copy's commit,
  unless you pass `--force`. Both write a new recovery kit, since the new forge
  has new secrets. Not restored: review comments and the forge's own settings
  (there is no forge dump yet). Until copies are signed, a copy is only as
  trustworthy as whoever can write to its bucket or remote, and a file copy is
  checked by SHA-256 alone.

- **The Models page now shows what each hosted model costs: its list price,
  what the gateway spent on it, and how often it was called, and anything it
  cannot source reads unknown, never an estimate.** Each Frontier
  row has a price per 1M tokens in and out with the day it was read, a Spend
  column and a Calls column, and a footer naming where the prices came from.
  The watcher reads LiteLLM's price map (the file the gateway prices spend
  with) once per run and records each hosted model's price in the report
  (`prices`, `priceSource`); a failed read keeps the last good price under its
  original date and the page says "last read". The price is labelled "LiteLLM
  price map", with no version number. A site states its own with
  `modelLifecycle.frontier.prices` (`inPer1M`, `outPer1M`, `date`), which wins
  and reads "set by this site"; a negative price or one with no date is
  refused when the chart renders. Spend and calls come from the queries the
  Budget page already uses, and each header names the window its query covers
  ("Spend (7 d)"). New optional `modelLifecycle.budget.spendByCallerQuery` adds
  a top-five callers by cost table to each family row. The family alias page
  (`/models/a/claude-sonnet`) shows the same figures per pinned generation,
  counts calls made through the floating alias on the current generation, and
  lists the top callers across the family. What it costs: the
  watcher now reaches one more host, `raw.githubusercontent.com` (one GET per
  run; the NetworkPolicy already allows HTTPS out, so it does not change), and
  `modelLifecycle.budget` is now a closed schema (`spendQuery`,
  `spendByCallerQuery`, `usdPerRequest`). Set
  `modelLifecycle.watch.prices.enabled: false` to make no such request; prices
  then read unknown unless the site states them.

- **A hosted family keeps several generations: a floating family alias,
  pinned generation aliases, and `modelLifecycle.frontier.keepGenerations`
 .** Promoting a hosted model under its family alias
  (`claude-sonnet`) now renders a change that adds the pinned alias
  (`claude-sonnet-5-5`, the model name without the provider, which never
  moves) and points the family alias at the same model. The family alias is
  the only existing entry whose model changes; another pinned entry is never
  rewritten. A family keeps `keepGenerations` pinned generations (new value,
  a whole number of 1 or more, default 3; the schema refuses 0). When a
  promotion would exceed it, the same change removes the oldest generation's
  entry and marks its catalog entry `retired` (new `retirement: {reason,
  date}` key, "fell off keepGenerations"), with a note that callers pinned to
  it must move first. A generation its provider retires gets a retire change
  from the Inbox row and the alias page: it removes the pinned entry and marks
  the catalog entry retired, and it refuses the generation the family alias
  points at until a newer one is promoted. `/models/a/<family>` shows what the
  family alias points at, the generations kept with their status and
  countdown, and how to pin one; a pinned alias page says it never moves.
  Nothing is written by the UI, and nothing leaves on its own: every change is
  a PR you review. Each generation's row shows its price, spend and calls
 . Any alias that is not a family alias is promoted as
  before. `docs/administration/model-lifecycle.md`, "Keeping several frontier
  generations".

- **A node's page lists the models it serves, with a memory bar, and the Models
  page links back.** `/nodes/<id>` opens with "Models on this node":
  per engine endpoint (with its probe state), each deployment's alias, model,
  catalog build, context window, slots, max output tokens, thinking on or off,
  the memory it is planned at, and whether it is live or a `-next` candidate.
  Tunings come from the route; a value it does not state shows the engine's
  default labelled "default" where the docs give one, else "engine default, not
  reported", never a guess. Planned memory is the fit checks' own arithmetic, so
  the page and the fit agree. A bar shows the pinned models, the candidate in
  stripes and what is free, in GiB, with a line at the node's usable memory; a
  deployment of unknown size is listed and left out of the bar with a note.
  Every alias links to its page, and every local route on `/models` links to its
  node. The deployment rows are one module, `app/deployments.py`, for the Models
  page to reuse. `docs/administration/inference-nodes.md`, "Models on this
  node".

- **Data-class rails for evaluations: eval data above public never reaches a
  route that is not local.** The eval runner tags every request with its eval
  set's class (`open`, `internal` or `restricted`; a row in `cases.jsonl` may
  raise its set's class) and refuses to send anything above public to a route
  the eval gateway does not report as local. The eval gateway now filters by
  tag: node routes serve every class unless they set their own tags, external
  routes and hosted candidates serve `open` alone, and the chart refuses an
  external eval route tagged for more. Hosted candidates, which the runner held
  until now, are evaluated on public sets
  (`docs/administration/model-lifecycle.md`, "The data-class rails").

- **`modelLifecycle.runner.rerun`: measure a finished evaluation again.** List
  run ids (`run_id` from the run's status) and the next scheduler pass queues a
  new run of the same candidate, set, engine, node and route, under a new run id.
  An id whose work already has a newer finished run is left alone, so the list
  can stay until you tidy it. No status file needs deleting by hand
  (`docs/administration/model-lifecycle.md`, "Running evaluations on a schedule").

- **Two eval sets ship with the runner: `large/v1` and `agent/v1`.** Public and synthetic, 48 cases each,
  under `tockmox-ui/app/evalsets/`. `large` covers verbatim copy, JSON extraction, arithmetic, format
  constraints and short reasoning; `agent` covers tool selection and arguments (36 cases) and answering without
  a tool (12). Each is held to the known-bad control and to hand-written right and wrong replies in
  `tests/test_shipped_evalsets.py`. `docs/administration/model-lifecycle.md`, "Shipped eval sets".
- **A production health watch for promoted models, off by default (REQ-0048 AC-48.19).**
  `modelLifecycle.healthWatch` renders a CronJob in the Tockmox UI image that reads
  Prometheus every 15 minutes and compares each promoted alias with what it served
  before (`promotion.previous`) on error rate and p95 latency, at like hours of the
  day and inside `soakDays`. A breach renders the revert change as a PR
  through the watcher's bot and sends an ntfy message; an inconclusive reading
  renders nothing; `autoRevert` is per alias and only marks the PR. Tool-call parse
  failures and thumbs show as unknown until the gateway hook and the console count
  them. The monitoring namespace's policy must admit the pod to Prometheus.
  `docs/administration/model-lifecycle.md`, "Watching a promoted model".
- **The eval runner on a schedule, and a re-evaluation after an engine upgrade
 .** `modelLifecycle.runner.enabled` (off by default) renders
  a scheduler CronJob that finds every admitted `<alias>-next` candidate with no
  finished run, waits for a quiet window on the node (production requests in the
  last `quietWindow.minutes` at most `maxProductionRequests`, and the node's
  health URL answering), and starts one Job per node that runs the evaluation
  through the eval gateway. Only the scheduler holds a Kubernetes token (Jobs and
  Pods in the release namespace). Progress is one `run-status/1` file per run on
  a volume the Tockmox UI mounts read-only; the UI reads the runner's verdicts
  and results from it unless `verdictsDir` and `resultsDir` are set. A change in
  `runner.nodes.<id>.engineVersion` since the last finished run schedules the
  incumbent for smoke and perf with trigger `engine-upgrade`; a regression is a
  sentence in the status, never a verdict or a promotion. The runner runs in the
  Tockmox UI image (`runner.image` empty means `tockmoxUi.image`), which must be
  built from the same commit as the chart; the site adds a peer selecting
  `tockmox.com/eval-client: "true"` to `evalGateway.allowedClients`.
  `runner.aliases` limits the schedule to the candidates of the live aliases it
  lists, `runner.nodes.<id>.productionAliases` adds production aliases a
  hand-written `model_list` puts on the node to the quiet-window check, and an
  alias with no class from a profile or a promotion record takes it from its
  name (`local-large` is `large`) when a set ships for that class.
  `tools/check-model-jobs-reach.sh` proves the scheduler and the health watch
  are admitted to Prometheus by `tockmox-policy`.
  `docs/administration/model-lifecycle.md`, "Running evaluations on a schedule".

- **Models: an Inbox, a candidate page, a budget page, a Reject button, reject
  and revert PRs, and a hosted retirement countdown.** `/models/inbox` shows the watcher's candidates with a reason, a fit
  per node and a licence, and Snooze and Dismiss render a change to
  `modelLifecycle.inbox` that the watcher and the PR opener then skip;
  `/models/c/<alias>` shows the plan and the runner's progress with no winner
  before the verdict; `/models/budget` shows requests, hosted cost and the local
  share, Unknown where nothing says. The comparison page can reject a Fail, Worse
  or Tradeoff candidate, and `python -m app.pr_opener reject|revert` opens the
  change as a PR. A `-next` route now carries the live alias's tags and
  `endpoint_tier: local`. New keys: `modelLifecycle.inbox`, `.statusDir`,
  `.budget` and `.watch.providers.<p>.replacements`.

- **The eval runner measures prefill and tool-call reliability, and reads a
  speed tradeoff.** New twin kinds
  `prefill` (time to first token at 4096 to 65536 tokens, steps over the route's
  maximum skipped with the reason) and `tool_reliability` (parse failures, wrong
  tool, schema violations over 100 calls at temperature 0.7; a parse-failure
  rate above the set's `tool_parse_bar`, default 0.02, fails the verdict whatever
  the quality). A set or request `speed_criterion` makes a quality pass that
  decodes too slowly read `tradeoff`, which never counts toward a promotion.
  Verdicts gain a one-line `summary`; every new field is optional and checked.
  Recommend shows a predicted decode speed as a whole-number range until a
  measured twin replaces it. New flags: `--tool-reliability-calls`,
  `--prefill-contexts`, `--prefill-requests`, `--max-input-tokens`.

- **`tools/audit-keys.sh`: the gateway keys the key policy would refuse
 .** The policy sees a key only when it is written; this lists, from
  inside the LiteLLM pod and without printing any key, every existing key that
  can call every model (no model list or a wildcard), names a `-next` model, or
  states no MCP access, so they can be fixed before the policy is turned on.
  `docs/usage/ai-plane.md`, "Scope every key: the key policy".

- **A key policy on the production gateway, off by default.**
  `modelGateway.keyPolicy` loads LiteLLM's own `custom_key_policy` hook, which
  refuses with 403, on every key generate, update and regenerate: a key with no
  model list or a wildcard one (except aliases you name; the console's key is
  named for you), a key naming a `-next` candidate, and a new key that does not
  state its MCP access. An unreadable policy refuses every key write. Turning it
  on is two edits, and the render refuses one without the other. Measured on
  LiteLLM 1.106.6 with the policy off: an empty-list key reached the hosted
  backend, and so did a scoped key updated to an empty list; with it on, both
  writes are refused (`tests/key-policy/run.sh`). The console-key Job states
  `no-mcp-servers` for the console's key when the policy is on.
  `docs/usage/ai-plane.md`, "Scope every key".

- **Knowledge mode, off by default.** `knowledge` in the AI layer
  configures Open WebUI's own Knowledge feature: embeddings, and optionally
  reranking, through the gateway on local routes only, hybrid search, file
  retention off, and optionally oikb (MIT) keeping Knowledge bases in sync with
  git through a git-sync sidecar, fenced by its own NetworkPolicy. The render
  refuses a source classified above `internal`, a model that is not a local
  route, pgvector without the console on CloudNativePG, and four more. It is
  the one named exception in `docs/frontend-posture.md`. The console carries
  two new optional `extraEnvFrom` references (`tockmox-ai-knowledge-env`,
  `tockmox-ai-knowledge-key`) on every install; absent, they change nothing.
  `docs/administration/knowledge-mode.md`.

- **Per-tool egress for agent tools, off by default.** `agentEgress`
  in the policy layer makes a namespace of agent tools egress default-deny with
  DNS, and gives each tool back either NetworkPolicy egress rules (the CIDR
  tier) or its own Smokescreen proxy that allows only the names you list and
  refuses private, link-local, metadata, cluster, service and LAN addresses
  (the hostname tier). The proxy image is built from source. The rendered proxy
  configuration is exercised in a real Smokescreen
  (`tests/agent-egress/proxy-proof.sh`), and the fence was proved on
  kube-router in the lab with a red leg (the same tool reaches the internet
  with the policies removed). `docs/usage/ai-plane.md`, "Fence the tools agents
  call".

- **A gate that every NetworkPolicy selects a rendered pod.**
  `tools/check-policy-selects.sh` renders every layer three ways (defaults,
  every application on, the optional surfaces) and fails on a policy whose
  `podSelector` matches no pod in its namespace, with operator-made and
  site-run pods listed in `tools/policy-selects-exceptions.txt` with reasons;
  an exception no pass needs fails too. `--selftest` plants a selector typo
  and expects red.

- **The render refuses an otel, Langfuse or Arize callback that would export
  prompt content.** With LiteLLM message logging on, those callbacks
  copy every prompt and response to their collector. Set
  `litellm_settings.turn_off_message_logging: true`, or acknowledge a collector
  you trust with `modelGateway.contentLogging: {acknowledged: true, reason:
  ...}`.

- **A `rejected` catalog stage, and reject and revert changes.** A
  build that failed its evaluation, or was reverted, is `stage: rejected` with
  `rejection: {reason, date}`: the gate refuses any route to it, on either
  gateway, an AI node refuses it, and Recommend skips it. `models.reject` removes
  `<alias>-next` and records why; a promotion now records the route it replaced
  as `promotion.previous`, and `models.revert` points the alias back at it.
  The alias page renders the revert change.

- **Two Models pages: a comparison and an alias.** `/models/v/<run>`
  shows one verdict answer first (its label), then the counts, the interval,
  the known-bad control, how it was run, what it cites, and whether it counted
  toward promotion and why not. `/models/a/<alias>` shows what the alias
  serves, its promotion record and the route it replaced, and renders the
  revert change for you to review and commit.

- **The eval runner v0.** `python -m app.runner run` in the Tockmox
  UI image takes an `eval-request/1` and an `eval-set/1` and writes an evidence
  bundle: a known-bad control that stops the run when the graders cannot fail,
  smoke, perf and quality legs against the eval gateway, hashed result twins,
  and a verdict with paired statistics (wins, losses, ties, an exact sign test,
  a seeded bootstrap interval) or, with no incumbent, a Wilson bound against the
  set's bar. Sets above `internal` and hosted candidates are refused until the
  safety rails land. Opening the evidence PR is unchanged
  (`app.pr_opener`).

- **A resilient profile that refuses to present itself as resilient without an
  off-cluster backup target.** `profiles/resilient.yaml`, added after
  another profile, sets a new `global.resilience.profile: resilient`
  (`provisional`, ruled 2026-10-29, ruled again by 0.10.0) and turns database
  backups and the weekly restore drill on. `tockmox-ai` and `tockmox-identity`
  then refuse to render, naming the reason, when the claim is made and the
  backups are off or their `endpoint` is inside the cluster's DNS (empty, a
  `.svc` or `.cluster.local` name, a bare Service name, a `<service>.<namespace>`
  pair in a `tockmox-*`, `default` or `kube-system` namespace or the release's
  own, or a loopback address); the shipped Garage endpoint is refused, so a
  resilient install has to name its own target. Two alerts render only under the
  claim and read kube-state-metrics' view of the drill CronJob and its Jobs, not
  the drill register: `TockmoxResilientDrillAbsent` (no drill CronJob, or it is
  suspended: a disabled drill rendered no alert at all, so absence read green)
  and `TockmoxResilientNoPassingDrill` (no drill Job has ever succeeded, so a
  fresh resilient install carries a warning until its first drill passes).
  `tools/check-resilient-profile.sh` holds the refusals and the alarm, and
  `tests/rules/resilient-profile.yaml` fires and silences the alerts. **A
  stock install is unchanged** (the render is byte-identical). The test reads
  one string at render time: a NAS behind an ExternalName Service, an IP that is
  a cluster address, an `objectStoreName` you created yourself, the Longhorn
  backup target and the sealed-secrets key backup are not checked, and
  `docs/deployment/profiles.md`, "The resilient profile", lists each.

- **Opt-in CoreDNS high availability for a cluster of three or more nodes.**
  `apps.corednsHa.enabled: true` (off by default, `provisional`) renders a
  HorizontalPodAutoscaler with a replica floor and a PodDisruptionBudget with
  `maxUnavailable: 1` on the distribution's CoreDNS, both in `kube-system`, and
  nothing else: the Deployment and its ConfigMap stay the distribution's, and
  the autoscaler raises the Deployment again after k3s puts it back to one
  replica. The `corednsHa` block sets the floor (`minReplicas`, 2), the ceiling
  (`maxReplicas`, 3), `cpuTargetUtilization` (80) and the target
  (`deployment: coredns`, `podLabels: k8s-app: kube-dns`, the k3s names). The
  render refuses a floor under 2 and says why (a single CoreDNS pod makes the
  budget a no-op: a drain evicts the only DNS server), and refuses a ceiling
  below the floor, an empty Deployment name and an empty pod selector. These are
  the first Tockmox-authored objects in `kube-system`; the default ArgoCD
  project allows them, a restricted AppProject needs `kube-system` as a
  destination. A stock render is unchanged. See `docs/deployment/sizing.md`, "DNS
  in the HA tier", for what to check on a distribution other than k3s. **Not
  proven:** the floor across a k3s restart and a drain on several nodes on a
  cluster built from this chart.

- **Six documentation pages are executed on every pull request and push, with no
  cluster.** The new `docs-no-cluster` workflow runs
  `tests/executed-docs/pages-no-cluster.sh`: every `bash` block on
  `values-contract.md`, `customising.md`, `capabilities.md`, `configuration.md`,
  `platform-management.md` and `verify.md` is extracted by the harness's own
  `extract-block.sh` and run, and what it prints is checked against the success
  condition the page states (`retention_period: 720h`, a second object count that
  is lower, a delta of 4, `Good "git" signature for jeff@maaks.com`). 24 of the 31
  blocks run; the other 7 need a cluster or the network and are named as skipped in
  the log. The script counts each page's fences, so a block added to one of the
  pages without a decision turns the job red. `verify.md` runs against a fixture
  repository and a throwaway key, not a published tag. The job's first run found
  two blocks that failed as printed, and both are fixed: the two rung 1 renders in
  `customising.md` now pass `--set global.storageClass=longhorn`, and the
  `harbor_netpol` comparison in `configuration.md` renders against
  `ci/values.yaml`, which carries the node sources the policy layer has required
  since 0.8.0 (it printed `0` and an error before). `tests/executed-docs/INVENTORY.md`
  now records the 2026-10-28 rulings as written exceptions (section E1), restates
  the card's "7 of N paths" as counts with the command for each, and
  `tools/doc-claims.txt` pins three of them. It also runs inside `tools/check-all.sh`.

- **Platform Management shows the agents' cases.** With
  `features.platform.specialistsUrl` set to a specialist host (and
  `secrets.platformSpecialistsToken` for its read-only caller), `/platform/cases`
  lists every incident, problem, change and known error the Service Desk holds:
  what each waits on (you, an agent, a linked record), since when, and which
  agents worked it; each role's page lists its pending and recently closed
  cases, and a case page shows every step with no model-written text. The role
  catalog gains a generated `specialists` field
  (`tools/gen-platform-specialists.py`) and `/platform/specialists` shows which
  are built and which the host serves. Off unless the URL is set. See
  `docs/administration/platform-management.md`, "Cases".
- **Every mlx-lm instance on an AI node serves only its own model.** The toolkit
  now starts `mlx_lm.server` under a request guard: a request naming another
  model is answered 404 and one naming adapters or a draft model 400, with
  nothing loaded, and `/v1/models` lists only the instance's id. The new
  `engines.mlx-lm.maxOutputTokens` caps what one request can generate (mlx-lm
  otherwise lets a request's `max_tokens` replace `--max-tokens`). The instances
  restart once on the first converge. The guard wraps internal mlx-lm handlers,
  so it runs only on a release the toolkit tested it on (0.32.2); pinning
  another release stops the converge. See `docs/administration/ai-nodes.md`,
  "The mlx-lm request guard".
- **AI nodes can run mlx-lm with a vetted toolkit patch.** `engines.mlx-lm.patches`
  names patches the toolkit ships for exactly the pinned release; each change
  starts from a clean reinstall and restarts the instances once, and a name with
  no patch for the pinned version stops the converge. The first,
  `batch-decode-eval-cache` for 0.32.2, stops batched engines dying at Metal's
  resource limit under sustained load. See `docs/administration/ai-nodes.md`,
  "Engine patches".
- **Prometheus, Alertmanager, Longhorn and the Traefik dashboard can be routed
  behind Authentik (forward-auth).** Each is still off by default. Turning one on
  takes two values: `sso.forwardAuth.apps.<console>.enabled` in the identity
  layer (a per-console proxy provider, tile and group binding, `admin` by
  default) and `ingress.apps.<console>.enabled` in the layer that serves it. The
  Traefik dashboard gets its own Host-matched route (`ingress.apps.traefik`,
  platform layer); the port-forward break-glass stays. A route turned on with
  the identity capability off fails the render; `forwardAuth: false` routes it
  without Authentik. Once any console is on, the identity layer owns the embedded
  outpost's provider list: name your own proxy providers in
  `sso.forwardAuth.keepProviders` or they are detached. See
  `docs/administration/identity.md`, "Consoles behind forward-auth".
- **The Tockmox UI can be registered by the identity layer** with
  `sso.apps.tockmoxUi.enabled: true` (off by default): a blueprint with the
  invalidation flow that makes Sign out end the Authentik session and the
  post-logout redirect URI. It needs `TOCKMOX_UI_CLIENT_SECRET` in a new
  `tockmox-sso-tockmox-ui` Secret in the Authentik namespace first, or every SSO
  blueprint stops applying; `tools/mint-secrets.sh --with-tockmox-ui` writes it.
  `docs/administration/tockmox-ui.md` has the order and the command for an
  install minted before 0.9.0.
- **An Argo CD portal tile, off by default** (`sso.links.argocd`), and a recipe
  for giving Argo CD a hostname and Authentik sign-in in
  `docs/administration/argocd.md`.
- **Signing out is documented per console** in
  `docs/administration/identity.md`: signing out of Authentik does not sign you
  out of the consoles, and the page says what does.

- **AI nodes can be managed from git (experimental).** `ai-node/` is
  `tockmox-ai-node`: a bootstrap script and a converger that keep an
  Apple-silicon Mac's engines, firewall, memory ceiling and model store at what
  the site repo says. Desired state is generated from `inferenceNodes` and
  `modelLifecycle` into `ai-nodes/<id>/desired.yaml`
  (`python -m app.ai_nodes render`, with a stale check for CI). The node pulls,
  verifies commit signatures against signers pinned at bootstrap (warn first,
  then enforce) and has no listening control port. Linux nodes are not
  supported yet. See `docs/administration/ai-nodes.md`.
- **The Tockmox UI can enroll a Mac and show its convergence.** Adding an Apple
  silicon node offers "Enroll for GitOps": the bootstrap one-liner, the
  inventory change with `management: {enrolled: true}`, and the node's
  `ai-node.yaml`. Enrolled nodes get Convergence and Readiness panels read from
  Prometheus (a node that has not reported reads Unknown) and three alerts.
  Import-only nodes are unchanged. New engine ids `omlx` and `vllm-mlx`; M5
  hardware presets.
- **Model lifecycle: the Models page now recommends candidates per alias class
  for a node,** with the memory arithmetic shown (exact weights and cache from
  the watcher's new `sizes` section, or an estimate it labels), and never
  admits anything itself. Moving a model between nodes is a re-placement that
  no longer retires it, a brand-new alias is promoted on absolute bars,
  verdicts hash the result files they cite and CI recomputes the hashes, and
  the PR opener can open evidence PRs under `evals/`. New: `watch.sizes`,
  `recommend`, `resultsDir`. The watcher makes two more Hugging Face requests
  per model.
- **A NOC overview board, `Tockmox / Overview`.** One page for whether the
  platform is working, how full it is, and what AI costs: a verdict that needs
  Alertmanager's Watchdog (Unknown, never green, when the alert pipeline is
  down), alerts, GitOps, scrape and probe health, nodes, restore-drill age,
  capacity, certificate expiry, the share of AI requests served locally,
  frontier spend, gateway errors and latency, key budget, and restricted
  traffic served off-site. Absent metrics read grey, not 0. Generated by
  `tools/gen-dashboard-overview.py`. See `docs/operations/monitoring.md`.
- **Platform Management (experimental, off by default).** A read-only page in
  the Tockmox UI, `/platform`, that shows the platform's operations as roles
  named after ITIL 4 practices (a Platform Manager leading Incident, Capacity,
  Continuity and others), the scheduled work each owns and the numbers each
  watches. Absent data reads Unknown, never healthy; work no role owns is
  listed. Turn it on with `tockmoxUi.config.features.platform.enabled`; it adds
  one Kubernetes permission (list on Argo CronWorkflows), and nothing when off.
  A site can replace the catalog (`tockmoxUi.platformCatalog.configMap`) and
  connect an agent ledger (`ledgerUrl`, `secrets.platformLedgerToken`). Tockmox
  still ships no agent. See `docs/administration/platform-management.md`.
- **The kured reboot gate has a printed answer and a check.**
  `docs/operations/monitoring.md` gives the `alertFilterRegexp` to use, built
  from one `block` or `pass` decision per alert Tockmox authors
  (`tools/kured-gate.txt`). `tools/check-kured-gate.sh` fails the build when an
  alert has no decision, when a decision names an alert that is gone, or when the
  printed regexp drifts. Defaults are unchanged: the gate stays off until a site
  sets `prometheusUrl` and the regexp.
- **Two CloudNativePG alerts.** `TockmoxCNPGInstancesNotReady` fires when a
  cluster has fewer ready instances than it asks for, including when none is
  ready. `TockmoxCNPGScrapeTargetAbsent` fires when a cluster exists and has
  no Prometheus scrape target. A hibernated cluster fires the first.
  kube-state-metrics gains `tockmox_cnpg_cluster_desired_instances`. The first
  is a `block` in the kured reboot gate.
- **Loki's single replica is documented, with a way past it.** Loki stays one
  pod on a local volume by default, and the Loki chart already refuses a second
  replica on the filesystem. `ci/values-loki-ha.yaml` is three replicas on an
  object store such as the shipped Garage, and `tools/check-loki-ha.sh` renders
  it. No lab run has shown it surviving a node loss yet. See
  `docs/operations/monitoring.md`.

- **A deployment-shape table says which shape a release gate runs.**
  [`docs/deployment/deployment-shapes.md`](docs/deployment/deployment-shapes.md)
  sorts every way of running Tockmox into three rows: **gated** (one shape, a
  single node on openSUSE MicroOS with k3s as a virtual machine on SUSE
  Harvester, x86_64), **documented, not gated** (the three-node HA tier, a
  single conventional Linux node, an existing cluster, the other hypervisors)
  and **neither** (Proxmox/KVM, Tockmox on OpenShift itself, managed cloud,
  arm64). Every install page that names a shape now links to it, and
  `tools/doc-claims.txt` fails when a page that names one does not. Pages that
  called Proxmox or a cloud "supported" or "tested" no longer do. The platform
  chart's README listed components it does not contain (kube-vip, CoreDNS
  tuning) and omitted ones it does; it now lists what the chart renders.
  Nothing to do on upgrade.

- **Bring your own certificate authority is a documented path.**
  [`bring-your-own-ca.md`](docs/administration/bring-your-own-ca.md) seals an
  operator's CA key into the site repository, applies a ClusterIssuer named
  `site-ca`, points `global.certIssuer` at it and proves the result, with no
  chart change. It says what a rebuilt cluster does to the chart's own CA
  (mints a new one, so every trusting machine must re-trust) and why a supplied
  CA avoids that. The procedure has not been run by the executed-docs harness
  or by hand; the page says so under "What is not certified here".
- **A second-site disaster-recovery runbook, and an inventory of every
  executable path the docs instruct.**
  [`second-site-dr.md`](docs/operations/second-site-dr.md) rebuilds Tockmox on a
  second site from the object store and the escrowed sealed-secrets key, using
  the databases' recovery switches (`modelGateway.database.recovery.*`,
  `identity.database.recovery.*`), with a readiness check to run before the
  disaster and a section on what is not certified. It has not been executed on a
  second cluster.
  [`tests/executed-docs/INVENTORY.md`](tests/executed-docs/INVENTORY.md) now has
  one row for each of the 42 pages that carry bash blocks (462 blocks): 10 are
  partly executed, 2 are written exceptions, 30 are open, none is executed end to
  end.
  Nothing to do on upgrade.

- **An alert pack for components the product ships: logs, the metrics volume,
  and (opt-in) the model gateway.** One `PrometheusRule`,
  `tockmox-alert-pack`, in the observability layer, ported from rules a running
  site had already proven. `TockmoxLokiNotIngesting` fires when no log line has
  reached Loki for 15 minutes, by rate or by the series being gone; it measures
  the pipeline and not a pod, so a Loki pod restarting cannot reset it.
  `TockmoxLokiIngestionCollapsed` catches the partial break (under a tenth of
  the 6-hour baseline for 30 minutes). `TockmoxPrometheusTSDBVolumeTroughRising`
  fires when the 3-day minimum fill of the Prometheus volume is above 82%
  (`alertPack.prometheusTsdb.troughThreshold`): a metrics volume ramps and is cut
  back by retention, so an instantaneous "90% full" never fires and a rising
  trough is the leak. The model-gateway group (`TockmoxLiteLLMDown`,
  `TockmoxLiteLLMMetricsAbsent`, `TockmoxLiteLLMHighErrorRate`,
  `TockmoxLiteLLMHighLatencyP95`) is off until `alertPack.litellm.enabled`,
  because it reads the gateway's `/metrics`, which nothing scrapes by default;
  switched on without the scrape, `TockmoxLiteLLMMetricsAbsent` fires instead of
  the rules sitting quiet. Every rule is classified in `tools/kured-gate.txt`
  and has a both-directions case under `tests/rules/`.

- **The Security Posture Probe's promises are written as data, and a gate holds
  them.** `addons/posture-probe/addon.yaml` is the first-party add-on manifest:
  that the add-on is off by default, ships no code the admin console would run
  and adds no route to the cluster, what its Kubernetes access is (read-only,
  and the safety gate that proves it), what it leaves behind when removed, and
  what it gives the platform (nothing to scrape or alert on). The format is in
  `addons/README.md`; it is a first-party contract, not an interface for writing
  your own. `tools/check-addon-manifest.sh` checks the manifest against the
  chart and its render, and refuses a field the format does not name.
- **Add-on settings keys carry a stability tier and a dated ruling, like a
  layer's.** `tools/check-values-tiers.sh` now reads
  `addons/*/chart/values.schema.json` beside the layers' schemas, so a posture
  probe key with no tier, no ruling or an overdue re-rule is refused, and a
  `stable` one does not move unannounced. All the probe's keys are marked
  `experimental`, which they already were in prose.

- **The five things a disconnected install needs are declared in one file.**
  `tools/airgap-manifest.yaml` names the five dependencies that
  `docs/deployment/airgap.md` lists: the images, the upstream Helm subcharts,
  the three prerequisites, the Tockmox charts repository and your site
  repository. The table at the top of that page is now generated from it
  (`tools/check-airgap-manifest.sh --write`), with the image and dependency
  counts read from `images.txt` and the `Chart.yaml` files.
  `tools/check-airgap-manifest.sh` reports what the manifest names that the tree
  or the page lacks: a tool that does not exist, a step heading that moved, a
  prerequisite its step never mentions. It reads the repository and nothing
  else, and it is a list, not an offline bundle.
- **The executed-docs throwaway cluster can run with the registry mirror as its
  only registry.** `TOCKMOX_REGISTRY_MODE=nofallback` writes the mirror as the
  sole endpoint for docker.io, quay.io, ghcr.io and registry.k8s.io, tells k3s
  not to append the upstream endpoint, and points the registries' names at an
  unroutable address while one firewall rule counts every attempt to reach it
  (`TOCKMOX_UPSTREAM_DENY=edge` leaves that denying and counting to the network's
  own firewall instead, for a segment that already logs it).
  `throwaway-cluster.sh mirror-proof` prints `PASS` only when the node is
  configured that way and the counter is zero. The default (`cache`, upstream as
  the mirror's fallback) is unchanged, byte for byte, and supports "pulls are
  cached" and nothing more. No provision has been run in the new mode yet.

- **A namespace guard, off by default (experimental).** `apps.namespace_guard.enabled`
  adds one `ValidatingAdmissionPolicy`, `tockmox-namespace-guard`, that refuses a
  `CREATE` in a namespace the policy layer manages unless the requester is Argo
  CD, `kube-system`, a ServiceAccount of a namespace the chart itself creates or
  names (derived from `namespaces`, so a renamed namespace moves with it), a
  `system:` identity that is not a ServiceAccount (not `system:anonymous`), or
  `system:masters`. A site adds a legitimate caller under `namespaceGuard`
  (`extraExemptServiceAccountNamespaces`, `extraExemptUsers`,
  `extraExemptGroups`). It ships in Warn (`["Audit", "Warn"]`, `failurePolicy:
  Ignore`): nothing is refused until a site reads what it would have refused and
  sets `namespaceGuard.validationActions` to `["Deny"]`. `tools/check-namespace-guard.sh`
  evaluates the expression against every ServiceAccount the nine layers ship.
  See `docs/administration/namespace-guard.md`.

- **`global.airGapped` says a site has no route out, and the model gateway then
  uses the price map bundled in LiteLLM's image.** LiteLLM fetches its model
  price map from the internet each time it starts, which on a cut-off site is a
  denied connection on every start and restart. With `global.airGapped: true`,
  or `global.imageRegistry` set, the AI layer sets `LITELLM_LOCAL_MODEL_COST_MAP`
  for the proxy and the migrations Job through an optional ConfigMap,
  `tockmox-litellm-airgap-env`; a connected site keeps the live fetch and its
  newer prices. A site on the node-side containerd mirror leaves
  `global.imageRegistry` empty, so this key is what tells the charts it is cut
  off. It is declared, default `false`, in every layer's values and schema, and
  a preflight refuses an air-gapped site that replaces `litellm.extraEnvVars`
  without the entry. `tools/check-litellm-price-map.sh` renders the connected,
  `airGapped`, `imageRegistry` and both-set cases. The migrations Job, which the
  gateway chart names from a hash of its values, is created once under a new
  name on the first upgrade. **Action, for a site with no route out:** set
  `global.airGapped: true` under the `global:` block of your site values
  (docs/deployment/airgap.md, step 2).

- **A gate counts the vendored subchart archives.**
  `tools/check-vendored-charts.sh`, run by `tools/check-all.sh`, checks that
  every dependency declared in `charts/*/Chart.yaml` has its archive under
  `charts/*/charts/` at the declared version and that no undeclared archive is
  there, and its selftest goes red on a missing, an extra and a mis-versioned
  archive. It says so and skips where the dependencies are not fetched. It
  holds the line under the `TAG-vendored` archives a disconnected install's
  charts repository now carries (see Fixed).

### Changed

- **The chat console no longer offers administrators other people's chats.** Open
  WebUI lets every administrator open, search and export everybody's chats. Tockmox
  now closes those direct ways, on new installations and on upgrades. It is not a
  wall: a determined administrator still has other ways in, and
  docs/administration/identity.md lists them. **Action, if your administrators need
  the old way,** or used the console's export as a backup: set
  `openWebUI.adminChatAccess.enabled: true` and restart the console. **Action, if you
  set `open-webui.extraEnvFrom` yourself:** add the ConfigMap
  `tockmox-ai-openwebui-env` to your list, or nothing changes for you. Coming from
  0.8.7, the upgrade restarts the console by itself; coming from a 0.9.0 release
  candidate, restart it once.

- **With single sign-on, the chat console's own sign-up form now stays off, and a new
  site no longer joins chat accounts by email.** Open WebUI closes the form once it has
  an administrator, but forgot that at a restart, so the form could open again. The
  chart now sets it on every start. Single sign-on, existing local accounts and accounts
  an administrator adds still work. The installer also writes
  `sso.mergeAccountsByEmail: false` into a new site: a second person with an email that
  chat already knows is refused instead of sharing the first person's account. The
  chart's default stays `true`, so an existing site does not change. **Action, for every
  upgrade:** in the chat console, open **Admin Panel**, then **Users**, and look for
  accounts you do not recognise. The upgrade does not remove them. Delete the ones nobody
  claims; an account's chats go with it. **Action, if people sign up in the console itself:** on a
  site without Authentik, set `sso.enabled: false`; on a site with it, set
  `openWebUI.localSignUp.enabled: true`. **Action, coming from a 0.9.0 release
  candidate:** restart the console once; from 0.8.7 the upgrade does it. See
  docs/administration/identity.md, "The first Open WebUI account is an administrator".

- **The console greets a new installation with what works.** For a built-in
  forge's first 14 days, when the only open item is an off-site copy nobody has
  set up yet, Home says your platform is up and running and lists that one item.
  The alert, Status and every other warning are unchanged. The Models page opens
  with "No models yet" and a link while there is none, the Help menu is the word
  Help, the Platform menu starts with Settings, and the Tockmox
  tile on the portal shows the Tockmox logo, the gnome in the gear. The
  browser-tab icon stays the simpler drawing.

- **The Tockmox UI is on by default and is no longer marked experimental.** The
  features and actions that the entries below mark experimental keep that label.

- **Prisma's telemetry is off for the model gateway on every site.** LiteLLM
  runs the Prisma CLI for its migrations and when the proxy starts, and Prisma
  sends a version check and usage data to `checkpoint.prisma.io` unless
  `CHECKPOINT_DISABLE` is set. The AI layer now sets it in `litellm.envVars`,
  which reaches the proxy and the migrations Job, and a site's own
  `litellm.envVars` entries are merged with it. `tools/check-litellm-telemetry.sh`
  asserts it on the rendered workloads. Nothing to do on upgrade.

- **Grafana never checks grafana.com for plugin updates, and an air-gapped site
  makes no other plugin call there.** The observability layer's `grafana.ini`
  sets `check_for_plugin_updates = false` on every site, as it already does for
  Grafana's own version check. With `global.airGapped: true` or
  `global.imageRegistry` set it also sets `preinstall_disabled = true` and
  `public_key_retrieval_disabled = true`, so Grafana neither installs its
  built-in app plugins from grafana.com at start nor fetches the plugin signing
  key; an air-gapped Grafana therefore starts without those app plugins. A
  connected site keeps Grafana's defaults for both. `tools/check-grafana-airgap.sh`
  asserts all three keys on the rendered ConfigMap, connected and air-gapped.
  Nothing to do on upgrade.

- **Tockmox / Overview leads with AI.** The first row now answers "can the AI
  serve right now": a one-tile platform verdict (OK, warnings, critical or
  Unknown), local engines down, gate and gateway errors, gateway latency,
  restricted traffic served off-site and AI nodes on an unverified
  configuration. Share, requests by tier and spend follow, then Capacity, then
  Is it working?, then active alerts with how long each has fired. The gateway
  error and latency tiles read a day instead of 15 minutes, so a quiet site no
  longer reads "no traffic" most of the time. Tiles show their value, not their
  expression. A bookmark or kiosk URL to the board is unchanged.

- **The console's websocket state store is Valkey, not Redis 7.4.** The Open WebUI
  chart's default `redis:7.4` image is RSALv2/SSPLv1, which is not open source;
  `tockmox-ai` now pins `valkey/valkey` (BSD-3, the Linux Foundation fork), which is
  drop-in at this usage and holds no data, so the switch loses nothing
  (docs/third-party-licenses.md). A site that pinned the redis image in its own
  values keeps it.

- **The maintainer's App lane signs off at merge.** Changes opened by the `tockmox-engineer` GitHub App carry the maintainer's `Signed-off-by` on the squash that lands, added because he approved that exact head. `ci / secrets` skips the App's own commits in a pull request the App opened, and a new workflow, `signoff-on-main.yaml`, fails any commit that reaches `main` without a sign-off (and any App squash without the maintainer's). CONTRIBUTING.md, "Sign-off at merge".

- **From 0.9 a release's archive and `SHA256SUMS` are built by CI, with signed build provenance.** `.github/workflows/release-assets.yaml` runs when a Release is published: it refuses a tag that does not verify against `.gitsigners`, builds `tockmox-X.Y.Z.tar.gz` from the tag as before, and attaches it with `SHA256SUMS` and `tockmox-X.Y.Z.tar.gz.intoto.jsonl`, a Sigstore bundle carrying the archive's SLSA provenance (`gh attestation verify tockmox-X.Y.Z.tar.gz --repo tockmox/tockmox`). Verifying a release is unchanged: the signed tag first, the checksum for a downloaded archive. `tools/train-morning.sh` leaves both files to CI when the candidate's tree has the workflow, and builds them as before on `release-0.8`. RELEASING.md, "Checksums".

- **Release checks: a skip is not green.** `tools/check-all.sh --strict` and `tools/release-preflight.sh X.Y.Z --strict` exit 2 (BLOCKED) when nothing failed but something was skipped; without the flag both behave as before. check-all now writes a `.meta.json` beside its results naming the commit it ran on and whether the checkout was clean. The documented-block inventory prints under "Reports, not gates" instead of counting as a skipped gate, and under `--strict` the preflight's checksum step reads not applicable before the tag. `tools/train-morning.sh` requires check-all evidence for the candidate (the `check-all` workflow from 0.9, a strict results file on `release-0.8`), and after publishing it downloads the Release and checks `SHA256SUMS`, that the archive is `git archive` of the tagged commit, the gate report's signature, `images.txt` and, from 0.9, the provenance, before it reports DONE.

- **The Tockmox UI image installs its Python packages from a hashed lockfile,
  and both Python base images are pinned by digest.** `tockmox-ui/requirements.txt`
  is now a uv-compiled lockfile (the floors moved to `requirements.in`),
  installed with `--require-hashes`, so a build installs exactly the versions
  the tag names. Both Dockerfiles pin `python:3.15-alpine` by digest; Renovate
  moves the digest and the lockfile. A dark site's package mirror must serve
  PyPI's files. Nothing to do on upgrade. docs/administration/tockmox-ui.md,
  "Build the image".

- **`tools/check-all.sh` can run only what a change touches, or one share of
  the gates.** `--changed-from REF` runs the gates whose declared inputs
  (`tools/gate-inputs.yaml`) changed since REF, plus every gate that declares
  none; `--shard I/N` runs one of N parts balanced by measured time; every run
  writes `build/check-all-results.tsv`. With no arguments it runs every gate,
  as before. CI scopes and shards pull requests and runs every gate on pushes
  and nightly. Nothing to do on upgrade. CONTRIBUTING.md.

- **Platform Management groups what waits on you, filters its cases, and shows the organization one team at a time.** On the Overview, the cases waiting on you are grouped by what fired and what they ask, with the hosts counted: thirteen cases for one alert on six hosts are one row, "13 on 6 hosts", which opens the Cases page filtered to exactly those thirteen; a case with no alert name, or alone in its group, stays its own row. The Cases page takes `team`, `state`, `wait`, `alert` and `ask` filters (a form on the page, and the links from the Overview), says how many of how many it shows, and shows nothing, never everything, for a value it does not know. The teams' tables move from the Overview to a new **Organization** page in the Platform rail (`/platform/organization?team=<id>`): one team at a time, active roles in a table, roles not started folded to one line; the Overview keeps one line per team. **Capabilities** in the rail carries a warning when a switch and what is deployed disagree, and Unknown when Argo CD does not answer. Release notes on About and Platform › Updates render through one macro. Nothing to do on upgrade. docs/administration/platform-management.md, "The pages".

- **Home answers "is it working?" in one sentence from the stack, and Status, AI and Platform draw trends.** For administrators, Home opens with **Everything is running.** or the worst part named with what is wrong, up to two chips that open those parts on Status, and the stack strip: one cell per band with its state and how many parts are OK, linking to that band. Members see the verdict as before. Status, AI › Models, AI › Inference nodes and Platform Management draw small trend panels (Status: the last 24 hours of alerts firing, scrape targets up, consoles reachable, the busiest node's memory, the fullest volume, the next certificate expiry; AI: calls, latency, errors and hosted spend through the gateway, engines healthy and restarting per node; Platform: days since a passing restore drill, alerts), and a part's drawer shows its own last 7 days. The panels are drawn by the UI as SVG with a text alternative, not embedded, so no Grafana, CSP or NetworkPolicy setting changes; each title links to its Grafana board. A query that fails, returns nothing or has gone stale reads **Unknown** with the reason, never a flat line at zero. The expressions live once, in `app/panels.yaml`; the new **Tockmox / Status** board (uid `tockmox-status`) is generated from the same file by `tools/gen-dashboard-status.py`, and a gate in `check-all.sh` keeps them equal. Prometheus is read once a minute per panel at most. Tockmox the gnome now appears at a few moments, one per screen (Home's verdict, the header of a page with nothing wrong, About, sign-in, and a new page for an address that does not exist), as decoration with `alt=""`. Nothing to do on upgrade. docs/administration/tockmox-ui.md, "Home", "Trends" and "The mascot".

- **Status draws the platform as a stack of parts, and every count is parts, not signals.** Your apps are at the top, what you provide (cluster and inference nodes) at the bottom, the Tockmox layers in between in sync-wave order, and Argo CD down the side. Every signal the UI reads (an Argo CD application, a firing alert, a scrape target down, a node not ready) sits on exactly one part, so four signals about one failing backup are one part that needs a look, on Status, in the page summary and on the health pill. Open a part for what is wrong, what else was checked, which sources answered, and where to go next (its Argo CD application, Grafana board and runbook, when you can open them); the drawer has its own address, `/status/<part>`, and works without JavaScript. **List** shows the same parts as a table, worst first; **Only problems** folds the OK parts. A signal no part claims shows in **Unplaced** at the top. A part reads Unknown, never OK, when nothing reports on it or its source did not answer. The stack is data (`app/stack.yaml`); a site extends it with `tockmoxUi.config.stack`, and an alert can name its part with the label `tockmox_component`. The old Problems table is gone; what each source said folds below the stack as **Sources, as read**. UI kit 0.4.1 (arrow keys within a `[data-roving]` list). Nothing to do on upgrade. docs/administration/tockmox-ui.md, "Status: the stack".

- **The Tockmox UI is organized in four sections, with health, help and your account on the right, and a light theme.** The top bar reads Home, Status, AI and Platform for administrators (Home alone for everyone else); AI and Platform list their pages in a rail on the left, chips on a narrow screen. On the right: a health pill on every administrator page (the worst state and the counts, linking to Status), a Help menu (the documentation, help for the page you are on, what this build contains, the recovery page, a problem report, About) and an account menu with Appearance and Sign out. The site name moves from the bar to the tab title and the footer; the version moves from Home's healthy line to the footer and the new **Help › About** page (`/about`, every signed-in user). The Version page is now **Platform › Updates** at `/platform/updates`; `/version` redirects there. Appearance offers System (the default, following your computer), Light and Dark, stored in the browser. The UI now loads one script, `/static/kit/shell.js`, from its own origin, before the stylesheets: it applies the theme before first paint and runs the header menus; without JavaScript the pages render dark and every link still works. The UI kit is 0.4.0 (the `utilities` and `rail` blocks, `shell.js`, the `appearance()` macro); an app that fills only the old `who` block renders as before. Nothing to do on upgrade. docs/administration/tockmox-ui.md, "Finding your way around".

- **The Models page opens with what needs you, then local models by node, then
  frontier models by provider, and build drift moved to the node page
 .** `/models` now starts with a Needs-you strip that lists only
  exceptions, each with one action: candidates waiting in the Inbox, a hosted
  model being retired, a candidate short of its passing count or ready to
  promote, an evaluation in progress and the leg it is on, and a node serving a
  build the catalog does not pin. With nothing to do, the strip is not drawn.
  Local models are grouped by inference node, with alias, model, build,
  engine and port, context, slots, max output and thinking per deployment; a
  setting the route does not state shows the engine default, labelled as one.
  A `-next` candidate sits under its alias, marked. Frontier models are grouped
  by provider and family (`claude-sonnet`, `gpt`), with price, spend and calls
  per model. The catalog and the upstream sources fold
  to one line each. The new-revision, quant and successor boxes, "Comparisons
  in progress" and "Builds on the nodes" are gone from `/models`: the Inbox and
  the Needs-you rows carry the first four, and the build table and its "Check
  builds on the nodes" button are now on `/nodes/<id>` ("Builds on this node").
  `POST /models/builds` is unchanged and takes an optional `next=<node id>` to
  say which node page to return to (`docs/administration/model-lifecycle.md`,
  "The Models page" and "Tunings").

- **The Models Inbox is one scannable row per candidate, with the detail on
  demand.** `/models/inbox` shows the reason tag, the model and one sentence,
  the node where it fits best with its predicted speed, the size, one primary
  action (Evaluate, or Review PR #N once an admit PR is open) and a small menu
  for Snooze 30 days, Dismiss and the upstream page. Open a row for the fit on
  each node, the licence, the self-reported hints and the admit PR. Filter
  chips split All, Local, Frontier, Snoozed and Dismissed (`?show=`), and the
  snoozed and dismissed candidates now have their own views in place of the
  hidden list at the foot. The per-source "Answered" rows are one quiet source
  health line at the foot. Plain HTML, no JavaScript; every button still only
  renders a change.

- **The candidate page draws a run as a pipeline of stages, and has a Re-run
  button.** `/models/c/<alias>` now shows the latest run as connected
  boxes with an arrow between each (Control, Smoke, Perf, Prefill, Tool calls,
  Quality, Verdict), each with its state and, once done, its key number read
  from the leg's recorded metrics (the leg's summary when a number was not
  recorded). The last five earlier runs list with their date, state, the
  reason each ended and a one-line mini pipeline. Re-run, offered only when
  the latest run is done or failed, renders the change that adds its run id to
  `modelLifecycle.runner.rerun`; nothing is written, you commit it, and the
  runner queues a new run on its next pass. The page still names no better
  model before the verdict. The per-leg table moved into a fold. Costs you
  nothing to adopt: no new values, and the runner is unchanged.

- **The eval gateway's model list carries data-class tags and tiers.** Node
  routes on the eval gateway gain `model_info.endpoint_tier: local` and the tags
  `restricted`, `internal`, `open` when they set none; hosted candidates gain the
  tag `open`. The eval gateway pod rolls once. A runner that sends no tags (any
  build before this one) is not fenced and keeps working, so the chart and the
  UI image can move in either order. The production gateway is unchanged.

- **One file pins the toolchain, and `tools/check-all.sh` holds you to it.**
  `mise.toml` names the Helm, kubeconform, shellcheck and gitleaks versions CI
  uses, and the Python minor version. `check-all.sh` stops before any gate when
  the tools on your PATH are different (`tools/toolchain.sh --check` names
  them), because a gate result from another Helm does not predict CI.
  `tools/dev-env.sh` installs the pinned tools (with mise, or from
  checksum-verified release assets on Linux x86_64) and the gates' Python
  packages from the new hashed lockfile `tools/requirements-gates.txt`; then
  `eval "$(tools/dev-env.sh --env)"`. The workflows read the same pins.

- **`tools/check-all.sh` needs a git clone and says so.** Run from an unpacked
  archive it now stops at once and asks for `git clone`, where it used to run a
  partial suite: several gates judge what git tracks, and outside a clone they
  crashed (`check-pipe-grep-q.py`) or passed having read nothing. Those gates
  report SKIPPED there now when run on their own, and
  `check-immutable-fields.sh` with no baseline tag is counted as skipped, not
  passed.

- **The model watcher's image defaults to the UI's.** An empty
  `modelLifecycle.watch.image` now runs the watcher in `tockmoxUi.image`, so a
  site that moves its UI build moves the watcher with it; the render refuses only
  when neither is set.

- **Promotion counts independent evidence, and `requiredPasses` defaults to 1
 .** A passing verdict now counts once per evidence key (candidate
  revision, eval set and its sha256, sampling, engine, node), so three reruns of
  one frozen set count once, not three times. `modelLifecycle.promotion.
  requiredPasses` keeps its name and now means independent passing evidence,
  default 1 (was 3 reruns). A site that set 3 now needs three verdicts that
  differ in something real. Verdicts may carry the new optional fields (`n`,
  `interval`, `label`, `sampling`, `engine`, `node`, `control` ...), each
  checked when present; a verdict without them parses as before, with an
  advisory where a known-bad control is missing.

- **LiteLLM updates wait three days before Renovate opens them on `main`, and a
  new gate refuses the compromised 1.107.0 image digests.** LiteLLM's release
  pipeline was hijacked on 2026-10-21 and v1.107.0 shipped a credential
  stealer. The AI-plane rule no longer takes LiteLLM (`litellm-helm` and the
  `ghcr.io/berriai/litellm-database` image) as it lands: it carries a three-day
  `minimumReleaseAge` there, so a release the vendor pulls is gone before a PR
  exists. Open WebUI keeps the no-soak rule, and the release line keeps its
  seven days. `tools/check-litellm-compromise.sh`, a `tools/check-all.sh` gate,
  fails when a known-bad digest (the list is `tools/litellm-bad-digests.txt`,
  with the full digests and the two 12-hex prefixes the vendor published for
  `litellm-database` and `litellm-non_root`) appears in `images.txt` or in any
  file outside the docs, and when a LiteLLM image is named at exactly the
  `1.107.0` or `v1.107.0` tag (images.txt pins LiteLLM by tag, so a bump to the
  bad version names no digest; `1.107.1` and pre-releases are untouched). Cost: a LiteLLM fix on `main` reaches
  a PR three days later than before, and a security alert still jumps the queue.

- **`tools/helm-deps.sh` works with no network when the tree already carries
  its subcharts.** When every layer's Chart.lock matches its Chart.yaml and
  every upstream archive is already in `charts/*/charts` at the locked version,
  it contacts no repository and only rebuilds `tockmox-common` from source; so
  `tools/check-all.sh` runs inside an airgap or a sandbox with no egress.
  Anything less (a missing archive, another version, a stale lock) takes the
  online path as before, and `HELM_DEPS_ONLINE=1` forces it. Self-test:
  `tools/helm-deps.sh --selftest`, now a gate in `check-all.sh`.
- **`tools/check-kubeconform.sh` (and the posture-probe gate's kubeconform
  step) validate offline against a local schema copy.** `KUBECONFORM_SCHEMA_DIR` names a directory laid out like
  kubernetes-json-schema (`master-standalone-strict/<kind>[-<group>]-<version>.json`);
  a kind it does not hold is skipped as an unpublished schema is online, and a
  run that validates nothing still fails. Without it, every fetch fails offline
  and reads as an error.
- **The documentation site's body text is Source Sans 3 as well,** so the
  whole site reads in the UI family; the previous body face's font files are
  removed.
- **The Tockmox UI, and the documentation site's headings, use Source Sans 3;
  the display face stays in the wordmark.** Pages follow one standard:
  problems first with healthy groups folded to a count, one answer at the top
  of a page, tables for sets and one status vocabulary (OK, Warning, Problem,
  Unknown). The tokens, stylesheet, page shell, status macros and fonts are
  now a shared kit in `ui-kit/` that the UI serves its own copy of
  (`ui-kit/README.md`); the UI's tests fail if that copy is edited in place.
  Fonts stay self-hosted. Nothing to do on upgrade.
- **Links are white and underlined, and buttons carry white text.** A primary
  button is white on a darker green (5.4:1) that darkens on hover; a secondary
  button is white on black with a grey border; the focus ring is white. Green
  is kept for the primary action and the OK state. The same change reaches the
  documentation site's links and buttons.
- **Every pull request runs `tools/check-all.sh` on Linux.** A new
  `check-all` workflow runs the whole local suite per pull request and on every
  push to `main` and `release-*`, so the gates `ci.yaml` has no step for are
  checked before merge rather than weekly. `portability-macos` stays weekly and
  on demand. The AI-node render gate now reports skipped, not failed, when the
  Python it is given cannot import the renderer.
- **Grafana files the boards in folders.** Tockmox's boards go in `Tockmox`,
  upstream's in `Kubernetes`, anything unannotated stays in General (the
  sidecar's `grafana_folder` annotation). Upgrading moves existing boards with
  their UIDs unchanged, so links and stars survive. Your own boards can name a
  folder with the same annotation. If you set Grafana's
  `default_home_dashboard_path` to a Tockmox board's file, the file is now under
  `/tmp/dashboards/Tockmox/`; update the path or the home page falls back to
  Grafana's default.

- **The air-gap runbook now covers updating, and the rollback section gives one
  way back.**
  [`airgap.md`](docs/deployment/airgap.md) has a new step 8: mirror the images
  once, then update every later release from your own mirror (ADR-0036, the
  REQ-0004 amendment), with a git bundle for the chart repository, a check that
  nothing is pulled from outside, and a note on when the previous release's
  images can go. The step is written from the procedure and has not been run on
  a disconnected install.
  [`upgrade.md`](docs/deployment/upgrade.md)'s Roll back section now gives one way
  back from 0.9.0: a full backup taken before the upgrade, restored. It was not run
  for this release, and the page says so.
  Nothing to do on upgrade.

- **The SMART exporter is rendered by `tockmox-exporters` instead of vendored.**
  The `prometheus-smartctl-exporter` subchart (0.17.1) could not take a namespace
  of its own and bound its ServiceAccount to a PodSecurityPolicy role, which no
  supported Kubernetes has. The template keeps the subchart's value keys
  (`prometheus-smartctl-exporter.*`), so a site's overrides keep their meaning; an
  `extraInstances` item's own `config` now wins over `common.config`, where the
  subchart let the common block overwrite it. The cost is that Renovate no longer
  tracks the subchart and an upstream template change must be carried by hand.

- **Open WebUI 0.12.4 and LiteLLM (litellm-helm) 1.106.5.** Open WebUI 0.12.4 carries
  security fixes upstream says it will publish advisories for after CVE assignment; update
  promptly. Open WebUI's `LICENSE` at `v0.12.4` is byte-identical to `v0.12.3`, so the
  licence terms in `docs/frontend-posture.md` stand. The image pin moved to the `v0.12.4`
  tag, which upstream publishes as the same digest as `0.12.4`.
- **Open WebUI 0.12.5.** Upstream again ships security fixes whose advisories follow CVE
  assignment; update promptly. Open WebUI's `LICENSE` at `v0.12.5` is byte-identical to
  `v0.12.4` (both sha256 `5f1bd74c48bf13ab0f82e177ad9e637313b92533d20ead2593d49347a47fc232`,
  checked 2026-10-29), so the licence terms in `docs/frontend-posture.md` stand.
- **Open WebUI 0.13.3.** Upstream ships security fixes whose advisories follow CVE
  assignment; update promptly. It also migrates the database forward: two new tables
  (`auth_session`, `chat_view_state`) and three indexes on the channel message tables, all
  additive. 0.13.0's migrations do not know those revisions, so treat a rollback as a
  database restore, not an image swap. The pre-upgrade backup hook takes that backup when Open WebUI runs on
  CloudNativePG (`modelGateway.upgradeBackup.openWebuiClusterName`); on the SQLite default
  it is the volume's own backup. Upstream's retrieval defaults move where a site sets
  nothing: `RAG_TOP_K` and `RAG_TOP_K_RERANKER` from 3 to 10, and `CHUNK_SIZE` from 1000 to
  1024 for files processed from now on. Tockmox sets none of the three, so a site that
  relies on the old values sets them in its Open WebUI env. The `LICENSE` at `v0.13.3` is
  byte-identical to `v0.13.0` (sha256 `5f1bd74c48bf13ab0f82e177ad9e637313b92533d20ead2593d49347a47fc232`, checked 2026-11-09), so the licence terms
  in `docs/frontend-posture.md` stand. The chart runs Open WebUI as a single-replica StatefulSet, so two
  versions never run at once; a site that raised its replica count scales to one before the upgrade.
- **An Open WebUI version change copies its database first, and is refused without a
  good copy.** Open WebUI's default database is a SQLite file on its volume, which the
  pre-upgrade backup hook could not back up. The hook now copies it inside the console's
  running pod with SQLite's online backup, opens the copy, checks it, and fails the sync
  with nothing of the new version applied if any of that fails. It runs with data
  protection declined too, because it needs no object store. The copies stay on the
  console's volume, two by default (`modelGateway.upgradeBackup.openWebuiFile.keep`): they
  undo an upgrade and do not survive losing the volume. A console on CloudNativePG keeps
  the CNPG step, and one that moved there without naming its Cluster is refused. The
  hook's Role may now run a command in the console's one pod. **Action:** leave room on the
  console's volume for one more copy of its database; a site that runs the console as a
  Deployment sets `modelGateway.upgradeBackup.openWebuiFile.enabled: false` and backs it up
  itself. Restore: `docs/operations/backup-restore.md`, "Restore the console's database".
- **Open WebUI 0.14.3: one way, and everyone signs in again.** Upstream marks 0.14.2 and
  0.14.3 as carrying security fixes; update promptly. The database changes when 0.14 first
  starts and an older version does not start on it, so going back is a restore, not an
  image swap. Browser sessions end once. "Open WebUI Access" is now off for connected
  machines with no saved choice, so commands and coding agents there stop acting as the
  user's account until an admin turns it on. The `LICENSE` at `v0.14.3` is byte-identical
  to `v0.13.4`, so the licence terms in `docs/frontend-posture.md` stand. **Action:** read
  "Open WebUI 0.14 does not go back without a restore" in `docs/deployment/upgrade.md`.
- **Open WebUI 0.13.4, chart 18.4.0.** No new database revision: `v0.13.4` carries the same
  72 Alembic revisions as `v0.13.3`. On first start it turns the image generation settings
  into image connections and, with persistent config on, stops reading the image variables;
  Tockmox sets none of them and runs with `ENABLE_PERSISTENT_CONFIG=False`. Upstream removes
  Direct Connections (`ENABLE_DIRECT_CONNECTIONS`, `ENABLE_DIRECT_INTEGRATIONS` and the
  Direct Tool Servers permission): models and tool servers a user added under their own
  Settings no longer appear, and upstream moves them to its Tether desktop app. Tockmox sets
  none of those. Upstream does not say whether 0.13.3 reads the converted image settings, so
  treat a rollback as a database restore, as for 0.13.3. Chart 18.4.0 moves only
  `appVersion`; its `values.yaml` and templates are byte-identical to 18.0.0. The `LICENSE`
  at `v0.13.4` is byte-identical to `v0.13.3` (sha256 `5f1bd74c48bf13ab0f82e177ad9e637313b92533d20ead2593d49347a47fc232`, checked 2026-11-18), so the licence terms
  in `docs/frontend-posture.md` stand.

- **Non-major dependency refresh.** kube-prometheus-stack 92.18.0 to 92.22.0 (Prometheus
  Operator v0.95.x, node-exporter chart v5, which now runs node-exporter with RuntimeDefault
  seccomp, no capabilities and no privilege escalation), Loki chart 21.0.0 to 21.6.7 (Loki
  3.7.11; the gateway image moves from `nginxinc/nginx-unprivileged` to
  `nginx/nginx-unprivileged`, so a mirror that lists images by name takes the new path), Alloy
  v1.23.0, the blackbox and SNMP exporter charts, Traefik chart 42.4.3, apprise 2.4.0, the
  alert bridge on `python:3.15-slim`, and docs-site build packages. Traefik's image now
  follows `global.imageRegistry`, so the
  air-gap gate carries 21 exemptions, not 22, and a fallback-path site no longer wires
  Traefik's registry by hand. The identity backup client moves to `postgres:17.12-bookworm`,
  and the bundled PostgreSQL server pin moves with it from `17.11-bookworm`, a patch release
  on the same Debian, so the two stay one image (check-identity-seams S10) and nothing is
  reindexed. The bundled server is off by default; an install still running it takes a
  PostgreSQL patch restart.

### Fixed

- **Help opens documentation that is there.** On a site that had not published its
  documentation, **Documentation** and **Help for this page** opened a page that said so, or
  the object store's bare "404 Not Found". Now both open the public repository, at the
  version you run, until `tools/publish-docs.sh` has put the documentation on your site. The
  console looks for it on your own documentation address, at most once a minute, and contacts
  nothing outside the site. Without internet access, publish the documentation to use
  these links.

- **The first sign-in is one page, read from start to end.** Trusting the certificate and creating
  the administrator have a page of their own, which the installation opens at the right moment.
  Optional steps and older notes left the installation page. No command changed, and old links work.

- **The console's pages read better after an action.** The buttons in tables are the same
  shape as every other button, and on a phone each setting is a card with its button in
  view. The result of an action has a page of its own, so a reload shows it again. The
  console's access log lists sign-in callbacks by path, with the reason when one is refused.

- **A page for privacy: "What leaves my network?"** It lists what stays, what connects out by
  default or by your choice, how to stop each one and how to check.

- **"If something is down" gave commands for a namespace that does not exist.** It said
  `kubectl -n tockmox-ui`; the console runs in the AI layer's namespace. The page now takes
  every namespace from your install. It also starts from what you see, such as "I cannot
  sign in", and keeps the commands for last, each with a button to copy it.

- **The documentation menu follows the installation.** The five steps of a first installation
  stand together, in order. Long sections are in groups, the pages for coding agents are one
  section at the end, and the icon beside every page is gone.

- **Error pages look like Tockmox and say what to do.** A form that was refused, an address
  that takes no such request, and a fault in the console itself showed bare text. They are
  now pages with the logo and a next step. So are the documentation address before the
  documentation is published, and an address there that does not exist.

- **The console leads to the next step.** On Status, a part in trouble offers **What to do**
  before **Silence**, and Site repository now has its steps. **Add your first one** on Models
  opens the steps for a running site, in your own documentation once it is published. **How
  admission and promotion work** is a link that a keyboard and a finger can open. On a phone,
  Platform and Budget pages no longer slide sideways.

- **"Adding an application" is on the documentation site.** It was left out of the build. The
  install page no longer explains what release candidates printed.

- **Status says what is wrong in words, and Home's line has the right colour.** In **List**
  each row starts with a sentence and one next step; the alert rule's name and Argo CD's own
  words are under **Details**. An application that is stuck deleting, or that Argo CD has not
  checked for long, says so and since when. On a phone each part is a card. The line under
  Home's verdict was always green; it now has the colour of what the verdict says.

- **The Tockmox name shows on the sign-in page in light mode.** It was pale grey on white. The
  page now takes a dark or a pale one, by its theme. If you replaced the marks with your own,
  there is nothing to do: your `tockmox-lockup-horizontal-steel.svg` is still shown, in both
  themes. To have one for each, put `tockmox-lockup-light.svg` and `tockmox-lockup-dark.svg` in
  `charts/tockmox-identity/brand/` and remove the old file.

- **Home says when chat has no model.** While no model is set up and nothing is wrong, Home
  lists **a model for chat** as a thing left to set up, with a link to Models.

- **Home says what is wrong in words.** It led with the alert rule's name; it now leads with
  the alert's own sentence. The name is on Status.

- **Platform › Capabilities is now Platform › Settings.** One page holds every switch, what
  is running, who changed a switch last and any change that waits. The old address,
  `/capabilities`, leads to it.

- **Home tells people who are not administrators what concerns them.** It says that the
  platform is running, has a problem, or cannot be read, and when to tell an administrator.
  It no longer counts alerts they cannot open.

- **The console says it in plain words.** Settings, Changes, Site history,
  Identity, Models and Nodes say what a change does, not how it travels. On
  Settings, the key and the file behind each setting are at the foot of the page, under **Show where these are set**. "Managed in git" now reads "Set by hand". Saving
  still approves the change in your name, and no tests run on it first.

- **"Last checked" on Updates is about the update check.** With the check off, it showed the
  state of Argo CD. The Help menu no longer lists the About page twice.

- **No more Gateway Timeout while the console restarts.** A Save that changes the console's
  own settings restarts it, and a page opened in that moment could wait 30 seconds and
  fail. The old pod now answers for five seconds more.

- **Making the chat key by hand is gentler.** On the install page, the request for
  the key now runs inside the model gateway's own pod, so the master key is no
  longer read to your workstation or written into a new pod. The command that
  stores the new key no longer puts it on a command line.

- **Two commands on the install page are gentler.** The test alert now uses the
  token the alert server already holds, so it is no longer copied to your
  workstation. The command that lets every user see the models now grants only
  models that have no saved settings, and leaves the access list of every other
  model as it is; run again, it no longer replaces a list you set yourself.

- **Several pages said things that were no longer true.** The AI layer's page said the
  model gateway is off by default; it has been on since 0.8.0. The air-gap and registry
  pages said Tockmox publishes no image; it publishes the console's. Four pages said
  that upgrades are not tested; each 0.8 release was upgraded from the one before it.
  The list of integration points for your own applications, planned for 0.9.0, is not
  in it (docs/administration/values-contract.md).

- **The installer says when bash is too old.** macOS ships bash 3.2, and the installer
  failed on it halfway. It now stops before it writes anything and prints the command
  that installs a newer one. The prerequisites page lists bash for macOS
  (docs/deployment/prerequisites.md).

- **Moving a site into the built-in forge finishes the job, and says less.** With
  `--no-offsite-copy`, `move-in-forge` ended as a success without connecting the forge's
  sign-in, so nobody could save a change in the console. It now connects the sign-in
  itself. If that does not work, it says so, prints the command that finishes it, and
  exits with code 2. It no longer prints steps that it does for you, ends with one
  **Done**, names the forge's real address, and causes no `kubectl` warning about a
  missing annotation. A recovery kit without the sealing key now comes with the command
  that backs up that key, and `bootstrap-forge` speaks of restarting the Authentik worker
  only when it runs (docs/administration/site-forge.md, "Move a running site in").

- **Turning a capability off no longer deletes your data.** Until now, turning off
  Private AI removed the chat console's volume and the model gateway's database,
  and turning off metrics or alerts removed Grafana's or ntfy's volume. Turning it
  on again started empty. Now the volumes and databases stay, and are found again.
  A database that stays keeps running; docs/administration/capabilities.md says how
  to delete it for good. **Still deleted:** turning off backups removes every
  `VolumeSnapshot` and backup `ObjectStore` in the cluster. **Action:** do not turn a
  capability off in the same change as this upgrade; the protection starts with the
  first sync of 0.9.0.

- **Turning Workflow automation off now works.** It changed nothing before: Argo CD
  refuses to empty an application, and everything kept running. The programs now go and
  your workflows stay. Turning off metrics, logs and alerts no longer risks your own
  `ServiceMonitor` and `PrometheusRule` objects: the definitions they need stay.
  **Action, only if you turned Workflow automation off before:** this upgrade removes
  it. If workflows are left, `tockmox-devops` stops first and prints the command that
  keeps them.

- **ntfy v2.38.4, from v2.36.0 in 0.8.7.** Upstream marks v2.38.1 to v2.38.4 as
  security releases. In the way Tockmox runs ntfy, two fixes matter: a client can no
  longer hide its address behind a proxy to get around the rate and login limits, and
  a crafted message template from someone allowed to publish can no longer crash the
  server or use up its memory.
  Templates sent with a message can no longer use `html`, `js` or `urlquery`, and
  `printf` takes plain directives only. **Action:** none, unless you publish with
  templates of your own, set `notifications.ntfy.image` yourself or mirror images by
  name; then check the templates, or take v2.38.4.

- **A database you restore in a namespace of your own can become healthy.** The
  adding-an-application page let the CloudNativePG operator reach one database by
  name, so a copy restored beside it, under a new name, stayed at `Instance Status
  Extraction Error`. The page now selects every CloudNativePG database in the
  namespace, as the shipped namespaces do. **Action, if you added an application
  with a database by that page:** in its `allow-cnpg-operator` policy, replace
  `cnpg.io/cluster: <name>` with `cnpg.io/podRole: instance`
  (docs/operations/backup-restore.md, step 5).
- **A forge repair no longer deletes other repositories without asking.**
  `repair-forge` replaces the built-in forge's whole volume and brings back only
  `tockmox/site`. It now stops, names them and changes nothing when the forge
  holds any other repository, or when it cannot list them. The new
  `--delete-other-repos` goes on. **Changed for a forge that is down with its
  volume still there:** `--force` alone no longer goes on; give both options
  (docs/administration/site-forge-recovery.md, "Repair only the forge").
- **`platformNetpol.nodeAddresses` is still optional.** The 0.8.6 notes planned to
  require it from 0.9.0; it stays a value you set yourself. **Action, if yours is
  empty:** set it ([upgrade](docs/deployment/upgrade.md)), or your whole LAN stays
  admitted to the platform namespace.

- **The air-gap image list holds the images an operator starts by itself.** Five
  joined `images.txt`: the Barman Cloud plugin's sidecar, without which every
  database pod with backups stayed in `ImagePullBackOff` on a site that pulls
  only from its mirror; the Argo Workflows executor; cert-manager's HTTP-01
  solver; and the SNMP and SMART exporters that `capabilities.hardwareTelemetry`
  turns on. A new gate, `tools/check-image-closure.sh`, fails the build when a
  chart names an image in any field that the list lacks. **Action, for a
  disconnected site:** mirror the new `images.txt` before you update, as
  docs/deployment/airgap.md step 8 says.
- **The installer refuses a malformed setting by name before it writes a
  site.** The address pool (a CIDR, a range, or a list of them), the namespaces
  (DNS-1123 labels, never `true` or a number), the issuer and storage classes,
  the timezone, the image registry and the two Argo CD switches are checked, and
  a class name YAML would read as a bool or number is quoted. A stock site is
  byte-identical. **Action:** a config that used `autoSync: True`, a bracketed
  IPv6 registry or a pool that is not a CIDR or range is now refused; correct
  the value.
- **The install scripts' closing advice fits what you have just done.**
  `mint-secrets.sh` no longer suggests saving the sealing key unencrypted in your
  home directory: it names the command that writes an encrypted copy, and its
  question shows the API server's address beside the context name. The installer
  suggests `--mode reuse` first, because fresh-install.md has already installed
  sealed-secrets, and the scripts say what the built-in forge does for you.
  **Action, if you once followed the old advice:** encrypt or delete
  `sealed-secrets-key-BACKUP.yaml` in your home directory.
- **The key backup's temporary file is made with `mktemp` and linked into
  place.** `bootstrap-secrets` no longer writes through a link planted at a
  guessable name, and no longer replaces a backup that appeared during the
  export: it discards the export and says so. Nothing to do on upgrade.
- **A cluster without Argo Workflows no longer reads its scheduled workflows as
  Unknown.** When the Kubernetes API answers 404 to the cluster-wide
  CronWorkflow list (the CRD is not installed, or another API version is
  served), the Platform pages show an empty "Scheduled workflows (Argo)" section
  with that reason, instead of `HTTP 404` and a counted source failure. Every
  other error on that list still reads Unknown. Nothing to do on upgrade.
- **An AI node's bootstrap runs on a fresh Mac with no hand step.**
  `ai-node/bootstrap-node.sh` installs the Command Line Tools headlessly before
  its first `git` call (a fresh Mac has only the stub, so even `--dry-run`
  stopped), makes the `tockmox` account's home directory that Homebrew needs,
  checks out a toolkit ref that is a branch other than the default (it failed
  with `'--detach' cannot be used with '-b'`), and shows the forge's GPG signers
  with Homebrew's `gpg` and stops on an empty list instead of asking you to pin
  keys it did not show. The converger uses its own account's home, so the
  documented `sudo -u tockmox ... tockmox-ai-node-converge` commands no longer
  fail writing into your home. Nothing to do on upgrade.
- **The overview's Platform tile shows its warning count.** With warnings firing
  it printed `warnings: ${__value.raw}`: Grafana prints a value mapping's text as
  written. The count now shows with the word as its unit (`11 warnings`), and
  `tools/gen-dashboard-overview.py` refuses a mapping text that holds a variable.
  The AI request tiles and the key-budget tile now say what they count: LiteLLM's
  own request counter reads low after a restart (each new series loses its first
  value to `increase()`), and a key's budget is reported only once that key is
  used, unless `litellm_settings.prometheus_initialize_budget_metrics` is true.
  Nothing to do on upgrade.
- **A restore or a power cycle no longer fires a missed CronJob slot into a cold
  cluster.** The console-key check, the model-gateway and Authentik restore
  drills and the Authentik database dump ran the slot they had missed as soon as
  the node came back, before the gateway, the CNPG webhook or the database
  answered; each failed, and its layer read Degraded until the next slot
  succeeded (up to a week for a drill, which also wrote a FAIL row to its
  register). Each now carries `startingDeadlineSeconds` (120 for the check, 300
  for the drills and the dump), so a slot missed by more than that is skipped and
  the next one runs on schedule. Nothing to do on upgrade; to run a skipped drill
  sooner, `kubectl create job --from=cronjob/<name>`.
- **The air-gap page shows how a node trusts a registry served from your internal
  CA.** Its `registries.yaml` block named the mirror but gave no node a way to
  trust the CA that signed it, so on a disconnected site every pull failed TLS
  (unknown CA) and the install sat with every pod in `ContainerCreating`; a
  connected rehearsal hides this, because containerd falls back to the upstream.
  The block now carries a `configs` entry with the registry host's `tls.ca_file`,
  and a new section places the CA on every node and checks one TLS round trip
  from the node before anything installs (docs/deployment/airgap.md, "Make every
  node trust your registry's CA"; docs/administration/external-integrations.md
  points at it). The test harness takes the CA as `TOCKMOX_REGISTRY_CA` and runs
  the same round trip before it installs. Nothing to do on upgrade; a site that
  already pulls through a registry on its own CA should add the entry before its
  next air-gapped install.
- **Three dashboard tiles say what they know on a quiet or freshly restored
  install.** Alert Delivery's "Since last delivered notification" read an age
  counted from 1970 (about 56 years) until the bridge's first delivery; it now
  reads "none since the bridge started". Backup & Restore Proof's
  "Recoverability window" never filled under the Barman Cloud plugin, because
  CNPG's `cnpg_collector_first_recoverability_point` reads 0 there; it now reads
  the plugin's own `barman_cloud_cloudnative_pg_io_first_recoverability_point`
  (CNPG's metric still counts for a cluster on the in-core path). "Hours since
  last identity dump" read "no identity dump job" both when the CronJob is absent
  and when it has never succeeded; the second now reads "no successful dump yet",
  in yellow (docs/operations/monitoring.md). Nothing to do on upgrade.
- **The move commands on the built-in forge page paste into bash.** Three
  `${KUBE_CONTEXT:?...}` guards, in docs/administration/site-forge.md ("Move a
  running site in", "Move to my own forge") and site-forge-recovery.md, held an
  apostrophe, which bash reads as an unclosed quote: the block stopped with a
  syntax error before it ran (zsh was not affected). Only the words changed.
  Nothing to do on upgrade.
- **`tools/check-all.sh` names a version-manager shim before a selftest fails
  on it.** A selftest that reruns a gate on a hermetic PATH, or from a fixture
  directory with a stub ahead of the real tool, fails when helm or python3 on
  PATH is a mise, asdf or pyenv shim ("shim fallback recursion"), and nothing
  said so until the selftest's own output. The run now prints a note up front
  naming each such shim, and a python3 that imports yaml in the checkout but
  not from outside it, with how to put the real tools first (`mise exec --
  ./tools/check-all.sh`). A note, not a refusal. `tools/lib/tool-runs.sh` gains
  `tool_shim`, with selftest cases.
- **One 429 from the Kubernetes API no longer leaves the Platform pages reading Unknown.** The API
  server's priority and fairness answers 429, with a Retry-After, when the priority level a request
  lands in is full for a moment. The console read each source once per page view, so a single 429 on
  the cluster-wide CronWorkflows list made every role's scheduled work read Unknown, with "last
  answered" giving the age of the last page view that worked. The console's Kubernetes reads now
  retry a 429 twice, waiting what Retry-After asks for and never longer than 2 seconds or the source
  timeout; a third 429 reads as any failure does, Unknown with the last good answer and its age.
  Nothing else is retried. Nothing to do on upgrade.
- **Restore-drill age read nothing, or the best case.** The Status board and the
  Tockmox UI selected Jobs named `*restore-drill*`, which no shipped drill
  creates (drill CronJobs are `<database>-drill`), so the panel was always
  empty; the Overview and Backup and Restore Proof showed the newest passing
  drill, so one fresh drill hid another that had stopped passing. All four now
  read the drill that passed longest ago, from the drill CronJobs, rehearsals
  excluded.
- **Dashboards that showed a missing source as healthy or as something else.**
  Admission and Argo Workflows opened on the first Prometheus data source by
  name rather than the default one, so a site with a second Prometheus saw that
  one's data or none; both now open on the default, with the brand header the
  other boards carry. Backup and Restore Proof showed "-1 hour" and "0 days" in
  green when the identity dump or the recoverability point was absent; they are
  now grey with a word. Its timestamp chart read seconds as milliseconds (1970
  dates). Authentik's latency panels read a histogram the exporter does not
  emit; they read its summary quantiles. Count tiles with no thresholds of their
  own took Grafana's default, which turns any value of 80 or more red (ArgoCD's
  "Apps total", Authentik's memory); they are now neutral. Alert Delivery's
  "since last delivered" tile turned red on a quiet day; silence is normal
  there and the tile now says so.

- **Console run-now could run a pod of its choice in the built-in forge's namespace.** With the
  change kinds on (the default on a built-in-forge site), the forge's two CronJobs are on the
  run-now list, and the run-now admission policy checked a Job's owner and label and nothing in
  its pod. A compromised `tockmox-actions` pod could therefore create a Job there that ran as the
  move identity or mounted the forge's admin Secret; with run-now turned off and the move left
  on, it needed no owner at all. A new policy, `tockmox-actions-forge-jobs`, now admits a Job
  from that identity in the forge's namespace only as the move's own Job or in the off-site
  copy's own shape, and `tools/check-actions.py` fails the render without it. The image is not
  pinned; what that leaves is in docs/administration/tockmox-ui.md, "What is still trusted".
  Nothing to do on upgrade. A CronJob of your own that you listed for run-now in the forge's
  namespace is refused unless it has the copy's shape.
- **An air-gapped node finds Docker Hub's official images and the built-in forge's image in a
  closed mirror.** `tools/mirror-images.sh` put an official image (`python`, `docker.io/traefik`)
  at `PREFIX/NAME`, where `global.imageRegistry` looks, but containerd's mirror asks for
  `PREFIX/library/NAME`, so a node configured the way the page says pulled two images that were
  not there. It now lands those under both paths and `--verify` checks both. The page's
  node-side `registries.yaml` named four registries; `images.txt` carries a fifth
  (`code.forgejo.org`, the built-in forge), which a node with no entry for it pulls from
  directly. docs/deployment/airgap.md now gives the closed-set file with every registry and one
  prefix. The executed-docs harness takes a mirror under a project
  (`TOCKMOX_REGISTRY_MIRROR=HOST/PROJECT`) and writes the same rewrites, which `mirror-proof`
  checks.

- **An air-gapped install of Argo CD per fresh-install.md finds its redis in the mirror.** The
  Argo CD chart pulls redis from `ecr-public.aws.com`, a registry the node-side `registries.yaml`
  in docs/deployment/airgap.md did not name, so a node configured the way the page said pulled it
  directly, which on a real air gap is a failed pull. The page now names six registries and says
  which three the Argo CD chart pulls from. The executed-docs harness mirrors and denies the sixth
  too, and `tests/executed-docs/lib/closed-set.sh` writes the full closed set a mirror-only node
  needs (images.txt, k3s's own images, Argo CD and sealed-secrets at pinned chart versions, the
  harness's two), stopping on any image from a registry it does not mirror.

- **The executed-docs harness no longer reports a run green when a path went missing part way.**
  A P09 step whose block no longer resolved to exactly one block on the page exited the way a
  path with no documented section does, so the failures P09 had already recorded were never
  replayed and the runner counted the path as absent; `run.sh` then exited 0 with that
  undeclared absence in its summary. Run 42074588954 was green this way after P09 had recorded
  three failures. A late missing or ambiguous block is now a failure of the path, replayed with
  what it recorded; a missing first block still means the section is gone. An undeclared
  absence fails the run, and a declared one (a recorded decision) still passes.
  `tests/executed-docs/late-absence-test.sh`, run by the harness selftest on every commit,
  covers both halves and goes red with either fix removed.

- **Every block P09 asks install.md for is now checked on every commit.** The ambiguity that
  run hit, P09's devops log read matching two install.md blocks, was found only in a live lab
  run. That step now names its section (The readiness bar) as well as its command, and
  `tests/executed-docs/needle-canary-test.sh`, run by the harness selftest, resolves each of
  P09's lookups against the page and goes red on one that is gone or matches twice.

- **Two P09 rows no longer fail for where the path runs.** On main after a release, the
  row expecting the public repository's tag to be missing recorded the published tag as "a
  known defect has started passing"; it is now a plain pass once the tag exists and a known gap
  on a candidate before it. On a throwaway with no resolver for the site's domain, the forge's
  sign-in step failed because the forge cannot look up `auth.<domain>` inside the cluster;
  that one refusal is now recorded as blocked by the environment, as the DNS check beside it
  already is, and any other refusal (or the same one with a resolver named) still fails.
  `tests/executed-docs/env-rows-test.sh`, run by the harness selftest, covers both rows.

- **P09 no longer records a failure for a revision check the installer cannot make in the lane.**
  The p09 lane serves the product repository inside the cluster under test, which the workstation
  running the installer cannot reach, so the installer rightly says it is not confirming the
  revision. P09 expected "revision ... resolves in ..." anyway and recorded a FAIL. With an
  in-cluster address that row is now a known gap, and the installer's warning is what is asserted;
  with a reachable address it is a plain check as before. `tests/executed-docs/revision-row-test.sh`
  exercises both.

- **`bootstrap-forge` and `repair-forge` refuse a sealing-key backup that is not
  `bootstrap-secrets`' encrypted export.** The recovery kit carries the file as it
  is, and a rebuild opens the key only from that export, so a plain YAML export
  of the key (the kind `prepare a fresh cluster` § 7 has the reader write) made a
  kit that looked complete and could not rebuild. The file must now be age or
  openssl output; anything else is refused before the cluster is touched, naming
  `bootstrap-secrets --mode reuse --backup-out FILE` as the way to write the
  export. A repair checks it before it removes the old forge.

- **Two eval runs of one build on one day no longer collide on their result
  files, and the evidence PR accepts quality twins.** A twin's file name was
  its date, model, engine, leg and plane, so a re-run on the day of the first
  run (after a route fix, say) measured every leg and then refused to write a
  twin the first run had written, with no verdict. Twins the runner writes now
  name their run (`capability-result/1` gains an optional `run`) and carry the
  run id at the end of the file name; twins without it keep their names. A run
  id that already has a verdict is refused before any leg runs. The quality
  twin's class, which only the runner put in its name, is now part of
  `results.repo_path`, so the evidence PR no longer refuses it.

- **The eval runner no longer writes a Worse verdict for a thinking model
  whose route left thinking on.** A reply cut at `max_tokens` with no answer
  (`finish_reason: length`, empty content, usually reasoning beside it) failed
  every case, so a Qwen3.x candidate on mlx-lm without `enable_thinking: false`
  scored 0 and read as worse than the incumbent. The run now stops `failed` with
  no verdict when a smoke check fails on such replies or at least half the
  quality answers are cut that way, and its reason names the cause and the route
  setting that fixes it. The scheduler's run key now includes a digest of the
  `-next` route's `provider` and `params`, so fixing the route measures the
  candidate again on the next pass; existing status files keep their key until
  the route changes (`docs/administration/model-lifecycle.md`, "A model that only
  thinks").

- **Two documented commands give the right answer on a Mac.** The uninstall
  page's listing of namespaces your site declared, and the existing-cluster
  check for a running LoadBalancer controller, used `grep 'a\|b'`, which BSD
  grep reads as the literal text `a|b`. On macOS the first listed every
  namespace, `kube-system` included, and the second printed nothing, which the
  page reads as "no controller". Both use `grep -E` now, as do the six
  scripts that had the same form, and
  `tools/check-grep-portability.py` keeps the basic form out of tracked shell
  scripts and documentation bash blocks. `tools/check-notify-and-drill.sh` also
  passes on a Mac now, where it had failed for want of `sha256sum`.

- **`tools/check-notify-and-drill.sh` and its `--selftest` no longer fail each
  other's D4 when run at once.** The drill scripts keep their register
  scratch files in `/tmp/drill-register` (an emptyDir in the pod); the gate runs
  them on the host, and `check-all.sh` runs the gate and its selftest side by
  side, so both used one directory and D4 failed in one or both. The gate now
  points its own copies at its per-run directory and refuses if that line is
  renamed; what the chart renders is unchanged, and the gate no longer leaves
  `/tmp/drill-register` behind.

- **`tools/check-all.sh` names a gate that never returns instead of hanging
  with it.** A tree that already lacked Grafana's memory limit sent the
  memory-limit gate's selftest into a regular expression that backtracked
  without end, so a parallel run sat at 100% of one CPU until something outside
  killed it, and the report named no gate. The expression now matches each
  indented line one way only, and in parallel mode every gate runs under
  `CHECK_ALL_GATE_TIMEOUT` (seconds, default 1200, 0 for no limit). A gate past
  it is stopped with everything it started and reported as a failure marked
  `TIMEOUT after N s`.

- **The Argo CD sign-in recipe works on a site that uses the shipped private CA.**
  `docs/administration/argocd.md` ("A hostname and a portal tile") left out two
  things a lab run of it needed or Argo CD documents: `rootCA` in `oidc.config`,
  without which Argo CD's server refuses the Authentik provider with
  `x509: certificate signed by unknown authority`, and the
  `app.kubernetes.io/part-of: argocd` label on the client-secret Secret. The
  section now has a success condition naming the URL a reader should reach, and
  its "What is not certified here" says what was executed (lab, 2026-10-28).
- **The macOS per-user CA trust command is verified.** `tls-and-trust.md`'s
  verification table now records the 2026-10-28 run (keychain, `verify-cert`,
  Chrome with no warning) and says the EV and Certificate Transparency lines
  `verify-cert` prints are expected for a private CA. The machine-wide macOS,
  Linux and Windows commands stay "Not executed".

- **An mlx-lm engine that stops generating is noticed and restarted.** When
  mlx-lm's generation thread dies the process stays up, `/v1/models` keeps
  answering 200 and every completion fails until someone restarts it. The
  inference-node Probe now asks mlx-lm for `/health` (503 in that state), and
  enrolled AI nodes run an engine watch every minute that restarts such an
  engine and counts it (`tockmox_ai_node_engine_restarts_total`).
  `TockmoxAiNodeEngineRestarting` warns when it happens twice in six hours.

- **The Authentik board reads your Authentik wherever it runs.** "Workers up"
  and the memory and CPU panels selected `namespace="authentik"` and read 0 on
  any install that runs it elsewhere (Tockmox's own default is
  `tockmox-authentik`). They now select the server and worker by scrape job and
  container. "RSS" is now "Memory (working set)", read from the kubelet.
- **AI nodes: SSH is keys-only once the administrator has a key.** The drop-in
  limited who may log in but left password and keyboard-interactive logins on.
  It now turns both off, and only when the administrator's
  `~/.ssh/authorized_keys` holds a public key, so it cannot lock the
  administrator out.
- **AI nodes: a power setting the Mac does not have no longer changes on every
  converge.** `pmset` accepts `autopoweroff` on an M5 Ultra Mac Studio and never
  reports it back, so the node never converged with nothing to change. Only keys
  the machine reports are held.
- **AI nodes: Remote Login is detected on macOS 27.** The check read `netstat`,
  which lists no sockets at all when started from an Ansible task on macOS
  27.0.1, so every converge failed with "nothing is listening on port 22" and
  the readiness fact `remote_login` read 0 on a node that was listening. It now
  asks `lsof` as root.
- **AI nodes: models stored with Hugging Face's Xet backend verify.** `hf`
  names a Xet-backed file's cache blob by its Xet hash, not its SHA-256, so the
  helper refused correct downloads. For such a blob it now reads the Hub's record
  of the file at the pinned commit and requires the blob's name to be the listed
  Xet hash and the content's SHA-256 to be the listed LFS SHA-256; an unreachable
  Hub refuses rather than trusts. Gated repositories need the `hf-token` secret
  for this check as for the download.
- **AI nodes: the firewall's timed rollback and the converge job's self-reload work
  on macOS 27.** Both were started with `launchctl submit`, which on macOS 27.0.1
  returns 0 and starts nothing `launchctl` can see, so the first converge on a
  real Mac stopped before loading the allowlist (safely: pf untouched, no engine
  started). They are now one-shot jobs bootstrapped from their own plists and
  checked with `launchctl print` before the rules load.
- **The model size estimate no longer over-sizes MXFP4 models 2.4x and MLX
  4-bit and 8-bit models by up to a fifth.** The quant markers are matched in
  the right order and the overhead factor is gone; it is still labelled an
  estimate.
- **The manual Mac setup steps bring up the firewall before the engine
  listens.**

- **Forward-auth consoles send a signed-out browser to the Authentik login, and
  the Traefik dashboard answers.** Both defects were found on the 0.9.0
  clean-install lab leg (the maintainers' lab, 2026-10-28) and passed every render gate.
  An unauthenticated request to Prometheus, Alertmanager or Longhorn was refused
  and then redirected to `http://localhost/application/o/authorize/...`, because
  the embedded outpost is created with a blank `authentik_host` and nothing set
  it. The identity layer's outpost entry now sets `authentik_host` to the auth
  host's origin (`https://auth.<internalDomain>/`). It replaces the field whole,
  like the provider list, so a value you set by hand on the embedded outpost is
  replaced at the next apply. `https://traefik.<internalDomain>/dashboard/`
  answered `404`: an IngressRoute cannot attach the identity layer's Middleware
  by its `@kubernetescrd` name while Traefik's `allowCrossNamespace` is off,
  which is its default and the platform layer's. The platform layer now renders
  `traefik-dashboard-forward-auth` beside the route, with the same spec;
  `ingress.forwardAuth.address` overrides where it asks, for a site that moved
  the identity layer. `tools/check-forward-auth.sh` now fails on a blank or
  wrong outpost host (F6) and on any IngressRoute in any chart that reaches
  across a namespace while `allowCrossNamespace` is off (F7). Nothing to change
  on upgrade.

- **A restore drill that fails early now says why in its register row.** When the
  drill's `kubectl apply` was refused, or the scratch Cluster never became Ready,
  the row read `FAIL` with nothing to explain it, and a drill that fails in seconds
  is gone before its log is collected. The model gateway's and Authentik's drills
  now write `apply refused: <the API server's message>` or `cluster never became
  Ready (phase: <phase>): <the wait's message>`, on one line, cut at 240
  characters (`docs/operations/backup-restore.md`, "Reading a row").

- **Upstream text in a model-admission pull request now renders as code.** The
  detail and URL a model registry answered with are quoted in the body of the
  pull request the model watcher opens inside a fenced block whose fence is
  longer than any backtick run in that text, so the text cannot render a link,
  an image, HTML or a note that reads like the opener's own in a body a human
  reads before approving. Nothing to change on upgrade.

- **The gateway metrics comment and the LiteLLM alert text now say what a scrape
  needs.** The comment above `litellm.serviceMonitor` (`tockmox-ai`) said the
  gateway's `/metrics` is an enterprise feature and answers 404. It answers, and
  since LiteLLM v1.85.0 it requires a LiteLLM API key by default, so a scrape
  with no credentials gets 401 (observed on 1.110.4). The comment, the
  `alertPack.litellm` comment and the descriptions of `TockmoxLiteLLMDown` and
  `TockmoxLiteLLMMetricsAbsent` (`tockmox-observability`) now say so, and name the
  two ways in: a bearer key on the scrape, or LiteLLM's dedicated metrics port.
  The rendered alert descriptions change; the rule expressions and every default
  do not. Until a scrape can authenticate, leave `alertPack.litellm.enabled` off,
  or `TockmoxLiteLLMDown` fires on a healthy gateway.

- **The model gateway's metrics can be scraped on LiteLLM's dedicated port, which
  takes no key.** The gateway's `/metrics` on the API port needs a LiteLLM key, so
  a ServiceMonitor for it is always down. `litellm.metricsServer.enabled`
  (`tockmox-ai`, off, port 4001) serves the same metrics from a separate listener
  (LiteLLM v1.101.0 and later; the shipped image is past it): the subchart adds the
  container port, `PROMETHEUS_METRICS_PORT`, a ClusterIP `<release>-litellm-metrics`
  Service, and with `litellm.serviceMonitor.enabled` a ServiceMonitor that scrapes
  that Service. The alert pack's selector now also matches `<name>-metrics`, so
  `TockmoxLiteLLMDown` follows the scrape to its new Service. Because the port has
  no key, `aiEgress.gatewayMetricsPort` (`tockmox-policy`, 0 by default, set it to
  the same port) makes `allow-intra-namespace` and `allow-from-traefik` list port
  ranges that skip it, so only Prometheus reaches it; this uses `endPort` and is
  proven by render only, so with the value unset any pod in the AI namespace can
  read the port. Every switch is off by default and the default render does not
  change. A new gate, `tests/litellm-metrics-port/render.sh`, and a new alert test
  cover it.

- **The worked example for adding an application no longer leaves warnings on
  Status.** It now has a PodMonitor for the database, named after it, so the
  database is watched. Its sign-in blueprint is complete, with the group bindings
  in place, and the page says what an application open to everyone means and how
  to choose that on purpose. The agent skill says the same. **Action, if you
  followed the page before:** add the PodMonitor, and bind a group to the
  application (docs/administration/adding-an-application.md, steps 5 and 6).

- **`upgrade-forge` no longer reports a good upgrade as failed.** In a first real
  upgrade the forge moved to the pinned Forgejo, and the command still ended with
  "the forge answers as 'nothing'" and advised a repair, which replaces the forge's
  data. It asked for the version without signing in, and the built-in forge refuses
  that. It now signs in, gives the forge about a minute to settle, and says what it
  saw. It advises a repair only when the forge does not answer or runs another
  version. **Action, if you saw that message:** do not repair the forge for it.
  Sign in to the forge as an administrator and check the version it runs.

### Security

- **The model gateway moves to LiteLLM 1.108.33.** LiteLLM published five
  security advisories on 2026-12-18 (GHSA-6g5v-v6mm-qqfv, GHSA-pr9m-xfj5-j534,
  GHSA-w3rf-r5cc-8jcg, GHSA-9wxp-g93x-vmcv, GHSA-p8hg-wgxh-3m7x). Every earlier
  Tockmox release that ships the gateway has an affected version. 1.108 is
  LiteLLM's long-term support line, and 1.108.33 has all five fixes. Virtual keys,
  budgets and the console's key carry over; the migrations Job adds tables,
  columns and indexes, after the pre-upgrade backup. **Action, if you run the
  gateway:** update soon, then look for users and keys you did not make. Open
  `https://llm.<internalDomain>/ui`, sign in as `admin` with the gateway's master
  key (`masterkey` in the Secret `tockmox-litellm`), and look at **Virtual Keys**
  and **Internal Users**. If you gave the gateway its own sign-in, use that.
  **Action, if you set `litellm.image.tag` yourself:** if
  it is older than 1.108.33, remove it, or your old version stays. If it is newer,
  do not go back to an older one: 1.109.0 to 1.112.8 needs 1.112.9, 1.113 needs
  1.113.7, and 1.114 needs 1.114.1, or later. **Check, if a program of yours calls
  the gateway:** LiteLLM can now refuse a request whose `Content-Type` does not
  match its body, an MCP server that signs in through an internal address needs that
  host in `user_url_allowed_hosts`, and a response cache you turned on is kept
  per key (LiteLLM's 1.108.32 and 1.108.33 release notes list the rest).

- **The built-in forge moves to Forgejo 15.0.15, with upstream's security
  fixes.** 15.0.15 is the current release on the same long-term-support line; the
  release candidates of 0.9.0 carried 15.0.11. A new installation gets it.
  **Action, if you already run the built-in forge:** Argo CD does not update it.
  Run `tockmox-install.sh upgrade-forge`, which takes a fresh copy of your site
  first (docs/deployment/upgrade.md, "On the built-in forge: upgrade the forge
  first"). The forge is away while it restarts.

- **Security updates in the components Tockmox installs.** Traefik v3.7.23,
  Argo Workflows v4.1.8, Grafana 13.3.4, cert-manager v1.21.4, Valkey 9.1.5,
  PostgreSQL 18.7 for Authentik's CloudNativePG database, nginx 1.31.11 for the
  pages Tockmox serves, Prometheus 3.15.1, apprise 2.4.0, and newer Python base
  images for the alert bridge and the console. ntfy
  has its own entry under Fixed. An Authentik database still on the bundled
  PostgreSQL server stays on version 17.
  **Expect** each database to restart once while the CloudNativePG operator moves
  to 1.30.2, so sign-in and chat can drop for a moment. **Action, if you update
  from 0.8.7 and run the model gateway:** its existing database keeps the
  PostgreSQL version it was created with. If
  `kubectl -n tockmox-ai get clusters.postgresql.cnpg.io tockmox-litellm-db -o jsonpath='{.status.image}'`
  shows an 18 below 18.7, set `modelGateway.database.imageName` to
  `ghcr.io/cloudnative-pg/postgresql:18.7-system-trixie`; the database restarts once.
  Do not set it on any other major version. **Action, if you mirror images by
  name:** nginx is now `nginx/nginx-unprivileged` in both places.

- **Longhorn 1.13.1 protects writes made while a volume copy is rebuilt.** In
  1.13.0, two small writes to the same place during a rebuild could lose one of
  them. A volume with one copy, the default, rebuilds only if you add a copy or
  move it to another node. The fix is in each volume's engine, so Tockmox now
  lets Longhorn move the engines by itself, one volume at a time on each node,
  while healthy volumes stay in use. **This is one way:** Longhorn does not
  support going back to 1.13.0. **Action, before you
  update:** take a full backup and see that no volume is degraded or faulted.
  **Action, after:** check that every volume moved. Both are in
  [upgrade](docs/deployment/upgrade.md#longhorn-1131-is-one-way-and-moves-your-volumes-engines-090).

### Component versions

Against 0.8.7, from the layers' `Chart.lock` files and `images.txt`.

- tockmox-common chart 0.8.7 -> 0.9.0 (Tockmox's shared chart, pinned in every layer)
- open-webui chart 17.0.0 -> 19.3.0; `open-webui` 0.12.5 -> 0.14.3
- litellm-helm chart 1.105.1 -> 1.108.33; `litellm-database` 1.105.1 -> 1.108.33
- prometheus-operator-crds chart 32.0.2 -> 33.0.2
- kube-prometheus-stack chart 92.17.0 -> 92.22.0
- prometheus-blackbox-exporter chart 11.20.2 -> 11.26.2
- prometheus-snmp-exporter chart 9.19.0 -> 9.22.0
- prometheus-smartctl-exporter chart 0.19.3 -> removed (the exporters layer renders the SMART exporter itself, still at 0.15.0; see Changed)
- loki chart 18.17.1 -> 21.6.7; `loki` and `loki-canary` 3.7.8 -> 3.7.11
- alloy chart 1.15.0 -> 1.17.0; `alloy` v1.21.3 -> v1.23.0
- traefik chart 41.7.1 -> 42.4.3; `traefik` v3.7.17 -> v3.7.23
- longhorn 1.13.0 -> 1.13.1, with newer `csi-*`, `livenessprobe` and `support-bundle-kit` helper images
- cert-manager v1.21.3 -> v1.21.4
- cloudnative-pg chart 0.29.1 -> 0.29.2 (operator 1.30.1 -> 1.30.2)
- argo-workflows chart 2.0.19 -> 2.0.23; Argo Workflows v4.1.7 -> v4.1.8
- `grafana` 13.3.0 -> 13.3.4
- `prometheus` 3.15.0 -> 3.15.1
- `redis` 7.4.12-alpine is replaced by `valkey` 9.1.5-alpine
- `postgres` 17.11-bookworm -> 17.12-bookworm
- `ntfy` v2.36.0 -> v2.38.4
- `alpine/k8s` 1.37.2 -> 1.37.4 (the kubectl jobs)
- `apprise` 2.0.2 -> 2.4.0
- `access-log-exporter` 0.5.1 -> 1.0.4
- `kube-webhook-certgen` 1.11.0 -> 1.11.3
- `k8s-sidecar` 2.14.1 -> 2.14.7
- `python` 3.14-slim -> 3.15-slim
- New in this release: the CloudNativePG `postgresql` 18.7 image (Authentik's database), and Forgejo 15.0.15 (the built-in forge)
- New to `images.txt`, not a version change: the Longhorn helper images that the Longhorn chart in 0.8.7 already deployed (backing-image-manager, the csi sidecars, longhorn-engine, longhorn-instance-manager, support-bundle-kit)
- `nginx-unprivileged` 1.31-alpine -> 1.31.11-alpine, and both of its entries are now listed under `nginx/` rather than `nginxinc/`
- Tockmox UI 0.8.7 -> 0.9.0 (built from source by you until 0.8.7; from this release the project publishes its image, `ghcr.io/tockmox/tockmox-ui:0.9.0`)
- AI-node tooling (`ai-node/`) not in 0.8.7 -> 0.9.0 (new in this release; it ships as source with the release)
- Security Posture Probe add-on 0.1.0, unchanged (its chart version reads 0.1.0 at 0.8.7 and at this release, so it is not a version change)

### How this release was tested

On single-node test clusters, on the last candidate unless a line says otherwise.
Only this file and the roadmap changed after that candidate.

- **Upgrade from 0.8.7**, on 2026-12-26: the nine revision pins, and the two keys that
  keep Authentik on its bundled database. The keys were committed after the pins, and the
  identity layer was refused until they were there. Every layer was then healthy,
  19 minutes after the pins moved. A 5,001-row table in each of two databases
  had the same checksum afterwards. The users and all 12 storage volumes were kept, all 12
  sealed secrets stayed synced, and one default StorageClass remained. A model behind the
  gateway answered before and after. No browser was used.
- **Fresh install**, run by a machine from the install page with the built-in forge: 52
  checks passed, none failed, and 2 failed as expected because the test serves the source
  itself. Both databases were backed up, and the restore drill passed on both. The network
  rules check had 64 passes, no failure and 6 known gaps.
- **Sign-in setup**: Authentik applied every blueprint, and the check failed as it should
  on a broken one.
- **The console**, driven in a browser by a script on a test cluster: 13 of 14 steps
  passed. The other is the known issue below about a reverted change.
- **Alerts**: on an earlier commit, a test alert reached the ntfy server. A phone was not
  checked.
- **Static checks**: none of the gates in `tools/check-all.sh` failed, and 10 were skipped.

### Known issues

- **An application you add under `apps/` is applied with full access to the
  cluster.** It can read any Secret and change Tockmox itself, so only admins
  should add applications, and only ones they trust
  (docs/administration/adding-an-application.md).
- **How you add your own applications will change in 0.10.0**, when they get a
  place of their own apart from the platform. An application you add now will
  need one documented step to move.
- **Only your site repository is copied off-site.** Any other repository you keep
  in the built-in forge is not in that copy, so a rebuild or a forge repair does
  not bring it back. Keep a copy of it somewhere else.
- **Going back to 0.8 by changing the revision was not tested. Do not do it.**
  0.8.7 ignores the setting that puts Prometheus, Alertmanager and Longhorn behind
  sign-in, and publishes them open. The older chat console does not start on the
  database 0.9.0 leaves. Take a full backup before you upgrade; to go back, restore
  it (docs/deployment/upgrade.md, "Roll back").
- **A disconnected install was skipped for this release.** The last one ran on
  2026-11-25, on an earlier commit (docs/deployment/airgap.md).
- **The steps that keep k3s from making `local-path` a default StorageClass again
  after a restart were skipped for this release.** They last ran on
  2026-09-04, on 0.6.0 (docs/administration/storage.md, "Making it durable").
- **Turning off single sign-on, or Private AI when the Tockmox UI is off, does
  nothing yet.** Argo CD refuses to empty a layer, and its programs keep running. Leave
  them on until the next release. If you turn off both the metrics and the alerts that
  reach a person, the second switch does nothing either.
- **By default, your backups stay inside the cluster.** If you lose the whole cluster,
  you lose the databases and the chats with it. To keep them, point the backups at
  storage somewhere else, and back up the chats yourself: nothing does it for you. The
  off-site copy of your site repository holds your settings, not
  this data (docs/operations/backup-restore.md).
- **Two of the project's own upgrade checks once disagreed, and the cause was not
  found.** They read which revision each layer runs. The final release was not held
  for it.
- **The release tests run on one node.** They do not show how Tockmox behaves with
  several nodes or when a node fails.
- **After you revert a change to a capability, Settings can show the old value for a
  while.** The revert works. The page is right again once Argo CD has applied it to the
  AI layer and the console has restarted: about half a minute in our test, a few minutes
  if Argo CD is slow to start, and longer if the AI layer cannot sync.

## [0.8.7] ... 2026-12-09

A patch release of dependency updates, two of which carry upstream security
fixes. The authentik identity provider moves to 2026.8.7 and Open WebUI to
0.12.5, both for security fixes; Argo Workflows moves to v4.1.7, the volume
snapshot controller to v8.7.1, Redis to 7.4.12 and the kubectl utility image
to 1.37.2, and the documentation build takes a security fix in
mkdocs-material. To upgrade from 0.8.6, change the nine `targetRevision` pins
to `v0.8.7` and push. Nothing else is required.

### What taking this patch costs

- **Hand actions:** none beyond the nine `targetRevision` pins.
- **Rollback:** a revision swap for every layer. No database or schema moves:
  authentik 2026.8.6 and 2026.8.7 add no database migration. A rollback from
  0.8.7 to 0.8.6 was not run for this release.
- **Images:** seven references in `images.txt` move, listed under Component
  versions; the count stays at 44, and the SBOM changes only in those versions
  and the Tockmox version it names.
- **Contract:** no `stable` values key moved, and no immutable field differs
  between the 0.8.6 and 0.8.7 renders.
- **Air-gap:** the static image-redirect check passed on 2026-12-08. An
  air-gapped install was not exercised for this release.

### Security

- **authentik 2026.8.7** is an upstream security release. It backports eleven
  fixes, published without advisory identifiers so far, covering forward-auth
  path handling and its allowlist, HTTP request smuggling, a policy engine that
  could fail open, the SAML inflate size limit, JWT federation user matching,
  kubeconfig validation, notification webhook responses and link schemes, the
  event email preview, and an SMS override. 2026.8.6, on the way, carries bug
  fixes only.
- **Open WebUI 0.12.5.** Upstream marks 0.12.4 and 0.12.5 as carrying security
  fixes it will describe once they have CVE identifiers; 0.12.3 carries no such
  note. Neither the licence nor the first-login role behaviour changes. On the
  upgrade from 0.8.6 the console converged with no hand action.
- **mkdocs-material 9.8.2** fixes GHSA-wxw8-4jgj-q85j in its privacy plugin.
  It is a documentation build dependency only: no image a cluster runs changes
  for it, and the documentation build does not enable that plugin.

### Component versions

- authentik chart 2026.8.5 -> 2026.8.7 (`ghcr.io/goauthentik/server`
  2026.8.5 -> 2026.8.7)
- argo-workflows chart 2.0.18 -> 2.0.19 (`quay.io/argoproj/workflow-controller`
  and `quay.io/argoproj/argocli` v4.1.6 -> v4.1.7)
- snapshot-controller chart 5.4.0 -> 5.4.1
  (`registry.k8s.io/sig-storage/snapshot-controller` v8.7.0 -> v8.7.1)
- prometheus-smartctl-exporter chart 0.19.0 -> 0.19.3
- `redis` 7.4.11-alpine -> 7.4.12-alpine
- `ghcr.io/open-webui/open-webui` 0.12.3 -> 0.12.5
- `alpine/k8s` 1.37.1 -> 1.37.2
- Documentation build: mkdocs-material 9.8.0 -> 9.8.2, Markdown 3.11.3 ->
  3.11.4, PyYAML 6.0.3 -> 6.0.4, platformdirs 4.14.5 -> 4.14.9,
  charset-normalizer 3.5.2 -> 3.5.3
- CI: helm v4.3.1 -> v4.3.2
- Tockmox's own components (the Tockmox UI, the Security Posture Probe) did not
  change.

### How this release was tested

- **Upgrade from 0.8.6**, on a single-node k3s lab restored to the state
  recorded at 0.8.6's release, with a 5,001-row checksum table in each of its
  two CloudNativePG databases: the nine revision pins and nothing else. Every
  layer reached the candidate revision and every Application synced about
  seven minutes after the pins moved, with no hand action and no failure
  events. Both checksums read byte-identical afterwards, every sealed secret
  stayed synced, and the cluster kept one default StorageClass.
- **Fresh install** of the candidate, on the same lab holding only k3s, Argo CD
  and Sealed Secrets: one `root.yaml` applied, every Application
  Synced and Healthy within 27 minutes with no hand action. On that install:
  an on-demand database backup, a restore drill that restored it into a
  scratch cluster and found 99 tables, and a test alert that Alertmanager
  sent to the ntfy server with no failed notification.
- The static checks on the candidate: every gate in `tools/check-all.sh`,
  strict (none failed, none skipped), including kubeconform over every layer's
  render and the SSO blueprint gate against the fresh install; the
  immutable-field comparison with the 0.8.6 render (no field flagged), the
  values-tier drift check against 0.8.6, and the air-gap image-redirect check.

### Known issues

- LiteLLM's database migration Job still logs a `Read-only file system` error
  from `prisma generate` after the migrations have applied; the Job completes.
- The model-gateway restore drill, run before the first base backup exists (on
  a fresh install before its first nightly backup), waits out its fifteen-minute
  timeout and records only "cluster never became Ready".

### Not tested for this release

- Upgrading from 0.8.0 to 0.8.5 straight to 0.8.7.
- A rollback from 0.8.7 to 0.8.6.
- An upgrade from a 0.8.6 install with `platformNetpol.nodeAddresses` set (the
  starting state leaves it empty, the 0.8.5 behaviour).
- An air-gapped install.
- An alert reaching a phone: test alerts are read on the ntfy server, not on a
  subscribed client.
- Anything multi-node: the lab is a single node.

## [0.8.6] ... 2026-11-17

A security release. It fixes two vulnerabilities, published as GitHub security
advisories GHSA-5mwq-w359-m76c and GHSA-h962-fh7g-543v, and narrows four more
permissions. It also stops a restore or a power cycle from firing missed
CronJob slots into a cold install, and corrects three dashboard tiles.
**One value needs setting:** `platformNetpol.nodeAddresses` (below). Without
it, the platform namespace stays open to your whole LAN.

### What taking this patch costs

- **Hand actions:** the nine `targetRevision` pins, plus
  `platformNetpol.nodeAddresses` in `site/values/policy.yaml` (print it with
  `install/tockmox-install.sh --print-netpol-node-sources`). Add
  `*sealed-secrets-key*` and `*.backup.yaml` to your site repository's
  `.gitignore`, and check its history (advisory GHSA-h962-fh7g-543v).
- **Rollback:** a revision swap for every layer. No database or schema moves.
  A rollback from 0.8.6 to 0.8.5 was not run for this release.
- **Images:** none move. `images.txt` and the SBOM change only in the Tockmox
  version they name.
- **Contract:** one new key under the existing Tockmox key `platformNetpol`:
  `platformNetpol.nodeAddresses`, declared in the policy layer's schema and
  empty by default (the 0.8.5 behaviour).
- **Air-gap:** the static image-redirect check passes (no new image that
  ignores `global.imageRegistry`). An air-gapped install was not exercised for
  this release.

### Security

- **The platform namespace no longer has to admit the whole LAN**
  (GHSA-5mwq-w359-m76c, High). Set `platformNetpol.nodeAddresses` to one /32
  per node; it replaces `global.lanCIDR` in `allow-from-node-network`, and the
  render refuses an entry equal to `lanCIDR`, one holding the pod network, and
  `0.0.0.0/0`. Left empty, the rule behaves as in 0.8.5, so an upgrade breaks
  nothing, but the exposure stays until you set it. From 0.9.0 the list is
  planned to become required.
- **The sealed-secrets key backup no longer lands in the site repository**
  (GHSA-h962-fh7g-543v). The next-step note from `tools/mint-secrets.sh` points
  to the encrypted escrow procedure and writes any plaintext copy under `$HOME`
  with mode 0600; two documentation pages and the generated `.gitignore`
  changed; and `mint-secrets.sh` refuses to run while a plaintext key backup
  sits in the repository it mints into, and names the file.
- **Grafana and Alloy no longer read Secrets cluster-wide.** Grafana's
  dashboard and datasource sidecars watch ConfigMaps only, and Grafana is bound
  to a ConfigMap-only ClusterRole by a new binding, `tockmox-grafana-sidecar`.
  On upgrade the Grafana chart's own ClusterRole and binding are pruned; nothing
  to do. A site that delivers a dashboard or a datasource as a Secret must
  deliver it as a ConfigMap.
- **The model-gateway restore drill reaches only its own recovery cluster:**
  its delete, patch and exec grants are scoped by name.
- **The installer refuses a `tockmox.repoURL` or `tockmox.revision` that git
  would read as an option.**
- **The posture probe's `run-now.sh` refuses a report name that would leave
  `--out`.**

### Fixed

- **A restore or a power cycle no longer fires a missed CronJob slot into a
  cold install.** After a restore from a snapshot, or a power cycle across a
  slot, the console-key check, the model-gateway restore drill and the identity
  database dump ran their missed slot at boot, before the gateway, the CNPG
  webhook or the database answered, failed, and held their layer Degraded until
  the next slot succeeded (up to a week for the drill). Each now sets
  `startingDeadlineSeconds` (120 for the check, 300 for the drill and the dump),
  so a slot missed by more than that is skipped and the next one runs on
  schedule. Nothing to do on upgrade; to run a skipped drill sooner,
  `kubectl create job --from=cronjob/<name>`.
- **Three dashboard tiles say what they know on a quiet or freshly restored
  install.** Alert Delivery's "Since last delivered notification" read an age
  counted from 1970 until the bridge's first delivery; it now reads "none since
  the bridge started". Backup & Restore Proof's "Recoverability window" never
  filled under the Barman Cloud plugin; it now reads the plugin's own
  `barman_cloud_cloudnative_pg_io_first_recoverability_point`. "Hours since
  last identity dump" read "no identity dump job" both when the CronJob was
  absent and when it had never succeeded; the second now reads "no successful
  dump yet". Nothing to do on upgrade.
- **`tools/check-all.sh` names a version-manager shim before a selftest fails
  on it.** A note up front, not a refusal.

### Component versions

- No component version moves. Tockmox's own images (the Tockmox UI, the
  Security Posture Probe) did not change: the probe's `run-now.sh` runs as the
  operator and is not in its image.

### How this release was tested

- **Upgrade from 0.8.5**, on a single-node k3s lab restored to the state
  recorded at 0.8.5's release, with a 5,001-row checksum table in each of its
  two CloudNativePG databases: the nine revision pins and nothing else. Every
  Application was Synced and Healthy on the candidate at the first read, five
  minutes after the pins moved, with no hand action, and both checksums read
  byte-identical afterwards. Grafana's new binding was in place and the
  chart's old binding and ClusterRole were gone.
- **The platform network rule**, from a host on the lab LAN that is not a node,
  with only a static route to the pod network through the node: with
  `nodeAddresses` unset (the 0.8.5 behaviour), the Longhorn manager API and UI
  and the object store's admin and S3 ports answered it; with
  `nodeAddresses` set to the node's /32, every one of them refused it, the
  ingress LoadBalancer still answered it, and the admission webhooks
  (cert-manager, Longhorn), Longhorn volume provisioning and a database backup
  to the object store all still worked.
- **The narrowed grants:** the model-gateway restore drill restored the newest
  backup into its scratch cluster and passed; Grafana loaded its dashboards and
  datasources, and its ServiceAccount was refused a list of Secrets in any
  namespace.
- **A cold restart across two console-key-check slots:** no catch-up Job ran at
  boot, the next slot ran on schedule, and every Application was Healthy within
  sixteen minutes. The same restore on 0.8.5 fired the missed slot at boot and
  failed.
- **Fresh install** of the candidate, on the same lab holding only k3s, Argo CD
  and Sealed Secrets, with `nodeAddresses` set: one `root.yaml` applied, every
  Application Synced and Healthy within ten minutes with no hand action. On
  that install: an on-demand database backup, a restore drill that restored it
  into a scratch cluster and found 99 tables, and a test alert delivered to the
  ntfy server.
- The static checks on the candidate: every gate in `tools/check-all.sh`,
  strict (none failed, none skipped), including kubeconform over every layer's
  render and the air-gap image-redirect check.

### Known issues

- LiteLLM's database migration Job still logs a `Read-only file system` error
  from `prisma generate` after the migrations have applied; the Job completes.
- The model-gateway restore drill, run before the first base backup exists (on
  a fresh install before its first nightly backup), waits out its fifteen-minute
  timeout and records only "cluster never became Ready".

### Not tested for this release

- Upgrading from 0.8.0 to 0.8.4 straight to 0.8.6.
- A rollback from 0.8.6 to 0.8.5.
- An air-gapped install.
- An alert reaching a phone: test alerts are read on the ntfy server, not on a
  subscribed client.
- Anything multi-node: the lab is a single node.

## [0.8.5] ... 2026-11-15

A patch release carrying a security update for the Traefik ingress proxy,
display fixes for ten dashboards, two documented commands corrected for macOS,
and dependency updates for MetalLB and the Argo Workflows chart. To upgrade
from 0.8.4, change the nine `targetRevision` pins to `v0.8.5` and push.
Nothing else is required.

### What taking this patch costs

- **Hand actions:** none beyond the nine `targetRevision` pins.
- **Rollback:** a revision swap for every layer. Traefik and MetalLB keep no
  database or schema, and no bundled application with a database moved. A
  rollback from 0.8.5 to 0.8.4 was not run for this release.
- **Images:** three references in `images.txt` move (Traefik, and MetalLB's
  controller and speaker), listed under Component versions; the count stays at
  44, and the SBOM changes only in those versions and the Tockmox version it
  names.
- **Contract:** no `stable` values key moved, and no immutable field differs
  between the 0.8.4 and 0.8.5 renders.
- **Air-gap:** the static image-redirect check passed on 2026-11-14. An
  air-gapped install was not exercised for this release.

### Security

- **Traefik v3.7.17** replaces v3.7.14, the default of the traefik chart this
  line ships (41.7.1, unchanged). It fixes GHSA-xv5x-242w-7hf7 (High): an
  unauthenticated client sending an NTLM or Negotiate `Authorization` header
  could make Traefik hold a dedicated backend connection for each client
  connection until memory ran out. It also carries the fix from v3.7.16 for
  GHSA-hrpp-p4fc-wwf8 (High), which affects ForwardAuth configured with NTLM or
  Kerberos; Tockmox 0.8 configures no ForwardAuth. The chart release that
  defaults to the fixed version is a major with breaking changes, so the image
  is pinned with `traefik.image.tag` in the platform layer's values. A site
  that sets its own `traefik.image.tag` keeps its own value.

### Component versions

- Traefik image v3.7.14 -> v3.7.17 (`docker.io/traefik`; the traefik chart
  stays 41.7.1)
- metallb chart 0.16.1 -> 0.16.2 (`quay.io/metallb/controller` and
  `quay.io/metallb/speaker` v0.16.1 -> v0.16.2)
- argo-workflows chart 2.0.15 -> 2.0.18 (Argo Workflows itself does not
  change)
- Documentation build: Markdown 3.11.2 -> 3.11.3, click 8.5.0 -> 8.5.1,
  platformdirs 4.14.2 -> 4.14.5
- Tockmox's own components (the Tockmox UI, the Security Posture Probe) did not
  change.

### Fixed

- **Restore-drill age read nothing, or the best case.** Backup and Restore
  Proof's drill tile selected Jobs no shipped drill creates, so it was empty;
  it now reads the drill CronJobs and shows the drill that passed longest ago,
  rehearsals excluded, so one fresh drill cannot hide another that stopped
  passing. Argo Workflows' drill trigger panel reads the same names.
- **Dashboards that showed a missing source as healthy.** Backup and Restore
  Proof showed "-1 hour" and "0 days" in green when the identity dump or the
  recoverability point was absent; both are now grey with a word, and its
  backup timestamp chart reads seconds as seconds (it drew 1970 dates). Admission
  and Argo Workflows open on the default Prometheus data source, not the first by
  name. Count tiles with no thresholds of their own (ArgoCD, cert-manager,
  MetalLB, Storage Contract, Traefik) no longer turn red at 80 or more. Alert
  Delivery's "since last delivered" tile no longer turns red on a quiet day.
- **The Authentik board reads your Authentik wherever it runs.** "Workers up"
  and the memory and CPU panels selected `namespace="authentik"` and read 0 on
  the default `tockmox-authentik`; they now select the server and worker by
  scrape job and container. "Process RSS" is now "Memory (working set)", read
  from the kubelet, and the latency panels read the summary quantiles the
  exporter emits.
- **Two documented commands give the right answer on a Mac.** The existing-
  cluster check for a running LoadBalancer controller and the uninstall page's
  listing of leftover namespaces used `grep 'a\|b'`, which BSD grep reads as
  the literal text `a|b`: on macOS the first printed nothing, which the page
  reads as "no controller", and the second listed `kube-system`. Both use
  `grep -E` now.

### Changed

- `tools/check-all.sh --strict` exits 2 when any gate was skipped, and every
  run writes `build/check-all-results.tsv` and a `.meta.json` beside it naming
  the commit, whether the checkout was clean, the mode and the counts. The
  documented-blocks inventory and kubeconform print as reports on this line
  and are in no count; `ci.yaml` runs kubeconform against the full render.

### How this release was tested

- **Upgrade from 0.8.4**, on a single-node k3s lab restored to the state
  recorded at 0.8.4's release, with a 5,001-row checksum table in each of its
  two CloudNativePG databases: the nine revision pins and nothing else. Every
  Application was Synced and Healthy on the candidate at the first read, eight
  minutes after the pins merged, with no hand action. Both checksums read
  byte-identical afterwards. Traefik v3.7.17 and MetalLB v0.16.2 (controller
  and speaker) ran with no restarts, and Traefik kept its pool address.
- **The ten dashboards** read on the upgraded install: eight as expected. Two
  tiles are under Known issues, and the Argo Workflows controller queue and
  the Admission policy-check panels were empty on a quiet single node.
- **Fresh install** of the candidate, on the same lab holding only k3s, Argo CD
  and Sealed Secrets: one `root.yaml` applied, every Application Synced and
  Healthy within ten minutes with no hand action. On that install: continuous
  archiving on the gateway database, an on-demand database backup, a restore
  drill that restored that backup into a scratch cluster and found 99 tables,
  and a test alert delivered to the ntfy server with no failed deliveries.
- **The SSO blueprint gate** against the lab: all six shipped blueprints
  present and applied.
- The static checks on the candidate: every static gate in
  `tools/check-all.sh` that runs without a cluster (85 passed, none failed),
  the comparison of the 0.8.4 and 0.8.5 renders for immutable fields (193
  objects, none flagged), the values contract against 0.8.4 (62 stable keys, none moved), kubeconform over
  every layer's render, the air-gap image-redirect check, and the comparison of
  `tockmox-site-template` with the installer's output.

### Known issues

- LiteLLM's database migration Job still logs a `Read-only file system` error
  from `prisma generate` after the migrations have applied; the Job completes.
- Backup and Restore Proof's recoverability tile reads "no recoverability
  point reported" on a cluster that archives through the Barman Cloud plugin,
  which does not export the metric the tile reads.
- Alert Delivery's "since last delivered" tile shows an age counted from 1970
  until the first notification has been delivered.

### Not tested for this release

- Upgrading from 0.8.0, 0.8.1, 0.8.2 or 0.8.3 straight to 0.8.5.
- A rollback from 0.8.5 to 0.8.4.
- An air-gapped install.
- An alert reaching a phone: test alerts are read on the ntfy server, not on a
  subscribed client.
- Anything multi-node: the lab is a single node.

## [0.8.4] ... 2026-11-08

A patch release of dependency updates for the monitoring stack, the
notification server and the object store, with internal tracker references
removed from the shipped files. To upgrade from 0.8.3, change the nine
`targetRevision` pins to `v0.8.4` and push. Nothing else is required.

### What taking this patch costs

- **Hand actions:** none beyond the nine `targetRevision` pins.
- **Rollback:** a revision swap for every layer, with three components whose
  rollback was not measured. ntfy moves from v2.30.0 to v2.36.0: on the way it
  migrates its message cache to a newer schema (v2.31.1) and, at v2.36.0, zeroes
  the user table's daily-usage columns. Grafana moves from 13.2.4 to 13.3.0
  and may migrate its own database on first start. Garage moves from v2.4.1 to
  v2.5.0. None of the three was rolled back for this release. If their state
  matters to you, take the pre-upgrade backup that
  [upgrade.md](docs/deployment/upgrade.md) describes before you change the pins.
- **Images:** eight references in `images.txt` move, listed under Component
  versions; the count stays at 44, and the SBOM changes only in those versions
  and the Tockmox version it names.
- **Contract:** no `stable` values key moved, and no immutable field differs
  between the 0.8.3 and 0.8.4 renders.
- **Air-gap:** the static image-redirect check passed on 2026-11-07. An
  air-gapped install was not exercised for this release.

### Security

- **ntfy v2.36.0** carries the security fixes of the ntfy releases since
  v2.30.0: a build on Go 1.27.3 with the Go 1.27.2 security fixes, a
  subscription limited to 150 topics with duplicates ignored, every
  subscription of a user ended when their access to a topic is reset or the
  user is deleted, and Matrix push gateway requests refused unless their push
  key names a valid topic.

### Component versions

- kube-prometheus-stack chart 92.8.0 -> 92.17.0: Grafana 13.2.4 -> 13.3.0
  (`docker.io/grafana/grafana`, distroless), Alertmanager v0.34.1 -> v0.34.2,
  prometheus-operator v0.94.1 -> v0.94.2 and its config reloader v0.94.0 ->
  v0.94.2 (still pinned by digest)
- alloy chart 1.13.1 -> 1.15.0 (`docker.io/grafana/alloy` v1.20.1 -> v1.21.3)
- loki chart 18.16.0 -> 18.17.1 (Loki itself stays 3.7.8)
- prometheus-snmp-exporter chart 9.18.1 -> 9.19.0
- prometheus-smartctl-exporter chart 0.17.1 -> 0.19.0
- argo-workflows chart 2.0.14 -> 2.0.15 (Argo Workflows itself stays v4.1.6)
- `binwiederhier/ntfy` v2.30.0 -> v2.36.0
- `dxflrs/garage` v2.4.1 -> v2.5.0
- `ghcr.io/jkroepke/access-log-exporter` 0.5.0 -> 0.5.1
- Documentation build: mkdocs-material 9.7.7 -> 9.8.0, platformdirs 4.13.5 ->
  4.14.2
- Tockmox's own components (the Tockmox UI, the Security Posture Probe) did not
  change.

### Changed

- The shipped files no longer carry the project's internal tracker
  references. Comments in the chart templates, values files, tools and
  documentation now say what they meant to say without pointing at a tracker
  outside this repository. The CHANGELOG keeps its history as written, and
  `tools/check-no-site-specifics.sh` refuses a new reference anywhere else.
  What this changes in a rendered install is text only: the alert bridge's
  embedded script (docstrings) and several dashboard panel descriptions. Two
  hook Jobs, the gateway-key mint and the object-store credentials, take a new
  name because their name hashes the template text, so each runs once more on
  upgrade. Both re-run on the measured upgrade without a hand action (the
  layers they belong to reached Healthy), and both completed on the fresh
  install.

### How this release was tested

- **Upgrade from 0.8.3**, on a single-node k3s lab restored to the state
  recorded at 0.8.3's release, with a 5,001-row checksum table in each of its
  two CloudNativePG databases: the nine revision pins and nothing else. Every
  Application was Synced and Healthy on the candidate within four minutes of
  the pins merging, with no hand action. Both
  checksums read byte-identical afterwards, every volume claim stayed bound to
  the same volume, every sealed secret still decrypted and no volume shrank.
  All eight moved images ran with no restarts. On the upgraded install, a test
  alert went from Alertmanager v0.34.2 through the alert bridge to ntfy v2.36.0,
  Grafana 13.3.0 reported its database healthy, and an on-demand database
  backup completed to Garage v2.5.0.
- **Fresh install** of the candidate, on the same lab holding only k3s, Argo CD
  and Sealed Secrets: one `root.yaml` applied, every Application Synced and
  Healthy within nine minutes with no hand action. On that install: continuous
  archiving on both CloudNativePG clusters, an on-demand database backup, a
  restore drill that restored the database from the object store into a scratch
  cluster and found 99 tables, every identity blueprint applied, and a test
  alert delivered to the ntfy server.
- The static checks on the candidate, including the comparison of the 0.8.3 and
  0.8.4 renders for immutable fields (193 objects, none flagged), the values
  contract against 0.8.3 (62 stable keys, none moved), the alert-rule unit
  tests, and the documented installation paths run against a live cluster.

### Known issues

- LiteLLM's database migration Job still logs a `Read-only file system` error
  from `prisma generate` after the migrations have applied; the Job completes.

### Not tested for this release

- Upgrading from 0.8.0, 0.8.1 or 0.8.2 straight to 0.8.4.
- A rollback from 0.8.4 to 0.8.3, including the ntfy, Grafana and Garage
  rollbacks named above.
- An air-gapped install.
- An alert reaching a phone: the test alerts were read on the ntfy server, not
  on a subscribed client.
- Anything multi-node: the lab is a single node.

## [0.8.3] ... 2026-11-02

A patch release of dependency updates, carried for the cert-manager security
fix. To upgrade from 0.8.2, change the nine `targetRevision` pins to `v0.8.3`
and push. Nothing else is required.

### What taking this patch costs

- **Hand actions:** none beyond the nine `targetRevision` pins.
- **Rollback:** a revision swap, for every layer. Authentik moves from 2026.8.4
  to 2026.8.5 and applies no database migration (its `django_migrations` table
  held the same 777 rows before and after the upgrade), and no other bundled
  application with a database moved. Upgrading directly from 0.8.0 also crosses
  0.8.1's application updates (Authentik, LiteLLM, Open WebUI), which roll back
  only by restoring their databases: take the pre-upgrade backup that
  [upgrade.md](docs/deployment/upgrade.md) describes.
- **Images:** eight references in `images.txt` move, listed under Component
  versions; the count stays at 44, and the SBOM changes only in those versions
  and the Tockmox version it names.
- **Contract:** no `stable` values key moved, and no immutable field differs
  between the 0.8.2 and 0.8.3 renders.
- **Air-gap:** the static image-redirect check passed on 2026-11-02. An
  air-gapped install was not exercised for this release.

### Security

- **cert-manager v1.21.3** removes trust in the compromised eMudhra CA (the
  "emSign ECC Root CA - G3" root is gone from its images, and Go 1.26.10 makes
  `crypto/x509` refuse chains through the compromised intermediates). It also
  stops the controller copying a private key from a Secret the Certificate does
  not own: the next private key is now always written under a generated name.
  An ACME renewal loop is fixed, and Go and dependencies are updated for
  reported vulnerabilities. Upstream says all users should upgrade.
- Authentik 2026.8.5 carries the same certificate-related dependency update,
  with four small fixes of its own.
- The documentation build's pinned `certifi` and `Markdown` move to their
  latest patches; the `Markdown` patch sanitizes attribute names in two
  extensions. This applies to building the documentation site from source.

### Component versions

- authentik (chart and `ghcr.io/goauthentik/server`) 2026.8.4 -> 2026.8.5
- cert-manager (chart and the four `quay.io/jetstack/cert-manager-*` images)
  v1.21.2 -> v1.21.3
- argo-workflows chart 2.0.13 -> 2.0.14 (`quay.io/argoproj/argocli` and
  `workflow-controller` v4.1.5 -> v4.1.6)
- prometheus-blackbox-exporter chart 11.20.0 -> 11.20.2
  (`quay.io/prometheus/blackbox-exporter` v0.29.0 -> v0.29.1)
- prometheus-operator-crds chart 32.0.1 -> 32.0.2
- `caronc/apprise` 2.0.1 -> 2.0.2 (off by default)
- Documentation build: certifi 2026.10.19 -> 2026.10.23, Markdown 3.11.1 ->
  3.11.2, platformdirs 4.13.0 -> 4.13.5
- Tockmox's own components (the Tockmox UI, the Security Posture Probe) did not
  change.

### Changed

- RELEASING.md requires a Component versions list in every release's notes,
  as in this section.

### How this release was tested

- **Upgrade from 0.8.2**, on a single-node k3s lab restored to the state
  recorded at 0.8.2's release, with a 5,001-row checksum table in each of its
  two CloudNativePG databases: the nine revision pins and nothing else. All nine
  layers were Synced and Healthy on the candidate within about 80 seconds of
  Argo CD reading the new pins, with no retries and no hand action. Both
  checksums read byte-identical afterwards, every volume claim stayed bound to
  the same volume, every sealed secret still decrypted, no Longhorn volume
  shrank, the identity PostgreSQL did not restart, and every identity blueprint
  was applied. All eight moved images ran with no restarts, and a certificate
  forced to re-issue on cert-manager v1.21.3 was Ready again in five seconds.
- **Fresh install** of the candidate, on the same lab holding only k3s, Argo CD
  and Sealed Secrets: one `root.yaml` applied, every Application Synced and
  Healthy five minutes later with no hand action (Argo CD's own retries only).
  On that install: an on-demand database backup, a restore drill that restored
  the database from the object store into a scratch cluster and found 99
  tables, every identity blueprint applied, and a test alert delivered to the
  ntfy server.
- The static checks on the candidate, including the comparison of the 0.8.2 and
  0.8.3 renders for immutable fields (193 objects, none flagged), the values
  contract against 0.8.2 (62 stable keys, none moved), and the documented
  installation paths run against a live cluster.

### Known issues

- LiteLLM's database migration Job still logs a `Read-only file system` error
  from `prisma generate` after the migrations have applied; the Job completes.

### Not tested for this release

- Upgrading from 0.8.0 or 0.8.1 straight to 0.8.3. 0.8.2 measured the upgrade
  from 0.8.0, and this patch changes no chart template and applied no Authentik
  migration on the measured upgrade, but that path was not run for this
  release.
- An air-gapped install.
- An alert reaching a phone: the test alert was read on the ntfy server, not on
  a subscribed client.
- A rollback from 0.8.3 to 0.8.2.
- Anything multi-node: the lab is a single node.

## [0.8.2] ... 2026-10-25

A patch release: two fixes to how the identity layer applies Authentik
blueprints, one of which closes a 0.8.1 known issue, and documentation that now
states what a patch on the 0.8 line may contain. It is the first release cut by
the patch train described in RELEASING.md. To upgrade from 0.8.1, change the
nine `targetRevision` pins to `v0.8.2` and push. Nothing else is required.

### What taking this patch costs

- **Hand actions:** none beyond the nine `targetRevision` pins.
- **Rollback:** a revision swap, for every layer. No bundled application and no
  database schema moved since 0.8.1, so going back needs no database restore.
  Upgrading directly from 0.8.0 also crosses 0.8.1's application updates
  (Authentik, LiteLLM, Open WebUI), which roll back only by restoring their
  databases: take the pre-upgrade backup that
  [upgrade.md](docs/deployment/upgrade.md) describes.
- **Images:** no change. `images.txt` lists the same 44 images as 0.8.1, and
  the SBOM differs only in the Tockmox version it names.
- **Contract:** no `stable` values key moved, and no immutable field differs
  between the 0.8.1 and 0.8.2 renders. The identity chart's defaults gain a
  liveness probe, a `postStart` hook and a rollout strategy for the Authentik
  worker (under Fixed).
- **Air-gap:** the static image-redirect check passed on 2026-10-24. An
  air-gapped install was not exercised for this release.

### Fixed

- **A changed Authentik blueprint is now applied even when Authentik's file
  watcher has died.** The watcher can stop without a trace, after which a
  blueprint synced by Argo CD was mounted in the worker and never applied, with
  everything green. The worker now records a hash of `/blueprints/mounted` at
  start and its liveness probe compares it, so a change restarts the worker's
  container (one restart, a `Liveness probe failed` event saying why, about a
  minute or two after the sync) and the restart applies the file. It covers
  blueprints a site mounts through `authentik.blueprints.configMaps` and
  `.secrets`. A site that replaces `authentik.worker.livenessProbe` has to keep
  the hash comparison, and a blueprint mounted outside `/blueprints/mounted`
  still needs a restart or a restart controller.
- **A blueprint added by an upgrade is no longer missed.** During the rollout
  the new worker queued its discovery pass and the old worker, which does not
  have the file yet, took it and found nothing; the blueprint then stayed
  absent until the hourly discovery. The Authentik worker now rolls with
  `maxSurge: 0` and `maxUnavailable: 100%`, so the old worker is stopped first.
  The cost is a gap of one worker start, tens of seconds, with no worker: queued
  background work waits and logins are unaffected. It is not `type: Recreate`
  because Argo CD's ServerSideApply cannot switch a live Deployment to it. This
  was a 0.8.1 known issue. On the upgrade from 0.8.0, which adds the ntfy portal
  tile, every identity blueprint had been applied when read, under five minutes
  after Argo CD read the new pins; on 0.8.1 the tile took 36 minutes.

### Security

- The documentation build's pinned `certifi` is 2026.10.19, which removes the
  compromised emSign intermediate certificates
  ([GHSA-6q48-6c7w-9gw2](https://github.com/advisories/GHSA-6q48-6c7w-9gw2)).
  It applies to building the documentation site from source. No chart and no
  image changes.

### Changed

- **SECURITY.md states the support window for a release line**: the current
  `release-X.Y` line receives patch releases until the next minor's final tag,
  and a security fix may ship ahead of the normal cadence.
  [upgrade.md](docs/deployment/upgrade.md) now says that a patch may update
  bundled applications, and that the pre-upgrade backup is required whenever a
  patch's notes name an application that migrates its database.
- The Tockmox UI page gives the sign-in alert's real timing: it fires about six
  minutes after the first failed sign-in.

### How this release was tested

- **Upgrade from 0.8.1**, on a single-node k3s lab running 0.8.1 with a
  5,001-row checksum table in each of its two CloudNativePG databases: the nine
  revision pins and nothing else. Every layer had synced 73 seconds after Argo
  CD read the new pins, and all were Healthy at the next read, under three
  minutes after, with no retries and no hand action. Both checksums read
  byte-identical afterwards, every volume claim stayed bound to the same volume,
  every sealed secret still decrypted, no Longhorn volume shrank, the identity
  PostgreSQL did not restart, and every identity blueprint was applied. The
  Authentik worker rolled with no surge, as the fix above intends.
- **Upgrade from 0.8.0, skipping 0.8.1**, from a recorded 0.8.0 install with its
  own checksum tables: every layer had synced 96 seconds after Argo CD read the
  pins and all were Healthy at the next read, about four minutes after, with no
  retries and no hand action. Authentik, LiteLLM and Open WebUI moved to their
  0.8.1 versions with no restarts, the LiteLLM migration Job completed, the
  identity PostgreSQL stayed up, a
  secret sealed under 0.8.0 still decrypted, both checksums were unchanged, and
  every blueprint, including the new ntfy tile's, was applied.
- **Fresh install** of the candidate, on the same lab holding only k3s, Argo CD
  and Sealed Secrets: one `root.yaml` applied, every Application Synced and
  Healthy in under eight minutes with no hand action (Argo CD's own retries
  only). On that install: an on-demand database backup, a restore drill that
  restored the database from the object store into a scratch cluster and found
  99 tables, every identity blueprint applied, and a test alert delivered to the
  ntfy server.
- The static checks on the candidate, including the comparison of the 0.8.1 and
  0.8.2 renders for immutable fields (193 objects, none flagged) and the values
  contract against 0.8.1 (62 stable keys, none moved).

### Known issues

- LiteLLM's database migration Job still logs a `Read-only file system` error
  from `prisma generate` after the migrations have applied; the Job completes.

### Not tested for this release

- An air-gapped install.
- An alert reaching a phone: the test alert was read on the ntfy server, not on
  a subscribed client.
- A rollback from 0.8.2 to 0.8.1.
- Anything multi-node: the lab is a single node.

## [0.8.1] ... 2026-10-19

A patch release: fixes found since 0.8.0, the dependency updates that waited for
it, and one memory limit an upgrade proved too small. To upgrade from 0.8.0,
change the nine `targetRevision` pins to `v0.8.1` and push. Nothing else is
required.

### Fixed

- **The LiteLLM proxy no longer crash-loops when it starts before its
  database**, as it did on an upgrade or a reboot that restarted both: it now
  waits in an init container until the database answers. A site that sets its
  own `litellm.extraInitContainers` replaces that list and has to restate the
  wait to keep it.
- **Moving an application's access from `users` to `admin` now removes the
  user-group binding.** Before, users kept access after the move.
- **The identity layer's bundled PostgreSQL has a 512Mi memory limit** (was
  224Mi). On the upgrade from 0.8.0 the old limit was reached and the database
  was restarted once mid-upgrade; it recovered with every migration applied,
  but the limit had been sized from an idle day.
- **The Security Posture Probe add-on reaches `deployed` (and Healthy under Argo
  CD) on its first sync**, on a StorageClass that waits for a first consumer
  such as k3s's `local-path`. This was a 0.8.0 known issue.
- **ntfy has a tile on the sign-in portal** (`links.ntfy`, `access: users` by
  default). ntfy keeps its own sign-in.

### Changed

- Open WebUI 0.12.3 and LiteLLM 1.105.1 (the LiteLLM release fixes lost and
  double-counted spend-log rows). Open WebUI's websocket redis is pinned to
  7.4.11-alpine instead of its 2025 default.
- Authentik 2026.8.4. Its bundled PostgreSQL moved its default image from
  `17.11-bookworm` to `17.11-trixie`; Tockmox keeps `17.11-bookworm` for 0.8.x,
  because the change of operating system changes the collation library under an
  existing database.
- argo-workflows 2.0.13, kube-prometheus-stack 92.8.0, Loki 18.16.0, Traefik
  41.7.1, snapshot-controller 5.4.0 (external-snapshotter v8.7.0), ntfy v2.30.0.
  `images.txt` and the SBOM list them, and CI now fails when `images.txt` is
  stale.

### How this release was tested

- **Upgrade from 0.8.0**, on a single-node k3s lab: a fresh install of 0.8.0,
  then the nine revision pins and nothing else. All layers Synced and Healthy 89
  seconds after Argo CD read the new pins, with no retries and no hand action. A
  5,001-row checksum table in each of two CloudNativePG databases read
  byte-identical before and after, every volume claim stayed bound to the same
  volume, a secret sealed under 0.8.0 still decrypted, the LiteLLM proxy did
  not restart, and the identity PostgreSQL stayed up (it peaked at 288 MiB).
  The first candidate ran the same upgrade and found the memory limit above.
- **Fresh install** of the candidate, on the same lab holding only k3s, Argo CD
  and Sealed Secrets: one `root.yaml` applied, every Application Synced and
  Healthy with no hand action (Argo CD's own retries only). On that install: an
  on-demand database backup, a restore drill that restored the database from the
  object store into a scratch cluster and found 99 tables, every identity
  blueprint applied, and a test alert delivered to the ntfy server.
- The Security Posture Probe add-on, installed both with `helm --wait` and as
  the documented Argo CD Application, on `local-path`.

### Known issues

- On an upgrade, a portal tile that is new in the release (in 0.8.1, the ntfy
  tile) can take up to an hour to appear: during the rolling update its
  blueprint can be picked up by an Authentik worker that does not have the file
  yet, and Authentik applies it again at its next hourly discovery. A fresh
  install is not affected.
- LiteLLM's database migration Job still logs a `Read-only file system` error
  from `prisma generate` after the migrations have applied; the Job completes.

### Not tested for this release

- An air-gapped install.
- An alert reaching a phone: the test alert was read on the ntfy server, not on
  a subscribed client.
- A rollback from 0.8.1 to 0.8.0.

## [0.8.0] ... 2026-10-12

The first public release of Tockmox. Earlier versions were built and run in a
private repository and were never published, so there is nothing to upgrade
from: start with [install.md](docs/deployment/install.md), or the
[Quickstart](README.md#quickstart).

What it is: a Kubernetes platform for running your own AI on hardware you
control, delivered as Helm charts and reconciled by Argo CD from your own site
repository.

- **AI**: a chat console (Open WebUI) and a model gateway (LiteLLM) in front of
  your own models. An optional policy gate keeps each class of request off
  the endpoints it may not reach.
- **Identity**: one sign-in for every console (Authentik).
- **Observability**: metrics, logs, dashboards and alerts that reach a phone
  (Prometheus, Alertmanager, Grafana, Loki, Alloy, ntfy), with a heartbeat that
  proves the alert path is alive.
- **Platform**: storage, databases, ingress, certificates and patching
  (Longhorn, CloudNativePG, Garage, Traefik, MetalLB, cert-manager, kured), with
  database backups and a scheduled restore drill that proves they restore.
- **Policy**: default-deny networking and admission guardrails.
- **DevOps**: Argo Workflows behind single sign-on (optional).
- **Tockmox UI** (experimental): one page that says whether the platform is
  healthy and where every console is.

Every component turns off on its own, and the licence of each is in
[third-party-licenses.md](docs/third-party-licenses.md). What has been proven,
on what hardware, and what has not: [project-status.md](docs/project-status.md).

### How this release was tested

- **Fresh install**, on a single-node k3s lab that held only k3s, Argo CD and
  Sealed Secrets: one `root.yaml` applied, every layer Synced and Healthy with
  no hand action (Argo CD's own sync retries only). On that install: a backup of
  each database, a restore drill that restored the newest backup into a scratch
  cluster and found 99 tables, a test alert delivered to a subscribed ntfy
  client, a chat answered through the model gateway and found in its spend log,
  sign-up closed with the bootstrap administrator signing in, and these docs
  published from the release candidate's tag.
- **Upgrade from the last private release (0.7.2)**, on the same lab: the nine
  revision pins and the one new required value, nothing else. All layers Synced
  and Healthy about 8 minutes after the push. A 5,001-row checksum table in each
  of two CloudNativePG databases read byte-identical before and after, every
  volume claim stayed bound to the same volume, and a secret sealed under 0.7.2
  still decrypted.
- **A six-node site** ran the release candidate, through a rolling reboot of
  every node, with no container killed for memory.

### Known issues

- The Security Posture Probe add-on (experimental) keeps its reports on a volume
  that binds only when its first run starts. On a StorageClass that waits for a
  first consumer, as k3s's `local-path` does, `helm install --wait` times out
  and the release reads `failed` although every object is created; under Argo
  CD the add-on shows Progressing until its first run. Install it without
  `--wait`, or run it once with `run-now.sh`.
- LiteLLM's database migration Job logs a `Read-only file system` error from
  `prisma generate` after the migrations have applied. LiteLLM treats that step
  as optional and the Job completes; the message is not a failure.

### Not tested for this release

- An air-gapped install. The documented route is unchanged, but it was not
  re-run against this release.
- The restore drill's first *scheduled* run: on the test install the drill was
  started by hand from its own schedule's template, because the install came up
  after that week's slot.
- The Security Posture Probe under Argo CD (installed with Helm only), and the
  experimental features (the Tockmox UI aside) beyond confirming they stay off
  by default.

[Unreleased]: https://github.com/tockmox/tockmox/compare/v0.9.1...main
[0.9.1]: https://github.com/tockmox/tockmox/releases/tag/v0.9.1
[0.9.0]: https://github.com/tockmox/tockmox/releases/tag/v0.9.0
[0.8.7]: https://github.com/tockmox/tockmox/releases/tag/v0.8.7
[0.8.6]: https://github.com/tockmox/tockmox/releases/tag/v0.8.6
[0.8.5]: https://github.com/tockmox/tockmox/releases/tag/v0.8.5
[0.8.4]: https://github.com/tockmox/tockmox/releases/tag/v0.8.4
[0.8.3]: https://github.com/tockmox/tockmox/releases/tag/v0.8.3
[0.8.2]: https://github.com/tockmox/tockmox/releases/tag/v0.8.2
[0.8.1]: https://github.com/tockmox/tockmox/releases/tag/v0.8.1
[0.8.0]: https://github.com/tockmox/tockmox/releases/tag/v0.8.0
