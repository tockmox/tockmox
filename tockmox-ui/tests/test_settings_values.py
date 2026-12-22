# SPDX-License-Identifier: Apache-2.0
"""Platform > Settings beyond the capability switches: keys of any plain type, checked against their layer's schema.

  schema    a value its layer's schema does not take is refused with nothing written: type, enum, range, length, form
  save      one Save of a key writes only that key, in its layer's own file, and merges as the person who saved it
  needs     a setting that does nothing while another is off is refused, and its row says which to turn on
  absent    a layer the site does not install has no control, and a Save of its key creates no file
  state     the layer's own file wins over the file every layer reads, and the chart's default is shown when neither
            sets a key, a capability's included

Run from tockmox-ui/: python -m pytest tests/test_settings_values.py
"""
import base64
import dataclasses
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app import settings as st  # noqa: E402
from tests import test_changes as tc  # noqa: E402
from tests import test_settings_page as tp  # noqa: E402

GLOBAL, EXPORTERS, POLICY = tp.GLOBAL, "site/values/exporters.yaml", "site/values/policy.yaml"
EXPORTERS_TEXT = "# Overrides for the exporters layer.\nprobes:\n  consoles:\n    llm: false   # ours is elsewhere\n"
POLICY_TEXT = "# Overrides for the policy layer.\napps: {}\n"
WARN = "podSecurity.warn"


def forge(**files):
    return tp.forge(**dict({EXPORTERS: EXPORTERS_TEXT, POLICY: POLICY_TEXT}, **files))


def intent(key, value):
    return act.intent("save-setting", {"key": key, "value": value}, {}, "a")


def written(fg):
    (_, body), = fg.contents_posts
    (f,) = body["files"]
    return f["path"], base64.b64decode(f["content"]).decode()


def unmoved(fg):
    return fg.opened == [] and fg.contents_posts == [] and fg.merges == []


# ---------------------------------------------------------------- schema

@pytest.mark.parametrize("schema,good,bad", [
    ({"type": "boolean"}, [True, False], ["true", 1, None]),
    ({"type": "enum", "enum": ["", "a", "b"]}, ["", "a"], ["c", None, True, ["a"]]),
    ({"type": "enum", "enum": [1, 2]}, [1], [True, "1", 3]),
    ({"type": "integer", "minimum": 1, "maximum": 100}, [1, 100], [0, 101, True, "5", 5.0]),
    ({"type": "string", "maxLength": 5, "pattern": "^v[0-9]+$"}, ["v1"], ["v123456", "x", "v1\n", 1]),
    ({}, [], [True, "x", 1]),
])
def test_a_value_is_checked_against_its_layers_schema(schema, good, bad):
    assert [v for v in good if st.problem(schema, v)] == []
    assert [v for v in bad if not st.problem(schema, v)] == []


def test_every_catalog_key_has_its_schema_and_nothing_else_does():
    assert set(st.SCHEMA) == {e.key for e in st.CATALOG}


@pytest.mark.parametrize("target", [
    {"key": WARN, "value": "none"}, {"key": WARN, "value": True}, {"key": "podSecurity.enforceDefault", "value": "baseline"},
    {"key": "probes.enabled", "value": "true"}, {"key": WARN}, {"key": WARN, "value": "baseline", "file": "x"},
    {"key": "capabilities.identity.enabled", "value": False}, {"key": "capabilities.aiPlane.enabled", "value": False},
    {"key": ["podSecurity"], "value": "baseline"},
])
def test_a_save_outside_the_catalog_or_the_schema_leaves_main_unmoved(tmp_path, target):
    s, fg, _ = tc.service(tmp_path, forge())
    code, out = tc.go(s, fg, act.intent("save-setting", target, {}, "a"))
    assert code == 403 and out["result"] == "refused", out
    assert unmoved(fg)


# ---------------------------------------------------------------- save

def test_a_save_writes_one_key_in_its_layers_file_and_merges_as_the_person(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    code, out = tc.go(s, fg, intent(WARN, "baseline"))
    assert code == 200 and out["result"] == "done" and out["mode"] == "save", out
    assert written(fg) == (POLICY, POLICY_TEXT + "podSecurity:\n  warn: baseline\n")
    (m,) = fg.merges
    assert m["by"] == "jeff" and m["message"].rstrip().endswith("Approved-via: console save")
    row = s.settings_state()["rows"][WARN]
    assert row["saved"]["title"] == "Set Pod security warnings to baseline"


def test_a_save_keeps_the_rest_of_the_file_comments_included(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    code, out = tc.go(s, fg, intent("probes.alerts.enabled", False))
    assert code == 200, out
    assert written(fg) == (EXPORTERS, EXPORTERS_TEXT + "  alerts:\n    enabled: false\n")


def test_two_people_for_every_change_makes_it_a_propose(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge(), selfApproval="never")
    assert s.preview("save-setting", {"key": WARN, "value": "baseline"})["save"] == "propose"
    code, out = tc.go(s, fg, intent(WARN, "baseline"))
    assert code == 200 and out["mode"] == "propose", out
    assert len(fg.opened) == 1 and fg.reviews == [] and fg.merges == []


def test_the_change_bot_cannot_save(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    code, out = tc.go(s, fg, intent(WARN, "baseline"), login="tockmox-change-bot", name="Bot", email="",
                      claims={"preferred_username": "tockmox-change-bot"})
    assert code == 403 and "change bot" in out["reason"], out
    assert unmoved(fg)


def test_a_save_needs_a_recent_sign_in():
    assert act.step_up("save-setting") and "save-setting" in act.FORGE_PERSON_KINDS


def test_a_save_is_refused_while_an_open_change_touches_the_key(tmp_path):
    fg = forge()
    fg.files[tp.HEAD] = {POLICY: "podSecurity:\n  warn: privileged\n"}
    fg.pulls[9] = {"number": 9, "title": "Relax the warnings", "state": "open", "merged": False, "body": "",
                   "user": {"login": "tockmox-change-bot"}, "head": {"sha": tp.HEAD, "ref": "agent/x"},
                   "base": {"ref": "main"}, "diff": f"diff --git a/{POLICY} b/{POLICY}\n+podSecurity:\n"}
    s, fg, _ = tc.service(tmp_path, fg)
    code, out = tc.go(s, fg, intent(WARN, "baseline"))
    assert code == 403 and "#9" in out["reason"], out
    assert unmoved(fg)
    assert s.settings_state()["rows"][WARN]["proposals"][0]["number"] == 9


# ---------------------------------------------------------------- needs, absent

def test_a_setting_that_needs_another_is_refused_while_that_one_is_off(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge(**{EXPORTERS: "probes:\n  enabled: false\n"}))
    with pytest.raises(act.Refused, match="does nothing while Console reachability checks is off"):
        s.preview("save-setting", {"key": "probes.alerts.enabled", "value": False})
    code, out = tc.go(s, fg, intent("probes.alerts.enabled", False))
    assert code == 403 and "turn that on first" in out["reason"], out
    assert unmoved(fg)
    assert s.settings_state()["rows"]["probes.alerts.enabled"]["needs"] == ["Console reachability checks"]


def test_a_need_is_read_as_the_settings_own_layer_reads_it(tmp_path):
    s, _, _ = tc.service(tmp_path, forge(**{EXPORTERS: "capabilities:\n  observability:\n    enabled: false\n"}))
    assert s.settings_state()["rows"]["probes.enabled"]["needs"] == ["Metrics, logs and alerts"]


def test_a_layer_the_site_does_not_have_gets_no_file_from_a_save(tmp_path):
    s, fg, _ = tc.service(tmp_path, tp.forge())
    assert s.settings_state()["rows"][WARN]["where"] == "absent"
    code, out = tc.go(s, fg, intent(WARN, "baseline"))
    assert code == 403 and "not installed here" in out["reason"], out
    assert unmoved(fg)


# ---------------------------------------------------------------- state

@pytest.mark.parametrize("shared,own,want", [
    ("", POLICY_TEXT, ("restricted", "default", POLICY)),
    ("podSecurity:\n  warn: baseline\n", POLICY_TEXT, ("baseline", "file", GLOBAL)),
    ("podSecurity:\n  warn: baseline\n", "podSecurity:\n  warn: privileged\n", ("privileged", "file", POLICY)),
])
def test_the_layers_own_file_wins_then_the_shared_one_then_the_default(tmp_path, shared, own, want):
    s, _, _ = tc.service(tmp_path, forge(**{GLOBAL: tp.GLOBAL_TEXT + shared, POLICY: own}))
    r = s.settings_state()["rows"][WARN]
    assert (r["value"], r["where"], r["file"]) == want


def test_a_capability_no_file_sets_shows_what_the_chart_does(tmp_path):
    """A generated site sets no capability, so each is at its default: on ones must offer Turn off, not Turn on."""
    c, _ = tp.page(tmp_path, forge())
    t = c.get("/platform/settings").text
    assert "capability=aiPlane&amp;enabled=false" in t and "capability=aiPlane&amp;enabled=true" not in t
    assert "Not stated" not in t


# ---------------------------------------------------------------- page

def test_the_page_offers_each_type_its_own_control(tmp_path, monkeypatch):
    e = next(x for x in st.CATALOG if x.key == "podSecurity.audit")
    monkeypatch.setattr(st, "CATALOG", st.CATALOG + (dataclasses.replace(e, key="podSecurity.limit", label="A limit"),))
    monkeypatch.setitem(st.SCHEMA, "podSecurity.limit", {"type": "integer", "minimum": 2, "maximum": 9, "default": 4})
    c, _ = tp.page(tmp_path, forge())
    t = c.get("/platform/settings").text
    assert "kind=save-setting&amp;key=probes.enabled&amp;value=false" in t
    assert '<select name="value" aria-label="Pod security warnings">' in t
    assert '<option value="restricted" selected>' in t
    assert 'min="2" max="9"' in t and 'value="4"' in t
    r = c.get("/actions/confirm?kind=save-setting&key=podSecurity.limit&value=12")
    assert r.status_code == 409 and "whole number from 2 to 9" in r.text


def test_on_a_phone_each_row_is_a_card_with_its_control_in_view(tmp_path):
    c, _ = tp.page(tmp_path, forge())
    t = c.get("/platform/settings").text
    assert '<table class="id-table" role="table">' in t and '<tr role="row">' in t, "still a table to a screen reader"
    assert 'data-label="Set in"' in t and 'class="set-act" role="cell" data-label="Actions"' in t


def test_the_save_panel_shows_the_exact_change_and_says_saving_approves(tmp_path):
    c, fg = tp.page(tmp_path, forge())
    r = c.get(f"/actions/confirm?kind=save-setting&key={WARN}&value=baseline")
    assert r.status_code == 200, r.text[:400]
    assert "+  warn: baseline" in r.text and "Saving approves this change as you" in r.text
    assert 'href="/platform/settings"' in r.text and ">Save</button>" in r.text
    assert unmoved(fg)


def test_a_member_who_is_not_an_administrator_cannot_open_the_panel(tmp_path):
    c, _ = tp.page(tmp_path, forge(), groups=("tockmox-users",))
    assert c.get(f"/actions/confirm?kind=save-setting&key={WARN}&value=baseline").status_code == 403


def test_on_another_forge_the_new_rows_are_read_only(tmp_path):
    c, _ = tp.page(tmp_path, on=False)
    t = c.get("/platform/settings").text
    assert "Pod security warnings" in t and "save-setting" not in t
