# SPDX-License-Identifier: Apache-2.0
"""What the console never turns off, and what has to be turned off first.

  page     Backups and restores and Network isolation read Always on, with one reason and a link to how it is done in Git;
           a site that has one off is offered Turn on; Metrics, logs and alerts waits for Hardware telemetry
  service  the same rule for a posted form, a tab drawn before it, and an intent that comes back from the sign-in
  git      Approve and Revert are never blocked by it: they say, in view, what the change turns off, read from the values
           and not from the title

Run from tockmox-ui/: python -m pytest tests/test_always_on.py
"""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app.capabilities import ALWAYS_ON, CATALOG, OFF_DATA, OFF_PANEL  # noqa: E402
from tests import test_changes as tc  # noqa: E402
from tests.test_save_flow import fields, main_of, panel  # noqa: E402
from tests.test_settings_page import GLOBAL, forge, page  # noqa: E402

KEPT_ON = ["dataProtection", "networkPolicy"]
NAMES = {c.key: c.name for c in CATALOG}
PLATFORM, POLICY, EXPORTERS = (f"site/values/{x}.yaml" for x in ("platform", "policy", "exporters"))
HEAD, BASE, MERGE = "a" * 40, "b" * 40, "c" * 40
FIRST = "Turn Hardware telemetry off first."


def caps(**kv):
    return "global:\n  siteForge: built-in\ncapabilities:\n" + "".join(
        f"  {k}:\n    enabled: {str(v).lower()}\n" for k, v in kv.items())


def row(t, name):
    m = re.search(rf'<tr role="row">\s*<th scope="row" role="rowheader">{re.escape(name)}.*?</tr>', t, flags=re.S)
    return m[0]


def words(t):
    return " ".join(re.sub(r"<[^>]+>", " ", t).split()).replace("&#39;", "'")


def box(t):
    m = re.search(r'<div class="confirm-note hurts">(.*?)</div>', t, flags=re.S)
    return words(m[1]) if m else ""


def pull(fg, after, was=None, n=9, title="Tidy up the values", path=GLOBAL, **over):
    """An open change made by hand, under a title that says nothing."""
    was = fg.files["main"] if was is None else was
    fg.files[HEAD] = {**was, path: after}
    fg.files[BASE] = was
    fg.pulls[n] = {"number": n, "title": title, "state": "open", "merged": False, "body": "", "user": {"login": "pat"},
                   "head": {"sha": HEAD, "ref": "tidy"}, "base": {"ref": "main"}, "merge_base": BASE, "mergeable": True,
                   "created_at": "2026-12-20T15:00:00Z", "updated_at": "2026-12-20T15:00:00Z",
                   "diff": f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n-x\n+y\n", **over}
    return n


def applied(fg, before, path=GLOBAL, n=9):
    """The same, merged: main has it, and its first parent had `before`."""
    pull(fg, fg.files["main"][path], path=path, n=n)
    fg.pulls[n].update(state="closed", merged=True, merge_commit_sha=MERGE, merged_at="2026-12-20T16:00:00Z",
                       merged_by={"login": "pat", "full_name": "Pat"})
    fg.files[BASE] = {**fg.files["main"], path: before}
    fg.files[MERGE] = fg.files["main"]
    fg.commits[MERGE] = {"parents": [{"sha": BASE}], "files": [{"filename": path, "status": "modified"}]}
    return n


def approve_page(c, n=9):
    r = c.get(f"/actions/confirm?kind=approve-change&number={n}&head={HEAD}")
    assert r.status_code == 200, r.text[:900]
    return main_of(r.text)


def revert_page(c, n=9):
    r = c.get(f"/actions/confirm?kind=revert-change&number={n}")
    assert r.status_code == 200, r.text[:900]
    return main_of(r.text)


# ---------------------------------------------------------------- the row

@pytest.mark.parametrize("cap", KEPT_ON)
@pytest.mark.parametrize("said", [True, None])
def test_the_row_reads_always_on_with_a_reason_and_where_it_is_done(tmp_path, cap, said):
    fg = forge(**{GLOBAL: caps(hardwareTelemetry=False, **({cap: True} if said else {}))})
    c, _ = page(tmp_path, fg)
    r = row(c.get("/platform/settings").text, NAMES[cap])
    assert "Always on" in words(r) and ALWAYS_ON[cap].why in words(r)
    assert re.search(r'href="[^"]*administration/capabilities\.(md|html)#turn-off-backups-or-network-isolation"', r)
    assert "enabled=false" not in r and "btn-ghost" not in r


@pytest.mark.parametrize("cap", KEPT_ON)
def test_a_site_that_has_it_off_in_git_is_told_so_and_offered_turn_on(tmp_path, cap):
    c, _ = page(tmp_path, forge(**{GLOBAL: caps(**{cap: False})}))
    r = row(c.get("/platform/settings").text, NAMES[cap])
    assert '<span class="tag-off">Off</span>' in r and "Always on" not in r
    assert f"capability={cap}&amp;enabled=true" in r and ">Turn on</a>" in r


@pytest.mark.parametrize("cap", KEPT_ON)
def test_turning_it_on_does_not_promise_a_switch_to_turn_it_off(tmp_path, cap):
    c, _ = page(tmp_path, forge(**{GLOBAL: caps(**{cap: False})}))
    t = words(main_of(panel(c, cap, "true")))
    assert "It then stays on: this console has no switch to turn it off." in t
    assert "You can turn it off again in Settings" not in t and f"Turn {NAMES[cap]} off again from" not in t


def test_single_sign_on_is_as_it_was(tmp_path):
    c, _ = page(tmp_path)
    r = row(c.get("/platform/settings").text, NAMES["identity"])
    assert "Always on" not in r and "kind=set-capability" not in r


def test_a_row_set_in_a_layers_own_file_claims_nothing(tmp_path):
    c, _ = page(tmp_path, forge(**{POLICY: caps(networkPolicy=False)}))
    r = row(c.get("/platform/settings").text, NAMES["networkPolicy"])
    assert "Set by hand" in r and "Always on" not in r


# ---------------------------------------------------------------- the service

@pytest.mark.parametrize("cap", list(act.NEVER_OFF_FROM_THE_CONSOLE))
def test_a_posted_form_or_an_old_tab_is_refused_by_the_page_and_by_the_service(tmp_path, cap):
    c, fg = page(tmp_path)
    r = c.get(f"/actions/confirm?kind=set-capability&capability={cap}&enabled=false")
    assert r.status_code == 409 and "not turned off from here" in r.text
    form = fields(panel(c, "hardwareTelemetry", "true"))
    form["target"] = json.dumps({"capability": cap, "enabled": False})
    r = c.post("/actions/go", data=dict(form, type_name=NAMES[cap]), follow_redirects=False)
    assert r.status_code == 400 and "not turned off from here" in r.text
    s, fg, _ = tc.service(tmp_path, forge())
    code, out = tc.go(s, fg, act.intent("set-capability", {"capability": cap, "enabled": False}, {}, "a"))
    assert code == 403 and "not turned off from here" in out["reason"] and "site/values/global.yaml" in out["reason"], out
    assert fg.opened == [] and fg.contents_posts == [] and fg.merges == []


@pytest.mark.parametrize("cap", KEPT_ON)
def test_turning_it_on_still_works(tmp_path, cap):
    s, fg, _ = tc.service(tmp_path, forge(**{GLOBAL: caps(**{cap: False})}))
    code, out = tc.go(s, fg, act.intent("set-capability", {"capability": cap, "enabled": True}, {}, "a"))
    assert code == 200 and out["result"] == "done", out


def test_nothing_is_written_for_a_panel_nobody_can_reach():
    assert not set(act.NEVER_OFF_FROM_THE_CONSOLE) & (set(OFF_PANEL) | set(OFF_DATA))
    assert set(ALWAYS_ON) == set(act.NEVER_OFF_FROM_THE_CONSOLE)


# ---------------------------------------------------------------- Hardware telemetry first

OBS_OFF = {"capability": "observability", "enabled": False}


@pytest.mark.parametrize("files,first", [
    ({GLOBAL: caps(hardwareTelemetry=True, observability=True)}, True),
    ({GLOBAL: caps(hardwareTelemetry=False, observability=True)}, False),
    ({GLOBAL: caps(observability=True)}, False),                                     # the chart has it off
    ({GLOBAL: caps(observability=True), EXPORTERS: caps(hardwareTelemetry=True)}, True),
    ({GLOBAL: caps(observability=True, hardwareTelemetry=True), EXPORTERS: caps(hardwareTelemetry=False)}, False),
])
def test_metrics_wait_for_hardware_telemetry_on_the_page_and_in_the_service(tmp_path, files, first):
    c, _ = page(tmp_path, forge(**files))
    r = row(c.get("/platform/settings").text, NAMES["observability"])
    assert (FIRST in r) is first and ("capability=observability&amp;enabled=false" in r) is not first
    r = c.get("/actions/confirm?kind=set-capability&capability=observability&enabled=false")
    assert r.status_code == (409 if first else 200) and ("turn Hardware telemetry off first" in r.text) is first
    s, fg, _ = tc.service(tmp_path, forge(**files))
    code, out = tc.go(s, fg, act.intent("set-capability", OBS_OFF, {}, "a"))
    if first:
        assert code == 403 and "turn Hardware telemetry off first" in out["reason"], out
        assert fg.opened == [] and fg.merges == []
    else:
        assert code == 200 and out["result"] == "done", out


def test_metrics_that_are_off_can_be_turned_on_whatever_telemetry_says(tmp_path):
    c, _ = page(tmp_path, forge(**{GLOBAL: caps(hardwareTelemetry=True, observability=False)}))
    r = row(c.get("/platform/settings").text, NAMES["observability"])
    assert FIRST not in r and "capability=observability&amp;enabled=true" in r


@pytest.mark.parametrize("files,first", [
    ({GLOBAL: caps(observability=False, hardwareTelemetry=False)}, True),
    ({GLOBAL: caps(observability=False)}, True),
    ({GLOBAL: caps(observability=True, hardwareTelemetry=False)}, False),
    ({GLOBAL: caps(hardwareTelemetry=False)}, False),                                # the chart has metrics on
    ({GLOBAL: caps(observability=False), EXPORTERS: "apps:\n  serviceMonitors:\n    enabled: true\n"}, False),
])
def test_hardware_telemetry_waits_for_metrics_on_the_page_and_in_the_service(tmp_path, files, first):
    c, _ = page(tmp_path, forge(**files))
    r = row(c.get("/platform/settings").text, NAMES["hardwareTelemetry"])
    assert ("Turn Metrics, logs and alerts on first." in r) is first and ("enabled=true" in r) is not first
    s, fg, _ = tc.service(tmp_path, forge(**files))
    code, out = tc.go(s, fg, act.intent("set-capability", {"capability": "hardwareTelemetry", "enabled": True}, {}, "a"))
    if first:
        assert code == 403 and "turn Metrics, logs and alerts on first" in out["reason"], out
        assert fg.opened == [] and fg.merges == []
    else:
        assert code == 200 and out["result"] == "done", out


def test_with_both_the_wrong_way_round_either_way_out_is_offered(tmp_path):
    c, _ = page(tmp_path, forge(**{GLOBAL: caps(hardwareTelemetry=True, observability=False)}))
    t = c.get("/platform/settings").text
    assert "capability=hardwareTelemetry&amp;enabled=false" in t and "capability=observability&amp;enabled=true" in t


def test_a_row_with_a_change_waiting_does_not_say_always_on(tmp_path):
    fg = forge(**{GLOBAL: ON})
    pull(fg, ON.replace("dataProtection:\n    enabled: true", "dataProtection:\n    enabled: false"))
    c, _ = page(tmp_path, fg)
    r = row(c.get("/platform/settings").text, NAMES["dataProtection"])
    assert "Waiting for approval" in r and "Always on" not in r and "Approve or decline it first" in r


# ---------------------------------------------------------------- Approve and Revert

ON = caps(identity=True, dataProtection=True, networkPolicy=True, hardwareTelemetry=False)


@pytest.mark.parametrize("cap", list(act.NEVER_OFF_FROM_THE_CONSOLE))
def test_approving_a_change_that_turns_one_off_says_so_and_is_not_blocked(tmp_path, cap):
    fg = forge(**{GLOBAL: ON})
    pull(fg, ON.replace(f"{cap}:\n    enabled: true", f"{cap}:\n    enabled: false"))
    c, _ = page(tmp_path, fg)
    said = f"This change turns {NAMES[cap]} off. {ALWAYS_ON[cap].off}"
    t = approve_page(c)
    assert box(t) == said and 'type="submit"' in t
    assert box(main_of(c.get("/platform/changes").text)) == said, "and on the list, before anyone opens it"
    s, fg, _ = tc.service(tmp_path, fg)
    code, out = tc.go(s, fg, tc.approve(9, HEAD, "Tidy up the values"))
    assert code == 200 and out["result"] == "done", out


@pytest.mark.parametrize("cap", KEPT_ON)
def test_reverting_the_change_that_turned_it_on_says_so_and_is_not_blocked(tmp_path, cap):
    fg = forge(**{GLOBAL: ON})
    applied(fg, ON.replace(f"{cap}:\n    enabled: true", f"{cap}:\n    enabled: false"))
    c, _ = page(tmp_path, fg)
    t = revert_page(c)
    assert box(t) == f"The revert turns {NAMES[cap]} off, once it is approved. {ALWAYS_ON[cap].off}" and 'type="submit"' in t
    s, fg, _ = tc.service(tmp_path, fg)
    code, out = tc.go(s, fg, act.intent("revert-change", {"number": 9, "title": "Tidy up the values", "merge": MERGE}, {}, "a"))
    assert code == 200 and out["result"] == "done", out
    assert fg.merges == [], "the revert waits"
    new = max(fg.pulls)
    fg.pulls[new]["diff"] = fg.pulls[9]["diff"]
    assert [o["capability"] for o in s.forge.turns_off(new, GLOBAL, act.NEVER_OFF_FROM_THE_CONSOLE)] == [cap], "and says it again"


def test_a_change_that_turns_nothing_off_says_nothing(tmp_path):
    fg = forge(**{GLOBAL: caps(dataProtection=False, hardwareTelemetry=False)})
    pull(fg, caps(dataProtection=True, hardwareTelemetry=True), title="Turn Backups and restores off")
    c, _ = page(tmp_path, fg)
    assert box(approve_page(c)) == "", "the values decide, not the title"
    fg = forge(**{GLOBAL: caps(dataProtection=False)})
    applied(fg, caps(dataProtection=True))
    c, _ = page(tmp_path, fg)
    assert box(revert_page(c)) == ""


def test_a_change_behind_main_is_not_blamed_for_what_it_left_alone(tmp_path):
    """Backups were turned on after it branched off: merging it leaves them on."""
    was = caps(dataProtection=False, hardwareTelemetry=False)
    fg = forge(**{GLOBAL: caps(dataProtection=True, hardwareTelemetry=False)})
    pull(fg, was.replace("hardwareTelemetry:\n    enabled: false", "hardwareTelemetry:\n    enabled: true"), was={GLOBAL: was})
    c, _ = page(tmp_path, fg)
    assert box(approve_page(c)) == ""


@pytest.mark.parametrize("main,after", [(caps(dataProtection=True), caps(dataProtection=False)),
                                        ("", caps(dataProtection=False))])
def test_a_layers_own_file_that_turns_it_off_is_named(tmp_path, main, after):
    fg = forge(**{PLATFORM: main})
    pull(fg, after, path=PLATFORM)
    c, _ = page(tmp_path, fg)
    assert box(approve_page(c)) == (f"This change turns Backups and restores off for the layer that reads {PLATFORM}. "
                                    "Read the exact change first.")


def test_removing_the_line_that_kept_it_on_counts(tmp_path):
    fg = forge(**{GLOBAL: caps(dataProtection=False), PLATFORM: caps(dataProtection=True)})
    pull(fg, "addressPool: {}\n", path=PLATFORM)
    c, _ = page(tmp_path, fg)
    assert PLATFORM in box(approve_page(c))


def test_what_cannot_be_read_is_said_not_guessed(tmp_path):
    fg = forge(**{GLOBAL: ON})
    pull(fg, "capabilities: [\n")
    c, _ = page(tmp_path, fg)
    t = box(approve_page(c))
    assert t.startswith("The console could not tell whether this change turns off Single sign-on, Backups and restores or "
                        "Network isolation.") and t.endswith("Read the exact change first.")


def test_an_unexpected_error_in_the_check_still_shows_the_diff_and_approve(tmp_path, monkeypatch):
    from app import forge as fm

    def broken(*a, **k):
        raise KeyError("sha")
    monkeypatch.setattr(fm.Forge, "turns_off", broken)
    fg = forge(**{GLOBAL: ON})
    pull(fg, ON)
    c, _ = page(tmp_path, fg)
    t = approve_page(c)
    assert "could not tell" in box(t) and "diff --git" in t and 'type="submit"' in t


def test_a_diff_the_page_cuts_is_still_read_whole(tmp_path, monkeypatch):
    from app import forge as fm
    monkeypatch.setattr(fm, "DIFF_MAX", 60)
    fg = forge(**{GLOBAL: ON})
    pull(fg, ON.replace("dataProtection:\n    enabled: true", "dataProtection:\n    enabled: false"))
    fg.pulls[9]["diff"] = "diff --git a/README.md b/README.md\n" + "+x\n" * 50 + fg.pulls[9]["diff"]
    c, _ = page(tmp_path, fg)
    assert "turns Backups and restores off" in box(approve_page(c))
