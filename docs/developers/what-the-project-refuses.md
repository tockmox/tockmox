---
okf_version: "0.2"
type: Reference
title: "What the user project refuses"
description: "The limits of the tockmox-user Argo CD project, the error each one produces, and the route when an app needs more"
tags: [developers, argocd, appproject, refusals, rbac]
status: draft
generated:
  by: hand
  at: 2026-12-19
tockmox:
  classification: public
  audience: [end-user]
---

# What the user project refuses

> **This arrives in 0.10.0. It is not built yet.** On 0.9.0 there is no
> `tockmox-user` project, so these limits do not apply. A site administrator adds
> applications, and they run with full access to the cluster:
> [adding an application](../administration/adding-an-application.md).

**The `tockmox-user` project is the boundary, not a convention.** Argo CD
enforces it when it syncs, so an app that steps outside it is refused and
nothing is applied for the refused object.

| Limit | What it means |
|---|---|
| One source | Only the user repository. An application that names any other repository is refused |
| User namespaces only | Objects may be created only in the namespaces the operator lists for the project |
| No cluster-scoped kinds | `ClusterRole`, `ClusterRoleBinding`, `CustomResourceDefinition`, `Namespace` and every other kind that lives outside a namespace |
| No `Application` or `AppProject` | An app cannot create another Argo CD application, because it could name a project with wider rights |
| No RBAC escalation | A `Role` or `RoleBinding` is allowed only inside a user namespace, and cannot grant more than the project itself has |

**A refused kind reads like this in Argo CD's sync result:**

```text
resource rbac.authorization.k8s.io:ClusterRole is not permitted in project tockmox-user
```

The group and kind change with the object; the last words do not. The exact
wording is Argo CD's and can differ a little between its versions, so match on
"is not permitted in project".

**A refused place reads like this:**

```text
application destination {https://kubernetes.default.svc other-namespace} is not permitted in project 'tockmox-user'
```

**What to do.**

- **A kind or namespace you did not mean:** remove it from the repository and push.
- **One you do need:** it has to be part of the platform, so ask a site
  administrator to add it to the platform repository as a change they approve.
  There is no setting in the user repository that widens the project.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
