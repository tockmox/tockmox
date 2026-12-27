# SPDX-License-Identifier: Apache-2.0
"""rc2 console: a node over its memory says so, and Nodes and Status lead with their content, not the trend cards."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from _ainode_helpers import make_app, mac  # noqa: E402
from tests.test_charts import world as world  # noqa: E402,F401
from tests.test_status_api import make_client  # noqa: E402

TRENDS = '<section class="trends"'


def route(size):
    return {"alias": "big", "model": "example/Big-4bit", "node": "studio", "endpoint": "mlx-lm-8080", "sizeGiB": size}


def nodes_page(tmp_path, memory, size):
    c = make_app(tmp_path, {"nodes": [mac("studio", memory=memory)], "routes": [route(size)]})
    return c.get("/nodes").text


def test_a_node_whose_routes_need_more_than_its_usable_memory_warns(tmp_path):
    t = nodes_page(tmp_path, 16, 20)          # 16 GiB x 0.75 usable = 12; the route needs 20
    card = t.split('class="node-card"', 1)[1].split("</li>", 1)[0]
    assert "Over memory" in card
    badge = card.split("Over memory", 1)[0].rsplit('<span class="badge', 1)[1]
    assert badge.startswith(' st-warning')


def test_a_node_that_fits_shows_no_over_memory_badge(tmp_path):
    t = nodes_page(tmp_path, 64, 10)
    assert "node-card" in t and "Over memory" not in t


def test_nodes_lists_the_nodes_before_the_trend_cards(tmp_path, world):  # noqa: F811
    c = make_client(tmp_path, world, groups=["tockmox-admins"])
    t = c.get("/nodes").text
    assert TRENDS in t
    assert t.index("No inference nodes are recorded yet") < t.index(TRENDS)


def test_nodes_with_rows_list_them_before_the_trend_cards(tmp_path):
    t = nodes_page(tmp_path, 64, 10)
    assert "node-card" in t and TRENDS not in t.split("node-card", 1)[0]


def test_status_shows_the_stack_before_the_trend_cards(tmp_path, world):  # noqa: F811
    t = make_client(tmp_path, world, groups=["tockmox-admins"]).get("/status").text
    assert TRENDS in t
    assert t.index('class="stack-wrap') < t.index(TRENDS)


# ------------------------------------------------------------ Models with nothing in it

def models_page(tmp_path, world, **nodes):
    """/models with no Prometheus answer for the gateway's panels; nodes: more keys of the console's config."""
    return make_client(tmp_path, world, groups=["tockmox-admins"], tweak=lambda d: d.update(nodes)).get("/models").text


def test_models_with_no_model_opens_with_what_to_do_and_no_unknown_boxes(tmp_path):
    from tests.test_status_api import World
    w = World()
    w.handler = silent(w.handler)
    t = models_page(tmp_path, w)
    assert "No models yet." in t and ">Add your first one</a>" in t and 'href="/nodes/add"' in t
    assert TRENDS not in t and 'class="mascot' not in t
    assert t.index("No models yet.") < t.index("Local models")
    assert "works without a node" not in t


def test_a_model_the_gateway_routes_is_a_model_and_its_unread_panels_stay(tmp_path):
    from tests.test_status_api import World
    w = World()
    w.handler = silent(w.handler)
    t = models_page(tmp_path, w, inferenceNodes={"gateway": {"modelList": [{"model_name": "local-chat", "litellm_params": {
        "model": "openai/example", "api_base": "http://192.0.2.10:8080/v1"}}]}})
    assert "No models yet." not in t and TRENDS in t and "Unknown" in t
    assert "A model named by hand in <code>ai.yaml</code> works without a node, and is not listed here." in t


def silent(handler):
    """Prometheus answers nothing to a range query, as before the first call through the gateway."""
    import httpx

    def h(which):
        def answer(req):
            if which == "prometheus" and req.url.path.endswith("query_range"):
                return httpx.Response(200, json={"status": "success", "data": {"resultType": "matrix", "result": []}})
            return handler(which)(req)
        return answer
    return h
