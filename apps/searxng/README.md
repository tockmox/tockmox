<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# SearXNG: a private web search page

You type a search, SearXNG asks several search engines for you, and shows the results on one page, with no account.

**It is off until you turn it on.** Nothing here runs on its own.

> **This is new.** Turning it on, signing in, searching and the alert were tested on one throwaway machine, with
> the files applied directly. **Not yet tested:** pressing the switch in the console page (the page and the chart
> were tested apart, not together), the chart making its own secret key in a cluster (it is checked only in the
> rendered files), and the commands in the hand section below.

## What a search engine still sees

- **Your searches.** The engines see the words you searched for.
- **Your home's public address,** not which person or which device asked.

SearXNG keeps no record of the searches.

## Before you start

| You need | Why |
|---|---|
| Tockmox 0.10.0 or later, with sign-in on | SearXNG has no sign-in of its own |
| The name `searxng.<your domain>` in your home DNS, pointing where your other Tockmox names point | Your computers look it up. Nothing makes this name for you |
| An administrator's sign-in to the identity provider's admin interface | One list there needs a name added (see "Do these first") |

## Turn it on in the page

### Do these first

The switch makes everything inside the cluster: the namespace, the workload, its secret key (a random one, made in
the cluster, never shown), the sign-in entry and its tile. Two things it cannot make, so a person does them:

1. **Make the DNS name** `searxng.<your domain>` (or the name you set in `host`), pointing where your other Tockmox
   names point. Without it your computer cannot find the page.
2. **Let the sign-in answer for the address.** One service in the identity provider, the **embedded outpost**,
   answers for pages that have no sign-in of their own, and it keeps a list of them. The name `tockmox-searxng` is
   not on it until a person adds it, and until then Open shows an error from the sign-in, not the search box. It
   can only be added after the switch has been on for a few minutes, because the name does not exist before then.
   How depends on your site; it is step 2 of the hand section below, and the same in the page.

Nothing else is needed: you do not seal a secret, and you do not edit the sign-in's list of blueprints (the
identity layer picks SearXNG's blueprint up by itself while the switch is on).

### Then turn it on

In the console, open **Platform > Settings** and find SearXNG under Applications. The row says what the switch adds
and what turning it off keeps (nothing is lost: SearXNG stores no data). Turn it on and press Save. Wait a few
minutes, then do the second thing above. When it is running, the row shows **Open** and **First sign-in**: press
Open and sign in with your Tockmox account. If it is not running after ten minutes, the row reads **Needs you**,
with the reason.

### Turn it off

Use the same switch and Save. SearXNG stops. The namespace, the secret key and the sign-in entry stay, so turning it
on again needs none of the above again.

## Turn it on by hand

Without the console, in your site repository. You need `kubectl` and your site repository on your computer.
Set these once, with your own values. `TOCKMOX` is your copy of the Tockmox repository.

```bash
export KUBE_CONTEXT=YOUR_CONTEXT
export SITE_REPO=YOUR_SITE_REPOSITORY_FOLDER
export TOCKMOX=YOUR_TOCKMOX_FOLDER
```

Send each change to your site repository the way you always do
([changing your site](../../docs/administration/site-forge.md#changing-your-site)). Make the DNS name first (see
"Do these first").

### 1. Add the switch

This copies one file and fills in three addresses that your site already uses.

```bash
from="$SITE_REPO/bootstrap/applications/tockmox-platform.yaml"
product="$(awk '$2 == "repoURL:" { print $3; exit }' "$from")"
version="$(awk '$1 == "targetRevision:" { print $2; exit }' "$from")"
site="$(awk '$2 == "repoURL:" { last = $3 } END { print last }' "$from")"
sed -e "s|FILL_IN_TOCKMOX_REPO|$product|" -e "s|FILL_IN_TOCKMOX_VERSION|$version|" \
  -e "s|FILL_IN_SITE_REPO|$site|" "$TOCKMOX/apps/searxng/site/searxng.yaml" > "$SITE_REPO/apps/searxng.yaml"
grep -E 'repoURL|targetRevision' "$SITE_REPO/apps/searxng.yaml"
```

**Check:** four lines, and none of them says `FILL_IN`.

Open `apps/searxng.yaml` and change `enabled: false` to `enabled: true`. **That line is the switch.** Send the
change, wait a few minutes, then look:

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Turn it on by hand}"
kubectl --context "$KUBE_CONTEXT" get namespace searxng
kubectl --context "$KUBE_CONTEXT" -n searxng get secret searxng-app
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get configmap searxng-sso-blueprint
```

**Check:** all three are found. The secret key is made for you in the cluster and is never shown. If you would
rather bring your own, seal a Secret named `searxng-app` in the namespace `searxng` with the key `secret-key`: the
chart keeps a key that is already there.

### 2. Let the sign-in answer for its address

One service in the identity provider, the **embedded outpost**, answers for pages that have no sign-in of their own.
It keeps a list of them. Which way you add SearXNG depends on your site:

- **If one of the consoles under `sso.forwardAuth.apps` is on** (Prometheus, Alertmanager, Longhorn, Traefik), your
  site owns that list. When step 1 has arrived and `searxng-sso-blueprint` is found, add this to
  `site/values/identity.yaml`. Keep every name that is there:

  ```yaml
  # site/values/identity.yaml
  sso:
    forwardAuth:
      keepProviders: [tockmox-searxng]
  ```

  **Not before the blueprint is found.** A name that does not exist yet stops the sign-in settings of every application.

- **If none of them is on,** do it by hand, once. In the identity provider's admin interface, open
  **Applications > Outposts**, edit the embedded outpost, and add `tockmox-searxng` to its applications. In its
  configuration, set `authentik_host` to `https://auth.<your domain>/` if it is empty.

### 3. Open it

Go to `searxng.<your domain>`, or press the SearXNG tile, and sign in as you do everywhere else.

**Check:** you see a search box, and a search gives results. In a private window you get the sign-in page, not the
search box.

## Let the AI chat search the web with it

One line in your `site/values/global.yaml` lets the chat console (Open WebUI) use SearXNG as its web search:

```yaml
global:
  chatWebSearch: true
```

It is off until you set it. On, three things change, and nothing else: the console is told where to search, its
network policy may reach SearXNG on port 8080, and SearXNG also answers in JSON, which the console reads. Restart the
console after changing it. Turn on SearXNG first (above): with it off, the console's search finds nothing.

**The chat's searches still reach public search engines,** the same as searches typed into SearXNG. They go through
SearXNG, so the engines see your home's public address, not who asked, but they do see the words.

## Your data

There is none. SearXNG's settings come from [chart/files/settings.yml](chart/files/settings.yml), and its cache can
be lost. So there is no database and no backup. Settings that you change in the page itself are kept in your browser.

**You get an alert** (`SearxngDown`) when SearXNG has not answered for five minutes. It asks SearXNG inside the
cluster, so it does not notice a problem with the web address or the sign-in.

## Turn it off by hand

Set `enabled: false` in `apps/searxng.yaml`. SearXNG stops. The namespace, the secret and the sign-in entry stay, and
the tile leads nowhere.

To remove it for good: take `tockmox-searxng` out of `keepProviders`, and **let that arrive before you delete
anything.** Then delete `apps/searxng.yaml`, the namespace `searxng` (this deletes its secret key) and the ConfigMap
`searxng-sso-blueprint`, and in the identity provider's admin interface the application and the provider
`tockmox-searxng`. If you sealed your own secret, delete `secrets/searxng-app.sealed.yaml` too.

## Settings

Put these under `searxng:` in `apps/searxng.yaml`, beside `enabled`. The full list is in
[chart/values.yaml](chart/values.yaml).

| Setting | What it does | Default |
|---|---|---|
| `host` | Another web address | `searxng.<your domain>` |
| `signIn.groups` | Who may search | `[tockmox-admins, tockmox-users]` |
| `webSearch` | `false` closes the way out to the internet, and then nothing is found | `true` |
| `monitoring.enabled` | Set `false` if you turned observability off | `true` |

SearXNG reaches public addresses on port 443 only. Your own network and the cluster stay closed to it.

## What SearXNG is

[SearXNG](https://github.com/searxng/searxng) is made by its own project, not by Tockmox. Tockmox runs it unchanged.
