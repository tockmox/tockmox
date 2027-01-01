# SPDX-License-Identifier: Apache-2.0
"""Where a confirm page's form may lead. A browser holds a form's redirects to the page's form-action, and Chrome drops
one that is not listed without a word, so the button does nothing. Approve, Decline and Save answer with a redirect to
the site forge's own sign-in, and every action goes on to the identity provider.

  listed   the confirm page of an action that signs in to the forge names the forge's origin, every confirm page the
           identity provider's, and each hop the console really answers with is one of them
  narrow   exactly those origins: no other page, no other action and no site without a forge gets the forge's
  hostile  an address that is not a plain http(s) origin adds nothing to the header, and the action is not offered

Run from tockmox-ui/: python -m pytest tests/test_form_action.py
"""
import html
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import actions as act  # noqa: E402
from tests import test_actions as base  # noqa: E402
from tests import test_changes as tc  # noqa: E402
from tests import test_console_features as cf  # noqa: E402
from tests import test_open_change as oc  # noqa: E402

FORGE, IDP = "https://forge.int.example.com", "https://auth.int.example.com"
ME = next(iter(tc.Forge().approvers))
PAGES = {"approve-change": f"number=7&head={tc.H1}", "decline-change": f"number=7&head={tc.H1}",
         "set-capability": "capability=hardwareTelemetry&enabled=true", "add-admin": "username=riley",
         "set-feature": "feature=platform&enabled=true", "assign-job": "job=mystery-thing&role=continuity"}


def form_action(r) -> list[str]:
    lists = [d.split()[1:] for d in r.headers["content-security-policy"].split(";") if d.split()[:1] == ["form-action"]]
    assert len(lists) == 1
    return lists[0]


def console(tmp_path, end_session=True, oauth=None, extra=None):
    fg = tc.Forge()
    fg.files["main"]["site/values/global.yaml"] = "capabilities:\n  hardwareTelemetry:\n    enabled: false\n"
    a = tc.actions_on(tmp_path)
    a["changes"]["oauth"].update(oauth or {})
    c, _, idp, *_ = base.console(tmp_path, actions=a, forge=fg.handler, extra=extra)
    if not end_session:
        doc = yaml.safe_load((Path(__file__).resolve().parent.parent / "config.example.yaml").read_text())
        c, _, idp, *_ = base.console(tmp_path, actions=a, forge=fg.handler, extra={"oidc": dict(
            doc["oidc"], clientSecretFile=str(tmp_path / "cs"), endSession=False)})
    c.idp = idp
    return c, fg


def origin(url: str) -> str:
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}"


@pytest.mark.parametrize("kind", PAGES)
def test_every_hop_of_the_form_is_one_the_page_allows(tmp_path, kind):
    # TEST EDITED: the application switch is a new Save kind. set-app joins the Save kinds; its own hops are walked in test_apps_switch.py
    assert set(PAGES) | {"open-change", "set-app"} == set(act.FORGE_PERSON_KINDS)
    c, fg = console(tmp_path, extra=cf.features_with_platform() if kind == "assign-job" else None)
    if kind == "assign-job":
        c.app.state.platform["unowned"] = lambda: ["mystery-thing"]
    hops(c, fg, c.get(f"/actions/confirm?kind={kind}&{PAGES[kind]}"))


def test_every_hop_of_a_models_change_is_one_its_page_allows(tmp_path):
    c, csrf, c_idp, fg, _ = oc.ui(tmp_path)
    c.idp = c_idp
    r = c.post("/models/propose", data={"csrf": csrf, "cid": oc.CANDS[0]["id"], "fmt": "open"})
    assert r.headers["location"].startswith("/actions/confirm?kind=open-change"), "inside the console, so always allowed"
    hops(c, fg, c.get(r.headers["location"]))


def hops(c, fg, r):
    """Press the page's button and hold each place the browser is sent to against the page's own policy."""
    assert r.status_code == 200, r.text[:500]
    allowed = form_action(r)
    assert sorted(allowed) == sorted(["'self'", FORGE, IDP])
    form = {k: html.unescape(v) for k, v in re.findall(r'<input type="hidden" name="([a-z]+)" value="([^"]*)"', r.text)}
    go = c.post("/actions/go", data=form)
    assert go.status_code == 303 and origin(go.headers["location"]) == IDP
    assert origin(go.headers["location"]) in allowed
    q = parse_qs(urlsplit(go.headers["location"]).query)
    c.idp.next_claims = {"nonce": q["nonce"][0], "preferred_username": ME}
    then = c.get(f"/auth/callback?code=c&state={q['state'][0]}")
    assert then.status_code == 303 and origin(then.headers["location"]) == FORGE and FORGE in allowed, "then the forge"
    q = tc.authorize(then)
    fg.person(ME, ME, f"{ME}@example.com")
    back = c.get(f"/actions/forge/callback?code={fg.code_for(ME, q['code_challenge'][0])}&state={q['state'][0]}")
    assert back.status_code == 303 and back.headers["location"].startswith("/actions/done/"), "then this console"


def test_the_forge_is_named_on_no_other_page_and_for_no_other_action(tmp_path):
    c, _ = console(tmp_path)
    for path in ("/", "/platform/changes", "/platform/activity", "/actions/confirm?kind=test-alert"):
        r = c.get(path)
        assert r.status_code == 200 and FORGE not in r.headers["content-security-policy"], path
    assert form_action(c.get("/actions/confirm?kind=test-alert")) == ["'self'", IDP]


def test_a_site_without_a_forge_names_none(tmp_path):
    c, *_ = base.console(tmp_path)
    assert form_action(c.get("/actions/confirm?kind=test-alert")) == ["'self'", IDP]


@pytest.mark.parametrize("url", [
    "https://forge.test;script-src *", "https://forge.test script-src *", "https://*/login", "https://*.test/login",
    "https://", "https:", "https:///login", "https://a.test@evil.test/login", "https://forge.test,https://evil.test",
    "https://forge.test\\@evil.test/", "https://forge.test\nx", "https://forge.test\n", "https://forge.test:port/",
    "https://'self'/", "javascript:alert(1)", "data:text/html,x", "//forge.test/login", "forge.test", "", "https://föra.test/",
])
def test_what_is_not_a_plain_origin_is_none(url):
    assert act.web_origin(url) == ""


@pytest.mark.parametrize("url,want", [
    (tc.AUTHORIZE, FORGE), ("http://forge.test:3000/login/oauth/authorize", "http://forge.test:3000"),
    ("https://[2001:db8::1]:8443/x", "https://[2001:db8::1]:8443"), ("https://forge.test", "https://forge.test"),
    ("https://forge.test/a;b *", ""), ("https://forge.test/a;b", "https://forge.test"),
])
def test_only_the_origin_of_a_plain_address_is_taken(url, want):
    assert act.web_origin(url) == want


@pytest.mark.parametrize("url", ["https://forge.test;script-src *", "https://*/login/oauth/authorize"])
def test_a_forge_address_that_is_no_plain_origin_offers_no_button_and_changes_no_header(tmp_path, url):
    c, _ = console(tmp_path, oauth={"authorizeUrl": url})
    r = c.get(f"/actions/confirm?kind=approve-change&{PAGES['approve-change']}")
    assert r.status_code == 409 and "/actions/go" not in r.text
    assert r.headers["content-security-policy"] == c.get("/").headers["content-security-policy"]
    assert form_action(r) == ["'self'", IDP]


def test_the_identity_provider_is_named_where_sign_out_stays_local(tmp_path):
    c, _ = console(tmp_path, end_session=False)
    assert form_action(c.get("/")) == ["'self'"]
    assert sorted(form_action(c.get(f"/actions/confirm?kind=approve-change&{PAGES['approve-change']}"))) == \
        sorted(["'self'", FORGE, IDP])
