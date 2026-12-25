---
okf_version: "0.2"
type: HowTo
title: "Optional installation steps"
description: "Side routes of the installation: publish the documentation on your own site, install a release candidate, set up sealed-secrets with the installer, make the chat key by hand, and save a log."
tags: [installation, optional, documentation, release-candidate, sealed-secrets, troubleshooting]
status: stable
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Optional installation steps

**You do not need this page to install Tockmox.** [Install Tockmox](install.md) sends you here when a part fits your situation.

The commands use the values from [set these once](install.md#set-these-once). If a value is missing, the command stops and names it.

## Publish the product documentation

Tockmox can show these pages at `docs.` and your internal domain, even without internet access. **Help** in the Tockmox console then opens them there, after a minute or two. Until you publish them, **Help** opens the same pages on GitHub, and the `docs.` address says "The documentation is not on this site yet".

Wait until `tockmox-platform` says `Healthy`. This needs **Python 3.11 or newer**: check with `python3 --version`. On Debian or Ubuntu, first run `sudo apt-get install -y python3-venv`. **On Ubuntu 22.04,** which has Python 3.10, run `sudo apt-get install -y python3.11 python3.11-venv` instead, and write `python3.11 -m venv` in place of `python3 -m venv` in the block.

**WORKSTATION**

```sh
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
cd "$TOCKMOX"
python3 -m venv .venv-docs && . .venv-docs/bin/activate
pip install -r docs-site/requirements.txt
./install/tockmox-install.sh publish-docs --context "$KUBE_CONTEXT" --config tockmox.yaml --wait 600
```

If it warns that the documentation generator is missing, nothing else is affected. [Publishing the product documentation](../administration/serving-static-sites.md#publishing-the-product-documentation) has the details.

## Install a release candidate

**Are you installing a release candidate,** a release whose name ends in `-rc` and a number? Then name the console's image after [step 1c](install.md#1c-generate-the-site-repository), before you publish. Otherwise the Tockmox console does not start, because the candidate asks for the image of the final release, which does not exist yet. In `$SITE_REPO/site/values/ai.yaml`, find the line `tockmoxUi:`. Directly under it, add a line that starts with **two spaces**: `image: ghcr.io/tockmox/tockmox-ui:` followed by the candidate's name **without the `v`**. For a candidate named `v0.9.0-rc3`, it looks like this:

```yaml
tockmoxUi:
  image: ghcr.io/tockmox/tockmox-ui:0.9.0-rc3
  config:
```

When you move to another candidate, change the line to that candidate's name. When you move to the final release, remove it. Otherwise the old console keeps running.

## Let the installer set up sealed-secrets

**Only for a cluster with no sealed-secrets.** If you followed the preparation pages you have it, and this command refuses.

It installs sealed-secrets, makes the encrypted key backup and creates the credentials, all in one. Do it **instead of** the parts "Create the credentials" and "Back up the cluster's key". Make your [backup key](install.md#make-a-key-for-your-backups) first.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
: "${AGE_PUBLIC_KEY:?export the age public key the backup is encrypted to}"
"$TOCKMOX/install/tockmox-install.sh" bootstrap-secrets --mode new \
  --site "$SITE_REPO" --context "$KUBE_CONTEXT" \
  --backup-out "$HOME/tockmox-backup/sealed-secrets-key.enc" --age-recipient "$AGE_PUBLIC_KEY" \
  --dry-run
```

This shows the plan. To run it, remove `--dry-run` and the `\` before it. It asks the same questions as the other scripts.

To rebuild a lost cluster from a key backup, use `--mode recover`: see [escrow the sealed-secrets key](../operations/sealed-secrets-key-escrow.md).

## Make the chat key by hand

**Only if the job failed, or you turned it off with `modelGateway.consoleKey.enabled: false`.** Read the job's whole log first. It names what failed.

1. Wait until the gateway is `Running`.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get pods | grep litellm
    ```

2. Ask the gateway for a key.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    kubectl --context="$KUBE_CONTEXT" -n tockmox-ai exec -i deploy/tockmox-ai-litellm -- python3 - <<'PY'
    import json, os, urllib.error, urllib.request
    req = urllib.request.Request("http://127.0.0.1:4000/key/generate",
        data=json.dumps({"key_alias": "open-webui"}).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + os.environ["PROXY_MASTER_KEY"]})
    try:
        print(urllib.request.urlopen(req, timeout=30).read().decode())
    except urllib.error.HTTPError as e:
        raise SystemExit("HTTP %d: %s" % (e.code, e.read().decode()))
    PY
    ```

3. **YOU SUPPLY:** copy the value after `"key":` from the answer. The next command asks for it and does not show it.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    printf 'gateway key (sk-...): '; read -rs GW_KEY; echo
    printf 'bytes read: %s\n' "$(printf '%s' "$GW_KEY" | wc -c | tr -d ' ')"
    [ -n "$GW_KEY" ] || echo "STOP: nothing was read, no Secret will be created"
    [ -n "$GW_KEY" ] && printf '%s' "$GW_KEY" | kubectl --context="$KUBE_CONTEXT" -n tockmox-ai \
      create secret generic tockmox-openwebui-gateway --from-file=api-key=/dev/stdin
    unset GW_KEY
    ```

**Success condition:** `bytes read:` is more than 0, and the `open-webui` pod changes to `Running`.

If you set `modelLifecycle.productionKeys.defaultModels`, this key sees only those models: see [the chat key](install-notes.md#the-chat-key).

## Save the log of the workflows server

This saves what the `tockmox-devops` server says, before the message disappears:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
{ date -u +%FT%TZ
  kubectl --context="$KUBE_CONTEXT" -n tockmox-devops get pods
  echo "--- current container"
  kubectl --context="$KUBE_CONTEXT" -n tockmox-devops \
    logs deploy/tockmox-devops-argo-workflows-server --tail=3
  echo "--- previous container (the crashed one, if there was a crash)"
  kubectl --context="$KUBE_CONTEXT" -n tockmox-devops \
    logs deploy/tockmox-devops-argo-workflows-server --previous --tail=3
} 2>&1 | tee -a tockmox-devops-first-sight.log
```

An error about "no previous container" only means that it has not restarted.

## What is not certified here

- Letting the installer set up sealed-secrets (`--mode new`) was tested with stand-ins, not on a live cluster.

## Next

Go back to [Install Tockmox](install.md), or on to [sign in for the first time](../usage/getting-started.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
