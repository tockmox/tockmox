---
okf_version: "0.2"
type: Reference
title: "Developers: run your own apps on a Tockmox site"
description: "Where an application developer pushes an app that a Tockmox site then runs, and what the platform does and does not let that app do"
tags: [developers, apps, argocd, appproject, user-org]
status: stable
generated:
  by: hand
  at: 2026-12-19
tockmox:
  classification: public
  audience: [end-user]
---

# Developers

> **This arrives in 0.10.0.** On 0.9.0 there is no user repository or user
> project yet: a site administrator adds applications, as
> [adding an application](../administration/adding-an-application.md) says.

**You push an app to one repository, and the site runs it in your own
namespaces.** You do not touch the platform's own repository, and you cannot:
it is locked from users. This section is for the person who writes the app. The
person who runs the site reads [the built-in site forge](../administration/site-forge.md).

The design in one paragraph: the site keeps **two organisations** on its forge,
one for the platform and one for users, and **two Argo CD projects**, one for
each. Your repository is in the user organisation, and the user project syncs
only that repository, only into user namespaces, and with a short list of
things it refuses.

| Page | What it answers |
|---|---|
| [The user organisation](user-org.md) | Where your repository is, who can reach it, and what is out of reach |
| [Push an app](push-an-app.md) | From an empty directory to a running workload |
| [What the project refuses](what-the-project-refuses.md) | The kinds and places the user project does not allow, and the error you see |

**If your app needs something the project refuses** (a cluster-wide role, a
custom resource definition, a namespace the platform does not own), there is no
path from this repository. Ask a site administrator to add it to the platform
repository, as a change they approve. To change Tockmox itself, fork the
project instead.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
