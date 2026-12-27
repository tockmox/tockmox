---
okf_version: "0.2"
type: Reference
title: "Model lifecycle reference"
description: "What the watcher reads for fit, what a node must hold, what a test measures, and the limits of all of it."
tags: [ai-plane, model-lifecycle, eval-gateway, reference]
status: draft
generated:
  by: hand
  at: 2026-12-23
tockmox:
  classification: public
  audience: [operator]
---

# Model lifecycle reference

Look things up here. To admit, test and promote a model, start at
[model lifecycle](model-lifecycle.md).

## What the watcher reads for fit

The watcher also reads what the UI needs to say whether a model fits a node. The
UI has no internet access, so this is the only place those numbers can come
from. For every catalogued Hugging Face model, every Hugging Face candidate in
the report and every model named under `modelLifecycle.recommend.seeds`, at most
`modelLifecycle.watch.sizes.maxRepos` (default 80) per run:

- `GET /api/models/<repo>/revision/<sha>?blobs=true`, the file sizes at the
  pinned revision (a repo with no pinned revision is read at its current build,
  and the report records which commit that was);
- `GET /<repo>/resolve/<sha>/config.json`, for the layer count, the key-value
  heads and head size, and the expert count.

It writes them to the report's `sizes` section: weights bytes, files counted,
the cache bytes per token, any fixed per-sequence state, the weights format, the
licence, and the model card's self-reported results. A repo it could not size (a gated repo needs a token the watcher
does not hold) is
listed under `sizeGaps` with the reason, and the figure is left out, never
written as zero. A sizing gap does not turn the report amber: the model is still
watched.

It uses the same client as the rest of the watcher: the fixed host list, GET and
HEAD only, no credential sent, every answer size-capped. It follows no redirect,
with one named exception: Hugging Face answers `resolve/<sha>/config.json` with
a 307 to `/api/resolve-cache/...` on the same host, and the watcher follows that
one hop, only to an `https` URL on the host it asked, under that path. A redirect
to any other host, a CDN included, is a gap. Setting `watch.sizes.enabled` to `false`
turns the duty off.

For GGUF repos with several quantisations the watcher sizes only the one the
catalog entry's `quant` names, and sizes nothing when it names none: the sum of
every quantisation is not a file anyone loads.

## The build on the node

Git holds the build each model is pinned to (`source.revision`); the node holds
the one it actually serves, and nothing stops someone pulling a different one
by hand. The UI compares the two on the node's page (`/nodes/<id>`), under
"Builds on this node", for every catalogued Ollama or Hugging Face model with a
pinned revision that a route serves. The Models page shows each deployment's
build state in one short line that links there, and a drift is a row in its
Needs-you strip:

| Engine | What the node reports | Read from |
|---|---|---|
| Ollama | the model's manifest digest, which equals the registry's `ollama-content-digest` the watcher pins | `GET /api/tags` |
| llama-server | the Hugging Face commit in its model path, when the model was loaded from a Hugging Face cache (`.../snapshots/<commit>/...`) | `GET /props` and `GET /v1/models` |
| mlx-lm, vLLM, the others | nothing: they do not report which build they loaded | not asked |

A route that holds the pinned build reads **Holds the pinned build**; a
different one is **Drift**, listed as a finding at the top of the section, with
the node's build and the pin. Anything the UI cannot tell reads **Unknown** with
the reason (the node was not asked yet, did not list the model, listed it
without a digest, runs an engine that reports no build, or refused the
request), never current. A short pin (seven or more hex characters) matches the
full digest it starts.

Reading a node is a request to it, so it rides the probe's fences
([inference nodes](inference-nodes.md)): nothing is read with
`inferenceNodes.probe.allowedCidrs` empty, and only an address inside that range
is asked, over fixed GET paths, following no redirect. The check runs when an
admin presses "Check builds on the nodes" on a node's page; a page load never
reaches a node. The
result lives in the UI's memory, and a check older than an hour reads Unknown
again. The watcher does not make this comparison: its policy keeps it off the
LAN by design.

## The data-class rails

Every eval set names its class (`classification`: public, internal, confidential
or restricted), and a row (`cases.jsonl`) may name a higher one; a set or row
without a valid class is refused. Two checks then keep eval data where it may go:

- **The runner** takes the highest class in the set and refuses to send anything
  above public to a route the eval gateway does not report as local
  (`model_info.endpoint_tier`). A route the gateway says nothing about counts as
  not local. It tags every request with the class: `open` for public, `internal`,
  and `restricted` for confidential and restricted.
- **The eval gateway** filters by tag (`router_settings.enable_tag_filtering`).
  A node route is local unless it says otherwise and serves every class
  (`restricted`, `internal`, `open`) unless it sets its own tags; an external route
  or a hosted candidate serves `open` alone, and the chart refuses to render an
  external eval route tagged for more.

So a hosted candidate is evaluated on public sets only. Grades are deterministic
(there is no judge on this path), so no eval data reaches a judge model. An
untagged request is not fenced by the gateway; the runner never sends one, and
the eval gateway admits only `modelLifecycle.evalGateway.allowedClients`.

## What the eval runner measures

`python -m app.runner run` writes one twin per leg and one verdict. Besides control,
smoke, perf and quality it has three legs that exist because a model can answer well
and still be wrong for the job:

- **Prefill** (`kind: prefill`). Time to first token at several context lengths,
  `--prefill-contexts` (default `4096,16384,32768,65536`), `--prefill-requests`
  streamed requests per length (default 3, one at a time, `max_tokens` 16). The
  prompt is filler sized at four characters per token, an estimate the twin says so
  about; where the engine reports `prompt_tokens` that count is recorded beside it
  (`prompt_tokens_at_<ctx>`). Each prompt opens with a fresh nonce, so a prefix cache
  cannot answer it. A length over the route's maximum input (the request's
  `max_input_tokens`, or `--max-input-tokens`) is skipped, not sent, and the twin
  names the reason. Metrics are `ttft_ms_at_<ctx>`, each with its `n`.
- **Tool-call reliability** (`kind: tool_reliability`). Runs for a set whose cases
  offer tools, and always for class `agent` (a built-in six-prompt battery when the
  set has none). `--tool-reliability-calls` calls (default 100, 0 turns it off) cycle
  through the tool-bearing cases at temperature 0.7, each with its own seed, so the
  figure is variance and not one draw. `parse_failure_rate` counts arguments that are
  not a JSON object and calls printed into the reply text (`<tool_call>`,
  `[TOOL_CALLS]`, a `{"name", "arguments"}` object); `wrong_tool_rate` counts a
  different, unoffered or missing tool where one was expected;
  `schema_violation_rate` counts arguments that break the tool's own schema. A
  parse-failure rate above the set's `tool_parse_bar` (default 0.02) fails the verdict
  whatever the quality, and the verdict's criterion says why. The other two rates are
  recorded for the reader and do not fail a run alone. The twin names the engine and,
  when the request carries `chat_template`, the chat template.
- **Speed.** A set or request may carry `speed_criterion: {decode_tok_s_min_ratio: 0.5}`
  (candidate over incumbent). The incumbent's perf leg then runs too, and a quality
  pass that decodes slower than that ratio is labelled `tradeoff`: verdict
  `inconclusive`, never counted toward a promotion, never a reset. It is for a person
  to weigh. Every verdict from this runner carries a one-line `summary`, for example
  `Better on quality (+0.12 pass rate), 4.3x slower decode, tool parse 0.0%`.

Every new field is optional and, when present, checked: a malformed `summary`,
`speed`, `speed_criterion` or `tool_reliability` in a verdict, or a bad
`tool_parse_bar` or `speed_criterion` in a set, is refused; older verdicts read as before.

## Evidence pull requests

The PR opener has a third kind besides admit and promote. `python -m
app.pr_opener evidence CONFIG.yaml DIR [--apply]` takes a directory laid out like
the repo (`evals/results/...`, `evals/verdicts/...`) and opens one pull request
that **adds** those files. It is deliberately narrow:

- it only adds: a file that already exists with different contents is refused
  (identical contents are skipped), and every file is created with a `PUT` that
  carries no `sha`, so an existing path cannot be overwritten even if it appeared
  after the plan was made;
- every path must be a plain relative path under `evals/` ending `.json` or
  `.md`; anything else, including `..`, an absolute path, and the values file, is
  refused, and so is a symlink in the directory;
- a file over 1 MiB, more than 200 files, or more than 8 MiB in total is refused;
- a verdict must be named `<run_id>.json`, must use the hashed `results` form, and
  every twin it cites must be in the same PR or already in the repo with that
  hash; a twin must sit at the path its own fields give it;
- it never reads or writes `site/values/models.yaml`, and it does not wait on or
  block an admit or promote PR: they touch different files, so the one-PR-at-a-time
  lane belongs to the values file alone.

Without `--apply` it prints what it would open and writes nothing.

## Shipped eval sets

The UI image carries two public, synthetic sets under `tockmox-ui/app/evalsets/<class>/<version>/`, each a
directory of `set.yaml` and `cases.jsonl` in the `eval-set/1` format. `large/v1` is a general-purpose bar for a
large local model: 13 verbatim-copy cases (numbers, curly quotes, tabs, indentation, backslashes), 10 JSON
extractions checked against a schema with the expected values pinned, 12 word problems graded on a final
`Answer: <number>` line, 8 format-constraint cases and 5 short reasoning cases. `agent/v1` has 48 cases against 17
home and office tool schemas: 36 must make exactly one call to the right tool with the right arguments, and 12 must
be answered without a tool. Both have 48 cases (so neither is a screening set), a bar of 0.85, a margin and
minimum effect of 0.05, and one epoch, and every passage and tool is written for the set. A set's identity is the
hash of its two files, so editing a case is a new version: copy the directory to `v2`, never change `v1` after a
verdict names it. The tests (`tests/test_shipped_evalsets.py`) hold each set to the known-bad control and to
hand-written right and wrong replies, so a grader loosened by mistake turns the suite red. A site adds its own
sets beside these; keep them `public` or `internal`, since the runner refuses a set classified above `internal`.

## Why a second gateway

Keeping candidates in the one gateway behind an access group fails open. Measured
on LiteLLM 1.100.3:

- a virtual key with **no** model list, or an **empty** one, can call every
  model the gateway has, including one in an access group it was never given;
- `litellm_settings.default_key_generate_params` applies only when a key is
  minted, so keys made before it stay open, and setting a key's list back to
  empty later reopens it;
- tags do not fence a model from a key either.

What held for every key, the master key included, was the candidate not being in
the production gateway at all. So it is not: a candidate is served by a second,
small LiteLLM, and network policy decides who reaches that one.

## What is not certified here

The Recommend list and the fit figures narrow the field. They do not certify
anything.

- A shortlist is not a quality ranking. Fit and predicted speed say whether a
  model could run on the node and roughly how fast, not whether it is good at your
  work. That is what the evaluation measures, and it is the only thing that moves
  an alias.
- A predicted speed is a prior from memory bandwidth, not a benchmark, and a fit
  is a plan from file sizes and a config file, not a measurement. Where a figure is
  an estimate, the page says so.
- Public benchmark figures and model-card results are self-reported hints.
- The known-issue list is a short, editable set of reports, not a safety review. An
  empty flag column is not a clean bill.
- A licence check compares one id to an allow list. It is not legal advice; a
  site exception records a decision a person made.
- The watcher reads Hugging Face as it is at that moment. A model card or a config
  can change; the pinned revision is what is read, and what a node must pull.

## What it does not do

The chart does not update models, pull weights onto nodes, or run evaluations;
it counts their results only through the UI and the PR opener. Tockmox does not
pick your models: it proposes candidates, and makes the evaluation and the change
easy to review. It renders the gateways your values describe, and refuses
the configurations listed on the [inference nodes](inference-nodes.md) page.

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.0 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
