<div align="center">

<img src="docs/assets/tockmox-mascot-full.png" alt="Tockmox, a grey-bearded gnome engineer in brass goggles, holding a gear wrench in one hand and a green flame in the other" width="220">

# Tockmox

[Get started](#get-started) ·
[Documentation](docs/) ·
[Why Tockmox?](docs/why-tockmox.md) ·
[Architecture](docs/architecture.md) ·
[Project status](docs/project-status.md)

[![CI](https://github.com/tockmox/tockmox/actions/workflows/ci.yaml/badge.svg)](https://github.com/tockmox/tockmox/actions/workflows/ci.yaml)
[![Executed docs](https://github.com/tockmox/tockmox/actions/workflows/executed-docs.yaml/badge.svg?branch=main&event=schedule)](https://github.com/tockmox/tockmox/actions/workflows/executed-docs.yaml)
[![License: Apache-2.0 code, CC BY 4.0 docs](https://img.shields.io/badge/license-Apache--2.0%20%2F%20CC%20BY%204.0-blue.svg)](#license)

[![Release](https://img.shields.io/github/v/release/tockmox/tockmox?include_prereleases&sort=semver)](https://github.com/tockmox/tockmox/releases)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/tockmox/tockmox/badge)](https://scorecard.dev/viewer/?uri=github.com/tockmox/tockmox)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/16152/badge)](https://www.bestpractices.dev/projects/16152)

</div>

**Your own AI platform, on hardware you control.**

Tockmox gives you private chat and model routing. Run local models, hosted models, or both. Requests go to hosted models only when you choose, never by default. Tockmox includes single sign-on, storage, certificates, monitoring and alerts, backup and restore, and network policy. Git records every change.

Tockmox 0.9.0 takes less work to run. The installer asks less of you and sets up your site's repository for you. The Tockmox UI answers everyday questions in one place so you can focus on your AI work. You can still open any underlying console when you need it.

**Who it is for:** People and small teams who want to keep their AI and what they tell it under their own roof. Tockmox is for those who'd rather start with an integrated platform than put together identity, monitoring, storage, policy and recovery themselves. It runs on Kubernetes, so you'll need a small cluster or the willingness to set one up. It's not a one-click desktop app.

Tockmox is pre-1.0, with one maintainer and limited [support](SUPPORT.md). See [project status](docs/project-status.md).

## See it

The Tockmox web console is on by default in 0.9.0. It brings everyday questions about your AI and the platform into one place. These views use demo data.

<!-- SCREENSHOT: Home, show the full console page with platform health and what needs attention. -->
Home tells you how the platform is doing.

<!-- SCREENSHOT: Models inbox, show the full page with demo data. -->
Models inbox

<!-- SCREENSHOT: Budget, show the full page with demo data. -->
Budget

<!-- SCREENSHOT: AI nodes, show the full page with demo data. -->
AI nodes

<!-- SCREENSHOT: Platform, show the capabilities overview and its release markers. -->
The Platform page shows which capabilities are available and their release status.

<!-- SCREENSHOT: Service Desk, show the full page with demo data. -->
Service Desk

### The applications

[![Open WebUI signed in through Tockmox SSO](docs/assets/getting-started/chat-home.jpg)](docs/assets/getting-started/chat-home.jpg)
<!-- SCREENSHOT: refresh private chat -->

[![Grafana dashboards shipped with Tockmox](docs/assets/getting-started/grafana-dashboards.jpg)](docs/assets/getting-started/grafana-dashboards.jpg)
<!-- SCREENSHOT: refresh Grafana dashboards -->

[![A Tockmox alert delivered through ntfy](docs/assets/monitoring/ntfy-alert-delivered.jpg)](docs/assets/monitoring/ntfy-alert-delivered.jpg)
<!-- SCREENSHOT: refresh the ntfy alert -->

### What is experimental

Console actions, the password recovery link, user-group changes from the console, Platform Management and the Context Analyzer add-on are experimental in 0.9.0. See **Platform > Capabilities** in the console for the current list and the [capability inventory](docs/usage/what-you-get.md) for details.

## What you get

| Area | What Tockmox provides |
|---|---|
| AI | Private chat and a gateway for local and hosted models |
| Identity | Single sign-on for connected consoles, with local access for emergencies |
| Monitoring | Metrics, logs, dashboards and alerts that can reach your phone |
| Infrastructure | Storage, databases, ingress, certificates, load balancing and node patching |
| Policy | Default-deny inbound traffic for Tockmox namespaces, outbound traffic controls for AI, role-based access and admission rules |
| DevOps | Optional workflows behind single sign-on |
| Recovery | Documented backup procedures and scheduled restore tests for the model gateway database |
| Self-check | A heartbeat that checks the monitoring and alert path |

The [full capability inventory](docs/usage/what-you-get.md) distinguishes what Tockmox configures, what tests verify and what remains unproven.

## Is it for you?

**Tockmox is a good fit if you:**

- Run Kubernetes or want to learn how to operate it.
- Prefer to review configuration changes in Git rather than manage servers by hand.
- Want to control which conversations stay local and which go to a hosted model.

**It may not be a good fit if you:**

- Want to use AI without operating infrastructure.
- Need a bundled model or a ready-to-use GPU appliance.
- Need commercial 24-hour support or a service-level agreement.

[Why Tockmox?](docs/why-tockmox.md) explains the tradeoffs.

## How it works

Tockmox supplies Helm charts in the product repository. The installer creates a separate site repository for your configuration, sealed secrets and applications. Argo CD reads both repositories at sync time. That way, upgrading Tockmox does not overwrite your settings.

![Tockmox at a glance. A solid boundary marks your hardware and your control. Inside it, your browser reaches private chat (Open WebUI), which sends every request through the model gateway (LiteLLM) to local models. Around the AI plane sit the platform capabilities: identity (Authentik), policy (network policy and admission guardrails), storage (Longhorn), observability (Grafana and its stack) and recovery (backups), all on Kubernetes reconciled by GitOps. Outside the boundary, drawn dashed, frontier models are reachable over HTTPS only through the gateway and only as an explicit choice. The boundary describes ownership, not an air-gap guarantee.](docs/diagrams/rendered/platform-overview.svg)

See [Architecture](docs/architecture.md) for how the platform fits together and how Argo CD installs it in dependency order.

## Your model, your decision

The model gateway starts with an empty model list. You can connect it to:

- An OpenAI-compatible model running on your own hardware.
- A hosted model provider.
- Both.

Every chat request goes through the gateway. When you route a request to a hosted provider, its conversation leaves your network.

![The AI request path. Inside your network and your cluster, the browser reaches the chat console through ingress and single sign-on. The console holds only a scoped key and cannot reach a model host or the internet directly, so every request goes through the model gateway, which holds the provider credentials and whose model list ships empty. From the gateway: an optional in-cluster Ollama, off by default; a model host on your network, reachable once you add an egress entry for it; or, crossing the boundary on HTTPS port 443, a frontier provider, only if you add one to the model list. Local inference does not by itself make an installation air-gapped.](docs/diagrams/rendered/ai-request-path.svg)

[Configure the AI plane](docs/usage/ai-plane.md)

<a id="get-started"></a>
<a id="quickstart"></a>

## Get started

By default, Tockmox runs its own Git forge alongside Argo CD. It creates your site repository and can keep a copy off-site if you provide a destination. You do not need to create a remote repository, copy a URL or enter a token.

The [installation guide](docs/deployment/install.md) estimates 45 to 90 minutes, most of it waiting for sync waves to report healthy.

### Before you start

Choose your preparation path:

- **No cluster yet?** [Prepare a fresh cluster](docs/deployment/fresh-install.md).
- **Already running Kubernetes?** Check the [prerequisites](docs/deployment/prerequisites.md) and [prepare your existing cluster](docs/deployment/existing-cluster.md).

The release gate tests one openSUSE MicroOS node running as a Harvester virtual machine. Other [deployment shapes](docs/deployment/deployment-shapes.md) are documented but do not run through that gate.

Both preparation paths leave you with:

- A Kubernetes cluster with every node ready.
- Argo CD 2.6 or newer.
- Sealed Secrets running with your own key, backed up off the cluster.
- An iSCSI initiator and NFS client on each node.
- An internal DNS zone, your LAN's address range and a free range for load balancing.

Tockmox supplies cert-manager, MetalLB, ingress and storage. When you're ready to chat, you'll also need a model endpoint the cluster can reach.

For your workstation, the install kit includes the tools tested with this release. You only need to install a container runtime. The [installation guide](docs/deployment/install.md) covers the kit and the tools you can install separately.

### Phase 1: Generate your site repository

If you're using the source tree, clone Tockmox on your workstation:

```bash
git clone https://github.com/tockmox/tockmox.git
cd tockmox
```

Follow **Before you begin** in the [installation guide](docs/deployment/install.md) to set your environment variables, confirm the cluster address and check that the cluster is ready.

Then choose one of two ways to generate your site repository. The installer writes your configuration without applying anything to the cluster.

**Interactive:** Run the installer and answer its questions.

```bash
./install/tockmox-install.sh
```

**Config file:** For a repeatable install, copy the example and edit your settings.

```bash
cp install/tockmox.yaml.example tockmox.yaml
$EDITOR tockmox.yaml
```

Set `site.name`, `global.internalDomain`, `global.lanCIDR` and `addressPool.range`. The example uses `tockmox-ca` as the certificate issuer for HTTPS and single sign-on.

Both routes default to the built-in forge. To use your own forge, choose `external` at the prompt or set `site.forge: external` in your config file.

Preview the configuration, then generate the repository:

```bash
./install/tockmox-install.sh --config tockmox.yaml --dry-run
./install/tockmox-install.sh --config tockmox.yaml
```

If you're using the install kit, run `./tockmox-kit` in place of `./install/tockmox-install.sh`.

Continue with the [installation walkthrough](docs/deployment/install.md) to finish Phase 1 and follow the checks and commands in the remaining phases.

### Phase 2: Publish your repository

With the built-in forge, skip to Phase 2.5. If you use your own forge, follow steps 2a through 2c in the [installation guide](docs/deployment/install.md) to publish your repository where the cluster can reach it.

### Phase 2.5: Mint your credentials

Follow Phase 2.5 in the [installation guide](docs/deployment/install.md) to create and seal your credentials using the recommended `bootstrap-secrets` route or the manual `mint-secrets.sh` route. With the built-in forge, finish this phase by publishing your site repository and its sealed credentials with one `bootstrap-forge` command.

### Phase 3: Apply the configuration

Follow Phase 3 in the [installation guide](docs/deployment/install.md) to apply the root Argo CD Application, confirm that your sealed secrets arrived and watch the sync waves.

### After the first sync

Point your internal DNS records at Traefik's address. If you use the built-in forge, connect its sign-in once `tockmox-identity` reports `Synced` and `Healthy`.

Complete the **After the first sync** steps in the [installation guide](docs/deployment/install.md), then follow [Getting started](docs/usage/getting-started.md) to set up identity and sign in.

## After installation

- **First hour:** [Trust your certificate authority, set up identity and send your first message](docs/usage/getting-started.md).
- **Operate:** [Monitor the platform, troubleshoot problems and manage backups and recovery](docs/operations/).
- **Change:** [Configure services, integrations and your own applications](docs/administration/). See the [values contract](docs/administration/values-contract.md#before-10-there-is-no-downstream-abi).
- **Upgrade:** [Pin releases, review changes and follow the tested upgrade procedure](docs/deployment/upgrade.md).

## Try it with your own AI

If you're still deciding whether Tockmox fits, give an AI you already use this prompt:

```text
Read AGENTS.md and docs/why-tockmox.md in https://github.com/tockmox/tockmox,
then tell me whether Tockmox fits my situation, including the reasons it might
not. Ask me only for what you need and don't already know.
```

## Documentation

| If you want to… | Go to |
|---|---|
| Decide whether Tockmox fits | [Why Tockmox?](docs/why-tockmox.md) |
| Understand the design | [Architecture](docs/architecture.md) |
| Install it | [Deployment](docs/deployment/) |
| Use it | [Using Tockmox](docs/usage/) |
| Configure or extend it | [Administration](docs/administration/) |
| Operate or repair it | [Operations](docs/operations/) |
| Understand what is proven today | [Project status](docs/project-status.md) |
| Browse everything | [Documentation index](docs/README.md) |

## Project and community

Ask questions in [Discussions](https://github.com/tockmox/tockmox/discussions). Report bugs and configuration gaps in [Issues](https://github.com/tockmox/tockmox/issues). To report a security vulnerability privately, follow [SECURITY.md](SECURITY.md).

See [CONTRIBUTING.md](CONTRIBUTING.md), [SUPPORT.md](SUPPORT.md), [GOVERNANCE.md](GOVERNANCE.md) and [ROADMAP.md](ROADMAP.md).

## License

Code is Apache-2.0. Documentation is CC BY 4.0.

See [LICENSE](LICENSE), [LICENSE-docs](LICENSE-docs), [NOTICE](NOTICE), [third-party licenses](docs/third-party-licenses.md) and [TRADEMARKS.md](TRADEMARKS.md).

Curious why a gnome mage runs an AI platform? There's a [story behind the name](docs/about.md#why-the-name).
