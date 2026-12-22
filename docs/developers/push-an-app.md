---
okf_version: "0.2"
type: HowTo
title: "Push an app"
description: "Put plain manifests in the user repository, push, and watch Argo CD run them in a user namespace"
tags: [developers, apps, git, argocd, howto]
status: draft
generated:
  by: hand
  at: 2026-12-19
tockmox:
  classification: public
  audience: [end-user]
---

# Push an app

> **This arrives in 0.10.0. It is not built yet.** On 0.9.0 there is no user
> repository, so these steps do not work. A site administrator adds applications,
> as [adding an application](../administration/adding-an-application.md) says.

**Put plain Kubernetes manifests in the `apps` repository and push.** Argo CD
reads the repository within minutes and applies what it finds through the
`tockmox-user` project.

**YOU SUPPLY:** the address of the user repository (your administrator has it),
your forge user name and a personal access token, and the name of a user
namespace your administrator gave you.

**WORKSTATION**

Clone the repository, replacing the address with yours:

```sh
git clone YOUR_USER_REPOSITORY_URL tockmox-apps
mkdir tockmox-apps/hello
```

Save this as `tockmox-apps/hello/deployment.yaml`, replacing the namespace and
the image with yours:

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: hello
  namespace: YOUR_USER_NAMESPACE
spec:
  replicas: 1
  selector:
    matchLabels: {app: hello}
  template:
    metadata:
      labels: {app: hello}
    spec:
      containers:
        - name: hello
          image: YOUR_IMAGE
```

Commit and push:

```sh
git -C tockmox-apps add hello
git -C tockmox-apps commit -m "Add hello"
git -C tockmox-apps push
```

**Success condition:** the push is accepted, and in Argo CD's page the
application for the user repository reads Synced and Healthy with `hello` in its
tree. If it reads a refusal instead,
[what the project refuses](what-the-project-refuses.md) says why.

**Rules for what you push:**

- **Name your namespace in every manifest.** A namespaced object with no
  namespace, or in a namespace outside the user list, is refused.
- **Plain manifests only.** Do not add an `Application` or an `AppProject` to the
  repository to point somewhere else: the project refuses both kinds, because they
  would let an app name another project and leave this one.
- **To see why a sync failed,** read the application in Argo CD. Its sign-in has
  its own access rules, so ask your administrator if you cannot reach it.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
