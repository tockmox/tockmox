---
okf_version: "0.2"
type: Reference
title: "The user organisation"
description: "The forge organisation that holds user apps, the repository named apps, and what a user can and cannot reach"
tags: [developers, forge, user-org, access]
status: draft
generated:
  by: hand
  at: 2026-12-19
tockmox:
  classification: public
  audience: [end-user]
---

# The user organisation

> **This arrives in 0.10.0. It is not built yet.** On 0.9.0 the forge has one
> organisation, the platform's. A site administrator adds applications, as
> [adding an application](../administration/adding-an-application.md) says.

**The site's forge has two organisations, and you work in the user one.** The
platform organisation holds the repository that defines the site itself. It is
private, no user team exists in it, and signing in to the forge does not make you
a member. You cannot read it or push to it.

The user organisation holds one private repository, `apps`. Argo CD reads that
repository through a credential that can read it and nothing else, and syncs it
through the `tockmox-user` project.

| | Platform organisation | User organisation |
|---|---|---|
| Who can read it | Site administrators | Members you are added to |
| Who can push | Nobody directly: changes are pull requests that an approver merges | Members, under the repository's own rules |
| What reads it | Argo CD, through the `tockmox-platform` project | Argo CD, through the `tockmox-user` project |
| Where it deploys | Anywhere the platform needs | User namespaces only |

**The address of the user repository is a site value,** not a fixed name, so ask
your administrator for it. It is the forge's address, then the user organisation,
then `apps`. Git asks for your forge user name and a personal access token with
read and write access to repositories, made under your user's settings in the
forge.

**Two things stay true however the organisations are set up.** The forge's
administrator can still act on both organisations, so it is kept to one
credential that no service holds. And if you are made an owner of the user
organisation, that gives you nothing in the platform organisation.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
