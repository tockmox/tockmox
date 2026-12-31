---
okf_version: "0.2"
type: HowTo
title: "Trace each model request"
description: "Connect a tracing tool of your own to the model gateway, to see each step of a request, its time, its tokens and its cost, without the text of your chats."
tags: [tracing, observability, models, gateway, opentelemetry, privacy, cost]
status: draft
generated:
  by: hand
  at: 2026-12-25
tockmox:
  classification: public
  audience: [operator]
---

# Trace each model request

A trace shows what happened to one request: each step, how long it took, how many tokens it used and what it cost. The model gateway can send traces to a tool that you run.

**Tockmox does not include a tracing tool.** You bring one. This page connects it.

**Do you only want totals?** You need no tracing. The **Budget** page in the Tockmox console counts requests per model.

## Before you begin

| What you need | Notes |
|---|---|
| A tracing tool that accepts **OpenTelemetry traces over HTTP** (OTLP) | Run it on your cluster, in a namespace of its own. [Adding an application](../administration/adding-an-application.md) shows how |
| The name of its Service, its namespace and its port for OTLP over HTTP | The usual port is `4318`. Its documentation says |
| The model gateway, turned on | It is on by default |

## What a trace contains

**With the settings on this page, a trace does not hold the text of your questions or the answers.** It still says a lot about people:

| Always in a trace | Never, with these settings |
|---|---|
| The model, the time of each step, the tokens and the cost | Your question |
| The name of the key, and the user name or email address if the application sends one | The answer |
| The network address and the program that asked | The instructions that the application adds |
| Small traces with no question in them, such as when an application asks for the list of models | The gateway's main key |

**One exception: a request that fails.** The trace then holds the error message of the model server. Some servers repeat a part of the question in it.

So keep the tool on your own cluster, and choose who can open it.

## 1. Let the gateway reach the tool

The gateway's network rules block your tool until you allow it. In `site/values/policy.yaml`, add an entry with your namespace and port:

```yaml
# site/values/policy.yaml
aiEgress:
  litellm:
    extraEgress:
      - to:
          - namespaceSelector:
              matchLabels:
                kubernetes.io/metadata.name: YOUR_TRACING_NAMESPACE
        ports: [{protocol: TCP, port: 4318}]
```

- **Is there an `extraEgress:` already?** Add the entry to that list. It is also the way to your model server.
- **The port is the one that the program listens on.** The port of its Service can be another number.
- If your tool's namespace blocks incoming traffic, allow the gateway there too.

## 2. Turn on the traces

In `site/values/ai.yaml`, add these to the `litellm:` part. If there is one already, do not make a second:

```yaml
# site/values/ai.yaml
litellm:
  envVars:
    OTEL_EXPORTER_OTLP_PROTOCOL: otlp_http
    OTEL_EXPORTER_OTLP_ENDPOINT: http://YOUR_SERVICE.YOUR_TRACING_NAMESPACE.svc:4318
  proxy_config:
    litellm_settings:
      turn_off_message_logging: true    # keep the text of chats out
      callbacks: [otel]
```

**Is there a `callbacks:` list already?** Add `otel` to it. A second list replaces the first.

**Does your tool want a key?** Do not write it here, because this file goes into Git. [Encrypt a Secret](../administration/secrets.md#sealing-one) in the namespace `tockmox-ai`, with an entry named `OTEL_EXPORTER_OTLP_HEADERS`. Its value has the form `Authorization=Bearer YOUR_KEY`. Then add the Secret's name under `litellm:`, in the list `environmentSecrets`.

Both changes go into your site repository: see [change a setting after the installation](../administration/changing-your-site.md).

## 3. Check it

1. Ask one question in chat.
2. Open your tool, and look for the service `litellm`.
3. Open the newest trace for `/v1/chat/completions`.

**Success condition:** the trace names your model and its tokens, and **you cannot find your question in it**. Look for a word from your question to be sure.

| What you see | Why | What to do |
|---|---|---|
| No service `litellm` | The gateway cannot reach the tool | Check the namespace and the port in step 1 |
| Only small traces, none for `/v1/chat/completions` | No question has reached the gateway yet | Ask a question in chat |
| The cost is 0 | The gateway knows no price for that model | That is right for a model on your own hardware. Otherwise add `input_cost_per_token` and `output_cost_per_token` to the model's `litellm_params` |

## If you want the text too

Tockmox refuses the settings if text would go to the tool, unless you say that you trust it. Replace the line `turn_off_message_logging: true` with `false`, and add this:

```yaml
# site/values/ai.yaml
modelGateway:
  contentLogging:
    acknowledged: true
    reason: "our own tool, in our cluster"
```

The reason cannot be empty. **Everybody who can open the tool can then read everybody's chats.** Tell the people who use yours.

## How Tockmox protects the text

- The check covers five names in the gateway's settings: `otel`, `langfuse`, `langfuse_otel`, `arize` and `arize_phoenix`. **Other names are not checked.**
- The check looks at the text, and not at the place. By default the gateway may open any secure address on the internet, so Tockmox does not stop you from naming a tool outside your network. To close that way, [allow only local models](what-leaves-my-network.md#allow-only-local-models).

## Turn it off

Remove `otel` from `callbacks:`, and the entry from `extraEgress:`. The traces that your tool already has stay there.

## What is not certified here

- **Followed once, on 2026-12-27, on a single-node test cluster,** with Jaeger 1.76.0 and a stand-in model. A question asked in chat reached Jaeger with its model and its tokens, and without its text. Turning the text on through the site's settings, a tool that wants a key, and turning the traces off were not run there.
- The contents of a trace were measured on 2026-12-25, on one computer, with LiteLLM 1.108.33, a stand-in model and a stand-in receiver. The question, the answer and the application's instructions were absent with the setting on, and present with it off.
- The values on this page were rendered with the charts. Jaeger is the only tracing tool that was tested.

## Next

- [The AI plane](ai-plane.md)
- [What leaves my network?](what-leaves-my-network.md)

<!-- tockmox:footer:begin -->

---

<sub>Tockmox v0.9.2 &middot; &copy; 2026 Tockmox LLC &middot; code Apache-2.0, docs CC BY 4.0 &middot; Tockmox is a trademark</sub>
<!-- tockmox:footer:end -->
