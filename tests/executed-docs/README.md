# The executed-documentation harness

`ci.yaml` runs 40 gates. All but one are static analysis of this repository
(the exception is [`tests/installer`](../installer/README.md), which runs the
installer and no cluster). This directory is the other question: **do the
instructions work?**

[`docs/testing-standard.md`](../../docs/testing-standard.md) is the standard
this implements. [`INVENTORY.md`](INVENTORY.md) is the coverage statement, and
it is the file to read if you want an honest answer rather than a build badge.

## Running it

```bash
# hermetic, no cluster, about a second
bash tests/executed-docs/selftest.sh

# the six pages whose procedures need no cluster, every bash block run and its
# output asserted (needs helm, jq, git, ssh-keygen, sha256sum, PyYAML, and
# `bash tools/helm-deps.sh` once); about twenty seconds. `--selftest` proves it
# goes red: five planted mutations, each of which must fail it.
bash tests/executed-docs/pages-no-cluster.sh
bash tests/executed-docs/pages-no-cluster.sh --selftest

# the real thing: needs a KUBECONFIG scoped to tockmox-test on the Harvester rig,
# and the NAME of that rig's context (see "Every call names its cluster" below)
TOCKMOX_SUBSTRATE_CONTEXT=harvester-rig \
  TOCKMOX_DOCS_REF=v0.6.0-rc1 bash tests/executed-docs/run.sh

# one path, cluster left standing to poke at
TOCKMOX_SUBSTRATE_CONTEXT=harvester-rig \
  TOCKMOX_DOCS_REF=main TOCKMOX_KEEP_CLUSTER=1 bash tests/executed-docs/run.sh P03

# from a seat with a per-command time cap: one logical run over many calls.
# Exit 75 means "call again"; the state dir remembers groups, paths, counters.
TOCKMOX_SUBSTRATE_CONTEXT=harvester-rig \
  TOCKMOX_DOCS_REF=main TOCKMOX_RUN_RESUME=/tmp/rs TOCKMOX_RUN_BUDGET=40 \
  TOCKMOX_RUN_REBUILD_BUDGET=15 bash tests/executed-docs/run.sh
```

## Every call names its cluster

Every `kubectl` and `helm` call in this directory (and in
`.github/workflows/executed-docs.yaml`, which drives it) carries an explicit
`--context` or `--kube-context`, taken from a variable that is refused when
empty. A bare call would target whichever context the caller's shell happens to
have current, and this harness creates and deletes VMs, Secrets and namespaces
(the standing rule after INC-2026-09-29-01).

| Variable | Names | Who supplies it |
|---|---|---|
| `TOCKMOX_SUBSTRATE_CONTEXT` | the hypervisor cluster that hosts the throwaway VM | you, always. `run.sh` refuses without it. Not needed with `TOCKMOX_EXISTING_KUBECONFIG` (no VM is made or destroyed) |
| `KUBE_CONTEXT` | the cluster under test | `run.sh` reads it from the kubeconfig it just had the provisioner write (one cluster in it). With `TOCKMOX_EXISTING_KUBECONFIG` you supply it, because a file the run did not write proves nothing about which of its contexts you mean |

`--context=` with an empty value does not error: kubectl falls back to the
current context. So the guard is a refusal (`${VAR:?...}`), not a default, and
`tools/check-harness-context.sh` fails the build on a bare call, a literal
context, or a context variable with no refusal. It reads text: it cannot tell
that the context you named is the right cluster, only that one is named. The
`kubectl config` calls that edit or read a kubeconfig FILE and reach no cluster
are marked `ctx-exempt` with the reason on the line.

The workflow reads `TOCKMOX_SUBSTRATE_CONTEXT` from the repository variable of
the same name. Until that variable is set the `paths` job refuses in its
preflight, by design, and the `freshness` job goes red after its stale window.

**WORKSTATION blocks run in zsh, pasted.** `lib/zsh-paste.py` feeds a block
to an interactive zsh on a pseudo-terminal as a bracketed paste followed by
Enter, answers `read -rs` prompts through the pty, and carries the block's
exports back out. That is the only faithful way to run a block through the
shell the docs name as supported: `zsh -c` keeps comments and skips history
expansion, and `zsh < file` lets `read` swallow the next block line. Three
install-page defects found on 2026-09-14 (`git init` defaulting to `master`,
an unquoted multi-word `$VAR`, and the `read -p` class before it) were
invisible from bash. `P09` uses it for every block; `TOCKMOX_WS_SHELL=bash`
falls back, and the log says so.

## The four ideas it is built on

**1. The command is read out of the page, never retyped.** `lib/extract-block.sh`
pulls the bytes of a fenced block out of a documentation page at a git ref, and
the path script runs those bytes. There is no copy of any documented command in
this directory. That is the mechanical form of standard rule 8: a harness that
quietly fixes the command is testing the harness. It also means a run names the
ref and the SHA256 of each block it executed, so a page edit shows up as a
changed fingerprint rather than as silent divergence between the docs and the
test.

**2. Assertions name an artefact and an expected value.** `lib/assert.sh` has no
`assert_succeeds` and no exit-code assertion, on purpose. Every assertion prints
ARTEFACT, READ, EXPECTED, ACTUAL, RESULT. `assert_summary` refuses a path that
made zero assertions, because a step that exits zero having examined nothing is
worse than a failing one: it converts an absence of testing into a claim of
coverage.

**3. Claims are tested, not only commands.** `P03` patches a StorageClass,
**reboots the node**, and reads the annotation again. That single re-read is what
was needed and was missing. Every command on that page exited zero and the
page was still wrong.

**4. Each gate states what it does not prove.** `does_not_prove` and
`parity_caveat` are functions rather than comments, so the caveats land in the
run log where somebody reading a green result actually sees them. A pass on
Ubuntu/arm64-driven tooling is not a pass on x86 MicroOS, and the run says so
every time.

## What an outcome means

Every path ends by declaring exactly one of six outcomes. The model is defined
in `lib/assert.sh` (the "outcome model" block, `OUTCOME_VALID` and
`path_outcome`); this table restates it and does not extend it.

| Outcome | Meaning |
|---|---|
| `PASS` | The target ran and its acceptance criteria were satisfied |
| `PRODUCT_FAIL` | The target ran and the documented claim was falsified. Blocks a release |
| `BLOCKED` | A declared environmental constraint prevented execution |
| `INFRA_ERROR` | The runner, a dependency, a registry, an API or the harness failed |
| `SKIPPED` | The profile excludes this claim, by reviewed rule |
| `ABORTED` | The path started and never reached a trustworthy terminal state |

**The documented command's exit code is data, not the outcome.** A path calls
`execute_begin` before the command and `execute_end` with its raw exit status
after. The status is written to the log as evidence. It does not choose the
outcome. A documented `${VAR:?...}` guard that fires correctly exits 127 under
`bash -c`, the same code as command-not-found, so reading the code alone gets
that case wrong.

**`PASS` requires a completed execute phase.** `path_outcome PASS` is refused
unless `execute_begin` and `execute_end` both ran, and it is also refused when
the command exited nonzero, unless the path declared beforehand, with
`execute_expect_nonzero`, that a nonzero exit is the correct behaviour. A
refused `PASS` is logged as `ABORTED`, writes no receipt, and returns nonzero.
The reason: assertions can pass on state an earlier path left on the cluster,
so all-green assertions do not show that this run produced what they read.

`path_finish` maps the assertion summary onto the model: no assertions made is
`ABORTED`, a failed assertion is `PRODUCT_FAIL`, and all passing is `PASS`
subject to the rule above. A path with an environmental constraint declares
`BLOCKED` or `INFRA_ERROR` itself. Each declared outcome also writes a receipt
file. `run.sh` reports any path that exits without one, other than a declared
absence (exit 3), as `UNCONVERTED` and refuses success for the run, so a path
that never adopted the model cannot count as green.

`run.sh` also reads what each receipt says, never only that one exists, and never
the path's exit status. A run is green only if every path that ran left a `PASS`
receipt. A `BLOCKED` or `SKIPPED` one that `expected-outcomes.txt` allows for that
path under a stated condition, with a reason, is listed in the summary as
"blocked, as declared": it proved nothing and is not coverage, so the run still
exits 4 (BLOCKED), the worst outcome of its parts, never 0. A declared reason
explains a block; it does not turn it into a pass. Any other non-`PASS` fails the
run too: `BLOCKED` not allowed exits 4, `INFRA_ERROR` (which can never be
allowed) exits 5, `PRODUCT_FAIL` and `ABORTED` exit 1, and the lowest-numbered of
those wins over a declared block. The
list is read only by a run with no path selectors; a run that names its paths, as
the p09 lane does, decided to run them, so anything but `PASS` fails it. A row
that no path used in a full run is reported as stale.

The nightly is the one exception to the exit-4 rule. A scheduled run
(`GITHUB_EVENT_NAME=schedule`) lists a declared block whose row's condition holds
on that run (`always`, or an `unset:` or `nofile:` condition that is true there)
as a "known gap", with its reason, under its own heading, and leaves it out of
the exit status. A row whose condition does not hold is not declared at all, and
counts as NOT declared (exit 4). A manual run (`workflow_dispatch`), a push to any
branch other than main or `release-X.Y`, a release gate, and a run that names its paths keep every
block as exit 4. A known gap is not coverage; `INVENTORY.md` is still the list of
what is covered.

A push to main or to a release branch (`GITHUB_EVENT_NAME=push`, `GITHUB_REF` is
`refs/heads/main` or `refs/heads/release-X.Y`, a full run) is neutral when its only
non-pass results are declared blocks: it exits 0, and the summary ends with a
`NEUTRAL: push to` line naming the branch, how many paths were not covered and
which. Before a tag, read that line and not the colour alone. A `PRODUCT_FAIL`, `INFRA_ERROR`, UNCONVERTED path or undeclared
block still fails it. `EXECUTED_DOCS_STRICT=1` forces the strict rule (exit 4) on a
push. `expected-outcomes-test.sh` proves both modes.

## Layout

```
lib/extract-block.sh   verbatim block extraction from a page at a ref
lib/assert.sh          artefact assertions, xfail, does_not_prove, parity_caveat
lib/zsh-paste.py       paste a block into an interactive zsh on a pty (the workstation shell)
provision/             create / exec / reboot / destroy a throwaway k3s VM
paths/P*.sh            one documented path each, in dependency order
run.sh                 provision, run selected paths, report, tear down
provision/profiles/registry-mirror.sh  the mirror files both provisioner lanes write, and the guest's mirror-proof
mirror-mode-test.sh    hermetic proof of the two mirror modes (also run by selftest.sh)
lib/edge-deny-count.sh the air-gap lane's counter: the edge's deny lines for one guest over a window, from Loki
edge-deny-count-test.sh hermetic proof of that counter (also run by selftest.sh)
lib/closed-set.sh      the air-gap lane's image list: images.txt plus what the guest pulls before the product
closed-set-test.sh     hermetic proof of that list (also run by selftest.sh)
p09-lane.sh            install.md end to end on one throwaway: create, P04 and P05, this tree served
                       from inside, P09, and on a kept run the recovery kit kept beside the VM
kit-keep-test.sh       hermetic proof of that kit's Secret and the lane step that writes it (also run by selftest.sh)
lib/p09-offsite.sh     what P09 needs for the lane's off-site copy: the edit of install.md's bootstrap-forge
                       block, and the scrub that keeps the off-site forge's name out of the report
offsite-copy-test.sh   hermetic proof of the off-site copy: settings, repository, teardown, P09's edit, the lane (also run by selftest.sh)
expected-outcomes.txt  the reviewed list of BLOCKED or SKIPPED outcomes a full run may end in, each with a condition and a reason
expected-outcomes-test.sh hermetic proof of how run.sh judges receipts and reads that list (also run by selftest.sh)
lib/p14-open-applications.py  P14's verdicts: what the open-applications list says about one application, and the one edit
                       P14 makes to a page's blueprint (its bindings taken out)
open-applications-rows-test.sh hermetic proof of P14's rows: the verdicts, the page blocks it extracts, the path against a stub
                       product that breaks one row at a time, and its gate (also run by selftest.sh)
lib/p15-approver-revocation.py  P15's verdicts: the approvers watcher's own check, the two approver alerts in Prometheus, the
                       forge's team and reviews, and the pacing of the page's block
approver-revocation-rows-test.sh hermetic proof of P15's rows: the verdicts, the page block and the chart and installer names it
                       relies on, the path against a stub product that breaks one row at a time, and its gate (also run by selftest.sh)
lib/p16-move-in-forge.py  P16's verdicts: where the root reads, whether every Application settled, moved and kept what it
                       managed, and the GLUE that puts P09's site on an external forge (the repoURL rewrite, Argo CD's credential)
move-in-rows-test.sh   hermetic proof of P16's rows: the verdicts, the page block and the installer names it relies on, the path
                       against a stub product and real git that breaks one row at a time, and its gate (also run by selftest.sh)
tree-source-test.sh    hermetic proof that a run reading pages from the working tree names that tree: "tree: <sha>, clean"
                       only when it is the ref's commit with nothing uncommitted (lib/assert.sh tree_source; also run by selftest.sh)
lib/p09-bar-diag.py    what P09 prints, as DIAG lines, when its readiness bar records a FAIL: why each container in a
                       not-ready Application's namespace is not running, and the bounded, scrubbed framing of that dump
bar-diag-test.sh       hermetic proof of that dump: P09's S17 step against a stub kubectl, on a forced FAIL and on a PASS
                       (also run by selftest.sh)
lib/p09-stuck-apps.py  what P09 notes when the readiness bar times out: each stuck Application, with Argo CD's own
                       words for why, bounded and with the site repository scrubbed
stuck-apps-test.sh     hermetic proof of those notes, against fixtures of the Applications list, and that P09 runs it
                       in the bar's failing branch (also run by selftest.sh)
selftest.sh            hermetic proof of the machinery above
pages-no-cluster.sh    the six no-cluster pages (values-contract, customising, capabilities,
                       configuration, platform-management, verify): every bash block extracted
                       with lib/extract-block.sh and run, output asserted; a manifest that must
                       account for every fence on the page, so a new block is a red job until
                       it is run or skipped with a reason
INVENTORY.md           every documented path, mapped to evidence or an exception
```

## Cadence, stated

| Job | Cadence | Why |
|---|---|---|
| `selftest` | per-commit | hermetic, no network, no cluster, about a second |
| `docs-no-cluster` (its own workflow, `.github/workflows/docs-no-cluster.yaml`) | per-commit, every pull request and push, no path filter | no cluster; one network fetch of the charts' dependencies; about a minute. Its own file because `executed-docs.yaml` filters on `docs/**` and its `paths` job is the expensive one, while these pages render against `charts/` and `ci/` |
| `paths` | nightly 07:00 UTC, plus `workflow_dispatch`, on the `tockmox-devtest` runner | needs a real cluster and about twenty minutes |

Standard rule 6 says a check that is expensive and therefore quietly never runs
is worse than one that does not exist, because it appears in the inventory. Two
ways that happens here, both worth watching:

- **No runner carries the `tockmox-devtest` label.** The job queues forever, and
  a queued job is not a red job.
- **GitHub disables a scheduled workflow after 60 days of repository
  inactivity.** It stops running and nothing goes red.

Both are caught by the hosted **`freshness`** job, which fails when the last
successful run of this workflow is more than three days old. Nightly cadence, so
that is two consecutive misses plus slack.

**This section used to say the `paths` job's own preflight step caught the
first one. It cannot, and the correction is worth keeping visible.** That
preflight runs inside a job whose `runs-on` is `[self-hosted, tockmox-devtest]`:
with no such runner the job never starts, so the preflight never executes. The
mitigation was inside the thing whose absence it was supposed to detect. An
outside reviewer found it in 2026-09-03 while the live run sat queued, doing
exactly what the paragraph said could not happen silently. The preflight is
still there and still worth having ... it catches a runner that exists but is
missing `kubectl`, or pointed at the wrong cluster. It just cannot catch a
runner that is not there.

## Registry mirror

A by-the-book install pulls its images anonymously from six public registries,
and an upstream rate limit then looks like a component that never became ready.
`TOCKMOX_REGISTRY_MIRROR` points the node at a mirror you run. What that proves
depends on the mode.

**`cache` (the default) supports "pulls are cached" and nothing more.** The
upstream stays the mirror's fallback, so an image missing from the mirror is
repaired from upstream and the run ends the same way a closed image set does. A
green run in this mode is not evidence for an air gap.

**`nofallback` makes a miss fail instead of being repaired.** Three things
change on the node: `registries.yaml` names the mirror and no upstream, a k3s
drop-in sets `disable-default-registry-endpoint: true` (k3s otherwise appends
each registry's own endpoint as a last resort), and a per-boot script points the
registries' names at an unroutable address (192.0.2.1) while one firewall rule
counts every attempt to reach it. Run it as:

```bash
export TOCKMOX_REGISTRY_MIRROR=harbor.example.com
export TOCKMOX_REGISTRY_MODE=nofallback
./provision/throwaway-cluster.sh create
./provision/throwaway-cluster.sh mirror-proof
```

**A mirror under a path** (a Harbor project, which is what
`tools/mirror-images.sh --registry HOST/PROJECT` fills) is written
`TOCKMOX_REGISTRY_MIRROR=HOST/PROJECT`. The node's `registries.yaml` then names
`https://HOST` as the endpoint and carries a `rewrite` onto `PROJECT/` for every
registry, the block [air-gapped](../../docs/deployment/airgap.md) tells a site to
write; without it every pull reaches the registry and asks for a repository that
is not there. `mirror-proof` checks the rewrites too.

**A mirror behind a private CA** needs `TOCKMOX_REGISTRY_CA`, the CA certificate
that signed the mirror's certificate. The node gets that file and a `configs`
entry naming it as the mirror host's `tls.ca_file`, the block
[air-gapped](../../docs/deployment/airgap.md) tells a site to write. Without it a
nofallback run fails every pull at TLS and waits on pods in `ContainerCreating`;
a cache run hides the same fault by pulling from upstream. Before `create` hands
the kubeconfig back it asks the node for one TLS round trip to `https://HOST/v2/`,
verified against that file (against the node's own trust store on a nofallback run
with no CA), and stops with curl's error unless the registry answers 200 or 401.
`./provision/throwaway-cluster.sh mirror-tls` runs the same check on its own.

`mirror-proof` runs on the node and prints `mirror-proof: PASS` only when the
configuration is the nofallback one and the counter reads zero. Read its limits
before quoting it: it sees attempts to the registries' front-door and CDN names,
not a redirect to a name nobody listed; it does not see what the mirror itself
fetches from upstream; it covers the node's pulls and not a pod that opens its
own connection; and the counter restarts at zero if the node reboots. Whether a
real node honours the drop-in, and whether a provision completes with the counter
at zero, are only established by running it on the lab substrate.

Two more limits belong beside a zero. The provisioner still downloads k3s itself
(`get.k3s.io` and the k3s binary are not denied), so a zero shows that the node's
image pulls did not reach an upstream registry, not that the provision made no
outbound connection at all. And the mirror has to be a closed set: a pull-through
cache fetches from upstream on a miss, from its own side, which the node cannot
see, so a cache in front of the registries makes a zero look better than it is.

`lib/closed-set.sh` writes that closed set, one image per line, for
`tools/mirror-images.sh --images`: `images.txt`, then what a mirror-only guest
pulls before the product (k3s's own images for the `K3S_VERSION` fresh-install.md
pins, Argo CD and sealed-secrets at the chart versions the script pins, and the
harness's git server and its probe). It stops, naming the image, when one comes
from a registry outside the six. Argo CD's redis, on `ecr-public.aws.com`, is why
there are six.

**Where the counter lives: `TOCKMOX_UPSTREAM_DENY`.** `node` (the default) is the
three-part arrangement above, and the attempt never leaves the guest. When the
network is what denies and counts (a segment whose firewall blocks and logs),
that counter would see nothing, because the guest has already refused the
request. Set `TOCKMOX_UPSTREAM_DENY=edge` there: `registries.yaml` and the k3s
drop-in are unchanged, the node adds no hosts entries and no firewall rule, and
`mirror-proof` checks the two files and says the counter is elsewhere. Pass the
same value to `mirror-proof` as to `create`.

## Blast radius

Everything happens in one disposable namespace, `tockmox-test` by default, on a
KubeVirt-capable cluster. `provision/throwaway-cluster.sh` refuses to start if
it is pointed anywhere else.

**Teardown deletes only what it created**. Everything the harness
makes on the substrate is named after the VM (`$TOCKMOX_TEST_VM`, or
`$TOCKMOX_TEST_VM-...`), and `destroy` deletes that VM and only the objects named
after it, then prints the VMs it left alone. The namespace is shared: the
nightly workflow, a person and an agent can each have a throwaway there, and
until 2026-10-06 a teardown took everyone's. The nightly names its VM
`ed-<run id>-<attempt>` and its teardown also runs `sweep ed- 120`, which
destroys, one by one, its own earlier VMs older than two hours. The
namespace-wide reset still exists for the deliberate case, and asks for it by
name: `throwaway-cluster.sh reset --every-vm-in-tockmox-test`.

**A kept p09 throwaway keeps its recovery kit beside it.** P09's built-in route
ends with a recovery kit and makes the age identity that opens it, and both
exist only on the machine that ran the lane. On a kept run
(`TOCKMOX_KEEP_CLUSTER=1`) `p09-lane.sh` stores the pair as the Secret
`$TOCKMOX_TEST_VM-kit` in the test namespace, so the rebuild, the restore and
the drill can be run against that throwaway later. Fetch them with the
environment `await` takes:

```bash
bash tests/executed-docs/provision/throwaway-cluster.sh kit "$HOME/keys/ed-kit"
```

It writes `tockmox-recovery-kit.tar.age` and `p09-age-identity.txt` into that
directory, never over a file already there, and checks that the identity opens
the kit when `age` is on PATH. `destroy` and `sweep` delete the Secret with the
VM. What it holds is that one throwaway's forge admin password and sealing-key
backup, readable by anyone who can read Secrets in the test namespace, which is
why it is a Secret there and not a workflow artifact: this repository is
public.

**A p09 throwaway can have an off-site copy** (`TOCKMOX_P09_OFFSITE=git`,
built-in route). Without one the install warns that there is no off-site copy
and the throwaway cannot be rebuilt. With it the lane creates a repository named
after the VM on a forge the site provides, P09 adds `--offsite-git`,
`--offsite-git-credentials` and `--offsite-git-ca` to install.md's
`bootstrap-forge` command the way the page says to, and `destroy` and `sweep`
delete the repository with the VM. Where the forge is and the token that creates
repositories there are the site's own, so they live beside the VMs and nowhere
else: a Secret `p09-offsite` in the test namespace with the keys `url`
(`https://HOST[:PORT]`), `org`, `token` (a user who owns that organisation) and,
for a private CA, `ca.crt`. The lane reads it before it creates anything, so a
credential that cannot `get` that Secret stops the run with the Secret and the
verb named. The forge's name and the token are never printed: the provisioner
names the Secret and its keys, and P09 replaces the host in every transcript it
writes, because this repository's job logs and reports are public.

A KubeVirt cluster usually also hosts machines that are not disposable. The
namespace rule is the boundary that keeps this harness away from them, because a
rule scoped to a class survives someone adding a new machine and a deny list of
names does not. `TOCKMOX_PROTECTED_VMS` is a space-separated second net for
naming specific machines anyway.

## Substrate and credentials

The harness needs a `KUBECONFIG` whose context can create and delete
VirtualMachines **in that one namespace and nowhere else** ... a ServiceAccount
with a namespaced Role, no ClusterRole. It holds no other credential.

The only credential it mints is a per-run SSH key, used for the procedures the
documentation itself locates on the node (`sudo touch ...` on a k3s server).
Public half injected by cloud-init, private half deleted with the cluster, never
a stored secret. Without it, node-local procedures could only be approximated
from the cluster side, and approximating is the thing this harness exists not to
do. A path that needs the node and cannot reach it records an **exception**, not
a failure ... a topology that blocks inbound SSH says nothing about whether the
documented procedure works, and reporting it as red would be a false accusation
against the page.

**Direction matters more than it looks.** On a segmented lab network, the
harness reaching *into* the guest is the fragile direction and the guest
reaching *out* to the API that created it is the sturdy one. That is why
`TOCKMOX_HANDOFF` defaults to `secret`: provisioning is not the thing under
test, and a run that cannot retrieve a kubeconfig produces no evidence at all.

| Variable | Default | What it is |
|---|---|---|
| `TOCKMOX_DOCS_REF` | *(required)* | git ref whose documentation is under test |
| `TOCKMOX_TEST_NAMESPACE` | `tockmox-test` | where the throwaway VM lives |
| `TOCKMOX_DISPOSABLE_NAMESPACE` | `tockmox-test` | the namespace the provisioner will consent to operate in |
| `TOCKMOX_PROTECTED_VMS` | *(empty)* | space-separated machine names to refuse outright |
| `TOCKMOX_VM_IMAGE_ID` | `tockmox-test/ubuntu-2204-cloud` | boot image in the substrate's image store |
| `TOCKMOX_VM_NETWORK` | `pod` | network attachment for the VM. `pod` is KubeVirt's masquerade binding: the guest NATs out to the substrate API (so the `secret` handoff works from any harness host) and is reached only through the NodePort `create` publishes. A host that can route to the lab segment may override with a Multus NAD, e.g. `export TOCKMOX_VM_NETWORK=NAMESPACE/SEGMENT` ... measured 2026-09-04, a guest there has WAN but no route back to the management network, so the handoff never lands |
| `TOCKMOX_K3S_ARTIFACTS_URL` | *(empty)* | Ubuntu lane. Empty: the guest installs k3s from `get.k3s.io`, as fresh-install.md does. Set: the base URL of a server the guest can reach holding `VERSION/install.sh` and `VERSION/k3s`; the guest installs from there with `INSTALL_K3S_SKIP_DOWNLOAD=true`, refuses a binary of another version, and the beacon probes this URL instead of the internet. With it set, the k3s install reaches nothing outside, so the "still downloads k3s itself" limit under Registry mirror no longer applies; the OS's own timers and the `http` handoff's apt install are not this variable's business. Exercised by `k3s-artifacts-test.sh` (also run by selftest.sh) |
| `TOCKMOX_VM_STORAGECLASS` | `harvester-longhorn-r1` | class for the VM's boot disk |
| `TOCKMOX_HANDOFF` | `secret` | how the guest's kubeconfig comes back: `secret` (guest writes it outbound, no inbound path needed) or `http` (guest serves it once, no credential in the guest) |
| `TOCKMOX_REGISTRY_MIRROR` | *(empty)* | `host[:port]`, optionally `/PROJECT`, of a registry that mirrors docker.io, quay.io, ghcr.io, registry.k8s.io, code.forgejo.org and ecr-public.aws.com. Empty means every image pulls anonymously from upstream |
| `TOCKMOX_REGISTRY_MODE` | `cache` | `cache`: the mirror is tried first and the upstream is the fallback. `nofallback`: the mirror is the only registry and upstream traffic is denied and counted (see "Registry mirror" below) |
| `TOCKMOX_REGISTRY_CA` | *(empty)* | A PEM file: the CA certificate that signed the mirror's certificate. Written to the node as `/etc/rancher/k3s/registry-ca.crt` and named in `registries.yaml` as the mirror's `tls.ca_file`; `create` then stops unless the node completes a TLS round trip to the mirror (see "Registry mirror" below). Empty changes nothing |
| `TOCKMOX_UPSTREAM_DENY` | `node` | nofallback only. `node`: the guest rejects and counts attempts to the upstream registries. `edge`: it does not, because the network does (a firewall that blocks and logs), so that firewall sees the attempt. Pass the same value to `mirror-proof` |
| `TOCKMOX_CAPACITY_CHECK` | `enforce` | `enforce`: `create` refuses a run that does not fit (see "Capacity preflight"). `skip`: run unchecked, with a warning on every run |
| `TOCKMOX_CAPACITY_STOP_PERCENT` | `85` | the per-disk stop line, as a percentage of a Longhorn disk's `storageMaximum`, 1 to 100 |
| `TOCKMOX_CAPACITY_REPLICAS` | `1` | replicas the VM's storage class keeps; that many distinct disks must each fit the VM disk. Set it to match `TOCKMOX_VM_STORAGECLASS` |
| `TOCKMOX_CAPACITY_ALLOW_OTHER_VMS` | `0` | `1` lets another harness VM stand in the namespace |
| `TOCKMOX_KEEP_CLUSTER` | `0` | `1` leaves the cluster standing for inspection |
| `TOCKMOX_KEEP_HOURS` | `6` | with `TOCKMOX_KEEP_CLUSTER=1`: the VM carries `tockmox.com/keep-until`, now plus these hours (1 to 24), and `sweep` leaves it alone until then |
| `TOCKMOX_KEEP_ON_PREP_FAILURE` | `0` | the p09 lane only: a kept run that stops before P09 begins is destroyed, because there is no install to keep and a standing VM holds the rig; `1` keeps it anyway |
| `TOCKMOX_P09_OFFSITE` | `none` | the p09 lane only: `git` gives the install an off-site copy, a repository named after the VM on the forge the Secret `p09-offsite` names (`TOCKMOX_P09_OFFSITE_SECRET` to name another) |
| `TOCKMOX_P09_NETPOL` | `auto` | the p09 lane only: `auto` and `1` run `netpol-adversary.sh` as the lane's last step on the install P09 made, after a P09 that passed, with its exit 0 judged PASS, 1 PRODUCT_FAIL and 2 (its own skip) BLOCKED, and `0` never runs it |
| `TOCKMOX_P09_APPROVER_WATCH` | `auto` | the p09 lane only: whether P15 (the approvers watcher's alerts) runs after a P09 that passed. `auto` runs it on the built-in route and skips it on the external one, which has no forge and no watcher; `1` runs it (refused on the external route); `0` never |
| `TOCKMOX_P09_MOVE_IN` | `auto` | the p09 lane only: whether P16 (moving the running site into the built-in forge) runs after a P09 that passed. `auto` runs it on the external route when the run is not kept and the off-site settings (`TOCKMOX_P09_OFFSITE_SECRET`) can be read (a forge on a private CA too: P16 adds the page's `--from-ca` with its `ca.crt`), and skips it otherwise with the reason; `1` runs it (refused on the built-in route, or when the settings cannot be read); `0` never |
| `TOCKMOX_P09_OPEN_APPS` | `auto` | the p09 lane only: whether P14 (the open-applications list) runs after a P09 that passed. `auto` runs it on the external route and skips it on the built-in one, where its commits cannot be delivered; `1` runs it (refused on the built-in route); `0` never |
| `TOCKMOX_P09_UI_IMAGE` | `auto` | the p09 lane only: the Tockmox UI image the install runs. The chart's default is the image of the final release, which does not exist while a candidate is tested. `auto` sets `tockmoxUi.image` to the candidate's own image when `TOCKMOX_DOCS_REF` is a `vX.Y.Z-rcN` tag, and leaves the default on any other ref; `none` always leaves the default; a full image reference is used as written. A run that sets it records so, because it does not test the default |
| `TOCKMOX_EXPECTED_DEFAULT_COUNT` | `0` | expected count of default StorageClasses after P03 un-defaults `local-path` (1 once a platform layer is installed) |
| `TOCKMOX_P08_EXPECTED_DEFAULT_COUNT` | `1` | what P08 expects `existing-cluster.md` Check 3 to find: `local-path` on a stock k3s throwaway. Set `0` when P03 has run first |

## Capacity preflight

`create` refuses a run that does not fit on the substrate **before it creates or
deletes anything**. The reach and verb checks say the credential can talk to the
substrate; they say nothing about whether the substrate can hold the machine
this run asks for, and a run that does not fit fails late in someone else's
clothes: a replica Longhorn will not schedule shows up as a database in
`CrashLoopBackOff`, and a VM that cannot be placed shows up as a provision that
never finishes. Both read as a product defect, and a false finding is worse
than none.

The check is sized from the run's own declared need, `TOCKMOX_VM_DISK`,
`TOCKMOX_VM_MEMORY` and `TOCKMOX_VM_CORES`, and has four parts (`lib/capacity-check.py` holds the rule):

| Check | Passes when |
|---|---|
| `storage` | some one schedulable Longhorn disk has `floor(stop% * storageMaximum) - storageScheduled` at least the VM disk. Longhorn puts a replica on one disk, so a node-level sum never decides: two half-full disks do not make one disk that holds the replica. With `TOCKMOX_CAPACITY_REPLICAS=N`, N distinct disks must each fit |
| `memory` | some one schedulable node has allocatable memory minus the memory requests of its non-terminated pods at least the VM memory. This is the scheduler's own view and needs no metrics API |
| `harness` | no other harness-labelled VM stands in the run's namespace. A crashed run's leftover still holds its disk and memory |
| `quota` | every ResourceQuota in the run's namespace has room, key by key (hard minus used), for what the run adds: the VM memory plus the launcher pod's overhead on `requests.memory`, the launcher's cpu on `requests.cpu`, twice the VM disk on `requests.storage`, two PVCs and one VirtualMachine. The disk counts twice because a second claim of its size stands beside it while it is filled; afterwards it counts once. The node can have room while the namespace does not; then the quota refuses the VM's pod and the run used to fail as "no kubeconfig". A BLOCKED quota line names the pods holding the namespace's memory. A key the rule does not size is listed as not sized. No quota is a pass that says so |

A run that does not fit prints `BLOCKED: <check>: <numbers>` and exits **4**.
Nothing has been created. A capacity source that cannot be read, or reads as
nonsense, prints `INFRA_ERROR: capacity-source: ...` and exits **5**; it is never
a pass. A bad setting exits 2 like every other refusal. A run that fits is
unchanged.

**The launcher overhead is an estimate.** KubeVirt's virt-launcher pod requests
the VM's memory plus its own overhead, which KubeVirt computes and the VM spec
does not carry. `TOCKMOX_CAPACITY_LAUNCHER_OVERHEAD` (default `512Mi`) is that
overhead, measured on the rig (KubeVirt 1.7, 2026-11-16): a 1Gi, 1-vCPU VM's
launcher requests 402Mi beyond its memory, and the 24Gi, 8-vCPU harness VM's
overhead is at most 589Mi, since it fit a 26Gi quota beside 1.4Gi of other pods.
`TOCKMOX_CAPACITY_LAUNCHER_CPU` defaults to 100m per vCPU, KubeVirt's default
ratio. Where the estimate is short, the quota still refuses the pod, and the run
report carries the provisioner's own error (below).

**What `create` said goes in the report.** When `create` fails, the run report
carries its exit code and the last 40 lines of its stderr
(`TOCKMOX_CREATE_TAIL_LINES`), with terminal codes stripped and credential-shaped
text masked (`lib/stderr-tail.py`), under a line that says which failure it was:
`BLOCKED` (4) and `INFRA_ERROR` (5) from this preflight are not reported as a
provisioning failure. A failed `create`'s stdout is never read as the kubeconfig
path. A `create` that works leaves its capacity lines in the report. When the VM
was created and never answered, the stderr also holds the substrate's last warning
events about it, so a disk that a quota refused is named.

**What the credential must be able to read.** The check reads `nodes.longhorn.io`
in `longhorn-system`, Nodes, Pods in every namespace, and the harness's own
VirtualMachines and ResourceQuotas. A credential scoped to one namespace, as this
harness intends, can read only the last two (if its Role lists `resourcequotas`). That is `INFRA_ERROR`, on purpose: the choice is between
a narrow, read-only grant on the substrate (`get` and `list` on `nodes`, `pods`
and `nodes.longhorn.io`, and `list` on `resourcequotas` in the run's namespace,
bound to the harness identity and no write verb) and an
explicit `TOCKMOX_CAPACITY_CHECK=skip`, which prints a warning on every run so an
unchecked run is never mistaken for a checked one. An empty all-namespace pod
list is also `INFRA_ERROR`: some API front ends answer a list the credential may
not make with an empty list instead of `Forbidden`, and an empty list would read
as an idle rig.

**Waiting for room instead of failing.** `throwaway-cluster.sh room` reads the
same rule as `create` and creates nothing. When the only refusal is `BLOCKED` (the
rig is full), it reads again every `TOCKMOX_CAPACITY_POLL_S` seconds (default 60)
for up to `TOCKMOX_CAPACITY_WAIT_S` (default 0, at most 14400), then exits 0 for
room or 4 with `BLOCKED: not run: lab full after Ns` and the last reason. An
unreadable source (5) or a bad setting (2) is returned at once, never waited on.
`lib/room-gate.sh` puts that answer where a workflow can act on it: `room=yes`, or
`room=no` with "not run: lab full" and the reason in the step summary and exit 0,
so a run the rig had no room for ends neutral rather than red (the nightly run is the next try for main, and a release branch's run is started again by hand); any other answer
is its own exit, red as before. It does not hold the rig: a run can still take
the room between the gate and `create`, which then refuses as `BLOCKED`.

**What it does not do.** It reads a moment in time; another tenant can take the
capacity between the check and the first replica. It does not size anything
inside the guest. And the 85 percent default is Longhorn's own practice for a
stop line, not a measurement of any particular rig: lower it deliberately.

## Adding a path

1. Find the section heading and the block number on the page. Do not copy the
   command.
2. Copy the closest `paths/P*.sh`, change the `PAGE` and `SECTION`, and write
   the assertions from **the page's own stated success conditions**. Record
   whether it states any with `record_success_conditions <page>` from
   `lib/assert.sh`, which accepts both phrasings rule 4 of the documentation
   standard names ("Success condition" and "Passes when") ... never a bare
   grep for one of them. If the page has none, stop: a procedure with no stated
   success condition cannot be tested, and that is a documentation defect
   before it is a testing gap. Hand it to `documentation-steward`.
3. Write `does_not_prove` honestly. It is the part a reader of a green run
   needs most.
4. Add a row to `INVENTORY.md`. A path script without an inventory row is not
   coverage, because nobody can find it.
5. If the section is one the per-commit canary should watch, add a `check` line
   to the `selftest` job in `.github/workflows/executed-docs.yaml`.

## A note on the exec bit

CI's first gate refuses a `tools/` script committed `100644`, because a file
that cannot execute fails with "Permission denied" before it checks anything.
The scripts here are invoked as `bash path/to/script.sh` for exactly that
reason, so they work either way ... but set the bit anyway when adding one:

```bash
git update-index --chmod=+x tests/executed-docs/paths/P0N-whatever.sh
```
