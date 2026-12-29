---
okf_version: "0.2"
type: Reference
title: "Identity and access"
description: "How single sign-on is wired: the two groups every app maps and binds, what needs a restart, break-glass, and what the blueprint gates do and do not prove."
tags: [identity, sso, oidc, authentik, rbac, groups, blueprints, dns]
status: stable
generated:
  by: hand
  at: 2026-10-27
tockmox:
  classification: public
  audience: [operator]
---

# Identity and access

**This is a reference page.** It states how single sign-on is wired, what you
administer day to day, and the two places where the behaviour surprises people.
The one procedure it touches ... restarting the consoles after an SSO change
... lives in [day-2](../operations/day-2.md) and is linked from here rather
than repeated.

## The shape

Single sign-on across the shipped consoles, backed by Authentik, with OIDC as
the protocol. The identity layer ships the wiring as blueprints; you supply the
client secrets (see [secrets](secrets.md)).

![Identity and trust. Your browser runs on a machine whose trust store holds the Tockmox private CA, and reaches the consoles over HTTPS through the Traefik ingress. Authentik is the OIDC provider for Grafana, Open WebUI, Argo Workflows and the Tockmox console; the groups tockmox-admins and tockmox-users decide who reaches each console and in which role, and a user in neither group is refused by Authentik. Each console exchanges the token from inside its own container, so it needs the CA in the cluster too. Prometheus, Alertmanager, Longhorn and the Traefik dashboard can be put behind Authentik's forward-auth, off by default. Those three keep a local break-glass login outside the group model. Forgejo, the built-in forge, is opt-in and signs in through Authentik when installed; ntfy is a portal link with no single sign-on.](../diagrams/rendered/identity-flow.svg)

**Text equivalent.** You reach the ingress over HTTPS from a machine that trusts the Tockmox CA ([TLS and trust](tls-and-trust.md)), and the ingress sends you to Authentik.
Authentik is the OIDC provider for four consoles: Grafana, Open WebUI,
Argo Workflows and [the Tockmox console](tockmox-ui.md), which the installer connects. Forgejo is the built-in forge, drawn dashed because it is
opt-in (`site.forge: built-in`): when the installer's `bootstrap-forge` step runs,
it signs in through Authentik too, with the admin group as its approvers. ntfy has a tile on the portal too, but only as a link: it
has no OIDC, so Authentik signs nobody in to it
([below](#tiles-for-consoles-that-have-no-sso)). The two groups decide who reaches each
console ([below](#two-groups-drive-every-role-mapping)), consoles with no sign-in of
their own can sit behind [forward-auth](#consoles-behind-forward-auth), and each of
the first three consoles keeps a [break-glass](#break-glass-deliberately) login.

## Two groups drive every role mapping

The blueprints create two Authentik groups. **Membership is the only thing you
manage**; each app maps the groups itself.

| Group | Grafana | Open WebUI | Argo Workflows |
|---|---|---|---|
| `tockmox-admins` | Admin | admin | `tockmox-argo-admin` ServiceAccount (full workflow control) |
| `tockmox-users` | Viewer | user | `tockmox-argo-viewer` ServiceAccount (read-only) |

**A login in neither group is refused by Authentik, before any console sees
it.** Every shipped application carries a policy binding to the group(s) named
by `sso.apps.<app>.access` in the identity layer's values (`users`, the shipped
default for all three: the user group and the admin group; or `admin`: the
admin group alone). Set a console to `admin` to hide it from users entirely.
The same `access` key sets who sees the link-only tiles under `sso.links`.
Changing it later works in both directions. Before 0.8.1, moving a console from
`users` to `admin` left the user-group binding an earlier sync had created, so
users kept access until someone deleted that binding by hand; 0.8.1 removes it
on the next sync.
Authentik then shows the application only to members and refuses the
authorization for anyone else ... the console never receives the login. The
role table above is what the consoles do *after* Authentik has let a member
through.

Until 2026-09-08 no binding existed, so Authentik authorized every
authenticated user for every application and the three consoles each did
something different with a user in neither group: Open WebUI refused, Grafana
let them in as Viewer, Argo gave them no ServiceAccount mapping. That shape is
still what `sso.access.enabled: false` renders. It exists so an operator who
has locked out the only administrator has a one-line way back, not as a
configuration to run; a site that sets it has chosen to let every account in
Authentik reach every console.

### The group is the authorisation, not a decoration on top of it

Open WebUI's refusal is worth spelling out, because "refused" and "signed in
with nothing" look the same to the person reporting it. The AI layer renders
`ENABLE_OAUTH_ROLE_MANAGEMENT=true`, `OAUTH_ROLES_CLAIM=groups`,
`OAUTH_ADMIN_ROLES` from `sso.adminGroup` and `OAUTH_ALLOWED_ROLES` from
`sso.adminGroup` and `sso.userGroup` together. An unlisted user is rejected at
the OIDC callback, before an account exists.

**Your group decides your role, except for the first Open WebUI account.**
From the second account on, the role is re-derived from the `groups` claim on
every sign-on. The first account is the exception, and it applies to SSO too.

### The first Open WebUI account is an administrator

*Corrected 2026-10-04.* This page used to say arrival order does not
matter for SSO. That was wrong. The 2026-08-18 check it rested on had a `tockmox-admins`
member sign in **second**, after a local account already held the admin slot, so
it never exercised an SSO login into an empty Open WebUI.

What Open WebUI 0.12.3 does (`backend/open_webui/utils/oauth.py`, `get_user_role`
and `handle_callback`; read 2026-10-11 at 0.12.0, the same outcome as 0.11.3; the
0.12.3 changes to that file touch only token refresh, checked 2026-10-17): when its user
table is empty, the arriving login skips the group mapping, is inserted with the
default role and promoted to `admin` straight after, and while that account is
the only one it is forced back to `admin` on every sign-in. Group mapping takes over once a
second account exists, and the first account's role is corrected on its own next
sign-in. Measured on a 0.7.1 greenfield (lab, 2026-10-04): a `tockmox-users`
member signing in first read `admin`, `admin`, then `user` after an administrator
had signed in.

**Since 0.8.0 the window is closed by default**. The AI layer's
`open-webui.extraEnvFrom` carries an optional `tockmox-openwebui-bootstrap-admin`
entry, and `tools/mint-secrets.sh` (so `tockmox-install.sh bootstrap-secrets`)
mints that Secret with a random password and the address
`bootstrap-admin@tockmox.invalid`, which no Authentik user can hold. Open WebUI
creates it as an administrator at startup while it has no accounts, so the first
SSO login arrives as the second account and its group decides its role. A site
upgraded from 0.7.x gets the entry but not the Secret, and needs neither: its
accounts already exist. For a fresh site minted before 0.8.0, run
`tools/mint-secrets.sh --only openwebui` before the AI layer's first sync.

Measured on a 0.8.0 greenfield (household-sso, lab, 2026-10-06): before any
sign-in the only account was `bootstrap-admin@tockmox.invalid`, role `admin`; a
`tockmox-users` member signing in first through Authentik read role `user`; a
restart of Open WebUI with both accounts present changed neither.

**A `user` sees no models until someone grants them.** Open WebUI 0.11 shows a
model to a non-administrator only through an access grant, and a model that
arrives from a connection has none. As an administrator, grant read on each
model to everyone. Measured through the API: `POST /api/v1/models/model/access/update`
with `{"id": "<model>", "access_grants": [{"principal_type": "user",
"principal_id": "*", "permission": "read"}]}`, after which the `user` saw the model
and a browser chat streamed. The admin interface's equivalent was not checked.
Whether the chart should do this for you is open.

Before 0.8.0, and on a site that sets its own `extraEnvFrom`, the two ways to
close the window:

1. **Sign in first, as a `tockmox-admins` member**, before you give anyone else
   the chat address ([getting started, step 5](../usage/getting-started.md#4-sign-in-to-the-chat-console--required)).
   Measured: administrator first, then a `tockmox-users` member, read `admin`,
   `user`, `user`.
2. **Let Open WebUI create a local administrator before anyone arrives.** Open
   WebUI creates `WEBUI_ADMIN_EMAIL` / `WEBUI_ADMIN_PASSWORD` / `WEBUI_ADMIN_NAME`
   as an administrator at startup, only when its user table is empty. Put them in
   a Secret in the AI namespace and add it to Open WebUI's `extraEnvFrom` in your
   site's AI values. The list replaces the shipped one, so restate the shipped
   entry with it:

   ```yaml
   # site/values/ai.yaml
   open-webui:
     extraEnvFrom:
       - secretRef:
           name: tockmox-ai-sso-env
           optional: true
       - secretRef:
           name: tockmox-openwebui-bootstrap-admin
           optional: true
       # keeps other people's chats closed to administrators
       - configMapRef:
           name: tockmox-ai-openwebui-env
           optional: true
   ```

   Create the Secret (as a SealedSecret in a GitOps site) **before** the AI layer
   first syncs. Measured on the 0.7.1 lab: with it in place, a `tockmox-users`
   member signing in first read `user`, `user`; an administrator then read
   `admin`. Two rules: give it an email **no Authentik user has**, because
   `sso.mergeAccountsByEmail` would otherwise merge that person's SSO login into
   the local administrator; and treat it as a break-glass account, since it
   signs in through the local form with a password. On an install that already
   has accounts it does nothing, because the window is already behind you.

**Accounts made with a console's own login form are invisible to Authentik** and
carry none of the roles a group grants. That form is the break-glass path below,
not a second way to add people.

**From 0.9.0, the chat console's own sign-up form is off while single sign-on is on.**
Authentik makes the accounts. Before, the form could open again when the console
restarted. Single sign-on, the local accounts you already have, and accounts an
administrator adds in the console all still work. To let people sign up in the
console itself, set this and then
[restart the console](../deployment/upgrade.md#admin-settings-changes-reset-on-every-restart-and-upgrade):

```yaml
# site/values/ai.yaml
openWebUI:
  localSignUp:
    enabled: true
```

**A site without Authentik** sets `sso.enabled: false`, and the form is then Open
WebUI's own again. If such a site left `sso.enabled` on, set it to `false`.

### What a chat administrator can see of other people's chats

From 0.9.0, the console no longer offers an administrator other people's chats, and
refuses the direct ways to open, search or export them. Before, it allowed them,
because that is how Open WebUI ships. **It is not a wall.** An administrator can
still give themselves access to a folder, or join a group, that chats are shared
with. They can open chats made by scheduled automations, and read rated
conversations, uploaded files, notes, canvases and saved memories. They can set a
person's password and sign in as them, or add a function, which can read
everything the console stores. They also see who uses which model, and how much.
Anyone who administers the cluster can read the console's database.

To let administrators open and export chats again, set this and then
[restart the console](../deployment/upgrade.md#admin-settings-changes-reset-on-every-restart-and-upgrade):

```yaml
# site/values/ai.yaml
openWebUI:
  adminChatAccess:
    enabled: true
```

Tell the people who use your chat console which of the two you chose.

## Applications open to every signed-in user

In Authentik an application with no policy binding is authorized for anyone
who can sign in: it shows on their dashboard and they can authorize to it. Its
`group` field is a launcher heading and grants nothing. Every application the
identity layer ships is bound (`tools/check-sso-bindings.sh` holds the shipped
set to that), but an application made by hand in Authentik's admin interface,
or by a site's own blueprint, can miss the binding.

So the identity layer lists them. A CronJob (`tockmox-open-applications`,
every ten minutes) reads Authentik's database and writes every application
with no enabled group or user binding to the ConfigMap
`tockmox-identity-open-applications` in the identity namespace. The console
reads it and shows it on **Status**, as the **Open applications** part of the
Identity band: one warning per application, named, and the part reads Unknown
when the list is missing or more than an hour old. On a new install the job
waits quietly for sign-in, for up to an hour. It does not depend on the
console's identity actions (`sso.consoleActions`). While Authentik is stopped
(`authentik.server.replicas: 0`) the job does not exist, and the last list stays.

To clear a warning, bind the application to a group: the blueprint entries
are in [adding an application](adding-an-application.md#5-single-sign-on).
When an application is meant for everyone, say so, and it stops warning:

```yaml
# site/values/identity.yaml
sso:
  access:
    everyone:
      - handbook        # the application's slug in Authentik
```

Naming a slug there binds nothing and opens nothing; it only records that the
open shape is intended. A binding to a policy alone (an expression policy, say)
does not count as a binding here, because a policy can pass everyone: bind such
an application to a group as well, or name it in `everyone`.

The Job's Kubernetes authority is `patch` on that one ConfigMap; the console's
is `get` on it. `sso.access.report.consoleNamespace` names the AI layer's
namespace if you moved it.

What it costs: by default (`sso.access.report.schedule: "*/10 * * * *"`) it
starts one pod on the Authentik server image every ten minutes, requesting
100m CPU and 256Mi of memory (limit 512Mi); it starts an Authentik shell,
reads two tables, writes the list and exits. A slower schedule makes it cheaper,
but keep it under an hour or the console reads the list as Unknown;
`sso.access.report.enabled: false` removes the CronJob, its ConfigMap and both
Roles.

## SSO values that follow your site

Three values in the identity layer exist for a site whose hostnames or accounts
differ from the defaults. All three leave the shipped render unchanged until you
set them.

```yaml
# site/values/identity.yaml
sso:
  subMode: ""             # default for every provider; empty = Authentik's own
  apps:
    openWebui:
      host: llm.example.com   # empty = chat.<internalDomain>
      subMode: ""             # per-app; wins over sso.subMode
```

| Key | Default | What it does |
|---|---|---|
| `sso.apps.<app>.host` | empty (derives `grafana.`, `chat.` or `workflows.` plus `internalDomain`) | The hostname the blueprint registers as the OIDC redirect URI and as the tile's launch URL, for `grafana`, `openWebui` and `argoWorkflows`. |
| `sso.subMode` and `sso.apps.<app>.subMode` | empty (nothing rendered; Authentik applies `hashed_user_id`) | Authentik's `sub_mode` on the provider: `hashed_user_id`, `user_id`, `user_uuid`, `user_username` or `user_email`. Any other value fails the render. |

**Keep `host` equal to the app's own ingress host.** The identity layer cannot
read the AI or observability layer's values, so a site that moves Open WebUI off
`chat.` sets `ingress.apps.openWebui.host` in the AI layer and
`sso.apps.openWebui.host` here, to the same name. A mismatch is a
`redirect_uri` error at login, not a render error. The console probes in the
exporters layer derive their own hostnames separately.

**`subMode` matters when you bring existing accounts.** Grafana and Open WebUI
match an arriving login to an existing account by the `sub` claim or the email.
A provider created with `hashed_user_id` presents a new `sub` for everyone, so a
migrated Grafana reports "user not found" and Open WebUI reports the email as
already registered. Set `subMode` to what the previous provider used (commonly
`user_username`) before the first login. Changing it on a provider that already
has logins changes every user's `sub`, so decide it once.

Open WebUI has one more value, in the AI layer: `sso.mergeAccountsByEmail`, which
sets `OAUTH_MERGE_ACCOUNTS_BY_EMAIL`. **From 0.9.0 the installer writes `false` into
a new site. The chart's default stays `true`,** so an existing site changes only
when you set it. It matters the first time someone signs in to chat through SSO;
after that, chat knows them by their Authentik ID, not by their email.

| Value | A first SSO sign-in with an email that chat already knows |
|---|---|
| `true` | Lands in the account that has that email, with its history. The role comes from the person's own groups. **Authentik does not enforce unique emails**, so two users who share an address share one chat account |
| `false` | Is refused, with "This email is already registered" |

Use `true` while you move local accounts onto SSO and control every address, then
set `false`. With `false`, someone you delete and create again in Authentik is new
to chat and is refused as well. An administrator then changes the email of the old
chat account, or deletes it with its chats.

## The built-in forge: sign-in and approvers

A site whose repository lives in the forge Tockmox installs (`site.forge:
built-in`, the default; [the built-in site forge](site-forge.md)) signs people
in to that forge through Authentik. The
generator turns on its application in `site/values/identity.yaml`:

```yaml
# site/values/identity.yaml
sso:
  apps:
    forge:
      enabled: true     # access: admin by default; host: forge.<internalDomain>
```

Its client secret is not in the site repository: `tockmox-install.sh
bootstrap-forge` writes it into two Secrets, `tockmox-sso-forge` in this
namespace (`FORGE_CLIENT_SECRET`, which the blueprint reads) and
`tockmox-forge-oidc` in the forge's namespace. The forge exists before Authentik
does, so the sign-in source is added by a second, short run once this layer is
Healthy:

```bash
./install/tockmox-install.sh bootstrap-forge --site ./tockmox-site --context <your-cluster> --connect-sign-in
```

What it gives you:

- **People are registered at their first sign-in.** There is no local sign-up.
- **Members of the admin group become the forge's `approvers` team** at each
  sign-in, by Forgejo's OIDC group mapping. The rule on `main` counts only that
  team's approvals; the change bot, which opens changes, is not in it and cannot
  approve its own.
- **Nobody becomes a forge administrator by signing in.** The forge's admin can
  merge past the rule (Forgejo 15 has no way to stop it), so the admin stays one
  credential in one Secret and the recovery kit, and the forge's pages offer no
  username-and-password form at all: the browser signs in through Authentik or
  not at all. The admin credential works only against the forge's API.
- **A name that matches an existing forge account is refused, not linked.** An
  Authentik user called `tockmox-changes` does not sign in as the change bot.

**If you forget the second step, an alert tells you.** The approvers watcher
(`bootstrap-forge` installs it with sign-in; [site forge](site-forge.md#the-approvers-watcher))
raises `TockmoxForgeApproverOutsideGroup` for each person who is still in `approvers`
but no longer an active member of the admin group. It uses a view-only Authentik
service account for the admin group, made by the blueprint behind
`sso.apps.forge.approverWatch`, and cannot remove anyone itself.

**Removing an approver takes two steps for now.** The forge updates a person's
teams only when they sign in, and with `access: admin` (the default) someone you
take out of the admin group can no longer sign in, so the forge never hears of
it and they stay in `approvers`. Remove them from the admin group, then from the
forge's `tockmox` organisation, which takes them out of every team in it. With
the forge's API reached through a port-forward and its admin password read from
`tockmox-forge-admin` (passed to `curl` on a pipe, so it is on no command line);
`<their-forge-name>` is their Authentik username:

```bash
kubectl --context <your-cluster> -n tockmox-forge port-forward svc/tockmox-forge-http 3000:3000 >/dev/null &
PASS="$(kubectl --context <your-cluster> -n tockmox-forge get secret tockmox-forge-admin -o jsonpath='{.data.password}' | base64 -d)"
curl -sS -o /dev/null -w '%{http_code}\n' -K <(printf 'user = "tockmox-admin:%s"\n' "$PASS") \
  -X DELETE http://127.0.0.1:3000/api/v1/orgs/tockmox/members/<their-forge-name>; unset PASS
```

It prints `204`. Stop the port-forward afterwards (`kill %1`, or close the terminal).

## Tiles for consoles that have no SSO

ntfy cannot sign in through Authentik: its server offers its own user database
and access list and no OIDC, OAuth or trusted-header mode. It still gets a tile
on the portal, so the console that reaches your phone is listed with the others.
That tile is a **link-only application**: a launch URL, the ntfy icon, a
description and a group heading, opened in a new tab, with **no OAuth2 provider,
no client secret and no redirect URI**.

**The tile grants nothing.** The same `access` binding as the other tiles
decides who *sees* it, and ntfy still asks for its own username and password
afterwards. Its users and access list, set in the `tockmox-ntfy-auth` Secret
(see [secrets](secrets.md)), decide who may read or publish. The tile's
description says this, because after three consoles that open without a second
login, the fourth is expected to.

The tile appears when the `notifications` capability is on, and its address is
`ntfy.<internalDomain>/app`. The identity layer cannot read the observability
layer's values, so it cannot see per-component switches. If you turn ntfy off
or move it while leaving the capability on, state it here as well:

```yaml
# site/values/identity.yaml
sso:
  links:
    ntfy:
      enabled: false          # or host: alerts.example.com to follow a moved ingress
      # path: /               # if you changed notifications.ntfy.webRoot
```

The same shape serves any other console without OIDC. Add a key under
`sso.links` and the blueprint loop renders it, with no template change:

| Key | Default for `ntfy` | What it does |
|---|---|---|
| `enabled` | unset | Unset follows `capability`; `true` or `false` decides outright. An entry with no `capability` and no `true` renders nothing. |
| `capability` | `notifications` | The capability that owns the console. |
| `title`, `description`, `group` | `ntfy`, a sentence naming ntfy's own sign-in, `Observability` | What the tile says and the heading it sits under. |
| `hostPrefix`, `host` | `ntfy`, empty | The tile's host is `<hostPrefix>.<internalDomain>` unless `host` is set. Keep it equal to the console's own ingress host. |
| `path` | `/app` | Appended to the launch URL. ntfy's web app lives at `/app` while `notifications.ntfy.webRoot` is `app`. |
| `icon` | `app-ntfy.svg` | A file in `charts/tockmox-identity/brand/`, served in-cluster. A name that is not there fails the render. |
| `access` | `users` | `admin` or `users`, as for the OAuth tiles. |

A link needs `sso.enabled`, like every tile. Its slug is `tockmox-<key>`; a key
that matches one of the shipped applications (the OAuth consoles and the
forward-auth consoles below) fails the render.

**Argo CD has a link entry too, off by default** (`sso.links.argocd`). Argo CD
is a prerequisite rather than a Tockmox component, so the product ships no route
and no OIDC client for it. Once you give it a hostname, set
`sso.links.argocd.enabled: true` (and `host`, if it is not
`argocd.<internalDomain>`) and it gets a tile. [Argo CD, a hostname and a portal
tile](argocd.md#a-hostname-and-a-portal-tile) has the recipe.

## Consoles behind forward-auth

Prometheus, Alertmanager, Longhorn and the Traefik dashboard have no sign-in of
their own and cannot speak OIDC. Each can be put behind Authentik instead: the
request reaches Traefik, Traefik asks Authentik's embedded outpost whether it
may pass, and a browser with no session is sent to the Authentik login first.

Each console is turned on twice, in the identity layer and in the layer that
serves it, because the layers cannot read each other's values:

```yaml
# site/values/identity.yaml ... Authentik's half
sso:
  forwardAuth:
    apps:
      prometheus:
        enabled: true
        # host: metrics.example.com   # only if you override the route's host too
        # access: users               # default admin

# site/values/observability.yaml ... the route
ingress:
  apps:
    prometheus:
      enabled: true
```

Longhorn and the Traefik dashboard take their route from the platform layer
(`ingress.apps.longhorn`, `ingress.apps.traefik`); Prometheus and Alertmanager
from observability.

| Layer | Renders |
|---|---|
| identity | Per console: a proxy provider in `forward_single` mode for that one host, an application (a tile on the portal) and the `access` binding, the same as the OAuth consoles. Once: one Traefik Middleware, `tockmox-forward-auth`. Per console: an Ingress on its host for `/outpost.goauthentik.io/` only, the sign-in callback. |
| observability, platform | The console's route. Prometheus, Alertmanager and Longhorn are Ingresses and attach the identity layer's Middleware by its provider-qualified name in the `traefik.ingress.kubernetes.io/router.middlewares` annotation. The Traefik dashboard is an IngressRoute, which cannot ([below](#the-traefik-dashboard-carries-its-own-middleware)), so the platform layer renders a Middleware for it in its own namespace. |

**One provider per console, not one for the domain.** A single domain-level
provider would gate every console with one access decision, so letting a role
see Prometheus would also let it into Longhorn. Here each console has its own
binding, and `sso.forwardAuth.apps.<console>.access` (`admin` by default, since
these are operator consoles and Longhorn can delete volumes) is decided per
console. The Middleware is shared; the outpost picks the provider by host, so
sharing it does not share the decision.

**Both halves or neither.** The identity half alone gives a tile that opens
nothing. The route alone is refused by Authentik, which has no provider for that
host. A route turned on while the identity capability is off fails the render.
`ingress.apps.<console>.forwardAuth: false` routes the console with no sign-in,
for a site with its own authentication in front of it.

**The embedded outpost's provider list is owned by the identity layer** once any
console is on. Authentik stores which providers the embedded outpost serves as
one list, and a blueprint sets the list whole: it cannot append. A proxy
provider you created yourself on the embedded outpost is detached at the next
apply unless you name it:

```yaml
sso:
  forwardAuth:
    keepProviders: ["my-own-proxy-provider"]   # by provider name; it must exist
```

A name that does not exist puts the blueprint in error, and one blueprint in
error stops discovery for all of them ([the greenfield rule](#the-greenfield-rule-for-blueprints)).
With every console off, the outpost is not touched.

**The same entry sets the outpost's `authentik_host`** to the Authentik origin
(`https://auth.<internalDomain>/`, following `ingress.apps.authentik.host` and
the scheme the install serves). The embedded outpost builds the address of the
sign-in page from it. Authentik creates the embedded outpost with the field
blank, and a blank field sends an unauthenticated browser to
`http://localhost/application/o/authorize/...` instead of the login page. The
field is set whole, like the provider list: any other value in the outpost's
configuration that you set by hand on the embedded outpost is replaced at the
next apply, and the defaults take over. `authentik_host_browser` is not needed,
because the embedded outpost uses `authentik_host` for the browser and for its
own calls.

**Port-forward still works**, and stays the break-glass: an Authentik outage
otherwise locks you out of Prometheus and Alertmanager, the two consoles you
would use to see why. [Configuration, hostnames and
TLS](configuration.md#hostnames-and-tls) covers the Traefik dashboard's.

### The Traefik dashboard carries its own Middleware

The dashboard route is a Traefik IngressRoute, because its backend is Traefik's
own `api@internal` service, which an Ingress cannot name. An IngressRoute may
attach only a Middleware in its own namespace: Traefik's Kubernetes CRD provider
refuses an `@kubernetescrd` name and any other namespace while
`providers.kubernetesCRD.allowCrossNamespace` is false, which is the default and
what the platform layer leaves it at. Such a route is answered `404`, and the
Traefik log says `invalid reference to middleware ...@kubernetescrd`. So the
platform layer renders `traefik-dashboard-forward-auth` in its own namespace,
with the same `forwardAuth` spec as the identity layer's Middleware, and the
dashboard route attaches that. Nothing else changes: the same provider, the same
`access` binding and the same callback Ingress in the identity layer.

The Middleware asks the identity layer's Authentik server Service on a stock
install. If you moved the identity layer, set the address in the platform layer:

```yaml
# site/values/platform.yaml
ingress:
  forwardAuth:
    address: http://<release>-authentik-server.<namespace>.svc.cluster.local/outpost.goauthentik.io/auth/traefik
```

Setting `providers.kubernetesCRD.allowCrossNamespace: true` on Traefik would let
the dashboard attach the identity layer's Middleware instead, and it would also
let an IngressRoute in any namespace attach a Middleware from any other
namespace and route to a Service in any other namespace, so whoever can create
an IngressRoute can publish a backend that its own namespace never exposed.
Tockmox does not turn it on for one console.

**Using the Middleware for a route of your own.** For an Ingress, attach
`tockmox-authentik-tockmox-forward-auth@kubernetescrd` in the
`traefik.ingress.kubernetes.io/router.middlewares` annotation. An IngressRoute
cannot use that name (see above): create a Middleware with the same
`forwardAuth` spec in the IngressRoute's own namespace and attach that. Either
way, create a proxy provider for the route's host (`forward_single`) on the
embedded outpost, then list that provider in `keepProviders`. The Middleware
passes `X-authentik-username`, `-groups`, `-email`, `-name` and `-uid` to the
backend.

## Day-to-day administration

All user management happens in Authentik, at `auth.<internalDomain>`, behind
the **Admin interface** button: create the user, set credentials, add them to
one of the two groups. **No per-app account creation.**

**Every user needs an email address, and no two users may share one.** Authentik
lets you leave the address blank or use one twice, so nothing stops you.

| Console | A user with no email address |
|---|---|
| Open WebUI | Refuses, with "The email or password provided is incorrect. Please check for typos and try logging in again." Sign-in is SSO, so there is no password to correct |
| Grafana | Signs the user in as Viewer, with the login from `preferred_username` (measured 2026-10-04 on a 0.7.1 rc4 lab install). On the 0.6.0 release candidate it failed with "Login failed" and "InternalError"; that is fixed |
| Argo Workflows, Miniflux | Signed the user in on the 0.6.0 release candidate. Not measured again since |

**Two users with the same address cannot both use Open WebUI.** On a site made with
0.9.0 or later, the second person is refused. On an older site, the second person
lands in the first person's account, with its history. The value
`sso.mergeAccountsByEmail` decides which:
[SSO values that follow your site](#sso-values-that-follow-your-site).
Authentik does not let people change their own email unless an administrator
allows it (read in the source of Authentik 2026.8.7). Leave it that way.

The steps to create a user are in
[getting started § 3](../usage/getting-started.md#3-make-yourself-a-real-user--required).
Managing users needs `akadmin`, or another account you made an administrator of
Authentik itself: `tockmox-admins` is not an administrator group in Authentik.

**Applications you add yourself are not bound to the two groups** unless their
own blueprint binds them, so any signed-in user can open them.

Removing someone is removing their group membership or deactivating the user.
Their next token refresh or login fails everywhere at once.

**Success condition for any membership change:** sign in as that user and
confirm the role they land in. Membership takes effect on the next token
refresh, so an existing session may keep the old role until it expires.

## From the console

> **Experimental, new in 0.9.0.** Off by default.

The Tockmox console's **Platform › Identity** page lists the people Authentik
knows and does two things for them, each behind a confirm panel and a fresh
sign-in (within five minutes), each recorded in **Platform › Activity**:

- **Recovery link**, for a person who is not an administrator and is in no group
  but the user group (or one named in
  `tockmoxUi.actions.identity.recoveryGroups`): Authentik makes a
  link, good once and for 1 hour, 24 hours or 3 days, that lets the person
  choose a new password. The console shows it to you once, to send them; it is
  kept in no record and no log line. The link sets a password and ends there:
  the person then signs in as usual, with their second factor. Making another
  link replaces the first.
- **Add to users** and **Remove from users**: membership of the user group
  (`sso.userGroup`), which is what lets someone into the consoles open to users.

Administrators stay in Git (`sso.adminUsers`, above). Creating, deactivating and
recovering an administrator stay in Authentik's admin console.

**What Authentik enforces, not the console.** The actions run through one
Authentik service account, `tockmox-console-actions`, whose role
(`tockmox-console-identity`) the identity layer's blueprint and one CronJob
keep narrow:

| It may | Granted by |
|---|---|
| See users | the role, globally (`authentik_core.view_user`) |
| See the user group, add a member, remove one | object permissions on that one group |
| Make a recovery link for a person | the `tockmox-console-identity-grants` CronJob, per person: active, not a service account, not a superuser, and in neither the admin group nor a group under it. It takes the grant back from everyone else |

Nothing on the admin group or any other group, flows, brands, tokens or roles.
Creating and deactivating users are not offered because Authentik 2026.8 cannot
grant them without also letting the account set a user's groups, the admin
group included. The grant also lets the account set a granted person's password
directly: the same reach as the link, on the same people.

Someone made an administrator by hand keeps the grant until the CronJob's next
run (`sso.consoleActions.reconcileSchedule`, five minutes by default); in that
window the console refuses them itself and the page offers no link.

**Turning it on.**

1. Mint the token, one value in two Secrets named
   `tockmox-console-actions-token` (the AI namespace's key `token`, the
   Authentik namespace's key `TOCKMOX_CONSOLE_ACTIONS_TOKEN`):

   ```bash
   bash tools/mint-secrets.sh --only consoleactions --context <your-cluster>
   ```

   Commit the two sealed files from `./secrets/` to your site repository and let
   them sync. The order does not matter: the
   `tockmox-console-identity-grants` CronJob sets the service account's token
   from the Authentik namespace's Secret on every run, and removes it while that
   Secret is absent.
2. Turn on both halves:

   ```yaml
   # site/values/identity.yaml
   sso:
     consoleActions:
       enabled: true
   # site/values/ai.yaml
   tockmoxUi:
     actions:
       identity:
         enabled: true
   ```

3. Wait for the CronJob's next run (`sso.consoleActions.reconcileSchedule`,
   five minutes by default). Its log says `console token: made` (on later runs
   `unchanged`, or `set` after a re-mint). The
   blueprint's own changes reach Authentik when the worker restarts
   ([why](#a-changed-blueprint-reaches-authentik-when-the-worker-restarts)); the
   token does not wait for that.

**Success condition:** **Platform › Identity** lists your people; a recovery
link for a test user opens Authentik's "Choose a new password"; and, with the
service account's token, Authentik refuses the admin group:

```bash
printf 'Authorization: Bearer %s\n' \
  "$(kubectl --context <your-cluster> -n tockmox-ai get secret tockmox-console-actions-token -o jsonpath='{.data.token}' | base64 -d)" \
| curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  -H @- \
  -H 'Content-Type: application/json' -d '{"pk": 0}' \
  "https://auth.<internalDomain>/api/v3/core/groups/<admin-group-uuid>/add_user/"
```

prints `403`. There is no user 0, so even a wrongly granted account changes
nothing; a `404` would mean the permission check passed, which is a failure.

**The recovery flow.** Authentik ships no recovery flow, and without one its own
"Create recovery link" answers "No recovery flow set". The layer ships
`tockmox-recovery` (choose a password, twice, checked as the password-change
flow checks it) and sets it as the default brand's recovery flow
(`sso.recoveryFlow`, on by default). A policy on it refuses it without a link,
so it asks for no username, sends no email, and cannot be used to change the
password of whoever is signed in. Set
`sso.recoveryFlow: false` to keep a recovery flow of your own on the brand.

## Profile pictures

Authentik draws people's initials. Its own default asks gravatar.com for a picture, and sends a hash of the person's email address. Tockmox turns that off:

```yaml
# site/values/identity.yaml
authentik:
  authentik:
    avatars: initials      # Tockmox's default
```

To use Gravatar, set `gravatar,initials` there. Any [Authentik avatar mode](https://docs.goauthentik.io/sys-mgmt/settings/) works.

**On an installation that already runs,** the setting is a row in Authentik's database. After each sync, the Job `tockmox-authentik-avatars` changes the row to your value if it holds `gravatar,initials` or `initials`. It leaves any other value alone, because a person chose it. If you chose one that names `gravatar`, change it in Authentik under **System > Settings**.

The Job never fails a sync. If it could not do its work, it says so in its log, and the next sync tries again. To see what it did, run `kubectl -n tockmox-authentik logs job/tockmox-authentik-avatars`. It prints `avatars: initials`, with `(changed)` after it the first time.

`avatars: ""` turns the Job off and leaves Authentik to its own setting.

Grafana does not ask Gravatar either (`kube-prometheus-stack.grafana.grafana.ini.security.disable_gravatar`).

## Naming the first admins: `sso.adminUsers`

A fresh install has the two groups and nobody in either. You can add the first
admin by hand in Authentik, or name them in values:

```yaml
sso:
  adminUsers: [alice, bob]
```

The default is an empty list, which renders nothing. With names in it the layer
renders one Job, `tockmox-authentik-admin-users`, an Argo CD PostSync hook: it
runs after the Authentik server is up, inside the same image and with the same
database settings as the server, and it adds each named user to the admin group
(`sso.adminGroup`). The previous Job is deleted before the next sync creates it,
so every sync runs it again, and the last run's log stays until then.

A hook is not something Argo CD compares, so the same list is also rendered as a
plain ConfigMap, `tockmox-admin-users-list`. Changing the list changes that
ConfigMap, the identity Application goes OutOfSync, its automated sync applies
it, and the Job runs after that sync. On a running install, adding a name is
therefore a values change and a push, nothing more.

On a site whose forge is built in, **Platform › Identity** in the console makes
that change for you: **Make an administrator** shows a change adding the name to
`sso.adminUsers` in `site/values/identity.yaml`, and your **Save**
applies it if you are the only approver, or leaves it waiting for another one ([site forge, "Saving a change from a
page"](site-forge.md#opening-a-change-from-a-page)).

It only adds. It never removes a member, and a user who is already a member is
left alone. A name that does not exist yet is not an error: the Job logs it and
carries on, so you can list someone before they have signed in for the first
time. Once they have, the Job adds them on the identity layer's next sync; with
the list unchanged, nothing starts that sync for you, so sync the
`tockmox-identity` Application yourself (or change the list). Usernames only, no
whitespace. Read the
result in the Job's log, one line per name: `added`, `already-member` or
`not-found`.

On a first install the Job also waits, at most five minutes, for Authentik's
bootstrap blueprint, the one that creates `akadmin`, so listing `akadmin` adds it
on the first sync. The log says `bootstrap blueprint: applied` before the names.

If the admin group does not exist when the Job runs (the worker applies the
groups blueprint a little after the server starts, so on a first install the Job
can win the race), the Job creates it by name, and the blueprint then finds that
same group.

Do not combine this with a blueprint that sets `users` on the admin group. A
blueprint's `users` list is the whole membership: each time it is applied it
removes everyone it does not name, including the people this Job added.

## Changing `sso.clientId` or a group name needs a restart you have to ask for

Editing user membership takes effect on the next token refresh, as above.
Editing the SSO **configuration** does not, and the difference has cost people
an afternoon.

`sso.clientId` and the two group names reach the consoles as environment
variables, sourced with `envFrom`. **Kubernetes does not restart a pod when the
Secret or ConfigMap behind an `envFrom` changes**, and the usual fix ... a
checksum annotation on the pod template that changes when the source changes
... is not available here: neither the Open WebUI nor the Grafana upstream
chart exposes `podAnnotations` in a way a parent chart can reach. That is an
upstream gap, not a decision.

So the value changes, GitOps reports the layer healthy and in sync, and the
running console keeps using the old client ID until something restarts it.
**Failed logins are the first symptom, and they point at Authentik rather than
at the console still holding a stale value.**

Restart the consoles yourself after any SSO configuration change:

```bash
kubectl -n tockmox-ai rollout restart statefulset/tockmox-ai-open-webui
kubectl -n tockmox-monitoring rollout restart deployment/tockmox-observability-grafana
```

**Two changes do not need this**, and the success condition that actually
proves the restart worked ... rather than proving a pod restarted ... are in
[day-2 § restart the consoles after an SSO change](../operations/day-2.md#restart-the-consoles-after-an-sso-change).

Which consoles carry which trust store, and why a private CA has to reach
inside the container at all, is in [TLS and trust](tls-and-trust.md).

## A changed blueprint reaches Authentik when the worker restarts

The identity layer ships its single sign-on wiring as blueprints in a ConfigMap
(`tockmox-sso-blueprints`) that the Authentik worker mounts. Authentik applies a
mounted blueprint two ways: a discovery pass when the worker starts, which
applies every file that changed, and a file watcher that notices Kubernetes
swapping the ConfigMap volume. **The watcher is a single thread and it can die
without a trace.** On one homelab both workers lost it to a stale database
connection. After that a changed blueprint is synced by GitOps, mounted in the
pod and never applied: every resource reports Synced and Healthy, the worker is
Ready, and the console keeps its old behaviour. Only the hourly discovery, or a
restart, would notice.

**The chart restarts the worker's container for you.** When the worker starts it
records a hash of everything mounted under `/blueprints/mounted`, and its
liveness probe compares that hash on every period. A blueprint that changed, or
a new one, makes the probe fail, Kubernetes restarts the container in the same
pod, and the restart's discovery pass applies the new files. The whole thing
takes a minute or two after the sync, most of it Kubernetes refreshing the
mounted ConfigMap, and it leaves one restart on the pod and a `Liveness probe
failed` event that says why:

```bash
kubectl -n tockmox-authentik describe pod -l app.kubernetes.io/component=worker \
  | grep -A1 'Liveness probe failed'
```

This covers the blueprints this chart ships and any a site mounts through
`authentik.blueprints.configMaps` or `authentik.blueprints.secrets`, because the
hash covers the whole directory. **It does not cover** a blueprint mounted
anywhere else (an `authentik.worker.volumes` entry outside
`/blueprints/mounted`), and it is lost if a site replaces
`authentik.worker.livenessProbe` without keeping the two `cat` lines. For
either, restart the worker yourself after the change, or run a restart
controller such as Stakater Reloader against it:

```bash
kubectl -n tockmox-authentik rollout restart deployment/<release>-authentik-worker
```

A restart controller replaces the pod instead of restarting its container. That
is safe here, for the reason in the next section, and costs the same short gap
with no worker.

## An upgrade replaces the worker without overlap

On an upgrade that adds a blueprint, Kubernetes by default starts the new worker
while the old one is still running. For that overlap two workers share one task
queue in the database. The new worker queues its discovery pass, the **old**
worker takes it, looks in an image and a ConfigMap that do not hold the new
blueprint yet, and finds nothing. The task is finished and nothing queues it
again: the blueprint is not applied and not failed, it is **absent** from
Authentik, until the hourly discovery on the hour. Nothing in Argo CD or the
pod reports it. On the lab, twelve new blueprints added by an upgrade were all
missing until the next hour with the default rollout.

The chart therefore sets the worker's rollout to `RollingUpdate` with
`maxSurge: 0` and `maxUnavailable: 100%`
(`authentik.worker.deploymentStrategy`): the old worker is stopped before the
new one starts, so no old worker can take the new worker's discovery. On the
same twelve blueprints, all were applied within about eight seconds of the new
worker starting.

**What it costs.** For the time a worker takes to start, tens of seconds, there
is no worker. Queued work (outpost and flow background tasks, blueprint
application, email) waits in the database and runs when the new worker is up.
Logins are served by the server pods, which this does not touch. A site that
needs the old behaviour sets `authentik.worker.deploymentStrategy` itself; it
then also takes back the missing-blueprint risk on an upgrade, and the way to
close it is the same restart as above after the sync.

**Why not `type: Recreate`.** It is the plainer way to say the same thing, and
it cannot be applied here: Argo CD applies with ServerSideApply, the API server
refuses a live Deployment's change to `Recreate` while its `rollingUpdate`
block is set, and no apply clears that block. The upgrade would fail on
exactly the installs that need it. New numbers on the same `RollingUpdate`
type are accepted.

## Signing out

**Signing out of Authentik does not sign you out of the consoles.** Each console keeps its own session after sign-in, in its own cookie or on its own server, so ending the Authentik session changes nothing a console already holds. The shipped providers also register no logout address with Authentik, so Authentik has no way to tell a console that you left.

The rows below answer three questions per console: what its own Sign out does, what signing out of Authentik does to it, and what actually ends its session. Versions are those in `images.txt` for this tree; read the file for yours.

| Console | Its own Sign out | After you sign out of Authentik | What ends its session | RP-initiated logout upstream (not set by Tockmox) |
|---|---|---|---|---|
| Grafana | Ends the Grafana session and returns to Grafana's login page. One click on the SSO button signs you back in without a prompt while the Authentik session lives. | Nothing. Grafana stays signed in. | Its own Sign out, or Grafana's login lifetime: 7 days idle and 30 days in total by default. Tockmox sets neither. | Yes. `signout_redirect_url` in `[auth]` (`GF_AUTH_SIGNOUT_REDIRECT_URL`), set to Authentik's end-session address with a `post_logout_redirect_uri`; Grafana then adds `id_token_hint`. |
| Open WebUI | Ends the Open WebUI session, then sends the browser to Authentik's end-session address. With the shipped `default-provider-invalidation-flow` that ends only this application's session at Authentik, not the Authentik session. | Nothing. Back-channel logout (`ENABLE_OAUTH_BACKCHANNEL_LOGOUT`) is off. | Its own Sign out, or sign-in token expiry: 4 weeks by default (`JWT_EXPIRES_IN`). Tockmox sets neither. | Yes, already used. It reads `end_session_endpoint` from the issuer's discovery document. `WEBUI_AUTH_SIGNOUT_REDIRECT_URL` sets where the browser lands; `OPENID_END_SESSION_ENDPOINT` overrides the address. |
| Argo Workflows | Argo's own session only. No provider logout in this version. | Nothing. | Its own Sign out, or session expiry: 10 hours by default (`sso.sessionExpiry`). | Not in the shipped version. From v4.2, `sso.logoutRedirectUrl` turns it on. The installer's Argo values do not set it. |
| Tockmox UI | Ends the UI session, then sends the browser to Authentik's end-session address (`config.oidc.endSession`, on by default). Whether that ends the Authentik session depends on the provider's invalidation flow; [the UI page](tockmox-ui.md#register-the-ui-with-authentik) asks for `default-invalidation-flow`. | Nothing. | Its own Sign out, or the UI's session cookie: 8 hours by default. Rotating the session secret signs everyone out. | Yes, shipped. `config.oidc.endSession` and `config.oidc.postLogoutRedirectUrl`, described on the UI page. |

The two Authentik flows differ in one way that matters here. `default-invalidation-flow` runs when you sign out of Authentik itself, ends the Authentik session and triggers single logout for applications that registered a logout address. `default-provider-invalidation-flow` is the default for a logout started from an application and ends only that application's session. The shipped OAuth blueprints for Grafana, Open WebUI and Argo Workflows use the second. The Tockmox UI's blueprint (`sso.apps.tockmoxUi`) uses the first, so its Sign out ends the Authentik session; registered by hand instead, its flow is your choice.

Consoles behind Authentik's forward-auth ([above](#consoles-behind-forward-auth): Prometheus, Alertmanager, Longhorn and the Traefik dashboard) are a different case. They have no sign-in or Sign out of their own; the session is the outpost's cookie on the console's host. For a proxy provider in single-application mode, upstream documents `/outpost.goauthentik.io/sign_out` on the console's own host, which "invalidates all sessions for that user within the respective outpost". It documents neither what signing out of Authentik does to that session nor how long the outpost keeps it. RP-initiated logout does not apply: the proxy has its own sign-out path.

### On a shared browser

Households and small teams often share one browser profile. After you sign out of Authentik, the next person on that browser is still signed in to Grafana, Open WebUI, Argo Workflows and the Tockmox UI as you, with your role, until each session ends. Sign out of each console you opened, then Authentik. Closing the browser is not enough: the Tockmox UI sets an 8 hour cookie lifetime, so its session survives a restart, and the other consoles were not checked. A private window per person, closed afterwards, is the cheapest habit.

### What is not certified here

Nothing in this section was measured on a cluster. No sign-out was performed against Authentik or any console while writing it. Three kinds of claim sit in the table, and they are not equally strong.

- **Derived from this tree.** The shipped consoles render no logout setting: no `signout_redirect_url` in the Grafana environment, none of the Open WebUI sign-out variables, no `logoutRedirectUrl` in the installer's Argo values, and no logout address or method in the three console blueprints, which set `default-provider-invalidation-flow`. Check with `grep -rniE 'logout|signout|end_session' charts install`.
- **The upstream documentation says.** The Grafana [setting](https://grafana.com/docs/grafana/latest/setup-grafana/configure-grafana/) and its login lifetimes, Argo's 10 hour default and [`sso.logoutRedirectUrl`](https://argo-workflows.readthedocs.io/en/latest/argo-server-sso/) from v4.2, Authentik's [two invalidation flows](https://docs.goauthentik.io/add-secure-apps/flows-stages/flow/default-flows/) and [single logout](https://docs.goauthentik.io/add-secure-apps/providers/single-logout/), and the [proxy provider's sign-out path](https://docs.goauthentik.io/add-secure-apps/providers/proxy/). Those pages change; read them before relying on a default.
- **Read in upstream source, not run.** What Open WebUI 0.12.3 does on Sign out (`backend/open_webui/routers/auths.py`), and its 4 week token default.
- **Nothing has tested** that an Open WebUI sign-out leaves the Authentik session alive under the shipped flow, that Grafana's SSO button signs back in without a prompt, what Argo's own Logout does in the shipped version, what signing out of Authentik does to a forward-auth session, or whether Open WebUI revokes a signed-out token without Redis.

## Authentik's database

**From 0.9.0 a fresh install runs Authentik on CloudNativePG**: a `Cluster`
named `tockmox-authentik-db` in `tockmox-authentik`, PostgreSQL 18, rendered by
the identity layer the same way the AI layer renders the model gateway's
database. Its WAL archives continuously to the shipped object store, a base
backup runs nightly, and a weekly drill restores it into a throwaway cluster
and checks that Authentik's users came back
([backup and restore](../operations/backup-restore.md#the-scheduled-drill-repeats-this-weekly)).
Through 0.8 Authentik ran on the authentik chart's bundled (Bitnami)
PostgreSQL, whose only backup was a nightly `pg_dump`.

Three values decide which database Authentik uses, in two charts:

| Value | Chart | Default from 0.9.0 | What it does |
|---|---|---|---|
| `identity.database.enabled` | tockmox-identity | `true` | Renders the CloudNativePG cluster, its backups and its drill |
| `authentik.postgresql.enabled` | the vendored authentik chart | `false` | Renders the bundled server and, with it, the `pg_dump` bridge |
| `authentik.authentik.postgresql.host` | the vendored authentik chart | a template | The host Authentik dials: `<release>-postgresql` while the bundled server is on, `tockmox-authentik-db-rw` otherwise |

**At most one of the first two may be true.** A vendored chart's values cannot
read this chart's, so the bundled server cannot simply follow the first key, and the
identity layer refuses to render every combination that would leave Authentik
on no database, on two, or dialling a host nothing serves. Each refusal names
the key to change. A PostgreSQL of your own is the third case: both keys
`false` and the host set to your server.

**An install that already runs the bundled server keeps it until it moves its
data**, by setting `identity.database.enabled: false` and
`authentik.postgresql.enabled: true` in `site/values/identity.yaml`. That
renders exactly the 0.8 shape. Pushing the 0.9.0 revision without them does
not start Authentik on an empty database: a PreSync hook,
`tockmox-authentik-db-upgrade-guard`, finds the bundled server's volume and
fails the sync before anything is applied or pruned, and its log names both
keys. The move itself is
[upgrade § move Authentik's database to CloudNativePG](../deployment/upgrade.md#move-authentiks-database-to-cloudnativepg).

The owner's password lives in a new Secret, `tockmox-authentik-db`, holding the
same value as `AUTHENTIK_POSTGRESQL__PASSWORD`
([secrets](secrets.md#secrets-the-platform-expects-you-to-create)).

**A restart of this database is a sign-in outage.** At one instance a change to
`identity.database.resources`, an operator upgrade or a node drain stops
PostgreSQL, and every console's sign-in waits for it. On the maintainer's
homelab, which has run Authentik on CloudNativePG since 2026-06, a planned
switchover once left Authentik restarting for about five minutes after
PostgreSQL was healthy again, because its startup gives up on a database that
refuses connections. Three instances (`identity.database.instances: 3`, on three
nodes) remove the single point; a mitigation for the restart delay is planned
and not shipped.

## Break-glass, deliberately

Local logins stay enabled alongside SSO:

| Console | Local credential |
|---|---|
| Grafana | The local admin, from the `tockmox-grafana-admin` Secret |
| Open WebUI | Email login |
| Argo Workflows | Client token auth |

**If Authentik is down, you can still sign in to these three.** Argo Workflows needs
Authentik to start, so its token works only until its server restarts.

**You cannot sign in to the Tockmox UI or the built-in forge.** Both accept only
Authentik. So nobody can approve a change to your site either.

**Do not turn single sign-on off** (`capabilities.identity.enabled: false`). Turning
it on again is a change that somebody has to approve, and nobody could sign in to do
it. The way back would be the
[emergency merge](site-forge-recovery.md#emergency-only-merge-a-change-when-nobody-can-approve-it),
which skips the review.

Treat local credentials as sealed break-glass rather than daily drivers: they
are outside the group model, so nothing about them shows up in a review of who
has access.

## DNS: one requirement worth knowing

`<app>.<internalDomain>` must resolve **both** from your workstation *and from
inside the cluster*. Browsers follow the authorize redirect, but each app's
server exchanges the OAuth code with Authentik directly.

Real LAN DNS ... the documented prerequisite ... satisfies both. **A
workstation-only trick like an `/etc/hosts` entry does not**, and the failure
is late and misleading: the console loads, the login screen appears, you
authenticate, and the token exchange fails with a DNS error naming the host.
CoreDNS custom zones are an acceptable cluster-side workaround for lab setups.

The check that catches this before you install anything is in
[external integrations § DNS](external-integrations.md#dns-reference-unbound-on-the-firewall).

## Reach the consoles over `https`, not `http`

Both answer, which is the problem: over `http` the platform looks fine and then
single sign-on fails in a way that does not name the cause.

The redirect URIs registered in Authentik are `https` and are matched
**strictly**. Open WebUI, meanwhile, derives the `redirect_uri` it sends from
the scheme of the request it received. Arrive over `http` and it sends
`http://chat.<internalDomain>/oauth/oidc/callback` against a provider registered
for `https://chat.<internalDomain>/oauth/oidc/callback`, so the handshake is
refused for a reason the browser reports as a generic provider error.

**Observed 2026-08-18:** over `http` the console renders, the model list
populates, and a real chat completion succeeds. Everything except sign-on works,
which is the worst possible shape for a misconfiguration to take.

This is the same class of failure as changing `global.certIssuer` without
changing the registered URIs in the same commit, described in
[TLS and trust](tls-and-trust.md#1-point-globalcertissuer-at-an-issuer--required).
Both are a scheme mismatch; only the direction differs.

## Two axes, deliberately separate

**Only privilege is implemented.** Nothing in this release enforces clearance,
and Tockmox does not yet ship a document index of its own for clearance to
govern. What follows is the design the later layers are held to.

Tockmox distinguishes **privilege** (what you may do) from **clearance** (what
you may see). They are not the same, and conflating them is how systems end up
granting administrators access to data they have no business reading. An
administrator can restart a service without being cleared to read the documents
it indexes.

**The two shipped groups express privilege only.** Clearance structures arrive
with the knowledge layers that need them, and nothing in this release
implements them.

## The greenfield rule for blueprints

**Every shipped blueprint must apply on an EMPTY Authentik** ... no references
to objects a site might not have. One invalid blueprint poisons discovery for
all of them, so a single bad reference takes out the whole set rather than
itself.

Three gates enforce different parts of that, and telling them apart is the
whole point of this section:

| Gate | Where it runs | What it proves | What it does not |
|---|---|---|---|
| Blueprint YAML parse | CI, every commit | The rendered blueprints are well-formed | Nothing about whether they apply. A blueprint can parse perfectly and still reference a group, brand or application a fresh install does not have |
| `tools/check-sso-bindings.sh` | CI, every commit | Every application the blueprints declare has a policy binding to a group declared **in the same blueprint**, so the binding cannot resolve to nothing on first boot | Whether Authentik accepted the binding, or who actually got in. It reads the render, not an instance |
| `tools/check-blueprint-discovery.sh` | **A live cluster only.** Never CI | Authentik discovered **and applied** every blueprint the chart ships, against the instance the gate install just created | Anything about a cluster it was not run on |

**This page overstated the first gate as the second, and the correction has its
own history worth keeping.** Until **2026-08-22** the page said CI parses every
blueprint "and the release gate asserts discovery reports all of them
`successful` on a clean install", while the release notes simultaneously listed
greenfield blueprint fragility as a known issue. Both were published and they
contradicted each other. *(An earlier revision of this paragraph dated that
correction to 2026-08-19. The commit is 2026-08-22; the wrong claim stood three
days longer than the page admitted.)*

**The greenfield gate now exists.** `tools/check-blueprint-discovery.sh` landed
on 2026-08-30 and is in the 0.6.0 tree, required by
[RELEASING § the one gate CI cannot run](../../RELEASING.md). It asserts the
expected set is **present**, then that each member is `successful`, then that
no blueprint on the instance, shipped or not, is in a failed state. The
presence check exists because a poisoned blueprint can be absent rather than
errored, and the obvious assertion passes happily over an empty table; the
third check exists because on Authentik 2026.5.6 a poisoned blueprint was
observed registering as `status=error` **on its own**, taking nothing else
down, which a presence-only gate reported as green (the 2026-09-02 poison
run). A timeout is a failure rather than a pass. *(This page said that gate
was "a 0.6 item, not a description of today" until 2026-09-01, which stopped
being true when the script landed. It then said absence was the only failure
mode until 2026-09-03.)*

**Run once, on 2026-09-02, and it went both green and red.** Against an
Authentik brought up by the installer's own six-layer site on a throwaway
cluster, the gate reported 5 of 5 present and successful; with the poison
blueprint mounted it exited 1, and exited 0 again once the poison was removed.
That was the devtest rig, not the reference lab, and a single run on one date.

**What is still not proven by reading anything.** The gate needs a live
cluster, so nothing in CI runs it and nothing in this tree records that it has
passed for a given release beyond the paragraph above. Treat the first
identity-layer sync as something to watch rather than assume, and read the
gate's own output during the release install rather than this paragraph.

## What is not certified here

Checked against the 0.6.0 tree on 2026-09-01: the two group names
(`tockmox-admins`, `tockmox-users`) and the two Argo ServiceAccounts
(`tockmox-argo-admin`, `tockmox-argo-viewer`) exist as written, the
`tockmox-grafana-admin` Secret is the Grafana local-admin source, and
`tools/check-blueprint-discovery.sh` exists and is wired into `RELEASING.md`.

**None of that is a claim that SSO has been exercised end to end for this
release**, and in particular the role each group lands in on each console is a
statement about configuration, not an observation of a login. The same holds
for the access bindings added on 2026-09-08: `tools/check-sso-bindings.sh`
proves they render, and only a login by a user in neither group, refused at
Authentik on a fresh install, proves they bind. The
[testing standard](../testing-standard.md) says which paths are covered.

The dates in the greenfield section come from the commit history of this
repository and are checkable there.

**Authentik on CloudNativePG (0.9.0): what has been run.**
The cluster, its backups, its drill, the render guards and the upgrade guard
are proved by `tools/check-identity-seams.sh`, and the drill's and the guard's
scripts are run against a stub `kubectl`. On single-node test machines, a user signed
in on this database on a fresh 0.9.0 install (2026-12-28), and its drill passed on a
fresh 0.9.1-rc1 install (2026-12-27).

**The move from the bundled server was run on 2026-12-28,** on a single-node test
cluster with six users, and a user from before could sign in on the new database
([upgrade § move Authentik's database](../deployment/upgrade.md#move-authentiks-database-to-cloudnativepg)).
The bundled server's last measurements (its memory limit, the
`pg_dump` restore) do not transfer to it.

**Forward-auth (added for 0.9.0) is a render, not a login.** The proxy
providers, bindings, Middleware and callback Ingresses are proved to render by
the chart gates; that a browser with no session is sent to Authentik and then
reaches the console, and that a user outside the binding is refused, is the
0.9.0 lab leg's to show, and until then it is configuration, not observation.
Two Authentik behaviours it relies on are taken from Authentik's documentation
rather than measured here: that a blueprint updating an existing object applies
only the fields it names (so the embedded outpost keeps its own configuration),
and that a `forward_single` provider needs the `/outpost.goauthentik.io/`
callback on the console's own host.

**The open-applications list (added after 0.9.0) is proved on stand-ins, not
on a cluster.** Its listing and its write are run against stand-ins for
Authentik's models and the Kubernetes API, its Roles are proved scoped on the
render, and the console's part is tested against what that run writes. Not yet
run on a cluster: that an unbound application is named on Status, that binding
it clears the warning, that an application named in `sso.access.everyone` does
not warn, and that Argo CD leaves the Job's `data` alone on a sync.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.1 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
