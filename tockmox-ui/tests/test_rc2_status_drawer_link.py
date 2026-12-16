"""Status: a part's link opens the page at that part's drawer and moves focus to it; an automatic layer part reads
as a plain name (AI layer, Platform layer), on Status and in Home's chips, never as its application name.
Run from tockmox-ui/: python -m pytest tests/test_rc2_status_drawer_link.py"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import stack  # noqa: E402
from tests.test_stack import ALL, adm, layer, place, readings, world  # noqa: E402,F401


def _degraded_apps():
    return [layer(x, health="Degraded") if x in ("ai", "platform") else layer(x) for x in ALL]


def test_a_part_link_ends_at_the_drawer_heading(tmp_path, world):
    t = adm(tmp_path, world).get("/status/site-forgejo").text
    links = re.findall(r'<a class="part [^"]*" href="([^"]*)"', t)
    assert "/status/site-forgejo#drawer-h" in links
    assert links and all(h.endswith("#drawer-h") for h in links)
    t = adm(tmp_path, world).get("/status/site-forgejo?only=problems").text
    assert 'href="/status/site-forgejo?only=problems#drawer-h"' in t


def test_the_drawer_takes_focus_when_the_fragment_is_followed(tmp_path, world):
    t = adm(tmp_path, world).get("/status/site-forgejo").text
    assert re.search(r'<aside class="drawer panel" aria-labelledby="drawer-h" tabindex="-1">', t)
    assert 'id="drawer-h"' in t


def test_the_automatic_layers_read_as_plain_names_on_status():
    pl = place(readings(_degraded_apps()))
    assert pl.by_id["layer-ai"].part.name == "AI layer"
    assert pl.by_id["layer-platform"].part.name == "Platform layer"
    names = {p.part.name for p in pl.all()}
    assert "tockmox-ai" not in names and "tockmox-platform" not in names


def test_the_automatic_layers_read_as_plain_names_in_the_home_chips():
    chips = stack.home(place(readings(_degraded_apps())))["chips"]
    assert sorted(c.part.name for c in chips) == ["AI layer", "Platform layer"]


def test_another_automatic_layer_keeps_a_plain_layer_form():
    pl = place(readings([layer(x, health="Degraded") if x == "crds" else layer(x) for x in ALL]))
    assert not any(p.part.name.startswith("tockmox-") for p in pl.all())
