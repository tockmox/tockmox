---
okf_version: "0.2"
type: Reference
title: "Capabilities"
description: "The eight functional stories a Tockmox deployment can decline, what each one owns, and how the capability switch resolves against a component switch."
tags: [capabilities, values, profiles, layers, tri-state, networkpolicy]
status: stable
generated:
  by: hand
  at: 2026-09-01
tockmox:
  classification: public
  audience: [operator]
---

# Capabilities

A capability is one switch for a whole feature, such as backups or single sign-on.
Tockmox is a base platform plus **eight capabilities you can decline**.

## Before you turn one off

**Some things are deleted for good.** From 0.9.0 the volumes and databases stay. The console
says what stays and what is deleted before you save, but it cannot tell whether you have a
backup. The table is [what happens to your data](#what-happens-to-your-data). The four to
watch:

- **`dataProtection`** stops your backups, and deletes every `VolumeSnapshot` and backup
  `ObjectStore` in the cluster, yours too. Websites and programs that use the backup storage
  stop working, the documentation site too. The console has no switch for it.
- **`observability`** keeps your data, but no alert reaches you while it is off, and the
  platform and sign-in layers stop updating until you add
  `profiles/observability-off.yaml` to both. Turn `hardwareTelemetry` off first: with it on,
  its layer stops updating. The console refuses the other order.
- **`workflowAutomation`** keeps every workflow and template, but no job runs, on
  its schedule or by hand, while it is off.
- **`networkPolicy`** stores no data, but **every network policy Tockmox ships is removed**,
  also the ones that limit what Private AI can reach. The console has no switch for it.

**Copy anything you would miss to somewhere outside the cluster.** Turning a switch off and
on again has not been tested on a cluster.

## Turn one off or on in the console

This works on a site whose forge is built in. Otherwise, [edit the file](#turning-one-off).

1. In the Tockmox console, open **Platform > Settings**.
2. In the capability's row, select **Turn off** or **Turn on**.
3. Read the panel. Turning something off says what it removes, what happens to what you saved, and how to get it back. A marked box lists what is deleted or stops working. There is no box when nothing is. **Details** has the rest: what **Stays**, what is **Deleted**, what stops **While it is off**, and the exact edit.
4. If it asks, type the capability's name as the page shows it. A wrong name changes nothing.
5. Select **Turn off** or **Turn on**. **That is the approval.** If it asks, sign in again. You must be in the approvers team.

If the button reads **Propose**, another approver approves the change on **Platform > Changes**.
The console never turns off three of them. It offers **Turn on** for one that is off:

- **Backups and restores** and **Network isolation** read **Always on**. [Turn them off in Git](#turn-off-backups-or-network-isolation).
- **Single sign-on** has no button. **Do not turn it off by hand either:** [nobody could sign in to approve turning it back on](identity.md#break-glass-deliberately).

If **Metrics, logs and alerts** reads **Turn Hardware telemetry off first.**, do that, then come back.
**Hardware telemetry** waits the same way until metrics are on.

**In this release, some switches do nothing yet, or leave something running.** Argo CD refuses to empty a layer, so its programs keep running:

- **Single sign-on,** and **Private AI** when the Tockmox UI is off. Leave them on until the next release.
- **Metrics, logs and alerts,** and **Alerts that reach a person.** You can turn off either one. Turning off the second one as well does nothing.
- **Metrics, logs and alerts** also leaves one small program running, the blackbox exporter.

**Success condition:** the row shows the change applied, and **Set to** and **Deployed** agree.

| What you see | Why | What to do |
|---|---|---|
| A row is marked **Disagrees** | The switch and what runs do not match yet, or a component is pinned | Wait for Argo CD, then check [Overriding one component](#overriding-one-component) |
| **Unknown** | Argo CD has not reported recently | Check Argo CD |
| The render fails: a component is `true` but its capability is off | A component you pinned on belongs to a capability you declined | Remove the pin, or keep the capability |
| The render succeeds and nothing changes | The name is wrong, or a component is pinned to `true` | Check the spelling and your values |

## Find your way

| I want to | Go to |
|---|---|
| See what the eight are and what each owns | [What ships](#what-ships) |
| Turn one off in the file | [Turning one off](#turning-one-off) |
| Keep one component while declining its capability | [Overriding one component](#overriding-one-component) |
| Understand why an error refused my combination | [The combination that fails on purpose](#the-combination-that-fails-on-purpose) |
| Extend this, or add a component to a capability | [How it works](#how-it-works-for-people-extending-it) |
| Turn off a single component with no capability involved | [configuration § per-app toggles](configuration.md#per-app-toggles) |

## What a capability is

A **capability** is a functional story, not a piece of software. "Protect my
data" is a capability. Garage, the Barman Cloud plugin and the CSI snapshot
controller are three components that story happens to need, and choosing them
one at a time makes you answer the same question three times without ever naming
it.

So each capability is one switch, spanning whatever components it takes and
whichever layers they live in.

## Why you would turn one off

Three honest reasons, and they are the reason this exists:

- **You already have it.** You run Velero, or Datadog, or Okta, or your storage
  vendor's snapshot tooling. Tockmox shipping a second one is not a feature.
- **You prefer something else.** Nothing here is the only answer, and a platform
  that makes its own choices unremovable is not sovereign in any sense worth the
  word.
- **You do not want it.** A lab, an evaluation, a machine that holds nothing you
  would miss. Shipping less is a legitimate answer and the profiles exist for it.

## What ships

| Capability | What it means | Components | Default |
|---|---|---|---|
| `observability` | What is this platform doing right now: metrics, logs, and the rules that read them | kube-prometheus-stack, Loki, Alloy, the blackbox exporter, the Prometheus operator CRDs, and every ServiceMonitor / PodMonitor / PrometheusRule this repo writes | on |
| `notifications` | Alerts that reach a person, and proof the path still works when nothing is wrong | ntfy, Apprise, the alert bridge, the heartbeat CronJob, the notification rules | on |
| `identity` | One sign-in across the consoles wired to it | Authentik, the SSO env Secrets, the blueprints, the brand config | on |
| `aiPlane` | A private AI console and the model gateway in front of it | Open WebUI, LiteLLM, their ingresses and database | on |
| `dataProtection` | Backups that go somewhere, and the plumbing underneath them | Garage, the Barman Cloud plugin, the CSI snapshot controller, and the docs site Garage serves (`apps.docs`, [serving static sites](serving-static-sites.md)) | on |
| `hardwareTelemetry` | Telemetry from physical hardware | the SMART exporter, the SNMP exporter | **off** |
| `workflowAutomation` | Jobs on a schedule or an event, with a console to watch them | Argo Workflows, its ingress and SSO RBAC | on |
| `networkPolicy` | Default-deny **ingress** between namespaces, plus egress containment for the chat console and, after 0.6.2, the AI namespace | every NetworkPolicy this repo ships | on |

`hardwareTelemetry` is the one that ships off, because the reference deployment
is a virtual machine: there is no physical disk to ask and no switch to poll,
and an exporter that scrapes nothing still alerts on its own absence.

The SNMP and smartctl exporters are therefore a **Capability**, not an Add-on.
They ship in this repository as part of the `tockmox-exporters` layer, and
`hardwareTelemetry` is the one switch for both. An add-on is different: a
separate chart under `addons/` that you install on its own, as with the
[posture probe](posture-probe.md). Turning `hardwareTelemetry` on adds the
exporters to the layer you already run; there is nothing else to install.

## Turning one off

**Required:** the capability name, spelled exactly as the table above spells it.
The block is closed, so a typo is refused rather than ignored ... see
[the capabilities block is closed](#the-capabilities-block-is-closed).

Set it in your site values, in the file every layer reads. On a site whose
forge is built in, **Platform › Settings** in the console opens this change
for you (**Turn off** or **Turn on**). It never turns off single sign-on, backups
or network isolation.

The confirm panel first says what stays and what is deleted. If the capability holds
anything you saved, it asks you to type the capability's name. It cannot tell
whether you have a backup, so check that yourself.

**Save** is the approval. The confirm panel shows the exact edit; Save opens the
change as the change bot, approves it as you (signed in to the site forge as
yourself) and merges it, so the merge commit carries an `Approved-by` line naming
you and an `Approved-via: console save` line, and the row shows it applied once
Argo CD has synced. Save needs a sign-in from the last five minutes; if yours is
older, the console asks for it again. The console holds no forge admin token, so
you must be in the approvers team. An agent or a service token has no forge
sign-in of its own and can only propose a change, never approve one. If the merge
is refused, the change Save opened is closed rather than left waiting. On a site
with `tockmoxUi.actions.changes.selfApproval: never`, the button reads
**Propose** instead: the change opens and waits on Platform › Changes for
another approver. See
[Changing a setting from the console](site-forge.md#changing-a-setting-from-the-console).
By hand:

```yaml
# site/values/global.yaml
capabilities:
  dataProtection:
    enabled: false
```

That removes every component it owns, across every layer.

**If your own values turn one of its parts on, remove that line first.** For example, with
`apps.litellm.enabled: true` in `site/values/ai.yaml`, the AI layer refuses to sync while
`aiPlane` is off ([why](#the-combination-that-fails-on-purpose)).

**Success condition:** render the affected layers and confirm the object count
drops. Reading the table below is not the check; running this is.

**YOU SUPPLY:** `SITE_REPO`, the path to your site repository clone, exported
once. It is the clone **on this machine**, not the repository URL. `SITE` is
then derived from it. A layer will not render from bare defaults ... the
platform layer needs `addressPool.range`, the policy layer needs
`global.lanCIDR`, and so on. Use the file your deployment actually uses.

```bash
export SITE_REPO=YOUR_SITE_REPO_PATH
test -f "$SITE_REPO/bootstrap/root.yaml" && echo "SITE_REPO: $SITE_REPO"
```

```bash
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
SITE="$SITE_REPO/site/values/global.yaml"

helm template t charts/tockmox-platform -f "$SITE" | grep -c '^kind:'
helm template t charts/tockmox-platform -f "$SITE" \
  --set capabilities.dataProtection.enabled=false | grep -c '^kind:'
```

The second number is lower. Measured 2026-09-01 against the 0.6.0 tree using
`ci/values.yaml` in place of a site file, the platform layer goes from 218
objects to 178.

**If the two numbers are equal, the switch did nothing**, which is the failure
this whole design exists to make visible: check your spelling, and check that no
component under that capability is pinned to an explicit `true` in your own
values. If instead the second command **errors**, read the error ... it is
probably the coherence guard telling you a component you pinned on belongs to
the capability you just declined.

### Turn off backups or network isolation

Losing either one is easy to miss until you need it, so the console has no switch for it.
You turn it off in the site repository.

1. Read [what happens to your data](#what-happens-to-your-data), and copy what you would miss out of the cluster.
2. In `site/values/global.yaml`, set `capabilities.dataProtection.enabled` or `capabilities.networkPolicy.enabled` to `false`. If `global.resilience.profile` is `resilient`, change that before you turn backups off, or the sign-in and AI layers refuse to render.
3. Open a pull request. On a site whose forge is built in, it waits on **Platform › Changes**. The page says what the change turns off. So does the next one, after you select **Approve and apply**.
4. Approve it.

**The console does not block this, because someone chose it in Git.** The same holds for **Revert** on the change that turned one on: it opens the opposite change, says what that turns off, and the opposite change waits for an approval.

**Success condition:** the row reads **Off** under both **Set to** and **Deployed**. To undo it, select **Turn on** in that row.

### What happens to your data

Turning a capability off removes its programs. From 0.9.0 the volumes and
databases below stay, and turning it on again finds them as they were.

| Turned off | Stays | Deleted |
|---|---|---|
| `aiPlane` | Chats, accounts and uploaded files; the model gateway's database with its keys and budgets | Nothing you saved |
| `observability` | Grafana's dashboards and users, also when they are in PostgreSQL; stored metrics and logs; your own `ServiceMonitor`, `PodMonitor`, `Probe` and `PrometheusRule` objects, with nothing reading them | Tockmox's own monitors and rules, which come back. Every `PodLogs` object, yours too; Tockmox uses none |
| `notifications` | ntfy's stored messages | Nothing you saved |
| `identity` | Authentik's database: users, groups, passwords | Nothing you saved |
| `dataProtection` | The volumes of the backup store | Every `VolumeSnapshot` and backup `ObjectStore` in the cluster, yours too. Backups stop |
| `workflowAutomation` | Every `Workflow`, `CronWorkflow` and workflow template, with nothing running them | Nothing you saved |

`hardwareTelemetry` and `networkPolicy` store nothing.

**Take a backup first if you would miss it.** This is read from the charts and
from Argo CD's own source, and checked on the render. Private AI and Workflow
automation were also turned off and on again on a test cluster on 2026-12-24, and
kept their data. The others are not yet tested on a cluster.

**It protects you from the first sync of 0.9.0 on.** On an older release, or if you
turn a capability off in the same change as the upgrade, Argo CD deletes the
volumes and databases as well. `aiPlane` and `workflowAutomation` are safer: from 0.9.0
their layer stops before it deletes anything unprotected, and
[says how to keep it](../deployment/upgrade.md#a-layer-stopped-on-a-keep-data-job-090).
It does not check volumes and databases that you added yourself through a chart's
`extraResources`, or by turning on Ollama or Pipelines.

**What stays keeps using room.** A database that stays also keeps running. To
delete it for good, turn the capability off and then delete what is left. This
cannot be undone:

- Private AI: `kubectl -n tockmox-ai delete pvc tockmox-ai-open-webui`, then
  `kubectl -n tockmox-ai delete clusters.postgresql.cnpg.io tockmox-litellm-db`
- Grafana: `kubectl -n tockmox-monitoring delete pvc tockmox-observability-grafana`
- ntfy: `kubectl -n tockmox-monitoring delete pvc tockmox-ntfy`

If you delete a database and later want a new one of the same name, set its
`backup.serverName` to a new name. The old backups are still under the old one, and
the database refuses to write its archive there.

### What a decline costs, measured

One capability at a time, on the reference profile:

| Declined | Objects removed | Layers affected |
|---|---|---|
| `observability` | 167 | crds, platform, identity, observability, exporters, selfcheck |
| `dataProtection` | 42 | platform, identity |
| `workflowAutomation` | 31 | devops |
| `networkPolicy` | 33 | policy |
| `identity` | 29 | identity |
| `aiPlane` | 16 | ai |
| `notifications` | 15 | observability, selfcheck |
| `hardwareTelemetry` (turned **on**) | 10 | exporters |

**Re-derived 2026-09-15 for the 0.6.0 release, by running
`tools/check-capabilities.sh` against this tree with Helm v3.16.3,
`ci/values.yaml` standing in for a site.** Six of the eight reproduced the
2026-09-07 figures exactly. Two moved, both because this release changed what
renders:

- **`workflowAutomation`, 33 to 31.** Argo Workflows now runs with
  `singleNamespace: true`, so four of its cluster-scoped RBAC objects became
  namespaced ones: ClusterRole 8 to 4 and ClusterRoleBinding 5 to 3, against
  Role 3 to 5 and RoleBinding 3 to 5. Measured by rendering the layer both ways
  rather than inferred from the change. The capability still removes the whole
  devops layer; the layer is two objects smaller.
- **`observability`, 165 to 167.** The observability layer itself gained two
  objects this release ... the same re-derivation the release notes record as
  156 to 158 ... and both sit inside the capability. That the total moved by
  exactly two is measured; that these are the same two is inference, not a
  decomposition.

**Re-derived 2026-10-08** against the 0.8.0 tree with Helm v4.3.0, after
the change: `aiPlane` reads 28 (24 on the same tree the day before; the
console-key Job and its ServiceAccount, Role and RoleBinding are the four new
objects under it),
`networkPolicy` 42 (the Job's API egress rule), `observability` 194,
`dataProtection` 55, `workflowAutomation` 35, `identity` 32, `notifications`
19. The 0.6.0 figures stay in the table as the last per-release derivation;
the table is refreshed on the release, per the paragraph below.

**Re-derived 2026-09-07** against the 0.6.0 tree with Helm v3.16.1: seven of the
eight figures reproduced the 2026-09-01 measurement exactly, and `networkPolicy`
moved from 32 to 33 because `ci/values.yaml` now pairs `apps.ai_cnpg_netpol`
with `apps.litellm` (the rule that lets the CNPG operator reach the model
gateway's database), so one more policy renders under that capability. The 32
was correct for the values it was measured against; this is the table doing what
the paragraph below says it does.

**What CI asserts, and what it does not.** `tools/check-capabilities.sh` proves
each switch removes a non-zero number of objects, because a capability whose
switch removes nothing is decoration: the render succeeds, this page still
promises you can decline it, and nothing changes. That check has no opinion
about the specific numbers above, so **the table is re-derived per release
rather than enforced per commit**. Read it as a measurement with a date and a
version on it, not as a contract.

## The block is identical in all nine layers

The values namespace is shared across layers, so one profile file sets a
capability once and every layer that owns part of it reads the same answer. That
only works if the nine copies agree, so CI compares them byte for byte. Confirmed
passing on 2026-09-01 against the 0.6.0 tree.

## Overriding one component

**Optional, and it is the reason the tri-state exists.** Each component still
has its own switch, and the three states are distinct:

```yaml
apps:
  garage: {}                # unset: follow the capability
  snapshotController:
    enabled: false          # off, even though dataProtection is on
  barmanPlugin:
    enabled: true           # on, even if dataProtection is off
```

**Unset is not the same as false.** A component you never mention follows the
capability; a component you name means what you said. That is why the shipped
values leave these keys as `{}` rather than setting them to `null`: a null
condition path makes Helm warn on every render, and the schemas require an
object there.

**YOU SUPPLY:** the component key, read out of that layer's `values.yaml`. The
`apps` block accepts only component names that some layer declares, so a
misspelt name fails the render ([values contract](values-contract.md)). What it
still accepts is a real component name on the wrong layer, which renders clean
and does nothing. See
[configuration § per-app toggles](configuration.md#per-app-toggles) for the
render check that catches it.

### The case this design exists for: you already run Prometheus

You want Tockmox's ServiceMonitors, PodMonitors and PrometheusRules rendered for
**your** operator to collect, and no second Prometheus beside the one you
already run. Without a component override this would have been a fork.

**Decline the component, not the capability.** Leave `observability` on and turn
off the piece you are replacing:

```yaml
# site/values/observability.yaml
apps:
  kubePrometheusStack:
    enabled: false
  # leave serviceMonitors unset: it follows the capability, which is on
```

**Success condition:** the render still contains monitors and no longer contains
a Prometheus.

```bash
: "${SITE_REPO:?export SITE_REPO first, see Before you begin}"
SITE="$SITE_REPO/site/values/observability.yaml"

helm template t charts/tockmox-observability -f "$SITE" \
  --set apps.kubePrometheusStack.enabled=false \
  | grep -E '^kind: (ServiceMonitor|PrometheusRule|Prometheus|Alertmanager)$' \
  | sort | uniq -c
```

`ServiceMonitor` and `PrometheusRule` appear; `Prometheus` and `Alertmanager` do
not. Measured 2026-09-01 against the 0.6.0 tree with `ci/values.yaml` standing in
for a site file: 45 objects, of which 2 ServiceMonitors and 1 PrometheusRule,
and no Prometheus or Alertmanager.

**Or decline the capability and keep the monitors.** If the cluster already has
a Prometheus operator and you want Tockmox's monitors and rules rendered for it,
decline the capability and pin the component:

```yaml
capabilities:
  observability:
    enabled: false
apps:
  serviceMonitors:
    enabled: true
```

That renders in every layer; the coherence guard below does not apply to
`serviceMonitors`, because the component is the point and the capability is what
you declined. It was refused until 2026-10-03, which contradicted the capability
text in every layer's values. You bring the operator and its CRDs:
`tockmox-crds` still renders nothing with the capability off, and leaves in place
any CRDs it installed before. The monitors
vendored subcharts write (cert-manager, MetalLB, Traefik, Longhorn, CNPG, kured,
the snapshot controller, authentik) stay on, which is what you want here.
`tools/check-capability-monitors.sh` asserts the route renders in all nine layers.

**Declining the capability and wanting no monitors at all** is a different
answer, and it needs `profiles/observability-off.yaml`. The capability stops the
monitors Tockmox's own templates write; a vendored subchart's values cannot read
the capability, so its monitor has to be switched off in the subchart's own key.
The platform and identity layers therefore refuse to render with the capability
off and a subchart monitor switch still on, naming each switch and this profile.
See [profiles](../deployment/profiles.md).

### The combination that fails on purpose

Switching a component **on** while its capability is **off** fails the render:

```
apps.garage.enabled is true but the dataProtection capability is off. That
leaves a component running with nothing around it to make it useful...
```

An object store nothing backs up to, or a snapshot controller nothing schedules
against, is worse than either choice made cleanly. The alternative would be to
quietly switch the capability back on, which would mean a thing you declined
returning because of one key.

CI observes this guard failing for **each owned component except one**,
individually, rather than testing one and assuming the rest. The exception is
`serviceMonitors`, the bring-your-own-operator route above, which CI observes
*rendering* instead.

### The opposite mistake, which also fails

A capability that is on with nothing underneath it:

```
capabilities.hardwareTelemetry is on, but nothing is set up to collect from the
exporters it deploys, so they would run and be scraped by no one.
```

`hardwareTelemetry` is satisfied by `observability` **or** by
`apps.serviceMonitors.enabled: true`, because the second one means something does
collect from them. Requiring the capability outright would have rejected a
configuration that works.

The second half of that "or" is reachable across a whole deployment: with
`observability` off and `apps.serviceMonitors.enabled: true`, no layer refuses
(the observability layer used to, and no longer does).

## How it works, for people extending it

Two mechanisms, one rule, and they agree because they were checked against each
other rather than assumed to match.

**Chart dependencies** use Helm's condition fallback list:

```yaml
condition: apps.snapshotController.enabled,capabilities.dataProtection.enabled
```

That comma is a fallback, not an `and`: Helm uses the first path that resolves to
a boolean. An absent component key therefore falls through to the capability.

**Tockmox-authored templates** call a helper, because a template cannot use a
chart condition:

```
{{- if include "tockmox.appEnabled" (dict "ctx" $ "app" "garage") }}
```

`tockmox.appEnabled` looks the component up in `tockmox.capabilityOwners`, which
is the single ownership map, and resolves the tri-state through it. Components
absent from that map are core and resolve to their own key.

**Nothing reads `.Values.apps.<x>.enabled` directly for an owned component.**
That rule is not stylistic. Making the defaults absent so capabilities could own
them turned twenty-one such reads into `nil`, which is falsy, and every ingress,
SSO Secret and blueprint belonging to an owned component stopped rendering. The
charts linted, templated and installed. Nothing said less.

Both mechanisms produce the same four outcomes:

| `apps.<x>.enabled` | capability | result |
|---|---|---|
| unset | on | on |
| unset | off | off |
| `true` | off | on, and the coherence guard fails the render |
| `false` | on | off |

An `and` between the two flags would not do this. It makes declining a capability
override a deliberate opt-in, which is backwards.

**Adding a component?** It must be owned by a capability or declared core, in
the ownership manifest, or `tools/check-capabilities.sh` fails until someone
makes that decision. On 2026-09-01 that manifest covered 42 components, 29 of
them owned, and the manifest and the chart's ownership map were identical.

## Capabilities are not layers

Worth stating because the two are easy to conflate.

| | What it is | How many | Set where |
|---|---|---|---|
| **Layer** | Install order and blast radius. Each is a Helm release, synced in waves | nine | Not a value. It is the chart you are configuring |
| **Capability** | What the deployment does. One can span several layers | eight | `capabilities.<name>.enabled`, a top-level key every layer reads |
| **Profile** | A named bundle of decisions for a whole deployment shape | see [profiles](../deployment/profiles.md) | A values file, for example `profiles/minimal.yaml` |

A capability spanning several layers is precisely why its switch cannot live
inside any single chart's `apps` block. A capability is a decision; a profile is
a bundle of decisions.

## The `capabilities` block is closed

Unlike `global`, which stays open because vendored charts read keys we do not
control, `capabilities` enumerates its eight names and rejects anything else:

```console
$ helm template . --set capabilities.observabilty.enabled=false
Error: capabilities: Additional property observabilty is not allowed
```

Nothing upstream reads this block, so an unrecognised name here is always a
typo. An ignored typo means a capability you believed you had declined is still
running, which is the failure this closes. **Verified 2026-09-01:** all nine
schemas set `additionalProperties: false` on `capabilities` and enumerate the
same eight names.

## What is not certified here

Every measurement on this page was produced on 2026-09-01 by rendering the 0.6.0
tree with Helm v3.16.3, via `tools/check-capabilities.sh`. **A render is not a
deployment.** These numbers say what Helm produces, not what a cluster does with
it: that a capability removes 42 objects from the render is not a claim that
declining it leaves a healthy cluster.

Which capability combinations are exercised by a real deploy is in the
[testing standard](../testing-standard.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
