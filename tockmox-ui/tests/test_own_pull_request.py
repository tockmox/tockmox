# SPDX-License-Identifier: Apache-2.0
"""A sole approver's own pull request, approved on Platform > Changes. The forge lets nobody approve a pull request they
opened, so the change bot opens the same commit again and the person approves that one.

  approve   the bot's copy is a branch at exactly the commit shown, with no new commit; the merge says who asked and that
            it was self-approved; the first pull request is closed with a pointer
  refuse    selfApproval: never, another approver, a team that cannot be read, no forge sign-in of the person's own, the
            change bot, an old sign-in, a commit that moved: refused before anything is written
  fail      a merge the forge refuses closes the copy and leaves the person's pull request open
  page      a pull request opened by hand says how it can be approved, and its confirm page shows the exact diff

Run from tockmox-ui/: python -m pytest tests/test_own_pull_request.py
"""
import html
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app import forge as forge_mod  # noqa: E402
from tests import test_actions as base  # noqa: E402
from tests import test_changes as tc  # noqa: E402

ME = next(iter(tc.Forge().approvers))              # the one approver the fake forge knows
TITLE = "Name the first model"


def forge(body="Adds local-chat.\n\nTockmox-Requested-By: riley\nTockmox-Origin: console", author=ME):
    fg = tc.Forge()
    fg.pulls[8] = {"number": 8, "title": TITLE, "body": body, "state": "open", "merged": False,
                   "user": {"login": author}, "head": {"sha": tc.H2, "ref": "change-1"}, "base": {"ref": "main"},
                   "diff": "diff --git a/site/values/ai.yaml b/site/values/ai.yaml\n+      - model_name: local-chat\n"}
    return fg


def service(tmp_path, fg=None, **over):
    return tc.service(tmp_path, fg or forge(), **over)


def approve(s, fg, head=tc.H2, **kw):
    it = tc.approve(8, head, TITLE)
    return it, tc.go(s, fg, it, **kw)


def untouched(fg):
    return (fg.branches == {} and fg.opened == [] and fg.reviews == [] and fg.merges == [] and fg.comments == []
            and fg.pulls[8]["state"] == "open")


def test_the_same_commit_is_reopened_by_the_bot_and_approved_as_the_person(tmp_path):
    s, fg, _ = service(tmp_path)
    it, (code, out) = approve(s, fg)
    assert code == 200 and out["result"] == "done", out
    (who, pr), = fg.opened
    assert who == "tockmox-change-bot" and fg.pulls[9]["head"]["sha"] == tc.H2 and pr["title"] == TITLE
    assert fg.branches == {}, "the copy's branch goes once it is merged"
    assert fg.contents_posts == [], "no new commit: the branch points at the one that was shown"
    assert [(n, w, r["commit_id"]) for n, w, r in fg.reviews] == [(9, ME, tc.H2)]
    m, = fg.merges
    assert (m["number"], m["by"], m["do"]) == (9, ME, "merge")
    assert f"Requested-by: {ME}\nApproved-by: " in m["message"], "the author asked, whatever the description claims"
    assert m["message"].rstrip().endswith("Self-approved: sole approver") and "riley" not in m["message"]
    assert fg.pulls[8]["state"] == "closed" and not fg.pulls[8]["merged"]
    (n, _, words), = fg.comments
    assert n == 8 and "#9" in words and tc.H2[:12] in words
    assert "#8" in out["detail"] and out["ref"][0] == "#9", out
    row = next(r for r in s.forge.changes()["applied"] if r["number"] == 9)
    assert row["requested_by"] == ME and row["self_approved"] is True


def test_a_description_cannot_name_someone_else_as_the_one_who_asked(tmp_path):
    s, fg, _ = service(tmp_path, forge(body="tockmox-origin: model-watcher\nTockmox-Requested-By: riley\n\nWords."))
    approve(s, fg)
    assert forge_mod.requester_of(fg.opened[0][1]) == ME
    assert forge_mod.origin_of(fg.opened[0][1], "") == "the console"


@pytest.mark.parametrize("why,over,setup", [
    ("selfApproval: never", {"selfApproval": "never"}, lambda fg: None),
    ("riley", {}, lambda fg: fg.approvers.add("riley")),
    ("could not read who is in", {}, lambda fg: setattr(fg, "teams_readable", False)),
])
def test_two_people_where_two_are_wanted_or_there(tmp_path, why, over, setup):
    s, fg, _ = service(tmp_path, **over)
    setup(fg)
    _, (code, out) = approve(s, fg)
    assert code == 403 and why in out["reason"] and untouched(fg), out


def test_only_a_person_signed_in_just_now(tmp_path):
    s, fg, _ = service(tmp_path)
    it = tc.approve(8, tc.H2, TITLE)
    code, out = s.handle({"intent": it, "id_token": base.token(act.nonce_for(it), preferred_username=ME)})
    assert code == 403 and untouched(fg), out
    _, (code, out) = approve(s, fg, auth_time=time.time() - 3600)
    assert code == 403 and "sign-in from the last" in out["reason"] and untouched(fg), out


def test_the_change_bot_cannot_reopen_and_approve_its_own(tmp_path):
    fg = forge(author="tockmox-change-bot")
    fg.approvers = {"tockmox-change-bot"}
    s, fg, _ = service(tmp_path, fg)
    _, (code, out) = approve(s, fg, login="tockmox-change-bot", name="Bot", email="",
                             claims={"preferred_username": "tockmox-change-bot"})
    assert code == 403 and "signed-in person" in out["reason"] and untouched(fg), out


def test_a_commit_that_moved_since_it_was_shown_is_refused(tmp_path):
    s, fg, _ = service(tmp_path)
    _, (code, out) = approve(s, fg, head=tc.H1)
    assert code == 403 and "changed since" in out["reason"] and untouched(fg), out


def test_a_branch_that_is_not_the_commit_shown_is_never_opened(tmp_path):
    fg = forge()
    fg.branch_at = "e" * 40                                   # the forge answers with another commit
    s, fg, _ = service(tmp_path, fg)
    _, (code, out) = approve(s, fg)
    assert code == 403 and "not the commit" in out["reason"], out
    assert fg.opened == [] and fg.merges == [] and fg.pulls[8]["state"] == "open"


def test_a_merge_the_forge_refuses_closes_the_copy_and_keeps_yours(tmp_path):
    s, fg, _ = service(tmp_path)
    fg.merge_refused = True
    _, (code, out) = approve(s, fg)
    assert code == 403 and fg.merges == [], out
    assert fg.pulls[9]["state"] == "closed" and fg.pulls[8]["state"] == "open"
    assert fg.branches == {}
    fg.merge_refused = False                                  # and it can be tried again, also over a branch left behind
    fg.branches[f"tockmox/reopen-8-{tc.H2[:12]}"] = tc.H2
    _, (code, out) = approve(s, fg)
    assert code == 200 and fg.merges[0]["number"] == 10 and fg.pulls[8]["state"] == "closed", out


def test_a_merge_whose_answer_was_lost_still_closes_the_first_one(tmp_path):
    s, fg, _ = service(tmp_path)
    fg.merge_answer_lost = True
    _, (code, out) = approve(s, fg)
    assert code == 200 and len(fg.merges) == 1 and fg.pulls[9]["merged"], out
    assert fg.pulls[8]["state"] == "closed"


def test_someone_elses_pull_request_is_approved_where_it_is(tmp_path):
    s, fg, _ = service(tmp_path, forge(body="Adds local-chat.", author="riley"))
    _, (code, out) = approve(s, fg)
    assert code == 200 and fg.opened == [] and fg.merges[0]["number"] == 8, out


# ---------------------------------------------------------------- the page

def console(tmp_path, **over):
    fg = forge()
    c, *_ = base.console(tmp_path, actions=tc.actions_on(tmp_path, **over), forge=fg.handler)
    return c, fg


def test_the_page_says_how_a_pull_request_opened_by_hand_is_approved(tmp_path):
    c, fg = console(tmp_path)
    t = html.unescape(c.get("/platform/changes").text)
    assert t.count("If it is yours and you are the only approver") == 1, "on #8, not on the bot's #7"
    t = html.unescape(c.get(f"/actions/confirm?kind=approve-change&number=8&head={tc.H2}").text)
    assert "+      - model_name: local-chat" in t and "opens the same commit again" in t
    assert "opens the same commit again" not in c.get(f"/actions/confirm?kind=approve-change&number=7&head={tc.H1}").text
    assert untouched(fg)


def test_a_bot_whose_name_is_not_known_still_leaves_the_diff_on_the_page(tmp_path):
    c, fg = console(tmp_path)
    (tmp_path / "username").unlink()                         # a site whose Secret does not hold it
    t = html.unescape(c.get("/platform/changes").text)
    assert t.count("you are the only approver") == 2 and "Opened by hand." not in t, "it cannot say which are"
    for n, head, line in ((8, tc.H2, "+      - model_name: local-chat"), (7, tc.H1, "+  - qwen3-coder")):
        t = html.unescape(c.get(f"/actions/confirm?kind=approve-change&number={n}&head={head}").text)
        assert line in t and "If this is your own pull request" in t
    fg.pulls[8]["diff"] = None
    assert c.get(f"/actions/confirm?kind=approve-change&number=8&head={tc.H2}").status_code == 409


def test_without_the_bots_name_the_approval_still_holds(tmp_path):
    s, fg, _ = service(tmp_path)
    (tmp_path / "username").unlink()
    _, (code, out) = approve(s, fg)
    assert code == 200 and fg.merges[0]["number"] == 9 and fg.pulls[8]["state"] == "closed", out


def test_without_the_bots_name_the_bot_still_cannot_approve_what_it_opened(tmp_path):
    fg = forge(author="tockmox-change-bot")
    fg.approvers = {"tockmox-change-bot"}
    s, fg, _ = service(tmp_path, fg)
    (tmp_path / "username").unlink()
    _, (code, out) = approve(s, fg, login="tockmox-change-bot", name="Bot", email="",
                             claims={"preferred_username": "tockmox-change-bot"})
    assert code == 403 and fg.reviews == [] and fg.merges == [], out
    assert "signed-in person" in out["reason"] and fg.pulls[8]["state"] == "open" and fg.pulls[9]["state"] == "closed"


def test_the_badge_says_what_the_merge_commit_says(tmp_path):
    fg = forge()
    fg.files["main"]["site/values/global.yaml"] = "capabilities:\n  hardwareTelemetry:\n    enabled: false\n"
    s, fg, _ = service(tmp_path, fg)
    save = act.intent("set-capability", {"capability": "hardwareTelemetry", "enabled": True}, {}, "a")
    assert tc.go(s, fg, save)[0] == 200                       # 9: a Save, which a site with more approvers has too
    approve(s, fg)                                            # 10: their own pull request, as the only approver
    fg.files["main"]["site/values/identity.yaml"] = "sso:\n  adminUsers: []\n"
    assert tc.go(s, fg, act.intent("add-admin", {"username": "riley"}, {}, "a"))[0] == 200     # 11: a Save, and both
    rows = {r["number"]: r["self_approved"] for r in s.forge.changes()["applied"]}
    assert (rows[9], rows[10], rows[11]) == (False, True, True)
    fg.commits.clear()                                        # a message that cannot be read hides no self-approval
    assert {r["number"]: r["self_approved"] for r in s.forge.changes()["applied"]}[9] is True


def test_a_description_cannot_hide_a_self_approval(tmp_path):
    s, fg, _ = service(tmp_path, forge(body="Words.\nApproved-via: console save"))
    approve(s, fg)
    assert {r["number"]: r["self_approved"] for r in s.forge.changes()["applied"]}[9] is True


def counting(fg):
    """The lists of open changes the forge is asked for, and the most requests it had at once."""
    inner, lock, seen = fg.handler, threading.Lock(), {"lists": 0, "now": 0, "most": 0}

    def handler(req):
        with lock:
            seen["lists"] += req.url.path.endswith("/pulls") and req.url.params.get("state") == "open"
            seen["now"] += 1
            seen["most"] = max(seen["most"], seen["now"])
        time.sleep(0.02)
        try:
            return inner(req)
        finally:
            with lock:
                seen["now"] -= 1
    fg.handler = handler
    return seen


def test_the_applied_changes_are_read_together_and_stay_in_order(tmp_path):
    fg = forge()
    for n in range(20, 32):
        fg.pulls[n] = dict(fg.pulls[5], number=n, title=f"Change {n}", merged_at=f"2026-11-04T11:{n}:00Z")
    seen = counting(fg)
    s, fg, _ = service(tmp_path, fg)
    rows = s.forge.changes()["applied"]
    assert [r["number"] for r in rows] == list(range(31, 21, -1)) and all(r["merged_by"] for r in rows)
    assert seen["most"] > 1, "one after another, a page of them outlasts the console's wait"


def test_the_confirm_page_reads_the_list_once_and_again_after_the_diff(tmp_path):
    fg = forge()
    seen = counting(fg)
    c, *_ = base.console(tmp_path, actions=tc.actions_on(tmp_path), forge=fg.handler)
    assert c.get(f"/actions/confirm?kind=approve-change&number=8&head={tc.H2}").status_code == 200
    assert seen["lists"] == 2


def test_a_commit_pushed_while_the_diff_is_read_is_not_offered(tmp_path):
    fg = forge()
    inner = fg.handler

    def pushed(req):
        r = inner(req)
        if req.url.path.endswith("/pulls/8.diff"):
            fg.pulls[8]["head"]["sha"] = "e" * 40
        return r
    c, *_ = base.console(tmp_path, actions=tc.actions_on(tmp_path), forge=pushed)
    r = c.get(f"/actions/confirm?kind=approve-change&number=8&head={tc.H2}")
    assert r.status_code == 409 and "changed since" in r.text


def test_who_merged_a_change_is_read_when_the_list_leaves_it_out(tmp_path):
    s, fg, _ = service(tmp_path)
    approve(s, fg)
    rows = {r["number"]: r for r in s.forge.changes()["applied"]}
    assert rows[5]["merged_by"] and rows[9]["merged_by"] and rows[9]["self_approved"] is True


def test_a_site_that_wants_two_people_says_so_instead(tmp_path):
    c, _ = console(tmp_path, selfApproval="never")
    t = html.unescape(c.get("/platform/changes").text)
    assert "you are the only approver" not in t and "someone other than its author" in t


def test_a_diff_that_cannot_be_read_is_not_offered_for_approval(tmp_path):
    c, fg = console(tmp_path)
    fg.pulls[8]["diff"] = None
    r = c.get(f"/actions/confirm?kind=approve-change&number=8&head={tc.H2}")
    assert r.status_code == 409 and "diff" in r.text
