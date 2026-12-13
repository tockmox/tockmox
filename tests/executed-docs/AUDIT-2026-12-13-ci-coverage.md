<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Audit: test files that exist and no CI job runs (tockmox-oss)

Dated 2026-12-13, for the process-audit card, scope item 3 (tests against CI) as it
applies to this repository. The agent read tools, the other repositories and
the freshness and numeric-guard items are outside this checkout and are not
covered here.

Method: for every file under `tests/` and every `--selftest` mode under
`tools/`, `git grep` for an invocation in `tools/check-all.sh`,
`.github/workflows/` and the harness's own `selftest.sh`. A file with no
invocation is a finding. This was a search, not a run: the sandbox this audit
ran in allows no `bash`, so no finding below was reproduced by executing the
test, and each says what that would show.

## Judges already fixed (checked, not findings)

| Where | Check | Result |
|---|---|---|
| `tools/check-all.sh` (skip handling, about line 185) | a gate counts as skipped only on exit 2 AND a `SKIPPED: <reason>` line | present, and pinned by `tools/check-all-selftest.sh` |
| `tests/executed-docs/run.sh` (outcome handling, about line 684) | BLOCKED, SKIPPED and PRODUCT_FAIL are read from the receipt, not the exit status | present, pinned by `outcome-contract-test.sh` and `expected-outcomes-test.sh` |
| `tests/executed-docs/*-test.sh` (31 files) | each is run by `selftest.sh` or is a finding below | 30 of 31 are run; see A1 |
| `tests/installer/*-tests.sh` | each is sourced by `tests/installer/run.sh`, which `ci.yaml` runs | all run |
| `tests/rules/`, `tests/golden/`, `tests/key-policy/`, `tests/policy-gate/`, `tests/garage-bootstrap/`, `tests/identity-open-applications/`, and the knowledge, agent-egress, content-logging and metrics-port render tests | each has an invocation | all run |

## Findings

Severity is the cost of the gap: a regression in the covered code goes green.

### C1. `tests/context-analyzer/render.sh` and `test_loader.py` are never run (medium)

- Where: `tests/context-analyzer/render.sh:1`; `test_loader.py` is run only by
  `render.sh:100`. No line of `tools/check-all.sh`, any workflow or any other
  test names either (`git grep -n "tests/context-analyzer" -- tools .github tests`
  returns only `render.sh`'s own text).
- Class: a test that exists and is not run. Two claims lean on it:
  `docs/administration/context-analyzer.md` ("holds one case for each") and
  `tests/executed-docs/INVENTORY.md` ("held per commit by
  `tests/context-analyzer/render.sh`"). The second is false until it is wired.
- Confirmed by: search (above). Not run. A run would show whether the render and
  the loader still pass on main; that is unknown today.
- Fix: this change adds a `run_gate` line to `tools/check-all.sh`, beside its
  four sibling render tests. The first run on a PR is also the first run ever
  on main, so it may be red for a real reason; that is the point.

### C2. `tests/open-webui-api-keys/render.sh` is never run (medium)

- Where: `tests/open-webui-api-keys/render.sh:21` (its own usage line is the
  only reference outside docs).
- Class and confirmation: as C1.
- Fix: wired in the same `check-all.sh` change.

### C3. `tests/executed-docs/airgap-lane-test.sh` is never run (medium, follow-up)

- Where: `tests/executed-docs/airgap-lane-test.sh:1`. It holds 21 cases for
  `airgap-lane.sh`, the lane that judges the air-gap clause, including "P09
  exits 0 but declared BLOCKED: BLOCKED, never a pass" (case 8). Its 30
  siblings are folded into `selftest.sh`; this one is not.
- Class: a test that exists and is not run, guarding a judge.
- Confirmed by: search. Not run.
- Fix, not made here: it prints `PASS `/`FAIL ` lines where the others print
  `ok   `/`FAIL `, and some cases sleep and stall on purpose, so it needs a
  timed run before it joins the per-commit hermetic job. Fold it into
  `selftest.sh` with a `PASS `/`FAIL ` reader once one run shows its duration.

### C4. Gates and selftests with no invocation (low to medium, follow-up)

| File | What is unrun |
|---|---|
| `tools/check-ha-profile.sh` | the gate and its `--selftest`; no line of `check-all.sh` or a workflow names it |
| `tools/test-helm-deps.sh` | the whole test (listed only under `always_full` in `tools/gate-inputs.yaml`, which selects, it does not run) |
| `tools/executed-docs-badge.py` | its `--selftest` |
| `tools/check-block-inventory.sh` | its `--selftest`; `check-all.sh:777` runs only the advisory mode |

- Class and confirmation: as C1 (`git grep -n -E "check-ha-profile|test-helm-deps|executed-docs-badge" -- tools/check-all.sh .github tests` is empty).
- Fix, not made here: each needs a run first, to learn whether it is green and
  how long it takes. Card one follow-up per file, or delete the file if it is
  retired.

## Suspicions (not confirmed)

- `check-all.sh` runs two pytest gates behind a `SKIPPED:` exit when `pytest` or
  PyYAML is missing (the key-policy unit tests and the open-applications job
  tests). The skip is honest by the 2026-11-10 ruling, but a runner image that
  loses pytest would skip them on every PR with only a line in the skipped
  list. Check that `check-all.yaml`'s image carries both, and that the skipped
  count is read by someone.
- `tests/installer/run.sh` sources its test files by hand. A new
  `*-tests.sh` nobody adds there is invisible, the same shape as C3. A one-line
  check that every `tests/installer/*-tests.sh` is sourced would close it.
- The same shape holds for `tests/rules/*.yaml`: `check-alert-rules.sh` globs
  the directory, so that one is safe.

## Not covered by this change

The agent read tools (scope item 1), freshness (4) and numeric guards (5) live
in other repositories (the planning, specialists, site and qa-conductor trees)
and were audited on 2026-11-10 and 2026-11-11 with fixes merged, per the card's
Log. Nothing here changes that record.
