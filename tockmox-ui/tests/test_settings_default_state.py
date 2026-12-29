# SPDX-License-Identifier: Apache-2.0
"""Platform > Settings on a new site: the installer sets no capability, so each is at the chart's default. The page must
show what the chart does and offer the opposite, never "Not stated" with Turn on for something already on.

Run from tockmox-ui/: python -m pytest tests/test_settings_default_state.py
"""
import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import settings as st  # noqa: E402
from app.capabilities import CATALOG as CAPS  # noqa: E402
from tests import test_settings_page as tp  # noqa: E402


def test_a_capability_no_file_sets_shows_what_the_chart_does_and_offers_the_opposite():
    state = {e.key: {"value": None, "where": "default"} for e in st.CATALOG}
    configured = {e.capability: e.capability != "hardwareTelemetry" for e in st.CATALOG}
    rows = {r["capability"]: r for sec in st.rows(state, configured, True) for r in sec["rows"]}
    assert (rows["aiPlane"]["value"], rows["aiPlane"]["next"], rows["aiPlane"]["switch"]) == (True, False, True)
    assert (rows["hardwareTelemetry"]["value"], rows["hardwareTelemetry"]["next"]) == (False, True)
    assert rows["identity"]["value"] is True and rows["identity"]["switch"] is False, "never turned off from here"
    assert {r["where"] for r in rows.values()} == {"default"}


def test_a_value_a_file_sets_wins_over_what_the_chart_resolved():
    state = {e.key: {"value": False, "where": "file"} for e in st.CATALOG}
    rows = [r for sec in st.rows(state, {e.capability: True for e in st.CATALOG}, True) for r in sec["rows"]]
    assert all(r["value"] is False and r["next"] is True for r in rows)


def test_the_page_offers_turn_off_for_a_capability_that_is_on_by_default(tmp_path):
    fg = tp.forge(**{tp.GLOBAL: "global:\n  siteForge: built-in\n"})
    c, _ = tp.page(tmp_path, fg)
    t = c.get("/platform/settings").text
    assert "capability=aiPlane&amp;enabled=false" in t and "capability=aiPlane&amp;enabled=true" not in t


@pytest.mark.parametrize("cap", ["hardwareTelemetry", "workflowAutomation"])
def test_a_change_taken_back_to_the_default_shows_at_once(tmp_path, cap):
    """A Revert takes the setting out of the file. The console still runs with what the change had set until its own layer
    is applied again; the page must not show that as the setting, or offer the switch the wrong way round."""
    default = cap != "hardwareTelemetry"
    fg = tp.forge(**{tp.GLOBAL: "global:\n  siteForge: built-in\n"})
    c, *_ = tp.base.console(tmp_path, actions=tp.tc.actions_on(tmp_path), forge=fg.handler,
                            extra={"capabilities": {cap: not default}})
    t = c.get("/platform/settings").text
    name = next(x.name for x in CAPS if x.key == cap)
    row = re.search(rf'<th scope="row" role="rowheader">{name}</th>.*?</tr>', t, re.S).group(0)
    set_to = re.sub(r"<[^>]+>", " ", re.search(r'data-label="Set to">(.*?)</td>', row, re.S).group(1)).split()
    assert set_to[0] == ("On" if default else "Off"), set_to
    assert f"capability={cap}&amp;enabled={'false' if default else 'true'}" in row


def test_the_defaults_the_page_shows_are_the_charts():
    charts = sorted((Path(__file__).resolve().parents[2] / "charts").glob("tockmox-*/values.yaml"))
    seen = [caps for f in charts if (caps := (yaml.safe_load(f.read_text()) or {}).get("capabilities"))]
    assert len(seen) > 5
    for caps in seen:
        assert {k: v["enabled"] for k, v in caps.items()} == {x.key: x.default for x in CAPS}
