# The installer's own test tier

Three questions, three places. This is the third.

| Question | Where it is answered |
|---|---|
| Is the tree internally consistent? | `ci.yaml`, static analysis |
| Do the instructions work? | [`tests/executed-docs`](../executed-docs/README.md), against a live cluster |
| **Does the installer, as a program, behave?** | **here** |

Hermetic. No network, no cluster, no shared state, about two seconds. Per-commit
cadence, per [testing-standard](../../docs/testing-standard.md) rule 6.

## Running it

```bash
bash tests/installer/run.sh

# keep the work directory to inspect the generated site repositories
TOCKMOX_KEEP_WORK=1 bash tests/installer/run.sh
```

## Why it exists

Two defects, both found on 2026-09-10, both in
`install/tockmox-install.sh`, and neither reachable by any static gate.

**The interactive path could not complete.** A variable used as the storage-class
prompt's default was assigned *below* the prompt that read it. Under
`set -u` that is fatal, so a default run took eleven answers and then died on the
twelfth question with `DEF_SC: unbound variable`, having written nothing.
`README.md`'s quickstart
lists the interactive route **first**, so the first command the project
advertises was the broken one. It survived because the interactive path had
never been run by anything: every proof run this project has ever made used
`--config`.

That is the shape testing-standard warns about in as many words ... *where
alternatives are offered as equals, both are paths, and the untested one is the
one a stranger picks, because it is listed first.* The rule was written down and
the case it describes was live in the tree.

**`--no-cluster` did not skip the cluster preflight.** It set a message string,
and the checks were skipped only when `kubectl` was *missing* or the cluster
*unreachable*. So on a workstation whose kubeconfig pointed at any reachable
cluster, `--no-cluster` ran every check anyway and died on `namespace argocd not
found`. A merged kubeconfig usually has a current context and it is usually not
the cluster you are about to build, so this is the common case. The flag
contradicted its own `--help` and the paragraph of comment directly above it.

## What it asserts, and what it refuses to

Assertions use the executed-docs vocabulary ... `ARTEFACT`, `READ`, `EXPECTED`,
`ACTUAL`, `RESULT` ... sourced from
[`../executed-docs/lib/assert.sh`](../executed-docs/lib/assert.sh). One
assertion vocabulary across the project beats a second one tuned to this tier,
and it carries the rule that matters for free: there is no `assert_succeeds`,
and a run that asserts nothing is a failure rather than a pass.

| Group | What it holds |
|---|---|
| `I1` | A default interactive run, driven under a pty, writes a complete site repository naming the values that were typed ... and the derived storage-class default resolves rather than exploding. |
| `I2` | Interactive and `--config` are offered as equal routes, so the same answers must produce a **byte-identical** site repository. |
| `I3` | `--no-cluster` does not consult a cluster, including one that answers. |
| `I4` | Refusals name the setting and the value. The unreachable-cluster refusal names `--no-cluster`, so the escape is discoverable from the failure. Every value the installer writes into generated YAML is held to its shape (pool, namespaces, classes, timezone, registry, the two Argo switches): each refusal names the setting and writes no site, a name YAML would read as a bool is written quoted, and a stock site is unchanged. |
| `I5` | A second run over the same output changes nothing. The definition of done already assumed this; nothing tested it. |
| `B1` to `B12` | `bootstrap-secrets`, in `bootstrap-secrets-tests.sh`, against shims in `lib/shims/` (`kubectl`, `helm`, `kubeseal`, `age`, `docker`, `openssl`). First run, second run rewrites no sealed file, half-pair refusal, failure mid-run leaves no plaintext or partial files, wrong context/server/adopted controller refused, adoption creates no key, `recover` restores before install, backup encryption, the backup's temp file (`B8b`: made with `mktemp` beside the target and linked into place, so a link that appears during the export is refused, not replaced), and the interactive prompts under a pty. Never a real cluster; the live greenfield run has not happened. |
| `D1` to `D6` | `test-dns`, in `step-test-dns-tests.sh`, against the fake cluster in `lib/step-shims/`: right, missing and wrong records; the refusals; no write without a confirmed cluster (flags and typed at a pty); the JSON lines and exit codes; the test pod removed, also when stopped halfway. |
| `N1` to `N5` | `write-node-sources`, in `step-write-node-sources-tests.sh`: one entry a node, safe to run again and after a node is added, what a person wrote by hand is never overwritten or doubled, a running built-in site and an unconfirmed cluster are refused. |
| `P1` to `P4` | `apply`, in `step-apply-tests.sh`: the root is applied once and never over another one; `platform` and the readiness bar (clean has to last, a part not there yet is not ready); not yet is exit 75; every refusal comes before the apply. |
| `A1` to `A4` | `install-argocd`, in `step-install-argocd-tests.sh`, with a fake `helm` beside the fake cluster: the fresh-install page's six settings, a working Argo CD left alone, half-made and foreign ones refused, nothing before the confirmation. |
| `M1` to `M4` | `add-model`, in `step-add-model-tests.sh`, with a small model server: the install page's two blocks, run twice, a second model, `--replace`; hand-written settings, host names, keys and unlisted models refused; nothing before the confirmation. |
| `S1` to `S5` | `share-models`, in `step-share-models-tests.sh`, with `lib/step-shims/fakechat.py` as the chat pod: only models nobody has set anything on are granted; restricted, private, custom and personal ones keep their lists; nothing before the confirmation. |
| `T1` to `T3` | `test-alert`, in `step-test-alert-tests.sh`: published from inside the alert server's pod with the token it holds, no Secret read, no token on a command line; nothing before the confirmation. |
| `GK1` to `GK3` | `global-apps-kept-tests.sh`: a `--force` run keeps a top-level `apps` block in `global.yaml` byte for byte; with no block the output is the same as a first run; a block it cannot read is refused before anything is written, and the site is untouched. |
| `K1` to `K9` | The install kit, in `kit-tests.sh`: what the launcher (`install/kit/tockmox-kit`) asks a runtime for, against runtime shims that record arguments (throwaway container, `/tmp` on a tmpfs, the caller's uid, Podman keep-id, a read-only kubeconfig and CA, a runtime chosen because its daemon answers, loopback and absolute-path warnings, the build's CA as a secret), and that the entrypoint hands every argument to the installer, adds a CA to the trust bundle without replacing it, and grows no verb. The image itself is built and run by the `install-kit` workflow, not here. |

It deliberately does **not** prove that the generated site is correct against the
charts (the `charts` job renders it), that the prompts ask the right questions,
or anything about the four steps after the installer, which are
[`install.md`](../../docs/deployment/install.md)'s territory. A fixture is not an
operator: nothing here is evidence that a human understands any prompt.

## Driving a pty, and why

`install/tockmox-install.sh` reads answers with `read -r ans </dev/tty`. That is
the right call ... it keeps prompts working when stdin is a pipe ... and the cost
is that `printf '...' | installer` cannot drive it. `lib/pty-drive.py` allocates
a pseudo-terminal, writes every answer up front and lets the line discipline
hand them over one `read` at a time. Stdlib Python only, because a test of a
bootstrap installer that first requires installing a test runtime repeats the
mistake the installer's own header refuses to make.

Answers live in [`fixtures/interactive-answers.txt`](fixtures/interactive-answers.txt),
one per line, blank meaning *accept the default*. The blanks are the point: the
defaults are where derived values live, and a derived value is what broke.
`run.sh` asserts the fixture's answer count against the installer's prompt count
separately, so a shifted fixture reports itself rather than surfacing as a
confusing validation error about the wrong setting.

## Hermeticity, concretely

`git` is stubbed to fail. The installer resolves `tockmox.revision` against the
remote and *warns* when it cannot reach it ... a documented degradation for
air-gapped operators ... so stubbing it exercises that branch and makes the run
offline and deterministic in one move. Without the stub the result would depend
on whether the runner can reach GitHub and on whether the tag under test has
been cut yet, which is two sources of flake, and a flaky gate is worse than a
missing one.

`kubectl` is stubbed **per test**, not globally, because two of the groups above
are about what happens when a cluster is or is not reachable.

## Adding a case

1. Write the assertion from the behaviour the installer's `--help`, its header
   comment, or a documented page *promises*. Both defects above were gaps
   between a promise and the code, and both were findable by reading for
   testability rather than by running anything.
2. Name the artefact you read. If the only thing you can read is an exit code,
   the case is not ready: read the thing the command was supposed to create.
3. **Prove the case by mutation.** Revert the fix, run the suite, confirm it goes
   red *on that assertion and not on others*. Both fixes above were proved this
   way before the gate was wired. A case that has never been seen to fail is an
   untested line pretending to be a safety net ... this project has shipped one
   of those already, in the executed-docs selftest.
