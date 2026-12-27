# SPDX-License-Identifier: Apache-2.0
"""What a person meets when something is wrong: the recovery page, the documentation links, every error page, and the
words on Home and Updates.

  recovery     every kubectl command names a namespace of THIS install, from the config the chart writes
  docs links   the site's own documentation once it is published, the public repository at the running version until then
  errors       a page error is a page of the console, never bare text or JSON; the API keeps its plain answers
  words        Home leads with an alert's summary, not its rule name; "Last checked" is about the update check only
"""
import json
import re
import sys
from pathlib import Path

import httpx
import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_status_api import World, app_obj, make_client  # noqa: E402

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"
DOCS_URL = "https://docs.int.example.com"
REPO = "https://github.com/tockmox/tockmox/tree"


@pytest.fixture
def world():
    w = World()
    w.apps = [app_obj("tockmox-platform", rev="v0.8.0", path="charts/tockmox-platform"),
              app_obj("tockmox-ai", rev="v0.8.0", path="charts/tockmox-ai")]
    return w


def adm(tmp_path, world, **kw):
    return make_client(tmp_path, world, groups=["tockmox-admins"], **kw)


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


# ------------------------------------------------------------ recovery: the namespaces of this install

MOVED = {"console": "site-ai", "identity": "site-sso", "monitoring": "site-mon"}


def test_every_command_on_the_recovery_page_names_a_namespace_of_this_install(tmp_path, world):
    def tweak(d):
        d["namespaces"] = dict(MOVED)
        d["sources"]["kubernetes"]["argocdNamespace"] = "site-argo"
        d["sources"]["alertmanager"]["url"] = "http://am-svc.site-mon.svc:9093"
    t = make_client(tmp_path, world, tweak=tweak).get("/recovery").text
    used = set(re.findall(r"kubectl -n (\S+)", t))
    assert used == {"site-argo", *MOVED.values()}, used
    assert "svc/am-svc 9093" in t


def test_the_console_reads_its_own_namespace_when_none_is_configured(tmp_path, world):
    (tmp_path / "namespace").write_text("where-it-runs\n")
    from app import config
    doc = yaml.safe_load((TEMPLATES.parent.parent / "config.example.yaml").read_text())
    doc.pop("namespaces", None)
    doc["sources"]["kubernetes"]["tokenFile"] = str(tmp_path / "token")
    for k, f in (("oidc", "clientSecretFile"), ("session", "secretFile")):
        (tmp_path / k).write_text("s" * 40)
        doc[k][f] = str(tmp_path / k)
    assert config.parse(doc).namespaces.console == "where-it-runs"


def test_a_namespace_that_is_not_a_kubernetes_name_is_refused(tmp_path, world):
    from app.config import ConfigError
    with pytest.raises(ConfigError, match="namespaces.console"):
        make_client(tmp_path, world, tweak=lambda d: d.update(namespaces={"console": "a; rm -rf /"}))


def test_no_template_writes_a_namespace_into_a_command():
    for f in TEMPLATES.rglob("*.html"):
        hit = re.findall(r"(?:kubectl[^<\n]*?(?:-n|--namespace)[ =])([a-z0-9][\w-]*)", f.read_text())
        assert not hit, (f.name, hit)


def test_the_chart_writes_the_namespaces_of_the_release():
    from tests.test_ui_default_on import NS, render
    cm = next(x for x in render({"namespaces": {"identity": "site-sso", "monitoring": "site-mon"}})
              if x["kind"] == "ConfigMap" and x["metadata"]["name"] == "tockmox-ui")
    assert yaml.safe_load(cm["data"]["config.yaml"])["namespaces"] == {"console": NS, "identity": "site-sso", "monitoring": "site-mon"}


# ------------------------------------------------------------ recovery: what a person sees first

def test_the_recovery_page_starts_from_what_the_person_sees_and_ends_with_commands(tmp_path, world):
    main = adm(tmp_path, world).get("/recovery").text.split("<main", 1)[1]
    order = [main.index(x) for x in ("I cannot sign in", "A page will not load", "Everything is slow", "kubectl")]
    assert order == sorted(order)
    assert 'href="https://grafana.int.example.com' in main and "workstation" in main
    for block in re.findall(r"<pre[^>]*>.*?</pre>", main, re.S):
        assert re.search(r'<pre id="(\w+)"', block), block
    ids = re.findall(r'<pre id="(\w+)"', main)
    assert ids and re.findall(r'data-copy="(\w+)"', main) == ids


def test_the_recovery_page_names_no_console_to_a_stranger_and_works_with_sign_in_down(tmp_path, world):
    r = make_client(tmp_path, world).get("/recovery")
    assert r.status_code == 200 and world.requests == []
    for name in ("https://grafana.", "https://workflows.", "https://longhorn.", "https://llm."):
        assert name not in r.text, name


# ------------------------------------------------------------ documentation links

class DocsHost:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, req):
        self.calls.append(str(req.url))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


PUBLISHED = httpx.Response(200, content=json.dumps({"ref": "v0.8.0", "commit": "x", "tree_sha256": "y"}))


def docs_client(tmp_path, world, host, monkeypatch, groups=("tockmox-admins",)):
    from app import docs_site
    real = docs_site.DocsSite.__init__
    monkeypatch.setattr(docs_site.DocsSite, "__init__",
                        lambda self, url, transport=None, **kw: real(self, url, httpx.MockTransport(host), **kw))
    return make_client(tmp_path, world, groups=list(groups) if groups else None,
                       tweak=lambda d: d["site"].update(docsUrl=DOCS_URL))


def links(t):
    menu = t.split('<header class="top">', 1)[1].split("</header>", 1)[0]
    return re.search(r'href="([^"]+)"[^>]*>Documentation', menu)[1], re.search(r'href="([^"]+)"[^>]*>Help for this page', menu)[1]


@pytest.mark.parametrize("answer", [
    httpx.Response(404), httpx.Response(200, text="<!doctype html><title>not published yet</title>"),
    httpx.Response(302, headers={"location": "https://elsewhere.example"}), httpx.ConnectError("refused"), httpx.ReadTimeout("slow")])
def test_until_the_docs_are_published_both_links_open_the_public_repository_at_the_running_version(tmp_path, world, monkeypatch, answer):
    home, page = links(docs_client(tmp_path, world, DocsHost(answer), monkeypatch).get("/models").text)
    assert home == f"{REPO}/v0.8.0/docs"
    assert page == f"{REPO}/v0.8.0/docs/administration/model-lifecycle.md"


def test_once_published_both_links_open_the_sites_own_docs(tmp_path, world, monkeypatch):
    host = DocsHost(PUBLISHED)
    c = docs_client(tmp_path, world, host, monkeypatch)
    assert links(c.get("/models").text) == (DOCS_URL + "/", DOCS_URL + "/administration/model-lifecycle.html")
    c.get("/models")
    assert host.calls == [DOCS_URL + "/.tockmox-docs-version"]        # one small read, then the cache


@pytest.mark.parametrize("answer,first,how", [
    (PUBLISHED, DOCS_URL + "/administration/changing-your-site.html#example-add-your-first-model",
     DOCS_URL + "/administration/model-lifecycle.html#admit-a-model-then-promote-it"),
    (httpx.Response(404), f"{REPO}/v0.8.0/docs/administration/changing-your-site.md#example-add-your-first-model",
     f"{REPO}/v0.8.0/docs/administration/model-lifecycle.md#admit-a-model-then-promote-it")])
def test_the_models_page_links_the_steps_for_a_running_site_in_its_own_docs(tmp_path, world, monkeypatch, answer, first, how):
    t = docs_client(tmp_path, world, DocsHost(answer), monkeypatch).get("/models").text
    assert f'<a href="{first}" rel="noopener">Add your first one</a>' in t
    assert f'<a href="{how}" rel="noopener">How admission and promotion work</a>' in t      # a link: a keyboard and a finger reach it
    main = t.split("<main", 1)[1]
    assert answer is not PUBLISHED or REPO not in main, "a published site sends nobody to the public repository"
    docs = TEMPLATES.parent.parent.parent / "docs" / "administration"
    assert '<a id="example-add-your-first-model"></a>' in (docs / "changing-your-site.md").read_text()
    assert "## Admit a model, then promote it" in (docs / "model-lifecycle.md").read_text()


def test_a_stranger_never_makes_the_console_read_the_docs_site(tmp_path, world, monkeypatch):
    host = DocsHost(PUBLISHED)
    assert docs_client(tmp_path, world, host, monkeypatch, groups=None).get("/recovery").status_code == 200
    assert host.calls == []


def test_the_docs_marker_is_the_one_publish_docs_writes():
    from app import docs_site
    script = (TEMPLATES.parent.parent.parent / "tools" / "publish-docs.sh").read_text()
    assert f'"$WEB/{docs_site.MARKER}"' in script


def test_the_answer_is_read_again_after_a_while():
    from app.docs_site import DocsSite
    now, host = [0.0], DocsHost(httpx.Response(404))
    d = DocsSite(DOCS_URL, httpx.MockTransport(host), clock=lambda: now[0])
    assert d.published() is False
    host.answer = PUBLISHED
    assert d.published() is False and len(host.calls) == 1
    now[0] = 61
    assert d.published() is True


def test_a_site_on_a_commit_of_the_public_repository_links_that_commit(tmp_path, world):
    sha = "7a067a6d79e7e7c6edffcb1e8ac6ef0c7a27a0b2"
    for a in world.apps:
        a["spec"]["source"]["targetRevision"] = sha
    assert f'href="{REPO}/{sha}/docs"' in adm(tmp_path, world).get("/").text
    for a in world.apps:                                   # a commit of a mirror may not exist in public
        a["spec"]["source"]["repoURL"] = "https://git.example/mirror"
    t = adm(tmp_path, world, tweak=lambda d: d.pop("tockmoxRepo")).get("/").text
    assert f'href="{REPO}/main/docs"' in t


# ------------------------------------------------------------ error pages

def is_page(r):
    return r.headers["content-type"].startswith("text/html") and '<header class="top">' in r.text and 'class="mascot m160"' in r.text


def test_a_refused_form_a_wrong_verb_and_a_bad_field_are_pages(tmp_path, world):
    c = adm(tmp_path, world)
    r = c.post("/check-updates", data={"csrf": "wrong"})
    assert r.status_code == 400 and is_page(r) and "Go back" in text(r.text)
    r = c.request("DELETE", "/about")
    assert r.status_code == 405 and is_page(r) and r.headers["allow"]


def test_a_crash_is_a_page_and_reads_nothing(tmp_path, world, monkeypatch):
    c = adm(tmp_path, world)
    s = c.app.state.sources["apps"]
    monkeypatch.setattr(type(s), "read", lambda self: (_ for _ in ()).throw(RuntimeError("boom")))
    r = c.get("/status")
    assert r.status_code == 500 and is_page(r) and "boom" not in r.text and 'href="/recovery"' in r.text
    assert r.headers["x-frame-options"] == "DENY"


def test_no_route_answers_a_person_with_bare_text():
    for f in (TEMPLATES.parent).glob("*.py"):
        assert not re.search(r'PlainTextResponse\("(bad request|refused)"', f.read_text()), f.name


def test_the_api_and_static_files_keep_their_plain_answers(tmp_path, world):
    c = adm(tmp_path, world)
    assert c.get("/api/v1/nope").headers["content-type"].startswith("application/json")
    assert "<html" not in c.get("/static/nope.css").text


# ------------------------------------------------------------ the menu, About, Updates, Home

def test_help_has_one_way_to_about(tmp_path, world):
    menu = adm(tmp_path, world).get("/").text.split("</header>", 1)[0]
    assert "What's in this build" not in menu and menu.count('href="/about') == 1


def test_the_mascot_on_about_is_the_size_of_the_one_on_an_error_page(tmp_path, world):
    assert 'class="mascot m160"' in adm(tmp_path, world).get("/about").text


def test_last_checked_is_about_the_update_check_only(tmp_path, world):
    world.apps[0]["status"]["reconciledAt"] = "2026-01-01T00:00:00Z"          # an Argo CD warning
    t = adm(tmp_path, world).get("/platform/updates").text
    box = text(t.split("Last checked</div>", 1)[1].split("</section>", 1)[0])
    assert "Argo CD" not in box and "Never" in box and "update check is off" in box


def test_home_leads_with_the_alerts_summary_and_status_keeps_its_name(tmp_path, world):
    world.alerts.append({"labels": {"alertname": "TockmoxCNPGScrapeTargetAbsent", "severity": "warning", "namespace": "x"},
                         "annotations": {"summary": "The database shop/shop-db has no Prometheus scrape target."}})
    c = adm(tmp_path, world)
    h1 = text(c.get("/").text.split('<h1 id="verdict-h">', 1)[1].split("</h1>", 1)[0])
    assert "TockmoxCNPGScrapeTargetAbsent" not in h1
    assert "needs a look: The database shop/shop-db has no Prometheus scrape target. " in h1 + " "
    assert "TockmoxCNPGScrapeTargetAbsent" in "".join(c.get(p).text for p in ("/status", "/status/databases"))


def test_an_alert_without_a_summary_still_has_a_name_on_home(tmp_path, world):
    world.alerts.append({"labels": {"alertname": "SomethingOdd", "severity": "warning"}, "annotations": {}})
    assert "needs a look: SomethingOdd." in text(adm(tmp_path, world).get("/").text)
