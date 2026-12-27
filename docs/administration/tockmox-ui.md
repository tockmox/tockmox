---
okf_version: "0.2"
type: HowTo
title: "The Tockmox UI"
description: "Run the Tockmox admin console in the AI layer: on by default on the published image, how to turn it off or run your own build, exactly what its network policy lets it reach, and its provisional status API."
tags: [tockmox-ui, ai-plane, inference, model-lifecycle, networkpolicy, status-api]
status: draft
generated:
  by: hand
  at: 2026-10-07
tockmox:
  classification: public
  audience: [operator]
---

# The Tockmox UI

The Tockmox console is the web page where you see what is running and act on what is wrong.
It is on by default. Open `tockmox.<internalDomain>` and sign in.
Administrators are the members of `tockmox-admins`; other users see Home and their apps.

**It never changes your settings by itself.** A change that Git owns becomes YAML that you commit,
or a change that an administrator approves. Runtime actions go through a separate service
([Taking action](#taking-action)).

## Choose where to go

| You want to | Open |
|---|---|
| Know whether everything is running | **Home** |
| Find what is wrong | **Status** |
| Add or check a model or a model server | **AI** |
| Turn features on or off, see updates, approve changes | **Platform** |

## Check your platform

1. Open **Home**. Read the first sentence. **Everything is running.** means every part is OK.
2. If it names a part, select its chip. The part opens on **Status**.
3. Read what is wrong, then follow its Argo CD application, Grafana board or runbook link.
4. Optional: in the part's drawer, under **Actions**, pick an action. A confirm panel says what will happen and how to undo it.
5. Optional: in **Help**, select **Send a test alert to your phone**.

**Success condition:** Home reads **Everything is running.** If you sent a test alert, it reaches your phone.
Actions you take appear in **Platform > Activity**.

| What you see | Why | What to do |
|---|---|---|
| **Running · 1 to set up** on a new installation | Something is not set up yet. Nothing is broken | Select it and read the item |
| A part reads **Unknown** | Nothing reports on it, or its source did not answer. It does not mean OK | Open the part and read which source did not answer |
| You silenced an alert and the part still shows a problem | A silence stops the phone, not the problem | Fix the cause |
| No **Actions**, or no test alert | That action is off. Silences and the test alert need observability | See [Taking action](#taking-action) |
| `CERTIFICATE_VERIFY_FAILED` in the log | The console does not trust the certificate | See [Trusting the Tockmox CA](#trusting-the-tockmox-ca) |

**Next:** [updates](#the-update-check), [inference nodes](inference-nodes.md), [model lifecycle](model-lifecycle.md).
Setting up or building the console image is under [The image](#the-image).

This page covers using the console, then setting it up. What the console may
reach, its alerts, its menus and its limits are in the
[Tockmox UI reference](tockmox-ui-reference.md).

## The applications behind the console

You can still open each application on its own address. Two examples:

**Dashboards, in Grafana:**

![Grafana dashboards shipped with Tockmox](../assets/getting-started/grafana-dashboards.jpg)

**Alerts on your phone, through ntfy:**

![A Tockmox alert delivered through ntfy](../assets/monitoring/ntfy-alert-delivered.jpg)

## Home

For administrators, Home opens with one sentence built from the same parts as
Status: **Everything is running.** when every part is OK, or the worst part named
with what is wrong with it ("Forgejo has a problem: forgejo-backup application
(Synced · Degraded). Everything else is running."), with up to two chips that
open those parts on Status. When nothing can be checked, because a source is silent, there is one
sentence: **The console cannot check the platform right now.** Under it is the source's name, and a
link to **If something is down**. For the first 14 days of a built-in forge, when the
only open item is an off-site copy that was never set up, Home reads **Your
platform is up and running.** and lists that one item under it. While chat and the
model gateway run and no model is set up, that list starts with **a model for chat**,
which opens **AI > Models**, and the health pill opens Home. Status still
shows the warning, the alert still fires, and any other trouble brings the usual
sentence back at once. Under it, **the stack strip**: one cell per band,
bottom of the stack on the left, each with its state and how many of its parts
are OK, linking to that band on Status, and Argo CD at the end. Then your apps.
Members see the verdict for the platform and their apps, as before.

## Status: the stack

**Status** draws the platform as the stack it is. Your own applications are at
the top, what you provide (the cluster nodes, any inference nodes) at the
bottom, and the Tockmox layers in between, in the order Argo CD deploys them.
The page calls each of these bands an **area**. Argo CD runs down the side, because it reconciles every band.

Every signal the UI reads sits on exactly one **part**: an Argo CD application,
a firing alert, a scrape target that stopped answering, a node that is not
ready. So four signals about one failing backup make one part that needs a
look, and the counts on Status, on the health pill and in the page summary are
parts, not signals. A part's border and fill carry its worst state, always with
its shape and, in the drawer and the list, its word.

- **Open a part** to see what is wrong, what else was checked, which sources
  answered and when, and where to go next (its Argo CD application, its Grafana
  board, its runbook, which a part in trouble offers first, under **What to do**; a console that is not configured, or that you cannot
  open, is not offered). The drawer has its own address, `/status/<part>`, so
  you can link to it, and it works without JavaScript.
- **List** shows the same parts as a table, worst first. Each row says what is wrong
  in a sentence and gives one next step. The alert rule's name and Argo CD's own
  words are under **Details**. **Only problems** folds the OK parts in each band
  to a count.
- **Unplaced**, at the top when it holds anything, collects signals no part
  claims. Nothing is hidden for want of a rule.
- **A part reads Unknown, never OK, when nothing reports on it** or when the
  source it depends on did not answer. Without the Alertmanager heartbeat, for
  example, every part judged by its alerts reads Unknown.
- A band or part your install does not deploy (a layer you declined, Workflows
  off) is absent. While Argo CD cannot be read, every band shows, as Unknown.

Below the stack, open **What each source said** to see the answer of every source.

**Heartbeats are not alerts.** `Watchdog` (Prometheus to Alertmanager) and
`TockmoxHeartbeat` (the self-check to its off-cluster dead-man's switch) fire
all the time on purpose. The status page shows each as **Alive** and never as a
row in "Alerts firing", and neither counts toward the verdict.

### How a signal finds its part

The stack is data: `app/stack.yaml` in the UI image. In order:

1. **An Argo CD application** goes to the part whose `apps` pattern matches its
   name, else to the part that claims its Tockmox layer, else to its band's own
   layer part. Any other application is one of your apps: it gets a part of its
   own in **Site apps**, and an application whose name extends another's with a
   dash joins it (`forgejo-backup` under `forgejo`).
2. **An alert** goes to the part its `tockmox_component` label names, else to
   the part whose `alerts` pattern matches its name, else by its `namespace`
   (a site app claims the namespace it deploys to; each band claims its
   layers' namespaces), else to Unplaced.
3. **A scrape target** goes by its job pattern, then its namespace, else to
   Metrics.
4. **Nodes** and **inference nodes** go to their parts in Hosts.
5. **An application open to every signed-in user** goes to **Open
   applications** in the Identity band.

To place an alert from your own rules, give it the label
`tockmox_component: <part>`; the part names are the `id` values in
`app/stack.yaml` (a site app's part is `site-<name>`).

### Open applications

The **Open applications** part, in the Identity band, names each Authentik
application that any signed-in user can open because no group or user binding
restricts it. The list comes from the identity layer: its
`tockmox-open-applications` CronJob reads Authentik's database and writes the
list to one ConfigMap, `tockmox-identity-open-applications` in the identity
namespace, which the UI reads with the one `get` its Role allows. Each
application is a warning, unless the site declared it open on purpose in the
identity layer's `sso.access.everyone`; a declared one does not warn. The part
reads **Unknown** with the reason when the ConfigMap is missing, has not been
written yet, cannot be read, or holds a list older than
`config.sources.openApplications.staleSeconds` (an hour by default).

The source is on when the identity capability is on. To switch it off, and
remove the part:

```yaml
# site/values/ai.yaml
tockmoxUi:
  config:
    sources:
      openApplications:
        enabled: false
```

How to bind an application, and the identity layer's side, are in
[identity](identity.md#applications-open-to-every-signed-in-user).

### Extending it for your site

Add `stack:` to the UI's configuration (`tockmoxUi.config.stack` in the AI
layer's values). Parts added to an existing band by its `id` join it, and one
with an existing part's `id` replaces it; a new band goes under Site apps.

```yaml
tockmoxUi:
  config:
    stack:
      bands:
        - id: platform
          parts:
            - id: dns
              name: DNS
              alerts: ["CoreDNS*"]
              runbook: operations/troubleshooting.md
        - id: addons
          name: Add-ons
          sub: installed on their own
          parts:
            - id: backup-target
              name: Off-site backups
              alerts: ["OffsiteBackup*"]
              namespaces: [offsite-backup]
```

A part takes `id`, `name`, `apps`, `alerts`, `namespaces`, `jobs` (patterns,
matched with `*` and `?`), `layer`, `source` (`nodes`, `inference_nodes`,
`prometheus` or `apps`), `when` (`[layer, kind, name regex]`, to show the part
only when that layer deploys that workload), `goto` (`app`: a console id from
`apps`; `grafana`: a board UID), `runbook` (a page under `docs/`, with a `#section` if you like) and `about`.
A malformed `stack:` stops the UI at start with the reason, rather than on the
first visit to Status.

## Set it up

The rest of this page is for whoever runs the installation: which image runs,
how to turn the console off or set it up by hand, and how to let it take action.

The Tockmox UI is the admin console for [inference nodes](inference-nodes.md)
and [model lifecycle](model-lifecycle.md). It shows each node's health, imports
an existing gateway's routes, proposes and promotes models, and generates the
values change for each of those. **It never changes anything itself.** A change
Git owns ends in YAML that an admin commits or, on a site whose forge is built in,
in a change opened for an administrator to approve; the few runtime actions (a
silence, a job run now, a restart, a test alert) go to a separate service that
holds the credentials ([Taking action](#taking-action)).

> **On by default since 0.9.0, and no longer experimental.** The `tockmoxUi`
> values keys are provisional: they may still move, and a release that moves
> one names it in its release notes. The parts this page marks experimental
> (actions from the console, the identity actions, Platform Management, feature
> pages) keep that label and their own defaults.

## The image

A fresh install runs the image the project publishes for its release:
`ghcr.io/tockmox/tockmox-ui:<version>`, the chart's version (0.9.0 runs
`ghcr.io/tockmox/tockmox-ui:0.9.0`). It is built by the repository's own
workflow from `tockmox-ui/Dockerfile` at the signed release tag, for
`linux/amd64` and `linux/arm64`, minutes after that version's GitHub Release is
published, with a signed build provenance beside it. To check it before you run
it:

```text
gh attestation verify oci://ghcr.io/tockmox/tockmox-ui:0.9.0 --repo tockmox/tockmox \
  --signer-workflow tockmox/tockmox/.github/workflows/ui-image.yaml
```

It checks the image the tag names at that moment. The chart pulls by tag, so to
run exactly what you checked, set `tockmoxUi.image` to the same image by digest:
`ghcr.io/tockmox/tockmox-ui@sha256:...`.

**Where its source is.** Some packages in the image are under the GPL, the LGPL
or the MPL. Their full source, and the Python interpreter's, is on the same
version's [GitHub Release](https://github.com/tockmox/tockmox/releases) as
`tockmox-ui-<version>-sources.tar`, with a manifest that lists every package.
The image's labels and the Release notes name it too, a release candidate's
included. It stays available for as long as the image does.

With `global.imageRegistry` set, the chart pulls it through your mirror, like
every other image it names (`<your-registry>/ghcr.io/tockmox/tockmox-ui:0.9.0`);
mirror it there first ([airgap](../deployment/airgap.md)). A release candidate
has its own image, `ghcr.io/tockmox/tockmox-ui:0.9.0-rcN`: name it in
`tockmoxUi.image` when you install a candidate.

### Run your own build instead

`tockmoxUi.image`, when set, is used exactly as written, so a site that builds
its own image names it there. The source is the `tockmox-ui/` directory of this
repository, at the same tag as the charts you deploy. The build runs from the
repository root, because the image carries that tag's `CHANGELOG.md` as the
release notes it shows. From a checkout of the tag, with your registry in place
of `registry.example.com`:

```text
docker build -f tockmox-ui/Dockerfile -t registry.example.com/tockmox/tockmox-ui:0.9.0 .
docker push registry.example.com/tockmox/tockmox-ui:0.9.0
```

Tag the image with the Tockmox version it was built from, so the image and the
charts move together and the running version the UI reports is the one you
deployed. Any OCI builder that reads a Dockerfile works (`podman build`,
`buildah bud`, a CI job in your own forge); nothing in the build reaches a
Tockmox service. The build does fetch the Python packages pinned in
`tockmox-ui/requirements.txt` from your package index, so a dark site needs a
mirror of that index or an image built on a connected machine and carried in.
That file is a lockfile compiled from `tockmox-ui/requirements.in` with a hash
for every package file, and the build installs it with `--require-hashes`: a
mirror has to serve the same files PyPI does, because pip refuses any file whose
hash the lockfile does not list.

The image is built on `python:3.15-alpine`, pinned by digest in the Dockerfile. It was `python:3.12-slim` until
0.8.0-rc1, and that base scanned 44 High findings in Debian packages with no fix
available, so a registry that refuses images with High findings (Harbor's
"prevent vulnerable images") refused it. The image carries no pip either: pip
vendors its own urllib3, msgpack and setuptools, and on the first 0.8.0-rc1
build those scanned 4 High that pip's copies had not caught up with, so the
Dockerfile removes pip once the requirements are installed (the UI installs
nothing at run time) and applies the base's pending Alpine fixes. Scan what you
build; the findings move with the base image and the day you build, not with
Tockmox.

The image runs as user 65534 with a read-only root filesystem. The Dockerfile
makes the copied tree world-readable, so a checkout with tight file modes still
produces an image that can read its own code.

The model watcher runs in this same image unless you name another in
`modelLifecycle.watch.image`.

Scan what you run, published or built: the findings move with the base image
and the day it was built.

## Turn it off, or set it up by hand

The UI is on by default. To turn it off, set this in the AI layer's values
(`site/values/ai.yaml`), and turn off `sso.apps.tockmoxUi` in the identity
layer's values if the installer turned it on:

```yaml
tockmoxUi:
  enabled: false
```

A site made by `tockmox-install.sh` 0.9.0 or later has the rest already: the
installer writes the UI's sign-in (`config.oidc`, below) into `ai.yaml`, turns
on its registration in `identity.yaml`, and `bootstrap-secrets` mints its two
Secrets. A site made before 0.9.0, or by hand, sets it like this:

```yaml
tockmoxUi:
  config:
    site: {name: My Tockmox, domain: int.example.com}
    oidc:
      issuer: https://auth.int.example.com/application/o/tockmox-ui
      clientId: tockmox-ui
      redirectUrl: https://tockmox.int.example.com/auth/callback
```

`config` is the UI's own configuration (site, roles, the console tiles, OIDC,
features). The chart fills in the rest: the Prometheus and Alertmanager
addresses, the paths it mounts the secrets at, and the `inferenceNodes` and
`modelLifecycle` blocks, so the UI reads the same values the gateway renders
from.

The UI needs two Secrets in the AI namespace:

| Secret | Key | What |
|---|---|---|
| `tockmox-ui-session` | `secret` | 32 characters or more; signs the session cookie |
| `tockmox-sso-tockmox-ui` | `client-secret` | the OIDC client secret, when `config.oidc.issuer` is set |

The names can be changed under `tockmoxUi.secrets`. Mint both from your site
repository, sealed, with
`tools/mint-secrets.sh --context <yours> --only tockmoxui` (a full run mints
them by default since 0.9.0, as `--with-tockmox-ui` did before it;
`--without-tockmox-ui` skips them). It writes `secrets/tockmox-ui-session.sealed.yaml`
and `secrets/sso-tockmox-ui.sealed.yaml`; commit them with the values change.

### Register the UI with Authentik

Since 0.9.0 the identity layer can register the UI itself, and a site the
0.9.0 installer made has it on. In the chart it stays **off by default**,
because its blueprint reads the client secret from a Secret an
install minted before 0.9.0 does not have, and a blueprint that cannot resolve
its secret stops discovery for every other blueprint too
([identity, the greenfield rule](identity.md#the-greenfield-rule-for-blueprints)).
Turn it on in two steps, in this order:

1. The identity layer needs the client secret in its own namespace, as
   `TOCKMOX_UI_CLIENT_SECRET` in a Secret named `tockmox-sso-tockmox-ui` in the
   Authentik namespace. A fresh `tools/mint-secrets.sh` run writes
   it (`secrets/sso-tockmox-ui-authentik.sealed.yaml`) with the same value as
   the UI's own. If you minted the UI's Secret before 0.9.0, the script refuses
   to mint one half of the pair; seal the Authentik half from the value you
   already have instead:

   ```bash
   kubectl --context <yours> -n tockmox-ai get secret tockmox-sso-tockmox-ui \
     -o jsonpath='{.data.client-secret}' | base64 -d > /tmp/ui-client-secret
   kubectl create secret generic tockmox-sso-tockmox-ui -n tockmox-authentik \
     --from-file=TOCKMOX_UI_CLIENT_SECRET=/tmp/ui-client-secret \
     --dry-run=client -o yaml | kubeseal --context <yours> -o yaml \
     > secrets/sso-tockmox-ui-authentik.sealed.yaml
   rm -f /tmp/ui-client-secret
   ```

   Commit it and let it sync before step 2.
2. Set `sso.apps.tockmoxUi.enabled: true` in the identity layer's values (and
   `sso.apps.tockmoxUi.host` if you moved the UI off `tockmox.<internalDomain>`).
   The blueprint registers everything in the table below, including the
   `default-invalidation-flow` and the post-logout redirect URI, and binds the
   application to the admin group (`access: users` opens it to both groups).

To register it by hand instead (an install that keeps the identity layer at an
older release, say), follow
[adding an application](adding-an-application.md#5-single-sign-on) with these
values:

| Field | Value |
|---|---|
| Provider type | OAuth2/OpenID, confidential client |
| Client ID | `tockmox-ui` (the `config.oidc.clientId` above) |
| Client secret | the `client-secret` of `tockmox-sso-tockmox-ui`, read back once it is in the cluster: `kubectl --context <yours> -n tockmox-ai get secret tockmox-sso-tockmox-ui -o jsonpath='{.data.client-secret}' \| base64 -d` |
| Redirect URI | `https://tockmox.<internalDomain>/auth/callback` (strict), the `config.oidc.redirectUrl` above |
| Grant types | `authorization_code` and `refresh_token` |
| Scopes | `openid`, `email`, `profile` |
| Icon | `https://auth.<internalDomain>/tockmox/logos/tockmox-medallion.svg`, the logo the blueprint sets. An identity layer older than 0.9.0 does not serve that file; use `tockmox-favicon.svg` there |
| Application slug | `tockmox-ui`, so the issuer is `https://auth.<internalDomain>/application/o/tockmox-ui/` |
| Binding | the admin group (`tockmox-admins`), unless users are meant to see it |
| Invalidation flow | `default-invalidation-flow`, so **Sign out** ends the Authentik session too |
| Post-logout redirect URI | `https://tockmox.<internalDomain>/` (strict, type **Logout**), the same string as `config.oidc.postLogoutRedirectUrl`, so Sign out lands back on the UI's sign-in |

**Sign out ends the Authentik session only with the right invalidation flow.**
Sign out sends the browser to the issuer's `end_session_endpoint`. What that
ends is the provider's invalidation flow: `default-invalidation-flow` ends the
Authentik session and signs the user out of every application (Authentik
2025.10 and later); `default-provider-invalidation-flow`, the default for a new
provider, ends only this application's, and the next visit signs straight back
in. To keep Sign out local, set `config.oidc.endSession: false`.

**Coming back to the UI after Sign out.** Set `config.oidc.postLogoutRedirectUrl`
to the UI's address and register the same string with the provider as a
redirect URI of type **Logout** (in a blueprint, a `redirect_uris` entry with
`redirect_uri_type: logout`). Sign out then ends the Authentik session and
returns the browser to the UI, which starts a fresh sign-in. The match is exact:
`https://tockmox.<internalDomain>/` and `https://tockmox.<internalDomain>` are
different strings, and the UI sends the value exactly as written. Authentik
honours a post-logout address only with an `id_token_hint`, so the UI keeps the
ID token from sign-in in its own cookie for that one purpose; a session that
predates the upgrade has none, and its first Sign out lands on Authentik's page
instead. Set the value only once the URI is registered: an unregistered one
makes Authentik refuse the logout, and the Authentik session survives. Unset,
Sign out ends on Authentik's own sign-in page. If the issuer cannot be reached,
Sign out still ends the UI's session and logs that it could not end Authentik's.

**Set the grant types explicitly.** A provider registered through the ORM or API
with the other fields filled and `Grant types` left empty accepts nothing, and
every sign-in ends at Authentik with `invalid_request: The request is otherwise
malformed`. Nothing in that message names the cause; Authentik's server log says
`Invalid grant_type for provider: authorization_code`. If you see that error,
the provider's grant types are empty (measured on a lab install, 2026-10-09).

The UI gives the admin role to members of `tockmox-admins`
(`config.roles.adminGroup` changes it).

### Trusting the Tockmox CA

The UI does its OIDC token exchange itself, from inside its pod, so with
`global.certIssuer` set (the default, `tockmox-ca`) it must trust the CA that
signed `auth.<internalDomain>`. The chart does that the way it does for Open
WebUI: a `tockmox-trust-bundle` initContainer, on the UI's own image, writes that
image's public roots plus the CA from the UI's own certificate Secret
(`tockmox-ui-tls`), and `SSL_CERT_FILE` and `REQUESTS_CA_BUNDLE` point at the
result. Public HTTPS (the update feed, the watcher's sources) keeps working,
because the bundle is the image's store with the CA added, not the CA alone.
With `certIssuer` set the initContainer waits up to five minutes for
cert-manager to issue the certificate, then exits so kubelet retries. Without
it, every sign-in answered 503, "The identity provider did not answer" (0.8.0
lab rehearsal).

### When sign-in is unavailable

`/login` answers 503 "Sign-in is unavailable ... The identity provider did not
answer" when the UI cannot fetch the issuer's discovery document. The pod log
says why, on a line like:

```
WARNING:     tockmox_ui sign-in discovery failed: ConnectError: [Errno 111] Connection refused
```

`kubectl -n <ai namespace> logs deploy/tockmox-ui | grep sign-in` finds it, and
`TockmoxUISignInFailing` fires about six minutes after the first failure. The
alert goes pending at the first rule evaluation that sees the failed attempt,
which is at most 90 seconds away (the chart scrapes every 30 seconds and
evaluates the rule every minute), and it fires once it has been pending for its
`for: 5m`, so never later than 6 minutes 30 seconds. Measured on a 0.8.1 lab
install on 2026-10-20: pending 58 seconds after the first failed sign-in,
firing 5 minutes 58 seconds after it. Your notification arrives after that, by
whatever grouping delay your Alertmanager route sets.

**Connection refused, with the issuer behind a LoadBalancer address.** The
policy admits Traefik's *pods*. If the issuer's hostname resolves to the
LoadBalancer address in front of Traefik (a VIP from MetalLB, kube-vip or
k3s's servicelb), the connection leaves the pod addressed to that VIP, and the
NetworkPolicy is evaluated against the VIP, before it is translated to a
Traefik pod. A pod-selector rule never matches it. Allow the address itself
(homelab, 2026-10-11; Open WebUI hit the same thing on the same cluster):

```yaml
tockmoxUi:
  networkPolicy:
    extraEgress:
      - to:
          - ipBlock: {cidr: 10.0.0.50/32}   # the address the issuer's name resolves to
        ports:
          - {protocol: TCP, port: 443}
```

A CoreDNS override that points the issuer's name at Traefik's ClusterIP Service
avoids the VIP instead, and is the better fix where the cluster's DNS is yours
to change.

**Certificate verify failed.** The trust bundle above. The log line names
`CERTIFICATE_VERIFY_FAILED`.

## The update check

Off by default: with `config.updateCheck.enabled` unset the UI makes no request
outside your cluster. On, it reads one signed file about once a day, compares
the newest stable release in it with the running one, and shows the result on
the version page and in the footer. It sends nothing about your site.

```yaml
tockmoxUi:
  config:
    updateCheck:
      enabled: true
      feedUrl: https://<where the feed is published>/releases.json
      # publicKeys: the chart pins the project's two feed keys (SECURITY.md,
      # "Release feed keys"). Set it only for a feed you sign yourself; it
      # replaces them.
```

The feed is `{"schema": 1, "expires": <unix seconds>, "releases": [{"version",
"date", "notes", "notesUrl", "minUpgradeFrom", "breaking": [...], "security"}]}`
and `releases.json.sig` beside it is a base64 Ed25519 signature over the exact
bytes. A feed that does not verify, has expired, or has another shape
contributes nothing to the page. **The project does not publish a feed yet**;
until it does, the check is for a feed you sign yourself.

**A feed from a ConfigMap**, for an air-gapped site or a test: put
`releases.json` and `releases.json.sig` in a ConfigMap in the AI namespace, set
`tockmoxUi.updateFeed.configMap` to its name and `feedUrl` to
`file:///feed/releases.json`. The NetworkPolicy then opens no HTTPS at all.

## Taking action

> **Experimental, new in 0.9.0.** Each kind is switched by
> `tockmoxUi.actions.<kind>.enabled`.

Where something is wrong you can act from the page that shows it. A part's
drawer on Status gains **Actions**; Help gains **Send a test alert to your
phone**. Every action opens a confirm panel that names the target, what will
happen and how to undo it, and lands in **Platform › Activity**. Turning something on
or off opens a shorter one, with those facts under **Details**.

| Kind | What it does | On by default |
|---|---|---|
| `silence` | Silences a part's firing alerts for 1 hour, 4 hours, 24 hours or 7 days, with a reason; **Expire** ends it early. The alerts stay on Status, marked "Silenced by *name* until *time*": a silence stops the phone, not the problem | yes, with observability |
| `runJob` | Runs one Job now from an allowlisted CronJob, as its schedule would | yes: the AI layer's restore drill, model watcher, health watch, eval scheduler and console key check |
| `restart` | A rollout restart of an allowlisted Deployment or StatefulSet | yes: the model gateway, the chat console and this UI |
| `testAlert` | One warning, `TockmoxTestAlert`, down the same path as every other alert; it resolves after five minutes | yes, with observability |
| `argocd` | Refresh or sync an Argo CD application | no: needs your Argo CD account (below) |
| `identity` | On **Platform › Identity**: a recovery link for anyone who is not an administrator, and adding to or removing from the user group | no: needs the identity layer's service account ([identity, "From the console"](identity.md#from-the-console)) |
| `changes` | On **Platform › Changes**: approve and apply, or decline, a change waiting on the built-in site forge, as your own forge identity; revert an applied one by opening the opposite change; either page says so when that turns single sign-on, backups or network isolation off. On the models and inference-node pages, **Review and save** beside **Download it**; on **Platform › Identity**, **Make an administrator** (`sso.adminUsers`); on **Platform › Settings**, **Turn on** and **Turn off** (`capabilities.<name>.enabled` in `global.yaml`; never single sign-on, backups or network isolation off); on **Platform › Updates**, **Open the upgrade as a change** (every layer's `targetRevision`, with the preflight in the description); Platform Management's own **Turn on** and **Turn off** under **Console features**, and **Give to a role** for scheduled work with no owner (`ai.yaml`). **Save** on these pages is the approval; an upgrade and a revert wait on Platform › Changes | yes, on a built-in-forge site (`global.siteForge: built-in`), with the two Secrets `bootstrap-forge` writes ([site forge, "Approving in the console"](site-forge.md#approving-in-the-console)) |

Off means absent: a kind that is off has no button, and the service refuses it.
The alerts that prove the alert path works (`Watchdog`, `TockmoxHeartbeat`,
`TockmoxSelfCheckStale`, and `InfoInhibitor`) are never silenced. A silence names
alerts by name and namespace, so it also quiets the same alert in that namespace
on another part; the confirm panel says so.

**How it works.** The UI stays write-free. Confirming an action sends your
browser through the identity provider with an OIDC nonce made from the action
itself, so the ID token that comes back authorizes that one action and no
other. The UI hands the action and the token to a separate Deployment,
`tockmox-actions`, which checks the token itself: the issuer's signature, the
UI's client as audience, issued in the last ten minutes, your membership of the
admin group, and the nonce. With a live sign-in the round trip is a redirect you
do not see. **Sync, restart, the identity and the change actions ask you to sign in again**
when your last sign-in was more than five minutes ago (`max_age`). Each action carries an idempotency
key, so a double click or a replayed confirmation does nothing twice. With the
identity provider down nobody can sign in, so no action runs; the way in then is
`kubectl` from an admin machine ([recovery](../operations/troubleshooting.md)).

**One thing stays trusted.** A compromised `tockmox-actions` pod could run a pod
of its choice in an allowlisted namespace. Keep the run-now allowlist to
namespaces you would trust with that
([what it holds](tockmox-ui-reference.md#what-tockmox-actions-holds)).

**Adding your own.** Name the namespace (it must exist: a Role is rendered
there) and, so the button appears on the right part, the part's id:

```yaml
tockmoxUi:
  actions:
    runJob:
      allow:
        - { namespace: forgejo, name: forgejo-backup, part: forgejo }
    restart:
      allow:
        - { namespace: tockmox-monitoring, kind: Deployment, name: tockmox-observability-grafana, part: dashboards }
```

An entry without `part` appears on the parts that list its namespace.

**Argo CD refresh and sync** need an Argo CD local account that may get and
sync applications and nothing else, so a sync can never change an Application's
source. Create it in Argo CD (`accounts.tockmox-actions: apiKey` in
`argocd-cm`, and in `argocd-rbac-cm`
`p, role:tockmox-actions, applications, get, */*, allow` and
`p, role:tockmox-actions, applications, sync, */*, allow` with
`g, tockmox-actions, role:tockmox-actions`), generate its token
(`argocd account generate-token --account tockmox-actions`), store it in a
Secret in the AI namespace with the key `token`, and set:

```yaml
tockmoxUi:
  actions:
    argocd:
      enabled: true
      url: https://argocd-server.argocd.svc
      tokenSecret: tockmox-actions-argocd
```

The render fails with the reason when `enabled` is set without both.

**Use the https URL.** A stock `argocd-server` serves TLS and answers a plain
`http://` request with a 307 redirect to `https://`. The console does not follow
redirects (it sends the account's token, and a redirect would hide a wrong URL
behind a success), so with an `http://` URL against a stock Argo CD, **Refresh**
and **Sync** report "did not happen (307)". The chart leaves `url` empty: it is
yours to set, and `https://argocd-server.argocd.svc` is the one that works
against a stock install.

**The certificate it must chain to.** The console verifies Argo CD's
certificate against its trust bundle: the public roots in the UI's image plus
the Tockmox CA (see "Trusting the Tockmox CA" above). That bundle is the only
place the console looks, and the certificate Argo CD generates for itself
chains to neither, so the first https call fails with "certificate verify
failed". Give `argocd-server` a certificate for `argocd-server.argocd.svc`
issued by the Tockmox CA (a cert-manager Certificate whose Secret is
`argocd-server-tls` in the `argocd` namespace, which `argocd-server` reads
when it starts), restart `argocd-server`, and the console trusts it with no
further setting. A certificate from any other CA is trusted only if that CA is
in the bundle.

**The alternative: plain http inside the cluster.** Set `server.insecure` in
the `argocd-cmd-params-cm` ConfigMap in the `argocd` namespace, restart
`argocd-server` (it reads the ConfigMap at start, so the change does nothing
until it restarts), and the `http://argocd-server.argocd.svc` URL works:

```bash
kubectl -n argocd patch configmap argocd-cmd-params-cm --type merge -p '{"data":{"server.insecure":"true"}}'
kubectl -n argocd rollout restart deployment argocd-server
```

The trade-off is that the hop from the console to Argo CD is then plaintext, and
the account's bearer token crosses the pod network unencrypted. It stays inside
the cluster, but anything that can read that traffic can read the token, and
the token can sync every application the account may get. The setting is for
the whole `argocd-server`, not for the console: an Ingress or other client
that reaches Argo CD over https must be changed to match, because the server
then speaks plain http on its one port. Prefer the https URL and a certificate
the console trusts; use this where issuing that certificate is not an option.

**The record.** Every attempt, refused ones too, is one JSON line on the
service's log, which Loki keeps:

```text
{"action":"silence","detail":"until 2026-10-31T21:42:00.000Z","event":"tockmox.action","key":"…","ref":["…"],"result":"done","sub":"…","target":{…},"who":"admin"}
```

Find them in Grafana's Explore with
`{namespace="tockmox-ai", container="actions"} |= "tockmox.action"`.

## The status API (provisional)

`GET /api/v1/status` answers what the home and status pages show, as JSON, for
a script or a dashboard that wants the platform verdict without scraping a page.
It is **provisional**: its shape is declared here and may change in a minor
release, named in the release notes. It is the first and only route of a core
read-only API the Admin UI reads from (ruled 2026-10-03, surfaces council); a
later release gives it a separate deployable and its own values keys.

**Who can call it:** a signed-in platform administrator (a member of
`config.roles.adminGroup`), with the same session cookie the pages use. There
is no token, no API key and no other credential. Anonymous answers 401, a
signed-in user outside the admin group 403, both as JSON, neither as a redirect
to the sign-in page. To call it from a script, sign in once in a browser and
reuse that session cookie; the cookie is `HttpOnly`, `SameSite=Lax` and bound to
the UI's host.

**There is no write verb.** `POST`, `PUT`, `PATCH` and `DELETE` on anything
under `/api/` answer 405 with `Allow: GET, HEAD`, whoever asks and before any
sign-in check. The UI holds no git credential and no write authority on the
cluster, so there is nothing a write could reach.

**Absence is not green.** The API reads the same sources, through the same
short cache, as the pages, and keeps their rule: a source that did not answer
this time reads `unknown` with its reason, and the list it would have filled
(`applications`, `nodes`, `alerts`, `inferenceNodes`) is `null`, never `[]`.
Argo CD Application CRs keep their last sync and health when the application
controller stops (found in the lab, 2026-10-05), so every application must carry
a `status.reconciledAt` newer than `sources.kubernetes.argocdStaleSeconds`
(default 600) or its `state` is `unknown` whatever its `sync` and `health` say,
and `version.state` is `unknown` while any Tockmox layer is stale.

**Keep `argocdStaleSeconds` above Argo CD's own refresh period, or a healthy
install warns.** `reconciledAt` moves only when Argo CD reconciles an
application, which is every `timeout.reconciliation` (120s in the `argo-cd`
chart 10.1.x, plus up to `timeout.reconciliation.jitter`, 60s, so up to three
minutes between two moves). A threshold below that reads a healthy application
as stale between refreshes: the lab warned "N applications not reconciled" at
60, and at 150 one layer still read stale once. The default, 600, clears the
chart's defaults several times over. If you raise `timeout.reconciliation`
(`kubectl -n argocd get cm argocd-cm -o jsonpath='{.data.timeout\.reconciliation}'`
prints it), raise this with it.

The response, schema `tockmox-status/1`:

| Field | Type | What |
|---|---|---|
| `schema` | string | `tockmox-status/1`; a breaking change to this shape bumps the number |
| `provisional` | boolean | `true` until the API is promoted |
| `generatedAt` | string | when this answer was built, RFC 3339 UTC |
| `ui.version` | string | the UI's own version |
| `verdict` | string | `ok`, `warning`, `critical` or `unknown`: critical beats unknown beats warning beats ok, and `ok` needs every source to have answered healthy |
| `sources` | object | one entry per source the verdict is made of (`apps`, `nodes`, `prometheus`, `alertmanager`, `inference_nodes` when nodes are configured, and `open_applications` when that source is on), each `{name, state, reason, fetchedAt, lastOkAt}`; `fetchedAt` is `null` when the source did not answer this time |
| `applications` | array or `null` | every Argo CD Application in the Argo CD namespace, each `{name, tockmoxLayer, repo, revision, sync, health, reconciledAt, state, reason}`; `state` applies the staleness rule above, then `Degraded` or `Missing` is `critical`, `OutOfSync`, `Progressing` or `Suspended` is `warning`, `Synced` and `Healthy` is `ok` |
| `version` | object | the running Tockmox version as the version page derives it: `state` is `single` (with `version`), `mixed` (with `revisions`), `floating` (with `ref`) or `unknown` (with `reason`) |
| `nodes` | array or `null` | Kubernetes nodes, each `{name, ready, version}` |
| `alerts` | array or `null` | the alerts firing in Alertmanager, heartbeat included, each `{name, severity, namespace, summary, startsAt}`; an empty list without the heartbeat makes `sources.alertmanager` `unknown` |
| `inferenceNodes` | array or `null` | with `inferenceNodes.nodes` set, each node's `{id, state, reason, checks: [{what, state, reason}], memory}` as the nodes page reads them from Prometheus; `null` when none is configured |
| `capabilities` | array | added in 0.8.0-rc2: each capability's `{key, configured, deployed, agree, evidence}` as the [Settings page](tockmox-ui-reference.md#the-settings-page) shows it; `configured` is `on`, `off` or `null`, `deployed` is `on`, `off` or `unknown` |

Every `state` is one of `ok`, `warning`, `critical`, `unknown`. A healthy
single-node install answers, cut down:

```text
{"schema": "tockmox-status/1", "provisional": true, "generatedAt": "2026-10-08T21:14:03Z",
 "ui": {"version": "0.0.1-proto"}, "verdict": "ok",
 "sources": {"apps": {"name": "Argo CD applications", "state": "ok", "reason": "4 synced and healthy",
                      "fetchedAt": "2026-10-08T21:14:03Z", "lastOkAt": "2026-10-08T21:14:03Z"}, ...},
 "applications": [{"name": "tockmox-ai", "tockmoxLayer": true, "repo": "https://github.com/tockmox/tockmox",
                   "revision": "v0.9.0", "sync": "Synced", "health": "Healthy",
                   "reconciledAt": "2026-10-08T21:13:41Z", "state": "ok", "reason": ""}, ...],
 "version": {"state": "single", "version": "v0.9.0"},
 "nodes": [{"name": "node-1", "ready": "Ready", "version": "v1.36.5+k3s1"}],
 "alerts": [{"name": "Watchdog", "severity": "none", "namespace": "", "summary": "", "startsAt": "..."}],
 "inferenceNodes": null}
```

A stopped Argo CD controller answers the same `sync` and `health` for every
application, with `state: "unknown"`, `sources.apps.reason` saying it has
stopped reconciling, `verdict: "unknown"` and no `version.version`. That case is
held by `tockmox-ui/tests/test_status_api.py`, which also proves the 401, the
403 and the 405s. The API has not yet been called on a lab install.

## Upgrading

The UI keeps no state of its own: no database, nothing written in the pod, and a
session is a signed cookie. The one record actions keep lives in a ConfigMap
`tockmox-actions` writes. What survives an upgrade is yours and is not touched
by it:

| State | Where | On upgrade |
|---|---|---|
| the session signing key | Secret `tockmox-ui-session` (or `tockmoxUi.secrets.session`) | kept; signed-in users stay signed in. Rotate it to sign everyone out |
| the OIDC client secret | Secret `tockmox-sso-tockmox-ui` (or `tockmoxUi.secrets.oidcClient`) | kept |
| the UI's configuration | `tockmoxUi.config` in your site values, rendered into a ConfigMap | re-rendered from your values; a change restarts the pod |
| the watcher's report | volume `tockmox-model-watch-report`, when `modelLifecycle.watch.enabled` | kept while the watcher stays enabled; it is re-derived on the watcher's next run if lost |
| the actions record | ConfigMap `tockmox-actions-activity`, which `tockmox-actions` creates (Argo CD does not track it) | kept; the last 300 actions, and their idempotency keys |

So an upgrade of the UI is: build the image from the new tag, push it, and set
`tockmoxUi.image` to it in the same commit that moves the charts' revision. The
chart does not pin or check the image tag, so a UI built from an older tag keeps
running against newer charts until you change it, and reports the older
version. Rolling back is the same commit reverted.

One exception: charts from 0.8.0-rc1 on scrape the UI's metrics port, which an
image built from an earlier revision does not open, so with an older image
`TockmoxUIUnreachable` fires after ten minutes. Rebuild the image with the
charts.

Turning the watcher off keeps its report volume, and turning it on again goes on
from the same report. To start from an empty one, delete the claim
`tockmox-model-watch-report` while the watcher is off.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
