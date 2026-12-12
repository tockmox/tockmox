# SPDX-License-Identifier: Apache-2.0
"""The console's gateway route list comes from the chart.

The console reads its gateway routes from inferenceNodes.gateway.modelList (app/config.py) and nothing else, and the
frontier and budget views read that list. The chart builds the gateway's own model_list from
litellm.proxy_config.model_list and the routes derived from inferenceNodes, so with no modelList written the console
saw none of them. These tests render the chart (helm template, as tests/identity-open-applications does) and hold:

  filled     hosted routes written in litellm.proxy_config.model_list reach the console's ConfigMap
  derived    so do the routes derived from inferenceNodes, and the same list is the gateway's own
  explicit   a modelList written in values wins, untouched
  unchanged  the gateway's ConfigMap carries the same model_list it did before the console was given a copy

Run from the repo root: python3 -m pytest tockmox-ui/tests/test_chart_gateway_model_list.py
"""
import os
import shutil
import subprocess
import tempfile

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHART = os.path.join(ROOT, "charts", "tockmox-ai")
NS = "tockmox-ai"

if shutil.which("helm") is None:
    pytest.skip("helm is not on PATH", allow_module_level=True)

HOSTED = [
    {"model_name": "hosted-chat",
     "litellm_params": {"model": "anthropic/example-model-8", "api_key": "os.environ/EXAMPLE_ANTHROPIC_KEY", "tags": ["open"]}},
    {"model_name": "hosted-fast",
     "litellm_params": {"model": "openai/example-mini", "api_key": "os.environ/EXAMPLE_OPENAI_KEY", "tags": ["open"]}},
]
BASE = {"global": {"internalDomain": "int.example.com", "lanCIDR": "192.0.2.0/24"},
        "tockmoxUi": {"enabled": True, "image": "registry.example/tockmox-ui:check",
                      "config": {"oidc": {"issuer": "https://auth.int.example.com/application/o/tockmox-ui"}}}}
HOSTED_ONLY = {"litellm": {"proxy_config": {"model_list": HOSTED}}}
NODES_VALUES = os.path.join(ROOT, "ci", "values-inference-nodes.yaml")


def render(*overlays, files=()):
    with tempfile.TemporaryDirectory() as d:
        args = ["helm", "template", "tockmox-ai", CHART, "--namespace", NS, "-f", os.path.join(ROOT, "ci", "values.yaml")]
        for f in files:
            args += ["-f", f]
        for i, o in enumerate((BASE,) + overlays):
            p = os.path.join(d, f"o{i}.yaml")
            with open(p, "w") as fh:
                yaml.safe_dump(o, fh)
            args += ["-f", p]
        r = subprocess.run(args, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return [x for x in yaml.safe_load_all(r.stdout) if x]


def config_map(docs, name):
    cm = next(x for x in docs if x["kind"] == "ConfigMap" and x["metadata"]["name"] == name)
    return yaml.safe_load(cm["data"]["config.yaml"])


def console_list(docs):
    return (config_map(docs, "tockmox-ui").get("inferenceNodes", {}).get("gateway") or {}).get("modelList")


def test_hosted_routes_in_the_gateway_config_reach_the_console():
    assert console_list(render(HOSTED_ONLY)) == HOSTED


def test_a_modelList_written_in_values_wins():
    mine = [{"model_name": "mine", "litellm_params": {"model": "openai/x"}}]
    docs = render(HOSTED_ONLY, {"inferenceNodes": {"gateway": {"modelList": mine}}})
    assert console_list(docs) == mine


def test_an_explicit_empty_modelList_is_kept():
    docs = render(HOSTED_ONLY, {"inferenceNodes": {"gateway": {"modelList": []}}})
    assert not console_list(docs)


def test_the_gateway_config_and_the_console_carry_the_same_list():
    docs = render(files=[NODES_VALUES])
    gw = config_map(docs, "tockmox-litellm-config")["model_list"]
    names = [m["model_name"] for m in gw]
    assert names[0] == "hosted-chat"                    # the hand-written entry first, then the derived routes
    assert "local-chat" in names and "big-chat" in names
    assert "local-chat-next" not in names               # a candidate never reaches the production gateway
    assert console_list(docs) == gw


def test_the_gateway_config_is_the_hand_list_then_the_derived_routes_and_no_more():
    docs = render(files=[NODES_VALUES])
    gw = config_map(docs, "tockmox-litellm-config")["model_list"]
    values = yaml.safe_load(open(NODES_VALUES))
    hand = values["litellm"]["proxy_config"]["model_list"]
    assert gw[:len(hand)] == hand
    assert [m["model_name"] for m in gw[len(hand):]] == [
        r["alias"] for r in values["inferenceNodes"]["routes"] if not r["alias"].endswith("-next")]
    for m in gw[len(hand):]:
        assert set(m) == {"model_name", "litellm_params", "model_info"}


def test_with_no_routes_at_all_the_console_config_gains_no_list():
    assert console_list(render()) is None
