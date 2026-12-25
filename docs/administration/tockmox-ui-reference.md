---
okf_version: "0.2"
type: Reference
title: "Tockmox UI reference"
description: "The console's menus, trend panels, network policy, alerts, settings defaults and limits."
tags: [tockmox-ui, networkpolicy, reference]
status: draft
generated:
  by: hand
  at: 2026-12-23
tockmox:
  classification: public
  audience: [operator]
---

# Tockmox UI reference

Look things up here. To use or set up the console, start at
[the Tockmox UI](tockmox-ui.md).

## Finding your way around

The top bar has four sections for administrators: **Home**, **Status**, **AI**
and **Platform**. Everyone else sees Home, plus any feature a non-administrator
may open. AI and Platform list their pages in a rail on the left (chips above
the page on a narrow screen):

| Section | Pages |
|---|---|
| AI | Models, Inbox, Budget, Profiles; Inference nodes |
| Platform | Overview, Cases, Organization, Schedule and Specialists when Platform Management is on; Settings, Identity, Updates, Changes, Site history and Activity (Identity, Changes, Site history and Activity show when their actions are on), then the features you installed (such as Security posture) |

The right-hand side of the bar holds three things:

- **The health pill** (administrators): the worst state and how many parts
  of the stack need a look, on every page, linking to Status. On a new
  installation with nothing wrong it can read **Running · 1 to set up**.
- **Help:** the documentation, the page of it that explains the page you are
  on, **If something is down**, a problem report, and
  About. A dot on the button means a newer release is in the verified feed.
- **Your account:** Appearance, your sign-in settings, Sign out.

The site's name is in the browser tab title and the footer, not the bar. The
running version is in the footer and on **Help › About**. The old `/version`
page is **Platform › Updates** (`/platform/updates`); the old address
redirects there.

### Appearance

Choose **System**, **Light** or **Dark** in your account menu. System follows
your computer's setting and is the default. The choice is stored in this
browser only (`localStorage`, key `tockmox-theme`), so another browser or a
private window starts on System. The one script the UI loads,
`/static/kit/shell.js`, applies the choice before the page is drawn and runs
the header menus; it comes from the UI's own origin, like everything else.
Without JavaScript the pages render dark, the menus still open, and the
Appearance control is not shown.

## Trends

Status, AI › Models, AI › Inference nodes and Platform Management draw small
trend panels from the same Prometheus the pages already read: on Status, the
last 24 hours of alerts firing, scrape targets up, consoles reachable, the
busiest node's memory, the fullest volume and the next certificate expiry; on
AI, calls per day, latency, errors and hosted spend through the model gateway,
and engines healthy and restarting per node; on Platform, the days since a
restore drill passed. A part's drawer on Status shows its own last 7 days.

- Each panel's title links to the Grafana board that explains it, when you can
  open Grafana. The panels are drawn by the UI, not embedded, so no Grafana,
  CSP or NetworkPolicy setting changes.
- A query that fails or returns nothing reads **Unknown** with the reason,
  never a flat line at zero.
- The expressions live once, in `app/panels.yaml` in the image; the
  **Tockmox / Status** board in Grafana is generated from the same file
  ([monitoring](../operations/monitoring.md)).
- Panels read Prometheus once a minute at most, at a coarse step (15 minutes for
  24 hours, 2 hours for 7 days). Administrators only.

## What the chart fills in

**The console tiles default to what this release turns on.** With `config.apps`
unset, the chart renders one tile per console: Chat and the model gateway from
the AI layer's own switches and hosts, Grafana, ntfy and Workflows from the
capability switches every layer shares, each at its derived
`<name>.<internalDomain>` host and with the shipped group mapping (Chat for
everyone, Grafana for `tockmox-users` and admins, the rest for admins). The AI
layer cannot see another layer's per-app override or renamed host, so a site
that has either sets `config.apps` itself; set, the list is exactly yours.
Every app needs `id`, `name`, `url`, and optionally `icon`, `description` and
`groups` (`["*"]` is every signed-in user).

**Documentation links.** The **Help** menu opens the documentation site of your
own install, at `docs.<internalDomain>` (`config.site.docsUrl` overrides it), once
[it has been published](serving-static-sites.md#publishing-the-product-documentation).
Until then it opens the same pages in the source repository, at the running
release (`config.site.docsRepoUrl`, default `https://github.com/tockmox/tockmox`).
The console asks your documentation site for the marker that a publish leaves
there, waits at most 1.5 seconds, and keeps the answer: five minutes for yes, one
minute for no. It contacts nothing outside the site. On a disconnected site the
repository does not open, so publish the documentation there. **About** has the
repository link too, for when the site's own documentation is down.

**The footer names the running Tockmox release**, read from the layers' Argo CD
revision like the version page, and, for admins with the update check on, a
"New version available" pill. On a commit rather than a tag it says so. It is reached at `tockmox.<internalDomain>` unless you set
`tockmoxUi.ingress.host`, or turn the Ingress off with
`tockmoxUi.ingress.enabled: false`.

**Which Applications are the Tockmox layers** decides the running version the
UI reports. Unset, `config.tockmoxRepo` means the Applications whose first
source path is `charts/tockmox-<layer>`, whichever repository serves them, so a
site that mirrors the product tree ([airgap](../deployment/airgap.md), section
5) reads its version like one on github.com. Set
`config.tockmoxRepo: https://forge.example/tockmox/tockmox` to match on one
repository URL instead; with it set, a layer served from anywhere else reads
"Version unknown" and the reason names the URL it was looking for.

## What it may reach

The pod carries `tockmox.com/isolated`, so the policy layer's namespace-wide
allows skip it, ingress and egress alike, and its own NetworkPolicy is the whole
of what it may do. It reaches nothing in its own namespace: not the model
gateway, not Open WebUI.

**In:** Traefik's pods, on 8080; Prometheus, on the metrics port 9464 (see
[Its own failures](#its-own-failures-logs-metrics-alerts)). Nothing else in the
cluster reaches it.

**Out:**

| To | When |
|---|---|
| DNS in `kube-system` | always |
| the Kubernetes API, on 6443 | always: `tockmoxUi.networkPolicy.apiServer`, or `global.lanCIDR` when that is empty |
| Prometheus and Alertmanager | always; the policy layer's `allow-from-tockmox-ui` admits it at the monitoring namespace's end |
| Traefik's pods | always (the OIDC issuer is served through it; but see [When sign-in is unavailable](tockmox-ui.md#when-sign-in-is-unavailable) if the issuer's name resolves to a LoadBalancer address) |
| `inferenceNodes.probe.allowedCidrs` | **only when that list is set** (the probe is off by default) |
| HTTPS to the internet, except private ranges | **only when `config.updateCheck.enabled` with an `https://` feed** (a feed mounted from a ConfigMap needs none) |
| `tockmoxUi.networkPolicy.extraEgress` | whatever you add |

With probing and the update check off, the UI cannot reach an inference node or
the internet at all, and the render check holds that.

**Kubernetes authority:** get and list on nodes, and on Argo CD applications in
their namespace; with [Platform Management](platform-management.md) on, list on
Argo CronWorkflows and Workflows as well; and `get` on one ConfigMap in the identity
namespace, `tockmox-identity-open-applications`, through a Role and RoleBinding
the identity layer renders ([Open applications](tockmox-ui.md#open-applications)). No
Secrets and no writes. The Role and RoleBinding for Argo CD applications live in
the Argo CD namespace, so the Application that installs the AI layer must be
allowed to create them there. With actions on, the UI also reaches the `tockmox-actions`
pod on 8081, and nothing about its own authority changes
([Taking action](tockmox-ui.md#taking-action)).

## Its own failures: logs, metrics, alerts

Every failure the UI catches is logged at WARNING on logger `tockmox_ui` (the
stage or source, the exception class and its message; never a token, cookie or
claim) and counted:

| Metric | Labels | What |
|---|---|---|
| `tockmox_ui_oidc_failures_total` | `stage`: `discovery`, `token` | a sign-in step that failed |
| `tockmox_ui_source_failures_total` | `source`: the status source's name | a read of a status source that failed |

Every series exists at 0 from the pod's start, so `increase()` sees the first
failure. The counters are served at `/metrics` on port 9464
(`TOCKMOX_UI_METRICS_PORT`), **not** on the app port: the Ingress routes the
whole app port to the UI's host, and `/metrics` there would be readable without
signing in. The NetworkPolicy admits Prometheus to 9464 and nothing else.

With the observability capability's `serviceMonitors` on, the chart adds a
ServiceMonitor and two alerts:

| Alert | Fires when |
|---|---|
| `TockmoxUISignInFailing` | any sign-in step failed in the last 15 minutes (for 5m), labelled by `stage` |
| `TockmoxUIUnreachable` | Prometheus has had no healthy scrape of the UI for 10 minutes: the pod is gone or not Ready, or its policy no longer admits Prometheus |

Source failures are counted but not alerted: the UI reads a source only when a
page asks for it, so their rate measures page views as much as health. The
status page and `/api/v1/status` already show a failing source as `unknown`.

## Accessibility, and what has not been assessed

The console's colours are checked against WCAG contrast in both themes
(`tockmox-ui/tests/test_ui_kit.py`), and its tests assert the landmarks and
labels a screen reader relies on, page by page. Those are design checks, not a
conformance assessment: no audit with assistive technology has been run, and
Tockmox publishes no VPAT or Accessibility Conformance Report. The chat console,
Open WebUI, is an upstream project and its accessibility is its own
([frontend posture](../frontend-posture.md)).

## What tockmox-actions holds

**What `tockmox-actions` holds**, one narrow grant per kind, all in
`templates/tockmox-actions.yaml`:

- Alertmanager's API, by NetworkPolicy, for silences and the test alert.
- In each run-now namespace, `get` on the allowlisted CronJobs by name and
  `create` on Jobs. The `tockmox-actions-jobs` admission policy admits a Job from
  this identity only when it is owned by an allowlisted CronJob.
- In each restart namespace, `get` and `patch` on the allowlisted workloads by
  name. The `tockmox-actions-restart-*` admission policies refuse any change
  from this identity but the pod template's `kubectl.kubernetes.io/restartedAt`
  annotation.
- With `identity` on, the API token of an Authentik service account whose own
  permissions keep it to non-administrators and the user group
  ([identity, "From the console"](identity.md#from-the-console)).
- With `changes` on, the built-in forge's change bot's token (it opens changes
  and cannot approve them) and the console's OAuth2 client secret, which acts
  only as the person who signs in to the forge. No forge admin credential:
  `tools/check-actions.py` fails the render if any pod in the AI layer names one.
- With `changes` on, a network path to `argocd-server` (port 8080), to tell its webhook
  after a merge that the site repository changed. No credential goes with it. The pod can
  ask Argo CD to look at Git again, and could open Argo CD's sign-in page and try an
  account it does not have. It cannot sync, change or read an Application that way.
- `create` on ConfigMaps in its own namespace and `get`/`update` on its record,
  `tockmox-actions-activity`, which **Activity** reads (the last 300 actions).
- Only the UI pod may reach it.

**What is still trusted, plainly:** a Job is created from its CronJob's own
template, but the admission policy cannot compare the two, so a compromised
`tockmox-actions` pod could run a pod of its choice in an allowlisted namespace,
within that namespace's Pod Security level. Keep the run-now allowlist to
namespaces you would trust with that.

The built-in forge's namespace is held tighter, because it holds the forge's
admin Secret and the identity that can repoint Argo CD. There a second policy,
`tockmox-actions-forge-jobs`, admits a Job from `tockmox-actions` only as the
move's own Job or in the off-site copy's own shape: no ServiceAccount of its
own and no token, the copy script as its command, no environment read from a
Secret, and no volume but the copy's script, Secret, CA and scratch space. With
run-now off it admits nothing but a move. What is left there: the image is not
pinned (it is your forge's own image, which this chart does not know), so a
compromised `tockmox-actions` pod could run an image of its choice with the
off-site copy's credentials, and with nothing else of that namespace. A CronJob
of your own that you add to run-now in the forge's namespace must have that
same shape, or its button is refused; put it in another namespace.

## The Settings page

**Platform › Settings** (`/platform/settings`, admins) lists each
[capability](capabilities.md), one switch for a whole story such as single sign-on
or backups. Before 0.9.0 the page was called Capabilities; its old address,
`/capabilities`, leads here. Two facts stand beside each switch:

- **Set to**: the switch in your site repository, with who last changed it in the
  console, or **Set by hand** when a layer's own values file sets it too. Where the
  console cannot read the repository, this is the switch as the AI layer resolves it.
- **Deployed**: whether Argo CD reports the owning layer running the
  capability's own workload (Authentik's server, the Prometheus, ntfy or the
  alert bridge, Open WebUI or the gateway, Garage, the hardware exporters, the
  Argo Workflows controller, the policy layer's NetworkPolicies), read from the
  Applications' `status.resources`. No permission beyond the Applications the
  UI already reads.

After a Save the row reads **Turning on** or **Turning off** until Argo CD reports that
layer in sync and its workload settled. After ten minutes it says it is taking longer than
usual, and offers the button again. A row where the two disagree is marked. A layer with no Application, or one
Argo CD has not reconciled recently, reads **Unknown**, never "Not deployed".
On a site whose forge is built in, **Turn on** and **Turn off** open the Save panel
([changing a setting from the console](site-forge.md#changing-a-setting-from-the-console)).
Backups and restores and Network isolation read **Always on** instead of **Turn off**, with a
link to [how to do it in Git](capabilities.md#turn-off-backups-or-network-isolation). Metrics,
logs and alerts reads **Turn Hardware telemetry off first.** while Hardware telemetry is on.
Hardware telemetry reads **Turn Metrics, logs and alerts on first.** while metrics are off.
On your own Git server the page changes nothing: set `capabilities.<name>.enabled`
in your site values and commit it.

## Platform Management

An optional read-only page, `/platform`, that shows the platform's operations
roles, the scheduled work each one owns and the numbers each one watches. Off by
default; it adds one Kubernetes read when on. See
[Platform Management](platform-management.md).

## The watcher's report

With `modelLifecycle.watch.enabled`, the UI mounts the watcher's report volume
read-only and shows what is newer upstream. The watcher itself is a separate
CronJob with its own, narrower policy; [model lifecycle](model-lifecycle.md)
covers it.

## The mascot

Tockmox the gnome appears at a few moments, one at a time: beside Home's
sentence (thumbs-up when everything runs, puzzled when something does not), in
the header of Status and Platform Management when nothing there is wrong, on About, on the sign-in page and on a page that does not exist. Never in
the top bar, menus, tables, the rail, the drawer or a chart. The images are
decoration (`alt=""`), served from the UI's own origin, and do not move when
your system asks for reduced motion.

## What is not certified here

- **One lab, one node.** The chart, the image built from this directory and the
  network policy were run on a single-node k3s lab on 2026-10-07 (17 of 17
  checks, policy enforced). A multi-node cluster has not run it. The 2026-10-08
  rehearsal (greenfield and an upgrade from 0.7.2) found sign-in failing on the
  Tockmox CA, Prometheus and Alertmanager refused at the monitoring namespace,
  and the UI reaching the model gateway; the trust bundle, the monitoring allow
  and the isolated-pod exclusion above are the fixes, proven by render. Their
  lab re-proof is pending.
- **The report volume on more than one node.** The watcher writes the report
  volume and the UI mounts it read-only. With the default
  `modelLifecycle.watch.report.accessModes: [ReadWriteOnce]` the volume attaches
  to one node, so with both on the chart requires the watcher onto the UI pod's
  node and rolls the UI with `maxSurge: 0`, so the old pod releases the volume
  before the new one starts. Not `Recreate`: Kubernetes refuses that change on a
  running Deployment under server-side apply, and the AI layer stays OutOfSync
  (0.8.0 lab rehearsal). Derived from the chart; not yet run on
  a multi-node cluster. With `ReadWriteMany` neither is forced;
  `ReadWriteOncePod` is refused, because two pods use the volume.
- **An upgrade from one built image to the next** has not been run end to end;
  the table under [Upgrading](tockmox-ui.md#upgrading) is derived from the chart and the application's source, not
  measured.
- **The Python packages are pinned with hashes**, but the build applies the
  base image's pending Alpine fixes, so two builds of one tag can differ.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
