# SPDX-License-Identifier: Apache-2.0
"""What the console says when the site forge does not answer, or cannot merge a change, or has many declined changes.

  sign-in    a Save while the forge does not answer says so (not answering, nothing done); a site with no sign-in
             configured keeps its words
  approve    a change that conflicts with main is said to conflict at once: no wait, no approval written, and not the
             approvers team's words
  applied    Recently applied lists the last ten applied changes even after twenty declined ones

The fake forge is tests/test_changes.py's, with the two answers the real one gives here: a conflicting change is refused
with "Please try again later" while the forge checks it, and a closed-changes page honours its page and limit.
Run from tockmox-ui/: python -m pytest tests
"""
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from app import forge as forge_mod  # noqa: E402
from tests import test_changes as tc  # noqa: E402
from tests import test_save_flow as sf  # noqa: E402

CONFIRM = "/actions/confirm?kind=set-capability&capability=hardwareTelemetry&enabled=true"
NO_SIGN_IN = "the console has no sign-in to the site forge configured"


def closed(n, merged, when):
    pr = {"number": n, "title": f"Change {n}", "state": "closed", "merged": merged, "body": "Adds a.",
          "user": {"login": "tockmox-change-bot"}, "head": {"sha": "9" * 40, "ref": f"change-{n}"},
          "base": {"ref": "main"}, "created_at": when, "updated_at": when}
    if merged:
        pr.update(merged_at=when, merge_commit_sha=tc.M0, merged_by={"login": "reviewer", "full_name": "Reviewer"})
    return pr


class Conflicting(tc.Forge):
    """The change is in conflict with main: the forge refuses its merge with "Please try again later", as it does
    while it is still checking, and the change says it cannot merge."""

    def handler(self, req):
        if req.method == "POST" and req.url.path.endswith("/pulls/7/merge") and self.pulls[7]["mergeable"] is False:
            return httpx.Response(405, json={"message": "Please try again later"})
        return super().handler(req)


class Busy(tc.Forge):
    """Twenty-five declined changes are the newest closed ones; the applied ones come after them, as the forge lists them."""

    def handler(self, req):
        r = super().handler(req)
        if req.method == "GET" and req.url.path == f"/api/v1/repos/{tc.REPO}/pulls" and req.url.params.get("state") == "closed":
            page, limit = int(req.url.params.get("page", 1)), int(req.url.params.get("limit", 30))
            return httpx.Response(200, json=r.json()[(page - 1) * limit:page * limit])
        return r


def test_a_save_says_the_forge_is_not_answering_when_it_is_down(tmp_path):
    c, csrf, idp, fg, sent, exp = sf.site(tmp_path)
    fg.down = True
    r = c.get(CONFIRM)
    assert r.status_code == 409, r.text[:400]
    assert "not answering" in r.text and "nothing was done" in r.text
    assert "no sign-in" not in r.text


def test_a_save_on_a_site_with_no_sign_in_keeps_its_words(tmp_path):
    c, csrf, idp, fg, sent, exp = sf.site(tmp_path, oauth={"authorizeUrl": tc.AUTHORIZE, "tokenUrl": tc.TOKEN_URL,
                                                             "clientId": "", "signInSource": "authentik"})
    r = c.get(CONFIRM)
    assert r.status_code == 409, r.text[:400]
    assert NO_SIGN_IN in r.text
    assert "not answering" not in r.text


def test_approving_a_conflicting_change_says_so_at_once(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(forge_mod.time, "sleep", waits.append)
    fg = Conflicting()
    fg.pulls[7]["mergeable"] = False
    s, fg, kube = tc.service(tmp_path, fg)
    code, out = tc.go(s, fg, tc.approve(), login="reviewer", name="Reviewer", email="reviewer@example.com",
                      claims={"preferred_username": "reviewer"})
    assert code != 200, out
    assert "conflicts" in out["reason"]
    assert "approvers" not in out["reason"]
    assert waits == [] and fg.reviews == [] and fg.merges == []


def test_recently_applied_lists_ten_after_twenty_five_declined(tmp_path):
    fg = Busy()
    fg.pulls = {7: fg.pulls[7]}
    for n in range(100, 125):                              # the declined ones, the newest closed
        fg.pulls[n] = closed(n, False, "2026-12-20T10:00:00Z")
    for i, n in enumerate(range(50, 60)):                  # the applied ones, older, the last ten applied
        fg.pulls[n] = closed(n, True, f"2026-10-{i + 1:02d}T10:00:00Z")
    cfg = act.parse(tc.actions_on(tmp_path))
    got = forge_mod.Forge(cfg, transport=httpx.MockTransport(fg.handler)).changes()
    assert [row["number"] for row in got["applied"]] == list(range(59, 49, -1))
