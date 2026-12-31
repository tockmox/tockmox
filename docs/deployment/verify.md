---
okf_version: "0.2"
type: HowTo
title: "Verify what you downloaded"
description: "Check a Tockmox release before you render it: verify the signed tag, check the archive checksum, and read the deployment SBOM."
tags: [verification, signing, sbom, checksums, supply-chain, releases]
status: stable
generated:
  by: hand
  at: 2026-09-01
tockmox:
  classification: public
  audience: [operator]
---

# Verify what you downloaded

This page checks that your copy of Tockmox is the one the maintainer published. It takes about five minutes, which is an estimate and not a measurement. The checks themselves work offline.

**If you cloned the repository, you only need step 1.** On [the short installation path](install-one-machine.md) that step is included, and you do not need this page.

| Step | The question it answers | Do you need it? |
|---|---|---|
| [1. Signed tag](#1-verify-the-signed-tag) | Did the maintainer publish exactly this source? | **Yes, always** |
| [2. Checksum](#2-check-the-archive-checksum) | Did my download arrive complete? | Only if you downloaded an archive instead of cloning |
| [3. SBOM](#3-read-the-deployment-sbom) | What will this installation download? | Optional, if you want the list |
| [4. Gate report](#4-verify-the-gate-report) | What was tested for this release, and what was not? | Optional. Releases have one from 0.6.0 |

## Before you begin

Run everything on this page on your **workstation**.

| What you need | How to check |
|---|---|
| `git` 2.34 or newer | `git --version` |
| A clone of Tockmox | If you do not have one, run `git clone https://github.com/tockmox/tockmox.git` |
| `sha256sum` or `shasum` | For step 2 only: `command -v sha256sum`, or `command -v shasum`. One of them prints a path |
| `python3` | For step 3 only: `python3 --version` |
| OpenSSH 8.1 or newer | For step 4 only: `ssh -V` |

### Set these once

**YOU SUPPLY:** two values.

- `YOUR_TOCKMOX_CLONE_PATH`: the full path of your clone, such as `$HOME/tockmox`. The installation page uses the same value.
- `YOUR_TAG`: the release you want to install, such as `v0.9.2`. The [releases page](https://github.com/tockmox/tockmox/releases) lists them, and so does `git tag --list` in your clone.

```bash
export TOCKMOX=YOUR_TOCKMOX_CLONE_PATH
export TAG=YOUR_TAG

ls "$TOCKMOX/.gitsigners"
echo "verifying $TAG in $TOCKMOX"
```

**Success condition:** it prints the path of a file named `.gitsigners`, then the release and folder you meant.

## 1. Verify the signed tag

1. Check the signature.

    ```bash
    : "${TOCKMOX:?export TOCKMOX first, see Set these once}"
    : "${TAG:?export TAG first, see Set these once}"
    cd "$TOCKMOX"
    git config gpg.ssh.allowedSignersFile .gitsigners
    git verify-tag "$TAG"
    ```

    **Success condition:** one line, with **`for jeff@maaks.com`** in it:

    ```
    Good "git" signature for jeff@maaks.com with ED25519 key SHA256:EWYdV82fKSzUvXc5RPMuUH35J/CiQmBm7egYCDEmGDY
    ```

    **Do not stop at the word "Good".** A failed check can also begin with "Good". This is a failure:

    ```
    Good "git" signature with ED25519 key SHA256:EWYdV82fKSzUvXc5RPMuUH35J/CiQmBm7egYCDEmGDY
    No principal matched.
    ```

2. To be sure, let the command decide:

    ```bash
    : "${TAG:?export TAG first, see Set these once}"
    git verify-tag "$TAG" && echo VERIFIED || echo "NOT VERIFIED"
    ```

    **Success condition:** it prints `VERIFIED`.

3. Compare the text after `SHA256:` with the project's published one. Open `https://github.com/tockmox/tockmox/blob/main/SECURITY.md` in your browser, and find the line that starts with `SHA256:` and ends with `jeff@maaks.com`. **If they differ, stop.** Do not read [SECURITY.md](../../SECURITY.md) in your clone instead: your clone vouches for itself, so you need a second source.

4. Switch your clone to the release you just checked: `git checkout "$TAG"`. Git prints a note about a "detached HEAD", which is normal here. **Remember the release name.** You enter the same one in your settings when you [install](install.md#1a-choose-interactive-or-a-config-file).

If the command says `error: no signature found`, the tag was never signed. Do not install from it.

**Cloned the repository?** You are done. Go to [install Tockmox](install.md).

## 2. Check the archive checksum

**Only if you downloaded a release archive.**

**YOU SUPPLY:** `YOUR_ARCHIVE_DIR`, the folder that holds the archive **and** the `SHA256SUMS` file from the same release page.

```bash
export ARCHIVE_DIR=YOUR_ARCHIVE_DIR
cd "$ARCHIVE_DIR"
sha256sum -c SHA256SUMS
```

**Success condition:** every line ends in `OK`. Both `FAILED` and `No such file or directory` are failures.

Check the archive that is **attached** to the release. The "Source code" archives that GitHub makes by itself can change over time, so they may not match. If you are unsure, clone the repository and do step 1.

## 3. Read the deployment SBOM

**Optional.** An SBOM is a list of parts. This one, `sbom.cdx.json`, names every container image and upstream chart in a default installation, with versions. **It does not list the software inside those images.** It also does not prove that your copy is genuine. Step 1 does that.

Run this in your clone:

```bash
python3 -c "import json; b=json.load(open('sbom.cdx.json')); \
  print(len(b['components']), 'components for', \
  b['metadata']['component']['name'], b['metadata']['component']['version'])"
```

**Success condition:** it prints a number of components, then a name and version. The version matches your release. The number changes with each release.

What is inside each image is for the project that builds it to say. [Third-party licenses](../third-party-licenses.md) has the readable version, with licenses.

## 4. Verify the gate report

**Optional.** Before each release, the maintainer runs a set of tests and publishes a signed report. It says what was tested, on which cluster, what was measured, and **what was not tested**. Pre-releases, whose names end in `-rc` and a number, do not have one.

1. Do [step 1](#1-verify-the-signed-tag) first. This check trusts the same file, so without step 1 it proves nothing.
2. Download `GATE-REPORT-<tag>.md` and `GATE-REPORT-<tag>.md.sig` from the release page, into the same folder.
3. Check the signature. **YOU SUPPLY:** `YOUR_GATE_REPORT_PATH`, the full path of the `.md` file.

    ```bash
    : "${TOCKMOX:?export TOCKMOX first, see Set these once}"
    export GATE_REPORT=YOUR_GATE_REPORT_PATH
    cd "$TOCKMOX"
    ssh-keygen -Y verify -f .gitsigners -I jeff@maaks.com -n file \
      -s "${GATE_REPORT}.sig" < "$GATE_REPORT"
    ```

**Success condition:** the line has the word **`for`** and an identity:

```
Good "file" signature for jeff@maaks.com with ED25519 key SHA256:EWYdV82f...
```

If you see this instead, **with no identity**, the check failed. It means only that somebody signed the file:

```
Good "file" signature with ED25519 key SHA256:...
```

You get that line from `ssh-keygen -Y check-novalidate`, which is a weaker check. Do not use it to get past a failure.

A valid signature shows who wrote the report and that nobody changed it. It does not show that the tests passed. Read the report for that.

## More about these checks

<a id="what-a-signed-tag-does-not-cover"></a>

### What a signed tag does not cover

A signed tag covers the files in the repository. It does not cover what those files download later.

| What | Why it is not covered | What protects you today |
|---|---|---|
| **Container images** | The charts name most images by version, and only a few by their exact content ([registry](registry.md)) | For those few, their exact content is fixed. For the others, nothing yet. A list that fixes every image to its exact content is not built |
| **Upstream charts, when the cluster is online** | ArgoCD downloads them itself and checks no hash | Where the charts are stored with the source, as on an air-gapped site, `tools/helm-deps.sh` compares each with `subcharts.sha256` and refuses one that differs. ArgoCD's own download is not checked |
| **A tag that is moved later** | ArgoCD follows the tag by name and checks no signature | Nothing in the cluster. [Upgrade step 6](upgrade.md#6-confirm-every-layer-landed-on-the-new-revision) compares what ArgoCD installed with what you verified |

**The Tockmox console is an image the project builds**, since 0.9.0. The tag does not cover it either. [The console's image](../administration/tockmox-ui.md#the-image) says how to check it and how to fix its version.

### If you store the upstream charts yourself

Air-gapped sites do this, at [air-gap step 3](airgap.md#3-vendor-the-upstream-helm-subcharts--required). To check the files again, run `sha256sum -c subcharts.sha256`, or `shasum -a 256 -c subcharts.sha256`, in the top folder of your clone, after `tools/helm-deps.sh`.

**Success condition:** every line ends in `OK`. If a line says `FAILED`, do not install from that copy.

### Which releases have what

- Every tag is signed.
- From `v0.8.0`, the first public release, every release has a `SHA256SUMS` file. [RELEASING.md](../../RELEASING.md) says how it is made.
- For a pre-release, look at its own release page.

### Why the gate report uses `-n file`

A signature records what kind of thing was signed. Tags use `git`, and the report uses `file`. With `-n git` the check fails with `namespace does not match`, which is correct: a signature for one kind cannot be reused for another.

### Why not Cosign or Sigstore

They are made for built files. Almost everything here is source code, which Git can check by itself and offline. The one built file, the console's image, does have a Sigstore record: [its page](../administration/tockmox-ui.md#the-image) has the command.

### The SBOM is checked on every change

It has no date in it, so the same source always gives the same file. The project's tests create it again on every change and fail if it differs from the stored one.

## History and corrections

Nothing here is needed to follow the page.

<a id="history-two-sentences-that-rotted"></a>

- This page once said how many tags exist, and was wrong twice. The count was removed on 2026-09-12.
- Until 2026-08-19 the page said that the project's tests regenerate the SBOM. They check it.
- On 2026-09-01, with git 2.34.1 and the 0.5.0 tag, a correct `.gitsigners` gave exit code 0. A wrong one gave exit code 1 and `No principal matched.`

## What is not certified here

- The statements about the repository were read or run on 2026-09-01, on the 0.6.0 source.
- What is attached to a release is a fact about its release page, not about this source.
- A signature shows who signed. It never shows that the content has no defects. For whether an installation works, see the [testing standard](../testing-standard.md).

**Next:** [Install Tockmox](install.md).

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
