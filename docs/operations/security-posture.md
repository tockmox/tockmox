---
okf_version: "0.2"
type: Reference
title: "Security posture"
description: "Six security controls and where each stands: CIS via kube-bench, NSA/CISA hardening, Pod Security restricted, OpenSSF Scorecard, SLSA level and an image scan summary, with a status per control and a reason for every failure or gap."
tags: [security, posture, cis, slsa, scorecard, pod-security, operations]
status: draft
generated:
  by: hand
  at: 2026-12-18
tockmox:
  classification: public
  audience: [operator]
---

# Security posture

**This page lists six security controls and the status of each. A control with
no run behind it says "not measured" and gives the reason. Nothing on it is a
score, a level or a scan result that has not been read from a run.** The
benchmarks behind these controls show configuration hygiene, not proof of
security.

## Status

Statuses are `PASS`, `FAIL` and `NOT MEASURED`. A control that was never run, or
that could not see what it asks about, is `NOT MEASURED`, a status of its own.
It is not shown as `FAIL`, because a missing measurement is not a weakness
found.

| Control | Status | Reason or fix reference |
|---|---|---|
| CIS Kubernetes Benchmark via kube-bench | FAIL | Five checks fail on the host run of 2026-10-04 on one lab node (1.1.20, 1.2.26, 5.1.3, 5.1.5, 5.1.6). Each has a recorded position in [the host run](kube-bench.md#the-host-run-and-what-each-fail-means). The in-container run is NOT MEASURED for 53 of the 97 automated checks, which read a journal the container does not have |
| NSA/CISA hardening | NOT MEASURED | No mapping of the NSA/CISA Kubernetes hardening guidance to Tockmox controls exists in this repository yet, so no result is claimed and no scope is set |
| Pod Security restricted | NOT MEASURED | The static gate `tools/check-pod-security.sh` grades rendered pods against the restricted profile, but nothing has been run against a live cluster for this page. The kube-bench namespace is `privileged` by design |
| OpenSSF Scorecard | NOT MEASURED | No Scorecard score has been read for this page |
| SLSA level | NOT MEASURED | Release assets carry build provenance (see `RELEASING.md`), but no SLSA level has been verified, so none is claimed |
| Image scan summary | NOT MEASURED | No vulnerability scan summary of the shipped images has been produced for this page. The image list in `images.txt` is what a scan would cover |

## What each status rests on

- **kube-bench:** the counts, the per-check positions and what the scan cannot
  see are in [CIS benchmark scan with kube-bench](kube-bench.md). A `FAIL` there
  is a finding on one node, not a verdict on every cluster.
- **Pod Security restricted:** the gate renders every layer and checks each pod
  against the restricted profile. It reads rendered manifests, so it does not
  prove what a running cluster admits.
- **The other four:** no run backs them yet. Each becomes `PASS` or `FAIL` only
  when a run is read and its result is written here with the date.

## What this page does not say

It does not say the platform is secure. A passing benchmark means the
configuration it checks matched the benchmark on the day it ran. A failing one
is listed with its reason so that the gap is visible rather than hidden.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
