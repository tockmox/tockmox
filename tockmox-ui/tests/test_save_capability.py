# SPDX-License-Identifier: Apache-2.0
"""Platform > Capabilities: Save is the approval for the eight capability switches.

  save     the confirm panel's Save opens the change as the change bot, approves it as the signed-in person and merges
           it: one change commit by the bot, one merge commit whose Approved-by names the person, and the row says it
           was applied
  refuse   a service token, a bearer token with no forge sign-in, or the change bot's own token is not a person and
           can only propose: it is refused, nothing is opened, and Activity shows the refusal
  close    a merge the forge refuses closes the change Save opened, so nothing is left waiting
  own      Save approves only the commit it made itself: a change already open is not approved, and neither is one
           whose head moved after Save opened it
  closed   a value outside the eight, or anything but true or false, is refused with nothing written

Run from tockmox-ui/: python -m pytest tests/test_save_capability.py
"""
import base64
import itertools
import sys
import time
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app import forge as forge_mod  # noqa: E402
from tests import test_actions as base  # noqa: E402
from tests import test_changes as tc  # noqa: E402

GLOBAL = "site/values/global.yaml"
GLOBAL_TEXT = "global:\n  siteForge: built-in\ncapabilities:\n  hardwareTelemetry:\n    enabled: false\n"


def forge():
    fg = tc.Forge()
    fg.files["main"][GLOBAL] = GLOBAL_TEXT
    return fg


def save(s, fg, cap="hardwareTelemetry", enabled=True, **kw):
    it = act.intent("set-capability", {"capability": cap, "enabled": enabled}, {}, "a")
    return it, tc.go(s, fg, it, **kw)


def test_set_capability_acts_as_the_person_in_the_forge():
    assert "set-capability" in act.FORGE_PERSON_KINDS


def test_one_save_is_one_change_commit_by_the_bot_and_one_merge_naming_the_person(tmp_path):
    s, fg, kube = tc.service(tmp_path, forge())
    it, (code, out) = save(s, fg)
    assert code == 200 and out["result"] == "done", out
    assert [who for who, _ in fg.contents_posts] == ["tockmox-change-bot"]
    assert [who for who, _ in fg.opened] == ["tockmox-change-bot"]
    text = base64.b64decode(fg.contents_posts[0][1]["files"][0]["content"]).decode()
    assert "hardwareTelemetry:\n    enabled: true" in text
    assert [(r[1], r[2]["event"]) for r in fg.reviews] == [("jeff", "APPROVED")]
    assert len(fg.merges) == 1
    m = fg.merges[0]
    assert (m["by"], m["do"]) == ("jeff", "merge")
    assert "Approved-by: Jeff <jeff@example.com>" in m["message"] and "Requested-by: jeff" in m["message"]
    n = fg.opened and max(fg.pulls)
    assert fg.pulls[n]["merged"] is True
    row = s.activity.find(it["key"])
    assert row["result"] == "done" and "merged as" in row["detail"]
    assert "p-jeff" not in str(kube.cm), "the person's token is never kept"


def test_a_bearer_token_with_no_forge_sign_in_can_only_propose_and_is_refused_on_activity(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    it = act.intent("set-capability", {"capability": "hardwareTelemetry", "enabled": True}, {}, "a")
    code, out = s.handle({"intent": it, "id_token": base.token(act.nonce_for(it), preferred_username="jeff"),
                          "forge": {"code": tc.BOT_TOKEN, "verifier": "", "redirect_uri": ""}})
    assert code == 403 and out["result"] == "refused", out
    assert fg.opened == [] and fg.contents_posts == [] and fg.reviews == [] and fg.merges == []
    row = s.activity.find(it["key"])
    assert row["result"] == "failed" and row["detail"], row


def test_the_change_bots_own_token_is_refused_and_shown_on_activity(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    it, (code, out) = save(s, fg, login="tockmox-change-bot", name="Bot", email="",
                           claims={"preferred_username": "tockmox-change-bot"})
    assert code == 403 and "change bot" in out["reason"], out
    assert fg.opened == [] and fg.contents_posts == [] and fg.merges == []
    assert s.activity.find(it["key"])["result"] == "failed"


def test_without_the_bots_name_a_save_by_the_bot_still_approves_nothing(tmp_path):
    fg = forge()
    fg.approvers = {"tockmox-change-bot"}                  # so that only the console's own check is in the way
    s, fg, _ = tc.service(tmp_path, fg)
    (tmp_path / "username").unlink()                       # a site whose Secret does not hold it
    it, (code, out) = save(s, fg, login="tockmox-change-bot", name="Bot", email="",
                           claims={"preferred_username": "tockmox-change-bot"})
    assert code == 403 and "only a signed-in person can save" in out["reason"], out
    assert fg.reviews == [] and fg.merges == [] and fg.pulls[max(fg.pulls)]["state"] == "closed" and fg.branches == {}


def test_a_merge_the_forge_refuses_closes_the_change_save_opened(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    fg.approvers = {"dawn"}                           # jeff's approval will not count: the merge is refused
    it, (code, out) = save(s, fg)
    assert code == 403 and "branch rule is not met" in out["reason"], out
    assert fg.merges == []
    n = max(fg.pulls)
    assert fg.pulls[n]["state"] == "closed" and not fg.pulls[n]["merged"], "nothing is left waiting"
    assert s.activity.find(it["key"])["result"] == "failed"


def test_on_off_and_on_again_is_three_saves(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    for n, on in enumerate((True, False, True), 1):
        it, (code, out) = save(s, fg, enabled=on)
        assert code == 200 and out["result"] == "done", (n, out)
        assert len(fg.merges) == n and fg.branches == {}, "its branch goes once it is merged"
    assert "hardwareTelemetry:\n    enabled: true" in fg.files["main"][GLOBAL]
    assert len({b["new_branch"] for _, b in fg.contents_posts}) == 3


def test_a_save_that_failed_can_be_tried_again(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    fg.approvers = set()
    it, (code, out) = save(s, fg)
    assert code == 403 and fg.branches == {}, "a closed Save leaves no branch"
    fg.approvers = tc.Forge().approvers
    it, (code, out) = save(s, fg)
    assert code == 200 and len(fg.merges) == 1, out


def test_a_branch_the_forge_would_not_delete_does_not_stop_the_next_save(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    s.forge._drop = lambda branch: None
    for on in (True, False, True):
        it, (code, out) = save(s, fg, enabled=on)
        assert code == 200, out
    assert len(fg.branches) == 3


def merging(tmp_path, monkeypatch, answer):
    """A Save against a forge whose merge calls go through answer(n, merge): n counts from 1, merge() merges."""
    fg, count, tries = forge(), itertools.count(1), []
    inner = fg.handler

    def handler(req):
        if not req.url.path.endswith("/merge"):
            return inner(req)
        tries.append(next(count))
        return answer(tries[-1], lambda: inner(req))
    fg.handler = handler
    monkeypatch.setattr(forge_mod.time, "sleep", lambda s: None)
    s, fg, _ = tc.service(tmp_path, fg)
    it, (code, out) = save(s, fg)
    return fg, tries, code, out


def test_a_merge_whose_answer_was_lost_is_a_save_that_happened(tmp_path, monkeypatch):
    def lost(n, merge):
        merge()
        raise httpx.ReadTimeout("lost")
    fg, tries, code, out = merging(tmp_path, monkeypatch, lost)
    assert code == 200 and out["result"] == "done" and out["mode"] == "save", out
    assert "answer was lost" in out["detail"] and len(fg.merges) == 1 and tries == [1]
    assert fg.pulls[max(fg.pulls)]["merged"] and fg.branches == {}
    assert "enabled: true" in fg.files["main"][GLOBAL]


def test_a_forge_still_checking_the_change_is_asked_again(tmp_path, monkeypatch):
    busy = httpx.Response(405, json={"message": "Please try again later"})
    fg, tries, code, out = merging(tmp_path, monkeypatch, lambda n, merge: merge() if n == 3 else busy)
    assert code == 200 and tries == [1, 2, 3] and len(fg.merges) == 1, out


@pytest.mark.parametrize("words,times", [("Please try again later", 11), ("Does not have enough approvals", 1)])
def test_a_merge_that_stays_refused_ends_and_leaves_nothing_waiting(tmp_path, monkeypatch, words, times):
    fg, tries, code, out = merging(tmp_path, monkeypatch, lambda n, merge: httpx.Response(405, json={"message": words}))
    assert code == 403 and len(tries) == times and fg.merges == [], out
    assert fg.pulls[max(fg.pulls)]["state"] == "closed" and fg.branches == {}


def planned_branch(s, fg):
    """The branch name a Save of this change gives, read from a Save on another copy of the same site."""
    save(s, fg)
    return fg.contents_posts[0][1]["new_branch"]


@pytest.mark.parametrize("diff", ["", f"diff --git a/{GLOBAL} b/{GLOBAL}\n+    enabled: true\n"])
def test_a_change_already_open_on_that_branch_is_not_approved_by_save(tmp_path, diff):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    s0, fg0, _ = tc.service(tmp_path / "a", forge())
    branch = planned_branch(s0, fg0)
    s, fg, _ = tc.service(tmp_path / "b", forge())
    other = "e" * 40
    fg.files[other] = {**fg.files["main"], GLOBAL: GLOBAL_TEXT.replace("false", "true"), "README.md": "# more\n"}
    fg.pulls[8] = {"number": 8, "title": "Turn on", "body": "", "state": "open", "merged": False,
                   "user": {"login": "tockmox-change-bot"}, "head": {"sha": other, "ref": branch},
                   "base": {"ref": "main"}, "diff": diff}
    it, (code, out) = save(s, fg)
    assert code == 403 and "#8" in out["reason"] and "Platform > Changes" in out["reason"], out
    assert fg.reviews == [] and fg.merges == [] and fg.contents_posts == []
    assert fg.pulls[8]["state"] == "open", "somebody else's change is left as it was"
    assert s.activity.find(it["key"])["result"] == "failed"


def test_a_head_that_moved_after_save_opened_the_change_is_not_approved(tmp_path):
    fg = forge()
    inner = fg.handler

    def moved(req):
        r = inner(req)
        if req.method == "POST" and req.url.path.endswith("/pulls"):
            fg.pulls[max(fg.pulls)]["head"]["sha"] = "d" * 40
        return r
    fg.handler = moved
    s, fg, _ = tc.service(tmp_path, fg)
    it, (code, out) = save(s, fg)
    assert code == 403 and "changed since" in out["reason"], out
    assert fg.reviews == [] and fg.merges == []
    assert fg.pulls[max(fg.pulls)]["state"] == "closed"


def test_selfapproval_never_turns_save_into_propose_and_the_change_waits(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge(), selfApproval="never")
    it, (code, out) = save(s, fg)
    assert code == 200 and out["result"] == "done", out
    assert out.get("mode") == "propose", out
    assert [who for who, _ in fg.opened] == ["tockmox-change-bot"]
    assert fg.reviews == [] and fg.merges == [], "nobody approved it: it waits for someone else"
    n = max(fg.pulls)
    assert fg.pulls[n]["state"] == "open" and not fg.pulls[n]["merged"]
    row = s.activity.find(it["key"])
    assert row["result"] == "done" and "Opened a change" in row["summary"], row


def test_the_merge_says_it_was_a_console_save(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    it, (code, out) = save(s, fg)
    assert code == 200, out
    msg = fg.merges[0]["message"]
    assert "Approved-via: console save" in msg and "Self-approved" not in msg
    assert msg.rstrip().endswith("Approved-via: console save")


def test_an_approval_on_the_changes_page_does_not_say_console_save(tmp_path):
    s, fg, _ = tc.service(tmp_path)
    code, out = tc.go(s, fg, tc.approve())
    assert code == 200, out
    assert "Approved-via" not in fg.merges[0]["message"]


def test_save_needs_a_sign_in_from_the_last_five_minutes(tmp_path, capsys):
    assert act.step_up("set-capability")
    s, fg, _ = tc.service(tmp_path, forge())
    it, (code, out) = save(s, fg, auth_time=time.time() - 3600)
    assert code == 403 and "sign-in from the last" in out["reason"], out
    assert fg.opened == [] and fg.contents_posts == [] and fg.reviews == [] and fg.merges == []
    assert '"result":"refused"' in capsys.readouterr().out, "the refusal is in the audit log"


# ---------------------------------------------------------------- the panel

def panel(tmp_path, **over):
    fg = forge()
    c, csrf, idp, am, kube, sent = base.console(tmp_path, actions=tc.actions_on(tmp_path, **over), forge=fg.handler,
                                                extra={"capabilities": {"identity": True, "hardwareTelemetry": False}})
    r = c.get("/actions/confirm?kind=set-capability&capability=hardwareTelemetry&enabled=true")
    assert r.status_code == 200, r.text[:500]
    return r.text, fg


def test_the_panel_says_save_is_the_approval_and_nobody_else_is_asked(tmp_path):
    t, fg = panel(tmp_path)
    assert ">Save</button>" in t and "Nobody else is asked" in t
    assert "sign-in from the last 5 minutes" in t
    assert fg.opened == []


def test_the_panel_reads_propose_before_the_click_when_selfapproval_is_never(tmp_path):
    t, fg = panel(tmp_path, selfApproval="never")
    assert ">Propose</button>" in t and ">Save</button>" not in t
    assert "another approver" in t and "Nobody else is asked" not in t
    assert fg.opened == [], "the page knows before the click; nothing is opened to be refused"


@pytest.mark.parametrize("target", [
    {"capability": "backups", "enabled": True},
    {"capability": "dataProtection", "enabled": "true"},
    {"capability": "dataProtection", "enabled": True, "layer": "platform"},
])
def test_a_value_outside_the_eight_is_refused_with_nothing_written(tmp_path, target):
    s, fg, _ = tc.service(tmp_path, forge())
    it = act.intent("set-capability", target, {}, "a")
    code, out = tc.go(s, fg, it)
    assert code == 403 and "one of the eight" in out["reason"], out
    assert fg.opened == [] and fg.contents_posts == [] and fg.reviews == [] and fg.merges == []
