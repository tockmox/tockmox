# SPDX-License-Identifier: Apache-2.0
"""Platform > Settings, Applications: one row per application, and a button that writes apps.<app>.enabled.

  reading   the switch is apps.<app>.enabled in global.yaml, else <app>.enabled in the application's own file, else off;
            the new key wins; a read that failed is "cannot tell" with no button, never Off
  writing   set-app is a Save like set-capability: one key in global.yaml, every other line and comment kept, refused
            for an application the console does not list, refused when global.yaml moved since the page was read
  rights    an administrator's page has the buttons; anyone else has no page, and a direct request is refused

Run from tockmox-ui/: python -m pytest tests/test_apps_switch.py
"""
import base64
import difflib
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app import apps_catalog, apps_switch  # noqa: E402
from tests import test_actions as base  # noqa: E402
from tests import test_changes as tc  # noqa: E402
from tests import test_open_change as oc  # noqa: E402
from tests.proto_support import app_obj  # noqa: E402

GLOBAL = "site/values/global.yaml"
GLOBAL_TEXT = """# Site settings, edited by hand.
global:
  internalDomain: int.example.com   # the domain
capabilities:
  observability:
    enabled: true
apps:
  serviceMonitors:
    enabled: false
"""
OWN_ON = """apiVersion: argoproj.io/v1alpha1
kind: Application
spec:
  sources:
    - helm:
        valuesObject:
          tandoor:
            enabled: true
"""


def forge(global_text=GLOBAL_TEXT, own=None):
    fg = tc.Forge()
    fg.files["main"].update({GLOBAL: global_text, "site/values/ai.yaml": "tockmoxUi:\n  enabled: true\n"})
    for folder, text in (own or {}).items():
        fg.files["main"][apps_switch.own_path(folder)] = text
    return fg


def read_of(fg):
    return tc.sha_of(fg.files["main"][GLOBAL])


def save_target(app, en, fg):
    return {"app": app, "enabled": en, "read": read_of(fg)}


def on_of(fg_text, own_text, app):
    return apps_switch.switch(yaml.safe_load(fg_text) or {}, own_text, app)


# ---------------------------------------------------------------- reading the switch

def test_on_by_the_new_key():
    assert on_of("apps:\n  tandoor:\n    enabled: true\n", "", "tandoor") == (True, "global")


def test_on_by_the_old_key_in_the_applications_own_file():
    assert on_of(GLOBAL_TEXT, OWN_ON, "tandoor") == (True, "own file")


def test_off_when_neither_key_is_there():
    assert on_of(GLOBAL_TEXT, "", "tandoor") == (False, "none")


def test_the_new_key_wins_over_the_old_one_both_ways():
    assert on_of("apps:\n  tandoor:\n    enabled: false\n", OWN_ON, "tandoor") == (False, "global")
    assert on_of("apps:\n  tandoor:\n    enabled: true\n", OWN_ON.replace("true", "false"), "tandoor") == (True, "global")


def test_an_application_whose_chart_ignores_the_new_key_reads_its_own_file_only():
    assert "vaultwarden" in apps_switch.OWN_FILE_ONLY
    on = OWN_ON.replace("tandoor", "vaultwarden")
    assert on_of("apps:\n  vaultwarden:\n    enabled: false\n", on, "vaultwarden") == (True, "own file")
    assert on_of("apps:\n  vaultwarden:\n    enabled: true\n", "", "vaultwarden") == (False, "none")


def test_an_own_file_that_is_not_yaml_is_an_error_not_off():
    with pytest.raises(ValueError):
        apps_switch.switch({}, "a: [unclosed\n", "tandoor")


# ---------------------------------------------------------------- the states and the rows

def catalog():
    return apps_catalog.load()


def read_ok(**on):
    return {"blob": "a" * 40, "apps": {a.folder: {"on": on.get(a.folder, False), "where": "none"} for a in catalog()}}


def argo_of(name, **kw):
    a = app_obj(name, **kw)
    return {"name": name, "sync": a["status"]["sync"]["status"], "health": a["status"]["health"]["status"], "op": {}}


@pytest.mark.parametrize("on,argo,want", [
    (False, None, "Off"),
    (True, None, "Turning on"),
    (True, {"sync": "OutOfSync", "health": "Healthy", "op": {}}, "Turning on"),
    (True, {"sync": "Synced", "health": "Progressing", "op": {}}, "Turning on"),
    (True, {"sync": "Synced", "health": "Healthy", "op": {}}, "On"),
    (True, {"sync": "Synced", "health": "Degraded", "op": {}}, "Needs you"),
    (True, {"sync": "OutOfSync", "health": "Healthy", "op": {"phase": "Failed"}}, "Needs you"),
])
def test_the_state_from_the_switch_and_argo_cd(on, argo, want):
    assert apps_switch.state(on, argo)[0] == want


def test_needs_you_says_why():
    assert "Degraded" in apps_switch.state(True, {"sync": "Synced", "health": "Degraded", "op": {}})[1]


def test_every_application_gets_a_row_with_its_summary_and_one_button():
    rs = apps_switch.rows(catalog(), read_ok(tandoor=True), [argo_of("tandoor")], True)
    assert [r["folder"] for r in rs] == [a.folder for a in catalog()]
    by = {r["folder"]: r for r in rs}
    assert by["tandoor"]["state"] == "On" and by["tandoor"]["button"] == "off"
    assert by["grocy"]["state"] == "Off" and by["grocy"]["button"] == "on"
    assert all(r["summary"] for r in rs)


def test_a_failed_read_is_cannot_tell_with_no_button_never_off():
    for read, argo in ((None, []), ({"blob": "a" * 40, "apps": {}}, []), (read_ok(), None)):
        for r in apps_switch.rows(catalog(), read, argo, True):
            assert r["state"] == "Cannot tell" and r["button"] == "" and r["reason"], r
    bad = read_ok()
    bad["apps"]["grocy"] = {"error": "not readable"}
    by = {r["folder"]: r for r in apps_switch.rows(catalog(), bad, [], True)}
    assert by["grocy"]["state"] == "Cannot tell" and by["grocy"]["button"] == ""
    assert by["tandoor"]["state"] == "Off" and by["tandoor"]["button"] == "on"


def test_no_right_to_save_means_rows_and_no_button():
    assert all(r["button"] == "" and r["state"] == "Off" for r in apps_switch.rows(catalog(), read_ok(), [], False))


def test_vaultwarden_shows_its_state_and_says_it_is_switched_in_its_file_and_has_no_button():
    by = {r["folder"]: r for r in apps_switch.rows(catalog(), read_ok(vaultwarden=True), [argo_of("vaultwarden")], True)}
    v = by["vaultwarden"]
    assert v["state"] == "On" and v["button"] == "" and "own file" in v["note"]
    assert all(not r["note"] for f, r in by.items() if f != "vaultwarden")


def test_turning_on_for_more_than_ten_minutes_needs_you_and_says_why():
    progressing = {"sync": "Synced", "health": "Progressing", "op": {}}
    assert apps_switch.state(True, progressing, since=1000, now=1000 + 599)[0] == "Turning on"
    st, why = apps_switch.state(True, progressing, since=1000, now=1000 + 601)
    assert st == "Needs you" and "ten minutes" in why
    assert apps_switch.state(True, None, since=1000, now=1000 + 601)[0] == "Needs you"
    assert apps_switch.state(True, {"sync": "Synced", "health": "Healthy", "op": {}}, 1000, 5000)[0] == "On"
    assert apps_switch.state(False, None, 1000, 5000)[0] == "Off"


def test_the_row_of_an_app_that_is_on_shows_open_and_the_first_sign_in_steps():
    read = read_ok(searxng=True)
    read["apps"]["searxng"]["open"] = "https://searxng.int.example.com"
    by = {r["folder"]: r for r in apps_switch.rows(catalog(), read, [argo_of("searxng")], True)}
    s = by["searxng"]
    assert s["state"] == "On" and s["open"] == "https://searxng.int.example.com" and "sign in" in s["sign_in"]
    assert by["grocy"]["open"] == "" and by["grocy"]["sign_in"] == ""
    read["apps"]["searxng"]["open"] = "javascript:alert(1)"
    assert {r["folder"]: r for r in apps_switch.rows(catalog(), read, [argo_of("searxng")], True)}["searxng"]["open"] == ""


def test_the_row_of_an_app_that_has_been_turning_on_too_long_reads_needs_you():
    read = read_ok(searxng=True)
    read["apps"]["searxng"]["since"] = 1000
    by = {r["folder"]: r for r in apps_switch.rows(catalog(), read, [argo_of("searxng", health="Progressing")], True, now=2000)}
    assert by["searxng"]["state"] == "Needs you" and "ten minutes" in by["searxng"]["reason"]


def test_the_recipe_texts_reach_the_confirm_panels():
    on = act.describe(act.intent("set-app", {"app": "searxng", "enabled": True, "read": "a" * 40}, {}, "a"))
    assert "private search page" in " ".join(on["short"]["lines"])
    off = act.describe(act.intent("set-app", {"app": "searxng", "enabled": False, "read": "a" * 40}, {}, "a"))
    assert "nothing is lost" in " ".join(off["short"]["lines"])


def test_the_recipe_block_is_read_and_a_bad_one_is_refused(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "recipe.yaml").write_text("name: A\nkind: open-source\nswitch:\n  first: do this\n  adds: x\n")
    a = apps_catalog.load(tmp_path)[0]
    assert (a.first, a.adds, a.keeps, a.open_host) == ("do this", "x", "", "")
    (tmp_path / "a" / "recipe.yaml").write_text("name: A\nkind: open-source\nswitch:\n  adds: [x]\n")
    with pytest.raises(ValueError, match="switch.adds"):
        apps_catalog.load(tmp_path)


def test_the_service_says_where_to_open_and_when_the_switch_was_saved(tmp_path):
    fg = forge("global:\n  internalDomain: int.example.com\n  certIssuer: ca\napps:\n  searxng:\n    enabled: true\n")
    s, fg, _ = tc.service(tmp_path, fg)
    got = s.apps_state()["apps"]["searxng"]
    assert got["on"] is True and got["open"] == "https://searxng.int.example.com"


# ---------------------------------------------------------------- the intent

@pytest.mark.parametrize("t,why", [
    ({"app": "no-such-app", "enabled": True, "read": "a" * 40}, "applications this console lists"),
    ({"app": "../tandoor", "enabled": True, "read": "a" * 40}, "applications this console lists"),
    ({"app": "tandoor", "enabled": "yes", "read": "a" * 40}, "on or off"),
    ({"app": "tandoor", "enabled": True, "read": "a" * 40, "x": 1}, "on or off"),
    ({"app": "tandoor", "enabled": True}, "version of the site's values"),
    ({"app": "tandoor", "enabled": True, "read": "main"}, "version of the site's values"),
    ({"app": "vaultwarden", "enabled": True, "read": "a" * 40}, "own file"),
    ({}, "applications this console lists"),
])
def test_check_refuses_what_is_not_a_listed_application_on_or_off(tmp_path, t, why):
    with pytest.raises(act.Refused, match=why):
        act.check(act.parse(tc.actions_on(tmp_path)), act.intent("set-app", t, {}, "a"))


def test_set_app_is_a_save_that_steps_up_under_the_existing_changes_right(tmp_path):
    assert "set-app" in act.SAVE_KINDS and "set-app" in act.FORGE_PERSON_KINDS and act.step_up("set-app")
    assert act.KINDS["set-app"][0] == "changes"
    with pytest.raises(act.Refused, match="not turned on"):
        act.check(act.parse(dict(base.ACTIONS, url="http://a.test")),
                  act.intent("set-app", {"app": "tandoor", "enabled": True, "read": "a" * 40}, {}, "a"))


def test_turning_off_says_the_data_and_the_backups_stay():
    d = act.describe(act.intent("set-app", {"app": "tandoor", "enabled": False, "read": "a" * 40}, {}, "a"))
    assert d["title"] == "Turn Tandoor off?"
    assert "data and its backups stay" in " ".join(d["short"]["lines"])


# ---------------------------------------------------------------- writing

def written(fg):
    who, b = fg.contents_posts[-1]
    f = b["files"][0]
    return who, f, base64.b64decode(f["content"]).decode()


@pytest.mark.parametrize("en", [True, False])
def test_the_save_changes_that_key_and_no_other_line(tmp_path, en):
    fg = forge()
    s, fg, _ = tc.service(tmp_path, fg)
    code, out = oc.confirm_and_open(s, "set-app", save_target("tandoor", en, fg), preferred_username="jeff")
    assert code == 200 and out["result"] == "done", out
    who, f, after = written(fg)
    assert who == "tockmox-change-bot" and f["path"] == GLOBAL and len(fg.contents_posts[-1][1]["files"]) == 1
    old, new = yaml.safe_load(GLOBAL_TEXT), yaml.safe_load(after)
    assert new["apps"]["tandoor"] == {"enabled": en}
    del new["apps"]["tandoor"]
    assert new == old, "every other key is as it was"
    diff = [ln for ln in difflib.unified_diff(GLOBAL_TEXT.splitlines(), after.splitlines(), lineterm="", n=0)
            if ln[0] in "+-" and not ln.startswith(("+++", "---"))]
    assert diff == ["+  tandoor:", f"+    enabled: {str(en).lower()}"], "no line, comment included, was changed or lost"
    assert fg.opened[-1][1]["title"] == f"Turn tandoor {'on' if en else 'off'}"


def test_an_existing_new_key_is_changed_in_place(tmp_path):
    text = GLOBAL_TEXT + "  tandoor:\n    enabled: true   # on since March\n    other: keep\n"
    s, fg, _ = tc.service(tmp_path, forge(text))
    code, out = oc.confirm_and_open(s, "set-app", save_target("tandoor", False, fg), preferred_username="jeff")
    assert code == 200, out
    _, _, after = written(fg)
    assert yaml.safe_load(after)["apps"]["tandoor"] == {"enabled": False, "other": "keep"}
    assert "# the domain" in after and "# Site settings, edited by hand." in after


def test_a_file_that_changed_since_the_page_was_read_is_refused_and_nothing_is_written(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    target = save_target("tandoor", True, fg)
    fg.files["main"][GLOBAL] = GLOBAL_TEXT + "# someone edited this\n"
    code, out = oc.confirm_and_open(s, "set-app", target, preferred_username="jeff")
    assert code == 403 and "has changed since this page was read" in out["reason"], out
    assert fg.contents_posts == [] and fg.opened == []


def test_an_unknown_application_is_refused_by_the_service_too(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    code, out = oc.confirm_and_open(s, "set-app", save_target("no-such-app", True, fg), preferred_username="jeff")
    assert code == 403 and "applications this console lists" in out["reason"], out
    assert fg.contents_posts == []


def test_a_person_outside_the_admin_group_is_refused_on_a_direct_request(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    it = act.intent("set-app", save_target("tandoor", True, fg), {}, "a")
    code, out = tc.go(s, fg, it, groups=("tockmox-users",))
    assert code == 403, out
    assert fg.contents_posts == [] and fg.opened == []


# ---------------------------------------------------------------- the page

def console(tmp_path, fg, groups=("tockmox-admins",), apps=None):
    c, *_ = base.console(tmp_path, actions=tc.actions_on(tmp_path), forge=fg.handler, groups=groups,
                         apps=apps if apps is not None else [app_obj("tandoor")])
    return c


def test_the_page_has_a_row_and_one_button_for_each_application(tmp_path):
    fg = forge(own={"grocy": OWN_ON.replace("tandoor", "grocy")})
    t = console(tmp_path, fg, apps=[app_obj("grocy"), app_obj("tandoor", health="Progressing")]).get("/platform/settings").text
    assert "Applications" in t
    for a in apps_catalog.load():
        assert a.name in t and a.summary in t
    assert t.count("kind=set-app") == len(apps_catalog.load()) - 1, "one button each, none for Vaultwarden"
    assert f"kind=set-app&amp;app=grocy&amp;enabled=false&amp;read={read_of(fg)}" in t
    assert f"kind=set-app&amp;app=tandoor&amp;enabled=true&amp;read={read_of(fg)}" in t
    assert "Switched in its own file for now." in t
    assert "kind=set-app&amp;app=vaultwarden" not in t


def test_the_confirm_panel_shows_the_exact_edit_and_turn_off_says_what_stays(tmp_path):
    fg = forge()
    c = console(tmp_path, fg)
    r = c.get(f"/actions/confirm?kind=set-app&app=tandoor&enabled=true&read={read_of(fg)}")
    assert r.status_code == 200 and "+  tandoor:" in r.text and "+    enabled: true" in r.text, r.text[:800]
    fg.files["main"][GLOBAL] = GLOBAL_TEXT + "  tandoor:\n    enabled: true\n"
    r = c.get(f"/actions/confirm?kind=set-app&app=tandoor&enabled=false&read={read_of(fg)}")
    assert r.status_code == 200 and "Turn Tandoor off?" in r.text and "data and its backups stay" in r.text, r.text[:800]


def test_the_confirm_panel_refuses_a_page_that_is_out_of_date(tmp_path):
    fg = forge()
    c = console(tmp_path, fg)
    old = read_of(fg)
    fg.files["main"][GLOBAL] = GLOBAL_TEXT + "# moved\n"
    r = c.get(f"/actions/confirm?kind=set-app&app=tandoor&enabled=true&read={old}")
    assert r.status_code == 409 and "has changed since this page was read" in r.text, r.text[:800]


def test_the_confirm_panel_refuses_an_unknown_application_and_vaultwarden(tmp_path):
    fg = forge()
    c = console(tmp_path, fg)
    for app in ("no-such-app", "vaultwarden"):
        r = c.get(f"/actions/confirm?kind=set-app&app={app}&enabled=true&read={read_of(fg)}")
        assert r.status_code == 409, (app, r.text[:400])


def test_a_member_who_is_not_an_administrator_has_no_page_no_button_and_a_refusal(tmp_path):
    fg = forge()
    c = console(tmp_path, fg, groups=("tockmox-users",))
    r = c.get("/platform/settings")
    assert "kind=set-app" not in r.text and "Tandoor" not in r.text
    r = c.get(f"/actions/confirm?kind=set-app&app=tandoor&enabled=true&read={read_of(fg)}")
    assert r.status_code in (401, 403) and "Turn on" not in r.text


def test_a_failed_read_shows_cannot_tell_and_no_button_not_off(tmp_path):
    fg = forge()
    c = console(tmp_path, fg)
    fg.down = True
    t = c.get("/platform/settings").text
    part = t.split('id="applications"', 1)[1].split("</table>", 1)[0]
    assert part.count("Cannot tell") == len(apps_catalog.load())
    assert "kind=set-app" not in t and ">Off<" not in part


def test_every_hop_of_the_form_is_one_the_page_allows(tmp_path):
    from tests import test_form_action as fa
    c, fg = fa.console(tmp_path)
    fg.files["main"][GLOBAL] = GLOBAL_TEXT
    fa.hops(c, fg, c.get(f"/actions/confirm?kind=set-app&app=tandoor&enabled=true&read={read_of(fg)}"))


def test_when_settings_cannot_be_read_the_rows_stay_and_the_buttons_go(tmp_path):
    fg = forge()
    c = console(tmp_path, fg)
    s = c.app.state.settings_state
    c.app.state.settings_state = lambda: dict(s(), rows={}, paused=True)
    t = c.get("/platform/settings").text
    assert "kind=set-app" not in t and "Tandoor" in t


def test_with_changes_off_the_part_is_not_drawn(tmp_path):
    c, *_ = base.console(tmp_path)
    t = c.get("/platform/settings").text
    assert "kind=set-app" not in t and 'id="applications"' not in t
