---
okf_version: "0.2"
type: HowTo
title: "Platform Management"
description: "Turn on the Tockmox UI's read-only operations view: the platform's operations roles, the scheduled work each one owns, the numbers each one watches, what the page may read, and how a site replaces the catalog."
tags: [tockmox-ui, platform-management, operations, itil, scheduled-work, experimental]
status: draft
generated:
  by: hand
  at: 2026-10-23
tockmox:
  classification: public
  audience: [operator]
---

# Platform Management

Platform Management is a read-only page in the [Tockmox UI](tockmox-ui.md)
that shows the platform's operations as a small team of roles named after the
ITIL 4 practices they cover: a Platform Manager who leads, and an Incident
Manager, a Capacity Manager, a Continuity Manager and so on below. For each
role the page shows two separate facts: how its **practice** is doing (the
scheduled work it owns and the numbers it watches, live today) and how its
**agent** is doing (from what its specialists did, if you run a specialist host,
and from an agent ledger, if you run one). A role with no agent
yet reads **Not started**; it never makes a practice look healthy or broken.

> **Experimental, and off by default.** It needs the Tockmox UI, which is on
> by default since 0.9.0 (`tockmoxUi.enabled`), and then its own switch. The values keys may change
> before they are marked stable.

The page runs nothing and changes nothing. It has no write routes and renders
no model output. A role's catalog entry says what it may read, what it may
propose and what it must never do; that entry is data the page displays, not
an instruction anything follows.

## Turn it on

In the AI layer's values:

```yaml
tockmoxUi:
  enabled: true
  config:
    features:
      platform:
        enabled: true
        timezone: America/Chicago      # the zone the page shows times and evaluates planned work in; default UTC
```

Only administrators (`roles.adminGroup`) see it. With the switch off there is
no route and no menu entry: `/platform` answers 404. With the console's
`changes` actions on, **Platform › Settings** lists it under **Console
features** and makes this change for you (**Turn on** or **Turn off**); your
**Save** applies it
([site forge](site-forge.md#opening-a-change-from-a-page)).

Optional keys under `config.features.platform`:

| Key | What it does |
|---|---|
| `ledgerUrl` | Your agent orchestrator's read API (`GET <ledgerUrl>/v1/jobs`). With neither it nor `specialistsUrl` set, every role's agent reads **Not connected**, which is Unknown and never healthy. Must be an absolute `http(s)` URL; with a token, prefer `https`, because over `http` the token crosses the network in clear. |
| `interfaceUrl` | Where a person answers an agent's question. The page links there; approving never happens on this page. |
| `agentName` | What the pages call the orchestrator agent you talk to, default `Tockmox`: "decisions happen in the conversation with Tockmox", and its own steps on a case. Up to 40 printable characters. |
| `agentActors` | The ids your agent ledger and Service Desk record for that agent's own steps, default `[orchestrator]`. A step by one of them shows `agentName`; any other id shows as written. Set it when your orchestrator records another id, rather than rewriting its history. |
| `clusterTimezone` | The zone your cluster's controller manager runs in, default UTC. A CronJob that sets no `timeZone` fires in that zone, and kube-state-metrics reports it only as `local`, so the page needs telling. |
| `specialistsUrl` | A specialist host (its base URL). Turns on the **Cases** pages and the specialists' served state: see "Cases" below. Unset, every Cases view reads **Not connected**, never an empty list. Must be an absolute `http(s)` URL. |
| `assign` | A map of scheduled-job name to role id: `{nightly-thing: continuity}`. That job belongs to that role ahead of the catalog's patterns; a `tockmox.com/practice` label on the workload still wins. A role id the catalog does not have is ignored. **Give to a role** on the Overview writes one entry here as a change. |
| `workflowSuccessQuery` | A PromQL query returning each Argo CronWorkflow's last success time, labelled `namespace` and `cronworkflow`. Needed only for a CronWorkflow whose newest run's Workflow Argo has already deleted: while that Workflow exists, its own phase decides (see "How the page decides"). |
| `plannedTasks` | A map of scheduled-job name to the name of a planned task in the catalog: `{my-standup-job: daily-standup}`. The job is that task, deployed under its own name: it belongs to the task's role, its row says which task it is, and the task's **Planned** row gives way to it. A task name the catalog does not have is ignored. |
| `protects` | A map of scheduled-job name to what it protects, in a user's words: `{notes-db-drill: Notes database}`. The page names the job by those words, with its own name second. On an Argo CronWorkflow, the annotation `tockmox.com/protects` does the same and wins over this map. At most 80 characters. |
| `siteNamespaces` | A list of namespaces that hold your own applications, not the platform's: `[notes-app]`. Scheduled work there that no role owns is listed under **Scheduled work of site applications** instead of **No owner**, and is counted in no verdict. A role's pattern or label still wins. |

The ledger is yours, so the chart does not know its address or its token:

```yaml
tockmoxUi:
  secrets:
    platformLedgerToken: my-ledger-token   # a Secret you create, key: token
  networkPolicy:
    extraEgress:
      - to:
          - namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: my-orchestrator}}
        ports: [{port: 8080, protocol: TCP}]
```

## What it reads, and what that adds

| Read | From | What turning it on adds | Control |
|---|---|---|---|
| Argo CronWorkflows and their runs | the Kubernetes API, `list` on `cronworkflows` and on `workflows`, every namespace | **Two new permissions.** The UI's ServiceAccount can read every CronWorkflow's spec and every Workflow (its spec and status, including inline scripts, parameters and step outputs). It lists only the Workflows a CronWorkflow made (label `workflows.argoproj.io/cron-workflow`), but the permission is on all of them. | The rule is rendered only when the switch is on. `list` only: no `get` on Secrets, no `watch`, no writes. The page shows names, schedules, suspend state, the newest run's phase and its start and finish times, never a spec body or an output. Admins only. If the Workflows read is refused, outcomes fall back to `workflowSuccessQuery` and the source says why. |
| CronJobs and their Jobs | kube-state-metrics, through Prometheus | Nothing: the UI already reads Prometheus. | |
| Each role's numbers | PromQL instant queries named in the catalog | A site catalog can query any series Prometheus holds and show the value to admins. | The catalog is a ConfigMap your site commits, so a new query is a reviewed change. Instant, read-only queries. |
| Cases | the specialist host: `POST /s/service-desk/v1/list` and `/get` as the caller `client/tockmox-ui`, and `GET /v1/index` | Record metadata (ids, titles, states, who worked them, links) and timeline steps leave the host for the UI. | The token is a Secret you name (`secrets.platformSpecialistsToken`), mounted read-only only when the switch is on; the desk admits that caller to `list`, `get` and `timeline` only. Egress is yours to add. Words a model wrote never render. |
| Agent runs | the ledger, `GET /v1/jobs` with a bearer token | Job metadata (role, status, cost, times) leaves the orchestrator for the UI. | The token is a Secret you name, mounted read-only only when the switch is on. The UI can reach the ledger only through egress you add. The page shows job fields, never an answer's text. |

If the catalog does not load (a site catalog with any mistake in it, or a
missing ConfigMap), or `timezone` names no known zone, the rest of the UI keeps
working and `/platform` answers 503 with the reason, for administrators.
Nothing on it reads healthy.

## The pages

Platform has a rail: **Overview** (the verdict, one line per team,
what waits on you, the next 24 hours), **Cases**, **Organization** (every role,
one team at a time; roles with no live check, no scheduled job and no built
agent fold under **Not started**), **Schedule**, **Specialists**, then **Settings** (with a
warning on the rail when a capability's switch and what is deployed disagree),
each installed feature, and **Updates** (the update check, the upgrade steps,
and the release notes folded by section).

## How the page decides

- **Absence is not green.** A schedule that never ran, a number Prometheus did
  not return, an agent with no ledger: each reads **Unknown** with the reason,
  never OK.
- **Late, then missed.** A scheduled job is **Late** inside a grace period after
  its expected run (a tenth of its interval, at least 10 minutes and at most 2
  hours) and **Missed** after it. Its last *success* decides, not its last run:
  a job whose newest run fails reads **Failed** (a run that failed a pod and then
  succeeded on a retry is not a failure).
- **How an Argo CronWorkflow's run ended.** The page reads the newest Workflow the
  CronWorkflow made and shows its phase (Succeeded, Failed, Running) with the time
  it finished or started. `Error` reads as Failed, `Pending` as Running. Only the
  Workflow for the newest scheduled run counts: when Argo has already deleted it,
  an older run's outcome is not used, and the job reads **Unknown** ("Argo keeps
  no record of its newest run") unless `workflowSuccessQuery` answers for it. A run still going after twice its
  interval, or an hour, whichever is longer, reads **Running too long**. One that
  has never run reads **Never run** and a suspended one **Paused**; both are
  Unknown, so a practice that owns one cannot read healthy.
- **Several schedules.** An Argo CronWorkflow with a `schedules` list is judged
  against every entry: the run due is the latest any of them called for.
- **Numbers.** A query that answers NaN (a ratio of zero over zero) reads
  Unknown. An optional number reads **Not installed** only while its component
  has never reported; once it has (`presence` in the catalog), silence reads
  Unknown.
- **Agents, with a specialist host.** A role's agent is its built specialists. The
  page shows when they last ran, how that ended and what started it: the
  schedule, an event, or somebody asking. It reads the calls the host counts in
  Prometheus (`specialist_calls_total`) over the last 14 days, and the schedules
  in the host's index. It needs no new permission. Times are known to the hour,
  except for a schedule with a clock time.

  | It reads | When |
  |---|---|
  | **Working** | a specialist ran on its schedule, or was asked or started by an event in the last 7 days, and nothing below applies |
  | **Failing** | the newest run of a schedule failed, or every call in the newest hour it was asked failed |
  | **Missed a run** | a scheduled run was due and was not seen |
  | **Needs a look** | the newest scheduled run was refused or did only part of its work, a run is late, or some of the newest runs failed (5% or more, or fewer than 20 to judge by) |
  | **No run seen** | a scheduled run was due in the last 14 days and none was seen, even if somebody asked the specialist |
  | **On call** | built, runs only when asked, and nobody asked in the last 7 days |
  | **Not due yet** | on a schedule, and no run was due in the last 14 days |
  | **Off**, **Partly off** | built, and the host serves none, or not all, of its specialists |
  | **Not built** | no specialist of the role is built yet |
  | **Unknown** | the host or Prometheus did not answer, Prometheus does not scrape the host, the page cannot read a schedule, or a run ended in a word that does not say it did its work (such as `unavailable`) |

  Only **Working** is healthy. The host's own schedules are listed with the
  role's scheduled work, under the role accountable for the specialist. While the
  host does not answer, the practice of a role with a built specialist reads
  **Unknown** too, however healthy its numbers are. A ledger,
  if you run one, adds its runs and what waits on you; a ledger with no run for a
  role hides nothing.
- **Agents, with only a ledger.** A role's agent reads **Healthy** only
  when its newest run completed; any other status it does not know reads
  Unknown with that word. An item waiting on a person whose profile is no role
  in the catalog is still listed, under "no role in this catalog". If the
  ledger does not answer, the page says so instead of "nothing waiting".
- **Owned or not.** Every CronJob and CronWorkflow belongs to the first role whose
  pattern matches its name. An Argo CronWorkflow labelled
  `tockmox.com/practice: <role id>` belongs to that role whatever its name (CronJobs
  are read through kube-state-metrics, which does not carry their labels, so they
  match by name only). Between the two, a name listed in `plannedTasks` belongs to
  the role whose planned task it names, and then a name listed in `assign` to the
  role it names. Work no role owns in a namespace under `siteNamespaces` is listed
  as a site application's own; anywhere else it is listed as **No owner**, so
  nothing scheduled is invisible. With the console's `changes` actions on, each one has
  **Give to a role**, which shows a change adding it to `assign`; your **Save** applies it.
- **Planned and external.** Work a role will own but that is not deployed shows
  as **Planned**. Work that runs somewhere this page cannot see (another tool)
  can be listed as external; it is never shown healthy.

## Cases

With `specialistsUrl` set, Platform Management reads the **Service Desk** on a
specialist host: the register where the operations agents keep every incident,
problem, change and known error, with an enforced lifecycle and a timeline.

- `/platform/cases` opens on what waits on you: the open cases that ask you to
  decide, approve or answer a page, then the ones whose hand-off failed, oldest
  first within each. This is the same set as the Overview's **Needs you**. Each
  says the next step in plain words and where to act on it: the pull request it
  is about, or the conversation (`interfaceUrl`). When the platform has no link
  for that place, the case says "Act in the conversation" as plain words, never
  a dead link. Nothing on the page acts: it links to where you act. When an open
  case does not say what it waits on, the page says so and links to those cases,
  because any of them may wait on you. Below the list, the count of every other
  case links to the whole list.
- `/platform/cases?show=all` answers "what did the agents do": open cases first
  (anything waiting on you, then failed hand-offs, then what is past its role's
  time budget), then the cases closed in the last 30 days. Each row says who it
  waits on (you, an agent, the accountable role, or the open record it links to,
  followed down the chain), since when, and which agents worked it.
  `?role=<role id>` narrows it to one role; `team`, `state` (`open` or
  `closed`), `wait` (who it waits on), `alert` and `ask` (the ask, or the reason
  when there is none) narrow it further, and the page says how many of how many
  it shows. Any of these shows the whole list, narrowed. `-` matches an empty
  value. A value the page does not know, such as a state other than `open` or
  `closed`, matches nothing.
- On the **Overview**, the cases waiting on you are grouped by what fired (the
  alert name) and what they ask, with the hosts counted: thirteen cases for one
  alert on six hosts are one row, "13 on 6 hosts", which opens the Cases page
  filtered to exactly those thirteen. A case with no alert name, or alone in its
  group, is its own row and opens the case.
- Each role's page gains **Its cases** (the ones it is accountable for, plus the
  ones one of its agents worked) and **Agents that do its work**.
- `/platform/cases/<id>` shows the record's facts, the rest of its case, and every
  step: when, which agent (and for which role), what kind of step, and its links.
- `/platform/specialists` lists every specialist the roles name, with two facts
  kept apart: how far it is built, and whether the host serves it now.

The page renders a step's words only when the desk says the desk itself or a
rule wrote them. A step a model may have worded (the desk marks every entry, from
the host's record of which calls had a model answer), or one an assistant or a
client wrote, shows that it happened, who did it and its links, and leaves the
words to the conversation. A link renders only as an `https` URL or a record id.
A desk that does not answer reads Unknown, never "nothing pending".

```yaml
tockmoxUi:
  secrets:
    platformSpecialistsToken: tockmox-ui-specialists   # a Secret you create, key: token
  networkPolicy:
    extraEgress:
      - to:
          - namespaceSelector: {matchLabels: {kubernetes.io/metadata.name: my-specialists}}
        ports: [{port: 8080, protocol: TCP}]
  config:
    features:
      platform:
        enabled: true
        specialistsUrl: http://specialist-host.my-specialists:8080
```

On the host, the token's sha256 goes in its callers file as `client/tockmox-ui`.

**The specialists field.** Each role in the catalog carries `agentRole` (its id
in the specialists' roles file, which the desk uses) and `specialists`
(`[{id, state}]`, state `built`, `specced` or `proposed`), and the catalog
records the roles file's hash in `specialistsSource`. All three are generated.
To rewrite them from the roles file:

```bash
python3 tools/gen-platform-specialists.py path/to/roles/platform-roles.yaml
```

To check for drift instead (exit 1 when the catalog is not what the roles file
makes it):

```bash
python3 tools/gen-platform-specialists.py --check path/to/roles/platform-roles.yaml
```

The script changes only those keys. When the hash the host publishes differs
from the catalog's, the role and specialist pages say the list is out of date.

## Specialist placement

Each specialist's tier, cell and recovery time are facts about your
deployment, not about the specialist, so they live in your values and not in
its spec: the same specialist can be on the write path in one cell and
scheduled work in another. List them under `tockmoxUi.specialistPlacement`
(experimental, as Platform Management is), one line per specialist:

```yaml
tockmoxUi:
  specialistPlacement:
    - {id: service-desk, cell: ops, tier: t0, recovery: 1m}
    - {id: incident-responder, cell: ops, tier: t1, recovery: 5m}
    - {id: upgrade-triager, cell: ops, tier: t2, recovery: 1h, pool: ops-scheduled}
```

| Field | What it says |
|---|---|
| `id` | The specialist, as the specialist host's index names it. |
| `cell` | The part of your estate it serves (one namespace and its own data, behind its own dispatcher). |
| `tier` | `t0` write path (two replicas, never down together), `t1` on call (one replica, back within minutes after a node loss), `t2` scheduled or idle (may share a pod with others of its cell). |
| `recovery` | How long its callers can wait for it to come back, as a duration: `30s`, `5m`, `2h`. |
| `pool` | Optional: the shared pod a `t2` specialist runs in. |

The chart renders the list, as written, into the UI's configuration at
`features.platform.specialistPlacement`, and the specialist pages read it
there. A line without a tier, a cell or a recovery time is refused, and so are
a tier other than `t0`, `t1` or `t2`, a key the list does not know, the same id
twice, the list with Platform Management off, and a hand-written
`config.features.platform.specialistPlacement` (the chart writes that key).
A specialist with no line reads **Unknown** on its page, never a default tier.
With no list at all, the configuration carries nothing and the UI does not
restart.

## Replacing the catalog

The roles, what each owns and what each watches are a catalog file, version 2.
The product ships a default (below). A site replaces it whole with a ConfigMap,
key `catalog.yaml`:

```yaml
tockmoxUi:
  platformCatalog:
    configMap: my-platform-catalog
```

The catalog loads when the UI starts, so after changing the ConfigMap, restart
the UI (`kubectl -n <ai namespace> rollout restart deployment/tockmox-ui`).
Start from the product's file, `tockmox-ui/app/platform_catalog.yaml`, whose
header documents every field. Adding a role is a row there, not a deployment.
To give one Argo CronWorkflow to a role without touching the catalog, label it
`tockmox.com/practice: <role id>`; for any scheduled job, name it under
`assign` (above).

## The default catalog

Three teams after ITIL 4's value chain: Run keeps the service healthy, Change
plans and delivers what changes it, Improve governs and learns. Modes:
**Observe** reads and reports; **Propose** drafts a change for a person to
approve; **Act** (no role has it) would run named, reversible actions.

<!-- BEGIN generated by tools/gen-platform-catalog-doc.py: do not edit by hand -->

**Run.** Keeps the platform healthy today. Notices, investigates, forecasts and proves recovery.

| Role | Mode | ITIL 4 practice | Owns scheduled work matching | Watches |
|---|---|---|---|---|
| Platform Manager (lead) | Propose | Service level management; Measurement and reporting; Service desk | none yet; 2 planned | none yet |
| Incident Manager | Observe | Incident management; Monitoring and event management | `tockmox-heartbeat`, `.*alert-relay.*`, `.*health-watch.*`; 1 planned | Critical alerts firing, Warnings firing, Alert pipeline heartbeat, Endpoints answering |
| Problem Manager | Observe | Problem management | `.*catches.*`; 1 planned | Different alerts fired this week |
| Capacity Manager | Observe | Capacity and performance management | `.*capacity.*` | Busiest node, memory used, Busiest node, CPU over the last hour, Fullest volume, AI requests served locally, last 24h |
| Continuity Manager | Observe | Service continuity management; Availability management | `.*drill.*`, `.*backup.*`, `snapshot-.*`, `.*restore.*`, `.*export.*` | Days since a restore drill passed, Backup jobs whose last run did not succeed |
| Security Manager | Propose | Information security management | `.*posture.*`, `.*scan.*`, `.*trivy.*`, `.*key-check.*`; 1 planned | Days until the next certificate expires, Critical vulnerabilities with a fix |
| Request Manager | Propose | Service request management; Service catalogue management | none yet; 1 planned | none yet |

**Change.** Plans and delivers what changes the platform, and lets a change through only when it is ready.

| Role | Mode | ITIL 4 practice | Owns scheduled work matching | Watches |
|---|---|---|---|---|
| Project Manager (lead) | Propose | Project management; Portfolio management | none yet; 1 planned | none yet |
| Scrum Master | Propose | Project management (iterative delivery); Workforce and talent management | none yet; 3 planned | none yet |
| Change Manager | Propose | Change enablement | `.*renovate.*`, `.*label-reconciler.*`, `.*github-minter.*`; 1 planned | Layers not both synced with git and healthy, Layers degraded or missing |
| Release Manager | Propose | Release management; Deployment management | `.*gate-freshness.*`; 1 planned | none yet |
| Test Manager | Observe | Service validation and testing | none yet; 1 planned | none yet |
| Configuration and Asset Manager | Observe | Service configuration management; IT asset management; Infrastructure and platform management | none yet; 1 planned | Cluster nodes not ready, AI nodes running an unverified configuration |
| Supplier Manager | Observe | Supplier management; Relationship management | none yet; 2 planned | none yet |
| AI Model Manager | Observe | Deployment management; Supplier management (model providers) | none yet | none yet |

**Improve.** Governs and learns. Measures how well the platform is run, keeps knowledge current and watches cost and risk.

| Role | Mode | ITIL 4 practice | Owns scheduled work matching | Watches |
|---|---|---|---|---|
| Improvement Manager (lead) | Propose | Continual improvement; Measurement and reporting; Strategy management | `.*improvement-fetch.*`; 1 planned | none yet |
| Knowledge Manager | Propose | Knowledge management | none yet; 1 planned | none yet |
| Performance Manager | Propose | Capacity and performance management; Continual improvement | none yet | none yet |
| Data and Privacy Steward | Observe | Information security management; Records management | none yet | none yet |
| Finance Manager | Observe | Service financial management | none yet; 1 planned | Frontier spend, last 24h, Frontier spend, last 30 days, Least budget left on any gateway key |
| Architect | Propose | Architecture management; Service design | none yet; 1 planned | none yet |
| Risk and Compliance Manager | Observe | Risk management; Information security management (compliance) | none yet; 1 planned | none yet |

<!-- END generated -->

## What is not in this version

Agents themselves. This page shows roles, their work and their numbers today,
and reads an agent ledger and a specialist host if you have them; Tockmox does
not ship an agent or an orchestrator. No approvals, no actions and no Act mode:
a case waiting on you links to where you decide (the pull request), never to a
button here.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
