---
okf_version: "0.2"
type: HowTo
title: "Install Tockmox from a page in your browser"
description: "Answer four questions, and Tockmox installs itself on one machine."
tags: [installation, one-machine]
status: draft
generated:
  by: hand
  at: 2026-12-28
tockmox:
  classification: public
  audience: [operator]
---

# Install Tockmox from a page in your browser

You start the installer on your own computer, and answer four questions in your browser. It then installs Tockmox on your machine. At the end, Tockmox runs and you have an administrator account.

**The page is new.** It has completed two full installations, on 2026-12-27 and on 2026-12-28, both driven by a script and with a stand-in model. The first left out the administrator. The second, on a release candidate, created one. No person has used it yet. If it does something that you do not expect, stop, and use [the terminal guide](install-one-machine.md). It has each step by hand.

## Before you begin

| What you need | How to check |
|---|---|
| A machine that you [prepared](one-machine.md), and its access file on your computer | `ls "$HOME/.kube/tockmox"` shows the file |
| Docker on your computer, a Mac or Linux, and running. On Linux, version 28 or newer. [Podman and others](install-kit.md#before-you-begin) | `docker version` shows a client and a server |
| Ten free addresses, one after the other, in the network of your machine, and outside the range that your router gives out | Your router's settings for DHCP show that range |
| A password manager, open | You save three passwords |
| **For chat:** a model server. [Start a small one](../usage/first-model.md), or add one later, which takes longer | `http://`, its address and port, and `/v1/models` opens in a browser on another computer |

**WORKSTATION** is your own computer. **BROWSER** marks steps in the browser. **NODE** is the machine that you prepared.

## 1. Make the names work

Each part of Tockmox has a name, such as `chat.int.example.com`. One DNS record, a wildcard, makes them all work. Without it, nobody can sign in.

**YOU SUPPLY:** a domain, or a part of one, that nothing else uses, and the **first** of your ten free addresses. Tockmox takes that one for its web pages.

1. Choose one way:

    | You have | Do this |
    |---|---|
    | A DNS server at home that you can change, such as Pi-hole or AdGuard Home | Add the record there: [short recipes](home-dns.md#a-dns-server-at-home) |
    | Your own domain at a provider, and no DNS server at home | Add the same record at the provider: [how](home-dns.md#a-domain-of-your-own-at-a-provider) |
    | Neither, and you want to try Tockmox | Use [a name that needs no record](home-dns.md#to-try-tockmox-without-a-domain) |

    The record, with your own domain and address:

    | Name | Type | Address |
    |---|---|---|
    | `*.int.example.com` | A | `192.0.2.200` |

2. Test a made-up name on **both** computers. On your own computer, run `nslookup test.int.example.com`. On the machine, run `getent hosts test.int.example.com`.

**Success condition:** both show the first of your free addresses. If only one does, the other uses a different DNS server: [what to do](home-dns.md#if-only-one-computer-finds-the-name).

## 2. Start the installer

1. This downloads the installer's starter into a new folder, and builds the installer in a container. It installs nothing else on your computer.

    **WORKSTATION**

    ```bash
    mkdir -p "$HOME/tockmox-install"
    cd "$HOME/tockmox-install"
    curl -fsSLO https://raw.githubusercontent.com/tockmox/tockmox/v0.9.2/install/kit/tockmox-kit
    chmod +x tockmox-kit
    ./tockmox-kit build --ref v0.9.2
    ```

    **Success condition:** the output has `helm.tgz: OK`, `kubectl: OK` and `kubeseal.tgz: OK`, and ends without an error.

    **This does not check the release's signature.** To do that, [verify a copy](verify.md) first. Then run `install/kit/tockmox-kit build` in that copy, without `--ref`, and use `install/kit/tockmox-kit` from it below.

2. This starts the page. It changes nothing on your machine yet.

    **WORKSTATION**

    ```bash
    cd "$HOME/tockmox-install"
    ./tockmox-kit --kubeconfig "$HOME/.kube/tockmox" ui
    ```

    **Success condition:** it prints an address and a code. Leave this terminal open until the end.

3. Open the address in your browser, and type the code.

**Success condition:** the page shows your cluster, with your machine's address and its size. **Does it say that the machine is below the recommended size?** Then give it more first, if you can.

## 3. Answer four questions

**BROWSER**

| Question | What to enter |
|---|---|
| **A domain name for Tockmox** | The domain from step 1, without the `*.` |
| **Free addresses on your network** | Your ten free addresses, such as `192.0.2.200-192.0.2.209`. The first one must be the address in your DNS record. **The page's own suggestion can be a different range** |
| **A recovery passphrase** | 16 characters or more, twice. **Save it in your password manager now.** Nobody can reset it |
| **Your model server, for chat** | Such as `http://192.0.2.10:1234/v1`: its address as a number, not a name. Then choose the model. Or leave it empty |

1. Click **Continue**, and read the next page.
2. Check that it names your machine's address. **An installation on the wrong cluster cannot be undone.** Then tick **Yes, install on this cluster**.
3. Click **Install Tockmox**.

**Success condition:** a list of steps appears, and one of them says that it is working. You can close the browser, but not the terminal.

## 4. Create the administrator, when it asks

The installer stops here and waits for you. **Do this at once.** Until you do, anyone on your network could make that account.

1. Click **Download the certificate**, and make your computer trust it. On a Mac, run the command on the page. On another system, use the table under [number 5 there](first-administrator.md#1-trust-the-certificate). You have the file already, so skip what comes before it. **Install it only on computers that use your Tockmox:** whoever controls your cluster can then make certificates that those computers accept.
2. Quit the browser completely, and open the installer's address again. If it asks for a code, click **Print a new code**, and read it in the terminal.
3. Open the address that starts with `https://auth.` Enter an email address and a password, and save both.
4. Go back to the installer, and click "I created the administrator".

**Success condition:** the list goes on with the next step.

**Do you see a normal sign-in page, and not "Welcome to authentik!"?** Stop. [Someone else may have been first](first-administrator.md#if-you-see-a-sign-in-page-instead-of-the-welcome-page).

## 5. Save four things, and finish

1. The installer lists what to keep: the recovery file, your passphrase, the alert password and the administrator's sign-in. Copy the recovery file to a USB drive or another computer. Keep the passphrase in another place than the file.
2. Tick each one, and click **Finish**.
3. **Only on openSUSE MicroOS:** turn the machine's updates on again. Run this on the machine: `sudo systemctl enable --now transactional-update.timer rebootmgr.service`

**Success condition:** the page says **Tockmox is running**.

## If it stops

| What you see | What to do |
|---|---|
| **The installer cannot use a cluster yet** | Start it with `--kubeconfig`, as in step 2. Check that the machine is on |
| It asks you to add a DNS record, and stays there | Compare your record with the one on the page. The page says which computer cannot find the name. It looks again every 10 seconds |
| A step did not finish | Do what the message says, and click **Try again**. The steps marked Done are kept |
| You closed the terminal | Run the second block of step 2 again. It asks for your passphrase, and goes on |
| You want to start over | [Uninstall](../operations/uninstall.md) first. Deleting parts by hand breaks the next installation |

## What is not certified here

- **The steps as a person does them.** The parts of this page ran by script. [What the kit was tested with](install-kit.md#what-has-been-tested-and-what-has-not).
- **Docker Desktop on a Mac, Podman and Windows** have not run this page.

## Next

[Make your own account, and ask your first question](../usage/getting-started.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
