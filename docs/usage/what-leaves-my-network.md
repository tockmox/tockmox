---
okf_version: "0.2"
type: Explanation
title: "Privacy: what leaves my network?"
description: "What stays on your own hardware, what can connect to the internet by default or by your choice, how to stop each one, and how to check it yourself."
tags: [privacy, leaves-my-network, internet, telemetry, egress, offline]
status: stable
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Privacy: what leaves my network?

**Your chats, files and accounts are stored on your own cluster.** What you type goes to an outside company only if you add a hosted model.

**Tockmox still uses the internet.** A normal installation downloads software, and a few parts look something up. This page lists the ones we know of, and how to stop them. [What we have not checked](#what-is-not-certified-here) is at the end.

## What stays on your network

| What | Where it is kept |
|---|---|
| Your chats, and the files you add to them | The chat application's storage, on your cluster |
| Accounts and groups | The sign-in service's database, on your cluster |
| Metrics and logs | On your cluster |
| Alerts | Your own alert server, on your cluster |
| Requests to a model on your own hardware | Between your cluster and that computer |

Tockmox has no usage reporting of its own. It also turns off the reporting and update calls that we know of in the parts it is built from, and their lookup of profile pictures at Gravatar. See [what Tockmox will not do](what-you-get.md#what-tockmox-will-not-do).

## What leaves your network by default

None of these sends a chat. As with any connection, the other side sees your internet address and what you asked for.

| What connects | To | Why | How to stop it |
|---|---|---|---|
| Your machines | Public image registries, such as `docker.io`, `ghcr.io` and `quay.io` | To download the software | [Use your own copies](../deployment/airgap.md) |
| Argo CD, which installs and updates Tockmox | GitHub, and the sites that publish the charts | To read the release you chose | [Use your own copies](../deployment/airgap.md) |
| The model gateway | `raw.githubusercontent.com` | To read a public price list for hosted models, at every start | [Turn it off](#turn-off-the-lookups) |
| Grafana, the dashboards | `grafana.com` | To install its standard plugins, and to read the key that proves a plugin is genuine | [Turn it off](#turn-off-the-lookups) |
| The operating system of your machines | Its update servers, a public time server and your DNS server | Updates, the clock and finding addresses | In the operating system. For the clock, use [your own time source](../deployment/time-sync.md) |

## What leaves your network only if you choose it

| Your choice | What leaves | To stop it |
|---|---|---|
| You add a hosted model | **The whole conversation you send to that model** | Remove the model, or [allow only local models](#allow-only-local-models) |
| You keep a copy of your settings elsewhere | Your settings, with names and addresses, and the discussion of each change. Passwords in the settings are encrypted. The rest is not | Choose a place on your own network |
| You send database backups outside the cluster | Accounts, password hashes and keys. **Tockmox does not encrypt these backups** | Choose a place on your own network, or one that encrypts them |
| You turn on the [copy of the chats off the cluster](../operations/backup-restore.md#copy-the-chats-off-the-cluster) | Every chat, account and uploaded file, once a night. Encrypted to your key, unless you say that the store encrypts them | Name no destination, or choose a place on your own network |
| You turn on the [copy of the databases off the cluster](../operations/backup-restore.md#copy-the-databases-off-the-cluster) | The gateway's keys, teams and spend, and every account of the sign-in service, once a night. Protected the same way | Leave it off, or choose a place on your own network |
| You use certificates from a public issuer | The names of your Tockmox addresses. **They go on a public list, and stay there** | Keep `tockmox-ca`, the default |
| You turn on the relay for alerts on an iPhone | A signal that a message is waiting, not its text | Leave [the relay](../operations/monitoring.md#how-an-alert-reaches-you) off |
| You send alerts to email or a chat service | The text of the alerts | Leave Apprise off |
| You turn on [the model watcher](../administration/model-lifecycle.md) | Requests to model sites, such as Hugging Face | Leave it off |
| You let Tockmox manage a Mac that runs models | Requests for models and software updates | Do not set up [AI nodes](../administration/ai-nodes.md) |
| You turn on the console's update check | A request for the list of releases | Leave it off |
| You turn on Gravatar, or a person presses the Gravatar button in their own chat profile | **A code made from the email address,** sent to `gravatar.com` | Leave [profile pictures](../administration/identity.md#profile-pictures) on `initials`, and do not press the button |
| You connect a tracing tool outside your network | Who asked, when, which model, and what it cost. **Not the text,** unless you allow it. An error message can repeat a part of a question | Run [the tool](tracing.md) on your own cluster |
| You let a coding agent with a hosted model help you | [Everything the agent reads](working-with-an-agent.md#what-leaves-your-network) | Use a local model |

## Stop what leaves your network

Change these in your site repository. [Change a setting after the installation](../administration/changing-your-site.md) shows how.

### Allow only local models

In `site/values/policy.yaml`, give the model gateway no way to the internet:

```yaml
# site/values/policy.yaml
aiEgress:
  litellm:
    providerAllow: []
```

Keep any `extraEgress` that is already there. It is the way to your own model server.

**Success condition:** a local model still answers. A hosted model does not.

### Turn off the lookups

In `site/values/global.yaml`, add one line under the `global:` that is already there:

```yaml
# site/values/global.yaml
global:
  airGapped: true
```

The setting is meant for a site with no internet. In this release it stops exactly three things: the gateway's price list, Grafana's plugin installation and Grafana's key. The gateway then uses the price list that came with it.

### Check profile pictures, if you upgraded

A new installation does not ask an outside service for profile pictures. An upgrade turns the lookup off too, with one exception: **it keeps a setting that a person chose** in Authentik, the sign-in service.

1. Open `https://auth.<yourdomain>` and sign in as an administrator.
2. Open the admin interface, then **System** and **Settings**.
3. Look at **Avatars**. If it says `initials`, no picture is looked up. If it names `gravatar`, replace that with `initials`, and save.

### Stop everything

A setting asks one program to stay quiet. **Only your router or firewall can stop everything.** If you block your cluster there, it can no longer download software or updates. [Install with no internet access](../deployment/airgap.md) says what to prepare first.

## Which parts can still connect out

By default, Tockmox limits outgoing connections in two places only: the AI part, and the read-only identity for agents.

| Part | What the network rules allow |
|---|---|
| The chat | The other AI parts, sign-in and DNS. **Not the internet** |
| The model gateway | Any secure web address on the internet (port 443), until you [allow only local models](#allow-only-local-models) |
| The model gateway's database | The cluster, and addresses on your own network |
| Sign-in, monitoring, storage, networking and workflows | **Anything.** No rule limits them |
| Your own applications | **Anything,** until you add a rule |

"Anything" does not mean that they do connect. It means that no Tockmox rule would stop them. A new program can also send something in about its first second, before the rules apply. [Network containment](what-you-get.md#network-containment) has the details and the measurements.

## Check it yourself

**See where your models run.** In the Tockmox console, open **AI** and then **Budget**. The column **Where it runs** says **Your nodes** or **Hosted provider**.

**See the rules on your cluster.** On your workstation, run `kubectl -n tockmox-ai get networkpolicy`. It reads, and changes nothing.

**Success condition:** the list contains `default-deny-egress`, `allow-egress-openwebui` and `allow-egress-litellm`.

**Watch the traffic.** Look at the log of your router or firewall, and filter on the addresses of your cluster's machines. This is the only check that shows everything your cluster sends, because it does not depend on what Tockmox says.

**Read the test.** Before a change is accepted, [an automatic test](../../tools/check-cloud-egress.sh) checks that known reporting, update and picture calls are off, and that the shipped settings name no outside address.

## What is not certified here

- **The lists above are what we know of.** Nobody has watched a whole installation's traffic and compared it with this page.
- **Not examined:** other calls that LiteLLM or Open WebUI may make, parts of the monitoring stack, cert-manager, MetalLB, the database operator, ntfy, Apprise and Argo Workflows.
- **Your browser is outside these rules.** They hold for the cluster. If a chat reply contains a picture from the internet, your browser may fetch it. We have not tested this.
- The change to an Authentik that already runs was tried on one test cluster. That it then asks for no picture was tested outside a cluster. Grafana and the chat were only read in their source. The steps on this page were not run.
- The network rules need a cluster that enforces them. They were measured on one single-machine cluster with k3s.

## Next

- [The AI plane](ai-plane.md): connect a model, on your own hardware or hosted
- [Install with no internet access](../deployment/airgap.md)
- [Back up, and prove you can restore](../operations/backup-restore.md)

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
