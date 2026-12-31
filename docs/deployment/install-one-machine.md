---
okf_version: "0.2"
type: HowTo
title: "Install Tockmox on one machine"
description: "The short path: check your copy, enter your settings, create the credentials, and let Tockmox install itself on one machine, with its own Git server."
tags: [installation, deployment, one-machine, argocd, gitops, walkthrough]
status: draft
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Install Tockmox on one machine

This is the short path. You check your copy of Tockmox, enter your settings, create the passwords and start the installation. The rest installs itself.

**It makes one set of choices:** one machine, and the Git server that Tockmox runs for you. For three machines, your own Git server or a model at a company, use [the long page](install.md). It has every choice, and the same steps by hand.

**This path is new.** Its commands have run from start to finish once, on 2026-12-27, on a single-node test cluster. [What that run left out](#what-is-not-certified-here) is at the end. If a step does something else than the page says, stop there. The long page has the same step by hand.

**This is the guide for people who like to type and check each command.** [The page in your browser](install-in-your-browser.md) asks four questions and runs most of these steps for you.

## Before you begin

| What you need | Where it comes from |
|---|---|
| A cluster on one machine, that your computer controls | [Prepare one machine](one-machine.md) |
| Your [four settings](prerequisites.md#3-decide-four-settings), written down | Prerequisites |
| `git`, `helm`, `openssl`, `age`, `python3` and `curl` on your computer | [Prerequisites](prerequisites.md#4-get-your-workstation-ready) |
| A password manager, and a place away from the cluster for backups | [Safe places](prerequisites.md#5-choose-safe-places-for-keys-and-passwords) |

Everything here runs on your own computer, the **WORKSTATION**, in one terminal.

**Every command that changes the cluster first asks you to type the cluster's name and address.** It shows both. Compare the address with your machine's address, and then type them. A wrong answer changes nothing.

**A command can stop with "not ready yet".** That is not an error. Do what it says, and run the same command again.

## 1. Get Tockmox, and check it

**YOU SUPPLY:** `YOUR_TAG`, the release to install, such as `v0.9.2`. The [releases page](https://github.com/tockmox/tockmox/releases) lists them.

**WORKSTATION**

```bash
export TAG=YOUR_TAG
git clone https://github.com/tockmox/tockmox.git "$HOME/tockmox"
cd "$HOME/tockmox"
git config gpg.ssh.allowedSignersFile .gitsigners
git verify-tag "$TAG" && echo VERIFIED || echo "NOT VERIFIED"
```

**Success condition:** the last line is `VERIFIED`, and the text after `SHA256:` is the same as in [SECURITY.md on GitHub](https://github.com/tockmox/tockmox/blob/main/SECURITY.md). Open that page in your browser, because your copy cannot vouch for itself. **If either is not so, stop.** [More about this check](verify.md).

Now switch to that release, and set the values that the next steps use:

**WORKSTATION**

```bash
git -C "$HOME/tockmox" checkout "$TAG"
export TOCKMOX="$HOME/tockmox"
export SITE_REPO="$TOCKMOX/tockmox-site"
export KUBECONFIG="$HOME/.kube/tockmox"
export KUBE_CONTEXT=tockmox
kubectl config view --minify --context="$KUBE_CONTEXT" \
  -o jsonpath='{.clusters[0].cluster.server}{"\n"}'
```

**Success condition:** it prints `https://`, your machine's address and `:6443`.

**In a new terminal,** run the four `export` lines of this block again. **Did you prepare the cluster another way?** Then use your own kubeconfig file and context name.

## 2. Add the two parts that Tockmox needs first

1. Argo CD installs Tockmox, and keeps it as you set it.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    "$TOCKMOX/install/tockmox-install.sh" install-argocd --context "$KUBE_CONTEXT"
    ```

    **Success condition:** `Argo CD is installed`.

2. sealed-secrets encrypts your passwords, so that they are safe to keep in Git. This installs chart 2.20.0, which brings version 0.40.0, the one the installer uses too.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    helm install sealed-secrets oci://registry-1.docker.io/bitnamicharts/sealed-secrets \
      --version 2.20.0 --kube-context="$KUBE_CONTEXT" --namespace kube-system
    kubectl --context="$KUBE_CONTEXT" -n kube-system rollout status \
      deployment/sealed-secrets --timeout=300s
    ```

    **Success condition:** the last line says `successfully rolled out`. Ignore the notes that `helm` prints.

3. `kubeseal` is its tool on your computer. This takes the version that fits, checks the download, and asks for your password to install it.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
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

    **Success condition:** the file's name with `OK`, and then `kubeseal installed`. If not, see [install `kubeseal`](install.md#install-kubeseal).

## 3. Enter your settings

1. Make your settings file, and open it.

    **WORKSTATION**

    ```bash
    : "${TOCKMOX:?export TOCKMOX first, see step 1}"
    cd "$TOCKMOX"
    cp install/tockmox.yaml.example tockmox.yaml
    ${EDITOR:-vi} tockmox.yaml
    ```

2. **YOU SUPPLY:** these five, and save the file. Leave the rest as it is.

    | Setting | What to enter | Example |
    |---|---|---|
    | `site.name` | A name for this installation: lowercase letters, digits and hyphens | `home` |
    | `global.internalDomain` | Your internal domain | `int.example.com` |
    | `global.lanCIDR` | Your LAN range | `192.0.2.0/24` |
    | `addressPool.range` | Your free addresses | `192.0.2.200-192.0.2.209` |
    | `revision`, under `tockmox:` | The release you checked in step 1 | `v0.9.2` |

3. Check the file. This writes nothing.

    **WORKSTATION**

    ```bash
    : "${TOCKMOX:?export TOCKMOX first, see step 1}"
    cd "$TOCKMOX" && ./install/tockmox-install.sh --config tockmox.yaml --dry-run
    ```

    **Success condition:** `settings valid`, and no line starts with `✗`.

4. Write your **site repository:** the folder that holds your settings.

    **WORKSTATION**

    ```bash
    : "${TOCKMOX:?export TOCKMOX first, see step 1}"
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    : "${SITE_REPO:?export SITE_REPO first, see step 1}"
    cd "$TOCKMOX" && ./install/tockmox-install.sh --config tockmox.yaml
    ./install/tockmox-install.sh write-node-sources --site "$SITE_REPO" --context "$KUBE_CONTEXT"
    ```

    **Success condition:** the last command says `node addresses written`. The first one prints a list named "Next steps": **follow this page instead.** It also warns that `local-path is node-local`, which is expected here.

**Is it a release candidate,** with `-rc` in its name? Then [name the console's image](install-extras.md#install-a-release-candidate) now.

<a id="name-your-first-model"></a>

## 4. Name your first model

Chat has no model until you name one. **Do it now if you can:** later, the same change needs an approval.

**YOU SUPPLY:** the IP address and port of your model server, such as `192.0.2.10:8080`, the model's name on it, and a name for people to see in chat. To find the model's name, open `http://`, the address and port, and `/v1/models` in a browser.

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
: "${SITE_REPO:?export SITE_REPO first, see step 1}"
export MODEL_ADDRESS=YOUR_MODEL_SERVER_IP_AND_PORT
export MODEL_ID=YOUR_MODEL_NAME_ON_THE_SERVER
export MODEL_NAME=YOUR_NAME_FOR_CHAT
"$TOCKMOX/install/tockmox-install.sh" add-model --site "$SITE_REPO" --context "$KUBE_CONTEXT" \
  --name "$MODEL_NAME" --model "$MODEL_ID" --api-base "http://$MODEL_ADDRESS/v1"
```

**Success condition:** `model added`. The command asks the server first, so it also tells you when the server does not answer or does not have that model.

- **Does your server need a key, or is the model at a company?** Follow [name your first model](install.md#1e-name-your-first-model--required-for-chat) on the long page.
- **No model yet?** Go on. You can [add one later](../administration/changing-your-site.md#example-add-your-first-model).

## 5. Create the passwords, and a backup of the key

1. Make a key for your backups.

    **WORKSTATION**

    ```bash
    mkdir -p "$HOME/tockmox-backup"
    age-keygen -o "$HOME/tockmox-backup/age-identity.txt"
    export AGE_PUBLIC_KEY="$(age-keygen -y "$HOME/tockmox-backup/age-identity.txt")"
    echo "$AGE_PUBLIC_KEY"
    ```

    **Success condition:** a line that starts with `age1`. In a new terminal, run the third line again.

2. Create the passwords. It asks you to confirm the cluster with `y`, and then for **a password for alerts.** You type that one into your phone later. Do not leave it empty, and save it in your password manager.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    : "${SITE_REPO:?export SITE_REPO first, see step 1}"
    cd "$SITE_REPO" && "$TOCKMOX/tools/mint-secrets.sh" --context "$KUBE_CONTEXT"
    ```

    **Success condition:** a list under `MINTED`, with `tockmox-ntfy-auth` in it. Ignore the list under `NEXT`.

3. Back up the cluster's key, encrypted. Without it, nobody can open these passwords again.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    : "${SITE_REPO:?export SITE_REPO first, see step 1}"
    : "${AGE_PUBLIC_KEY:?export AGE_PUBLIC_KEY first, see number 1}"
    "$TOCKMOX/install/tockmox-install.sh" bootstrap-secrets --mode reuse \
      --site "$SITE_REPO" --context "$KUBE_CONTEXT" \
      --backup-out "$HOME/tockmox-backup/sealed-secrets-key.enc" --age-recipient "$AGE_PUBLIC_KEY"
    age -d -i "$HOME/tockmox-backup/age-identity.txt" "$HOME/tockmox-backup/sealed-secrets-key.enc" | grep -c 'tls.key'
    ```

    **Success condition:** `Done`, and then a number of 1 or more.

## 6. Start the installation

1. Put your settings on the Git server that Tockmox runs for you.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    : "${SITE_REPO:?export SITE_REPO first, see step 1}"
    : "${AGE_PUBLIC_KEY:?export AGE_PUBLIC_KEY first, see step 5}"
    "$TOCKMOX/install/tockmox-install.sh" bootstrap-forge \
      --site "$SITE_REPO" --context "$KUBE_CONTEXT" \
      --kit-out "$HOME/tockmox-backup/tockmox-recovery-kit.tar.age" --age-recipient "$AGE_PUBLIC_KEY" \
      --sealing-key-backup "$HOME/tockmox-backup/sealed-secrets-key.enc"
    ```

    **Success condition:** under `Done`, a line that starts with `✓ the built-in forge holds tockmox/site`. A warning that there is no off-site copy is normal.

2. Start. This waits until the middle of the installation, and shows how far it is.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    : "${SITE_REPO:?export SITE_REPO first, see step 1}"
    "$TOCKMOX/install/tockmox-install.sh" apply --site "$SITE_REPO" --context "$KUBE_CONTEXT" --until platform
    ```

    **Success condition:** `the platform part is up. Next: the DNS record`.

## 7. Make the addresses work

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
: "${SITE_REPO:?export SITE_REPO first, see step 1}"
"$TOCKMOX/install/tockmox-install.sh" test-dns --site "$SITE_REPO" --context "$KUBE_CONTEXT"
```

The first time, it says that a record is missing, and shows it: `*.` and your domain, pointing to an address. Add **that one record** on your DNS server ([short recipes](home-dns.md)). Then run the command again. If the record is there already, it passes at once.

**Did you add one record for each name instead?** Then this command cannot pass. Skip it, and [test the names by hand](home-dns.md#test-it).

**Success condition:** `the wildcard record works from this computer and from the cluster`. If only one of the two finds it, the command says which, and what to do.

## 8. Create the administrator, now

**Do this before anything else.** From this moment, the first person who opens the sign-in page can make themselves the administrator.

1. Run `kubectl --context="$KUBE_CONTEXT" -n argocd get application tockmox-identity`, until it says `Healthy`.
2. [Trust the certificate, and create the administrator](first-administrator.md). Then come back here.

<a id="wait-until-everything-is-ready"></a>

## 9. Wait until everything is ready

1. This ends when every part has been ready for three minutes.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    : "${SITE_REPO:?export SITE_REPO first, see step 1}"
    "$TOCKMOX/install/tockmox-install.sh" apply --site "$SITE_REPO" --context "$KUBE_CONTEXT" --until ready
    ```

    **Success condition:** `every part of Tockmox is Synced and Healthy, and stayed so`. If it names the same part after 15 minutes, see [if something fails](#if-something-fails).

2. Connect the Git server to your sign-in, and let every user see your models.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    : "${SITE_REPO:?export SITE_REPO first, see step 1}"
    "$TOCKMOX/install/tockmox-install.sh" bootstrap-forge \
      --site "$SITE_REPO" --context "$KUBE_CONTEXT" --connect-sign-in
    "$TOCKMOX/install/tockmox-install.sh" share-models --context "$KUBE_CONTEXT"
    ```

    **Success condition:** a line that starts with `sign-in: https://forge.`, and then `every user can now use:` with your model's name. Without a model, the second command says that chat lists none yet. That is right.

<a id="subscribe-a-device"></a>

## 10. Subscribe a device, or no alert reaches you

1. On a computer that trusts the certificate, open `https://ntfy.` followed by your domain.
2. Sign in. The user name is `you`, exactly those three letters. The password is your alert password.
3. Subscribe to the topic `alerts`. Keep the page open.
4. Send a test:

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see step 1}"
    "$TOCKMOX/install/tockmox-install.sh" test-alert --context "$KUBE_CONTEXT"
    ```

**Success condition:** the message `install test, ignore` arrives. Nothing else proves it.

**For your phone,** install the ntfy app and use the same address, name and topic. The phone has to trust your certificate, and these pages do not cover that yet. On an iPhone, see [one more setting](../operations/monitoring.md#how-an-alert-reaches-you).

## 11. Finish

1. **Move the three files in `tockmox-backup` to safe places.** Keep `age-identity.txt` on its own, such as in your password manager, because it opens the other two. Keep those away from your computer and the cluster. [What each file is for](install.md#move-your-backups-to-a-safe-place).
2. Turn updates back on. Run this on the machine: `sudo systemctl enable --now transactional-update.timer rebootmgr.service`

**The installation is finished.** Go on to [sign in for the first time](../usage/getting-started.md).

**Later, if you like:** [show this documentation on your own site](install-extras.md#publish-the-product-documentation), and [keep a copy of your settings elsewhere](install.md#optional-keep-a-copy-of-your-site-repository-elsewhere).

## If something fails

| What you see | What to do |
|---|---|
| `not confirmed. Nothing was changed.` | The name or the address you typed was different. Run the command again |
| `not ready yet`, and the same part stays in the list | Run `kubectl --context="$KUBE_CONTEXT" get pods -A`, and look up what it says in [the full list](install.md#if-something-fails) |
| `Traefik has no address yet` | Wait a few minutes. Then see [load balancing](../administration/load-balancing.md) |
| `no device is connected right now` | Open the ntfy page again, and check that you are subscribed to `alerts` |
| Anything else | [The full list](install.md#if-something-fails) |

**Do you want to start again?** Use [uninstall Tockmox](../operations/uninstall.md). Deleting parts by hand breaks the next installation.

## What is not certified here

- **One run, by a script.** On 2026-12-27 the commands on this page ran in order on a single-node test cluster, from step 1 to a chat answer. No person has followed the page yet, and the times are not measured for one.
- **That run left out** the signature check in step 1, creating the administrator, and an alert that arrives on a device. The model was a stand-in, the domain already pointed to the right address, and the cluster was not made with [Prepare one machine](one-machine.md).
- **Some of the commands ran again the same day,** from a Mac against a test cluster where Tockmox already ran: `test-dns`, `share-models`, `test-alert` and `apply --until ready`. No device was subscribed there either.
- **`apply --until platform` was changed after the first run,** so that it no longer ends a few seconds too early. The change has a test, but has not run on a new installation.
- The long page was run from start to finish once, on 2026-09-14, as it was then written.

## Next

[Sign in for the first time](../usage/getting-started.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
