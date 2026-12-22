# SPDX-License-Identifier: Apache-2.0
"""Status: a part's link opens the page at its drawer, and the automatic layers read as plain names.

  the link   each part link ends #drawer-h, and the drawer takes focus (tabindex -1)
  the names  the ai and platform layers read "AI layer" and "Platform layer" on Status and in Home's chips

Run from tockmox-ui/: python -m pytest tests/test_rc2_status_drawer_link.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import stack  # noqa: E402
from tests.test_stack import ALL, layer, place, readings  # noqa: E402
from tests.test_status_api import World, app_obj, make_client  # noqa: E402


def _world(health="Degraded"):
    w = World()
    w.apps = [app_obj(f"tockmox-{x}", path=f"charts/tockmox-{x}", health=health if x in ("ai", "platform") else "Healthy")
              for x in ALL]
    return w


def test_a_part_link_ends_at_the_drawer_and_the_drawer_takes_focus(tmp_path):
    c = make_client(tmp_path, _world(), groups=["tockmox-admins"])
    t = c.get("/status/layer-ai").text
    links = re.findall(r'<a class="part st-[a-z]+" href="([^"]+)"', t)
    assert links and all(h.endswith("#drawer-h") for h in links), links
    assert '<aside class="drawer panel" aria-labelledby="drawer-h" tabindex="-1">' in t


def test_the_part_link_keeps_the_query_before_the_fragment(tmp_path):
    c = make_client(tmp_path, _world(), groups=["tockmox-admins"])
    t = c.get("/status?only=problems").text
    assert 'href="/status/layer-ai?only=problems#drawer-h"' in t


def test_the_ai_and_platform_layers_read_as_plain_names_on_status(tmp_path):
    c = make_client(tmp_path, _world(), groups=["tockmox-admins"])
    t = c.get("/status").text
    assert '<span class="pn">AI layer</span>' in t and '<span class="pn">Platform layer</span>' in t
    assert "tockmox-ai</span>" not in t and "tockmox-platform</span>" not in t


def test_the_layers_read_as_plain_names_in_the_stack_and_in_homes_chips():
    apps = [layer(x, health="Degraded" if x in ("ai", "platform") else "Healthy") for x in ALL]
    pl = place(readings(apps))
    assert pl.by_id["layer-ai"].part.name == "AI layer"
    assert pl.by_id["layer-platform"].part.name == "Platform layer"
    names = {p.part.name for p in stack.home(pl)["chips"]}
    assert names == {"AI layer", "Platform layer"}


def test_a_layer_with_no_special_name_reads_layer_after_its_own():
    assert stack.layer_name("observability") == "Observability layer"
