<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# The app test

One runner and five steps, the same for every app: install it, sign in and use it, back it up, restore the
backup into an empty namespace, stop it and see the alert.

**Run it only on a cluster you will throw away.** It installs, stops and deletes things.

```bash
KUBE_CONTEXT=lab APPTEST_DISPOSABLE=lab APPTEST_DOMAIN=int.example.com \
  python3 tests/app-test/run.py tandoor
```

`--all` tests every folder under `apps/`. With no app there, the run is red: nothing was tested.
It needs `kubectl`, `curl`, `bash` and Python 3 with PyYAML.

The rest of this page is the contract between the runner and an app.

An app supplies five small scripts. The shared part does the waiting, the checking and the cleaning up.
**A script reports what it did. It never decides that a step passed.**

## What an app folder holds

`apps/<app>/recipe.yaml`, as `tools/check-app-recipe.py` reads it. Its `tests:` block names five executable files inside the folder:

```yaml
tests:
  install: tests/install.sh
  sign_in: tests/sign_in.sh
  backup: tests/backup.sh
  restore: tests/restore.sh
  alert: tests/alert.sh
```

Two names are fixed by the folder's name: the app runs in the **namespace** `<app>`, under the **Argo CD Application** `<app>` (in `argocd`).

## The five scripts

The first argument is a verb. The shared part calls each verb.

| Script | Call | It must | Output read |
|---|---|---|---|
| `install.sh` | `on` | Turn the app's switch on, the way its doc page says. Do not wait for health | none |
| | `off` | Turn it off and delete what `on` made, the namespace too. Safe to call twice, or after a failed `on` | none |
| `sign_in.sh` | `act MARKER` | Sign in through the identity provider as the test user, then make one real thing in the app that holds MARKER (a recipe with that title, say) | none |
| | `find MARKER` | Sign in, look for that thing through the app. 0 if it is there, 1 if not | none |
| `backup.sh` | `take` | Start a backup now and wait until it completes | last line: the backup's name |
| | `holds NAME MARKER` | 0 if that backup holds MARKER's data, 1 if not | none |
| `restore.sh` | `into NAMESPACE` | Restore the newest backup into this empty namespace, and wait until it can be read. Never touch the live app | none |
| | `find NAMESPACE MARKER` | Look in the restored copy only. 0 if MARKER is there, 1 if not | none |
| `alert.sh` | `name` | Name the alert that says the app is down | last line: the alertname |
| | `pods` | Give the label selector of the app's own pods, not its database's | last line: `key=value[,key=value]` |

## Exit codes

| | 0 | 1 | 2 | 3 | 5 |
|---|---|---|---|---|---|
| **App script** | done, or yes | failed, or no | bad call | cannot run here (a tool is missing). The step is a SKIP. Say why on the last line of stderr | it does not apply, because the app stores no data. See [below](#an-app-that-stores-no-data) |
| **Runner** | every step PASS or NA, and nothing left behind | a FAIL, or something left behind | bad call, or the cluster cannot be used | no FAIL, but a step was skipped. **Never green** | not used |

Any other code from an app script is a FAIL. So is running past its time limit.

## Log lines

One line for each step, always five, in this order. The app scripts' own output goes above, each line starting with `  | `.

```
APPTEST app=tandoor step=install result=PASS seconds=212 reason="14 objects Healthy"
APPTEST app=tandoor step=sign_in result=FAIL seconds=31 reason="the thing made is not there when read back"
APPTEST app=tandoor step=backup result=SKIP seconds=0 reason="needs sign_in, which did not pass"
APPTEST app=tandoor step=cleanup result=PASS seconds=40 reason="nothing left"
APPTEST app=tandoor run=RED pass=1 fail=1 skip=3 na=0
```

`run=GREEN` needs five lines that are PASS or NA, and a clean `cleanup` line. `restore` needs `backup`, `backup` needs `sign_in`, and all need `install`. `alert` needs only `install`.

## An app that stores no data

A search page, say. It has nothing to back up, nothing to restore, and nothing to read back. **It says so in its
recipe, on one line, with the reason:**

```yaml
stores_no_data: "SearXNG answers a search and keeps nothing"
```

Then three calls, and no other, may end with exit code 5, "does not apply":

| Call | What the runner makes of it |
|---|---|
| `sign_in.sh find` | The step still passes, because `act` and the sign-in were checked. Its line says that the read-back does not apply |
| `backup.sh take` | The step is NA |
| `restore.sh into` | The step is NA |

NA is not SKIP. SKIP means that a check could not run, and that is never green. The reason comes from the recipe, so
it is reviewed. It is on the line of each such step, and the last line names them all:

```
APPTEST app=searxng step=backup result=NA seconds=0 reason="does not apply: SearXNG answers a search and keeps nothing"
APPTEST app=searxng run=GREEN pass=3 fail=0 skip=0 na=2 does_not_apply="sign_in read-back (...); backup (...); restore (...)"
```

**It is not a way out.** An app that answers 5 fails that step, and the run is red, unless all of this holds:

- `recipe.yaml` has `stores_no_data` with a reason.
- The parts `database`, `backup`, `restore` and `alert_backup` are all `{na: reason}`.
- No YAML file or template of the app has a volume that lasts, a database, or the word backup outside a comment.
  `tools/check-app-recipe.py` refuses the recipe for the same things.
- The running app has none either: no volume claim in its namespace, no database or backup among its objects, and no
  pod with a volume other than settings, secrets and scratch space that ends with the pod.

**What this cannot see:** an app that keeps its data somewhere else, such as in a database outside the cluster, or in
scratch space that it loses at every restart. The reviewer of the recipe has to ask.

## What a script gets (environment)

| Variable | Meaning |
|---|---|
| `KUBE_CONTEXT` | The cluster. Set by the caller and never guessed. **Every `kubectl` call carries `--context "$KUBE_CONTEXT"`** |
| `APPTEST_DISPOSABLE` | The same context name again. The runner refuses without it: a run deletes what it installs, so somebody must say that this cluster may be thrown away |
| `KUBECONFIG` | Passed on if the caller set it |
| `APPTEST_APP`, `APPTEST_NAMESPACE` | The folder's name (both) |
| `APPTEST_RUN` | This run's id: eight lower-case hex digits. Use it in the backup folder's name, so two runs never share one |
| `APPTEST_DOMAIN` | The site's internal domain. The app is at `<something>.$APPTEST_DOMAIN`, sign-in at `auth.$APPTEST_DOMAIN` |
| `APPTEST_SCHEME` | `https` or `http` |
| `APPTEST_INGRESS_IP` | Optional. The address to connect to for every name under the domain, when this seat has no DNS for it |
| `APPTEST_CA` | Optional. A file with the site's own certificate authority. Certificates are always checked |
| `APPTEST_USER`, `APPTEST_PASSWORD` | The test user, in `tockmox-users`. Made for this run. The password is set for `sign_in.sh` only. Never print the password |
| `APPTEST_TMP` | A scratch folder, deleted at the end |
| `APPTEST_LIB` | The folder with the helpers below |
| `APPTEST_PRODUCT_REPO`, `APPTEST_PRODUCT_REVISION` | Optional. Where Argo CD reads the app from, when it is not in the release the cluster runs (a pull request, say). Without them, `install.sh` uses the platform's own source |
| `APPTEST_SITE_REPO` | Optional. A clone of the site repository, for a switch that lives there |

## What the shared part does

| Step | The shared part checks |
|---|---|
| install | Before: no such namespace and no such Application. After `on`: the Application is Synced and Healthy, every object in it that has a health is Healthy, it holds a workload, and every workload in the namespace is ready |
| sign_in | Makes the test user. After `act`: Authentik's own event log shows that this user was let into an application. `find` finds the marker, and does **not** find one that was never made |
| backup | `take` gives a name, `holds` says yes for the marker |
| restore | Makes an empty namespace, calls `into`. `find` finds the marker, and does **not** find one that was never made. The live app still has the marker |
| alert | The alert is not active before. Stops the app itself (a quota of 0 pods, then deletes the pods `pods` selects, so Argo CD does not undo it). Waits for the alert in Alertmanager. Takes the quota out and waits until the alert has cleared and the app is ready |
| cleanup | Always, also after a failure or Ctrl-C: takes the quota out, `off`, deletes the restore namespace, the store rule and the test user, and reads each back as gone. What `off` leaves is deleted too, and the run is still red |

## Helpers, if you want them

`. "$APPTEST_LIB/app.sh"` gives:

- `k ARGS...`: `kubectl` with the context.
- `app_sign_in START_URL`: signs the test user in through Authentik, starting at the app's own sign-in address. Handles a start page that is a form with a button (Django). The cookies are then used by `app_curl`.
- `app_curl ARGS...`: `curl` with those cookies and `APPTEST_INGRESS_IP`.
- `cnpg_backup CLUSTER`: an on-demand backup of a CloudNativePG database through the Barman plugin. Waits, prints its name.
- `cnpg_backup_holds NAME CLUSTER DATABASE SQL`: yes when SQL returns a row in the live database and that backup ends after the point the database had reached when it was asked for.
- `cnpg_restore NAMESPACE CLUSTER STORE DATABASE OWNER`: copies the ObjectStore and its credentials into the namespace, lets it reach the shipped store, recovers a new cluster of the same name, and waits.
- `cnpg_has NAMESPACE CLUSTER DATABASE SQL`: 0 when SQL prints a line, 1 when it does not, 2 when the database cannot be read.

An app with a volume and no database writes its own `backup.sh` and `restore.sh`.
Anything a script makes outside its namespace carries the label `tockmox.io/app-test=$APPTEST_RUN`.
A restore may use an Argo CD Application of its own. Its name is then the restore namespace's name.

## Limits

Seconds, each can be set in the environment: `APPTEST_INSTALL_WAIT` 1200, `APPTEST_SCRIPT_WAIT` 900 (one script call), `APPTEST_ALERT_WAIT` 1500, `APPTEST_CLEAN_WAIT` 300.

## What the cluster must have

A full Tockmox install, thrown away afterwards. `auth.<domain>` and the app's name must resolve **inside** the cluster, because an app fetches the provider's settings from there. Backup files stay in the object store until the cluster is thrown away: the runner cannot see into the store, and says so.

## What a green run does not prove

- That the alert reaches a phone. The test reads Alertmanager, not what Alertmanager sends on.
- That the backup survives the loss of the cluster. The shipped object store is inside it.
- That the page looks right. The app is used through its addresses, not through a browser.
- That an upgrade of the app works.

## The test of the test

```bash
python3 tests/app-test/test_app_test.py
```

It needs no cluster and takes a few minutes. A fake app, `fake/apps/notes`, must pass, and each broken copy of it
must go red at its own step and at no other. `kubectl`, Authentik and the app's website are stand-ins, so this
proves what the runner decides.

**On a real cluster:** run on 2026-12-27 on a throwaway one-node cluster with release 0.9.0 and Private AI off, with
the first real app. The first run found two faults in that app's backup. With both fixed, all five steps passed.

`fake/apps/notes/tests` is also the shortest example of the five scripts.
