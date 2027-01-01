<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# SearXNG: a private web search page

You type a search, SearXNG asks several search engines for you, and shows the results on one page, with no account.

**It is off until you turn it on.** Nothing here runs on its own.

> **This is new.** Turning it on, signing in, searching and the alert were tested on one throwaway machine. The
> commands below were not: the test applies the same files directly.

## What a search engine still sees

- **Your searches.** The engines see the words you searched for.
- **Your home's public address,** not which person or which device asked.

SearXNG keeps no record of the searches.

## Before you start

| You need | Why |
|---|---|
| Tockmox 0.10.0 or later, with sign-in on | SearXNG has no sign-in of its own |
| `kubectl`, `kubeseal` and `openssl` on your computer | For the commands below |
| Your site repository on your computer | You turn SearXNG on by adding a file to it |
| The name `searxng.<your domain>` in your home DNS, pointing where your other Tockmox names point | Your computers look it up |

Set these once, with your own values. `TOCKMOX` is your copy of the Tockmox repository.

```bash
export KUBE_CONTEXT=YOUR_CONTEXT
export SITE_REPO=YOUR_SITE_REPOSITORY_FOLDER
export TOCKMOX=YOUR_TOCKMOX_FOLDER
```

## Turn it on in the page

In the console, open **Platform > Settings** and find SearXNG under Applications. The row says what the switch adds
and what turning it off keeps (nothing is lost: SearXNG stores no data). Turn it on and press Save. When it is
running, the row shows **Open** and **First sign-in**: press Open and sign in with your Tockmox account. If it is not
running after ten minutes, the row reads **Needs you**, with the reason.

To turn it off, use the same switch and Save. The steps below do the same by hand, in your site repository.

## Turn it on by hand

Send each change to your site repository the way you always do
([changing your site](../../docs/administration/site-forge.md#changing-your-site)).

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
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" get namespace searxng
kubectl --context "$KUBE_CONTEXT" -n tockmox-authentik get configmap searxng-sso-blueprint
```

**Check:** both are found. SearXNG itself waits for step 2.

### 2. Make its secret

This makes a random value and seals it, so that only your cluster can read it. Nothing is shown.

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Before you start}"
kubectl --context "$KUBE_CONTEXT" create secret generic searxng-app --namespace searxng \
  --from-literal=secret-key="$(openssl rand -hex 32)" --dry-run=client -o yaml \
  | kubeseal --context "$KUBE_CONTEXT" --format yaml --controller-name sealed-secrets \
    --controller-namespace kube-system > "$SITE_REPO/secrets/searxng-app.sealed.yaml"
grep -c 'kind: SealedSecret' "$SITE_REPO/secrets/searxng-app.sealed.yaml"
```

**Check:** it prints 1 or more.

### 3. Tell the sign-in about it

Add one line to a list. **A list replaces the one before it, so keep every entry that is there.**

```yaml
# site/values/identity.yaml
authentik:
  blueprints:
    configMaps:
      - tockmox-sso-blueprints
      - searxng-sso-blueprint
```

Send steps 2 and 3 together.

### 4. Let the sign-in answer for its address

One service in the identity provider, the **embedded outpost**, answers for pages that have no sign-in of their own.
It keeps a list of them. Which way you add SearXNG depends on your site:

- **If one of the consoles under `sso.forwardAuth.apps` is on** (Prometheus, Alertmanager, Longhorn, Traefik), your
  site owns that list. When step 3 has arrived, add this to `site/values/identity.yaml`. Keep every name that is
  there:

  ```yaml
  # site/values/identity.yaml
  sso:
    forwardAuth:
      keepProviders: [tockmox-searxng]
  ```

  **Not before step 3 has arrived.** A name that does not exist yet stops the sign-in settings of every application.

- **If none of them is on,** do it by hand, once. In the identity provider's admin interface, open
  **Applications > Outposts**, edit the embedded outpost, and add `tockmox-searxng` to its applications. In its
  configuration, set `authentik_host` to `https://auth.<your domain>/` if it is empty.

### 5. Open it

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

## Turn it off

Set `enabled: false` in `apps/searxng.yaml`. SearXNG stops. The namespace, the secret and the sign-in entry stay, and
the tile leads nowhere.

To remove it for good: take `tockmox-searxng` out of `keepProviders`, and let that arrive. Take
`searxng-sso-blueprint` out of the list of step 3, and **let that arrive before you delete anything.** Then delete
`apps/searxng.yaml`, `secrets/searxng-app.sealed.yaml`, the namespace `searxng` and the ConfigMap
`searxng-sso-blueprint`, and in the identity provider's admin interface the application and the provider
`tockmox-searxng`.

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
