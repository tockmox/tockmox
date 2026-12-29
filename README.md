<div align="center">

<img src="docs/assets/tockmox-mascot-full.png" alt="Tockmox, a grey-bearded gnome engineer in brass goggles, holding a gear wrench in one hand and a green flame in the other" width="220">

# Tockmox

[Get started](#get-started) ·
[Documentation](docs/) ·
[Why Tockmox?](docs/why-tockmox.md) ·
[Who is it for?](#who-is-it-for) ·
[Security](#security) ·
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

Tockmox turns one spare machine into a private AI chat for you, your family or your team. Run local models, hosted models, or both. Requests go to hosted models only when you choose, never by default.

The parts around the chat come with it, already connected: one sign-in for everyone, a page that tells you whether all is well, alerts that can reach your phone, and nightly backups. Git records every change to the platform's configuration.

[![Private chat in Open WebUI, signed in through Tockmox. An empty conversation is open, with a model selected](docs/assets/getting-started/chat-home.jpg)](docs/assets/getting-started/chat-home.jpg)

**Were you given an account?** [Start using Tockmox](docs/usage/getting-started-users.md). You need nothing else on this page.

## Is it for you?

Tockmox is for people and small teams who want to keep their AI, and what they tell it, under their own roof.

| It fits if you | It may not fit if you |
|---|---|
| have a spare machine that can stay on | want an app that you install with one click |
| know your way around a terminal and SSH | want a model or a graphics card included |
| want to look after it yourself | need commercial support around the clock |

**You do not have to know Kubernetes to install it.** Tockmox runs on Kubernetes, and the guide for one machine sets that up. You meet it later, if you add applications of your own or something breaks.

Private does not mean cut off from the internet: [what leaves your network](docs/usage/what-leaves-my-network.md). Tockmox is pre-1.0, with one maintainer and limited [support](SUPPORT.md): [what is proven today](docs/project-status.md).

<a id="get-started"></a>
<a id="quickstart"></a>

## Get started

**Have these ready:**

| What | Details |
|---|---|
| **A machine** | 8 cores, 24 GB of memory and a 250 GB SSD, with an Intel or AMD processor. Install openSUSE MicroOS, Debian 13 or Ubuntu 24.04 on it |
| **Your own computer** | A Mac or Linux, with Docker |
| **Ten free addresses** | On your network, outside the range that your router gives out |
| **A name** | A domain, or a part of one. It can be private to your network. [No domain?](docs/deployment/home-dns.md#to-try-tockmox-without-a-domain) You can try Tockmox without one |
| **A model, for chat** | Tockmox includes none. [Start a small one](docs/usage/first-model.md) on a computer you have |

**Then take three steps:**

| Step | What you do |
|---|---|
| 1 | [Prepare the machine](docs/deployment/one-machine.md) |
| 2 | [Install Tockmox from a page in your browser](docs/deployment/install-in-your-browser.md). It asks four questions |
| 3 | [Make your account, and ask your first question](docs/usage/getting-started.md) |

**Do you prefer to type each command?** Use [the terminal guide](docs/deployment/install-one-machine.md) for step 2. **Three machines, or a cluster you have already?** Use [the long pages](docs/README.md#install-tockmox-for-the-first-time).

**How far this is tested:**

- **The machine.** The release tests run on one machine with openSUSE MicroOS, as a virtual machine. Debian 13 and Ubuntu 24.04 have passed a full installation by a script, on 2026-12-27, with a stand-in model and without creating the administrator. No release test repeats that. [All systems, and how far each is tested](docs/deployment/deployment-shapes.md).
- **The page in your browser is new.** It has completed two full installations, on 2026-12-27 and on 2026-12-28, both driven by a script and with a stand-in model. The first left out the administrator. The second, on a release candidate, created one. No person has used it yet.

**Before you rely on it:** backups stay inside the cluster until you set up a copy elsewhere. **If you lose the machine, you lose your chats with it.** [What you can do about that](docs/operations/backup-restore.md#if-the-whole-cluster-is-gone).

<details>
<summary><b>What the installer does</b></summary>

1. It writes your answers into a **site repository**: your configuration, separate from Tockmox itself.
2. It creates your credentials and encrypts them, so that they are safe to keep in Git.
3. It publishes your repository to a Git server that Tockmox runs for you.
4. It starts Argo CD, which installs the rest and keeps it matching your repository.

</details>

## Who is it for?

There is one installation, and you turn on what you want. Open the person who sounds like you, or read [more about each](docs/who-is-it-for.md).

<details>
<summary><b>The private AI user.</b> Your words can stay on your own hardware.</summary>

Your chats and files are stored on your own cluster. With a model on your own hardware, the answers are made there too. The model list starts empty, so a hosted company's model is there only if you add it.

- **Turn on:** nothing extra. Private chat is on by default.
- **Start with:** [connecting a model](docs/usage/ai-plane.md), then [what leaves your network](docs/usage/what-leaves-my-network.md).

</details>

<details>
<summary><b>The homelabber.</b> A home platform you can upgrade, fix and build on.</summary>

Your settings live in your own Git repository, and an upgrade never edits them. Storage, databases, certificates, dashboards and logs come with the installation, and alerts can reach your phone. Your own apps can use the same sign-in, databases and monitoring.

- **Turn on:** [hardware telemetry](docs/administration/capabilities.md#what-ships) for disk health, and [database backups outside the cluster](docs/deployment/profiles.md#the-resilient-profile--optional).
- **Start with:** [adding an application](docs/administration/adding-an-application.md).

</details>

<details>
<summary><b>The AI tinkerer.</b> Try models, swap them, and see what each one costs.</summary>

Local and hosted models sit side by side behind one gateway. The Budget page counts the requests per model, and shows the cost of hosted ones once you set a price. Argo Workflows runs your scheduled jobs.

- **Turn on:** [model trials](docs/administration/model-lifecycle.md) (experimental). A new model is tested beside the one in use, and takes over only when you approve it.
- **Start with:** [the AI plane](docs/usage/ai-plane.md).
- **Look closer:** [trace each request](docs/usage/tracing.md) with a tool of your own.
- **Planned:** notebooks. See the [roadmap](ROADMAP.md).

</details>

<details>
<summary><b>The household host.</b> A private AI for the whole family, with one sign-in.</summary>

Each person has one account for everything you share. You choose the models they see. The chat does not offer administrators other people's chats by default, although [whoever runs the server still has ways to read them](docs/administration/identity.md#what-a-chat-administrator-can-see-of-other-peoples-chats).

- **Turn on:** the smaller [`household-sso` profile](docs/deployment/profiles.md), for one machine and a few people.
- **Start with:** [your first sign-in](docs/usage/getting-started.md), then send your family [their own page](docs/usage/getting-started-users.md).

</details>

<details>
<summary><b>The AI app builder.</b> One address to build against, and a key for each app.</summary>

The gateway speaks the OpenAI API format, for local and hosted models. Each key can be limited to the models you choose. Your app can run on the platform and use its databases, sign-in and certificates.

- **Turn on:** [the policy gate](docs/usage/ai-plane.md#the-policy-gate), which keeps the model names you choose on local models only.
- **Start with:** [adding an application](docs/administration/adding-an-application.md).

</details>

[Why Tockmox?](docs/why-tockmox.md) explains the tradeoffs.

## The console

The Tockmox console shows how the platform is doing, your models and what they cost, the machines that run them, and what is turned on. It is on by default since 0.9.0. You can still open [the applications behind it](docs/administration/tockmox-ui.md#the-applications-behind-the-console).

## What you get

| Area | What Tockmox provides |
|---|---|
| AI | Private chat, and a gateway for local and hosted models |
| Monitoring | Metrics, logs, dashboards, and alerts that can reach your phone |
| Infrastructure | Storage, databases, ingress, certificates, load balancing and node patching |
| DevOps | Optional workflows behind single sign-on |
| Self-check | A heartbeat that checks the monitoring and alert path |

**Experimental in 0.9.1:** console actions, the password recovery link, user-group changes from the console, Platform Management and the Context Analyzer add-on. **Platform > Settings** in the console has the current list.

[What you get](docs/usage/what-you-get.md) lists every capability, what tests cover and what is still unproven.

## How it works

Argo CD reads two repositories: the Tockmox charts, and your site repository. Because your settings live in their own repository, an upgrade does not overwrite them.

![Tockmox at a glance. A solid boundary marks your hardware and your control. Inside it, your browser reaches private chat (Open WebUI), which sends every request through the model gateway (LiteLLM) to local models. Around the AI plane sit the platform capabilities: identity (Authentik), policy (network policy and admission guardrails), storage (Longhorn), observability (Grafana and its stack) and recovery (backups), all on Kubernetes reconciled by GitOps. Outside the boundary, drawn dashed, frontier models are reachable over HTTPS only through the gateway and only as an explicit choice. The boundary describes ownership, not an air-gap guarantee.](docs/diagrams/rendered/platform-overview.svg)

[Architecture](docs/architecture.md) explains how the parts fit together.

## Your model, your decision

The model gateway starts with an empty model list. Connect it to a model on your own hardware, to a hosted provider, or to both. Every chat request goes through the gateway. When you send a request to a hosted provider, that conversation leaves your network.

![The AI request path. Inside your network and your cluster, the browser reaches the chat console through ingress and single sign-on. The console holds only a scoped key and cannot reach a model host or the internet directly, so every request goes through the model gateway, which holds the provider credentials and whose model list ships empty. From the gateway: an optional in-cluster Ollama, off by default; a model host on your network, reachable once you add an egress entry for it; or, crossing the boundary on HTTPS port 443, a frontier provider, only if you add one to the model list. Local inference does not by itself make an installation air-gapped.](docs/diagrams/rendered/ai-request-path.svg)

[The AI plane](docs/usage/ai-plane.md) shows how to connect a model.

## Security

| Strength | How |
|---|---|
| **Works with no internet** | [Install from your own copies](docs/deployment/airgap.md). Tested twice with the internet cut off. Updating that way is not tested yet |
| **Closed by default** | [Every Tockmox namespace blocks incoming traffic](docs/usage/what-you-get.md#network-containment) unless a rule allows it, and the chat has no direct way to the internet |
| **One sign-in** | [One account opens the connected consoles](docs/administration/identity.md), and groups decide who gets in |
| **No passwords in Git** | [Secrets are encrypted](docs/administration/secrets.md) first, and every change to Tockmox is scanned for leaks |
| **Least privilege** | [Full control of the cluster is refused](docs/architecture.md#the-cluster-admin-guardrail-denies-without-saying-so) unless it is on a list |
| **Releases you can verify** | [Every release tag is signed](docs/deployment/verify.md), and a parts list (SBOM) names every image and chart |
| **Backups that get tested** | [Every week](docs/operations/backup-restore.md#the-scheduled-drill-repeats-this-weekly), a test restores the model gateway's database and checks it |

## Standards

- **Follows:** the [OpenSSF Best Practices](https://www.bestpractices.dev/projects/16152) passing level (a public self-assessment), Semantic Versioning, Keep a Changelog, and CycloneDX for the parts list.
- **Checked by tools:** [OpenSSF Scorecard](https://scorecard.dev/viewer/?uri=github.com/tockmox/tockmox) every week, with a public score, and [a test](tools/check-pod-security.sh) against the Kubernetes Pod Security Standards.
- **Working toward:** the [CIS Kubernetes Benchmark](docs/operations/kube-bench.md), with an optional weekly scan, and [WCAG 2.2 AA](docs/administration/tockmox-ui-reference.md#accessibility-and-what-has-not-been-assessed) for the console. None of these is a certification.

## Worth bragging about

- **No tracking.** [No telemetry, no account, no licence check](docs/usage/what-you-get.md#what-tockmox-will-not-do).
- **The instructions get run.** A [nightly job](.github/workflows/executed-docs.yaml) runs documented steps on a real cluster.
- **Upgrades are rehearsed.** The [release checklist](RELEASING.md#the-upgrade-legs-standing-assertions) upgrades from the previous release and compares the data before and after.
- **It runs a real home.** The maintainer's household has [used it every day](docs/project-status.md#for-early-adopters-pre-10) since October 2026.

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
