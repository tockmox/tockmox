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
| **You have a machine, but no Kubernetes yet** (recommended) | [Prepare a fresh cluster](fresh-install.md) |
| **You already run a Kubernetes cluster** | [Prepare a cluster you already have](existing-cluster.md) |

Both paths lead to the same [installation page](install.md).

**First time?** Start with one machine. The setup tested for every release is one node running openSUSE MicroOS as a virtual machine on SUSE Harvester. Other setups are documented, but no release test covers them. Find yours in [deployment shapes](deployment-shapes.md) before you buy or build anything.

## 2. Get the hardware ready

For a default installation on one machine:

| What | Have ready | Smallest that works |
|---|---|---|
| Processor | 8 cores, x86_64 | 4 cores |
| Memory | 24 GB | 12 GB |
| Disk | 250 GB SSD | 100 GB SSD |

The smallest size is for the `minimal` [profile](profiles.md). A profile is a ready-made smaller set of parts: `minimal` leaves out log collection, replicated storage and single sign-on. **You do not have to choose one.** If you do nothing, you get the default installation, with everything these pages describe. arm64 is untested. For three machines, see [sizing](sizing.md).

You also need:

- **An operating system on the machine,** with root or `sudo` access over SSH. [Prepare a fresh cluster](fresh-install.md#1-choose-the-node-os) lists the choices.
- **A model server, if you want to chat.** Tockmox ships no models. Have the address of a server with an OpenAI-compatible API (such as llama.cpp, LM Studio or vLLM), or an API key for a hosted provider. See [the AI plane](../usage/ai-plane.md).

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

- **You can add a wildcard DNS record**, `*.int.example.com` in this example. You add it during the installation, once you know the address.
- **Your cluster's machines use the same DNS server.** A name that works only on your own computer is not enough, and sign-in fails without it.

### Add the wildcard record with dnsmasq or Pi-hole

Use this part if your home DNS server runs dnsmasq, or Pi-hole, which runs dnsmasq. Add the record during the installation, once you know the load-balancer address. Each command block that needs an address starts with a line that sets it. Replace `YOUR_LOAD_BALANCER_ADDRESS` with that address, and `YOUR_DNS_SERVER_ADDRESS` with the address of your DNS server, on that first line. Run the commands on the DNS server, unless a step says otherwise.

1. Check that dnsmasq reads files in `/etc/dnsmasq.d/`.

    ```bash
    grep '^conf-dir' /etc/dnsmasq.conf
    ```

    **Success condition:** the output includes `/etc/dnsmasq.d/`. If it prints nothing, do step 2 with `/etc/dnsmasq.conf` in place of `/etc/dnsmasq.d/tockmox.conf`, and add the line at the end of that file.

2. Add the wildcard line. It answers for `int.example.com` and every name under it, such as `auth.int.example.com`.

    ```bash
    LOAD_BALANCER_ADDRESS=YOUR_LOAD_BALANCER_ADDRESS
    echo "address=/int.example.com/$LOAD_BALANCER_ADDRESS" | sudo tee /etc/dnsmasq.d/tockmox.conf > /dev/null
    ```

    **Success condition:** `grep address= /etc/dnsmasq.d/tockmox.conf` prints `address=/int.example.com/` followed by your load-balancer address.

3. Restart dnsmasq. A reload does not re-read the configuration file, so a new line needs a restart.

    ```bash
    sudo systemctl restart dnsmasq
    ```

    **Success condition:** `systemctl is-active dnsmasq` prints `active`.

4. Ask the DNS server for a name under the domain. You can run this from any computer on your network that uses this DNS server.

    ```bash
    DNS_SERVER_ADDRESS=YOUR_DNS_SERVER_ADDRESS
    dig +short anything.int.example.com @"$DNS_SERVER_ADDRESS"
    ```

    **Success condition:** the output is your load-balancer address. `dig` is in the `dnsutils` package on Debian and Ubuntu.

5. **The way back:** remove the line, then restart dnsmasq. If you added the line to `/etc/dnsmasq.conf` instead, delete that line from the file.

    ```bash
    sudo rm /etc/dnsmasq.d/tockmox.conf
    sudo systemctl restart dnsmasq
    ```

    **Success condition:** the command from step 4 prints nothing.

**Pi-hole:** Pi-hole runs dnsmasq, but where its custom dnsmasq settings go, and how its DNS service restarts, depend on the Pi-hole version. This page has not checked either against any Pi-hole version. Use the same `address=` line, put it where your Pi-hole version documents custom dnsmasq settings, restart the DNS service the way that version documents, and then run the step 4 test.

**Limit:** this recipe is written from dnsmasq's documented `address=` syntax. This project has not tested it on dnsmasq or on any Pi-hole version. If a step does not match what you see, check your DNS server's own documentation before you go on.

## 4. Get your workstation ready

Your workstation is the computer you type on. The commands are written for macOS and Linux. These pages do not cover Windows as a workstation.

1. Install the tools you need first. The macOS commands use [Homebrew](https://brew.sh).

    **`git` 2.34 or newer, `ssh` and `curl`**

    - Debian or Ubuntu: `sudo apt-get install -y git openssh-client curl`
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
    - **Install them yourself.** On Debian or Ubuntu, run `sudo apt-get install -y openssl age python3 curl tar dnsutils` (`dig` is in `dnsutils`). On macOS, run `brew install age bash`, then open a new terminal; you have the others already. The bash that macOS ships is too old for the installer. One more, `kubeseal`, has to match your cluster, so the installation page [installs it](install.md#install-kubeseal) when the cluster is ready. Any recent `python3` works. Only one optional step, publishing the documentation, needs 3.11 or newer.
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

**Next:** [Prepare a fresh cluster](fresh-install.md), or [prepare a cluster you already have](existing-cluster.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
