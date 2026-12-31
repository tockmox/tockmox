---
okf_version: "0.2"
type: Reference
title: "Deployment shapes"
description: "Which ways of deploying Tockmox a release gate runs, which are documented but never run by one, and which are neither, in one table."
tags: [deployment, shapes, gated, support, prerequisites]
status: stable
generated:
  by: hand
  at: 2026-10-27
tockmox:
  classification: public
  audience: [operator, machine]
---

# Deployment shapes

A deployment shape is the kind of machine and cluster you install Tockmox on. This page tells you how well tested yours is.

**One shape is gated: a single node running openSUSE MicroOS with k3s, as a
virtual machine on SUSE Harvester, on x86_64.** "Gated" means that a release gate, a set of tests, runs on that shape before every release, and a failure stops the release. Every release gate to date has run there and nowhere else.

**Four other systems have passed a full installation once or twice,** by a script, on 2026-12-27: [Debian 13, Ubuntu 24.04, Rocky Linux 9 and openSUSE Leap](#systems-that-passed-once). That is a result with a date, and not a promise for the next release.

## Find your plan

| If your plan is | Your row | What to do |
|---|---|---|
| One MicroOS node as a Harvester VM | Gated | Follow the pages as written |
| Three nodes, or any number above one | Documented, not gated | Follow [prepare a fresh cluster](fresh-install.md). Run its node-loss test on your cluster before you trust it. Plan [the API endpoint](../administration/api-endpoint.md) |
| One machine with Debian 13 or Ubuntu 24.04 | Documented, not gated, and [passed once](#systems-that-passed-once) | Follow [the short page](one-machine.md). Report any step that does not work |
| Another node OS, bare metal, another hypervisor, or a cluster you already run | Documented, not gated | Follow the page. Report any step that does not work, because no release test would have found it |
| Proxmox, a cloud, arm64, or OpenShift itself | Neither | Treat it as an experiment. [CONTRIBUTING](../../CONTRIBUTING.md) welcomes the defect list |

## What the three rows mean

| Row | What it means | What you can rely on |
|---|---|---|
| **Gated** | A release gate runs on this shape before every release. The gate report names it | A defect on this shape is one the release process is built to catch |
| **Documented, not gated** | Pages describe how to deploy it, written from failures the project has met. No release gate runs it | The instructions are expected to work. Nothing proves them again at each release, so you may be the one to find an outdated step |
| **Neither** | No page gives instructions, or a page says it is untested or unsupported. No gate runs it | Nothing. It may work, but this project has not shown that it does |

"Gated" does not mean "certified for production" or "load tested". [RELEASING](../../RELEASING.md) and [operator gates](../development/releasing-operator-gates.md) describe the gate and its evidence.

## Every shape

| Row | Shape | What backs it | Read |
|---|---|---|---|
| **Gated** | **Single node, openSUSE MicroOS, k3s, a KubeVirt virtual machine on SUSE Harvester, x86_64**, sized as the [reference tier](sizing.md#reference) (8 cores, 24 GB) | The release procedure asks for a new install and an upgrade from the previous release, on one lab, before a final tag. A small patch may need only the upgrade. The gate report attached to each release says which ran | [Prepare a fresh cluster](fresh-install.md) with the one-node and MicroOS commands, and [the Harvester section](virtual-machines.md#suse-harvester) |
| **Documented, not gated** | **Three-node k3s with embedded etcd, the [HA tier](sizing.md#ha)**, with or without added workers | A written procedure and node-loss test. The maintainer's production cluster runs the charts on three control-plane nodes among six, which is use and not a gate | [Prepare a fresh cluster](fresh-install.md#3-choose-your-cluster-shape), then [the API endpoint](../administration/api-endpoint.md) |
| **Documented, not gated** | **Single node on a conventional Linux** (Debian, Ubuntu, RHEL or Rocky, SLES or Leap), or on bare metal such as a mini PC | Package steps for each OS. Four of these systems [passed a full installation](#systems-that-passed-once) on 2026-12-27. The [executed-docs harness](../testing-standard.md) runs preparation paths on an Ubuntu guest, which tests a page and is not a release gate. Tockmox is developed only on MicroOS | [Prepare one machine](one-machine.md) for Debian and Ubuntu, [prepare a fresh cluster](fresh-install.md#2-install-the-storage-packages-on-every-node), [hardware platforms](hardware-platforms.md) |
| **Documented, not gated** | **A Kubernetes cluster you already run**, 1.30 or newer | Six checks. They have not been run against a cluster the project does not control | [Prepare a cluster you already have](existing-cluster.md) |
| **Documented, not gated** | **Other hypervisors under the nodes:** OpenShift Virtualization, VMware vSphere and ESXi, Synology VMM, and QNAP and Asustor by the same pattern | Settings for each platform, written from vendor documentation and from four causes met elsewhere. No install on any of them is recorded | [Virtual machines](virtual-machines.md) |
| **Documented, not gated** | **A substituted component:** RKE2, Flatcar, Leap Micro, Calico and the other entries the register marks **documented** | The [alternatives register](../alternatives.md) has its own tiers: *tested*, *documented* and *unsupported*. Its *documented* is this row, and its *unsupported* is the row below | [Alternatives register](../alternatives.md) |
| **Neither** | **Proxmox and other KVM-based hypervisors** | No page of their own. The [four hypervisor settings](virtual-machines.md#the-four-settings-that-actually-bite) are expected to decide the outcome, and no install is recorded | [Hardware platforms](hardware-platforms.md#enterprise-hypervisors) |
| **Neither** | **Tockmox installed onto an OpenShift cluster itself**, as opposed to VMs that OpenShift Virtualization runs | No security-context-constraints profile ships, and no install is documented | [Virtual machines](virtual-machines.md#red-hat-openshift-virtualization) |
| **Neither** | **Managed cloud Kubernetes, and cloud virtual machines** | Nothing checks where a machine is, so one that is large enough may work. The installations of 2026-12-27 ran on cloud virtual machines, and were opened only from the machine itself. MetalLB's layer 2 mode does not work on most clouds | [Hardware platforms](hardware-platforms.md#what-this-page-leaves-out-on-purpose) |
| **Neither** | **arm64**, a Mac running the platform in a Linux VM, and appliance ecosystems | Untested and unclaimed | [Hardware platforms](hardware-platforms.md#cpu-architecture) |
| **Neither** | **Other node operating systems and distributions the register marks unsupported:** Talos Linux, Fedora CoreOS, Ubuntu Core, kubeadm and upstream Kubernetes assembled by hand | No instructions and no gate. The Talos and Flatcar iSCSI notes in [existing cluster](existing-cluster.md#check-4-storage-packages-on-every-node) are not yet exercised | [Alternatives register](../alternatives.md) |

## Systems that passed once

On 2026-12-27 a script followed the published pages, from a new machine to a chat answer, on one cloud virtual machine for each system (8 cores, 32 GB of memory, 250 GB). Each ended with every part healthy, a database backup, and that backup restored.

| System | What passed | What had to change on the pages |
|---|---|---|
| **Debian 13** | Tockmox 0.9.0, and then 0.9.1-rc1 on a new machine | Nothing |
| **Ubuntu 24.04** | Tockmox 0.9.0, on the third try | A check for a host name that is too long, and refreshing the package list first. Both are in the pages now |
| **openSUSE Leap** | Tockmox 0.9.0, on the third try. The first stopped in the test itself, before any step | The commands that install the tools, and a clearer failure in the script that makes the passwords. Both are in 0.9.1 |
| **Rocky Linux 9** | Tockmox 0.9.0 | The commands that install the tools. They are in the pages now |

**What these runs did not cover:** a real machine, a model that is more than a stand-in, a person creating the administrator, a DNS record of your own, an upgrade that finished, and a second computer on the network. The one machine was both the cluster and the workstation.

## Choices on top of a shape

These take the row of the shape underneath.

| Choice | Where it sits |
|---|---|
| **Air-gapped install** | Each release repeats the [disconnected install](airgap.md) on the gated shape, or says in the release notes that it was skipped. On any other shape it takes that shape's row |
| **Profiles** (minimal, reference, household-sso, observability-off) | A [profile](profiles.md) changes what is deployed, not where. The gate installs the shipped defaults. Another profile on the gated shape is documented, not gated |
| **The model server** | Not part of any shape. Models run on hardware you point Tockmox at, sized separately in [the AI plane](../usage/ai-plane.md) |

## How a shape changes rows

A shape becomes gated when a release gate installs it and the gate report names it. One successful install does not move it. The three-node shape is the next candidate.

A shape leaves the gated row when its gate stops running. If this page is older than the last gate report, check the report.

## What is not certified here

**This table describes what the project tests.** It is not a compatibility list, and [there is no certification program](hardware-platforms.md).

- **The gated row is one lab:** one node, one hypervisor, one site. It shows that this shape installs and upgrades there. It says nothing about several nodes, failover or other storage.
- **"Documented, not gated" is a judgment** from reading and from failures in the field. Nobody has measured how often those instructions work.
- **The maintainer's production cluster shows use, not a gate.** It is listed because people deciding on three nodes ask.
- **Links are checked, not every sentence.** Every install page that names a shape has to link here, or the docs check fails. Whether a sentence names the right row is a reviewer's decision.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
