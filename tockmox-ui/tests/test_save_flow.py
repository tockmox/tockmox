# SPDX-License-Identifier: Apache-2.0
"""Save, from the button to the running change.

  buttons     every action button is one of the kit's own two (.btn, .btn-ghost); the outlined pill is gone
  the panel   turning something on is one title, two sentences and two buttons, the rest under one closed Details;
              turning something off, or a capability that takes something away, keeps its words in full view
  sign-in     the identity provider first, then the forge through its sign-in link; the ID token never travels
              through the browser, and is good for one use
  result      a page of its own, so the sign-in's code is in no address, no history and no reload
  refresh     after the merge Argo CD is asked to look now; no answer never fails the Save
  progress    the row and a notice say "turning on" until the platform matches, and say so when it does not
  logs        the access log keeps the path of a sign-in callback and drops its query
"""
from __future__ import annotations

import html
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app import actions as act
from app import applying
from tests import test_actions as base
from tests import test_changes as tc
from tests import test_set_capability as sc
from tests.test_status_api import app_obj

APP = Path(__file__).resolve().parents[1] / "app"
HT = "hardwareTelemetry"
GLOBAL = "site/values/global.yaml"


def iso(ago=0):
    return datetime.fromtimestamp(time.time() - ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def exporters(running=False, sync="Synced", health="Healthy", op=None):
    a = app_obj("tockmox-exporters", sync=sync, health=health, path="charts/tockmox-exporters")
    a["status"]["resources"] = [{"kind": "DaemonSet", "name": "smartctl-exporter"}] if running else []
    if op:
        a["status"]["operationState"] = op
    return a


def site(tmp_path, exp=None, argo=None, **over):
    fg = sc.forge()
    a = tc.actions_on(tmp_path, **over)
    exp = exp or exporters()
    exp["spec"] = {"sources": [exp["spec"]["source"], {"repoURL": SITE_GIT, "ref": "site"}]}
    c, csrf, idp, am, kube, sent = base.console(tmp_path, actions=a, forge=fg.handler, apps=[exp], argo=argo)
    return c, csrf, idp, fg, sent, exp


def fields(t):
    return {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="([a-z]+)" value="([^"]*)"', t)}


def panel(c, cap=HT, en="true", kind="set-capability"):
    key = "capability" if kind == "set-capability" else "feature"
    r = c.get(f"/actions/confirm?kind={kind}&{key}={cap}&enabled={en}")
    assert r.status_code == 200, r.text[:900]
    return r.text


def to_the_forge(c, idp, fg, t, me="jeff"):
    """The confirm form, then the step-up; returns the redirect to the forge."""
    r = c.post("/actions/go", data=fields(t))
    assert r.status_code == 303 and r.headers["location"].startswith(base.ISS + "/authorize"), "the step-up comes first"
    q = parse_qs(urlsplit(r.headers["location"]).query)
    assert q["max_age"] == ["240"], "a minute is kept back for the visit to the forge"
    idp.next_claims = {"nonce": q["nonce"][0], "preferred_username": me}
    return c.get(f"/auth/callback?code=c&state={q['state'][0]}")


def authorize(r):
    """The forge's authorize query, whether the address is its sign-in link or the authorize page itself."""
    u = urlsplit(r.headers["location"])
    q = parse_qs(u.query)
    if "redirect_to" in q:
        assert q["redirect_to"][0].startswith("/login/oauth/authorize?"), "a path on the forge, never an address"
        q = parse_qs(urlsplit(q["redirect_to"][0]).query)
    return q


def save(c, idp, fg, t, me="jeff"):
    r = to_the_forge(c, idp, fg, t, me)
    assert r.status_code == 303, r.text
    q = authorize(r)
    fg.person(me, me.title(), f"{me}@example.com")
    code = fg.code_for(me, q["code_challenge"][0])
    r = c.get(f"/actions/forge/callback?code={code}&state={q['state'][0]}")
    for pr in fg.pulls.values():
        if pr.get("merged") and pr["number"] > 7:
            pr["merged_at"] = iso()                     # the fake forge merges at a fixed time of its own
    return r


def main_of(t):
    return t.split('<main id="main"', 1)[1].split("</main>", 1)[0]


def shown(t):
    """What is on the page before anyone opens a fold."""
    t = re.sub(r"<details(?![^>]* open).*?</details>", "", main_of(t), flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"<input[^>]*>", "", t)).split())


# ---------------------------------------------------------------- buttons

def test_no_page_draws_an_action_as_a_pill():
    bad = [f"{p.relative_to(APP)}: {m}" for p in sorted((APP / "templates").rglob("*.html"))
           for m in re.findall(r'class="(?:[^"{]* )?pill(?: [^"{]*)?"', p.read_text())]
    assert not bad, bad
    assert not re.search(r"\.pill\b", (APP / "static" / "app.css").read_text())


def test_the_change_column_uses_the_kits_button_on_one_line(tmp_path):
    c, *_ = site(tmp_path)
    t = c.get("/platform/settings").text
    assert re.search(r'<a class="btn-ghost" href="/actions/confirm\?kind=set-capability&amp;capability=hardwareTelemetry'
                     r'&amp;enabled=true">Turn on<', t)
    css = (APP / "static" / "app.css").read_text()
    assert re.search(r"td \.btn, td \.btn-ghost[^{]*\{[^}]*white-space:\s*nowrap", css)


def test_the_pages_old_name_is_nowhere_in_the_console_or_its_docs():
    root = APP.parents[1]
    files = [p for d in ("tockmox-ui/app", "docs", "charts/tockmox-ai/templates", "install") for p in (root / d).rglob("*")
             if p.is_file() and p.suffix in (".html", ".py", ".md", ".yaml", ".tpl", ".sh", ".css", ".js")]
    assert len(files) > 100
    old = re.compile(r"Platform\s*(?:>|&gt;|›)\s*Capabilities")
    assert not [str(p.relative_to(root)) for p in files if old.search(p.read_text(errors="ignore"))]


# ---------------------------------------------------------------- the panel

def test_turning_something_on_is_two_sentences_and_two_buttons(tmp_path):
    c, *_ = site(tmp_path)
    t = panel(c)
    see = shown(t)
    assert "Turn Hardware telemetry on?" in see
    assert "This adds" in see and "takes a few minutes" in see and "turn it off again" in see and "Settings" in see
    for word in ("Target", "What happens", "Undo", "diff", "approves this change", "sign in again", "Activity", GLOBAL,
                 "history will name you"):
        assert word not in see, f"{word!r} belongs under Details"
    assert re.search(r'<button class="btn" type="submit">Turn on</button>\s*<a class="btn-ghost" href="[^"]+">Cancel</a>', t)
    assert len(re.findall(r"<details", main_of(t))) == 1 and "<details open" not in main_of(t)
    fold = main_of(t).split("<details", 1)[1].split("</details>", 1)[0]
    for word in (GLOBAL, "+", "Saving approves this change in your name", "The history will name you", "asked to sign in again",
                 "one-time", "/platform/activity", "Undo"):
        assert word in fold, word


def test_the_form_still_carries_what_the_service_checks(tmp_path):
    c, csrf, *_ = site(tmp_path)
    f = fields(panel(c))
    assert set(f) >= {"csrf", "kind", "target", "key", "back"} and json.loads(f["target"]) == {"capability": HT, "enabled": True}


def test_turning_off_keeps_every_word_in_view(tmp_path):
    c, *_ = site(tmp_path)
    see = shown(panel(c, "workflowAutomation", "false"))
    for word in ("Stays", "Deleted", "Check your backup first", "Saving approves this change in your name", "Undo",
                 "Type Workflow automation to go on"):
        assert word in see, word


def test_turning_on_something_that_blocks_says_so_in_view(tmp_path):
    d = act.describe(act.intent("set-capability", {"capability": "networkPolicy", "enabled": True}, {}, "a"), choosing=True)
    assert "stop working" in d["short"]["warn"]
    d = act.describe(act.intent("set-capability", {"capability": HT, "enabled": True}, {}, "a"), choosing=True)
    assert not d["short"]["warn"]
    from app.capabilities import CATALOG
    assert all(c.adds for c in CATALOG), "every capability says in plain words what it adds"
    d = act.describe(act.intent("set-capability", {"capability": HT, "enabled": False}, {}, "a"), choosing=True)
    assert "short" not in d


def test_where_two_people_are_wanted_the_panel_says_who_is_next(tmp_path):
    c, *_ = site(tmp_path, selfApproval="never")
    t = panel(c)
    assert "another administrator" in shown(t) and ">Propose<" in t


# ---------------------------------------------------------------- sign-in

def test_the_step_up_comes_first_then_the_forge_and_the_token_stays_here(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    r = to_the_forge(c, idp, fg, panel(c))
    assert r.status_code == 303 and r.headers["location"].startswith("https://forge.int.example.com/user/oauth2/authentik?")
    q = authorize(r)
    assert q["client_id"] == ["tockmox-console"] and q["code_challenge_method"] == ["S256"]
    assert q["redirect_uri"] == ["https://tockmox.int.example.com/actions/forge/callback"]
    assert set(q["scope"][0].split()) == {"read:user", "read:organization", "write:repository", "write:issue"}
    assert not sent, "nothing is asked of the service before the forge's sign-in is back"
    raw = r.headers.get("set-cookie", "")
    assert "eyJ" not in raw and "eyJ" not in r.headers["location"], "the ID token is in no cookie and no address"
    fg.person("jeff", "Jeff", "jeff@example.com")
    code = fg.code_for("jeff", q["code_challenge"][0])
    back = f"/actions/forge/callback?code={code}&state={q['state'][0]}"
    r = c.get(back)
    assert r.status_code == 303 and r.headers["location"].startswith("/actions/done/")
    assert len(sent) == 1 and sent[0]["id_token"] and sent[0]["forge"]["code"] == code
    r = c.get(back)
    assert r.status_code == 400 and len(sent) == 1, "one sign-in, one use"


def test_a_step_up_the_console_no_longer_holds_does_nothing(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    q = authorize(to_the_forge(c, idp, fg, panel(c)))
    c.app.state.held_sign_ins.clear()                       # the console restarted in between
    r = c.get(f"/actions/forge/callback?code=x&state={q['state'][0]}", follow_redirects=True)
    assert "Not done" in r.text and "confirm" in r.text and not sent


def test_cancelling_at_the_forge_does_nothing_and_drops_the_token(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    q = authorize(to_the_forge(c, idp, fg, panel(c)))
    r = c.get(f"/actions/forge/callback?error=access_denied&state={q['state'][0]}", follow_redirects=True)
    assert "cancelled or refused" in r.text and not sent and not c.app.state.held_sign_ins


def test_a_long_look_at_the_forges_page_asks_for_the_sign_in_again_and_then_saves(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    r = to_the_forge(c, idp, fg, panel(c))
    for h in c.app.state.held_sign_ins.values():
        h["auth_time"] -= 400                                # ten minutes would have dropped it; five is what the service wants
    q = authorize(r)
    fg.person("jeff", "Jeff", "jeff@example.com")
    r = c.get(f"/actions/forge/callback?code={fg.code_for('jeff', q['code_challenge'][0])}&state={q['state'][0]}")
    assert r.status_code == 303 and r.headers["location"].startswith(base.ISS + "/authorize") and not sent, "asked again, not refused"
    q = parse_qs(urlsplit(r.headers["location"]).query)
    idp.next_claims = {"nonce": q["nonce"][0], "preferred_username": "jeff"}
    q = authorize(c.get(f"/auth/callback?code=c&state={q['state'][0]}"))
    for h in c.app.state.held_sign_ins.values():
        h["auth_time"] -= 400                                # still too old (a clock that is wrong): never a loop
    r = c.get(f"/actions/forge/callback?code={fg.code_for('jeff', q['code_challenge'][0])}&state={q['state'][0]}")
    assert r.headers["location"].startswith("/actions/done/") and len(sent) == 1, "once only; then the service decides"


def test_a_forge_without_a_named_sign_in_source_gets_the_authorize_page(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    a = tc.actions_on(tmp_path)
    a["changes"]["oauth"]["signInSource"] = ""
    fg = sc.forge()
    c, csrf, idp, *_ = base.console(tmp_path, actions=a, forge=fg.handler, apps=[exporters()])
    r = to_the_forge(c, idp, fg, panel(c))
    assert r.headers["location"].startswith(tc.AUTHORIZE + "?")


@pytest.mark.parametrize("bad", ["../x", "a/b", "a?b", "a b", "x" * 101])
def test_a_sign_in_source_is_one_plain_name(tmp_path, bad):
    a = tc.actions_on(tmp_path)
    a["changes"]["oauth"]["signInSource"] = bad
    with pytest.raises(ValueError):
        act.parse(a)


# ---------------------------------------------------------------- the result

def test_the_result_is_plain_and_at_an_address_of_its_own(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path, argo=(told := Argo()), refreshUrl=HOOK)
    r = save(c, idp, fg, panel(c))
    where = r.headers["location"]
    assert r.status_code == 303 and "code=" not in where and "state=" not in where
    r = c.get(where)
    assert r.status_code == 200
    see = shown(r.text)
    assert json.loads(told.calls[0].content)["repository"]["html_url"] == SITE_GIT, "read from the Applications"
    assert "Hardware telemetry is turning on." in see and "up to 4 minutes" not in see and "takes a few minutes" in see and "Back to Settings" in see
    assert "merged as" not in see and "Approved-by" not in see and "#" not in see
    fold = main_of(r.text).split("<details", 1)[1]
    assert "merged as" in fold and "Approved-by" in fold
    assert "Hardware telemetry is turning on." in c.get(where).text, "a reload shows the same page"
    assert len(sent) == 1


def test_the_result_is_shown_to_nobody_else(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    where = save(c, idp, fg, panel(c)).headers["location"]
    name = next(n for n in c.cookies if "session" in n or n == "tockmox_ui")
    from app.auth import Sessions
    c.cookies.set(name, Sessions("s" * 40, 3600, "tockmox-admins", False).issue("b", "Dawn", ["tockmox-admins"]))
    r = c.get(where)
    assert r.status_code == 404 and "Hardware" not in r.text
    c.app.state.done_results.clear()
    assert c.get(where).status_code == 404, "nor from Activity: the row is the other person's"


def test_after_a_restart_the_result_comes_from_activity(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    where = save(c, idp, fg, panel(c)).headers["location"]
    c.app.state.done_results.clear()
    r = c.get(where)
    assert r.status_code == 200 and "Hardware telemetry is turning on." in shown(r.text)
    assert c.get("/actions/done/" + act.new_key()).status_code == 404


def test_activity_says_it_in_plain_words_with_the_rest_folded(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)
    save(c, idp, fg, panel(c))
    t = c.get("/platform/activity").text
    see = shown(t)
    assert "Turned Hardware telemetry on" in see and "Applied a change" not in see
    assert "merged as" not in see and "merged as" in main_of(t)
    assert re.search(r'<time datetime="[^"]+Z" data-local>', t), "the browser shows it in the reader's own time"


# ---------------------------------------------------------------- asking Argo CD to look now

HOOK = "https://argocd-server.argocd.svc/api/webhook"
SITE_GIT = "https://git.example.com/tockmox/site.git"


class Argo:
    def __init__(self, status=200, down=False):
        self.calls, self.status, self.down = [], status, down

    def __call__(self, req):
        self.calls.append(req)
        if self.down:
            raise httpx.ConnectTimeout("no answer", request=req)
        return httpx.Response(self.status, headers={"location": "https://elsewhere.test/"})


def refreshing(tmp_path, argo, **over):
    s, fg, kube = tc.service(tmp_path, sc.forge(),
                             refreshUrl=HOOK, **over)
    s.tp_argo = httpx.MockTransport(argo)
    take = s.handle
    s.handle = lambda body: take(dict(body, site_repo=SITE_GIT))          # as the console sends it
    return s, fg


def turn_on():
    return act.intent("set-capability", {"capability": HT, "enabled": True}, {}, "a")


def test_after_the_merge_argo_cd_is_asked_to_look_now(tmp_path):
    argo = Argo()
    s, fg = refreshing(tmp_path, argo)
    code, out = tc.go(s, fg, turn_on(), auth_time=int(time.time()))
    assert code == 200 and out["refresh"] is True and len(argo.calls) == 1
    r = argo.calls[0]
    assert str(r.url) == HOOK and r.headers["x-gogs-event"] == "push"
    assert "authorization" not in r.headers and "cookie" not in r.headers
    body = json.loads(r.content)
    assert body["ref"] == "refs/heads/main" and body["repository"]["html_url"] == SITE_GIT
    assert body["repository"]["default_branch"] == "main" and not body.get("commits")
    assert "before" not in body and "after" not in body
    assert "jeff" not in r.content.decode().lower(), "it says which repository moved, and nothing about who or what"


@pytest.mark.parametrize("argo", [Argo(down=True), Argo(400), Argo(307), Argo(500)])
def test_no_answer_never_fails_the_save_and_says_how_long(tmp_path, argo):
    s, fg = refreshing(tmp_path, argo)
    code, out = tc.go(s, fg, turn_on(), auth_time=int(time.time()))
    assert code == 200 and out["result"] == "done" and out["refresh"] is False
    assert len(argo.calls) == 1, "a redirect is not followed"


def test_argo_cd_on_plain_http_is_told_there(tmp_path):
    """server.insecure: argocd-server ends no TLS, so the https address does not connect."""
    seen = []

    def argo(req):
        seen.append(str(req.url))
        if req.url.scheme == "https":
            raise httpx.ConnectError("WRONG_VERSION_NUMBER", request=req)
        return httpx.Response(200)
    s, fg = refreshing(tmp_path, argo)
    code, out = tc.go(s, fg, turn_on(), auth_time=int(time.time()))
    assert code == 200 and out["refresh"] is True and seen == [HOOK, HOOK.replace("https", "http", 1)]


def test_a_real_plain_http_server_is_told(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    got = []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            got.append((self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        s, fg, _ = tc.service(tmp_path, sc.forge(), 
                              refreshUrl=f"https://127.0.0.1:{srv.server_port}/api/webhook")
        assert s.request_refresh(SITE_GIT) is True and got[0][0] == "/api/webhook" and got[0][1]["ref"] == "refs/heads/main"
    finally:
        srv.shutdown()


@pytest.mark.parametrize("boom", [httpx.InvalidURL("x"), RuntimeError("x"), OSError("x")])
def test_nothing_the_request_raises_fails_a_save_that_merged(tmp_path, boom):
    def argo(req):
        raise boom
    s, fg = refreshing(tmp_path, argo)
    code, out = tc.go(s, fg, turn_on(), auth_time=int(time.time()))
    assert code == 200 and out["result"] == "done" and out["refresh"] is False


def test_a_save_that_did_not_merge_asks_nothing(tmp_path):
    argo = Argo()
    s, fg = refreshing(tmp_path, argo, selfApproval="never")
    code, out = tc.go(s, fg, turn_on(), auth_time=int(time.time()))
    assert code == 200 and out["mode"] == "propose" and not argo.calls


def test_the_page_says_up_to_four_minutes_when_argo_cd_was_not_told(tmp_path):
    c, csrf, idp, fg, sent, _ = site(tmp_path)               # no refresh address here
    r = c.get(save(c, idp, fg, panel(c)).headers["location"])
    assert "up to 4 minutes" in shown(r.text)


def test_a_malformed_refresh_address_stops_the_process(tmp_path):
    with pytest.raises(ValueError):
        act.parse(tc.actions_on(tmp_path, refreshUrl="ftp://x"))


@pytest.mark.parametrize("repo", ["", None, "https://git.example.com/other/site.git", "ftp://git.example.com/tockmox/site.git",
                                  "tockmox/site", ["https://git.example.com/tockmox/site.git"], "https://" + "x" * 300 + "/tockmox/site"])
def test_only_this_sites_repository_is_ever_named(tmp_path, repo):
    argo = Argo()
    s, fg = refreshing(tmp_path, argo)
    assert s.request_refresh(repo) is False and not argo.calls


# ---------------------------------------------------------------- progress

A = {"sync": "Synced", "health": "Healthy", "op": {}}


@pytest.mark.parametrize("want,dep,app,ago,is_", [
    (True, "off", A, 5, "working"),                                          # Argo CD has not looked yet
    (True, "on", dict(A, sync="OutOfSync", health="Missing"), 30, "working"),
    (True, "on", dict(A, health="Progressing"), 60, "working"),
    (True, "on", A, 60, "done"),
    (True, "on", dict(A, health="Degraded"), 60, "working"),
    (True, "on", dict(A, health="Degraded"), 601, "slow"),
    (True, "off", A, 601, "slow"),
    (True, "unknown", A, 60, "working"),
    (True, "unknown", None, 601, "slow"),
    (False, "on", A, 5, "working"), (False, "off", A, 60, "done"),
    (False, "off", dict(A, sync="OutOfSync"), 60, "working"),
])
def test_what_a_saved_change_is_doing(want, dep, app, ago, is_):
    now = 1_800_000_000.0
    assert applying.state(want, dep, app, now - ago, now) == is_


def test_a_sync_that_failed_since_the_save_is_a_failure_and_an_older_one_is_not():
    now = 1_800_000_000.0
    bad = lambda at: dict(A, sync="OutOfSync", op={"phase": "Failed", "at": at})  # noqa: E731
    assert applying.state(True, "off", bad(now - 10), now - 60, now) == "failed"
    assert applying.state(True, "off", bad(now - 90), now - 60, now) == "working"


def test_the_row_and_the_notice_say_turning_on_until_it_runs(tmp_path):
    c, csrf, idp, fg, sent, exp = site(tmp_path)
    c.get(save(c, idp, fg, panel(c)).headers["location"])
    t = c.get("/platform/settings").text
    row = t.split(">Hardware telemetry</th>")[1].split("</tr>")[0]
    assert "Turning on" in row and "kind=set-capability" not in row and "Disagrees" not in row
    rail = c.get("/platform/activity").text.split('<nav class="rail"')[1].split("</nav>")[0]
    assert "is not what is deployed" not in rail, "the notice speaks for it: no warning beside Settings meanwhile"
    home = c.get("/").text
    note = home.split('id="applying"')[1].split("</aside>")[0]
    assert "Applying changes..." in note and "Hardware telemetry is turning on" in note
    assert 'role="status"' in home and 'data-refresh="/actions/applying"' in home
    frag = c.get("/actions/applying")
    assert "<html" not in frag.text and "data-more" in frag.text and frag.headers["cache-control"].startswith("no-store")
    exp["status"]["resources"] = [{"kind": "DaemonSet", "name": "smartctl-exporter"}]
    exp["status"]["health"]["status"] = "Healthy"
    fresh(c)
    frag = c.get("/actions/applying").text
    assert "Hardware telemetry is on" in frag and "data-more" not in frag
    assert 'id="applying"' not in c.get("/").text, "said once, then gone"
    row = c.get("/platform/settings").text.split(">Hardware telemetry</th>")[1].split("</tr>")[0]
    assert "Turning on" not in row and "enabled=false" in row


def fresh(c):
    """The console reads Argo CD again."""
    for s in c.app.state.sources.values():
        s._c.ttl = 0


def test_too_long_says_so_with_the_way_to_status_and_can_be_closed(tmp_path, monkeypatch):
    c, csrf, idp, fg, sent, exp = site(tmp_path)
    c.get(save(c, idp, fg, panel(c)).headers["location"])
    monkeypatch.setattr(applying, "LIMIT_S", -1)
    t = c.get("/").text
    note = t.split('id="applying"')[1].split("</aside>")[0]
    assert "taking longer than usual" in note and 'href="/status"' in note
    row = c.get("/platform/settings").text.split(">Hardware telemetry</th>")[1].split("</tr>")[0]
    assert "longer than usual" in row and 'href="/status"' in row and "enabled=false" in row
    r = c.post("/actions/applying/close", data={"csrf": csrf, "back": "/platform/settings"})
    assert r.status_code == 303 and r.headers["location"] == "/platform/settings"
    assert 'id="applying"' not in c.get("/").text
    assert c.post("/actions/applying/close", data={"csrf": "x"}).status_code == 400


def test_a_change_someone_else_saved_shows_on_the_row_without_the_notice(tmp_path):
    c, csrf, idp, fg, sent, exp = site(tmp_path)
    c.get(save(c, idp, fg, panel(c)).headers["location"])
    c.cookies.delete(applying.DEV_COOKIE) if applying.DEV_COOKIE in c.cookies else c.cookies.delete(applying.COOKIE)
    t = c.get("/platform/settings").text
    assert 'id="applying"' not in t and "Turning on" in t.split("Hardware telemetry</th>")[1].split("</tr>")[0]


def test_a_proposal_or_a_refusal_starts_no_notice(tmp_path):
    c, csrf, idp, fg, sent, exp = site(tmp_path, selfApproval="never")
    r = c.get(save(c, idp, fg, panel(c)).headers["location"])
    assert "waits" in shown(r.text) and 'id="applying"' not in r.text


def test_the_notice_is_the_kits_one_script_and_holds_still_when_asked():
    js = (APP / "static" / "kit" / "shell.js").read_text()
    assert "data-refresh" in js and "data-local" in js
    css = (APP / "static" / "app.css").read_text()
    anim = css.index("animation: applying")
    assert css.rfind("@media (prefers-reduced-motion: no-preference)", 0, anim) > css.rfind("\n}\n", 0, anim)


# ---------------------------------------------------------------- the access log

def rec(path):
    return logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                             ("192.0.2.1:1", "GET", path, "1.1", 303), None)


def test_the_access_log_keeps_the_path_of_a_sign_in_callback_and_drops_its_query():
    from app.telemetry import CallbackQuery
    f = CallbackQuery()
    for p in ("/auth/callback", "/actions/forge/callback"):
        r = rec(p + "?code=one-use&state=abc")
        assert f.filter(r) and r.getMessage() == f'192.0.2.1:1 - "GET {p} HTTP/1.1" 303'
        for q, kept in (("error=access_denied&error_description=ONEUSE&state=S", "?error=access_denied"),
                        ("error=%3Cx%3E&code=ONEUSE", ""), ("xerror=no&code=ONEUSE", "")):
            r = rec(f"{p}?{q}")
            assert f.filter(r) and r.getMessage() == f'192.0.2.1:1 - "GET {p}{kept} HTTP/1.1" 303'
    r = rec("/status?view=list")
    assert f.filter(r) and "/status?view=list" in r.getMessage()
    odd = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "plain", (), None)
    assert f.filter(odd)


def test_uvicorn_itself_writes_no_code(tmp_path):
    """The real server, started the way the image starts it."""
    import os
    import socket
    import subprocess
    import sys
    (tmp_path / "srv.py").write_text(
        "from fastapi import FastAPI\nfrom app import telemetry\ntelemetry.setup_logging()\napp = FastAPI()\n"
        "@app.get('/auth/callback')\ndef a():\n    return {}\n@app.get('/x')\ndef x():\n    return {}\n")
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        port = k.getsockname()[1]
    env = dict(os.environ, PYTHONPATH=f"{tmp_path}{os.pathsep}{APP.parent}")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "srv:app", "--host", "127.0.0.1", "--port", str(port)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, cwd=tmp_path)
    try:
        with httpx.Client(trust_env=False) as h:
            for _ in range(100):
                try:
                    h.get(f"http://127.0.0.1:{port}/auth/callback?code=ONEUSE&state=S")
                    break
                except httpx.HTTPError:
                    time.sleep(0.1)
            h.get(f"http://127.0.0.1:{port}/x?q=kept")
        time.sleep(0.2)
    finally:
        p.terminate()
        out = p.communicate(timeout=10)[0]
    assert "GET /auth/callback HTTP" in out and "ONEUSE" not in out and "/x?q=kept" in out
