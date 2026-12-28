<!-- SPDX-License-Identifier: Apache-2.0 -->
# ai-node

The toolkit that makes an Apple-silicon Mac an inference node that converges
itself from a site repository. The operator's guide is
[AI nodes](../docs/administration/ai-nodes.md); this file is the map of the
directory and the commands for working on it. Experimental, macOS only.

## What is here

| Path | Is |
|---|---|
| `bootstrap-node.sh` | The first step on a new Mac: accounts, Homebrew, keys, pins, first converge. Bash 3.2, run as the human administrator |
| `bin/tockmox-ai-node-converge` | The converger: fetch, verify signatures, decrypt, load, run; writes `converge.prom` and `state.json` |
| `bin/tockmox-ai-node-facts` | The unprivileged readiness writer, run by launchd as the service account |
| `bin/tockmox-ai-node-engine-watch` | Restarts an engine that is up but answers 503 on its health path (mlx-lm: generation thread died; also checks oMLX), every 60 s as root; writes `engine-watch.prom`. It also catches a hung engine whose health path stays 200: see the wedge check settings below |
| `bin/tockmox-ai-node-swap` | Opens and closes a booked swap window, every 60 s as root, and only on a node whose `ai-node.yaml` has a `swap` block; writes `swap.prom` |
| `bin/tockmox-ai-node-swap-rescue` | Puts the engines of a window back when that job cannot. Run by the engine watch and by every converge |
| `playbooks/ai-node.yml` | The one playbook; `playbooks/filter_plugins/` holds its Python filters |
| `roles/` | One role per concern; `launchd_service` is the helper the others call |
| `schema/` | JSON Schemas for `ai-node.yaml` and `desired.yaml` (written by the renderer) |
| `examples/` | A generic site slice to copy: `fleet.yaml`, signers, a node's two files, encrypted secrets |
| `tests/` | Unit tests, the converger and bootstrap tests, and the Linux simulation |

### Engine watch: the wedge check

The watch restarts after two consecutive 503s from `/health`. A generation thread that
is alive but hung leaves `/health` at 200, so for each engine whose log
(`<root>/log/<instance>.log`) it can read, it also reads the lines written since the last
check. These settings are environment variables of the watch's LaunchDaemon:

| Setting | Default | Meaning |
|---|---|---|
| `TOCKMOX_ENGINE_WATCH_IDLE_MINUTES` | `10` | With no completed request in the log for this long, send one `max_tokens` 1 completion; a failure or timeout is a strike. `0` turns the whole wedge check off (the 503 path is unchanged) |
| `TOCKMOX_ENGINE_WATCH_PROBE_TIMEOUT` | `20` | Seconds the probe may take before it counts as failed |
| `TOCKMOX_ENGINE_WATCH_LOG_PATTERN` | `generation thread died\|RuntimeError` | An extended regex; a new log line matching it is a strike |

Strikes share the count of the 503 path (`TOCKMOX_ENGINE_WATCH_STRIKES`, default 2). A
strike is confirmed by a probe at the next check, so one stray log line on a working
engine clears. An engine that completed a request since the last check is never probed.

### Swap window

For a few hours a candidate runs in the place of a live engine. How to book one is in
[AI nodes](../docs/administration/ai-nodes.md#swap-windows). This is what the node does with
a booking.

The converge (role `swap_window`) hands it over: `etc/swap/window.json`, the candidate's
service file `etc/swap/candidate.plist` and `etc/swap/completed.pattern`. It takes a booking
only in signing mode `enforce`. The swap job does the rest, by its own clock:

| Phase | Leaves when |
|---|---|
| `idle` | a booking is there whose id was never used |
| `booked` | inside an opening with 60 minutes left, the model verified on disk, every engine healthy, memory under the limits, the firewall in force, no converge running, five normal ticks in a row |
| `draining` | nobody is connected to the engines in `stop` for 60 seconds. After 10 minutes the result is `busy`: nothing was stopped, and the next opening is tried |
| `loading` | the engines are stopped, there is room for the candidate's ceiling, and it answers its health path and one real completion. After 15 minutes: `load-failed` |
| `open` | any reason below |
| `restoring` | the candidate is gone and every stopped engine is healthy and answers one real completion. It never gives up |
| `closed` | final for this id |

It closes on the first of: `deadline`; `idle` (it was used, then no request finished for
`idleCloseMinutes`); `unused` (no request in 45 minutes); `memory`, `neighbour` (over a limit,
or another engine unhealthy, `strikes` ticks in a row; memory that cannot be read counts);
`candidate-died`; `withdrawn` (the booking left git or changed in any way); `outside`
(something else started a stopped engine, which is also how you end a window by hand);
`rebooted`; `clock` (it went back); `firewall`; `disk` (the state cannot be written);
`state-lost`.

What keeps the live engine from staying away:

- Its LaunchDaemon file stays in place and is never disabled, and the candidate's is never in
  the start-up folder. A restart alone puts everything back.
- The state is on disk before anything stops. A swap job that dies anywhere is continued, or
  undone, by the next one a minute later.
- During a window the engine roles and the engine watch leave the stopped engines alone, but
  only while the state's last tick is under 5 minutes old and its deadline has not passed.
  After that both run `tockmox-ai-node-swap-rescue`, which takes the candidate away and loads
  the engines, and shares no code with the swap job.
- A change that arrives in the middle cannot reach the window: it runs on copies taken at the
  opening, and can only end it.

`tests/unit/test_swap.py` runs both scripts on a stand-in node, with the job killed, the
machine restarted and the disk full at one command after another
(`TOCKMOX_SWAP_SWEEP=1` for every command). `tests/unit/swap_mutations.py` breaks the scripts
one line at a time and shows that the tests notice.

**Rehearse it on the real machine first**, with no test planned: a booking of
`maxMinutes: 45` on a quiet night, while you can reach the node. The stand-ins cannot show:

| Assumption | Command that settles it |
|---|---|
| launchd loads a service file from `var/swap` and boots a large engine out within a minute | `sudo tail -f /opt/tockmox/log/swap.log` through `stopped`, `started`, `loading -> open` |
| The stopped engine's GPU memory is free before the candidate loads | `vm_stat` before and after `stopped`; `not enough memory is free yet` in the log means no |
| The memory figure is right | the figure from `vm_stat`, `sysctl hw.memsize vm.swapusage` against Activity Monitor |
| Root's `lsof` sees the gateway's connections, and idle ones do not keep an engine `busy` | `sudo lsof -nP -iTCP:8083 -sTCP:ESTABLISHED` during a request, and a minute after it |
| `sysctl -n kern.bootsessionuuid` prints an id that changes only at a restart | run it, set the clock, run it again |
| The live engine loads and answers well inside `restoreMinutes` | the time from `restoring` to `closed` in the log |
| A restart in the middle brings the live engine back without the candidate | restart while `open`, then `sudo launchctl list \| grep ai-node` |
| The engine watch puts it back when the swap job is gone | while `open`: `sudo launchctl bootout system/com.tockmox.ai-node.swap`, wait 7 minutes, then load it again |

## Contract with the rest of Tockmox

- `desired.yaml` is generated by the renderer in `tockmox-ui`; the toolkit only
  reads it. `ai-node.yaml` is authored. Both are validated against `schema/`.
- Ports are read from the files, never defaulted: the exporter ports must equal
  the `metrics` ports on the inference node, and the engine ports the endpoints.
- The converge writes `tockmox_ai_node_converge_*` series and the facts writer
  `tockmox_ai_node_*` series to `/opt/tockmox/textfile`; node_exporter serves them.
- Labels are `<prefix>.<service>` with the prefix from `ai-node.yaml`
  (`com.tockmox.ai-node` by default). An instance whose id already starts with its
  engine name keeps it (`...mlx-lm-8080`); any other id is prefixed
  (`...mlx-lm-eval`). Ollama is `<prefix>.ollama`.

## Checks

```bash
tools/check-ai-node.sh
tools/check-ai-node.sh --selftest
```

The first lints everything (`shellcheck`, `yamllint`, `ansible-lint` at the
production profile, `--syntax-check`, a bash-3.2 and BSD-userland scan) and runs
the Python unit tests, the converger tests against a real signed git repository,
and the bootstrap tests against fakes of the macOS tools. It needs no Mac and no
network. The second proves the scan can go red.

The Linux simulation runs the whole playbook twice against stand-ins for the
macOS commands. It needs root, creates empty directories such as `/Library` and
mounts tmpfs and overlays in a private mount namespace, and takes about five
minutes, so it is opt in:

```bash
sudo tools/check-ai-node.sh --e2e
```

What none of this proves is anything about macOS itself. The list of what waits
for a Mac, with the command that settles each item, is under
[what is not certified here](../docs/administration/ai-nodes.md#what-is-not-certified-here).

## Working on it

- A role that runs only on macOS has `tasks/main.yml` that stops on Linux with
  `tn_linux_message` and `tasks/macos.yml` that does the work. Keep that split;
  the Linux branch is where phase 6 goes.
- Every command that changes state is read first, so a second run reports no
  change. The simulation asserts it.
- Nothing in a script prints a secret. The age and deploy keys are generated on
  the node and only their public halves leave it.
- No site-specific names, addresses or domains. Use `example.com` and the
  documentation address ranges.
- A change to a script that runs on the Mac must stay bash 3.2: no associative
  arrays, `mapfile`, `${var,,}`, `|&`. `tools/check-ai-node.sh` fails on them.
