# SPDX-License-Identifier: Apache-2.0
"""Platform > Capabilities: Save is the approval for the eight capability switches.

  save     the confirm panel's Save opens the change as the change bot, approves it as the signed-in person and merges
           it: one change commit by the bot, one merge commit whose Approved-by names the person, and the row says it
           was applied
  refuse   a service token, a bearer token with no forge sign-in, or the change bot's own token is not a person and
           can only propose: it is refused, nothing is opened, and Activity shows the refusal
  close    a merge the forge refuses closes the change Save opened, so nothing is left waiting
  closed   a value outside the eight, or anything but true or false, is refused with nothing written

Run from tockmox-ui/: python -m pytest tests/test_save_capability.py
"""
import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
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


def test_a_merge_the_forge_refuses_closes_the_change_save_opened(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge())
    fg.approvers = {"dawn"}                           # jeff's approval will not count: the merge is refused
    it, (code, out) = save(s, fg)
    assert code == 403 and "branch rule is not met" in out["reason"], out
    assert fg.merges == []
    n = max(fg.pulls)
    assert fg.pulls[n]["state"] == "closed" and not fg.pulls[n]["merged"], "nothing is left waiting"
    assert s.activity.find(it["key"])["result"] == "failed"


def test_selfapproval_never_still_refuses_and_closes(tmp_path):
    s, fg, _ = tc.service(tmp_path, forge(), selfApproval="never")
    it, (code, out) = save(s, fg)
    assert code == 403 and "selfApproval: never" in out["reason"], out
    assert fg.merges == [] and fg.pulls[max(fg.pulls)]["state"] == "closed"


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
