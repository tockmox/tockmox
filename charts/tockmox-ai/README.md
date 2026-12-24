<!-- tockmox:banner:begin -->
<div align="center">

<img src="../../docs/assets/tockmox-lockup-horizontal-steel.svg" alt="Tockmox" width="320">

<em>Magic is just well-documented engineering</em>

</div>

---
<!-- tockmox:banner:end -->

# tockmox-ai

**Sync wave 5** · Implemented

The local AI plane.

Contains: Open WebUI (with its Redis), reachable at `chat.<internalDomain>`,
pointed at the model gateway below. No cloud backend by default, enforced in CI.

Also contains, **on by default since 0.8.0**: the LiteLLM model gateway at
`llm.<internalDomain>`, backed by a CloudNativePG `Cluster` this chart renders.
It follows `capabilities.aiPlane` while `apps.litellm.enabled` is unset. It needs
two Secrets, `tockmox-litellm` (the master key) and `tockmox-litellm-db` (the
database login), and `tools/mint-secrets.sh` makes both by default. Its model list
ships empty, so chat has no model until you name one.
[The AI plane](../../docs/usage/ai-plane.md#point-the-console-at-the-gateway)
says how to run without the gateway: that takes `apps.litellm.enabled: false` and
one more setting. Planned: a RAG index.

Deliberately thin and independently adoptable ... someone who wants a local AI
plane and already has a platform should be able to take this layer alone. No
release test runs it that way, and it still needs parts that other layers normally
bring, such as the CloudNativePG operator. See
[the AI plane](../../docs/usage/ai-plane.md).

![The Open WebUI console this layer deploys, on a fresh install after signing in through Tockmox SSO, with a model named local-chat selected from the gateway and no conversation started yet](../../docs/assets/getting-started/chat-home.jpg)

![The LiteLLM admin panel at llm.<internalDomain>/ui on a fresh install, showing the Virtual Keys page with no keys issued yet ... the gateway is up and nothing has been granted access to it](../../docs/assets/getting-started/litellm-admin.jpg)

## Values

Globals are documented once in
[docs/administration/configuration.md](../../docs/administration/configuration.md).
This chart's own values are in `values.yaml`, and `values.schema.json`
rejects bad input at lint and at sync.

## Installing on its own

Every layer is an independent Argo Application, so you can take this one alone:

```bash
# once per clone: register chart repos and fetch dependencies
./tools/helm-deps.sh

helm template t charts/tockmox-ai \
  -f your-site/site/values/global.yaml \
  -f your-site/site/values/ai.yaml
```
