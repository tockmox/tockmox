---
okf_version: "0.2"
type: Explanation
title: "Who is Tockmox for?"
description: "Five kinds of people Tockmox suits, what each one cares about, what to turn on and where to start."
tags: [audience, getting-started, privacy, homelab, household, models]
status: stable
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Who is Tockmox for?

Find the person who sounds most like you. You can be more than one.

| If you care most about | You are |
|---|---|
| Where your words go | [The private AI user](#the-private-ai-user) |
| A home platform that lasts | [The homelabber](#the-homelabber) |
| Trying and comparing models | [The AI tinkerer](#the-ai-tinkerer) |
| Giving your family a private AI | [The household host](#the-household-host) |
| Building your own AI apps | [The AI app builder](#the-ai-app-builder) |

**There is one installation, and you turn on what you want.** There is no ready-made preset for each person yet. Everyone starts with [what you need](deployment/prerequisites.md) and [the installation](deployment/install.md).

## The private AI user

**You want the help of an AI without handing over what you tell it.**

What you get:

- **Your chats and files stay on your own cluster.** With a model on your own hardware, the answers are made there too.
- **You decide what leaves.** The model list starts empty. A hosted company's model is there only if you add it.
- **The chat has no direct way to the internet.** Every request goes through one gateway, which you control.

**Turn on:** nothing extra. Private chat, the gateway and the network rules are on by default.

**Start with:** [connecting a model](usage/ai-plane.md).

**Good to know:** a default installation backs up your chats and databases inside the cluster only. Plan [a copy outside the cluster](operations/backup-restore.md#if-the-whole-cluster-is-gone) before you rely on it. Other parts of Tockmox can still connect out. [What leaves my network?](usage/what-leaves-my-network.md) lists them, and how to stop each one.

## The homelabber

**You want a home platform that you can upgrade, fix and build on.**

What you get:

- **Your settings stay yours.** They live in your own Git repository, and an upgrade never edits them.
- **The groundwork is done.** Storage, databases, certificates, dashboards and logs come with the installation. [Alerts can reach your phone](operations/monitoring.md#get-alerts-on-your-phone).
- **Backups are tested.** Every week, the model gateway's database is restored into a scratch copy and checked.
- **There is room for your own apps.** They can use the same sign-in, databases and monitoring.

**Turn on:** [`hardwareTelemetry`](administration/capabilities.md#what-ships) for disk health, and the [`resilient` profile](deployment/profiles.md#the-resilient-profile--optional) to send database backups outside the cluster.

**Start with:** [adding an application](administration/adding-an-application.md).

**Good to know:** before 1.0, some names and settings can change between releases. [The values contract](administration/values-contract.md#before-10-there-is-no-downstream-abi) says which ones are safe to build on.

## The AI tinkerer

**You want to try new models, swap them, and know what each one costs.**

What you get:

- **One gateway for every model.** Local and hosted models sit side by side, and your apps do not need to know which one answers.
- **The numbers in one place.** The Budget page counts the requests per model. It shows the cost of hosted models once you set a price.
- **Jobs that run on a schedule.** Argo Workflows is included, with a page to watch them.

**Turn on:** [model trials](administration/model-lifecycle.md). A new model is tested beside the one in use, and it takes over only when you approve it.

**Start with:** [the AI plane](usage/ai-plane.md), then [your model servers](administration/inference-nodes.md).

**Good to know:** model trials and the pages for model servers are experimental, and off by default. The Budget page reports, and does not set a limit.

**For a closer look:** [connect a tracing tool](usage/tracing.md) of your own. It records each step of a request, its time and its cost.

**Planned:** notebooks behind the same sign-in. They do not ship today. The [roadmap](../ROADMAP.md) has the current state.

## The household host

**You want your family to have a private AI that is easy to use.**

What you get:

- **One sign-in for everyone.** Each person has one account for the chat and the other consoles you share.
- **You choose the models.** A user sees no model until you grant it.
- **Some privacy between people.** The chat does not offer administrators other people's chats by default.

**Turn on:** the [`household-sso` profile](deployment/profiles.md), a smaller installation for one machine and a few people.

**Start with:** [signing in for the first time](usage/getting-started.md). Then send your family [their own page](usage/getting-started-users.md).

**Good to know:** whoever runs the server [still has ways to read chats](administration/identity.md#what-a-chat-administrator-can-see-of-other-peoples-chats). Tell your family that. A few colleagues can share an installation in the same way.

## The AI app builder

**You want one address to build against, and keys you can limit.**

What you get:

- **A familiar API.** The gateway speaks the OpenAI API format, for local and hosted models.
- **A key for each app.** Each key can be limited to the models you choose.
- **A place to run what you build.** Your app can use the platform's databases, sign-in and certificates.
- **Help for your coding agent.** [Ready-made instructions](agent-skills/README.md) teach it how Tockmox works.

**Turn on:** [the policy gate](usage/ai-plane.md#the-policy-gate). It keeps the model names you choose on local models only.

**Start with:** [adding an application](administration/adding-an-application.md).

**Good to know:** give every key a list of models. [A key without a list can call every model](administration/model-lifecycle-reference.md).

## When Tockmox may not fit

- You want AI without running a server, or a one-click desktop app.
- You need a model or a graphics card included.
- You need round-the-clock commercial support.

[Why Tockmox?](why-tockmox.md) explains the tradeoffs, and [project status](project-status.md) says what is proven today.

**Next:** [what you need](deployment/prerequisites.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.1 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
