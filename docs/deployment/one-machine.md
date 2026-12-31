---
okf_version: "0.2"
type: HowTo
title: "Prepare one machine"
description: "Make one Linux machine ready for Tockmox."
tags: [installation, one-machine]
status: draft
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Prepare one machine

This page puts k3s, a small Kubernetes, on one machine. Kubernetes runs containers, as Docker does, and also restarts them, connects them and gives them storage. You do not have to know more than that here.

**For three machines, another system or more choices,** use [prepare a fresh cluster](fresh-install.md). **For a cluster that you have already,** use [prepare a cluster you already have](existing-cluster.md).

## Before you begin

| What you need | How to check |
|---|---|
| A machine with 8 cores, 24 GB of memory and a 250 GB SSD. **In a virtual machine,** read [virtual machines](virtual-machines.md) first | `nproc && free -g` on it. 23 GB is normal |
| One of the systems below, installed on it | `cat /etc/os-release` on it |
| SSH to it, and `sudo` | `sudo true` on it gives no error |
| An address that never changes. Reserve it in your router's settings for DHCP, the service that gives out addresses | You know the address |

**Choose the system:**

| System | How far it is tested | Get it |
|---|---|---|
| **openSUSE MicroOS**, a small Linux that updates itself | The release tests run on it | [Download](https://get.opensuse.org/microos/). For a real machine, take the ISO image |
| **Debian 13** or **Ubuntu 24.04** | Each passed a full installation by a script, on 2026-12-27, [with limits](deployment-shapes.md#systems-that-passed-once). No release test repeats that | Use the machine you have |

**No system on it yet?** Take MicroOS. **Debian or Ubuntu already?** Keep it. [Every system, and how far each is tested](deployment-shapes.md).

**NODE** is that machine, over SSH. **WORKSTATION** is your own computer.

## 1. Install Kubernetes

Follow **one** of the two parts.

### On Debian or Ubuntu

1. This installs three storage packages and `curl`, and starts the storage service. If the machine's full name is too long for Kubernetes, it also sets a short one for it.

    **NODE**

    ```bash
    sudo apt-get update
    sudo apt-get install -y curl open-iscsi nfs-common cryptsetup
    sudo systemctl enable --now iscsid
    if [ "$(hostname | awk '{ print length($0) }')" -gt 63 ] && ! sudo grep -qs '^node-name:' /etc/rancher/k3s/config.yaml; then
      sudo mkdir -p /etc/rancher/k3s
      echo "node-name: $(hostname -s)" | sudo tee -a /etc/rancher/k3s/config.yaml
    fi
    sudo modprobe iscsi_tcp
    systemctl is-active iscsid && ls /usr/sbin/iscsiadm
    ```

    **Success condition:** the last two lines are `active` and `/usr/sbin/iscsiadm`. **Does it say `Module iscsi_tcp not found`?** Some cloud images of Debian have a small kernel without it. Install the full one, `linux-image-amd64`, and start the machine with that.

    **On Ubuntu, know this:** it runs `multipathd`, a service for storage with two cables. That can also grab the volumes of Longhorn, Tockmox's storage, and then nothing can use them. If `sudo multipath -ll` prints nothing and gives no error, nothing uses the service, and you can turn it off: `sudo systemctl disable --now multipathd.service multipathd.socket`. **Nobody has tried this by hand yet.** The installation of 2026-12-27 passed without it.

2. This installs k3s, without the parts that Tockmox brings itself.

    **NODE**

    ```bash
    curl -sfL https://get.k3s.io | \
      INSTALL_K3S_VERSION=v1.36.4+k3s1 \
      INSTALL_K3S_EXEC="server \
        --disable traefik \
        --disable servicelb \
        --secrets-encryption \
        --secrets-encryption-provider secretbox \
        --tls-san $(uname -n) \
        --write-kubeconfig-mode 644" sh -
    ```

    **Success condition:** the last line is `[INFO]  systemd: Starting k3s`, with no error after it.

Go on with [step 2](#2-check-it).

### On openSUSE MicroOS

1. This stops automatic updates while you work, and shows whether an update waits already.

    **NODE**

    ```bash
    sudo systemctl disable --now transactional-update.timer rebootmgr.service
    sudo snapper list
    ```

    **Success condition:** one line has `*` after its number. **Does one line have `-`, and another `+`?** Then an update waits. Run `sudo reboot`, sign in again, and go on.

2. This installs three storage packages, and restarts the machine.

    **NODE**

    ```bash
    sudo transactional-update --non-interactive pkg install \
        open-iscsi nfs-client cryptsetup
    sudo reboot
    ```

    **Success condition:** after a minute or two, you can sign in again.

3. This starts the storage service.

    **NODE**

    ```bash
    sudo systemctl enable --now iscsid
    systemctl is-active iscsid && ls /usr/sbin/iscsiadm
    ```

    **Success condition:** it prints `active`, then `/usr/sbin/iscsiadm`.

4. This installs k3s, without the parts that Tockmox brings itself. **An error in the middle is expected:** `Job for k3s.service failed`. The last two lines fix it.

    **NODE**

    ```bash
    curl -sfL https://get.k3s.io | \
      INSTALL_K3S_VERSION=v1.36.4+k3s1 \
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

    **Success condition:** the last command ends without an error.

## 2. Check it

Wait a minute. This looks for the first storage and keeps its setting as it is. Then it checks four things: Kubernetes, the disk, the parts you left out, and the clock.

**NODE**

```bash
sudo /usr/local/bin/k3s kubectl get storageclass local-path \
  && sudo touch /var/lib/rancher/k3s/server/manifests/local-storage.yaml.skip
sudo /usr/local/bin/k3s kubectl get nodes
findmnt -o TARGET,PROPAGATION /
sudo /usr/local/bin/k3s kubectl get pods -A | grep -Ei 'traefik|svclb' || echo "neither running: correct"
timedatectl status | grep synchronized
```

**Success condition:** a line that starts with `local-path`; one machine, `Ready`; the word `shared`; `neither running: correct`; and `System clock synchronized: yes`.

- **`NotReady`, `NotFound`, or no answer yet?** Wait a minute, and run it all again.
- **`synchronized: no`?** A new machine can need three minutes. If it stays `no`, run `sudo timedatectl set-ntp true`. If that answers `NTP not supported`, install the package `chrony`. Certificates fail later without the right time.
- **`private`, and not `shared`?** Fix it with [step 4e of the long page](fresh-install.md#4e-finish-every-node--both-shapes). Storage fails later without it.

## 3. Get the access file

The file `k3s.yaml` lets a computer control the cluster. **Treat it like a password.**

**YOU SUPPLY:** your user name on the machine, and its address. This copies the file to your own computer, puts the machine's address in it, and names the cluster `tockmox`. It changes no other cluster that you use.

**WORKSTATION**

```bash
export NODE_USER=YOUR_NODE_USER
export NODE_IP=YOUR_NODE_ADDRESS
mkdir -p "$HOME/.kube"
( umask 077
  ssh "$NODE_USER@$NODE_IP" cat /etc/rancher/k3s/k3s.yaml \
    | sed -e "s/127\.0\.0\.1/$NODE_IP/" -e "s/: default\$/: tockmox/" \
    > "$HOME/.kube/tockmox" )
grep -E 'server:|current-context:' "$HOME/.kube/tockmox"
```

**Success condition:** it prints `https://`, your machine's address and `:6443`, and then `current-context: tockmox`.

**Does it say `Permission denied` for the file?** Use [the longer way](fresh-install.md#then-take-the-kubeconfig-to-your-workstation--both-shapes). **On a Mac, does it say `no route to host`?** Allow your terminal in **System Settings > Privacy & Security > Local Network**, quit it with Cmd-Q, and open it again. For anything else, see [if something looks wrong](fresh-install.md#if-something-looks-wrong).

## What is not certified here

- **No person has followed this page from start to finish yet.**
- **For Debian 13 and Ubuntu 24.04,** a script ran the same installation commands on 2026-12-27, up to a chat answer and a restored backup. New since then are `curl` in the package list, the full name after `--tls-san`, the look for `local-path`, and the clock check with its way out.
- **The command of step 3 is new.** It was checked against a sample file, and not on a cluster.
- **Not tried:** a machine with its own firewall on, such as `ufw`, and one that you have used for other things.

## Next

[Install Tockmox from a page in your browser](install-in-your-browser.md), or [type the commands yourself](install-one-machine.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
