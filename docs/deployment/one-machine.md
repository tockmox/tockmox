---
okf_version: "0.2"
type: HowTo
title: "Prepare one machine"
description: "From a bare machine with openSUSE MicroOS to a small Kubernetes cluster that is ready for Tockmox."
tags: [installation, k3s, microos, kubernetes, one-machine]
status: draft
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Prepare one machine

This page puts a small Kubernetes, k3s, on one machine. At the end, your own computer controls it.

**It covers one setup:** one machine with **openSUSE MicroOS**, the setup that every release is tested on. For another system, for three machines or for more choices, use [prepare a fresh cluster](fresh-install.md). [How far each setup is tested](deployment-shapes.md). For a cluster that you have already, use [prepare a cluster you already have](existing-cluster.md).

## Before you begin

| What you need | How to check |
|---|---|
| A machine with openSUSE MicroOS, 8 cores, 24 GB of memory and a 250 GB SSD. **In a virtual machine,** read [virtual machines](virtual-machines.md) first | Run `nproc && free -g` on it |
| SSH to it, and `sudo` | Run `sudo -n true` on it |
| An address that never changes. Reserve it in your router's DHCP settings | You know the address |
| Your own computer, with the [tools](prerequisites.md#4-get-your-workstation-ready) | `kubectl version --client && helm version --short` |

**No openSUSE MicroOS on the machine yet?** Get it from [the openSUSE download page](https://get.opensuse.org/microos/). For a real machine, take the **ISO image**, which has an installer. For a virtual machine, there are ready images too. That page also says how to check your download, and how to set a password or an SSH key for the first start. Come back when you can sign in over SSH.

**NODE** is that machine, over SSH. **WORKSTATION** is your own computer.

## 1. Add the storage packages

1. Stop automatic updates while you work, and see whether one waits already.

    **NODE**

    ```bash
    sudo systemctl disable --now transactional-update.timer rebootmgr.service
    sudo snapper list
    ```

    **Is there one line with `-` and another with `+` after its number?** Then an update waits. Run `sudo reboot`, sign in again, and go on.

2. Install the packages. The machine restarts.

    **NODE**

    ```bash
    sudo transactional-update --non-interactive pkg install \
        open-iscsi nfs-client cryptsetup
    sudo reboot
    ```

3. Sign in again, and start the storage service.

    **NODE**

    ```bash
    sudo systemctl enable --now iscsid
    systemctl is-active iscsid && ls /usr/sbin/iscsiadm
    timedatectl status | grep synchronized
    ```

**Success condition:** it prints `active`, then `/usr/sbin/iscsiadm`, then `System clock synchronized: yes`.

## 2. Install Kubernetes

1. Install it. **An error in the middle is expected:** `Job for k3s.service failed`. The last two lines fix it.

    **NODE**

    ```bash
    export K3S_VERSION=v1.36.4+k3s1
    curl -sfL https://get.k3s.io | \
      INSTALL_K3S_VERSION="$K3S_VERSION" \
      INSTALL_K3S_SKIP_SELINUX_RPM=true \
      INSTALL_K3S_SELINUX_WARN=true \
      INSTALL_K3S_EXEC="server \
        --disable traefik \
        --disable servicelb \
        --secrets-encryption \
        --secrets-encryption-provider secretbox \
        --tls-san $(uname -n) \
        --write-kubeconfig-mode 644" sh -
    sudo restorecon -R /usr/local/bin/k3s /var/lib/rancher
    sudo systemctl enable --now k3s
    ```

2. Wait a minute. Then keep k3s from changing its storage setting at each restart, and check everything.

    **NODE**

    ```bash
    sudo touch /var/lib/rancher/k3s/server/manifests/local-storage.yaml.skip
    sudo /usr/local/bin/k3s kubectl get nodes
    findmnt -o TARGET,PROPAGATION /
    sudo /usr/local/bin/k3s kubectl get pods -A | grep -Ei 'traefik|svclb' || echo "neither running: correct"
    ```

**Success condition:** one node, `Ready`; the word `shared`; and `neither running: correct`. **If it says `private` and not `shared`,** fix it with [step 4e of the long page](fresh-install.md#4e-finish-every-node--both-shapes). Storage fails later without it.

## 3. Control it from your computer

The file `k3s.yaml` lets a computer control the cluster. **Treat it like a password.**

1. Make a copy that you can fetch.

    **NODE**

    ```bash
    sudo install -m 600 -o "$(id -u)" -g "$(id -g)" /etc/rancher/k3s/k3s.yaml "$HOME/k3s.yaml"
    ```

2. **YOU SUPPLY:** your user name on the machine, and its address. This fetches the file into one of its own, so it changes no other cluster that you use.

    **WORKSTATION**

    ```bash
    export NODE_USER=YOUR_NODE_USER
    export NODE_IP=YOUR_NODE_ADDRESS
    mkdir -p "$HOME/.kube"
    scp "$NODE_USER@$NODE_IP:k3s.yaml" "$HOME/.kube/tockmox"
    chmod 600 "$HOME/.kube/tockmox"
    export KUBECONFIG="$HOME/.kube/tockmox"
    kubectl config set-cluster default --server="https://$NODE_IP:6443"
    kubectl config rename-context default tockmox
    kubectl get nodes
    ```

3. Delete the copy on the machine: `rm ~/k3s.yaml`.

**Success condition:** your computer lists the node, `Ready`.

**On a Mac, does it say `no route to host`?** Allow your terminal in **System Settings > Privacy & Security > Local Network**, quit it with Cmd-Q, and open it again. For anything else, see [if something looks wrong](fresh-install.md#if-something-looks-wrong).

## What is not certified here

- **This page has not been followed from start to finish yet.** Its commands come from [prepare a fresh cluster](fresh-install.md), where parts of them are run by tests. The commands of step 3, number 2, are new.
- **Installing openSUSE MicroOS itself is not covered here.** For that, follow openSUSE's own pages.

## Next

[Install Tockmox](install-one-machine.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.1 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
