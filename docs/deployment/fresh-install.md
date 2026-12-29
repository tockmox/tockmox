---
okf_version: "0.2"
type: HowTo
title: "Prepare a fresh cluster"
description: "The recommended path: build a three-node or single-node k3s cluster with the settings Tockmox expects, install ArgoCD and sealed-secrets, and decide the four values."
tags: [deployment, k3s, fresh-install, argocd, sealed-secrets, microos]
status: stable
generated:
  by: hand
  at: 2026-09-01
tockmox:
  classification: public
  audience: [operator]
---

# Prepare a fresh cluster

This page takes you from a bare Linux machine to a cluster that is ready for Tockmox. You install k3s (a small Kubernetes), then ArgoCD and sealed-secrets.

**One machine with openSUSE MicroOS?** Use [the short page](one-machine.md). This is the long page, with every choice.

**One machine or three?** Both are here. If this is your first time, use one: it is quicker, and it is the setup every release is tested on.

**Already have a Kubernetes cluster?** Go to [prepare a cluster you already have](existing-cluster.md) instead.

[Why the fresh cluster is built this way](fresh-install-notes.md) explains the reason for each choice. You do not need it to finish this page.

## Before you begin

| What you need | How to check |
|---|---|
| **One machine, or three.** x86_64, with the operating system installed. For a default installation on **one** machine: 8 cores, 24 GB of memory and a 250 GB SSD. For **three**: 8 cores, 32 GB and a 500 GB SSD **each**. The smallest that works, one machine with 4 cores, 12 GB and 100 GB, is only for the [minimal profile](profiles.md) | `nproc && free -g` on each. `free` rounds down, so a 24 GB machine shows 23 |
| **Root or `sudo`** on each machine, over SSH | `sudo -n true` |
| **A workstation** with `kubectl`, `helm` and `git` | `kubectl version --client && helm version && git --version` |
| **On macOS, Local Network access** for your terminal | Turned on in **System Settings > Privacy & Security > Local Network**, and the terminal quit with Cmd-Q and opened again since |
| **The four settings** from [prerequisites](prerequisites.md#3-decide-four-settings): LAN range, load-balancer range, internal domain and model server | You have them written down |
| **An internal DNS zone you control**, where you can add a wildcard record | `dig +short SOA <your-zone> @<your LAN resolver>` returns a record |
| **A safe place off this machine** for a private key | A password manager or an encrypted drive |

**Installing in virtual machines?** Read [virtual machines](virtual-machines.md) before step 1. A cloned machine needs a new `machine-id` before it joins, and four hypervisor settings can break Tockmox.

**Time:** about 30 to 60 minutes for one machine, and 2 to 3 hours for three. In two test walks with one machine, the commands and the waiting took 8 to 13 minutes. The rest is an estimate of your reading.

## Where each command runs

The line above each command names the machine to run it on:

| Label | Where |
|---|---|
| **NODE** | On a cluster machine, over SSH or at its console |
| **WORKSTATION** | On your own computer |

- 34 blocks run on a node.
- 13 blocks run on your workstation.

You will not run them all. Many are for one operating system, or only for three machines.

**On a node, type the full path** `sudo /usr/local/bin/k3s kubectl`. On some systems, openSUSE MicroOS included, `sudo k3s` answers `command not found` on a healthy node.

## What you will have at the end

- A cluster of one machine or three, with every node `Ready`.
- ArgoCD and sealed-secrets running.
- A backup of the sealed-secrets key, kept somewhere safe.
- Four settings written down.

Two things are unfinished on purpose. Nothing hands out load-balancer addresses yet, because Tockmox installs that part. And k3s's own `local-path` storage stays the default, which is correct.

## 1. Choose the node OS

**YOU SUPPLY:** the operating system. It changes the commands in steps 2 and 4.

| Choose | If |
|---|---|
| **openSUSE MicroOS** (recommended) | You want the system Tockmox is developed and tested on. It updates itself as a whole, so installing a package needs a reboot |
| **Debian, Ubuntu, RHEL, Rocky, SLES or openSUSE Leap** | You already run one of these. It is [documented, not gated](deployment-shapes.md): no release test covers it |

**No openSUSE MicroOS on the machine yet?** Get it from [the openSUSE download page](https://get.opensuse.org/microos/). For a real machine, take the **ISO image**, which has an installer. For a virtual machine, there are ready images too. That page also says how to check your download, and how to set a password or an SSH key for the first start. Come back when you can sign in over SSH.

## 2. Install the storage packages, on every node

Tockmox's storage, Longhorn, needs these packages before it starts. Follow the part for your operating system, on every machine.

### On openSUSE MicroOS

1. Pause automatic updates and reboots, so that neither interrupts your work.

    **NODE** ... every node, on MicroOS

    ```bash
    sudo systemctl disable --now transactional-update.timer rebootmgr.service
    ```

2. Check whether an update is already waiting. On a new machine there often is one.

    **NODE** ... every node, on MicroOS

    ```bash
    sudo snapper list
    ```

    Look at the mark after the number at the start of each line:

    - **One line has `*`:** no update is waiting. Go on to number 3.
    - **One line has `-` and another has `+`:** an update is waiting. `-` is the system you are running, and `+` is the one the next boot uses. Run `sudo reboot`, sign in again and repeat this step. If you skip this, the package installation discards the waiting update, with only a warning that is easy to miss.

3. Install the packages. The machine then reboots, and the packages exist only after that.

    **NODE** ... every node

    ```bash
    sudo transactional-update --non-interactive pkg install \
        open-iscsi nfs-client cryptsetup
    sudo reboot
    ```

4. Sign in again after the reboot, and start the iSCSI service.

    **NODE** ... every node, on MicroOS

    ```bash
    sudo systemctl enable --now iscsid
    ```

Turn updates back on when the cluster is up. Step 4e reminds you.

### On Debian or Ubuntu

**NODE** ... every node

```bash
sudo apt-get install -y open-iscsi nfs-common cryptsetup
sudo systemctl enable --now iscsid
```

### On RHEL or Rocky

**NODE** ... every node

```bash
sudo dnf install -y iscsi-initiator-utils nfs-utils cryptsetup
sudo systemctl enable --now iscsid
```

### On SLES or openSUSE Leap

**NODE** ... every node

```bash
sudo zypper install -y open-iscsi nfs-client cryptsetup
sudo systemctl enable --now iscsid
```

### Check it

**NODE** ... every node

```bash
systemctl is-active iscsid && ls /usr/sbin/iscsiadm
```

**Success condition:** it prints `active`, then `/usr/sbin/iscsiadm`.

## 3. Choose your cluster shape

**YOU SUPPLY:** how many machines.

| Machines | Choose it if | Know this |
|---|---|---|
| **One** | You are trying Tockmox, or can live with an outage while you rebuild | Everything works. Nothing survives losing the machine |
| **Three** (recommended for long-term use) | You need the cluster to survive losing one machine | It is [documented, not gated](deployment-shapes.md): no release test installs three nodes |

- **Never use two.** If either machine fails, the cluster stops, so two are worse than one.
- **Need more than three?** Keep three servers and add the rest as workers, in step 4d.
- **You cannot turn one into three without rebuilding the first machine.** Starting with one is still a good way to learn. Plan to rebuild it.

### Before you install, on every node

**NODE** ... every node

```bash
hostnamectl
ip -4 addr show
timedatectl status
```

**Success condition:**

- Each machine has its own host name.
- Each has an address that will not change. In the second command's output, find the line that starts with `inet` and has the machine's address. If that line has the word `dynamic`, your router chose the address and can change it. Reserve it for this machine in your router's DHCP settings (a "DHCP reservation"). Without `dynamic`, it is fixed on the machine itself.
- `System clock synchronized` reads `yes`. Clusters and certificates fail when clocks disagree.

**With three machines,** they must also reach each other on 6443/TCP, 2379-2380/TCP (servers only), 8472/UDP and 10250/TCP.

### A host name of more than 63 characters

Kubernetes cannot register a machine under a name longer than 63 characters: k3s installs, and the node never becomes `Ready`. Some cloud images use the full domain name as the host name, which can be longer than that. Run this on every machine, before you install. When the name is short enough, it changes nothing.

**NODE** ... every node

```bash
if [ "$(hostname | awk '{ print length($0) }')" -gt 63 ] && ! sudo grep -qs '^node-name:' /etc/rancher/k3s/config.yaml; then
  sudo mkdir -p /etc/rancher/k3s
  echo "node-name: $(hostname -s)" | sudo tee -a /etc/rancher/k3s/config.yaml
fi
```

**Success condition:** it prints nothing, or one line that starts with `node-name:`. k3s then uses that shorter name for the machine. With three machines, the shorter names must differ.

## 4. Install k3s

### Set these on each node before you start

**YOU SUPPLY:** `YOUR_API_HOSTNAME`, the name `kubectl` will use for the cluster.

- **One machine:** use the machine's own host name.
- **Three machines:** use a DNS name you control that is not one machine's name, so that it can outlive any of them. See [the API endpoint](../administration/api-endpoint.md).

**NODE** ... every node, at the start of your session on it.

```bash
export K8S_API_NAME=YOUR_API_HOSTNAME
export K3S_VERSION=v1.36.4+k3s1
echo "api name: $K8S_API_NAME   k3s: $K3S_VERSION"
```

**Success condition:** the last line prints your host name and `v1.36.4+k3s1`. Use the same k3s version on every machine.

These values last only for this SSH session. If you sign in again, run the block again.

### 4a. The first server ... BOTH SHAPES, on node 1

Run **one** of these four blocks, on your first machine.

**One node, on openSUSE MicroOS** ... **NODE 1**.

```bash
: "${K8S_API_NAME:?export K8S_API_NAME first, see Set these on each node}"
: "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
curl -sfL https://get.k3s.io | \
  INSTALL_K3S_VERSION="$K3S_VERSION" \
  INSTALL_K3S_SKIP_SELINUX_RPM=true \
  INSTALL_K3S_SELINUX_WARN=true \
  INSTALL_K3S_EXEC="server \
    --disable traefik \
    --disable servicelb \
    --secrets-encryption \
    --secrets-encryption-provider secretbox \
    --tls-san $K8S_API_NAME \
    --write-kubeconfig-mode 644" sh -
```

**One node** ... **NODE 1**, on any other system.

```bash
: "${K8S_API_NAME:?export K8S_API_NAME first, see Set these on each node}"
: "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
curl -sfL https://get.k3s.io | \
  INSTALL_K3S_VERSION="$K3S_VERSION" \
  INSTALL_K3S_EXEC="server \
    --disable traefik \
    --disable servicelb \
    --secrets-encryption \
    --secrets-encryption-provider secretbox \
    --tls-san $K8S_API_NAME \
    --write-kubeconfig-mode 644" sh -
```

**Three nodes, on openSUSE MicroOS** ... **NODE 1**.

```bash
: "${K8S_API_NAME:?export K8S_API_NAME first, see Set these on each node}"
: "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
curl -sfL https://get.k3s.io | \
  INSTALL_K3S_VERSION="$K3S_VERSION" \
  INSTALL_K3S_SKIP_SELINUX_RPM=true \
  INSTALL_K3S_SELINUX_WARN=true \
  INSTALL_K3S_EXEC="server --cluster-init \
    --disable traefik \
    --disable servicelb \
    --secrets-encryption \
    --secrets-encryption-provider secretbox \
    --tls-san $K8S_API_NAME \
    --write-kubeconfig-mode 644" sh -
```

**Three nodes** ... **NODE 1**, on any other system.

```bash
: "${K8S_API_NAME:?export K8S_API_NAME first, see Set these on each node}"
: "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
curl -sfL https://get.k3s.io | \
  INSTALL_K3S_VERSION="$K3S_VERSION" \
  INSTALL_K3S_EXEC="server --cluster-init \
    --disable traefik \
    --disable servicelb \
    --secrets-encryption \
    --secrets-encryption-provider secretbox \
    --tls-san $K8S_API_NAME \
    --write-kubeconfig-mode 644" sh -
```

**On MicroOS, the installer ends with an error, and that is expected.** It says `Job for k3s.service failed because the control process exited with error code.` Run this block next, which fixes it:

**NODE** ... every node, on MicroOS.

```bash
sudo restorecon -R /usr/local/bin/k3s /var/lib/rancher
sudo systemctl enable --now k3s
```

If it prints `restorecon: open(/var/lib/rancher) failed: No such file or directory`, ignore that line.

Then check the result, on any system:

**NODE** ... 1

```bash
sudo /usr/local/bin/k3s kubectl get nodes
```

**Success condition:** one node, `Ready`. It can take a minute.

**With one machine, go to [step 4e](#4e-finish-every-node--both-shapes) now.**

### 4b. Get the join token ... MULTI-NODE ONLY, on node 1

**NODE** ... 1

```bash
sudo cat /var/lib/rancher/k3s/server/node-token
ip -4 -o addr show scope global | awk '{print $2, $4}'
```

**Success condition:** it prints a long token, then the machine's network addresses.

**YOU SUPPLY:** copy the token and node 1's LAN address. Every machine you add needs both. The token lets a machine join your cluster, so keep it private.

### 4c. Servers two and three ... MULTI-NODE ONLY

Do all of these steps on node 2. When node 2 is `Ready`, do them again on node 3. Do not join both at once.

1. Run [set these on each node](#set-these-on-each-node-before-you-start) on this machine.
2. Set the two values from step 4b.

    **NODE** ... 2, then 3

    ```bash
    export NODE_1_IP=YOUR_NODE_1_IP
    export NODE_TOKEN=YOUR_NODE_TOKEN
    ```

3. Join the cluster. Run **one** of these two blocks.

    **NODE** ... 2, then 3, on any system except MicroOS

    ```bash
    : "${K8S_API_NAME:?export K8S_API_NAME first, see Set these on each node}"
    : "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
    : "${NODE_1_IP:?export NODE_1_IP first, see the block above}"
    : "${NODE_TOKEN:?export NODE_TOKEN first, see the block above}"
    curl -sfL https://get.k3s.io | \
      INSTALL_K3S_VERSION="$K3S_VERSION" \
      INSTALL_K3S_EXEC="server \
        --server https://$NODE_1_IP:6443 \
        --token $NODE_TOKEN \
        --disable traefik \
        --disable servicelb \
        --secrets-encryption \
        --secrets-encryption-provider secretbox \
        --tls-san $K8S_API_NAME \
        --write-kubeconfig-mode 644" sh -
    ```

    **NODE** ... 2, then 3, on MicroOS

    ```bash
    : "${K8S_API_NAME:?export K8S_API_NAME first, see Set these on each node}"
    : "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
    : "${NODE_1_IP:?export NODE_1_IP first, see the block above}"
    : "${NODE_TOKEN:?export NODE_TOKEN first, see the block above}"
    curl -sfL https://get.k3s.io | \
      INSTALL_K3S_VERSION="$K3S_VERSION" \
      INSTALL_K3S_SKIP_SELINUX_RPM=true \
      INSTALL_K3S_SELINUX_WARN=true \
      INSTALL_K3S_EXEC="server \
        --server https://$NODE_1_IP:6443 \
        --token $NODE_TOKEN \
        --disable traefik \
        --disable servicelb \
        --secrets-encryption \
        --secrets-encryption-provider secretbox \
        --tls-san $K8S_API_NAME \
        --write-kubeconfig-mode 644" sh -
    ```

4. On MicroOS, run the `restorecon` block from [step 4a](#4a-the-first-server--both-shapes-on-node-1) on this machine. The join is not finished without it.
5. Check the result.

    **NODE** ... 2, then 3

    ```bash
    sudo /usr/local/bin/k3s kubectl get nodes
    ```

**Success condition:** every machine so far is `Ready`, with the roles `control-plane,etcd`.

### 4d. Optional: add a worker node

Skip this if you have three machines or fewer. A worker adds capacity, not safety. Repeat these steps for each worker, now or later.

1. Install the [storage packages](#2-install-the-storage-packages-on-every-node) on the new machine.
2. Run [set these on each node](#set-these-on-each-node-before-you-start) on it.
3. Put the two values from [step 4b](#4b-get-the-join-token--multi-node-only-on-node-1) into **one** of these blocks, and run it.

    **NODE** ... the new worker, on any system except MicroOS

    ```bash
    export NODE_1_IP=YOUR_NODE_1_IP
    export NODE_TOKEN=YOUR_NODE_TOKEN
    : "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
    curl -sfL https://get.k3s.io | \
      INSTALL_K3S_VERSION="$K3S_VERSION" \
      K3S_URL="https://$NODE_1_IP:6443" \
      K3S_TOKEN="$NODE_TOKEN" sh -
    ```

    **NODE** ... the new worker, on MicroOS.

    ```bash
    export NODE_1_IP=YOUR_NODE_1_IP
    export NODE_TOKEN=YOUR_NODE_TOKEN
    : "${K3S_VERSION:?export K3S_VERSION first, see Set these on each node}"
    curl -sfL https://get.k3s.io | \
      INSTALL_K3S_VERSION="$K3S_VERSION" \
      INSTALL_K3S_SKIP_SELINUX_RPM=true \
      INSTALL_K3S_SELINUX_WARN=true \
      K3S_URL="https://$NODE_1_IP:6443" \
      K3S_TOKEN="$NODE_TOKEN" sh -
    ```

4. On MicroOS, start the worker's service. Its name is `k3s-agent`, not `k3s`.

    **NODE** ... the new worker, on MicroOS.

    ```bash
    sudo restorecon -R /usr/local/bin/k3s /var/lib/rancher
    sudo systemctl enable --now k3s-agent
    ```

5. Check the result from the first server.

    **NODE** ... 1

    ```bash
    sudo /usr/local/bin/k3s kubectl get nodes
    ```

**Success condition:** every machine is `Ready`, and the new worker shows `<none>` under `ROLES`. If it shows `control-plane,etcd`, it joined as a server by mistake.

### 4e. Finish every node ... BOTH SHAPES

1. Check that storage mounts can be shared.

    **NODE** ... every node

    ```bash
    findmnt -o TARGET,PROPAGATION /
    ```

    If it says `shared`, go to step 2. If it says `private` or `slave`, do these steps on that machine:

    1. Open the service's settings. On a worker, use `k3s-agent.service`.

        **NODE** ... every node that needs it

        ```bash
        sudo systemctl edit k3s.service
        ```

    2. Add these two lines above the line `### Lines below this comment will be discarded`, and save.

        ```ini
        [Service]
        MountFlags=shared
        ```

    3. Restart the service. On a worker, use `k3s-agent`.

        **NODE** ... every node that needs it

        ```bash
        sudo systemctl daemon-reload
        sudo systemctl restart k3s
        ```

2. Check each server.

    **NODE** ... every server

    ```bash
    sudo /usr/local/bin/k3s kubectl get nodes
    findmnt -o TARGET,PROPAGATION /
    sudo /usr/local/bin/k3s kubectl get pods -A | grep -Ei 'traefik|svclb' || echo "neither running: correct"
    sudo /usr/local/bin/k3s kubectl version
    ```

    **Success condition:** every node is `Ready`, `/` is `shared`, the third command prints `neither running: correct`, and the server version is the one you set.

3. Check each worker, if you have any.

    **NODE** ... every worker

    ```bash
    findmnt -o TARGET,PROPAGATION /
    systemctl is-active k3s-agent
    ```

    **Success condition:** `/` is `shared`, and the service is `active`.

4. On MicroOS, turn automatic updates back on: run `sudo systemctl enable --now transactional-update.timer rebootmgr.service` on every node. If you want no reboots during the rest of the installation, do this at the end instead. The installation page [reminds you](install.md#finish-the-installation). A machine that never updates is a risk of its own.

Do not skip the `shared` check. Without it the node still says `Ready`, and storage fails much later with an unrelated error.

### Then take the kubeconfig to your workstation ... BOTH SHAPES

The kubeconfig is the file that lets `kubectl` control the cluster. **It holds the cluster's administrator credential, so treat it like a password.**

1. On the first server, make a copy that only you can read.

    **NODE** ... 1

    ```bash
    sudo install -m 600 -o "$(id -u)" -g "$(id -g)" /etc/rancher/k3s/k3s.yaml "$HOME/k3s.yaml"
    ```

2. On your workstation, run `mkdir -p ~/.kube`.
3. On your workstation, copy the file: `scp YOUR_NODE_USER@YOUR_NODE_ADDRESS:k3s.yaml ~/.kube/config`

    **If you already have a `~/.kube/config`, do not overwrite it.** Use another file name, and run `export KUBECONFIG=` followed by its path.

4. **On the server, delete the copy:** `rm ~/k3s.yaml`. It is an administrator credential, so do not leave it there.

5. On your workstation, open the file in an editor and replace `127.0.0.1` with an address that reaches the cluster. With one machine, use that machine's address. With three, choose from [the API endpoint](../administration/api-endpoint.md): if you use one machine's address and lose that machine, `kubectl` stops working although the cluster is fine.
6. Check it.

    **WORKSTATION**

    ```bash
    kubectl get nodes
    ```

**Success condition:** it lists your nodes, and every one is `Ready`. If it says `no route to host` on a Mac, see [if something looks wrong](#if-something-looks-wrong).

### Name the cluster, once, before anything writes to it

From here on, commands change your cluster. This step makes sure they reach the right one.

**YOU SUPPLY:** `YOUR_KUBE_CONTEXT`. Run `kubectl config current-context` to see the name.

**WORKSTATION**

```bash
export KUBE_CONTEXT=YOUR_KUBE_CONTEXT
kubectl config view --minify --context="$KUBE_CONTEXT" \
  -o jsonpath='{.clusters[0].cluster.server}{"\n"}'
```

**Success condition:** it prints the address of the cluster you just built. Check the address, not only the name. Installing on the wrong cluster cannot be undone.

If you open a new terminal, run this block again. The later commands stop with a message when the name is missing, so that they never reach another cluster by accident.

### 4f. Prove the cluster survives a node loss ... MULTI-NODE ONLY

Do this now, while the cluster is empty. No release test covers three nodes, so your own test is the only proof.

1. Choose a **server**, not a worker. If your kubeconfig names one machine's address, choose a different machine.
2. Turn it off hard, from its power button or the hypervisor. A clean shutdown tests something else.
3. Wait about 40 seconds, and look.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
    kubectl --context="$KUBE_CONTEXT" get nodes
    kubectl --context="$KUBE_CONTEXT" get pods -A -o wide | grep -v Running
    ```

    **Success condition:** the machine you turned off is `NotReady`, every other machine is `Ready`, and the commands still answer.

4. Turn the machine on again, and wait until it is `Ready`.

**If the commands stop answering,** run `sudo /usr/local/bin/k3s kubectl get nodes` on a server that is still on:

- **It answers:** the cluster is healthy. Your kubeconfig names the machine you turned off.
- **It does not answer:** you do not have three servers. Check that nodes 2 and 3 joined with step 4c, not step 4d.

## 5. Stop k3s re-asserting its StorageClass default

k3s resets its storage settings at every restart. This file stops that, so a later choice of yours stays.

**NODE** ... every server. Not a worker.

```bash
sudo touch /var/lib/rancher/k3s/server/manifests/local-storage.yaml.skip
```

Check it on the same machines. The `sudo` is needed: without it you get `Permission denied` even when the file is there.

**NODE** ... every server

```bash
sudo ls /var/lib/rancher/k3s/server/manifests/local-storage.yaml.skip
```

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
kubectl --context="$KUBE_CONTEXT" get storageclass
```

**Success condition:** the file exists on every server, and `local-path` is still listed as `(default)`.

If you rebuild a server later, create the file on it again. k3s does not copy it between servers.

**With three or more machines,** you also raise Longhorn's copy count during the installation, at [step 1d](install.md#1d-set-the-longhorn-replica-counts--three-or-more-nodes-only). One copy protects nothing.

## 6. Install ArgoCD

ArgoCD installs Tockmox and keeps it up to date.

1. Check that your workstation reaches the cluster.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
    kubectl --context="$KUBE_CONTEXT" get --raw /version
    ```

    **Success condition:** it prints version details. If it prints `no route to host`, see [if something looks wrong](#if-something-looks-wrong).

2. Find the newest version.

    **WORKSTATION**

    ```bash
    helm repo add argo https://argoproj.github.io/argo-helm
    helm repo update
    helm search repo argo/argo-cd --versions | head -5
    export ARGOCD_CHART_VERSION="$(helm search repo argo/argo-cd --versions \
      | awk 'NR==2 {print $2}')"
    helm search repo argo/argo-cd --version "$ARGOCD_CHART_VERSION"
    ```

    **Success condition:** the last line shows the version you are about to install. Its `APP VERSION` is `2.6` or newer. The chart version is a different number.

    **Take the newest, which is what the block chooses.** It can be newer than the version the project's own tests name. That is still the better choice, because security fixes arrive in new versions. [Which ArgoCD version, and why](fresh-install-notes.md#argocd) says what was tested.

    If `APP VERSION` is older than `2.6`, set `ARGOCD_CHART_VERSION` yourself to a newer chart from the list.

3. Install it. This can take five minutes. `helm` then prints notes about what to do next. Ignore them, and follow this page.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
    : "${ARGOCD_CHART_VERSION:?run the block above first}"
    helm install argocd argo/argo-cd \
      --version "$ARGOCD_CHART_VERSION" \
      --kube-context="$KUBE_CONTEXT" \
      --namespace argocd --create-namespace \
      --set controller.metrics.enabled=true \
      --set controller.metrics.serviceMonitor.enabled=false \
      --set server.metrics.enabled=true \
      --set server.metrics.serviceMonitor.enabled=false \
      --set repoServer.metrics.enabled=true \
      --set repoServer.metrics.serviceMonitor.enabled=false
    kubectl --context="$KUBE_CONTEXT" -n argocd wait --for=condition=available \
      --timeout=300s deployment/argocd-server
    ```

4. Check it.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
    kubectl --context="$KUBE_CONTEXT" -n argocd wait --for=condition=available --timeout=300s \
      deployment/argocd-server
    kubectl --context="$KUBE_CONTEXT" get crd applicationsets.argoproj.io
    kubectl --context="$KUBE_CONTEXT" -n argocd get deployment argocd-server \
      -o jsonpath='{.spec.template.spec.containers[0].image}'
    ```

**Success condition:** the first command prints `condition met`, the second lists `applicationsets.argoproj.io`, and the third ends in a version of `v2.6` or newer.

Do not let ArgoCD manage itself. [ArgoCD](../administration/argocd.md#why-it-is-a-prerequisite) explains why.

### Your site repository: nothing to create on the built-in forge

Your configuration will live in a Git repository. By default, Tockmox runs [its own Git server](../administration/site-forge.md) for it and creates the repository later, so you do nothing now. **Go to [confirm ArgoCD's metrics came up](#confirm-argocds-metrics-came-up).**

Only if you want to keep it on your own server, such as GitHub or GitLab (`site.forge: external`), do the next two parts first.

### Create your site repository

**Your own Git server only.** Create one repository, with these settings:

| Setting | Choose |
|---|---|
| **Name** | Any. `tockmox-site` is easy to recognise |
| **Visibility** | Private is fine, and usual |
| **Contents** | Empty: no README, no `.gitignore`, no license. The installer writes them |
| **Branch** | Leave the server's default. Your first push creates `main` |

Do not push anything yet.

### If your site repository will be private

**Your own Git server only.** Create an access token that can only **read**, and only **this one repository**. Keep it in your password manager. You give it to ArgoCD in [phase 2 of the installation](install.md#phase-2--publish-it).

**Success condition:** you have a read-only token for one repository.

Without it, every part of Tockmox shows `Unknown` with a [`ComparisonError`](../administration/argocd.md#a-missing-repository-credential-names-nothing-useful) that does not mention the token.

### Confirm ArgoCD's metrics came up

**WORKSTATION**

```bash
: "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
kubectl --context="$KUBE_CONTEXT" -n argocd get svc | grep metrics
```

**Success condition:** it lists three services. If it lists none, run the install block from step 6 again, with `helm upgrade` in place of `helm install`.

## 7. Install sealed-secrets, with your own key

sealed-secrets encrypts your credentials, so that you can keep them safely in Git. Only your cluster can open them.

1. Choose the version that Tockmox's own installer uses, and look at it.

    **WORKSTATION**

    ```bash
    export SEALED_SECRETS_CHART_VERSION=2.20.0
    helm show chart oci://registry-1.docker.io/bitnamicharts/sealed-secrets \
      --version "$SEALED_SECRETS_CHART_VERSION" \
      | grep -E '^(version|appVersion):'
    ```

    **Success condition:** it prints `appVersion: 0.40.0` and `version: 2.20.0`. The first is the version of sealed-secrets, and the second is the chart's own number.

2. Install it. Use this `oci://` address. The other published sources are missing or out of date. `helm` prints long notes here too, about installing `kubeseal` and creating secrets. Ignore them: the installation page does both.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
    : "${SEALED_SECRETS_CHART_VERSION:?run the block above first}"
    helm install sealed-secrets \
      oci://registry-1.docker.io/bitnamicharts/sealed-secrets \
      --version "$SEALED_SECRETS_CHART_VERSION" \
      --kube-context="$KUBE_CONTEXT" \
      --namespace kube-system
    ```

3. Check it.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
    kubectl --context="$KUBE_CONTEXT" -n kube-system get deployment sealed-secrets -o \
      jsonpath='{.status.readyReplicas}'
    ```

**Success condition:** it prints `1`. If it prints nothing, wait a minute and run it again.

### Back up the controller's private key. Now.

**If you lose this key, every credential you encrypt with it is unreadable for good.**

**YOU SUPPLY:** a place that is not on this cluster and not on this workstation, such as a password manager or an encrypted USB drive in a drawer.

**Anyone who has this file can read all your encrypted credentials.** It is not encrypted itself. Never put it in a Git repository.

1. Change to a folder that is **not** inside a Git repository.
2. Export the key. The block refuses to run inside a Git repository.

    **WORKSTATION**

    ```bash
    : "${KUBE_CONTEXT:?export KUBE_CONTEXT first, see Name the cluster}"
    if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
      echo "This directory is inside a git repository. cd somewhere outside it, then run this again." >&2
    else
      ( umask 077
        kubectl --context="$KUBE_CONTEXT" -n kube-system get secret \
          -l sealedsecrets.bitnami.com/sealed-secrets-key \
          -o yaml > sealed-secrets-key-BACKUP.yaml )
      grep -c 'tls.key' sealed-secrets-key-BACKUP.yaml
    fi
    ```

3. Move `sealed-secrets-key-BACKUP.yaml` to your safe place.

**Success condition:** the block printed a number of 1 or more, **and** the file is no longer on your workstation.

The controller makes a new key about every 30 days. [Back up the controller key](../administration/secrets.md#back-up-the-controller-key-now) covers later backups, and how to prove that one works.

## 8. Decide the four values

**YOU SUPPLY:** all four. You enter them at the start of the installation.

| Value | Setting | If it is wrong or missing |
|---|---|---|
| Your LAN range | `global.lanCIDR` | The installation stops |
| A range of free addresses | `addressPool.range` | The installation stops |
| Your internal domain | `global.internalDomain` | No address works, and sign-in fails |
| Your model server, or none | See [the AI plane](../usage/ai-plane.md) | Chat opens with no models |

Check two of them now:

- **The free addresses must be inside your LAN range and outside your DHCP range.** Read the DHCP range from your router, not from memory. An overlap causes network faults days later, on machines that have nothing to do with the cluster. See [the address pool](../administration/load-balancing.md#the-address-pool-needs-a-decision-before-you-start).
- **The cluster must be able to look up names in your domain,** not only your workstation. An entry in your own `/etc/hosts` is not enough: the sign-in page opens, and signing in fails. See [DNS](../administration/identity.md#dns-one-requirement-worth-knowing).

You will add one wildcard DNS record, `*.` and your internal domain, [during the installation](install.md#point-dns-at-traefiks-address). That is when you learn which address it points to. If you prefer one record for each name, see [external integrations](../administration/external-integrations.md#dns-reference-unbound-on-the-firewall).

**Success condition:** all four are written down.

## If something looks wrong

| What you see | Why | What to do |
|---|---|---|
| On a Mac, `kubectl` or `helm` says `no route to host` | macOS is blocking your terminal from the local network. The network is usually fine | Turn on **System Settings > Privacy & Security > Local Network** for your terminal, quit it with Cmd-Q, open it and try twice. [More help](fresh-install-notes.md#no-route-to-host-on-macos) |
| On Linux, `no route to host` | A real network fault | Check the address and the firewall |
| `sudo: k3s: command not found` | `sudo` does not search `/usr/local/bin` on this system | Type `sudo /usr/local/bin/k3s` |
| k3s will not start on MicroOS, with `203/EXEC` | The program file has the wrong security label | Run the `restorecon` block in [step 4a](#4a-the-first-server--both-shapes-on-node-1) |
| `The connection to the server localhost:8080 was refused`, on a new server | k3s is not running on it | On MicroOS, run the `restorecon` block. If you used the other join block by mistake, k3s is waiting for a reboot |
| The same message, on a worker | Workers have no kubeconfig. This is normal | Run `kubectl` commands on a server |
| A worker never appears | Its service is not running | Run the `k3s-agent` block in [step 4d](#4d-optional-add-a-worker-node) |
| k3s installs, and the node never becomes `Ready` | The host name can be longer than 63 characters | Run `k3s-uninstall.sh`, the [host name block](#a-host-name-of-more-than-63-characters), and step 4a again |
| A command stops with `export ... first` | A value is not set in this terminal | Run the block that sets it again |

## What is not certified here

Only one shape is tested for every release: one MicroOS node as a Harvester virtual machine. Three nodes, other operating systems and bare metal are documented here and not tested at a release. See [deployment shapes](deployment-shapes.md).

**This page has not been run from start to finish exactly as written.** The [testing standard](../testing-standard.md) says which parts are run by tests.

## History and corrections

Nothing here is needed to finish the page. [Why the fresh cluster is built this way](fresh-install-notes.md#history) has the corrections made to earlier versions.

## Next

Your cluster is ready. Check that your copy of Tockmox is genuine: [verify what you downloaded](verify.md). Then [install Tockmox](install.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.1 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
