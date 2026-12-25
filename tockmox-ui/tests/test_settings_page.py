# SPDX-License-Identifier: Apache-2.0
"""Platform > Settings: the settings catalog, the page that lists it, and the checks behind a Save from it.

  catalog   one file in the image names every key the console may change (the eight capability switches in this
            release); its loader refuses an entry it does not understand, and it agrees with the capability kinds
  gate      tools/check-settings-catalog.py passes on the tree and goes red on an experimental key, a key its layer's
            schema does not have, a type the console cannot validate, and a name that reads like a credential
  state     the service reads where each key is set (the default, the file every layer reads, or a layer's own file,
            which is Managed in git), the open changes that touch it, and the last Save of it
  proposal  a Save is refused, with nothing opened, while another open change touches the same key
  page      every catalog key by section, with its value and where it was set; Turn on and Turn off open the same
            Save panel and come back here; a row managed in git has no switch; /capabilities, the old address, leads here
  external  on a site whose forge is not the built-in one, the page is read-only and says where to change it

Run from tockmox-ui/: python -m pytest tests/test_settings_page.py
"""
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app import capabilities as capmod  # noqa: E402
from app import settings as st  # noqa: E402
from tests import test_actions as base  # noqa: E402
from tests import test_changes as tc  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "tools" / "check-settings-catalog.py"
GLOBAL = "site/values/global.yaml"
GLOBAL_TEXT = ("global:\n  siteForge: built-in\ncapabilities:\n  hardwareTelemetry:\n    enabled: false\n"
               "  dataProtection:\n    enabled: true\n")
HEAD = "a" * 40


def forge(**files):
    fg = tc.Forge()
    fg.files["main"][GLOBAL] = GLOBAL_TEXT
    fg.files["main"].update(files)
    return fg


def proposal(fg, n=9, text=GLOBAL_TEXT.replace("hardwareTelemetry:\n    enabled: false",
                                                "hardwareTelemetry:\n    enabled: true"),
             branch="watch/telemetry", title="Turn on hardware telemetry for the new nodes"):
    """An open change from someone else whose head sets the file every layer reads."""
    fg.files[HEAD] = {GLOBAL: text}
    fg.pulls[n] = {"number": n, "title": title, "state": "open", "merged": False,
                   "body": "From an agent.\n\nTockmox-Origin: model-watcher", "user": {"login": "tockmox-change-bot"},
                   "head": {"sha": HEAD, "ref": branch}, "base": {"ref": "main"}, "mergeable": True,
                   "created_at": "2026-12-20T15:00:00Z", "updated_at": "2026-12-20T15:00:00Z",
                   "diff": f"diff --git a/{GLOBAL} b/{GLOBAL}\n-    enabled: false\n+    enabled: true\n"}
    return n


# ---------------------------------------------------------------- catalog

def test_the_catalog_is_the_eight_capability_switches_in_the_file_every_layer_reads():
    keys = [e.key for e in st.CATALOG]
    assert keys == [f"capabilities.{c}.enabled" for c in act.CAPABILITIES]
    assert all(e.file == "global" and e.page == "capabilities" and e.section == "Capabilities" for e in st.CATALOG)
    assert all(e.since == "0.9.0" and e.risk in ("low", "medium") for e in st.CATALOG)
    names = {c.key: c.name for c in capmod.CATALOG}
    assert {e.key.split(".")[1]: e.label for e in st.CATALOG} == names, "one name per capability, on every page"


def test_the_catalogs_never_is_what_the_console_never_turns_off():
    never = {e.key.split(".")[1] for e in st.CATALOG if False in e.never}
    assert never == set(act.NEVER_OFF_FROM_THE_CONSOLE)


@pytest.mark.parametrize("text,why", [
    ("- key: a.b\n  file: global\n", "missing"),
    ("- {key: capabilities.x.enabled, file: nowhere, layers: [all], page: capabilities, section: S, label: L, "
     "says: s, effect: e, risk: low, since: 0.9.0}\n", "file"),
    ("- {key: capabilities.x.enabled, file: global, layers: [all], page: capabilities, section: S, label: L, "
     "says: s, effect: e, risk: high, since: 0.9.0}\n", "risk"),
    ("- {key: capabilities.x.enabled, file: global, layers: [all], page: capabilities, section: S, label: L, "
     "says: s, effect: e, risk: low, since: 0.9.0, colour: red}\n", "unknown"),
    ("- {key: capabilities.x.enabled, file: global, layers: [all], page: capabilities, section: S, label: L, "
     "says: s, effect: e, risk: low, since: 0.9.0}\n"
     "- {key: capabilities.x.enabled, file: global, layers: [all], page: capabilities, section: S, label: L, "
     "says: s, effect: e, risk: low, since: 0.9.0}\n", "twice"),
    ("- {key: 'capabilities..enabled', file: global, layers: [all], page: capabilities, section: S, label: L, "
     "says: s, effect: e, risk: low, since: 0.9.0}\n", "key"),
])
def test_the_loader_refuses_an_entry_it_does_not_understand(tmp_path, text, why):
    p = tmp_path / "c.yaml"
    p.write_text(text)
    with pytest.raises(ValueError, match=why):
        st.load(p)


def test_saveable_refuses_a_key_outside_the_catalog_and_a_value_in_never():
    st.saveable("capabilities.hardwareTelemetry.enabled", True)
    with pytest.raises(act.Refused, match="not one the console changes"):
        st.saveable("tockmoxUi.config.features.platform.enabled", True)
    with pytest.raises(act.Refused, match="never set to false from the console"):
        st.saveable("capabilities.identity.enabled", False)
    with pytest.raises(act.Refused, match="true or false"):
        st.saveable("capabilities.hardwareTelemetry.enabled", "true")


# ---------------------------------------------------------------- the gate

def gate(*args):
    return subprocess.run([sys.executable, str(GATE), *args], capture_output=True, text=True, cwd=ROOT, timeout=60)


def test_the_gate_passes_on_the_tree():
    r = gate()
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_gate_goes_red_on_every_planted_fault():
    r = gate("--selftest")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "experimental" in r.stdout and "credential" in r.stdout and "not in" in r.stdout and "type" in r.stdout


# ---------------------------------------------------------------- state, from the service

def test_state_says_where_each_key_is_set(tmp_path):
    fg = forge(**{"site/values/policy.yaml": "capabilities:\n  networkPolicy:\n    enabled: false\n"})
    s, _, _ = tc.service(tmp_path, fg)
    rows = s.settings_state()["rows"]
    ht = rows["capabilities.hardwareTelemetry.enabled"]
    assert (ht["value"], ht["where"], ht["file"]) == (False, "file", GLOBAL)
    assert rows["capabilities.aiPlane.enabled"]["where"] == "default" and rows["capabilities.aiPlane.enabled"]["value"] is None
    np_ = rows["capabilities.networkPolicy.enabled"]
    assert np_["where"] == "managed" and np_["managed"] == ["site/values/policy.yaml"]
    assert all(r["proposals"] == [] for r in rows.values())


def test_state_names_an_open_change_that_touches_a_key(tmp_path):
    fg = forge()
    proposal(fg)
    s, _, _ = tc.service(tmp_path, fg)
    rows = s.settings_state()["rows"]
    assert [p["number"] for p in rows["capabilities.hardwareTelemetry.enabled"]["proposals"]] == [9]
    assert rows["capabilities.dataProtection.enabled"]["proposals"] == [], "it sets that key as main does"


def test_state_names_the_last_save_of_a_key(tmp_path):
    fg = forge()
    s, _, _ = tc.service(tmp_path, fg)
    it = act.intent("set-capability", {"capability": "hardwareTelemetry", "enabled": True}, {}, "a")
    code, out = tc.go(s, fg, it)
    assert code == 200, out
    row = s.settings_state()["rows"]["capabilities.hardwareTelemetry.enabled"]
    assert row["saved"] and row["saved"]["by"] == "Jeff" and row["saved"]["number"] == max(fg.pulls)


# ---------------------------------------------------------------- proposal open: check 5

def test_a_save_is_refused_while_another_open_change_touches_the_key(tmp_path):
    fg = forge()
    proposal(fg)
    s, fg, _ = tc.service(tmp_path, fg)
    it = act.intent("set-capability", {"capability": "hardwareTelemetry", "enabled": True}, {}, "a")
    code, out = tc.go(s, fg, it)
    assert code == 403 and "#9" in out["reason"] and "Platform > Changes" in out["reason"], out
    assert fg.opened == [] and fg.contents_posts == [] and fg.merges == []


def test_an_open_change_to_another_key_does_not_stop_a_save(tmp_path):
    fg = forge()
    proposal(fg)
    s, fg, _ = tc.service(tmp_path, fg)
    it = act.intent("set-capability", {"capability": "aiPlane", "enabled": False}, {}, "a")
    code, out = tc.go(s, fg, it)
    assert code == 200 and out["result"] == "done", out


def test_a_save_outside_the_catalog_is_refused_by_the_service_too(tmp_path, monkeypatch):
    monkeypatch.setattr(st, "CATALOG", tuple(e for e in st.CATALOG if e.key != "capabilities.hardwareTelemetry.enabled"))
    s, fg, _ = tc.service(tmp_path, forge())
    it = act.intent("set-capability", {"capability": "hardwareTelemetry", "enabled": True}, {}, "a")
    code, out = tc.go(s, fg, it)
    assert code == 403 and "not one the console changes" in out["reason"], out
    assert fg.opened == [] and fg.merges == []


# ---------------------------------------------------------------- the page

def page(tmp_path, fg=None, on=True, groups=("tockmox-admins",)):
    fg = fg or forge()
    a = tc.actions_on(tmp_path) if on else None
    c, csrf, idp, am, kube, sent = base.console(
        tmp_path, actions=a, forge=fg.handler, groups=groups,
        extra={"capabilities": {"identity": True, "dataProtection": True, "networkPolicy": True, "aiPlane": True,
                                "hardwareTelemetry": False}})
    return c, fg


def test_the_page_lists_every_catalog_key_with_its_value_and_where_it_was_set(tmp_path):
    c, fg = page(tmp_path, forge(**{"site/values/policy.yaml": "capabilities:\n  networkPolicy:\n    enabled: false\n"}))
    r = c.get("/platform/settings")
    assert r.status_code == 200, r.text[:500]
    t = r.text
    for e in st.CATALOG:
        assert e.label in t and e.key in t
    assert "Default" in t and "Set by hand" in t and "site/values/policy.yaml" in t
    assert ("kind=set-capability&amp;capability=hardwareTelemetry&amp;enabled=true"
            in t)
    assert "capability=networkPolicy&amp;enabled" not in t, "a row managed in git has no switch"
    assert "capability=identity&amp;enabled=false" not in t
    assert 'href="/platform/settings"' in t, "on the rail"
    assert fg.opened == []


def test_an_open_proposal_shows_on_its_row_and_holds_the_switch(tmp_path):
    fg = forge()
    proposal(fg)
    c, _ = page(tmp_path, fg)
    t = c.get("/platform/settings").text
    assert "#9" in t and 'href="/platform/changes"' in t
    assert "capability=hardwareTelemetry&amp;enabled" not in t


def test_the_save_panel_from_settings_comes_back_to_settings(tmp_path):
    c, _ = page(tmp_path)
    r = c.get("/actions/confirm?kind=set-capability&capability=hardwareTelemetry&enabled=true&back=/platform/settings")
    assert r.status_code == 200 and 'href="/platform/settings"' in r.text


def test_a_member_who_is_not_an_administrator_gets_no_page(tmp_path):
    c, _ = page(tmp_path, groups=("tockmox-users",))
    assert c.get("/platform/settings").status_code == 403


def test_on_another_forge_the_page_is_read_only_and_says_where_to_change_it(tmp_path):
    c, fg = page(tmp_path, on=False)
    r = c.get("/platform/settings")
    assert r.status_code == 200, r.text[:500]
    t = r.text
    assert "set-capability" not in t
    assert "the site's files on your Git server" in t and "built-in forge" not in t
    assert "Hardware telemetry" in t


def test_the_old_address_leads_to_settings_and_keeps_its_query(tmp_path):
    c, _ = page(tmp_path)
    r = c.get("/capabilities?a=b", follow_redirects=False)
    assert r.status_code == 308 and r.headers["location"] == "/platform/settings?a=b"
    r = c.get("/actions/confirm?kind=set-capability&capability=hardwareTelemetry&enabled=true&back=/capabilities")
    assert r.status_code == 200, "an old link's way back still works, through the redirect"


def test_one_page_has_the_switches_what_runs_who_changed_a_row_and_the_console_features(tmp_path):
    c, fg = page(tmp_path)
    t = c.get("/platform/settings").text
    assert "<h1>Settings</h1>" in t and "<title>Settings" in t and "<h1>Capabilities</h1>" not in t
    for x in ("Set to", "Deployed", "Turn on", "Console features", "Show where these are set"):
        assert x in t, x


def test_when_the_service_does_not_answer_the_page_shows_what_it_knows_and_offers_no_switch(tmp_path):
    c, _ = page(tmp_path)
    s = c.app.state.settings_state
    c.app.state.settings_state = lambda: dict(s(), rows={}, paused=True)
    t = c.get("/platform/settings").text
    assert "Changes paused" in t and "Single sign-on" in t and "kind=set-" not in t
