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

Tockmox gives you private AI chat and one place to manage the models behind it. You can use models on your own hardware, hosted models, or both. A request goes to a hosted model only if you set that up. Private does not mean cut off from the internet: parts of Tockmox can still connect out, and [network containment](docs/usage/what-you-get.md#network-containment) says which.

Around the chat, Tockmox installs what a small team needs to run it properly: single sign-on, storage, certificates, monitoring, alerts, backups and network rules. Git records every change to the platform's configuration.

A default installation keeps its backups inside the cluster and does not back up your chats. **If you lose the whole cluster, you lose your chats and databases with it.** [What comes back, and what you can do about it](docs/operations/backup-restore.md#if-the-whole-cluster-is-gone).

**Start here:** [Get started](#get-started) · [What you need](docs/deployment/prerequisites.md) · [All documentation](docs/README.md)

**Were you given an account?** [Start using Tockmox](docs/usage/getting-started-users.md).

## Is it for you?

| Tockmox fits if you | It may not fit if you |
|---|---|
| Want to keep your AI, and what you tell it, under your own roof | Want AI without running infrastructure |
| Run Kubernetes, or want to learn how | Want a one-click desktop app |
| Would rather start with a working platform than assemble one | Need a bundled model or a ready-made GPU appliance |
| Prefer to review configuration changes in Git | Need 24-hour commercial support or a service-level agreement |

Tockmox is for people and small teams. It is pre-1.0, with one maintainer and limited [support](SUPPORT.md). [Project status](docs/project-status.md) says what is proven today, and [Why Tockmox?](docs/why-tockmox.md) explains the tradeoffs.

## The console

The Tockmox console brings the everyday questions about your AI and your platform into one place. It is on by default since 0.9.0.

| Page | What it shows |
|---|---|
| **Home** | How the platform is doing, and what needs your attention |
| **Models** | The models on the machines you register, hosted models, and new ones waiting in the inbox |
| **Budget** | Requests to your models, and their cost once you set a price |
| **Inference nodes** | The machines that run your local models |
| **Platform** | Which capabilities are on, and their release status |

You can still open the applications behind it. These are three of them.

**Private chat, in Open WebUI:**

[![Open WebUI signed in through Tockmox SSO](docs/assets/getting-started/chat-home.jpg)](docs/assets/getting-started/chat-home.jpg)
<!-- SCREENSHOT: refresh private chat -->

**Dashboards, in Grafana:**

[![Grafana dashboards shipped with Tockmox](docs/assets/getting-started/grafana-dashboards.jpg)](docs/assets/getting-started/grafana-dashboards.jpg)
<!-- SCREENSHOT: refresh Grafana dashboards -->

**Alerts, on your phone:**

[![A Tockmox alert delivered through ntfy](docs/assets/monitoring/ntfy-alert-delivered.jpg)](docs/assets/monitoring/ntfy-alert-delivered.jpg)
<!-- SCREENSHOT: refresh the ntfy alert -->

## What you get

| Area | What Tockmox provides |
|---|---|
| AI | Private chat, and a gateway for local and hosted models |
| Identity | Single sign-on for connected consoles, with local access for emergencies |
| Monitoring | Metrics, logs, dashboards, and alerts that can reach your phone |
| Infrastructure | Storage, databases, ingress, certificates, load balancing and node patching |
| Policy | Default-deny inbound traffic for Tockmox namespaces, outbound traffic controls for AI, role-based access and admission rules |
| DevOps | Optional workflows behind single sign-on |
| Recovery | Documented backup procedures, and scheduled restore tests for the model gateway database |
| Self-check | A heartbeat that checks the monitoring and alert path |

**Experimental in 0.9.0:** console actions, the password recovery link, user-group changes from the console, Platform Management and the Context Analyzer add-on. **Platform > Capabilities** in the console has the current list.

[What you get](docs/usage/what-you-get.md) lists every capability, what tests cover and what is still unproven.

<a id="get-started"></a>
<a id="quickstart"></a>

## Get started

You need one x86_64 machine (8 cores, 24 GB of memory and a 250 GB SSD for a default installation), a domain name on your own network that you can add records to, and about ten free network addresses. To chat, you also need a model, because Tockmox ships none. That is a program such as LM Studio or llama.cpp on a computer of yours (a "model server"), or an API key from a company that hosts models. [What you need](docs/deployment/prerequisites.md) explains each one.

| Step | What you do | Estimated time |
|---|---|---|
| 1 | [Collect what you need](docs/deployment/prerequisites.md) | Depends on what you have |
| 2 | [Prepare a fresh cluster](docs/deployment/fresh-install.md), or [check one you already have](docs/deployment/existing-cluster.md) | 30 to 60 minutes for one machine |
| 3 | [Verify your copy of Tockmox](docs/deployment/verify.md) | 5 minutes |
| 4 | [Install Tockmox](docs/deployment/install.md) | 45 to 75 minutes |
| 5 | [Sign in and send your first message](docs/usage/getting-started.md) | 25 to 45 minutes |

The times are estimates for a person who reads along. The release gate tests one setup: a machine with openSUSE MicroOS (a small Linux that updates itself), running as a virtual machine on SUSE Harvester. You do not need Harvester. Other [deployment shapes](docs/deployment/deployment-shapes.md) are documented, but no release gate covers them.

**What happens in step 4:**

1. The installer asks for a few settings and writes your **site repository**: your configuration, separate from Tockmox itself. It changes nothing on your cluster.
2. A script creates your credentials and encrypts them, so they are safe to keep in Git.
3. Another command publishes your repository to a Git server that Tockmox runs for you. You can use your own Git server instead.
4. You apply one file. Argo CD installs the rest, in order, and keeps it matching your repository.

To avoid installing tools on your workstation, use the [install kit](docs/deployment/install-kit.md). It needs only a container runtime.

## How it works

Argo CD reads two repositories: the Tockmox charts, and your site repository. Because your settings live in their own repository, an upgrade does not overwrite them.

![Tockmox at a glance. A solid boundary marks your hardware and your control. Inside it, your browser reaches private chat (Open WebUI), which sends every request through the model gateway (LiteLLM) to local models. Around the AI plane sit the platform capabilities: identity (Authentik), policy (network policy and admission guardrails), storage (Longhorn), observability (Grafana and its stack) and recovery (backups), all on Kubernetes reconciled by GitOps. Outside the boundary, drawn dashed, frontier models are reachable over HTTPS only through the gateway and only as an explicit choice. The boundary describes ownership, not an air-gap guarantee.](docs/diagrams/rendered/platform-overview.svg)

[Architecture](docs/architecture.md) explains how the parts fit together.

## Your model, your decision

The model gateway starts with an empty model list. Connect it to a model on your own hardware, to a hosted provider, or to both. Every chat request goes through the gateway. When you send a request to a hosted provider, that conversation leaves your network.

![The AI request path. Inside your network and your cluster, the browser reaches the chat console through ingress and single sign-on. The console holds only a scoped key and cannot reach a model host or the internet directly, so every request goes through the model gateway, which holds the provider credentials and whose model list ships empty. From the gateway: an optional in-cluster Ollama, off by default; a model host on your network, reachable once you add an egress entry for it; or, crossing the boundary on HTTPS port 443, a frontier provider, only if you add one to the model list. Local inference does not by itself make an installation air-gapped.](docs/diagrams/rendered/ai-request-path.svg)

[The AI plane](docs/usage/ai-plane.md) shows how to connect a model.

## After installation

| I want to | Go to |
|---|---|
| Look after the platform, and fix problems | [Operations](docs/operations/README.md) |
| Change settings, or add my own applications | [Administration](docs/administration/README.md) |
| Upgrade | [Upgrade to a new release](docs/deployment/upgrade.md) |
| Know which settings may change before 1.0 | [The values contract](docs/administration/values-contract.md#before-10-there-is-no-downstream-abi) |
| Browse everything | [Documentation](docs/README.md) |

## Ask your own AI about it

Still deciding? Give this prompt to an AI assistant you already use:

```text
Read AGENTS.md and docs/why-tockmox.md in https://github.com/tockmox/tockmox,
then tell me whether Tockmox fits my situation, including the reasons it might
not. Ask me only for what you need and don't already know.
```

## Project and community

- **Ask a question:** [Discussions](https://github.com/tockmox/tockmox/discussions)
- **Report a bug or a missing setting:** [Issues](https://github.com/tockmox/tockmox/issues)
- **Report a security problem privately:** [SECURITY.md](SECURITY.md)
- **Take part:** [CONTRIBUTING.md](CONTRIBUTING.md), [GOVERNANCE.md](GOVERNANCE.md) and [ROADMAP.md](ROADMAP.md)

## License

Code is Apache-2.0. Documentation is CC BY 4.0. See [LICENSE](LICENSE), [LICENSE-docs](LICENSE-docs), [NOTICE](NOTICE), [third-party licenses](docs/third-party-licenses.md) and [TRADEMARKS.md](TRADEMARKS.md).

Curious why a gnome runs an AI platform? There's a [story behind the name](docs/about.md#why-the-name).
