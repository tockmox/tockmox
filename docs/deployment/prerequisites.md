---
okf_version: "0.2"
type: HowTo
title: "Prerequisites"
description: "Signpost: what Tockmox needs before installing, and which of the two preparation paths applies to you."
tags: [prerequisites, deployment, signpost]
status: stable
generated:
  by: hand
  at: 2026-09-01
tockmox:
  classification: public
  audience: [operator]
---

# Prerequisites

This page lists what to have ready before you start. Collect everything first. Some of it, such as an address range or a DNS record, may need someone else's help.

You will use a terminal, SSH and `kubectl` throughout.

## 1. Choose your path

| Your situation | Go to |
|---|---|
| **You have one machine, and no Kubernetes yet** (recommended) | [Prepare one machine](one-machine.md) with openSUSE MicroOS, Debian 13 or Ubuntu 24.04 |
| **You want another Linux, or three machines** | [Prepare a fresh cluster](fresh-install.md) |
| **You already run a Kubernetes cluster** | [Prepare a cluster you already have](existing-cluster.md) |

The first path goes on to [the installation from a page in your browser](install-in-your-browser.md), and the others to [the long one](install.md).

**Do you take the first path, with the page in your browser?** Then you need only sections 2 and 3 of this page, and the last one, 5. Section 4 is for people who type the commands.

**First time?** Start with one machine. The setup tested for every release is one node running openSUSE MicroOS as a virtual machine on SUSE Harvester. Debian 13 and Ubuntu 24.04 have passed a full installation by a script, [with limits](deployment-shapes.md#systems-that-passed-once). No release test covers them, or the other setups on these pages. Find yours in [deployment shapes](deployment-shapes.md) before you buy or build anything.

## 2. Get the hardware ready

For a default installation on one machine:

| What | Have ready | Smallest that works |
|---|---|---|
| Processor | 8 cores, x86_64 | 4 cores |
| Memory | 24 GB | 12 GB |
| Disk | 250 GB SSD | 100 GB SSD |

The smallest size is for the `minimal` [profile](profiles.md). A profile is a ready-made smaller set of parts: `minimal` leaves out log collection, replicated storage and single sign-on. **You do not have to choose one.** If you do nothing, you get the default installation, with everything these pages describe. arm64 is untested. For three machines, see [sizing](sizing.md).

You also need:

- **An operating system on the machine,** with root or `sudo` access over SSH. The recommended one is openSUSE MicroOS. Keep Debian 13 or Ubuntu 24.04 if you have it already. [Prepare a fresh cluster](fresh-install.md#1-choose-the-node-os) lists the others.
- **A model server, if you want to chat.** Tockmox ships no models. Have the address of a server with an OpenAI-compatible API (such as llama.cpp, LM Studio or vLLM), or an API key for a hosted provider. **None yet?** [Start a small model](../usage/first-model.md) on a computer you have.

**Installing in a virtual machine?** Read [virtual machines](virtual-machines.md) before you create it. Four hypervisor settings can break Tockmox.

## 3. Decide four settings

Nothing can guess these for you. Write them down.

| Setting | What it is | Example |
|---|---|---|
| **LAN range** | The address range of the network your cluster is on | `192.0.2.0/24` |
| **Load-balancer range** | Free addresses for Tockmox to hand out. Ten is plenty for one machine. They must be inside your LAN range and outside your DHCP range | `192.0.2.200-192.0.2.209` |
| **Internal domain** | A domain name that you control on your own network. Every Tockmox address is a name in it, such as `auth.int.example.com`. It does not need to be public | `int.example.com` |
| **Model server** | Its address and model name, or "none for now" | `http://192.0.2.10:8080/v1` |

**Which name should the internal domain be?** Use a part of your domain that nothing else uses: if you own `example.com`, choose `int.example.com`. During the installation you point **every** name under it at Tockmox, so a domain that already has a website or mail in it is a bad choice.

Two checks save trouble later:

- **You can add a wildcard DNS record**, `*.int.example.com` in this example. It points to the first address of your load-balancer range. [How to add it at home](home-dns.md), and how to try Tockmox without a domain.
- **Your cluster's machines use the same DNS server.** A name that works only on your own computer is not enough, and sign-in fails without it.

## 4. Get your workstation ready

Your workstation is the computer you type on. The commands are written for macOS and Linux. These pages do not cover Windows as a workstation.

1. Install the tools you need first. The macOS commands use [Homebrew](https://brew.sh).

    **`git` 2.34 or newer, `ssh` and `curl`**

    - Debian or Ubuntu: `sudo apt-get update`, then `sudo apt-get install -y git openssh-client curl`
    - Rocky Linux: `sudo dnf install -y git openssh-clients curl`
    - openSUSE Leap: `sudo zypper install -y git openssh-clients curl tar`
    - macOS: `xcode-select --install`
    - Check: `git --version && ssh -V && curl --version`

    **`helm`,** which installs programs on the cluster. Version 3.14 or newer; version 4 also works.

    - Linux: `curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash`
    - macOS: `brew install helm`
    - Check: `helm version --short`

    **`kubectl`,** which controls the cluster.

    It has to be close to your cluster's version: the second number may differ by one at most. The newest one is too new for the cluster these pages build, which runs Kubernetes 1.36. So get the 1.36 one:

    1. `export KUBECTL_VERSION="$(curl -fsSL https://dl.k8s.io/release/stable-1.36.txt)"`
    2. On Linux: `curl -fLO "https://dl.k8s.io/release/$KUBECTL_VERSION/bin/linux/amd64/kubectl"`. On a Mac with an Apple chip, use `darwin/arm64` in place of `linux/amd64`. On a Mac with an Intel chip, use `darwin/amd64`.
    3. `sudo mkdir -p /usr/local/bin && sudo install -m 0755 kubectl /usr/local/bin/kubectl && rm kubectl`
    4. Check: `kubectl version --client`

    If you already run a cluster, use its number in place of `1.36`. The [official instructions](https://kubernetes.io/docs/tasks/tools/) have more ways, and how to check the download.

2. Choose how to get the other installation tools:
    - **Install them yourself.** On Debian or Ubuntu, run `sudo apt-get update`, then `sudo apt-get install -y openssl age python3 curl tar dnsutils` (`dig` is in `dnsutils`). On Rocky Linux, `age` comes from the EPEL repository: run `sudo dnf install -y epel-release`, then `sudo dnf install -y age bind-utils openssl tar python3` (`dig` is in `bind-utils`). On openSUSE Leap, run `sudo zypper install -y age bind-utils openssl tar python3`. On macOS, run `brew install age bash`, then open a new terminal; you have the others already. The bash that macOS ships is too old for the installer. One more, `kubeseal`, has to match your cluster, so the installation page installs it when the cluster is ready. Any recent `python3` works. Only one optional step, publishing the documentation, needs 3.11 or newer.
    - **Use the [install kit](install-kit.md):** one container that you build, with the installation tools except `dig`. It needs a container runtime, such as Docker or Podman.
3. On macOS, let your terminal reach your local network. Select **System Settings > Privacy & Security > Local Network**, and turn on the switch for your terminal application. Then quit the terminal with Cmd-Q and open it again.

If you skip step 3 on macOS, `kubectl` and `helm` report `no route to host` even though the network is fine.

## 5. Choose safe places for keys and passwords

- **A password manager.** You will create an administrator password that can lock you out of everything else.
- **Storage away from the cluster and your workstation,** such as an encrypted USB drive. It holds the backup of the key that opens your stored credentials. If you lose that key, those credentials are unreadable for good.
- **A second, separate place** for a small key file. A tool named `age` encrypts your backups, and this file is what opens them. You create it during the installation. Keep the two apart.

## What you do not need

- **cert-manager, MetalLB, storage or an ingress controller.** Tockmox installs these.
- **A public domain.**
- **Internet access once it runs.** You need it to download images, unless you mirror them first: see [install with no internet access](airgap.md).
- **A container registry.** See [a container registry](registry.md).
- **A Git server.** Tockmox runs its own by default.

Two pieces have to exist before Tockmox: ArgoCD, which installs and updates everything, and sealed-secrets, which protects your credentials. The preparation pages install both. [ArgoCD](../administration/argocd.md#why-it-is-a-prerequisite) explains why Tockmox cannot.

## Equipment around the cluster

A long-term installation also relies on backup storage, a firewall and a UPS. Tockmox does not require any brand. [External integrations](../administration/external-integrations.md) has worked examples.

**Success condition:** you have written down the four settings, and you can sign in to your machine over SSH.

**Next:** [prepare one machine](one-machine.md). For another setup, see [your path](#1-choose-your-path).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.1 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
