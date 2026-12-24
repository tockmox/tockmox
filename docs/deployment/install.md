---
okf_version: "0.2"
type: HowTo
title: "Install Tockmox"
description: "Where both preparation paths converge: generate a site repository, publish it to the built-in forge (the default) or your own, mint credentials, apply the bootstrap, and close the two states preparation deliberately left open."
tags: [installation, deployment, gitops, argocd, sealed-secrets, walkthrough]
status: stable
generated:
  by: hand
  at: 2026-09-01
tockmox:
  classification: public
  audience: [operator]
---

# Install Tockmox

This page installs Tockmox on a cluster you have prepared. At the end, the whole platform is running. You then create your account on the [next page](../usage/getting-started.md).

| Phase | What happens | Does it change your cluster? |
|---|---|---|
| [1. Generate](#phase-1--generate-your-site-repository) | You answer a few questions. The installer writes your settings into a folder, your **site repository** | No |
| [2. Publish](#phase-2--publish-it) | Only if you use your own Git server | No |
| [2.5. Create credentials](#phase-25--mint-your-credentials) | Scripts create and encrypt your passwords, then put your site repository on the Git server that Tockmox runs for you | Yes |
| [3. Apply](#phase-3--apply) | You apply one file, and ArgoCD installs everything else | Yes |

**Time:** about 45 to 75 minutes. In two test walks, the commands and the waiting took about 20 minutes. The rest is an estimate of your reading.

[Why the installation works this way](install-notes.md) has the reasons and the measurements. You do not need it to finish.

## Before you begin

### What you are assumed to have

You finished [prepare a fresh cluster](fresh-install.md) or [prepare a cluster you already have](existing-cluster.md), so you have:

- a cluster with every node `Ready`, and the storage packages on each node;
- ArgoCD 2.6 or newer, and sealed-secrets with its key backed up;
- your [four settings](prerequisites.md#3-decide-four-settings), written down;
- a clone of Tockmox, [checked and switched to the release you want](verify.md).

**Not sure how well tested your setup is?** See [deployment shapes](deployment-shapes.md). **Installing in virtual machines?** Read [virtual machines](virtual-machines.md) first.

### Tools this page needs, and preparation did not install

| Tool | How to check it |
|---|---|
| `kubectl`, `git` and `helm`, from [prerequisites](prerequisites.md#4-get-your-workstation-ready) | `kubectl version --client && git --version && helm version --short` |
| `kubeseal`, the same version as your cluster's sealed-secrets | You install it [below](#install-kubeseal) |
| `openssl` | `openssl version` |
| `age` and `age-keygen` | `age --version && age-keygen --version` |
| `python3`, `curl` and `tar` | `python3 --version && curl --version && tar --version` |
| `dig` | `dig -v` |

**Is one missing?** [Prerequisites](prerequisites.md#4-get-your-workstation-ready) has the command that installs it.

**Do not want to install them?** The [install kit](install-kit.md) has all of them except `dig` in one container. With the kit, type `./tockmox-kit` wherever this page says `install/tockmox-install.sh`.

### Set these once

**YOU SUPPLY:**

- `YOUR_TOCKMOX_CLONE_PATH`: the full path of your Tockmox clone.
- `YOUR_SITE_REPO_URL`: **with the built-in Git server, do not replace it.** Run the line exactly as it is. The value is then only a placeholder, and nothing you run uses it. On your own Git server, enter the address of your site repository.

**WORKSTATION**

```bash
export KUBE_CONTEXT="$(kubectl config current-context)"
export SITE_REPO_URL=YOUR_SITE_REPO_URL
export TOCKMOX=YOUR_TOCKMOX_CLONE_PATH

kubectl config view --minify --context="$KUBE_CONTEXT" \
  -o jsonpath='{.clusters[0].cluster.server}{"\n"}'
ls "$TOCKMOX/install/tockmox-install.sh" "$TOCKMOX/tools/mint-secrets.sh"
```

**Success condition:** the first line is the address of the cluster you prepared. The next two lines are script paths, with no error. **Check the address, not only the name.** Installing on the wrong cluster cannot be undone.

**These values last only in this terminal.** If you open a new one, run this block again, and also `export SITE_REPO="$TOCKMOX/tockmox-site"` once step 1c is done. If a value is missing, commands on this page stop with a message that names it.

### Confirm the handoff, in one block

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get nodes
kubectl --context="$KUBE_CONTEXT" -n argocd get deployment argocd-server \
  -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'
kubectl --context="$KUBE_CONTEXT" get deployment -A -l app.kubernetes.io/name=sealed-secrets \
  -o jsonpath='{range .items[*]}{.status.readyReplicas}{"\n"}{end}'
kubectl --context="$KUBE_CONTEXT" get storageclass
kubectl --context="$KUBE_CONTEXT" get pods -A \
  | grep -Ei 'metallb|kube-vip|purelb|svclb' \
  || echo "no LoadBalancer controller running"
```

**Success condition:**

| Output | What it must show |
|---|---|
| Nodes | Every node `Ready` |
| ArgoCD's image | A version of `v2.6` or newer |
| sealed-secrets | `1` |
| Storage classes | On k3s: `local-path`, marked `(default)` |
| Load balancer | On a fresh cluster: `no LoadBalancer controller running`. On a cluster you already had: one at most |

**If a line is different, go back to your preparation page.** These problems are harder to recognise later.

### Install `kubeseal`

`kubeseal` encrypts your credentials. It has to match the version that runs in your cluster, so this asks the cluster first. It works on Linux and macOS. It checks the download before it installs it, and asks for your password to install it in `/usr/local/bin`.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
KUBESEAL_VERSION="$(kubectl --context="$KUBE_CONTEXT" get deployment -A \
  -l app.kubernetes.io/name=sealed-secrets \
  -o jsonpath='{.items[0].spec.template.spec.containers[0].image}' \
  | sed 's/@.*//; s/.*://; s/^v//; s/-.*//')"
KUBESEAL_OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
KUBESEAL_ARCH="$(uname -m | sed 's/x86_64/amd64/; s/aarch64/arm64/')"
KUBESEAL_FILE="kubeseal-$KUBESEAL_VERSION-$KUBESEAL_OS-$KUBESEAL_ARCH.tar.gz"
KUBESEAL_URL="https://github.com/bitnami-labs/sealed-secrets/releases/download/v$KUBESEAL_VERSION"
echo "installing $KUBESEAL_FILE"
( cd "$(mktemp -d)" \
  && curl -fsSLO "$KUBESEAL_URL/$KUBESEAL_FILE" \
  && curl -fsSL "$KUBESEAL_URL/sealed-secrets_${KUBESEAL_VERSION}_checksums.txt" \
     | grep " $KUBESEAL_FILE\$" > checksum.txt \
  && { sha256sum -c checksum.txt 2>/dev/null || shasum -a 256 -c checksum.txt; } \
  && tar -xzf "$KUBESEAL_FILE" kubeseal \
  && sudo mkdir -p /usr/local/bin \
  && sudo install -m 0755 kubeseal /usr/local/bin/kubeseal \
  && echo "kubeseal installed" )
```

**Success condition:** it prints the file's name with `OK`, and then `kubeseal installed`.

- **`FAILED`:** the download is damaged or was changed. Nothing was installed. Run it again, and stop if it fails twice.
- **The name has no version in it,** as in `kubeseal--linux`: sealed-secrets was not found in your cluster. Go back to [install sealed-secrets](fresh-install.md#7-install-sealed-secrets-with-your-own-key), and check that it runs.
- **`404`, and the name has a version:** there is no file for exactly that version. Take one from the [releases page](https://github.com/bitnami-labs/sealed-secrets/releases) whose first two numbers are the same.

Now compare the two versions:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubeseal --version
kubectl --context="$KUBE_CONTEXT" get deployment -A -l app.kubernetes.io/name=sealed-secrets \
  -o jsonpath='{range .items[*]}{.spec.template.spec.containers[0].image}{"\n"}{end}'
```

**Success condition:** the first two parts of both version numbers are the same. For example, `0.40.1` and `0.40.0` match, and `0.39.1` and `0.40.0` do not. If they differ, an older `kubeseal` was already on your computer: run `command -v kubeseal` to see where, remove it, and run the block above again. A mismatch may show up only days later: see [secrets](../administration/secrets.md#keep-kubeseal-at-the-controllers-version).

<a id="ignore-the-next-steps-on-the-screen"></a>

## Follow this page, not the lists on the screen

Three scripts on this page end with a list of next steps. The lists are short, and they cover every kind of installation. **This page has the same steps in the order that fits yours, so follow the page.** Read the warnings and errors above each list as usual.

| The script | What its list says | Where it is on this page |
|---|---|---|
| `tockmox-install.sh`, in step 1c | "Next steps", 0 to 7 | Step 0 is [phase 2.5](#phase-25--mint-your-credentials). Step 0b is [step 1f](#1f-name-each-nodes-gateway-address-for-the-policy-layer). The others are in phases 2.5 and 3 |
| `mint-secrets.sh`, in phase 2.5 | "NEXT": store the credentials, and back up the key | The next two parts of phase 2.5. With the built-in Git server, you do not commit anything yourself |
| `bootstrap-secrets`, in phase 2.5 | "Next": publish the site, then apply `root.yaml` | [Publish](#publish-to-the-built-in-forge), and then [phase 3](#phase-3--apply) |

**Do not run `bootstrap-secrets --mode new`** on a cluster you prepared with these pages. It is for a cluster with no sealed-secrets, and it refuses on yours. This page uses `--mode reuse`. Release candidates up to `v0.9.0-rc3` still print `--mode new` first.

**Never save the cluster's key unencrypted,** whatever a script offers. In release candidates up to `v0.9.0-rc3`, `mint-secrets.sh` still prints a command that writes `sealed-secrets-key-BACKUP.yaml` to your home folder. **Do not run it.** Whoever has that file can read all your credentials.

## Where each command runs

Everything runs on your **WORKSTATION**. One optional step, in phase 3, runs on a **NODE**. The line above each command says which.

## Phase 1 ... generate your site repository

Your site repository holds your settings, apart from Tockmox itself. That is why an upgrade does not overwrite them.

<a id="precondition-the-cluster-must-be-able-to-read-the-tockmox-repository"></a>

### Check that Tockmox can be downloaded

Your cluster downloads Tockmox from GitHub. Run this on the same network as the cluster:

**WORKSTATION**

```bash
git ls-remote https://github.com/tockmox/tockmox.git refs/tags/v0.9.0
```

**Are you installing a different release,** such as a release candidate? Put its name in place of `v0.9.0`.

**Success condition:** it prints one long number and `refs/tags/v0.9.0`. If it prints nothing, asks for a user name or fails, the cluster cannot download Tockmox either. For a cluster with no internet access, see [install with no internet access](airgap.md#5-serve-both-git-repositories-inside-the-boundary--required).

### 1a. Choose interactive or a config file

**Use the config file.** You can check it before anything is written, and run it again later.

1. Copy the example and open it in your editor.

    **WORKSTATION**, from the root of your Tockmox clone.

    ```bash
    : "${TOCKMOX:?export TOCKMOX first, see Set these once}"
    cd "$TOCKMOX"
    cp install/tockmox.yaml.example tockmox.yaml
    $EDITOR tockmox.yaml
    ```

    If nothing opens, open `tockmox.yaml` in your Tockmox folder with any text editor.

2. **YOU SUPPLY:** fill in these four settings, and save.

    | Setting | What to enter | Example |
    |---|---|---|
    | `site.name` | A name for this installation: lowercase letters, digits and hyphens | `home` |
    | `global.internalDomain` | Your internal domain | `int.example.com` |
    | `global.lanCIDR` | Your LAN range. Too small breaks parts of the platform, and too large lets too much in | `192.0.2.0/24` |
    | `addressPool.range` | Your free addresses: inside the LAN range, outside the DHCP range | `192.0.2.200-192.0.2.209` |

3. Check `revision`, under `tockmox:`. It is the release that gets installed, and it **has to be the one you [verified](verify.md#1-verify-the-signed-tag)**. If you switched your clone to another release, enter that name here, such as `v0.9.0`. The `v` belongs to it.

4. Leave these two as they are, unless you have a reason:

    | Setting | The example says | Change it only if |
    |---|---|---|
    | `global.certIssuer` | `tockmox-ca`: Tockmox makes its own certificates | You have [your own certificate issuer](../administration/tls-and-trust.md). **Never leave it empty if you want single sign-on:** everything looks healthy, and sign-in fails |
    | `site.forge` | `built-in`: Tockmox runs a Git server for your site repository | You want to use your own. Set `external`, and follow [bring your own forge](#bring-your-own-forge) |

**Would you rather be asked?** Run this instead, and answer the same questions. You skip the check in step 1b.

**WORKSTATION**, from the root of your Tockmox clone.

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
cd "$TOCKMOX" && ./install/tockmox-install.sh
```

Then run `export SITE_REPO="$TOCKMOX/tockmox-site"`. If you gave another answer to `Write site repo to`, use the full path of that folder instead. Go on with the **second** command of [step 1c](#1c-generate-the-site-repository), the one that checks the result.

### 1b. Preflight before writing anything ... config-file route only

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
cd "$TOCKMOX" && ./install/tockmox-install.sh --config tockmox.yaml --dry-run
```

**Success condition:** it ends with lines like these:

```
  ✓ revision v0.9.0 resolves in https://github.com/tockmox/tockmox.git
  ✓ settings valid
  ! dry-run: nothing will be written
  ✓ installer finished. Nothing was applied to your cluster.
```

Fix any line that starts with `✗`, and run it again. This check does not look at your cluster.

### 1c. Generate the site repository

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
cd "$TOCKMOX" && ./install/tockmox-install.sh --config tockmox.yaml
export SITE_REPO="$TOCKMOX/tockmox-site"
```

If you changed `site.path` in the file, put that path in the last line instead.

Read any line that starts with `!`. It is a warning, and the installer goes on after it.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
ls "$SITE_REPO/bootstrap/root.yaml"
ls "$SITE_REPO/site/values/"
```

**Success condition:** it lists `root.yaml`, then `global.yaml` and one file for each part of Tockmox.

**One warning is expected on a cluster you prepared with these pages:** `local-path is node-local: a rescheduled pod loses its data`. It is about your cluster's default storage. Tockmox does not use that default: its settings name the storage for each part. **The warning is still true for metrics and logs.** They stay on one node's disk on purpose, so if you lose that node, you lose their history. You do not have to change anything. [Storage](../administration/storage.md) has the reasons.

The script also prints a list named "Next steps". [Follow this page instead](#follow-this-page-not-the-lists-on-the-screen).

**Are you installing a release candidate,** a release whose name ends in `-rc` and a number? Then name the console's image now. Otherwise the Tockmox console does not start, because the candidate asks for the image of the final release, which does not exist yet. In `$SITE_REPO/site/values/ai.yaml`, find the line `tockmoxUi:`. Directly under it, add a line that starts with **two spaces**: `image: ghcr.io/tockmox/tockmox-ui:` followed by the candidate's name **without the `v`**. For a candidate named `v0.9.0-rc3`, it looks like this:

```yaml
tockmoxUi:
  image: ghcr.io/tockmox/tockmox-ui:0.9.0-rc3
  config:
```

When you move to another candidate, change the line to that candidate's name. When you move to the final release, remove it. Otherwise the old console keeps running.

**Does your cluster already have a load balancer that you want to keep?** On a cluster you prepared with these pages, the answer is no. If yes, turn Tockmox's off now: in `$SITE_REPO/site/values/platform.yaml`, set `enabled: false` for `metallb` under `apps:`. If the file already has an `apps:` part, add to it. **Two load balancers compete, and one fails silently.** [Check 2](existing-cluster.md#check-2-exactly-one-loadbalancer-controller) shows the setting.

<a id="1d-set-the-longhorn-replica-counts--three-or-more-nodes-only"></a>

### 1d. Set the Longhorn replica counts ... three or more nodes only

**One machine? Go to [step 1e](#1e-name-your-first-model--required-for-chat).**

This prints how many nodes you have:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get nodes --no-headers | wc -l
```

If it is 3 or more, add these lines at the end of `$SITE_REPO/site/values/platform.yaml`. They keep three copies of your data, on three machines. Without them there is one copy, and losing its machine loses the data.

```yaml
longhorn:
  persistence:
    defaultClassReplicaCount: 3
  defaultSettings:
    defaultReplicaCount: 3
    replicaSoftAntiAffinity: false
```

Then check it:

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
grep -A5 '^longhorn:' "$SITE_REPO/site/values/platform.yaml"
```

**Success condition:** it prints the lines you added. After phase 3, check that they took effect:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get storageclass longhorn \
  -o jsonpath='{.parameters.numberOfReplicas}{"\n"}'
kubectl --context="$KUBE_CONTEXT" -n tockmox-platform get configmap \
  longhorn-default-setting \
  -o jsonpath='{.data.default-setting\.yaml}{"\n"}' | grep replica
```

**Success condition, after phase 3:** the first command prints `3`, and the second includes `replica-soft-anti-affinity: false`. These two commands come from reading the charts and have not been run on a live cluster. If you change these values later, Longhorn's source says that the live setting changes too. We have not watched that happen, so also read the live setting: `kubectl --context="$KUBE_CONTEXT" -n tockmox-platform get settings.longhorn.io default-replica-count`.

<a id="1e-point-the-ai-plane-or-leave-it-unset"></a>

### 1e. Name your first model ... Required for chat

**Do this now if you want chat.** Chat has no models until you name one. On the built-in Git server, the same change needs a pull request and an approval after you publish: see [change a setting after the installation](../administration/changing-your-site.md).

**For a model server on your network** (llama.cpp, LM Studio, vLLM or similar):

**YOU SUPPLY:** its IP address, its port, and the model's name. Open `http://` followed by the address and `/v1/models` to see the names.

1. Add this at the end of `$SITE_REPO/site/values/ai.yaml`, with your own values. **If the file already has a line that starts with `litellm:`, add to that part.** A second one silently replaces the first.

    ```yaml
    litellm:
      proxy_config:
        model_list:
          - model_name: local-chat                    # the name chat shows
            litellm_params:
              model: openai/YOUR_MODEL_ID             # keep the openai/ prefix
              api_base: http://192.0.2.10:8080/v1     # your server
              api_key: no-auth                        # keep this line: see below
    ```

    **Keep the `api_key` line, although your server needs no key.** Without it, the model gateway refuses to send anything, and the first chat message fails with `The api_key client option must be set`. The word `no-auth` is not a password. A server that checks no key ignores it.

    **Does your server need a key?** Do not write it here, because this file goes into Git. Store it as described for a hosted provider below, and use `api_key: os.environ/PROVIDER_KEY`.

2. Let Tockmox reach that server. Add this at the end of `$SITE_REPO/site/values/policy.yaml`, with the same address and port:

    ```yaml
    aiEgress:
      litellm:
        extraEgress:
          - to: [{ipBlock: {cidr: 192.0.2.10/32}}]    # your server
            ports: [{protocol: TCP, port: 8080}]
    ```

    Without this, nothing reports an error, and chat messages time out.

    **If you use only local models,** also add `providerAllow: []` there, on the line above `extraEgress:` and with the same indent. The model gateway can then reach nothing outside the AI namespace except the cluster's DNS and the servers you list. This does not make the site offline: [other parts can still connect out](../usage/what-you-get.md#network-containment).

**For a hosted provider,** which means that conversations leave your network:

1. In `ai.yaml`, use the first block above, with these changes: leave out `api_base`, set `model: <provider>/<model>`, and change the last line to `api_key: os.environ/PROVIDER_KEY`. Directly under `litellm:`, add `environmentSecrets: [my-provider-key]`.
2. In [phase 2.5](#phase-25--mint-your-credentials), before you publish, [encrypt a Secret](../administration/secrets.md#sealing-one) into `secrets/`. Name it `my-provider-key`, in namespace `tockmox-ai`, with one entry named `PROVIDER_KEY`.

Read [the egress question](../usage/ai-plane.md#the-egress-question-if-you-add-a-hosted-provider) first. [The AI plane](../usage/ai-plane.md) has more choices, such as running models inside the cluster.

**Success condition:** `ai.yaml` names at least one model, that model has an `api_key` line, and `policy.yaml` has the address of a server on your network.

### 1f. Name each node's gateway address for the policy layer

Tockmox's network rules need the internal addresses of your nodes. This command finds them and adds them to your settings. **Run it once.** A second run adds them again.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
cd "$TOCKMOX" && ./install/tockmox-install.sh --print-netpol-node-sources \
  --context "$KUBE_CONTEXT" >> "$SITE_REPO/site/values/policy.yaml"
```

Then check it:

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
grep -A1000 '^platformNetpol:' "$SITE_REPO/site/values/policy.yaml" | grep -c '/31'
```

**Success condition:** it prints the number of nodes you have.

- **If you add a node later,** replace the block in `policy.yaml` with a new one. A node that is missing from it has trouble that looks unrelated, such as volumes that do not attach.
- **If it says `no IPv4 podCIDR on node(s)`,** your cluster's network does not give each node its own range. See [when the node list cannot be made](install-notes.md#when-the-node-list-cannot-be-made). The way around it removes protection.
- **If a database of your own backs up to Tockmox's storage,** see [your own databases](install-notes.md#your-own-databases). Without a setting there, its backups stop silently.

## Phase 2 ... publish it

**Using the built-in Git server, which is the default? Go to [phase 2.5](#phase-25--mint-your-credentials).** It publishes for you, at the end of that phase.

### Bring your own forge

**Only if you set `site.forge: external`.** You need the empty repository from [create your site repository](fresh-install.md#create-your-site-repository), and its address in `SITE_REPO_URL`. The address must be exactly the one ArgoCD will use, with `.git` at the end if it has one.

#### 2a. Push it

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${SITE_REPO_URL:?export SITE_REPO_URL first, see Set these once}"
cd "$SITE_REPO"
git init -b main && git add -A
git commit -m "initial Tockmox site configuration"
git remote add origin "$SITE_REPO_URL"
git push -u origin main
```

Then check it:

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
git -C "$SITE_REPO" status -sb | head -1
git -C "$SITE_REPO" remote -v
```

**Success condition:** the first line is `## main...origin/main`. If it is only `## main`, or `## master`, the push failed. Look for the error above.

#### 2b. Replace the repository placeholder

The installer left a placeholder where your repository's address goes. This replaces it everywhere.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${SITE_REPO_URL:?export SITE_REPO_URL first, see Set these once}"
cd "$SITE_REPO"
git grep -l PLACEHOLDER_SITE_REPO_URL | while IFS= read -r f; do
  sed "s|PLACEHOLDER_SITE_REPO_URL|$SITE_REPO_URL|g" "$f" > "$f.tmp" \
    && mv "$f.tmp" "$f"
done
git commit -am "point Applications at this repo" && git push
```

Then check it:

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${SITE_REPO_URL:?export SITE_REPO_URL first, see Set these once}"
git -C "$SITE_REPO" grep -l PLACEHOLDER_SITE_REPO_URL \
  || echo "no file still carries the placeholder"
git -C "$SITE_REPO" grep -l "$SITE_REPO_URL" | wc -l
```

**Success condition:** it prints `no file still carries the placeholder`, then the number of files the installer named in step 1c. With every part of Tockmox turned on, that is 13.

<a id="2c-give-argocd-a-credential--private-repositories-only"></a>

#### 2c. Give ArgoCD a credential ... private repositories only

This tells you whether ArgoCD needs a credential:

**WORKSTATION**

```bash
: "${SITE_REPO_URL:?export SITE_REPO_URL first, see Set these once}"
git ls-remote "$SITE_REPO_URL" >/dev/null 2>&1 \
  && echo "public: skip this step" \
  || echo "private: do this step"
```

If you know that the repository is private, do this step whatever it prints. Your workstation may have a saved login that the cluster does not have.

**YOU SUPPLY:** the read-only token from your preparation. The command asks for it and does not show it.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
: "${SITE_REPO_URL:?export SITE_REPO_URL first, see Set these once}"
printf 'read-only token: '; read -rs READ_ONLY_TOKEN; echo
printf 'bytes read: %s\n' "$(printf '%s' "$READ_ONLY_TOKEN" | wc -c | tr -d ' ')"
[ -n "$READ_ONLY_TOKEN" ] || echo "STOP: nothing was read, no Secret will be created"
[ -n "$READ_ONLY_TOKEN" ] && kubectl --context="$KUBE_CONTEXT" -n argocd create secret generic tockmox-site-repo \
  --from-literal=type=git \
  --from-literal=url="$SITE_REPO_URL" \
  --from-literal=username=git \
  --from-literal=password="$READ_ONLY_TOKEN"
kubectl --context="$KUBE_CONTEXT" -n argocd label secret tockmox-site-repo \
  argocd.argoproj.io/secret-type=repository
unset READ_ONLY_TOKEN
```

Then check it:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n argocd get secret tockmox-site-repo \
  -o jsonpath='{.metadata.labels}{"\n"}'
kubectl --context="$KUBE_CONTEXT" -n argocd get secret tockmox-site-repo \
  -o jsonpath='{.data.password}' | base64 -d | wc -c | tr -d ' '
```

**Success condition:** the first line includes `argocd.argoproj.io/secret-type: repository`. The second is **more than 0**. If it is 0, the token was not pasted: delete the Secret with `kubectl --context="$KUBE_CONTEXT" -n argocd delete secret tockmox-site-repo`, and do this step again.

Do not put this credential in Git. It is what opens the repository.

## Phase 2.5 ... mint your credentials

Tockmox needs its own passwords and keys. Scripts create them, and encrypt them so that only your cluster can read them. **Do not skip this phase.** ArgoCD would report `Synced`, and parts of the platform would wait forever.

You do four things: make a key for your backups, create the credentials, back up the cluster's key, and publish.

### Make a key for your backups

`age` encrypts the backups you are about to make. Run these on your workstation, one at a time:

1. `mkdir -p "$HOME/tockmox-backup"`
2. `age-keygen -o "$HOME/tockmox-backup/age-identity.txt"`
3. `export AGE_PUBLIC_KEY="$(age-keygen -y "$HOME/tockmox-backup/age-identity.txt")"`
4. `echo "$AGE_PUBLIC_KEY"`

**Success condition:** the last command prints a line that starts with `age1`.

**`age-identity.txt` opens your backups. If you lose it, they are useless.** You move it to a safe place at the end of this phase. In a new terminal, run number 3 again.

<a id="the-manual-route-mint-secretssh"></a>

### Create the credentials

**YOU SUPPLY:** a password for alerts. You type it into your phone later, so choose one you can type, and save it in your password manager.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
cd "$SITE_REPO"
"$TOCKMOX/tools/mint-secrets.sh" --context "$KUBE_CONTEXT" --dry-run
"$TOCKMOX/tools/mint-secrets.sh" --context "$KUBE_CONTEXT"
```

The first script line shows what will be created. The second creates it, and asks you:

1. `Seal against <name> (API server <address>)? [y/N]` Compare the **address** with the one you checked in [set these once](#set-these-once). If it is the same, enter `y`. If not, enter `n`: nothing is created. The name alone proves nothing, because on k3s it is usually `default` for every cluster. In release candidates up to `v0.9.0-rc3`, the question shows only the name. Then run the block in [set these once](#set-these-once) again, and check the address there.
2. `password (empty to skip ntfy):` Enter your alert password. Nothing appears while you type. Do not leave it empty, or **no alert will ever reach you.**
3. `again:` Enter it once more.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
ls "$SITE_REPO/secrets/"
```

**Success condition:** the folder has every file that the script listed under `MINTED`.

Below that, the script prints a list named `NEXT`. [Follow this page instead](#follow-this-page-not-the-lists-on-the-screen). The next part makes the key backup that the list asks for, encrypted.

Read the list under `NOT MINTED` too. Items that say `not requested` are for optional parts, and are normal. **If `tockmox-ntfy-auth` is there, alerts will not work.** The line says why. Fix that, and run the block again: it keeps the files you already have.

Two options, if you changed the defaults: add `--without-litellm` if you turned the model gateway off, and `--with-apprise` if you turned Apprise on.

**On your own Git server,** send the files there now. They are encrypted, so this is safe:

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
cd "$SITE_REPO"
git add secrets/ && git commit -m "sealed credentials" && git push
```

### Back up the cluster's key, encrypted

This saves the key that opens all those credentials. It installs nothing, and it does not change the files you just made.

**If you added an option above, add it here too.** This command also creates any credential that is missing, so without `--without-litellm` it would make the ones you left out.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
: "${AGE_PUBLIC_KEY:?export the age public key the backup is encrypted to}"
"$TOCKMOX/install/tockmox-install.sh" bootstrap-secrets --mode reuse \
  --site "$SITE_REPO" --context "$KUBE_CONTEXT" \
  --backup-out "$HOME/tockmox-backup/sealed-secrets-key.enc" --age-recipient "$AGE_PUBLIC_KEY"
```

It asks you to type three things that it shows on the screen: the context name, the API server address, and the controller's name. The last one is `kube-system/sealed-secrets` if you followed [prepare a fresh cluster](fresh-install.md#7-install-sealed-secrets-with-your-own-key). Check each before you type it.

Then check that the backup opens: `age -d -i "$HOME/tockmox-backup/age-identity.txt" "$HOME/tockmox-backup/sealed-secrets-key.enc" | grep -c 'tls.key'`

**Success condition:** the script prints `Done`, with a line that names your key backup, and the check prints 1 or more. The lines after `Next` are the next parts of this page.

<a id="the-bootstrap-route-bootstrap-secrets"></a>

**No sealed-secrets on your cluster yet?** Then you did not follow the preparation pages. See [let the installer set up sealed-secrets](#let-the-installer-set-up-sealed-secrets).

### Publish to the built-in forge

**Only with the built-in Git server, the default.** On your own Git server, go to [phase 3](#phase-3--apply).

**Stop for a moment if you are the only administrator.** After this step, a change you push yourself needs an approval, which you give in the Tockmox console. Finish [step 1e](#1e-name-your-first-model--required-for-chat) first if you want chat, and read [if you are the only admin](../administration/site-forge.md#if-you-are-the-only-admin).

1. See what will happen. This changes nothing.

    **WORKSTATION**

    ```bash
    : "${SITE_REPO:?export SITE_REPO first, see 1c}"
    : "${TOCKMOX:?export TOCKMOX first, see Set these once}"
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    : "${AGE_PUBLIC_KEY:?export the age public key the backup is encrypted to}"
    "$TOCKMOX/install/tockmox-install.sh" bootstrap-forge \
      --site "$SITE_REPO" --context "$KUBE_CONTEXT" \
      --kit-out "$HOME/tockmox-backup/tockmox-recovery-kit.tar.age" --age-recipient "$AGE_PUBLIC_KEY" \
      --sealing-key-backup "$HOME/tockmox-backup/sealed-secrets-key.enc" \
      --dry-run
    ```

2. Run the same command for real. Remove the last line, `--dry-run`, and also the `\` at the end of the line above it. It asks you to type the context name and the API server address again.

**Success condition:** under `Done`, the first line is:

```
  ✓ the built-in forge holds tockmox/site; ArgoCD reads it at http://tockmox-forge-http.tockmox-forge.svc.cluster.local:3000/tockmox/site.git
```

Then check it:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n argocd get secret tockmox-site-repo \
  -o jsonpath='{.metadata.labels}{"\n"}'
ls -l "$HOME/tockmox-backup/tockmox-recovery-kit.tar.age"
```

**Success condition:** the first line includes `argocd.argoproj.io/secret-type: repository`, and the recovery kit file is listed.

Two messages are normal here: a warning that there is no off-site copy, and a note that the sign-in is connected later.

**Running it again is safe,** but give `--kit-out` a new file name. It never overwrites a recovery kit.

### Move your backups to a safe place

`$HOME/tockmox-backup` now has three files. They are what you need to rebuild after a disaster.

| File | What it is | Where to keep it |
|---|---|---|
| `age-identity.txt` | Opens the other two | A safe place **on its own**, such as your password manager |
| `sealed-secrets-key.enc` | Your cluster's key, encrypted | Off this workstation and off the cluster |
| `tockmox-recovery-kit.tar.age` | What a rebuild of the Git server needs, encrypted. It includes the key above | Off this workstation and off the cluster. Not in the same place as an off-site copy of your site |

**If you lose `age-identity.txt`, the other two cannot be opened.** Move the files after the installation, when you no longer need them here.

The cluster makes a new key about every 30 days, and this backup does not have it. [Escrow the sealed-secrets key](../operations/sealed-secrets-key-escrow.md) says how to refresh the backup, and how to practise a restore.

### Optional: keep a copy of your site repository elsewhere

Without a copy, losing the cluster loses the history of your settings, and the Tockmox console reminds you. You can add one now or later.

**Have you changed a setting since the installation?** Then the folder on your workstation is out of date, and the command refuses with `The forge holds history this directory does not`. First [clone the site from the forge](../administration/site-forge.md#changing-your-site), and set `SITE_REPO` to that clone.

Run the command from [publish to the built-in forge](#publish-to-the-built-in-forge) again, with a new `--kit-out` file name and one of these:

| Copy to | Add |
|---|---|
| A storage bucket (S3-compatible) | `--offsite-s3-endpoint URL --offsite-s3-bucket NAME --offsite-s3-credentials FILE`. The file has the access key id on line 1 and the secret key on line 2 |
| Another Git server | `--offsite-git URL --offsite-git-credentials FILE`. The file has the user name on line 1 and a token that can push on line 2. Protect that repository's `main` from force pushes. If its certificate is from your own authority, add `--offsite-git-ca FILE` |

[Rebuilding from the off-site copy](../administration/site-forge-recovery.md) says what the copy holds and how to use it.

## Phase 3 ... apply

### 3a. Apply the root Application

This is the only file you apply yourself. It tells ArgoCD where everything else is.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" apply -f "$SITE_REPO/bootstrap/root.yaml"
```

Then check it:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n argocd get application tockmox-root
```

**Success condition:** it lists `tockmox-root`.

### 3b. Confirm your sealed secrets landed

Wait a minute, then check:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n argocd get application site-secrets \
  -o custom-columns='SYNC:.status.sync.status,HEALTH:.status.health.status'
```

It should say `Synced`. `Unknown` is normal for the first few minutes. If it still says `Unknown` after ten minutes, ArgoCD cannot read your site repository. See [a missing repository credential](../administration/argocd.md#a-missing-repository-credential-names-nothing-useful).

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get sealedsecrets -A
kubectl --context="$KUBE_CONTEXT" -n tockmox-authentik get secret tockmox-authentik
```

**Success condition:** the first command lists your credentials, and **the second finds `tockmox-authentik`**. If the first works and the second says `NotFound` for more than a few minutes, the credentials were encrypted for a different cluster.

### 3c. Watch the waves

ArgoCD installs Tockmox in waves. Each wave waits for the one before.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n argocd get applications -w
```

Press Ctrl-C to stop watching. The installation goes on without you.

**What is normal while it runs:**

- Applications show `OutOfSync`, `Progressing`, `Missing`, `Unknown` or `Degraded` for a while. `tockmox-ai` and `tockmox-observability` often say `Unknown` for a few minutes.
- Some pods restart a few times in the first hour.
- `tockmox-devops` is `Degraded` until you add the DNS record in the next step.

When `tockmox-platform` says `Healthy`, go to the next step. Do not wait for the rest. If something stays `Degraded` after that step, see [if something fails](#if-something-fails).

### Point DNS at Traefik's address

Traefik is the front door of the platform. Every Tockmox address leads to it.

1. Find its address.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    kubectl --context="$KUBE_CONTEXT" -n tockmox-platform get svc \
      -l app.kubernetes.io/name=traefik
    ```

    **Success condition:** `EXTERNAL-IP` is one of your free addresses. If it says `<pending>` for more than a few minutes, see [load balancing](../administration/load-balancing.md#exactly-one-controller-may-own-loadbalancer-services).

2. On your DNS server, add **one wildcard record**: `*.` and your internal domain, pointing to that address. How depends on your DNS server. [External integrations](../administration/external-integrations.md#dns-reference-unbound-on-the-firewall) has an example, and the alternative of one record for each name.

3. **YOU SUPPLY:** `YOUR_LAN_RESOLVER_IP`, the address of the DNS server that your **cluster's nodes** use.

    **WORKSTATION**

    ```bash
    : "${SITE_REPO:?export SITE_REPO first, see 1c}"
    export INTERNAL_DOMAIN="$(awk '/^[ \t]*internalDomain:/{print $2; exit}' \
      "$SITE_REPO/site/values/global.yaml" | tr -d '"'"'"'')"
    export LAN_RESOLVER=YOUR_LAN_RESOLVER_IP
    echo "domain: $INTERNAL_DOMAIN   resolver: $LAN_RESOLVER"
    ```

    Check that the domain it prints is yours.

4. Test a made-up name, from your workstation and from inside the cluster.

    **WORKSTATION**

    ```bash
    : "${INTERNAL_DOMAIN:?run the block above first}"
    : "${LAN_RESOLVER:?run the block above first}"
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    PROBE="tockmox-probe-$RANDOM$RANDOM.$INTERNAL_DOMAIN"
    echo "probe:       $PROBE"
    echo "workstation: $(dig +short "$PROBE" "@$LAN_RESOLVER" | head -1)"
    kubectl --context="$KUBE_CONTEXT" -n tockmox-monitoring run tockmox-dnscheck \
      --rm -i --restart=Never --image=docker.io/library/busybox:1.38.0 -- \
      sh -c "sleep 12; echo \"pod:         \$(nslookup $PROBE | awk '/^Name:/ {n=1} n && /^Address/ {print \$NF; exit}')\""
    ```

**Success condition:** the `workstation:` line and the `pod:` line both show Traefik's address.

The test prints two warnings that you can ignore: `would violate PodSecurity`, and a note that the session is recorded in container logs. The test sends no password.

- **`workstation:` is empty:** the wildcard record is missing. If you chose one record for each name, this test always fails. Run `dig +short "grafana.$INTERNAL_DOMAIN" "@$LAN_RESOLVER"` instead.
- **Only `pod:` is empty:** the cluster uses a different DNS server. Fix this now, or sign-in fails later. See [DNS](../administration/identity.md#dns-one-requirement-worth-knowing).

### Create the administrator password now

**Do this before anything else.** From this moment, the first person to open the sign-in page can make themselves the administrator.

1. Run `kubectl --context="$KUBE_CONTEXT" -n argocd get application tockmox-identity`, until it says `Healthy`.
2. Do [steps 1 and 2 of the next page](../usage/getting-started.md#2-bootstrap-authentik--required): trust the certificate, and create the administrator.
3. Come back here.

<a id="the-readiness-bar"></a>

### The readiness bar

This check tells you that the installation is finished. It lists every part that is **not** ready.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n argocd get applications \
  -o custom-columns='NAME:.metadata.name,SYNC:.status.sync.status,HEALTH:.status.health.status' \
  --no-headers \
  | grep -v '^site-apps ' \
  | awk '$2 != "Synced" || $3 != "Healthy"'
```

**Success condition: it prints nothing. Wait at least three minutes, and it prints nothing again.** Once is not enough, because a part can look healthy for a moment.

`site-apps` is left out on purpose. It holds your own applications, which you do not have yet.

**Is a part still listed after 15 minutes?** Look for a pod that is not running: `kubectl --context="$KUBE_CONTEXT" get pods -A | grep -vE 'Running|Completed'`. Then find its `STATUS` in [if something fails](#if-something-fails).

**Is only `tockmox-ai` listed, because the `tockmox-ui` or `tockmox-actions` pod cannot get its image?** You can go on. That is the Tockmox console. Chat, sign-in, dashboards and alerts work without it. Until it runs, you can get the alerts `TockmoxUIUnreachable` and `TockmoxTargetsDown`. [Fix the console's image](#a-pod-cannot-get-its-image) when you can.

<a id="what-is-expected-to-look-broken-before-you-finish-this-page"></a>

**If `tockmox-devops` is still listed,** look at the last line of its log:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-devops \
  logs deploy/tockmox-devops-argo-workflows-server --tail=3
```

| The last line has | What it means | What to do |
|---|---|---|
| `lookup auth.` and `no such host` | It cannot find your sign-in address | Check the DNS step above. It recovers by itself |
| `secrets "tockmox-sso-argo" not found` | A credential has not arrived | Check [step 3b](#3b-confirm-your-sealed-secrets-landed). It recovers by itself. If 3b was fine, this is worth reporting |
| HTML, such as `</body>` or `</html>` | Something answered at your sign-in address with an error page. Usually the sign-in service is still starting | Wait 15 minutes. It recovers by itself |
| Anything else, or the same message after 15 minutes | A real problem | Go to [if something fails](#if-something-fails) |

Do not restart it by hand. It tries again by itself, and a restart hides the reason.

### Connect the built-in forge's sign-in

**Only with the built-in Git server, the default.** Do this when `tockmox-identity` is `Healthy`. It lets you sign in to the Git server with your Tockmox account. It asks you to confirm the cluster again.

**WORKSTATION**

```bash
: "${SITE_REPO:?export SITE_REPO first, see 1c}"
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
"$TOCKMOX/install/tockmox-install.sh" bootstrap-forge \
  --site "$SITE_REPO" --context "$KUBE_CONTEXT" --connect-sign-in
```

**Success condition:** it ends with `sign-in: https://forge.` and your domain, followed by `signs people in through Authentik; tockmox-admins members join approvers at sign-in`.

**If you later remove someone from the administrators,** also remove them from the `approvers` team on the Git server. That does not happen by itself: see [identity](../administration/identity.md).

<a id="mint-the-consoles-model-gateway-key"></a>

### Check that chat can reach your models

Chat uses a key that only the running platform can make. A job makes it for you. First, see whether the model gateway is on:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get svc tockmox-ai-litellm
```

If it says `NotFound`, you turned the gateway off. Go to [subscribe a device](#subscribe-a-device-or-every-alert-reaches-nobody).

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai logs -l app.kubernetes.io/name=tockmox-gateway-key --tail=1
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai get pods | grep open-webui
```

**Success condition:** the first line says `created Secret tockmox-ai/tockmox-openwebui-gateway`, and the `open-webui` pod is `Running`. This can take ten minutes or more. Until then, the pod says `CreateContainerConfigError`, which is normal.

If it is still waiting an hour after the gateway started, see [make the chat key by hand](#make-the-chat-key-by-hand).

### Let everyone in the console see the models

By default, only administrators see models in chat. Everyone else gets an empty list, and nothing tells you. This gives every user access to every model that has no saved settings yet. A model that you have already shared, restricted or edited is left as it is. Run it when the `open-webui` pod is `Running`, and again whenever you add a model.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-ai exec -i tockmox-ai-open-webui-0 \
  -c open-webui -- python3 - <<'PY'
import json, os, urllib.error, urllib.parse, urllib.request
def call(path, body=None, token=None):
    req = urllib.request.Request("http://127.0.0.1:8080" + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})})
    return json.load(urllib.request.urlopen(req, timeout=30))
if not os.environ.get("WEBUI_ADMIN_PASSWORD"):
    raise SystemExit("STOP: no bootstrap administrator in this pod")
try:
    token = call("/api/v1/auths/signin", {"email": os.environ["WEBUI_ADMIN_EMAIL"],
                 "password": os.environ["WEBUI_ADMIN_PASSWORD"]})["token"]
except urllib.error.HTTPError as e:
    raise SystemExit("STOP: the bootstrap administrator cannot sign in (HTTP %d): "
                     "this console already had accounts, so it never created one" % e.code)
models = [m for m in call("/api/models", token=token)["data"] if not m.get("arena")]
def has_settings(m):
    if (m.get("info") or {}).get("id") or m.get("owner_id"):
        return True
    try:
        call("/api/v1/models/model?id=" + urllib.parse.quote(m["id"], safe=""), token=token)
    except urllib.error.HTTPError as e:
        return e.code != 404
    return True
left = [m["id"] for m in models if has_settings(m)]
new = [m["id"] for m in models if m["id"] not in left]
for m in new:
    call("/api/v1/models/model/access/update", {"id": m, "access_grants": [
        {"principal_type": "user", "principal_id": "*", "permission": "read"}]}, token)
print("granted read to every user on:", ", ".join(new) or "NOTHING")
print("left as they are:", ", ".join(left) or "none")
PY
```

**Success condition:** it prints `granted read to every user on:` with the names of your new models, then `left as they are:`. The first time, the second line normally says `none`.

- **`NOTHING`, and `none` on the second line:** chat has not reached the gateway yet, or you did not name a model. Wait a few minutes, and run it again.
- **A model you want to share is listed under `left as they are`:** share it in **Admin Settings** under **Models**.
- **A line that starts with `STOP`:** this installation is older than 0.8.0, or was upgraded. Sign in to chat as an administrator, and make each model public in **Admin Settings** under **Models**. That way was not tested.

### Subscribe a device, or every alert reaches nobody

**Only you can do this step.** Tockmox watches itself, but until you subscribe, its alerts go nowhere and nothing tells you.

1. In a browser on a machine that [trusts the certificate](../administration/tls-and-trust.md), open `https://ntfy.` followed by your internal domain.
2. Sign in. The user name is `you`, exactly those three letters. The password is the alert password you chose in phase 2.5.
3. Subscribe to the topic `alerts`.
4. For your phone, install the ntfy app. Add the same address as the server, sign in the same way, and subscribe to `alerts`. The phone has to be on a network that can reach your Tockmox addresses, and it has to trust your certificate. These pages do not cover installing the certificate on a phone. On an iPhone, alerts on the lock screen also need [one more setting](../operations/monitoring.md), which sends a small signal through a public service.
5. Send a test. The command uses the token that the alert server already holds, so the token never leaves its pod.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    kubectl --context="$KUBE_CONTEXT" -n tockmox-monitoring exec deploy/tockmox-ntfy -- \
      sh -c 'NTFY_TOKEN="${NTFY_BRIDGE_TOKEN:?no token in this pod}" ntfy publish --title Tockmox http://127.0.0.1/alerts "install test, ignore"'
    ```

**Success condition: the message "install test, ignore" arrives on your device.** Nothing else proves it.

If the command says `no token in this pod`, wait three minutes and run it again: the alert server restarts itself once its credential arrives. If it still says so, check [phase 2.5](#phase-25--mint-your-credentials).

If nothing arrives, this counts the devices connected right now:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" -n tockmox-monitoring exec deploy/tockmox-ntfy -- \
  wget -qO- http://127.0.0.1:9090/metrics | grep ntfy_subscribers_total
```

`0` can also mean that a phone checks only now and then. [Monitoring](../operations/monitoring.md#watching-the-watcher) shows how to test the whole path.

### Verify what Tockmox authored

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get ns -l app.kubernetes.io/part-of=tockmox
kubectl --context="$KUBE_CONTEXT" get networkpolicy -A \
  -l app.kubernetes.io/part-of=tockmox
kubectl --context="$KUBE_CONTEXT" get validatingadmissionpolicy
```

**Success condition:** it lists namespaces that start with `tockmox-`, network policies in them, and several admission policies.

### Finish the installation

1. **On MicroOS, turn automatic updates back on,** unless you already did. Run this on every node, over SSH: `sudo systemctl enable --now transactional-update.timer rebootmgr.service`. Then check it with `systemctl is-enabled transactional-update.timer`, which prints `enabled`. A machine that never updates is a risk of its own.
2. [Move your backups to a safe place](#move-your-backups-to-a-safe-place), if you have not yet.
3. Optional, and useful: [publish the product documentation](#publish-the-product-documentation). It takes one command. Until you do, **Help** in the Tockmox console opens a page that says the documentation has not been published yet.

**The installation is finished.** Go on to [sign in for the first time](../usage/getting-started.md#3-make-yourself-a-real-user--required). You already did its first two steps.

## Optional steps

### Publish the product documentation

Tockmox can show these pages at `docs.` and your internal domain, even without internet access. **Help** in the Tockmox console opens them there. Until you publish them, that address says "The documentation for this Tockmox install has not been published yet". It names another script; use the command below.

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

### Then un-default k3s's StorageClass

**Skip this, unless you set `longhorn.persistence.defaultClass: true`.** On a standard installation, `local-path` stays the default and nothing needs to change.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get storageclass
```

Only if **two** classes say `(default)`, do these steps in this order:

1. On **every** k3s server, unless you did it during the preparation:

    **NODE** ... every server

    ```bash
    sudo touch /var/lib/rancher/k3s/server/manifests/local-storage.yaml.skip
    ```

2. Then once, on your workstation:

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
    kubectl --context="$KUBE_CONTEXT" patch storageclass local-path -p \
      '{"metadata":{"annotations":{"storageclass.kubernetes.io/is-default-class":"false"}}}'
    ```

Then check it:

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Set these once}"
kubectl --context="$KUBE_CONTEXT" get storageclass
```

**Success condition:** only `longhorn` says `(default)`. **Do not delete `local-path`.** Tockmox still uses it. Check again after you restart k3s or rebuild a node. [Storage](../administration/storage.md#if-you-do-want-longhorn-as-your-cluster-default) explains why.

### Compare the policy layer with its source

This is for a careful reviewer. ArgoCD reports about this many objects for `tockmox-policy`, on a standard installation:

```
SYNC=Synced HEALTH=Healthy
--- operation ---
Succeeded: successfully synced (all tasks run)
--- resources ---
     48 NetworkPolicy
      9 ServiceAccount
      8 Namespace
      4 ValidatingAdmissionPolicyBinding
      4 ValidatingAdmissionPolicy
      3 PriorityClass
      1 PrometheusRule
      1 ClusterRoleBinding
      1 ClusterRole
```

This command counts them in your own copy. The three `--set` values are only there because the chart needs them.

**WORKSTATION**

```bash
: "${TOCKMOX:?export TOCKMOX first, see Set these once}"
helm dependency build "$TOCKMOX/charts/tockmox-policy" >/dev/null
helm template "$TOCKMOX/charts/tockmox-policy" \
  --set global.lanCIDR=198.51.100.0/24 --set global.internalDomain=example.com \
  --set 'platformNetpol.nodeOriginSources={192.0.2.0/24}' \
  | grep '^kind:' | sort | uniq -c | sort -rn
```

If your numbers differ from ArgoCD's, check first which parts you turned off.

### Let the installer set up sealed-secrets

**Only for a cluster with no sealed-secrets.** If you followed the preparation pages you have it, and this command refuses.

It installs sealed-secrets, makes the encrypted key backup and creates the credentials, all in one. Do it **instead of** the parts "Create the credentials" and "Back up the cluster's key". Make your [backup key](#make-a-key-for-your-backups) first.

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

### Make the chat key by hand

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

## If something fails

| What you see | What to do |
|---|---|
| Every part says `ComparisonError`, with `source 1 of 2` and `Repository not found` | The cluster cannot download Tockmox, or the release does not exist. Check [the address and the release](#precondition-the-cluster-must-be-able-to-read-the-tockmox-repository). It is not a password problem |
| One part says `ComparisonError`, with a chart address that `could not download` | A download from another project failed. [The failure is remembered](../operations/troubleshooting.md#an-upstream-chart-download-failed-once-and-the-failure-is-cached) |
| `ComparisonError` about your site repository | ArgoCD cannot read it: [stuck OutOfSync](../operations/troubleshooting.md#application-stuck-outofsync) |
| `namespaces "..." not found` | [A wave ran too early](../operations/troubleshooting.md#namespaces-tockmox-x-not-found) |
| A pod waits in `CreateContainerConfigError`, and everything says `Synced` | A credential is missing. Check [phase 2.5](#phase-25--mint-your-credentials) and [secrets](../administration/secrets.md#until-they-exist) |
| A pod says `ImagePullBackOff` or `ErrImagePull` | The cluster cannot download that program. See [a pod cannot get its image](#a-pod-cannot-get-its-image) |
| A page in the browser says `no available server` | The program behind that address is not running. Find its pod with `kubectl --context="$KUBE_CONTEXT" get pods -A`, and look up its `STATUS` in this table |
| Chat says `The api_key client option must be set` | Your model has no `api_key` line. Add `api_key: no-auth` under its `litellm_params`, as in [step 1e](#1e-name-your-first-model--required-for-chat). After you published your site, [change it this way](../administration/changing-your-site.md) |
| Volumes stay `Pending` | [PersistentVolumeClaims stay Pending](../operations/troubleshooting.md#persistentvolumeclaims-stay-pending) |
| `cannot list resource "secrets"` | [A security rule blocked a role](../operations/troubleshooting.md#cannot-list-resource-secrets-is-forbidden) |
| Certificates are never issued, and the platform part stalls | [The first platform sync wedges](../operations/troubleshooting.md#the-first-platform-sync-wedges) |
| Pods restarted several times in the first hour | Usually normal. [How many restarts to expect](install-notes.md#restarts-in-the-first-hour) |
| A restart count that keeps rising after the first hour, or `OOMKilled` | A real problem. Save the log with the command below, then see [troubleshooting](../operations/troubleshooting.md) |

### A pod cannot get its image

An image is the package a program comes in. The cluster downloads it, and tries again by itself every few minutes.

1. See why: run `kubectl --context="$KUBE_CONTEXT" -n NAMESPACE describe pod POD`, with the first two words from the pod's line in `get pods -A`. Read the last lines, under `Events`.
2. Do what fits:

| The message has | Why | What to do |
|---|---|---|
| `tockmox-ui` and `not found`, on a **release candidate** | The candidate asks for the image of the final release | Add the `image:` line from [step 1c](#1c-generate-the-site-repository) to `ai.yaml`. If your site is published already, [change it this way](../administration/changing-your-site.md) |
| `tockmox-ui` and `not found`, **right after a final release** | The image is published some minutes after the release | Wait 15 minutes |
| `toomanyrequests` | A public server limits how much you may download | Wait. It can take some hours |
| `no such host`, `timeout` or `connection refused` | The machine cannot reach the internet, or its DNS server does not answer | Check the network on that machine |
| Anything else, or the same message an hour later | A real problem | [Report it](https://github.com/tockmox/tockmox/issues), with the message |

**Success condition:** the pod says `Running`.

### Save the log of the workflows server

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

**Want to start again?** Use [uninstall Tockmox](../operations/uninstall.md). Deleting the ArgoCD applications leaves most of the platform behind, and that breaks the next installation.

## What is not certified here

- **This page was run from start to finish once, as it was then written,** on 2026-09-14, on a single test machine. Tockmox was served from inside the cluster, and the DNS steps could not be run. The page has been rewritten since.
- `bootstrap-forge` was run on single-node k3s lab clusters only. Letting the installer set up sealed-secrets (`--mode new`) was tested with stand-ins, not on a live cluster.
- Nobody has run this page after [prepare a cluster you already have](existing-cluster.md) on a cluster the project does not control.

The [testing standard](../testing-standard.md) says which pages are run by tests.

## History and corrections

Nothing here is needed to finish the page. [Why the installation works this way](install-notes.md#history) has the corrections made to earlier versions.

## Next

[Sign in for the first time](../usage/getting-started.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
