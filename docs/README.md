---
okf_version: "0.2"
type: Reference
title: "Tockmox documentation"
description: "Home of the published Tockmox documentation, organized around what you are trying to do and how deep you need to go."
tags: [index, documentation, navigation]
status: stable
generated:
  by: hand
  at: 2026-10-27
tockmox:
  classification: public
  audience: [operator, contributor]
---

# Tockmox documentation

New here? Follow the path below, in order. The pages tell you how to check that each step worked, and where to go next.

## Start here if you are

| You are | Read first | Then |
|---|---|---|
| **The private AI user:** you care where your words go | [What leaves my network?](usage/what-leaves-my-network.md) | [Connect a model](usage/ai-plane.md) |
| **The homelabber:** you want a home platform that lasts | [What you need](deployment/prerequisites.md) | [Add your own application](administration/adding-an-application.md) |
| **The AI tinkerer:** you want to try and compare models | [The AI plane](usage/ai-plane.md) | [Test a new model](administration/model-lifecycle.md), and [trace each request](usage/tracing.md) |

**None of these?** See [who Tockmox is for](who-is-it-for.md). Everyone installs it the same way, with the steps below.

## Install Tockmox for the first time

| Step | Page | What you do | Time |
|---|---|---|---|
| 1 | [Prepare one machine](deployment/one-machine.md) | Put a small Kubernetes on it | Not timed yet |
| 2 | [Install Tockmox from a page in your browser](deployment/install-in-your-browser.md) | Answer four questions, and create the administrator | Not timed yet for a person. A script took about 16 minutes |
| 3 | [Sign in for the first time](usage/getting-started.md) | Create your account, open the console and send your first chat message | 15 to 35 minutes, an estimate |

**Two things to have ready:** [names that work on your network](deployment/home-dns.md), and [a model for chat](usage/first-model.md).

**Do you prefer to type each command?** Read [what you need](deployment/prerequisites.md), and use [the terminal guide](deployment/install-one-machine.md) for step 2.

**Do you have three machines, another Linux, your own cluster or your own Git server?** Use the long pages, which have every choice: [prepare a fresh cluster](deployment/fresh-install.md) or [check the one you have](deployment/existing-cluster.md), [verify your copy](deployment/verify.md), and [install Tockmox](deployment/install.md). On those, reading and doing takes about one and a half to two and a half hours for one machine, which is an estimate.

Do the steps in order, because several depend on the one before. Before you buy or build a machine, look at [deployment shapes](deployment/deployment-shapes.md): one shape is tested for every release, and four more systems have passed once.

**Did someone else install it, and give you an account?** You only need [start using Tockmox](usage/getting-started-users.md).

After your first chat, read [Day-2 operations](operations/day-2.md) for the routine work.

## Find a page by task

| I want to | Go to |
|---|---|
| Decide whether Tockmox is for me | [Who is Tockmox for?](who-is-it-for.md), then [Why Tockmox?](why-tockmox.md) |
| Know what leaves my network | [Privacy: what leaves my network?](usage/what-leaves-my-network.md) |
| See exactly what Tockmox provides | [What you get](usage/what-you-get.md) |
| Understand how the system works | [Architecture](architecture.md) |
| Connect a model, or change models | [The AI plane](usage/ai-plane.md) |
| Record each step of a model request | [Trace requests](usage/tracing.md) |
| Change a setting, or add my first model later | [Change a setting after the installation](administration/changing-your-site.md) |
| See everything I can configure | [Administration](administration/README.md) |
| Add my own application | [Adding an application](administration/adding-an-application.md) |
| Look after a running installation | [Operations](operations/README.md) |
| Fix something broken | [Troubleshooting](operations/troubleshooting.md) |
| Back up, and prove I can restore | [Backup and restore](operations/backup-restore.md) |
| Upgrade Tockmox | [Upgrade to a new release](deployment/upgrade.md) |
| Install without internet access | [Install with no internet access](deployment/airgap.md) |
| Use a coding agent with the repository | [Working with a coding agent](usage/working-with-an-agent.md) |
| Contribute to Tockmox | [CONTRIBUTING.md](../CONTRIBUTING.md) |

## Browse by area

| Area | What is in it |
|---|---|
| [Deployment](deployment/README.md) | Hardware, preparing a cluster, installing, special environments and upgrades |
| [Usage](usage/README.md) | First sign-in, chat, models and what is included |
| [Administration](administration/README.md) | Settings, secrets, sign-in, certificates, storage, networking and your own applications |
| [Operations](operations/README.md) | Routine work, monitoring, troubleshooting, backups and uninstalling |

## Read about the design

| Page | Read it when |
|---|---|
| [Why Tockmox?](why-tockmox.md) | You are deciding whether owning this infrastructure solves a problem you have |
| [Architecture](architecture.md) | You want the repositories, layers, dependencies and trust boundaries |
| [Project status](project-status.md) | You want the detailed answer to "how mature is this?" |
| [About Tockmox](about.md) | You want the project's origin, the maintainer's story and the gnome |

## Reference

| Page | Use it for |
|---|---|
| [Values](values.md) | Where the complete list of settings lives |
| [Frontend posture](frontend-posture.md) | Open WebUI's role, limits and license |
| [Alternatives register](alternatives.md) | Why each default component was chosen, and what else was considered |
| [Third-party licenses](third-party-licenses.md) | Licenses and important upstream caveats |

## Work on Tockmox

Start with [CONTRIBUTING.md](../CONTRIBUTING.md). The [development documentation](development/contributing-background.md) covers release gates, contribution rules, testing and documentation conventions. Coding agents start with [AGENTS.md](../AGENTS.md).

## How to read these pages

- **Run commands as printed.** On the setup pages, the line above a command says which machine to run it on.
- **Check the success condition.** A command that finishes has not always worked. The success condition says what you should see.
- **Limits are stated.** If a procedure was never run exactly as written, or a feature is experimental or not built yet, the page says so.

If a page describes something that does not exist, or claims evidence you cannot find, treat that as a bug in the documentation.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
