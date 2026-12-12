<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Security policy

Tockmox is maintained by one person. This document states what that person can
actually do, on what timeline, and what a reporter should do when a timeline is
missed. An acknowledgement window nobody can hold is worse than a long one that
is kept.

## Reporting a vulnerability

**Please do not open a public issue.** Two intake paths, both monitored:

1. **[GitHub private vulnerability reporting](https://github.com/tockmox/tockmox/security/advisories/new)**
   ... preferred. It is confidential, it keeps the report, the discussion, the
   fix and the advisory in one place, and it does not depend on email being
   read.
2. **security@tockmox.com** ... for reporters who cannot or will not use
   GitHub. No PGP key is published today, so treat this channel as
   unencrypted-in-transit and send the minimum needed to start the
   conversation; the rest can move to the private advisory.

Include:

- what the issue is, and what an attacker could achieve with it
- how to reproduce it, ideally as a manifest, a values file, or a command
- the Tockmox revision and the Kubernetes version and distribution
- whether you believe it is being exploited, and what you saw that suggests it
- whether you want to be credited, and under what name
- your own disclosure deadline, if you have one

**If you believe the issue is being actively exploited, put ACTIVELY EXPLOITED
in the first line.** That is not decoration; it routes the report to the fast
path described below.

## Response targets

These are targets for one person, not an SLA, and they are set where they can
be met on an ordinary week rather than a good one.

| Stage | Target |
|---|---|
| Acknowledgement that a human has read it | 3 business days |
| Acknowledgement, actively-exploited reports | 24 hours, best effort |
| Assessment: severity, scope, and whether it is a vulnerability at all | 10 business days from acknowledgement |
| Fix | Severity-driven. No date is promised, and progress is reported rather than assumed |
| Advisory and credit | Published with the release that carries the fix |

**When a target slips.** The failure mode of a solo project is silence, not a
decision, and silence should not cost the reporter anything. So:

- If you have heard nothing after **10 calendar days**, assume the message went
  astray and re-send through the other intake path.
- The embargo clock below runs from the date you sent the report, not from the
  date it was read. A slow response shortens the embargo; it does not extend
  it.
- You are never obliged to wait past the embargo window for a project that has
  gone quiet.

## Coordinated disclosure

The expectation is coordinated disclosure, stated as terms rather than as a
request for trust:

- **Default embargo: 90 days** from the date you send the report. If a fix
  ships sooner, the advisory publishes with it and the embargo ends there.
- **You may publish after 90 days**, whether or not a fix exists, and doing so
  is not a breach of anything. If more time would genuinely help, it will be
  asked for with a reason and a date, and you are free to decline.
- **Credit by default**, under the name you choose, unless you ask otherwise.
- **A conclusion of "not a vulnerability" is still a conclusion** and comes
  with the reasoning, so you can disagree with it on the substance.
- Please do not test against infrastructure you do not own. Every property
  here is reproducible on a cluster of your own.

## Reports of actively exploited vulnerabilities

A report marked ACTIVELY EXPLOITED is handled on a faster path than the targets
above, in three steps: an early warning as soon as the report is credible, a
fuller notification once the scope is understood, and a final report when a
corrective measure exists. Each step goes to you and, where one is involved, to
the coordinating authority.

That shape is not a legal obligation this project carries; it is the shape that
works, and it is what a coordinating body will expect if one ever becomes
involved. The 24-hour acknowledgement target in the table above is the front of
it.

If you are a CSIRT, a national authority, or ENISA, security@tockmox.com
reaches the maintainer directly and is the address to use.

## Release signing key

Every release tag is SSH-signed. The allowed-signers file ships in-repo at
[`.gitsigners`](.gitsigners); the fingerprint is published here as well, so
that tampering with the key requires changing it in two files rather than one:

```
SHA256:EWYdV82fKSzUvXc5RPMuUH35J/CiQmBm7egYCDEmGDY   ED25519   jeff@maaks.com
```

Check a tag against it:

```bash
git config gpg.ssh.allowedSignersFile .gitsigners
git verify-tag v0.8.0
ssh-keygen -lf <(awk '{print $2, $3}' .gitsigners)
```

Two files in the same repository is a weak form of two places ... anyone who
can rewrite one can rewrite the other. It raises the cost of a silent swap, it
does not prevent a deliberate one. Verification that does not depend on this
repository at all is the honest bar, and it is not met yet: see
[verify.md](docs/deployment/verify.md).

If a published fingerprint ever changes without a signed announcement carrying
the old key, treat it as a compromise and report it through the channel above.

## Release feed keys

The console's update check is off by default. When an operator turns it on, it
reads `releases.json` and the detached `releases.json.sig` beside it, and
believes them only if the signature verifies against a public key the chart
pins and the feed has not expired. How a release writes and signs the feed is
in [RELEASING.md](RELEASING.md) ("The release feed, from 0.9.0 onward").

- **A dedicated key, not the tag key.** The feed is signed with an offline
  Ed25519 key kept apart from the release signing key above, so neither can
  stand in for the other.
- **Two keys pinned from the start.** The **current** key signs the feed. The
  **next** key is its pre-committed successor: generated at the same time, kept
  offline, and pinned beside the current key from the first release that ships
  them. Retiring the current key is then a matter of signing with the next one,
  with no upgrade that every console must take first. When that happens, a new
  next key is generated and pinned, and the change is announced in a signed
  release.
- **It expires.** Every signed feed carries an `expires` 45 days after it was
  signed, and the console refuses an expired one, so an old feed replayed to a
  console cannot hide a newer release.

The two public keys, as `tockmoxUi.config.updateCheck.publicKeys` pins them in
`charts/tockmox-ai/values.yaml` (base64 of the raw 32-byte key), current first:

```
current  XL1GYayvF9Cr+JkIkO0TDuuiJFsBRtiYdr5FM2F7/K0=   SHA256:0BLo0TN3t4ltxRD+oaz0KRIM6JaB6AjJLhVMWRU72DQ
next     7FejW7F7Tuax8aodWDnlU9DvYtlqg+pbR3Ll2wSNYsI=   SHA256:rc98Q3+KI+GizAFypcmgZkpWDzN7fLv7fvhpVl+1WuU
```

The fingerprint is the SHA-256 of the raw key, base64 without padding. Check a
key against it, and a downloaded feed against both keys (OpenSSL 3; on macOS
set `OPENSSL` to a Homebrew OpenSSL 3):

```bash
printf '%s' '<key>' | base64 -d | openssl dgst -sha256 -binary | base64 | tr -d '='
tools/release-feed.sh verify releases.json \
  XL1GYayvF9Cr+JkIkO0TDuuiJFsBRtiYdr5FM2F7/K0= \
  7FejW7F7Tuax8aodWDnlU9DvYtlqg+pbR3Ll2wSNYsI=
```

The keys are published here and in the chart default, the same two-file rule
as the tag key, with the same limit: anyone who can rewrite one file can
rewrite the other. If the pinned keys ever change outside a signed release that
says so, treat it as a compromise and report it through the channel above.
Pinning keys of your own in `publicKeys` replaces these two, which is what a
site that signs its own feed does.

## Supported versions

Pre-1.0. The current release line (`release-X.Y`) receives patch releases:
fixes cherry-picked from `main` (backports) plus dependency updates. Only the
latest patch of the current line is supported; upgrading to it is the
remediation path. A line ends when the next minor's final tag ships: once
`vX.(Y+1).0` exists, `X.Y` receives no further patches. A security fix may ship
out of band, ahead of the normal patch cadence.

### Patch cadence

This is a target for one person, not an SLA, and nothing here is a date
promised to you. It is published after three patch trains have run, so the
number is one that was measured: 0.8.2 on 2026-10-25, 0.8.3 on 2026-11-02 and
0.8.4 on 2026-11-08.

- **Target:** one patch train a week on the current line, built on Saturday
  night from what merged to `release-X.Y` by the Friday cutoff. A candidate
  that is not ready waits for the next cutoff.
- **Skip rule:** a train is skipped when it would carry only dependency
  updates, which cut at most monthly. A train cuts when it carries a fix, a
  security-relevant bump, or a fix to a published known issue. Two candidates
  in a row left unsigned drop the target to every two weeks.
- **Security fixes ship out of band**, as soon as they are ready and not on the
  next train. An embargoed fix is worked in the private advisory, never on a
  public branch.
- **End of line:** trains on `X.Y` stop when `X.(Y+1).0` ships.

Operators who want fewer upgrades can take every second or third patch; the
patches are cumulative, and only the latest patch of the line is supported.

## Scope

**In scope:**

- Privilege escalation through anything Tockmox ships
- The admission guardrails failing open, or being bypassable
- Secrets exposure via the values interface or the generated manifests
- The diagnostic identity gaining any write capability, or reaching the
  internet
- Anything that causes a user's configuration to be overwritten by an upgrade
- A default in a shipped chart that is insecure without the operator being told

**Out of scope:**

- Vulnerabilities in upstream components that Tockmox does not misconfigure.
  Report those upstream; tell this project too, and the fix is a pin or a
  workaround
- Misconfiguration of your own cluster
- Anything requiring cluster-admin to exploit, since that is already game over
- Findings from a scanner with no demonstrated path to impact. A CVE in a
  transitive dependency of an image is a maintenance item, not a report; open a
  normal issue
- Denial of service against your own single-node deployment by exhausting its
  resources

## Security properties Tockmox tries to hold

Stated so you can test them, and so a failure of one is clearly a bug rather
than a design choice:

**The diagnostic identity cannot write.** Its ClusterRole grants `get`, `list`
and `watch` and nothing else. A path to a write is a vulnerability.

**The diagnostic identity cannot reach the internet.** NetworkPolicies permit
DNS, the API server and in-cluster telemetry. An egress path to anything else
is a vulnerability.

**cluster-admin grants are deliberate.** An admission policy denies
ClusterRoleBindings to `cluster-admin` unless explicitly allowlisted. A bypass
is a vulnerability. Note that this policy is *supposed* to block things ... see
[troubleshooting](docs/operations/troubleshooting.md) before reporting it.

**Secrets never leave your cluster.** Tockmox has no telemetry and no
phone-home. It ships secret *templates*; you seal your own against your own
key. Tockmox transmitting anything anywhere is a vulnerability and will be
treated as one. The claim is about what Tockmox sends, not about where every
byte sits: `tools/mint-secrets.sh` creates credentials on the machine you run
it on and seals them before they reach git, and `install/tockmox-install.sh
bootstrap-secrets` exports the sealed-secrets controller's private key,
encrypted, to a file outside the cluster that you keep, because a rebuilt
cluster cannot read your committed SealedSecrets without it. Credentials you
give to a model provider or another integration go where you send them.

**Upgrades cannot overwrite your configuration.** Your values live in a
separate repository. An upgrade path that can write to it is a serious bug.
This is a property of files; before 1.0 it does not promise that the names and
endpoints an application of yours depends on stay put
([values contract](docs/administration/values-contract.md#before-10-there-is-no-downstream-abi)).

## Known issues

Current known security-relevant issues are listed in
[CHANGELOG.md](CHANGELOG.md) under "Known issues". They are public because they
are already visible in the code, and hiding them would help nobody.
