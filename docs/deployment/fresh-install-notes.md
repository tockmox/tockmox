---
okf_version: "0.2"
type: Reference
title: "Why the fresh cluster is built this way"
description: "The reasons behind the steps for preparing a fresh cluster: the k3s options, the node settings, the version choices, and what was measured."
tags: [deployment, k3s, fresh-install, explanation, microos, macos]
status: stable
generated:
  by: hand
  at: 2026-12-23
tockmox:
  classification: public
  audience: [operator]
---

# Why the fresh cluster is built this way

[Prepare a fresh cluster](fresh-install.md) gives the steps. This page gives the reasons, for when you want to change a step or a step surprises you. You do not need it to finish the installation.

## The commands

### Why the machine is named above the command

A label inside a command block is lost when you use a copy button. The machine is the one thing you must not get wrong, so it is in the text above.

No command block contains a `#` comment line. macOS uses zsh, where a pasted `# NODE` line returns `zsh: command not found: #`. A comment at the end of a line is worse, because it fails quietly: `sudo systemctl restart k3s # k3s-agent on a worker` passes every word after `k3s` to `systemctl`.

### Why the full path to k3s

The k3s installer puts its program in `/usr/local/bin`, and `sudo` does not always search there. openSUSE MicroOS keeps its `sudo` settings in `/usr/etc/sudoers`, which sets `secure_path` twice. The second one leaves out `/usr/local/bin`, and the later one wins. This comes from the distribution, not from k3s or Tockmox. If you installed k3s with `INSTALL_K3S_BIN_DIR`, use that folder instead.

`/usr/sbin/iscsiadm` is spelled out for the same reason. `command -v iscsiadm` finds nothing for an ordinary user on SUSE, although the program is installed correctly.

### Why commands check for KUBE_CONTEXT

`kubectl --context=` with an empty value does not fail. It uses your current context, whatever that is. That happened: a restarted terminal lost the variable, and the next command went to a production cluster. The first line of each command now stops it instead.

A context is only a name that you choose, and a rename can leave it pointing at another server. That is why the page asks you to check the address.

### Why the API hostname is an obvious blank

Earlier versions of the page wrote `tockmox.your.domain` in the command. A reader could paste that, get a working cluster, and find out much later that its certificate names a domain they do not own.

## openSUSE MicroOS

**Tested on openSUSE MicroOS Tumbleweed with k3s v1.36.x, continuously through 2026-09-01**, as the system Tockmox is developed on: SELinux enforcing, Longhorn on iSCSI, `transactional-update`, and kured for node updates.

### Why you check for a waiting update first

MicroOS does not change the running system. `transactional-update` builds a new snapshot, and you get it at the next boot. Every new snapshot starts from the one you are **running**, not from one that is waiting. If the update timer runs between your installation and your reboot, whichever ran second wins, and the other is thrown away.

Measured on MicroOS 20260910, on 2026-09-11: the timer made snapshot 3, a package installation a minute later made snapshot 4 from the same base, and the machine started into 4 without 3's update. It does warn you:

```
WARNING: This snapshot has been created from a different base (1)
         than the previous default snapshot (3) and does not
         contain the changes from the latter.
```

Pausing the timer is not enough by itself, because it has usually run already. On two new machines, on 2026-09-12, it ran about three minutes after the first boot.

### Other things to know

- **`transactional-update` fails quietly.** One package name it cannot find cancels the whole batch, with no obvious error. If you add packages, add them one at a time.
- **`--non-interactive` is needed over SSH.** Without it the command waits for an answer you cannot see.
- **`rebootmgr.service` can reboot the machine** in its maintenance window. That is right for a running cluster, and wrong in the middle of an installation. After the installation, kured coordinates reboots.

### Why the installer ends in an error

The MicroOS commands set two extra variables. `INSTALL_K3S_SKIP_SELINUX_RPM` stops the installer from adding the `k3s-selinux` package, so it starts k3s before its files have the right security label. k3s fails with `203/EXEC`, which looks like a permissions problem. `restorecon` sets the label. The installer's exit code is 1, measured on 2026-09-23 with the one-node command.

Do not use these variables on RHEL or Rocky, where you do want the `k3s-selinux` package.

If you join a MicroOS machine without them, the installer stages the package for the next reboot, enables k3s and does not start it. `kubectl` then says `The connection to the server localhost:8080 was refused`.

`restorecon` can print `open(/var/lib/rancher) failed: No such file or directory`. The installer stopped before it made that folder, and the message is harmless.

## Storage packages

Longhorn needs an iSCSI initiator and an NFS client before it starts. Without `iscsiadm`, `longhorn-manager` crashes, and volumes stay in `attaching` with an error that names the volume and not the missing program.

`cryptsetup` is only for encrypted Longhorn volumes. It is installed now because adding it later means changing every machine again.

## The number of machines

etcd, the cluster's database, needs a majority of its members.

| Servers | Majority | Can lose |
|---|---|---|
| 1 | 1 | 0 |
| 2 | 2 | 0 |
| 3 | 2 | 1 |
| 4 | 3 | 1 |

Two servers are worse than one: twice the hardware that can stop the cluster. Four are no safer than three, and every write is slower. So keep three servers, and add the rest as workers.

**Starting with one and growing later** works, at a cost. `--cluster-init` starts etcd, and it cannot be added afterwards: a server that began without it has to be rebuilt. Longhorn's copy count and [the API endpoint](../administration/api-endpoint.md) also change, and those are restarts. One machine first is still useful when three is the goal, because it is easier to tell a real defect from a joining problem once you have seen Tockmox work.

## The k3s options

| Option | Why |
|---|---|
| `--disable traefik` | Tockmox installs its own ingress, and both want the same ports |
| `--disable servicelb` | k3s's ServiceLB and Tockmox's MetalLB both answer `type: LoadBalancer` Services. With two, one loses silently, and the failure appears in an unrelated part. See [load balancing](../administration/load-balancing.md) |
| `--secrets-encryption` | Without it, Kubernetes Secrets are plain text in the cluster's database and in every [backup of it](../operations/backup-restore.md). sealed-secrets protects credentials in Git; this protects them on disk. Adding it to a running cluster takes several restarts |
| `--secrets-encryption-provider secretbox` | XSalsa20-Poly1305, chosen over k3s's default, `aescbc` |
| `--tls-san` | Puts your API host name in the server's certificate |
| `INSTALL_K3S_VERSION` | Without it you get whatever was released this morning. `v1.36.4+k3s1` is the version the tests above used. A newer one is fine: write down which, and use it on every machine |

To confirm the encryption, run `sudo /usr/local/bin/k3s secrets-encrypt status` on a server. It says `Encryption Status: Enabled`. The key is shared between servers, but the option is not, so the join command has it too.

**You can add names to the certificate later.** k3s makes the certificate again when it starts, so adding a name to `config.yaml` is a restart of each server, not a rebuild. Unused names cost nothing.

**Workers do not need the `--disable` options,** because workers run neither part. `K3S_URL` is what makes the installer create a worker. With `--server` you get another etcd member instead.

## Mount propagation

The kubelet has to share the mounts it makes with Longhorn's storage driver. Kubernetes calls this mount propagation. If `/` is not shared, the node still says `Ready`, and Longhorn fails much later with an error about storage.

systemd shares `/` by default on openSUSE, and the reference lab runs there without the `MountFlags=shared` setting. Where `/` is already shared, the setting is redundant and harmless. `systemctl show k3s -p MountFlags` tells you that the setting was read. Only `findmnt` tells you that it worked.

## The node-loss test

The delay of about 40 seconds before a node shows `NotReady` is Kubernetes' grace period, not a slow command.

If the commands stop answering, the usual cause is that the kubeconfig names the machine you turned off. The cluster is fine, and only your way in is gone. [The API endpoint](../administration/api-endpoint.md) has three ways to avoid that.

## The storage class file

k3s applies its own add-ons again at every start, and that would undo a change to its `local-path` storage class. The `.skip` file stops that for this one add-on. The class itself stays, which Tockmox needs.

Tockmox does not take over your cluster's default storage class, so on a standard installation nothing changes. The file matters only if you later make Longhorn the default with `longhorn.persistence.defaultClass: true`. [Storage](../administration/storage.md#making-it-durable-skip-the-addon-then-patch) has the measurements and the alternatives.

**With three or more machines,** Longhorn's own defaults are wrong for you. One copy protects nothing. Its soft anti-affinity setting also lets three copies land on one machine. Raise the count to 3 **and** turn `replicaSoftAntiAffinity` off, in the same change: see [Longhorn replica count](../administration/storage.md#longhorn-replica-count).

## ArgoCD

**Why 2.6 or newer.** Tockmox's applications each read two sources, and older versions cannot. 2.6 is the lowest that can. It is not a version this release was tested with.

**Which ArgoCD version, and why the newest.** The page installs the newest chart on the day you run it, because security fixes arrive in new versions. What was tested, as of 2026-12-23:

| What | Version | Where it comes from |
|---|---|---|
| A 0.9.0 release candidate, installed from this page twice | ArgoCD 3.6.7 (chart 10.20.13) | Two test walks |
| The project's list of images for an installation without internet access | The same chart | `tests/executed-docs/lib/closed-set.sh` |
| Upgrading ArgoCD under a running Tockmox | Within the 3.5 line | [Upgrade the foundations](upgrade-foundations.md#the-version-range-this-repository-records) |

**Why the page checks the image.** The chart and ArgoCD have different version numbers. Only the image tag proves which ArgoCD is running.

**Why the metrics options.** The chart turns ArgoCD's metrics off, and ArgoCD is what applies every layer of Tockmox. The page turns them on at installation. `serviceMonitor.enabled=false` is deliberate: Tockmox adds its own monitors, through `apps.argocdMonitoring`, which is on by default with the observability capability. You need both halves. With only one, the ArgoCD dashboard says *No data*. The same settings as a values file are in [ArgoCD's metrics](../administration/argocd.md#its-metrics-are-off-until-you-turn-them-on).

## sealed-secrets

**Why the `oci://` address.** Measured on 2026-08-15, one of the other two published sources was missing (404), and the other was several releases old: 0.31.0 against 0.38.4. See [where the controller chart comes from](../administration/secrets.md#where-the-controller-chart-comes-from-and-why-it-matters).

<a id="no-route-to-host-on-macos"></a>

## `no route to host` on macOS

macOS asks before it lets an application reach your local network. Without that permission, `kubectl` and `helm` say `no route to host`, although the network is fine. To tell it apart from a real fault, compare these:

| Command | From | To | When macOS blocks it |
|---|---|---|---|
| `helm show chart oci://registry-1.docker.io/...` | Homebrew | The internet | Works |
| `kubectl get nodes` | Homebrew | Your network | `no route to host` |
| `curl -k https://<api>:6443/version` | Apple | Your network | Answers, with `401` |
| `nc -vz <api> 6443` | Apple | Your network | Open |

If Apple's tools get through and `kubectl` does not, it is the permission.

1. Turn on the switch for your terminal in **System Settings > Privacy & Security > Local Network**. The permission belongs to the terminal application, not to `kubectl`. If you use an editor's built-in terminal, it belongs to the editor.
2. Quit the terminal with Cmd-Q, and open it again. Closing the window is not enough.
3. Try twice. The first command afterwards can still fail.
4. If it still fails, turn the switch off and on, and quit fully again.

**If the permission does not take effect,** go through SSH, which is Apple's own tool and is not blocked:

1. Run `ssh -N -L 6443:127.0.0.1:6443 USER@NODE_ADDRESS`, with a login on a machine that can reach the API server. Leave it running.
2. In a second terminal, change the cluster's `server:` in your kubeconfig to `https://127.0.0.1:6443`.
3. If `kubectl` reports a certificate name mismatch, add `--tls-server-name` with a name the certificate has. Do not turn the check off. This last point was not tested.

Use this only until the permission works. These notes come from measurements on 2026-09-15, and were not repeated for this release.

## History

- **The site repository step.** Until 2026-09-12 the page asked for a token to a repository that no page had told you to create.
- **Naming the cluster.** This step once came after two commands that already needed it.
- **ArgoCD's metrics.** Until 2026-09-13 the step was marked optional and connected to nothing, so readers met an empty dashboard hours later. Until 0.6.1 the page also asked for the options after the installation they belong to, which needed a `helm upgrade` the page did not mention.
- **ArgoCD's version.** Until 2026-12-23 the page said that the release was tested with ArgoCD 3.5, beside a command that installs the newest. See [ArgoCD](#argocd).
- **The page was shortened on 2026-12-23.** The reasons and measurements moved here, and the MicroOS steps were put in the order you need them.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
