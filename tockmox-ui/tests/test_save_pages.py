# SPDX-License-Identifier: Apache-2.0
"""Save is the approval on every page that renders a small change, not only on Capabilities.

  kinds    a models or inference-node change, Make an administrator, a console feature and Give to a role each open the
           change as the change bot, approve it as the signed-in person and merge it, in one step
  propose  a site with selfApproval: never keeps two people: the same button opens the change and it waits
  person   without the person's own forge sign-in, or with the change bot's token, nothing is opened or approved
  held     an open change to the same setting is decided first; one that is only behind main is not in the way
  two step an upgrade and a revert still open a change that waits on Platform > Changes

Run from tockmox-ui/: python -m pytest tests/test_save_pages.py
"""
import base64
import html
import re
import sys
import time
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app import actions_routes as routes  # noqa: E402
from tests import test_actions as base  # noqa: E402
from tests import test_changes as tc  # noqa: E402
from tests import test_open_change as oc  # noqa: E402

ME = next(iter(tc.Forge().approvers))              # the one approver the fake forge knows
KINDS = ["open-change", "add-admin", "set-feature", "assign-job"]
PLATFORM = ("tockmoxUi", "config", "features", "platform")


def target(s, kind):
    return {"open-change": lambda: {"what": "models", "draft": s.stage_draft(oc.draft()),
                                    "title": oc.draft()["title"], "applied": oc.AP},
            "add-admin": lambda: {"username": "riley"},
            "set-feature": lambda: {"feature": "platform", "enabled": True},
            "assign-job": lambda: {"job": "mystery-thing", "role": "continuity"}}[kind]()


def save(s, fg, kind, **kw):
    it = act.intent(kind, target(s, kind), {}, "a")
    return it, tc.go(s, fg, it, **kw)


def untouched(fg):
    return fg.opened == [] and fg.contents_posts == [] and fg.reviews == [] and fg.merges == []


@pytest.mark.parametrize("kind", KINDS)
def test_save_opens_as_the_bot_and_approves_and_merges_as_the_person(tmp_path, kind):
    s, fg, kube = oc.service(tmp_path)
    it, (code, out) = save(s, fg, kind)
    assert code == 200 and out["result"] == "done" and out["mode"] == "save", out
    assert [w for w, _ in fg.contents_posts] == [w for w, _ in fg.opened] == ["tockmox-change-bot"]
    assert [(r[1], r[2]["event"]) for r in fg.reviews] == [(ME, "APPROVED")]
    assert [m["by"] for m in fg.merges] == [ME]
    msg = fg.merges[0]["message"]
    assert f"Requested-by: {ME}" in msg and msg.rstrip().endswith("Approved-via: console save"), msg
    row = s.activity.find(it["key"])
    assert "merged as" in row["detail"] and "Opened a change" not in row["summary"], row
    assert f"p-{ME}" not in str(kube.cm), "the person's token is never kept"


@pytest.mark.parametrize("kind", KINDS)
def test_a_site_that_wants_two_people_still_gets_a_change_that_waits(tmp_path, kind):
    s, fg, _ = tc.service(tmp_path, oc.forge(), selfApproval="never")
    it, (code, out) = save(s, fg, kind)
    assert code == 200 and out["mode"] == "propose", out
    assert len(fg.opened) == 1 and fg.reviews == [] and fg.merges == []
    assert fg.pulls[max(fg.pulls)]["state"] == "open"
    assert s.activity.find(it["key"])["summary"].startswith("Asked ")


@pytest.mark.parametrize("never", [False, True])
@pytest.mark.parametrize("kind", KINDS)
def test_without_the_persons_own_forge_sign_in_nothing_is_opened(tmp_path, kind, never):
    s, fg, _ = tc.service(tmp_path, oc.forge(), **({"selfApproval": "never"} if never else {}))
    it = act.intent(kind, target(s, kind), {}, "a")
    code, out = s.handle({"intent": it, "id_token": base.token(act.nonce_for(it), preferred_username=ME)})
    assert code == 403 and untouched(fg), out
    _, (code, out) = save(s, fg, kind, login="tockmox-change-bot", name="Bot", email="",
                          claims={"preferred_username": "tockmox-change-bot"})
    assert code == 403 and "signed-in person" in out["reason"] and untouched(fg), out


@pytest.mark.parametrize("kind", [k for k in KINDS if k != "add-admin"])       # that one waits for an approver
def test_a_person_the_forge_does_not_let_approve_leaves_nothing_waiting(tmp_path, kind):
    s, fg, _ = oc.service(tmp_path)
    fg.approvers = {"riley"}
    _, (code, out) = save(s, fg, kind)
    assert code == 403 and "branch rule is not met" in out["reason"], out
    assert fg.merges == [] and fg.pulls[max(fg.pulls)]["state"] == "closed"


@pytest.mark.parametrize("kind", KINDS)
def test_save_needs_a_sign_in_from_the_last_few_minutes(tmp_path, kind):
    s, fg, _ = oc.service(tmp_path)
    _, (code, out) = save(s, fg, kind, auth_time=time.time() - 3600)
    assert code == 403 and "sign-in from the last" in out["reason"] and untouched(fg), out


@pytest.mark.parametrize("readable", [True, False])
def test_making_an_administrator_waits_when_there_is_another_approver(tmp_path, readable):
    s, fg, _ = oc.service(tmp_path)
    fg.approvers.add("riley")
    fg.teams_readable = readable                       # a team that cannot be read may hold someone else
    it, (code, out) = save(s, fg, "add-admin")
    assert code == 200 and out["mode"] == "propose" and "waiting for an approval" in out["detail"], out
    assert len(fg.opened) == 1 and fg.reviews == [] and fg.merges == []
    assert s.activity.find(it["key"])["summary"].startswith("Asked to make")
    _, (code, out) = save(s, fg, "set-feature")
    assert code == 200 and out["mode"] == "save", "the other pages stay one step"


def test_a_sole_approver_making_an_administrator_is_recorded_as_self_approved(tmp_path):
    s, fg, _ = oc.service(tmp_path)
    save(s, fg, "add-admin")
    assert "Self-approved: sole approver\nApproved-via: console save" in fg.merges[0]["message"]


def test_an_approver_who_joins_during_the_save_stops_it(tmp_path, monkeypatch):
    s, fg, _ = oc.service(tmp_path)
    monkeypatch.setattr(s.forge, "only_approver", lambda *a: True)
    fg.approvers.add("riley")
    _, (code, out) = save(s, fg, "add-admin")
    assert code == 403 and "riley" in out["reason"] and fg.merges == [] and fg.reviews == [], out


def open_pull(fg, text, base_text=None):
    """An open change by the change bot whose head says `text` in ai.yaml, cut from a main that said base_text."""
    fg.files["b" * 40] = dict(fg.files["main"], **{oc.AI: text})
    fg.pulls[8] = {"number": 8, "title": "Admit a model", "body": "", "state": "open", "merged": False,
                   "user": {"login": "tockmox-change-bot"}, "head": {"sha": "b" * 40, "ref": "watch/a"},
                   "base": {"ref": "main"}, "diff": f"diff --git a/{oc.AI} b/{oc.AI}\n+x\n"}
    if base_text is not None:
        fg.files["c" * 40] = dict(fg.files["main"], **{oc.AI: base_text})
        fg.pulls[8]["merge_base"] = "c" * 40


def with_platform(text, on):
    doc = yaml.safe_load(text)
    doc["tockmoxUi"] = {"enabled": True, "config": {"features": {"platform": {"enabled": on}}}}
    return yaml.safe_dump(doc)


def test_an_open_change_to_the_same_setting_is_decided_first(tmp_path):
    fg = oc.forge()
    open_pull(fg, with_platform(fg.files["main"][oc.AI], True), fg.files["main"][oc.AI])
    s, fg, _ = oc.service(tmp_path, fg)
    _, (code, out) = save(s, fg, "set-feature")
    assert code == 403 and "#8" in out["reason"] and "Nothing was written" in out["reason"], out
    assert untouched(fg)


def test_an_open_change_that_is_only_behind_main_does_not_hold_a_save(tmp_path):
    fg = oc.forge()
    old = fg.files["main"][oc.AI]
    open_pull(fg, old + "# its own edit\n", old)                       # it never named the setting ...
    fg.files["main"][oc.AI] = with_platform(old, False)                # ... which main has gained since it was opened
    s, fg, _ = oc.service(tmp_path, fg)
    _, (code, out) = save(s, fg, "set-feature")
    assert code == 200 and out["mode"] == "save", out


def test_a_file_that_moved_since_it_was_applied_is_refused_by_save_too(tmp_path):
    fg = oc.forge()
    fg.files["main"][oc.AI] += "# merged since\n"
    s, fg, _ = oc.service(tmp_path, fg)
    _, (code, out) = save(s, fg, "open-change")
    assert code == 403 and "since Argo CD last applied it" in out["reason"] and untouched(fg), out


def test_an_upgrade_and_a_revert_stay_two_steps():
    assert "bump-release" not in act.SAVE_KINDS and "revert-change" not in act.SAVE_KINDS
    # TEST EDITED: the application switch is a new Save kind. set-app joins the Save kinds; it is tested in test_apps_switch.py
    assert set(KINDS) | {"set-capability", "set-app"} == set(act.SAVE_KINDS)


# ---------------------------------------------------------------- the console

@pytest.mark.parametrize("never,button,words", [(False, "Turn on", "Nobody else is asked"),
                                                (True, "Propose", "another approver")])
def test_the_panel_says_save_or_propose_before_the_click(tmp_path, never, button, words):
    _panel(tmp_path, never, button, words, "set-feature&feature=platform&enabled=true", "+            enabled: true")


@pytest.mark.parametrize("never,button,words", [(False, "Save", "This can take a second person"),
                                                (True, "Propose", "another approver")])
def test_the_administrator_panel_says_when_it_waits(tmp_path, never, button, words):
    _panel(tmp_path, never, button, words, "add-admin&username=riley", "+    - riley")


def _panel(tmp_path, never, button, words, query, line):
    a = tc.actions_on(tmp_path, **({"selfApproval": "never"} if never else {}))
    c, csrf, idp, fg, sent = oc.ui(tmp_path, actions=a)
    t = html.unescape(c.get(f"/actions/confirm?kind={query}").text)
    assert f'type="submit">{button}</button>' in t and words in t and line.strip("+ ") in t
    assert "The history will name you as the person who" in t and untouched(fg)


def test_a_models_change_is_saved_through_both_sign_ins(tmp_path, monkeypatch):
    waits, real = [], routes.httpx.Client
    monkeypatch.setattr(routes.httpx, "Client", lambda **kw: waits.append(kw.get("timeout")) or real(**kw))
    c, csrf, idp, fg, sent = oc.ui(tmp_path)
    form = {"csrf": csrf, "cid": oc.CANDS[0]["id"]}
    r = c.get(c.post("/models/propose", data=dict(form, fmt="open")).headers["location"])
    res = oc.follow(c, idp, r, fg)
    assert res.status_code == 200 and "merged as" in res.text and "Opened a change" not in res.text, res.text
    assert [m["by"] for m in fg.merges] == [ME] and sent[-1]["intent"]["kind"] == "open-change"
    assert max(w for w in waits if isinstance(w, (int, float))) >= 60, "a Save outlasts a forge that is still checking"
    text = base64.b64decode(fg.contents_posts[0][1]["files"][0]["content"]).decode()
    assert "masterKeySecret: tockmox-litellm   # rotated by hand" in text
    assert re.search(r"Approved-via: console save\s*$", fg.merges[0]["message"])
