---
okf_version: "0.2"
type: HowTo
title: "Inference nodes"
description: "Record the machines that serve models outside the cluster (a Mac Studio, a DGX Spark, a workstation) once, and let the chart derive the model gateway's routes to them instead of hand-writing each one."
tags: [ai-plane, litellm, inference, model-gateway, mlx, ollama, vllm, experimental]
status: draft
generated:
  by: hand
  at: 2026-10-07
tockmox:
  classification: public
  audience: [operator]
---

# Inference nodes

A model server is a machine outside the cluster that runs models, such as a Mac Studio or a GPU workstation.
Tockmox calls it an **inference node**. This page tells the model gateway about yours.

**Before you begin**, set up the machine and its firewall ([external integrations](external-integrations.md)).
Ollama and mlx-lm have no login, so limit their port to the gateway.

> **Experimental, and off by default.** The values keys below may change
> before they are marked stable; an upgrade that changes them says so in the
> release notes. With `inferenceNodes.render.enabled: false` (the default) the
> chart renders exactly what it rendered before.

## Add a node

1. Turn on route rendering, once ([Turning it on](#turning-it-on)).
2. Allow the gateway to reach the node, in `site/values/policy.yaml` ([the rule](#allow-the-gateway-to-reach-the-node)).
3. In the Tockmox console, open **AI > Inference nodes** and select **Add a node**. Follow the pages for your kind of machine.
4. If the last page names Secrets, create them first ([Engines that need a token](#engines-that-need-a-token)).
5. Select **Review and save**, and **Save** on the next page. Or select **Download it** and commit it yourself.
6. If the render refuses and prints an annotation value, set it in the same commit ([why](#the-two-rolling-annotations)).

If your gateway already serves this node, select **Import from the gateway** on the **Inference nodes** page instead of **Add a node**.
To write the YAML by hand, use [Values reference](#values-reference).

**Success condition:** after Argo CD syncs, the node's page lists your route and its endpoint answers.

| What you see | Why | What to do |
|---|---|---|
| Every request fails with "Connection error" | No egress rule for the node | Add it to `aiEgress.litellm.extraEgress` in `site/values/policy.yaml` |
| The render refuses an Ollama route | It has no `num_ctx` | Set `params.num_ctx` ([Context length](#context-length)) |
| The render refuses the type or engine | The name is not in the list | Use `openai-compatible` for one that is not listed |
| The render passes and the first request fails | The model id is wrong. The chart does not check it | Copy the id the engine reports |
| A node reads **Unknown** | No measurement yet, or monitoring is off. It does not mean healthy | Check `inferenceNodes.monitoring.enabled`, the exporters and the firewall ([Monitoring](#monitoring-the-nodes)) |

**Next:** [model lifecycle](model-lifecycle.md), to try a new model safely.

## About inference nodes

Most of the hardware that is good at running models is not a Kubernetes node: a
Mac Studio, a DGX Spark, a workstation with an RTX card. Tockmox calls these
**inference nodes**. The [external integrations](external-integrations.md) page
covers setting one up on the network. This page covers telling the model gateway
about it.

## What it replaces

Without it, every route to a node is a hand-written `litellm.proxy_config.model_list`
entry, and the node's address, port, engine and API path are repeated in each
one. A node that moves, or an engine that changes its API path, means editing
every entry that names it, and nothing checks that they agree.

With it, a node is written once, under `inferenceNodes.nodes`, and each route is
one line naming the node, the endpoint and the model. The chart derives the
gateway entry: the provider prefix and the API path for that engine and kind of
model, the `api_base`, and the key reference. Hand-written entries for hosted
providers stay where they are, first in the list and unchanged.

## Turning it on

The chart now renders the gateway's whole `config.yaml`, so the LiteLLM subchart
must stop rendering its own and mount this one instead:

```yaml
inferenceNodes:
  render:
    enabled: true
litellm:
  proxyConfigMap:
    create: false
    name: tockmox-litellm-config
```

The render refuses, with a sentence naming the cause, when:

- `litellm.proxyConfigMap.create` is still true, or names another ConfigMap.
  The derived routes would land in a ConfigMap nothing mounts.
- `litellm.redis.enabled` is set. The subchart injects its Redis settings into a
  config it renders itself, and this chart does not repeat that yet. A single
  gateway replica does not use Redis.
- a derived alias is also a hand-written `model_list` entry. LiteLLM
  load-balances one name across every entry that carries it, so one route's
  traffic would reach the other's backend.
- either rolling annotation (below) is missing or stale.

### The two rolling annotations

LiteLLM reads `config.yaml` once, at start-up, and the subchart can only hash a
ConfigMap it renders itself. So a change to the routes would otherwise load on
the next unrelated restart, days later, and look like it had worked. Two pod
annotations roll the gateway instead, each with one writer:

| Annotation | Hash of | Who writes it |
|---|---|---|
| `tockmox.com/node-routes` | the derived routes | whoever changes `inferenceNodes`, in the same commit |
| `tockmox.com/gateway-config` | `litellm.proxy_config` as written by hand | whoever edits that block, in the same commit |

You do not compute either hash. Render with the new values and the refusal
prints the value to set:

```yaml
litellm:
  podAnnotations:
    tockmox.com/node-routes: "<the value the render printed>"
    tockmox.com/gateway-config: "<the value the render printed>"
```

`podAnnotations` is a map, so Helm merges it across values files: keep these
two beside whatever else your site sets there.

### Allow the gateway to reach the node

**The gateways need a path to the node.** The AI namespace is default-deny for
egress, so each node's address and engine ports go in the policy layer's
`aiEgress.litellm.extraEgress` (an [upgrade](../deployment/upgrade.md) from
0.6.x names it too). The production gateway and the
[eval gateway](model-lifecycle.md) share that rule, so one entry serves both.
The key is read by the policy layer, so it goes in `site/values/policy.yaml`,
not `ai.yaml`, and each entry is a NetworkPolicy egress rule as the API server
takes it (`to` and `ports`), not the `{cidr, ports}` shape `providerAllow`
uses; the render refuses the wrong shape:

```yaml
# site/values/policy.yaml
aiEgress:
  litellm:
    extraEgress:
      - to: [{ipBlock: {cidr: 192.0.2.10/32}}]      # the node, by address
        ports: [{protocol: TCP, port: 11434}]       # one per engine port
```

## Values reference

```yaml
inferenceNodes:
  render:
    enabled: true
    configMapName: tockmox-litellm-config   # must equal litellm.proxyConfigMap.name
  nodes:
    - id: studio                            # lowercase letters, digits, dashes
      name: Mac Studio
      type: apple-silicon-mac
      address: 192.0.2.10
      endpoints:
        - id: mlx-lm-8080
          engine: mlx-lm                    # see "Engines"
          url: http://192.0.2.10:8080       # no path: the engine's path is added
        - id: vllm-8000
          engine: vllm
          url: http://192.0.2.10:8000
          auth: {secretRef: studio-key}     # optional; a Secret name, never a token
  routes:
    - alias: local-chat                     # what users and agents ask for
      node: studio
      endpoint: mlx-lm-8080
      model: mlx-community/Example-27B-4bit # the id the engine knows it by
      kind: chat                            # chat | embedding | rerank
      params: {}                            # extra litellm_params, passed through
      modelInfo: {}                         # extra model_info, passed through
```

- **`params`** may set anything LiteLLM accepts except `model` and `api_base`,
  which are derived from the node; the render refuses either. An Ollama route
  must set `num_ctx` here (see [Context length](#context-length)) and can set
  `keep_alive`.
- **A route that names a node or endpoint that does not exist** is refused,
  naming the route.
- **A kind the engine does not serve through the gateway** (a rerank route on
  an engine with no rerank API) is refused.
- **Each derived entry carries `model_info.tockmox_node`**, so the gateway's own
  metrics and logs say which machine served a request.

### Enrolling a node for convergence

A node is **import-only** by default: you stand it up, Tockmox reads it. To have
it converged from your own git by `tockmox-ai-node`, mark it enrolled, and say
once, for the fleet, where the site repository is:

```yaml
inferenceNodes:
  aiNodes:
    siteRepo: git@git.example.com:team/site.git   # where ai-nodes/<id>/ai-node.yaml lives
    toolkitRef: v0.1.0                            # the toolkit tag the nodes are pinned to
    signingMode: warn                             # warn | enforce
    convergeIntervalSeconds: 900                  # 60 to 86400; default 900
    adminCidrs: [192.0.2.0/24]                    # who may reach SSH and the console
  nodes:
    - id: studio
      type: apple-silicon-mac
      management: {enrolled: true}              # the only key; a boolean
```

The [UI](tockmox-ui.md) writes `management` for you when you use "Enroll for
GitOps" on the add-node page. The site repository and the toolkit ref come only
from `aiNodes`, never from a link, so a crafted link cannot point a node at
someone else's repository. How the toolkit works, and what it converges, is in
[AI nodes](ai-nodes.md). The render refuses a `management` that is not
`{enrolled: <boolean>}`, a `convergeIntervalSeconds` outside 60 to 86400, and
any other key under either.

**Node types:** `apple-silicon-mac`, `nvidia-dgx-spark`, `nvidia-gpu-linux`,
`amd-strix-halo`, `openai-compatible`. Other hardware types are added on
demand. The type is the hardware
profile the [Tockmox UI](tockmox-ui.md) sizes placements with; leave it out and
it is `openai-compatible`, the generic profile. Any other value is refused by
the render: the UI refuses it at start, and before 0.8.0's lab rehearsal the
chart rendered it and the UI went into CrashLoopBackOff on `workstation`.

**Engines:** `ollama`, `mlx-lm`, `omlx`, `vllm-mlx`, `llama-server`, `vllm`,
`sglang`, `lm-studio`, `nim`, `tgi`, `exo`, `openai-compatible`. Use
`openai-compatible` for an engine that is not listed and serves the OpenAI API;
the render refuses any other name, for the same reason as the type.

- **`vllm`** is the id for both vLLM on a CUDA machine and vllm-metal on an
  Apple silicon Mac. They serve the same API, so one id covers both.
- **`omlx`** is Apple silicon only. It swaps models in and out of memory, least
  recently used first, so it is on-demand: the first request for a model that is
  not loaded waits for it. The [UI](tockmox-ui.md) shows it as swappable, not
  resident. It refuses to listen beyond loopback without an API key, and it
  exposes no Prometheus metrics of its own.
- **`vllm-mlx`** is a separate project from vllm-metal, and it keeps its model
  resident. Its default port is the same as oMLX's (8000), so give each a port
  of its own when both run on one Mac.

None of the three serves a rerank API through the gateway.

## Context length

How many tokens a model holds in context decides most of the memory it uses
beyond its weights: the KV cache grows with every token of context the engine
reserves. Pin the context on every route, and never let an engine choose it.

**Ollama chooses a large one when no one says.** A request with no `num_ctx`
gets Ollama's default, which current Ollama sizes from the GPU memory it sees
(Ollama's `docs/context-length.mdx`):

| GPU memory | Default context |
|---|---|
| under 24 GiB | 4k tokens |
| 24 to 48 GiB | 32k tokens |
| 48 GiB or more | 256k tokens |

**The KV cache per token** is layers × KV heads × head dimension × 2 (keys and
values) × bytes per value, all from the model's `config.json`. Qwen3-Coder-30B-A3B
gives `num_hidden_layers: 48`, `num_key_value_heads: 4` and `head_dim: 128`, so
at f16 (2 bytes) that is 96 KiB a token. At 262,144 tokens the cache is 24 GiB,
more than the model's 19 GiB of Q4_K_M weights. On a 64 GiB Mac that is the
difference between fitting and swapping.

**So every route to an Ollama endpoint sets `params.num_ctx`,** and the render
refuses one that does not, naming the route, the node and the endpoint. The
gateway passes it to Ollama as `options.num_ctx` on each request:

```yaml
inferenceNodes:
  routes:
    - alias: local-coder
      node: studio
      endpoint: ollama-11434
      model: "example-coder:30b"
      params: {num_ctx: 32768, keep_alive: -1}
```

- **Set `OLLAMA_CONTEXT_LENGTH` on the node as well,** to the smallest context
  any route uses. It is the default for a request that reaches Ollama without
  going through the gateway, so nothing can load a model at 256k by accident.
- **Use one value per model.** Two routes to the same model with different
  `num_ctx` make Ollama reload it whenever the caller switches.
- **A change the Tockmox UI writes sets `num_ctx: 16384` on each Ollama route it
  proposes.** That is the floor the reference lab runs. Edit it to the context
  you want before you commit the change.

**Other engines take the context at start-up, not per request,** so the chart
has nothing to check and adds no key for it:

- **llama-server:** pass `-c` on the node's command line. Its default, 0, means
  the model's full trained context.
- **vLLM:** pass `--max-model-len`.
- **mlx-lm:** its server has no context setting. Cap the prompt at the gateway
  instead: put `max_input_tokens` in the route's `modelInfo` and set LiteLLM's
  `router_settings.enable_pre_call_checks: true`, which refuses a request longer
  than that before it reaches the node. Tockmox has not measured this cap.

## Engines that need a token

Ollama and mlx-lm have no login of their own, so anyone who can reach their port
can use them. Restrict the port to the gateway's addresses with the host's
firewall ([external integrations](external-integrations.md) has the rules).
Engines that take a bearer token (llama-server, vLLM, SGLang, LM Studio) should
have one as well.

For an endpoint with `auth.secretRef: studio-key`, the derived entry reads its
key from the environment variable `NODE_KEY_STUDIO_KEY`: the Secret name in
capitals, with anything that is not a letter or digit turned into `_`. Create a
Secret whose key **is** that variable name, and give it to the gateway:

```yaml
litellm:
  environmentSecrets: [tockmox-node-keys]   # holds NODE_KEY_STUDIO_KEY
```

A route that sets `params.api_key` itself keeps its own.

**An endpoint with no token still gets a key.** LiteLLM's OpenAI provider refuses
to send a request without one ("The api_key client option must be set"), even to
a server that checks none. So a route on the OpenAI provider (mlx-lm, vLLM,
llama-server and the other OpenAI-compatible engines) to an endpoint with no
`auth.secretRef` is given the placeholder `api_key: no-auth`, which the engine
ignores. Ollama routes need none and get none.

## Models on this node

A node's page in the [UI](tockmox-ui.md) opens with **Models on this node**:
every route that points at the node, grouped under the engine endpoint that
serves it (the engine, its port and whether its blackbox probe answers). Each
row is one deployment: the alias, the model, the catalog build it is pinned to,
its tunings, the memory it is planned at, and whether it is live or a `-next`
candidate. The alias links to its page on the Models page (a candidate links to
its plan), and the Models page links every local route back to its node.

The same page holds the **build check**: the build each pinned model is held at
in git, against the build the node serves, per route. Build drift moved here from
the Models page, next to the build it is about; the Models page shows only a
short state per deployment and a Needs-you row when a node has drifted. See
[the build on the node](model-lifecycle-reference.md#the-build-on-the-node).

The tunings are read from the route, never from the engine:

| Column | Read from | When the route does not state it |
| --- | --- | --- |
| Context | `modelInfo.max_input_tokens`, `params.num_ctx` (Ollama) or `params.max_input_tokens` | the engine's default, where this page documents one |
| Slots | nothing yet: a route records no slot count, and the fit plans one slot | not reported |
| Max output | `params.max_tokens` or `params.max_completion_tokens` | the engine's default, where documented |
| Thinking | `params.extra_body.chat_template_kwargs.enable_thinking` (On or Off) | the model template's own setting, not guessed per model |

A value shown as **default** is the engine's own and the route does not state
it: for mlx-lm the context has no setting and the output length is the
request's, and for llama-server the context is the model's full trained
context. **Engine default, not reported** means the route does not state it and
Tockmox does not know what the engine does. Any other route parameter, except
the key and the tags, sits under "More settings" on the row.

**Planned** is the memory the deployment holds at its worst moment, from the
same arithmetic the fit checks use: weights, plus the cache for context times
slots, plus engine overhead. A route that does not state its context is planned
at the fit default (8K tokens) and one slot, and the cell says so. Two aliases
on one model on one endpoint cost one copy, and on an on-demand engine (Ollama,
LM Studio) only the largest model counts. The memory bar above the table shows
the pinned deployments, the candidate in stripes and what is free, in GiB, with
a dashed line at the node's usable memory: its measured wired limit when a
result recorded one, else the figure set under `modelLifecycle.recommend`, else
the node type's planning fraction. A deployment whose size is not known is
listed with "size unknown" and left out of the bar, with a note.

## Monitoring the nodes

With `inferenceNodes.monitoring.enabled`, and the observability layer's
service monitors on, the AI layer renders two objects for the Prometheus that
layer ships:

- a **ScrapeConfig**, `tockmox-inference-nodes`, with one target per exporter a
  node lists under `metrics`, at `<address>:<port>`;
- a **Probe**, `tockmox-inference-nodes`, with one blackbox target per engine
  endpoint: `<url>/api/version` for Ollama, `<url>/health` for mlx-lm and oMLX,
  `<url>/v1/models` for everything else. mlx-lm gets `/health` because its
  `/v1/models` keeps answering 200 after the thread that generates has died,
  while `/health` answers 503 (mlx-lm 0.32 and later).

```yaml
inferenceNodes:
  monitoring:
    enabled: true
  nodes:
    - id: studio
      address: 192.0.2.10
      metrics: {node_exporter: 9100, macmon: 9101}
      endpoints:
        - {id: mlx-lm-8080, engine: mlx-lm, url: "http://192.0.2.10:8080"}
```

Neither object rewrites the `instance` label, and that is deliberate: the
Tockmox UI reads a node's health from Prometheus and matches an exporter by
`<address>:<port>` and an endpoint by a probe whose `instance` starts with its
URL. A measurement with no series reads as **Unknown**, never as healthy.

The probe goes through the exporters layer's blackbox exporter, with its
`http_inference` module, which accepts 401 and HTTP/1.0. An engine that wants a
bearer token answers 401 to a probe that has none, and that still shows it is
up; a probe never carries a node's token. HTTP/1.0 is for mlx-lm, whose server
is Python's `http.server` and answers `HTTP/1.0 200 OK`: the consoles' module,
`http_console`, refuses that version, and under it every mlx-lm node read down
while it served completions (0.8.0 lab rehearsal). If the exporters layer is not installed under the
release name `tockmox-exporters`, set `inferenceNodes.monitoring.blackboxProber`
to its Service as `host:port`, with no scheme.

You still install the exporters on the node and open their ports to the
cluster in the node's firewall; [external integrations](external-integrations.md)
has the steps.

### What an enrolled node reports

For a node marked enrolled, the [UI](tockmox-ui.md) also reads what
`tockmox-ai-node` pushes, matching the `ai_node` label to the node id:

| Measurement | Series | Reads as |
| --- | --- | --- |
| Convergence | `tockmox_ai_node_converge_*` | Healthy, Needs a look, Problem, or Unknown |
| Readiness | `tockmox_ai_node_readiness{check}` | one line per check: ok, problem or unknown |
| Hardware | `tockmox_ai_node_info` | chip, memory, GPU cores, OS; shown with source `measured` |

- **Healthy** is a converge that succeeded within two intervals (default 900
  seconds) and exited 0.
- **Needs a look** is a success older than two intervals; or a signature that
  did not verify while signing is in `warn` mode; or a node that keeps
  reporting changes on every run while its site commit stays the same, which
  means something on the node undoes what the converge does.
- **Problem** is a non-zero exit, which names the phase that failed, or no
  success for three intervals.
- **Unknown** is no converge series at all: "this node has not reported a
  converge". A node you enrolled and that has never reported is never shown as
  healthy.

The "keeps reporting changes" test is an approximation. It looks back three
intervals and compares the changed-task count and the site commit across the
runs in that window. It cannot see runs further apart than that, and the first
runs after enrolment, which really do change things, can raise it once.

An import-only node shows no convergence row. If one starts reporting
`tockmox_ai_node_*` series anyway, its page says so and suggests enrolling it.

The measured hardware facts take precedence over a preset's, and the existing
note about a disagreement of more than 1 GiB between the recorded and the
measured memory covers them.

### Alerts

With monitoring on and at least one node enrolled, the chart also renders a
PrometheusRule, `tockmox-ai-nodes`, from the same block as the scrape and probe
objects. It is not rendered when no node is enrolled.

| Alert | Fires when | Severity |
| --- | --- | --- |
| `TockmoxAiNodeConvergeFailing` | the last converge exited non-zero for 30 minutes | warning |
| `TockmoxAiNodeConvergeStale` | no success for three intervals, or an enrolled node has never reported | warning |
| `TockmoxAiNodeSignatureUnverified` | `signature_ok` is 0 for an hour | warning |
| `TockmoxAiNodeEngineRestarting` | the node's engine watch restarted the same engine more than once in six hours | warning |

The rules name the enrolled node ids, so a stray node that reports is silent,
and the interval they use follows `aiNodes.convergeIntervalSeconds`.

## Candidate routes and the eval gateway

A route whose alias ends in `-next` is a **candidate**: a model being compared
against the one its base alias serves today. It is never rendered into the
production gateway's config. It goes to the separate eval gateway instead,
described in [model lifecycle](model-lifecycle.md), and with that off it goes
nowhere.

## What it does not do

The chart does not contact a node; Prometheus does, when monitoring is on. It
does not check that the model exists on the node. A typo in a model id renders
cleanly and fails at the first request, as a hand-written entry would.

For a node you have not enrolled, the chart and the UI do nothing to the machine
either: they do not install engines, pull models, or manage its operating system
or firewall. Import-only nodes are unchanged, and that remains a first-class
way to use them.

With tockmox-ai-node enrolled, Tockmox converges a node's engines, firewall, memory ceiling and model store from the admin's own git, for nodes the admin enrolled, and nothing else; import-only nodes are unchanged.

The UI still writes nothing and holds no credential. Enrolling is a change you
commit: the UI generates it, and the node pulls from your repository.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
