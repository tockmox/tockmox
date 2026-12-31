---
okf_version: "0.2"
type: Reference
title: "What you get"
description: "An honest inventory of what a Tockmox install actually deploys, and what is named but not built yet."
tags: [inventory, layers, scope, network-containment, diagnostic-identity]
status: stable
generated:
  by: hand
  at: 2026-10-27
tockmox:
  classification: public
  audience: [operator]
---

# What you get

With Tockmox you can:

- chat with the AI models you choose, on your own hardware or hosted;
- give each person one account for the chat and the other consoles;
- see how your machines and models are doing, and get an alert when something breaks;
- run jobs on a schedule, and keep a history of every change.

This page shows where to open each part, what is installed, and what is not built yet. For privacy, read [what leaves my network?](what-leaves-my-network.md)

## Open it

Replace `<internalDomain>` with your own domain.

| To | Open | Sign in as |
|---|---|---|
| See what is running and what needs a look | `tockmox.<internalDomain>`, the Tockmox console | A member of `tockmox-admins` for the admin pages |
| Chat with a model | `chat.<internalDomain>`, Open WebUI | A member of `tockmox-admins` or `tockmox-users` |
| Read metrics and logs | `grafana.<internalDomain>` | The same two groups |
| Manage users | `auth.<internalDomain>`, Authentik | An administrator |
| Run scheduled jobs | `workflows.<internalDomain>`, Argo Workflows | The same two groups |

**A new installation has no model in chat.** Add one first: see [the one decision](#the-one-decision-a-default-install-leaves-you).

A console is missing if you declined its [capability](../administration/capabilities.md).

**Next:** [the Tockmox console](../administration/tockmox-ui.md).

## Two things to know first

<a id="the-one-decision-a-default-install-leaves-you"></a>

**The one decision a default install leaves you:** the AI plane ships with no
model. Since 0.8.0 the model gateway is on and Open WebUI goes through it on a
key the chart mints, but the gateway's model list ships empty, so a
first install reaches `chat.<internalDomain>`, signs you in, and shows an
empty model list. That is deliberate rather than an oversight: a model
endpoint is an address on your network, and there is no honest default for
one. Name a model host in the gateway's `litellm.proxy_config.model_list`, one
value, in [the AI plane](ai-plane.md). Through 0.7.x the gateway itself shipped
off and pointing the console at it was a documented extra step; that is gone.

**One identity for the consoles wired to it:** the identity layer wires
Grafana, Open WebUI, Argo Workflows and the Tockmox console into Authentik via shipped blueprints, and the
built-in forge too if you use it ... two groups (`tockmox-admins`,
`tockmox-users`) decide who may reach each app and which role they land in, a
user in neither group is refused before any console sees the login, and local
logins remain as break-glass. See [identity](../administration/identity.md).

<a id="today--nine-layers-642-rendered-resources"></a>

## What is installed ... nine layers, 657 rendered resources

Counts are from `helm template` with the CI values, and are re-checked whenever this page changes.
They describe the revision you are reading, not the last tag. The release
this page ships with is stamped in the footer.

| Layer | Resources | The headline |
|---|---|---|
| crds | 10 | Cross-layer CRDs (prometheus-operator), wave 0 so nothing races its definitions |
| policy | 82 | Namespaces, 48 NetworkPolicies (default-deny in every namespace this layer creates), RBAC admission guardrails, PriorityClasses, the diagnostic identity |
| platform | 234 | Traefik, MetalLB, cert-manager, Longhorn, CloudNativePG, kured, snapshot-controller |
| observability | 175 | kube-prometheus-stack, Loki, Alloy ... persisted, bounded retention, resource requests |
| exporters | 7 | blackbox / SNMP / smartctl, separate so wrong-for-your-hardware is one flag |
| identity | 47 | Authentik. Its credentials come from operator-created Secrets, so the pods wait with a config error until you supply them |
| devops | 36 | Argo Workflows (client auth, not authenticate-nobody). No registry: see [registry](../deployment/registry.md) |
| ai | 61 | Open WebUI with **no cloud backend**, enforced by a CI check, routed through the LiteLLM model gateway on a key the chart mints and a CronJob checks (since 0.8.0). The gateway's model list ships empty: see "the one decision" below |
| selfcheck | 5 | Alert rules for silent failures, plus a heartbeat that proves alerting works |

Deployed end to end on a wiped single-node k3s cluster. The nine layers above
are nine ArgoCD Applications; `kubectl -n argocd get applications` shows
**twelve**, because the root Application that creates them, your own
`site-apps`, and `site-secrets` (which applies the SealedSecrets in your site
repository) are Applications too. Pod count, measured 2026-08-18: 47 healthy.
That figure is a live-cluster measurement rather than a render, so it carries
its date. The resource counts above are a render, and they are checked rather
than re-typed: CI writes every layer's count to `build/render-counts.tsv` and
`tools/doc-claims.txt` fails the build when a row here disagrees.

**The way in:** Grafana at `grafana.<internalDomain>`, Open WebUI at
`chat.<internalDomain>`, Authentik at `auth.<internalDomain>`, Argo Workflows
at `workflows.<internalDomain>`. TLS when `global.certIssuer` is set. Full
table in [configuration](../administration/configuration.md).

## Not yet built

A retrieval index for the AI plane that your own applications can query.
[Knowledge mode](../administration/knowledge-mode.md) is the console's own
document Q&A, off by default and experimental; it is not that service. It is also not
a confidentiality boundary: keep confidential documents out of it on a console that
other people use.

**The built-in forge has shipped and is not on this list.** `site.forge:
built-in`, the installer's default, has it run a forge beside ArgoCD that holds
your site repository, with sign-in through the identity layer, an off-site copy
and a rebuild path: [the built-in site forge](../administration/site-forge.md).
[Install with no internet access](../deployment/airgap.md) says what it adds to
a disconnected install.

**Eleven Tockmox-authored boards** ship: the Overview (health, capacity,
AI spend and local share on one page), Status (the Tockmox UI's trends), Traefik, cert-manager, MetalLB,
Authentik and Admission & Policy, plus Drill Register, Storage Contract, Alert
Delivery and Argo Workflows ... alongside upstream's kubernetes-mixin set, each
set in its own Grafana folder. See [monitoring](../operations/monitoring.md).
A twelfth, ArgoCD's, ships with
`apps.argocdMonitoring` (on with observability), and reads "No data" on an ArgoCD
installed without metrics.

**Also shipped, so not missing:** **scheduled restore
drills** (weekly, PASS/FAIL register, freshness-alerted, on by default with
backups ... [backup-restore](../operations/backup-restore.md)) and **CSI
volume snapshots** (the control plane arrives with `dataProtection` and the
platform ships the `longhorn-snapshot` class).

Air-gapped install **has** now been exercised end to end. On 2026-08-25 a
teardown, a route-level uplink cut for both IPv4 and IPv6, and a greenfield
install from a freshly generated site repository brought all nine layers Synced
and Healthy with zero image pull failures. What that exercise cost, and the
five dependencies `airgap.md` had to grow to cover, is in
[airgap](../deployment/airgap.md). One live caveat: litellm's `helm test` hook
names a bare `busybox`, so `helm test` will not pass disconnected even though
the install does.

The policy layer carries NetworkPolicy bundles for three of those absent
workloads ... Forgejo, a Tailscale subnet router, and a syslog receiver ... plus
one for a standalone Harbor, which is now the only kind. All four are off by default, because a policy whose
`podSelector` matches nothing is scaffolding rather than security. Turn one on
when you install the workload yourself; see
[external integrations](../administration/external-integrations.md#policy-bundles-for-workloads-tockmox-does-not-ship).

**The default-deny rollout is complete.** Earlier, unpublished versions of this
page named the platform and selfcheck namespaces as honest gaps carrying no
NetworkPolicies at all. Both
now have bundles: every one of the eight namespaces the policy layer creates
carries a default-deny policy, and 35 more open the paths that have to be open,
plus the AI namespace's egress default-deny ... 48 NetworkPolicies in total. Seven of the eight deny ingress; the one in
`tockmox-diagnostic` denies egress as well, because a read-only identity has
nothing it needs to call out to.

If you run a registry, it lands in a namespace of your choosing and is yours to
guard ... the policy layer ships an `apps.harbor_netpol` bundle, off by default,
for exactly that. See [registry](../deployment/registry.md).

### Network containment

Say the whole shape of it, because "default-deny networking" is two claims and
only one of them is finished.

![Network containment. All eight namespaces the policy layer creates deny ingress by default. Egress is denied by default in two of them: tockmox-ai, where the model gateway may reach DNS, its namespace, its database and TCP 443 outside the cluster and LAN, and a LAN model host only once listed; and tockmox-diagnostic, where the read-only identity may reach DNS, the API server and local telemetry. Egress is open in tockmox-platform, tockmox-monitoring, tockmox-node-agents, tockmox-authentik, tockmox-devops and tockmox-selfcheck. Namespaces you create get no policy from Tockmox, and the hostNetwork workloads are outside NetworkPolicy entirely.](../diagrams/rendered/network-containment.svg)

**Text equivalent.** The diagram restates the two paragraphs and the list below:
ingress denied in all eight namespaces the policy layer creates, egress denied
in the AI and diagnostic namespaces only, nothing applied to namespaces you
create, and the three `hostNetwork` workloads outside NetworkPolicy.

**Ingress: default-deny, complete.** All eight namespaces the policy layer
creates carry a `default-deny-ingress` policy. Nothing reaches a pod here
unless a rule opens the path.

**Egress: contained for the chat console and the AI namespace, open elsewhere.**
Two things carry `policyTypes: Egress` over workloads. The Open WebUI bundle is
deliberately narrower than its namespace, for the reason
[the AI plane](ai-plane.md) gives: Open WebUI is the pod that holds private
data, renders untrusted model output, and can make outbound requests, which is
ADR-0007's trifecta in one place. Since 0.7.0 the
rest of the AI namespace is default-deny for egress too, so the model gateway,
which holds provider keys, can reach DNS, its own namespace and its database,
its provider on TCP 443 (never the cluster, the LAN or link-local ranges), and
nothing else; its database's pods reach the Kubernetes API and the object
store's S3 port. Authentik, Prometheus, Loki, the platform controllers and the
devops workloads still have unrestricted egress. **Measured on one
single-node lab cluster (kube-router, 2026-09-30):**
`tests/executed-docs/netpol-adversary.sh` with `TOCKMOX_EXPECT_AI_EGRESS_DENY=1`
ran 15 assertions, 14 passed and 0 failed, including egress denial from the AI
namespace; the one expected failure is the monitoring namespace reaching the
internet, which is open by design. On the same cluster, with the model host on
the LAN listed in `aiEgress.litellm.extraEgress`, the rendered rule was exactly
that host's address on the listed ports and a completion through the gateway
returned 200. **Not measured:** a model host in another namespace, a multi-node
cluster, or another CNI.

**Consequences worth knowing before you rely on this:**

- A compromised pod in a guarded namespace outside the AI namespace can reach
  the network. Containment here is a smaller claim than isolation.
- `allow-from-node-network` in the platform namespace admits the whole
  `lanCIDR` to every platform pod on every port, and until 0.8.0 it also
  admitted, **by default, the whole `clusterCIDR`**. It has to reach node addresses ... the kube-apiserver's
  webhook calls arrive from a node address that no selector can match, and
  MetalLB SNATs clients to a node IP ... but `clusterCIDR` is also the range
  every pod's own address comes from. On k3s's embedded policy controller an
  ordinary pod in namespace `default` was measured reaching the object store's
  admin port (HTTP 200) and S3 port (403) through this rule, which opened the
  platform namespace to every pod in the cluster. Since 0.8.0
  `platformNetpol.nodeOriginSources` (a /31 per node, printed by
  `install/tockmox-install.sh --print-netpol-node-sources`) is required and the
  `clusterCIDR` block is never rendered; Prometheus scraping and database
  backups have their own rules, scoped to metrics ports and to the S3 port. A
  node you add later must be added to the list. See
  [the platform namespace's node-network rule](../administration/external-integrations.md#narrowing-the-default-network-rules).
- The diagnostic identity's "API server" rule is, by default, the whole
  `serviceCIDR` and `lanCIDR` on 443 and 6443, so "no path to the internet" is
  true for direct egress and false through an HTTPS forwarder on the LAN. Set
  `diagnosticIdentity.apiServerCIDRs` and it is exactly the API endpoint.
- **A new pod is unpoliced for about its first second.** On k3s's embedded
  policy controller (kube-router), measured on one single-node lab on
  2026-10-08: three of three fresh pods in an egress-denied namespace reached
  `https://1.1.1.1` at once (`t+0` HTTP 301), and were refused from about one
  second on (`t+1` through `t+20`: no connection). Allow rules naming a new pod
  lag the same way, which is why some install steps sleep before their first
  request. So egress default-deny bounds a workload from about its first
  second, not its first packet: code that runs at container start can send a
  little before the rules hold. Not measured on another CNI or a multi-node
  cluster.
- Three workloads run on `hostNetwork` (MetalLB speaker, kured, node-exporter)
  and NetworkPolicy does not apply to them at all. That is the API's behaviour,
  not an oversight, and it is stated here rather than left in a template
  comment.

Not done: a baseline policy for namespaces you create yourself
(`adding-an-application.md` gives the recipe and nothing applies it), egress
control for the other five guarded namespaces, and a live run of the
adversarial harness against these changes.

## The diagnostic identity, since it is the interesting one

An identity an automated agent can run as, which is read-only **by
construction** rather than by policy:

- ClusterRole grants `get`, `list`, `watch`. Nothing else. A write attempt
  fails at admission, not at the caller's discretion.
- Cannot read Secret contents. Read-only still should not mean read-everything.
- NetworkPolicies allow egress to DNS, the API server, and local telemetry.
  **No path to the internet** for direct egress; with
  `diagnosticIdentity.apiServerCIDRs` unset the "API server" rule is the whole
  service and LAN ranges on 443/6443, which an HTTPS forwarder on the LAN can
  answer. Set the key to close that.
- Not human-wearable: the identity is set by the execution path, not assumable.

The interesting part is what it enables. Tockmox ships the **cage**, not the
occupant. Point your own agent at it and it inherits a containment envelope
that is public, auditable, and testable.

## What Tockmox will not do

- **Phone home.** No telemetry, no analytics, no licence check. The ingress controller's
  version check and usage beacon are both off by default (`traefik.global.checkNewVersion`
  and `traefik.global.sendAnonymousUsage`); a site can set either back to `true`.
  The same goes for Grafana's update check, usage reporting and news feed, Loki's and
  Alloy's usage reporting, Longhorn's upgrade checker, and authentik's update check and
  startup analytics. Grafana, Authentik and the built-in forge do not ask Gravatar for profile pictures; `tools/check-cloud-egress.sh` asserts each is off in the render.
- **Require an account.** Nothing to sign up for.
- **Hold your secrets.** Sealed to your cluster's key.
- **Stop working offline.** Degrades capability, not availability.

## History and corrections

What this page used to say. Nothing here is needed to follow the page.

- Until 0.8.0 the layer table's note said the counts were "re-derived every release", while every row had drifted and the total read 528 against a render of 578.
- Corrected 2026-09-03: "Not yet built" still listed three Grafana boards (the drill register, the storage contract, the alert-delivery path). All three shipped on 2026-08-19.
- Scheduled restore drills and CSI volume snapshots were also on that list. Both shipped on 2026-08-19.
- Earlier, unpublished versions named the platform and selfcheck namespaces as gaps with no NetworkPolicies. Both now have them. A gap this page confessed and then closed is worth saying out loud rather than quietly deleting.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
