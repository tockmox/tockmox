# SPDX-License-Identifier: Apache-2.0
"""Tockmox UI v0: the front door. Read-only by construction.

Route map (DESIGN-2026-10-04-tockmox-ui.md §2):
  /            home: verdict + your apps            (signed in)
  /status      per-layer sync/health, nodes, alerts (admins)
  /about       what is running, what this build holds (signed in; Help > About)
  /platform/updates  version, notes, update notice   (admins; /version redirects here)
  /upgrade     instructions + live preflight        (admins; performs nothing)
  /tabs/<id>   first-party feature tabs             (installed features only)
  /models/...  model lifecycle: catalog, watcher candidates, gated promotion, residency (admins; REQ-0048;
               the watcher that looks upstream is a separate opt-in process, app/watcher.py)
  /nodes/...   inference nodes: inventory, import, add, place (admins; REQ-0047; writes nothing,
               every flow ends in a site-values change for the admin to commit)
  /recovery    what to do when this UI or SSO is down (no login, no data)
  /api/v1/status  the status pages as JSON, read-only, provisional (admins; app/status_api.py)
  /<app>[/..]  302 to the console's own host        (configured ids only)

There is deliberately no route that writes to the cluster, to git, to the gateway or to a node.
The one route that opens a connection to an address an admin typed is POST /nodes/probe,
and it is off until the operator names a range (app/probe.py). Actions (app/actions_routes.py)
do not change that: the UI posts an intent, with the ID token the issuer minted for it, to the separate
tockmox-actions service, which holds the credentials and acts (app/actions_service.py).
"""
from __future__ import annotations

import hmac
import os
import re
import time
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.base import BaseHTTPMiddleware

from . import actions as act
from . import actions_routes
from . import applying
from . import apps_catalog, apps_switch
from . import deployments
from . import docs_site as docs_mod
from . import feed as feedmod
from . import models_routes
from . import names as names_mod
from . import nav
from . import nodes_routes
from . import platform as platform_mod
from . import redirects
from . import registry as registry_mod
from . import sources as sources_mod
from . import stack as stack_mod
from . import status_api
from . import capabilities as capmod
from . import charts as charts_mod
from . import feature_pages as fpages
from . import telemetry
from . import views
from .auth import IDT_MAX_BYTES, OIDC, Sessions, User
from .build_checks import BuildChecks
from .config import Settings, load
from .notes import ReleaseNotes
from .probe import Prober
from .site_history import NO_COPY
from .sources import (CRIT, OK, UNKNOWN, WARN, AlertmanagerSource, ApplicationsSource,
                      DemandSource, InferenceNodesSource, KubeClient, ModelReportSource, NodesSource, PostureSource, PrometheusSource, ConsoleReachSource,
                      OpenApplicationsSource, VerdictSource)

names_mod.install()

HERE = os.path.dirname(os.path.abspath(__file__))
APP_VERSION = "0.0.1-proto"
NEW_FORGE_DAYS = 14                     # how long a missing off-site copy may read as a to-do; under the 15 days of metrics

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
       "form-action 'self'; frame-ancestors 'none'")


def with_form_origins(csp: str, origins) -> str:
    """csp with each of these origins (actions.web_origin) added to form-action, once; nothing else is widened."""
    head, sep, rest = csp.partition("form-action ")
    listed, end, tail = rest.partition(";")
    new = [o for o in dict.fromkeys(origins) if o and o not in listed.split()]
    return head + sep + " ".join([listed, *new]) + end + tail


def csp_for(issuer: str, end_session: bool) -> str:
    """form-action 'self' also governs where a form's REDIRECT may go, and Sign out is a form
    whose answer is a 303 to the issuer's end-session endpoint. With 'self' alone the browser
    blocked that redirect: the click did nothing visible, a second click found the local session
    already gone, and the Authentik session survived (reference site, 0.8.0 testing 2026-10-11).
    The issuer's origin is allowed for that one purpose; nothing else is widened."""
    if not (end_session and issuer.startswith(("https://", "http://"))):
        return CSP
    parts = urlsplit(issuer)
    return CSP.replace("form-action 'self'", f"form-action 'self' {parts.scheme}://{parts.netloc}")

VERDICT_TEXT = {
    OK: ("All systems healthy", "Every check answered and reported healthy."),
    WARN: ("Some things need a look", "Nothing is down, but something is out of sync or degraded."),
    CRIT: ("Needs attention", "At least one check reports a problem."),
    UNKNOWN: ("Status can't be confirmed", "At least one check did not answer, so this page will not call it healthy."),
}
# Home for someone who is not an administrator: (the badge and tab title, the headline, one line under it).
_MEMBER_RUNNING = ("Running", "The platform is running.", "")
MEMBER_WORDS = {
    "ok": _MEMBER_RUNNING,
    # one app that is down can be only a warning here (chat, for example), so this never says that all is well
    "warning": (*_MEMBER_RUNNING[:2], "If an app does not open, tell an administrator."),
    "critical": ("Problem", "Part of the platform has a problem.",
                 "Some apps may not open. Your administrators can see what is wrong."),
    "unknown": ("Unknown", "The console cannot tell how the platform is doing right now.",
                "Your apps may still work. If one does not open, tell an administrator."),
}


def verdict(states) -> str:
    """Critical beats unknown beats warning beats ok. OK needs EVERY check to answer healthy."""
    states = list(states)
    if not states:
        return UNKNOWN
    for s in (CRIT, UNKNOWN, WARN):
        if s in states:
            return s
    return OK


def _asset_version(static_dir: str) -> str:
    """A short hash of the stylesheets, appended to their URLs as ?v=, so a new image is a new URL."""
    import hashlib
    h = hashlib.sha256()
    for rel in ("app.css", "kit/kit-base.css", "kit/kit.css", "kit/tockmox-tokens.css", "kit/shell.js"):
        try:
            with open(os.path.join(static_dir, rel), "rb") as f:
                h.update(f.read())
        except OSError:
            h.update(rel.encode())
    return h.hexdigest()[:10]


class SecurityHeaders(BaseHTTPMiddleware):
    def __init__(self, app, hsts: bool, csp: str = CSP):
        super().__init__(app)
        self.hsts, self.csp = hsts, csp

    async def dispatch(self, request, call_next):
        try:
            resp = await call_next(request)
        except Exception:  # noqa: BLE001 - a crash still gets every header (A10)
            resp = PlainTextResponse("Something went wrong. See /recovery.", status_code=500)
            page = getattr(request.app.state, "crash_page", None)
            if page and not request.url.path.startswith(("/api/", "/static/")):
                try:
                    resp = page(request)
                except Exception:  # noqa: BLE001 - the page itself may be what broke: the plain line stands
                    pass
        h = resp.headers
        # a confirm page names where its own form is redirected to (actions_routes.confirm); no other page does
        h["Content-Security-Policy"] = with_form_origins(self.csp, getattr(request.state, "form_origins", ()))
        h["X-Frame-Options"] = "DENY"
        h["X-Content-Type-Options"] = "nosniff"
        h["Referrer-Policy"] = "same-origin"
        h["Cross-Origin-Opener-Policy"] = "same-origin"
        h["Cross-Origin-Resource-Policy"] = "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), interest-cohort=()"
        if not request.url.path.startswith("/static/"):
            h["Cache-Control"] = "no-store"
        else:
            # Revalidate every time (the ETag makes that a 304): an upgrade must not leave a browser
            # styling new HTML with the previous release's CSS (seen live 2026-10-23).
            h["Cache-Control"] = "no-cache"
        if self.hsts:
            h["Strict-Transport-Security"] = "max-age=31536000"
        return resp


@dataclass
class Transports:
    """Test seam: one httpx transport per upstream. None means the real network."""
    kube: httpx.BaseTransport | None = None
    prometheus: httpx.BaseTransport | None = None
    alertmanager: httpx.BaseTransport | None = None
    oidc: httpx.BaseTransport | None = None
    feed: httpx.BaseTransport | None = None
    posture: httpx.BaseTransport | None = None
    docs: httpx.BaseTransport | None = None       # the site's own documentation host (docs_site.py)
    probe: httpx.BaseTransport | None = None      # inference-node probe (REQ-0047)
    ledger: httpx.BaseTransport | None = None     # agent ledger (Platform Management)
    specialists: httpx.BaseTransport | None = None  # the specialist host: Service Desk and index (Platform Management)
    actions: httpx.BaseTransport | None = None    # the tockmox-actions service
    features: httpx.BaseTransport | None = None   # feature pages' read APIs (feature_pages.py)
    resolver: object = None                       # DNS for the probe; None = socket.getaddrinfo


def create_app(settings: Settings | None = None, transports: Transports | None = None,
               notes_path: str | None = None, registry_path: str | None = None) -> FastAPI:
    s = settings or load()
    tp = transports or Transports()
    telemetry.setup_logging()
    telemetry.serve_from_env()
    app = FastAPI(title="Tockmox UI", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SecurityHeaders, hsts=s.secure_cookies, csp=csp_for(s.oidc_issuer, s.oidc_end_session))
    app.mount("/static", StaticFiles(directory=os.path.join(HERE, "static")), name="static")
    asset_v = _asset_version(os.path.join(HERE, "static"))
    tpl = Jinja2Templates(directory=os.path.join(HERE, "templates"))
    tpl.env.autoescape = True

    def _ago(ts):
        if not ts:
            return "never"
        d = int(time.time() - ts)
        return f"{d}s ago" if d < 60 else (f"{d // 60}m ago" if d < 3600 else f"{d // 3600}h ago")

    tpl.env.filters["ago"] = _ago

    def _iso(ts):
        from datetime import datetime, timezone
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else ""

    def _local(ts, tz=None, zone=False):
        """A time people read, in the site's zone (site.timezone) unless a page names another; zone=True adds the
        zone's abbreviation (the lab walk, 2026-11-01: Activity said 21:25 at 15:25 in Chicago, with no zone)."""
        from datetime import datetime
        from zoneinfo import ZoneInfo
        if not ts:
            return ""
        d = datetime.fromtimestamp(ts, ZoneInfo(tz or s.timezone))
        out = d.strftime("%a %d %b %H:%M") if abs(time.time() - ts) > 86400 * 5 else d.strftime("%a %H:%M")
        return out + d.strftime(" %Z") if zone else out

    def _rel(ts):
        """'in 3h 10m' or '2d 4h ago': relative time, paired with the absolute one in <time>."""
        if not ts:
            return "never"
        d = int(ts - time.time())
        fut, d = d > 0, abs(d)
        txt = (f"{d // 86400}d {d % 86400 // 3600}h" if d >= 86400 else
               f"{d // 3600}h {d % 3600 // 60}m" if d >= 3600 else f"{d // 60}m" if d >= 60 else "under a minute")
        return f"in {txt}" if fut else f"{txt} ago"

    tpl.env.filters.update(iso=_iso, local=_local, rel=_rel, ts=platform_mod._ts,
                           sentence=lambda t: (t[:1].upper() + t[1:]) if t else t,
                           # one URL path segment: "/" and "?" encoded too (Jinja's urlencode keeps "/")
                           pathseg=lambda v: quote(str(v), safe=""))
    # UI standard: exceptions first, folded healthy groups, one state vocabulary.
    tpl.env.globals.update(problems=views.problems, verdict_sentence=views.verdict_sentence,
                           sources_sentence=views.sources_sentence, healthy_parts=views.healthy_parts,
                           app_groups=views.app_groups, not_main=views.not_main, short_ref=views.short_ref)

    sessions = Sessions(s.session_secret, s.session_max_age_s, s.admin_group, s.secure_cookies)
    oidc = OIDC(s.oidc_issuer, s.oidc_client_id, s.oidc_client_secret, s.oidc_redirect_url,
                timeout=s.source_timeout_s, transport=tp.oidc, scopes=s.oidc_scopes)
    kube = KubeClient(s.kube_url, s.kube_token_file, s.kube_ca_file, s.source_timeout_s, tp.kube)
    src_apps = ApplicationsSource(kube, s.argocd_namespace, s.tockmox_repo, stale_after_s=s.argocd_stale_s)
    src_reach = ConsoleReachSource(s.prometheus_url, s.source_timeout_s, tp.prometheus)
    src_nodes = NodesSource(kube)
    src_prom = PrometheusSource(s.prometheus_url, s.source_timeout_s, tp.prometheus)
    src_am = AlertmanagerSource(s.alertmanager_url, s.source_timeout_s, tp.alertmanager,
                                heartbeat=s.alertmanager_heartbeat)
    posture_f = s.feature("posture")
    src_posture = PostureSource(posture_f.options if posture_f else {}, s.source_timeout_s, tp.posture)
    checker = feedmod.UpdateChecker(s.update_enabled, s.update_feed_url, s.update_public_keys,
                                    s.update_interval_s, s.source_timeout_s, tp.feed)
    notes = ReleaseNotes(notes_path or os.environ.get("TOCKMOX_UI_NOTES",
                                                      os.path.join(HERE, "..", "notes", "CHANGELOG.md")))
    # The first-party feature registry (app/features.yaml) and what this build is, from the CHANGELOG it bundles:
    # together they say which pages and tiles carry Preview (registry.py). Checked now, so a typo fails the start.
    reg = registry_mod.load(registry_path)
    build = registry_mod.Build.from_notes(notes.by_version)
    app.state.settings, app.state.checker, app.state.oidc = s, checker, oidc
    src_inodes = InferenceNodesSource(s.prometheus_url, s.nodes.inventory, s.source_timeout_s, tp.prometheus)
    docs_site = docs_mod.DocsSite(s.docs_url, tp.docs)
    prober_kw = {"resolver": tp.resolver} if tp.resolver else {}
    prober = Prober(s.nodes.probe_allowed, s.nodes.probe_denied, s.nodes.probe_timeout_s,
                    s.nodes.probe_max_bytes, tp.probe, **prober_kw)
    app.state.sources = {"apps": src_apps, "nodes": src_nodes, "prometheus": src_prom,
                         "alertmanager": src_am, "posture": src_posture}
    if s.nodes.inventory.nodes:
        # configured nodes join the verdict (AC-47.7); none configured, nothing to say
        app.state.sources["inference_nodes"] = src_inodes
    if s.open_apps is not None:
        # the identity layer's list of applications open to every signed-in user (sources.openApplications)
        app.state.sources["open_applications"] = OpenApplicationsSource(
            kube, s.open_apps.namespace, s.open_apps.configmap, s.open_apps.stale_s)

    # what features contribute, checked now (start-up): pages, a stack part (with its health input), help, a retired tile
    contribs = fpages.registry(s.features, s.apps, reg)
    the_stack = stack_mod.load(site=fpages.stack_additions(s.features, contribs, s.stack_site))
    retired = fpages.retired_tiles(s.features, contribs)
    feature_help = fpages.help_pages(s.features, contribs)

    def feature_marker(f) -> str | None:
        """The one word a feature's pages carry: Private, Preview or Experimental (registry.py)."""
        e = reg.get(f.id)
        return registry_mod.marker(origin=f.options.get("origin"), since=e.since if e else None,
                                   stability=f.stability, build=build)

    def tile_marker(a) -> str | None:
        return registry_mod.marker(origin=a.origin, since=reg.tiles.get(a.id), build=build)
    # trend panels from the same Prometheus, one cached range query per panel per minute.
    the_panels = charts_mod.load()
    for _p in [p for b in the_stack.bands for p in b.parts] + list(the_stack.side):
        if _p.trend and (_p.trend not in the_panels or the_panels[_p.trend].page != "part"):
            raise ValueError(f"stack part {_p.id}: trend {_p.trend!r} is not a part panel in panels.yaml")
    panel_index = {pid: i + 1 for i, pid in enumerate(p for p in the_panels if the_panels[p].page != "part")}
    ranger = charts_mod.RangeReader(s.prometheus_url, s.source_timeout_s, tp.prometheus)
    tpl.env.globals.update(chart_alt=charts_mod.alt, chart_fmt=charts_mod.fmt)
    tpl.env.globals.update(marker_title=registry_mod.marker_title)

    # ------------------------------------------------------------ helpers

    def user_of(request: Request) -> User | None:
        u = sessions.read(request.cookies.get(sessions.session_cookie))
        if u is not None and u.sid in revoked:
            return None
        return u

    revoked: set = set()   # logged-out session ids; per process (one replica in v0), bounded by session max-age

    def tabs_for(u: User):
        # Platform Management is its own area (/platform), never a generic feature tab; a feature with pages
        # (feature_pages.py) puts them where it contributes them, never as a tab.
        return [f for f in s.features if f.enabled and f.id != "platform"
                and not (f.id in contribs and contribs[f.id].pages)
                and (u.is_admin or not f.admin_only)]

    page_sources = fpages.sources_for(s.features, contribs, s.source_timeout_s, tp.features)

    def paged_for(u: User):
        """The enabled features with pages this user may open, in values order."""
        return [f for f in s.features if f.id in page_sources and (u.is_admin or not f.admin_only)]

    home_pages = fpages.home_pages(s.features, contribs)

    def home_area_for(u: User):
        """The pages features put at the top of Home, for this viewer only; None when none is contributed."""
        may = {f.id for f in paged_for(u)}
        out = []
        for f, pid in home_pages:
            if f.id not in may:
                continue
            rd = page_sources[f.id].read(pid)
            pg = dict(rd.page, **fpages.freshness(rd.page)) if rd.page else None
            out.append({"feature": f, "reading": rd, "pg": pg,
                        "age": fpages.age_words(pg["age_s"]) if pg else None})
        return out or None

    def feature_nav(u: User):
        """-> (where each feature's pages sit, the top-bar sections features add, the rail groups by section)."""
        where, secs, groups = {}, [], {}
        for f in paged_for(u):
            c = contribs[f.id]
            marker = feature_marker(f)
            items = tuple(nav.Item(p.title, f"/f/{f.id}/{p.id}", marker=marker) for p in c.pages)
            key = f"f:{f.id}" if c.section else c.rail_section
            where[f.id] = key
            if c.section:
                secs.append((f.name, items[0].href, f.id, marker))
                groups.setdefault(key, []).append(nav.Group(f.name, items))
            else:
                groups.setdefault(key, []).append(nav.Group(c.rail_group, items))
        return where, secs, groups

    def docs_repo_link() -> str:
        """The docs folder in the source repository AT THE RUNNING RELEASE, so the page a reader
        lands on matches what is installed: the release, or the commit when the layers come from that same
        repository (a commit of a mirror may not exist there); else main. Read through
        the cached Applications source; a failure reads as main, never as an error."""
        ref = "main"
        try:
            ver = running_version(src_apps.read())
            if ver.get("version"):
                ref = "v" + str(ver["version"]).lstrip("v")
            elif re.fullmatch(r"[0-9a-f]{40}", str(ver.get("ref") or "")) and ver["layers"] and all(
                    a["repo"].rstrip("/").removesuffix(".git") == s.docs_repo_url.rstrip("/") for a in ver["layers"]):
                ref = ver["ref"]
        except Exception:  # noqa: BLE001
            pass
        return f"{s.docs_repo_url}/tree/{ref}/docs"

    def footer_version(u: User | None) -> dict | None:
        """What the footer says about the version: the RUNNING Tockmox release, read
        from the layers' Argo CD revision through the same cached source as the pages, never the
        UI's own build number. Signed-in only, so an anonymous page never reaches Argo CD; the
        "new version" pill is the admins' (the update check is theirs)."""
        if u is None:
            return None
        try:
            ver = running_version(src_apps.read())
        except Exception:  # noqa: BLE001 - a footer never breaks a page
            return None
        out = {"state": ver["state"], "version": ver.get("version"), "ref": ver.get("ref"), "newer": None}
        if u.is_admin and ver.get("version"):
            lt = _latest_target(ver["version"])
            out["newer"] = lt["version"] if lt else None
        return out

    def platform_on() -> bool:
        return bool(s.feature("platform") and s.feature("platform").enabled)

    def shell_for(u: User | None, path: str, footer: dict | None, repo_link: str, busy=()) -> dict:
        """What the top bar, the rail and the Help menu show on this page (nav.py). busy: capabilities whose Save is
        still being applied, which the notice already speaks for."""
        # the site's own documentation once it is published there; until then the public repository
        own = docs_site.published(look=u is not None)
        docs_url = s.docs_url if own else ""
        docs_home = (docs_url.rstrip("/") + "/") if docs_url else repo_link
        out = {"docs_home": docs_home, "docs_own": own, "sections": [], "section_item": None, "rail": [], "rail_item": None,
               "health": None, "help_href": None, "newer": None, "version_short": "", "initials": "",
               "report_href": f"{s.docs_repo_url.rstrip('/')}/issues", "first_name": "",
               "test_alert": bool(u is not None and u.is_admin and s.actions and s.actions.on("test-alert"))}
        if u is None:
            return out
        tabs = tabs_for(u)
        f_where, f_secs, f_groups = feature_nav(u)
        rail_px = {}
        for fid, key in f_where.items():
            if not key.startswith("f:"):
                rail_px.setdefault(key, []).append(f"/f/{fid}")
        tab_marks = {t.id: feature_marker(t) for t in tabs}
        items = nav.sections(u.is_admin, platform_on(), tabs, f_secs, rail_px, tab_markers=tab_marks)
        sec = nav.section_of(path, f_where)
        out["sections"] = items
        out["section_item"] = nav.current(items, path)
        cap_state = None
        if u.is_admin and sec == "platform":
            # a capability whose switch and deployment disagree puts a warning on the rail item
            cap_rd, cap_rows = capability_rows()
            if cap_rd.fetched_at is None:
                cap_state = "unknown"          # Argo CD did not answer: absence is not green
            else:
                cap_state = "warning" if any(not x["agree"] and x["key"] not in busy for x in cap_rows) else None
        inbox_n = None
        if u.is_admin and sec == "ai":
            # the Inbox item carries the count of candidates still to decide (what the Models page's Needs you shows)
            try:
                import datetime as _dt
                from . import inbox as _ib
                rep = src_report.read()
                inbox_n = len(_ib.split(rep.data.candidates if rep.data else [], _ib.parse((s.lifecycle.raw or {}).get("inbox")),
                                        _dt.datetime.now(_dt.timezone.utc).date())[0]) or None
            except Exception:  # noqa: BLE001 - a rail count never breaks a page
                inbox_n = None
        groups = nav.rail(sec, u.is_admin, platform_on(), admin_tabs=tabs, inbox_count=inbox_n, capabilities_state=cap_state,
                          activity=bool(s.actions and s.actions.any),
                          identity=bool(s.actions and s.actions.any and (s.actions.on("recovery-link") or s.actions.on("add-admin"))),
                          changes=bool(s.actions and s.actions.any and s.actions.on("approve-change")),
                          contributed=f_groups, tab_markers=tab_marks,
                          operations_marker=feature_marker(s.feature("platform")) if platform_on() else None)
        out["rail"], out["rail_item"] = groups, nav.rail_current(groups, path) if groups else None
        if u.is_admin:
            pl = placed(readings())
            out["health"] = stack_mod.pill(pl, more_to_set_up(pl))     # parts, not signals
        page = nav.help_for(path, feature_help)
        out["help_href"] = nav.docs_href(docs_url, repo_link, page) if page else None
        if footer:
            out["newer"] = footer.get("newer")
            out["version_short"] = footer.get("version") or (footer.get("ref") or "")[:7]
        words = (u.name or "").split()
        out["initials"] = "".join(w[:1] for w in words[:2]).upper() or "?"
        out["first_name"] = words[0] if words else "Account"
        return out

    def render(request, name, u: User | None, status_code=200, **ctx):
        ctx.setdefault("status_code", status_code)
        ctx.setdefault("pose", None)
        foot = footer_version(u)
        # signed out, the footer links main: no source is read for an anonymous page
        repo_link = docs_repo_link() if u else f"{s.docs_repo_url}/tree/main/docs"
        look = getattr(app.state, "applying_notice", None)          # "Applying changes...", for whoever saved one
        ctx["applying"] = look(request, u) if look else []
        busy = {n["id"] for n in ctx["applying"] if n["state"] in (applying.WORKING, applying.DONE)}
        ctx.update(request=request, user=u, site=s, tabs=tabs_for(u) if u else [],
                   platform_on=platform_on(),
                   app_version=APP_VERSION, path=request.url.path, verdict_text=VERDICT_TEXT,
                   footer=foot, asset_v=asset_v, kit_static="/static/kit", docs_repo_link=repo_link,
                   docs_page=lambda page: nav.docs_href(s.docs_url if docs_site.published() else "", repo_link, page),
                   shell=shell_for(u, request.url.path, foot, repo_link, busy),
                   trend_panels=lambda page: trends(page, u))
        resp = tpl.TemplateResponse(request, name, ctx, status_code=status_code)
        if ctx["applying"]:
            app.state.applying_noticed(request, u, resp, ctx["applying"])
        return resp

    def need_login(request: Request):
        nxt = request.url.path + (("?" + request.url.query) if request.url.query else "")
        return RedirectResponse("/login?next=" + quote(nxt, safe=""), status_code=302)

    def forbidden(request, u):
        return render(request, "error.html", u, status_code=403, title="Not available",
                      message="This page is for platform administrators.")

    def csrf_ok(u: User, token: str) -> bool:
        return bool(token) and hmac.compare_digest(u.csrf.encode(), token.encode())

    def readings():
        return {k: v.read() for k, v in app.state.sources.items()
                if k != "posture"}

    def grafana_for(u: User | None) -> str:
        g = s.app("grafana")
        return g.url if (u is not None and g and g.visible_to(set(u.groups))) else ""

    def trends(page: str, u: User | None, namespaces=()) -> list:
        """The panels for one page (or one part's drawer panel), read and drawn. Admins only, like every
        page that shows them."""
        if u is None or not u.is_admin:
            return []
        g = grafana_for(u)
        return [charts_mod.read(ranger, p, namespaces, charts_mod.board_href(g, p, panel_index.get(p.id)))
                for p in the_panels.values() if p.page == page]

    def part_trend(pv, u: User | None):
        """The drawer's 7-day panel: the part's own `trend`, else alerts firing in its namespaces."""
        if u is None or not u.is_admin:
            return None
        pid = pv.part.trend or ("part-alerts" if pv.part.namespaces else "")
        p = the_panels.get(pid)
        if p is None:
            return None
        return charts_mod.read(ranger, p, pv.part.namespaces, charts_mod.board_href(grafana_for(u), p))

    cron_cache = {"t": 0.0, "v": None}

    def cron_known():
        """The CronJobs Prometheus knows (kube-state-metrics), so Run now is offered only for one that exists. None
        when Prometheus cannot say: the button shows, and the service says so if the CronJob is gone."""
        if not (s.actions and s.actions.on("run-job")) or not s.prometheus_url:
            return None
        if time.time() - cron_cache["t"] < 60:
            return cron_cache["v"]
        v = None
        try:
            with httpx.Client(base_url=s.prometheus_url, timeout=s.source_timeout_s, transport=tp.prometheus) as c:
                r = c.get("/api/v1/query", params={"query": "kube_cronjob_info"})
                r.raise_for_status()
                v = {(x["metric"].get("namespace", ""), x["metric"].get("cronjob", ""))
                     for x in r.json()["data"]["result"]}
        except Exception:  # noqa: BLE001
            v = None
        cron_cache.update(t=time.time(), v=v)
        return v

    copy_cache = {"t": 0.0, "v": False}

    def copy_never_configured() -> bool:
        """True only for a built-in forge younger than NEW_FORGE_DAYS that has never held an off-site copy's Secret. The
        alert for "no off-site copy" is the same when none was ever set up and when the copy was deleted; bootstrap-forge
        writes that Secret with the copy job, so one seen at any time in those days, gone now or not, means there was a
        copy. The window is inside the chart's 15 days of metrics and covers the forge's whole life. No answer, no Secret
        seen, or an older forge: False, and the alert stays a warning."""
        if not s.prometheus_url:
            return False
        if time.time() - copy_cache["t"] < 60:
            return copy_cache["v"]
        v = False
        ns = next((p.namespaces[0] for p in the_stack.side if p.id == "site-repository" and p.namespaces), "")
        try:
            with httpx.Client(base_url=s.prometheus_url, timeout=s.source_timeout_s, transport=tp.prometheus) as c:
                def ask(q):
                    r = c.get("/api/v1/query", params={"query": q})
                    r.raise_for_status()
                    return r.json()["data"]["result"]
                made = [float(x["value"][1]) for x in ask('kube_namespace_created{namespace="%s"}' % ns)]
                if made and 0 <= time.time() - min(made) < NEW_FORGE_DAYS * 86400:
                    names = [x["metric"].get("secret", "") for x in
                             ask('last_over_time(kube_secret_info{namespace="%s"}[%dd])' % (ns, NEW_FORGE_DAYS))]
                    v = bool(names) and all(names) and not any(n.endswith("-offsite") for n in names)
        except Exception:  # noqa: BLE001 - no proof means the alert stays a warning
            v = False
        copy_cache.update(t=time.time(), v=v)
        return v

    def day_or_time(ts):
        """'29 Sep', or '14:05 CST' for something since yesterday, in the site's zone."""
        from datetime import datetime
        from zoneinfo import ZoneInfo
        d = datetime.fromtimestamp(ts, ZoneInfo(s.timezone))
        return d.strftime("%H:%M %Z") if time.time() - ts < 86400 else f"{d.day} {d.strftime('%b')}"

    def placed(r):
        """Every signal on its part of the stack (app/stack.py)."""
        apps = r["apps"].data if r.get("apps") is not None and r["apps"].data else []
        am = r.get("alertmanager")
        firing = {x.get("name") for x in (am.data or [])} if am is not None else set()
        never = {NO_COPY} if NO_COPY in firing and copy_never_configured() else ()
        return stack_mod.place(the_stack, r, sources_mod.pipeline_alerts(s.alertmanager_heartbeat),
                               {a["name"] for a in src_apps.stale(apps)}, since=views.since, never_set_up=never, when=day_or_time)

    def more_to_set_up(pl) -> tuple:
        """A model for chat, when chat and the model gateway both run here and the configuration names no model. The
        chart writes the gateway's block, and its model list only when there is a model. No block, or an empty list a
        site wrote itself, cannot say what the gateway routes: then nothing is said."""
        gw = (s.nodes.raw or {}).get("gateway")
        known = isinstance(gw, dict) and gw.get("modelList") != []
        runs = {"model-gateway", "chat-console"} <= set(pl.by_id) and dict(s.capabilities).get("aiPlane", True)
        return (("a model for chat", "/models"),) if known and runs and deployments.no_models(s) else ()

    def running_version(apps_reading):
        # Stale data never vouches for the running version (fresh-eyes review,
        # finding 2) ... but the data that has to be fresh is the TOCKMOX LAYERS'.
        # Formerly any stale application, a drill leftover included, made
        # this refuse while every layer was fresh and on one release.
        apps = apps_reading.data
        if apps is None or apps_reading.fetched_at is None:
            # No answer this time: what `data` holds is the last good answer,
            # kept for display, and a cached answer never vouches.
            return {"state": "unknown", "version": None, "layers": [],
                    "reason": f"Argo CD could not be read just now ({apps_reading.reason or 'no answer'})."}
        layers = src_apps.tockmox_layers(apps)
        stale_layers = [a["name"] for a in src_apps.stale(layers)]
        if stale_layers:
            return {"state": "unknown", "version": None, "layers": layers,
                    "reason": f"{len(stale_layers)} Tockmox layer(s) not reconciled recently: "
                              f"{', '.join(stale_layers)}. Their revision is the last one Argo CD recorded, "
                              "so it does not vouch for what is running."}
        if not layers:
            return {"state": "unknown", "version": None, "layers": [],
                    "reason": f"No Argo CD application matches {src_apps.layer_rule()}."}
        revs = sorted({a["revision"] for a in layers if a["revision"]})
        if not revs:
            return {"state": "unknown", "version": None, "layers": layers,
                    "reason": "The Tockmox layers name no target revision."}
        if len(revs) > 1:
            return {"state": "mixed", "version": None, "layers": layers, "revisions": revs}
        if not feedmod.parse_version(revs[0]):
            # a floating ref ("main") is not a release: no comparison, no upgrade arithmetic
            return {"state": "floating", "version": None, "ref": revs[0], "layers": layers}
        return {"state": "single", "version": revs[0], "layers": layers}

    # ------------------------------------------------------------ public routes

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz():
        return "ok"

    @app.get("/recovery", response_class=HTMLResponse)
    def recovery(request: Request):
        u = user_of(request)
        iss, am = urlsplit(s.oidc_issuer), urlsplit(s.alertmanager_url)
        own = docs_site.published(look=u is not None)
        return render(request, "recovery.html", u, argocd_ns=s.argocd_namespace, ns=s.namespaces,
                      auth_url=f"{iss.scheme}://{iss.netloc}/" if iss.netloc else "",
                      alert_svc=(am.hostname or "alertmanager").split(".")[0], alert_port=am.port or 9093,
                      consoles=[a for a in s.apps if u and a.id in ("grafana", "argocd") and a.visible_to(set(u.groups))],
                      help_link=nav.docs_href(s.docs_url if own else "",
                                              docs_repo_link() if u else f"{s.docs_repo_url}/tree/main/docs",
                                              nav.HELP_MAP["/recovery"]))

    @app.get("/login")
    def login(request: Request, next: str = "/"):
        if not next.startswith("/") or next.startswith("//") or "\\" in next:
            next = "/"
        try:
            url, st = oidc.begin()
        except Exception as e:  # noqa: BLE001
            telemetry.oidc_failure("discovery", e)
            return render(request, "error.html", None, status_code=503, title="Sign-in is unavailable",
                          message="The identity provider did not answer. If you were already signed in, "
                                  "your session still works. Otherwise see the recovery page.")
        st["next"] = next
        resp = RedirectResponse(url, status_code=302)
        resp.set_cookie(sessions.login_cookie, sessions.l.dumps(st), max_age=600, **sessions.cookie_args())
        return resp

    @app.get("/auth/callback")
    def callback(request: Request, code: str = "", state: str = "", error: str = ""):
        # An action's confirmation comes back here too (the one redirect URI the issuer knows): its own cookie and
        # state say so (app/actions_routes.py); anything else is a sign-in.
        fin = getattr(app.state, "action_finish", None)
        done = fin(request, code, state, error) if fin else None
        if done is not None:
            return done
        raw = request.cookies.get(sessions.login_cookie)
        try:
            st = sessions.l.loads(raw or "", max_age=600)
        except Exception:  # noqa: BLE001
            st = None
        if error or not st or not code or not hmac.compare_digest(str(st.get("state", "")).encode(), state.encode()):
            return render(request, "error.html", None, status_code=400, title="Sign-in did not complete",
                          message="The sign-in response could not be matched to a request from this browser. "
                                  "Start again from the home page.")
        try:
            claims = oidc.finish(code, st)
        except Exception as e:  # noqa: BLE001
            telemetry.oidc_failure("token", e)
            return render(request, "error.html", None, status_code=502, title="Sign-in did not complete",
                          message="The identity provider's answer could not be verified.")
        name = claims.get("name") or claims.get("preferred_username") or claims["sub"]
        resp = RedirectResponse(st.get("next") or "/", status_code=302)
        resp.set_cookie(sessions.session_cookie, sessions.issue(claims["sub"], name, claims["groups"]),
                        max_age=s.session_max_age_s, **sessions.cookie_args())
        idt = claims.get("_id_token") or ""
        if s.oidc_end_session and idt and len(idt) <= IDT_MAX_BYTES:
            resp.set_cookie(sessions.idt_cookie, idt, max_age=s.session_max_age_s, **sessions.cookie_args())
        resp.delete_cookie(sessions.login_cookie, path="/", secure=s.secure_cookies, httponly=True)
        return resp

    @app.post("/logout")
    def logout(request: Request, csrf: str = Form("")):
        u = user_of(request)
        if u and not csrf_ok(u, csrf):
            raise HTTPException(400)
        if u:
            revoked.add(u.sid)
        # SIGN OUT ENDS THE IDENTITY PROVIDER'S SESSION TOO (0.8.0 testing 2026-10-11):
        # RP-initiated logout at the issuer's end_session_endpoint. Whether that ends the whole
        # Authentik session or only this application's is the provider's invalidation flow
        # (default-invalidation-flow ends it; default-provider-invalidation-flow, Authentik's default
        # for new providers, does not), docs/administration/tockmox-ui.md. The local session is
        # gone either way; an issuer that cannot be reached leaves the user on our own page.
        dest = None
        if u and s.oidc_end_session and s.oidc_issuer:
            dest = oidc.end_session_url(s.oidc_post_logout_url, request.cookies.get(sessions.idt_cookie, ""))
        if dest:
            resp = RedirectResponse(dest, status_code=303)
        else:
            resp = render(request, "signed_out.html", None)
        resp.delete_cookie(sessions.session_cookie, path="/", secure=s.secure_cookies, httponly=True)
        resp.delete_cookie(sessions.idt_cookie, path="/", secure=s.secure_cookies, httponly=True)
        return resp

    # ------------------------------------------------------------ signed-in routes

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        u = user_of(request)
        if not u:
            return need_login(request)
        r = readings()
        v = verdict(x.state for x in r.values())
        apps = [a for a in s.apps if a.visible_to(set(u.groups)) and a.id not in retired]
        ver = running_version(r["apps"]) if u.is_admin else None
        pl = None
        if u.is_admin:
            checker.check()
            pl = placed(r)                  # Home reads the same part states as Status
        hm = stack_mod.home(pl, more_to_set_up(pl)) if pl is not None else None
        return render(request, "home.html", u, verdict=v, member_words=MEMBER_WORDS.get(v, MEMBER_WORDS["unknown"]), readings=r, apps=apps, version=ver,
                      home_area=home_area_for(u),
                      tile_markers={a.id: tile_marker(a) for a in apps},
                      target=_latest_target(ver.get("version")) if ver else None,
                      pipeline=list(sources_mod.pipeline_alerts(s.alertmanager_heartbeat)),
                      placed=pl, home=hm, home_rule=stack_mod.rule_state(hm) if hm else None)

    def goto_for(u: User, pv) -> list[dict]:
        """The drawer's "Go to" buttons: only what the part declares and the viewer can open. The part's own
        interface (its `app`, at the address configured for it) comes first; it stays when the part shows a problem
        and is greyed out, marked not responding, only when the console's own probe says it does not answer."""
        groups = set(u.groups)
        out = []
        for kind, val in pv.part.goto:
            if kind == "app":
                a = s.app(val)
                if a and a.visible_to(groups):
                    out.append({"label": a.name, "href": a.url, "ext": True, "down": not src_reach.answering(a.url)})
        argo = s.app("argocd")
        apps = [x["what"].removesuffix(" application") for x in pv.signals if x["source"] == "apps"]
        if argo and argo.visible_to(groups) and apps and pv.part.source != "apps":
            first = next((x["what"].removesuffix(" application") for x in pv.wrong if x["source"] == "apps"), apps[0])
            out.append({"label": "Argo CD app", "href": f"{argo.url.rstrip('/')}/applications/{s.argocd_namespace}/{quote(first)}", "ext": True})
        for kind, val in pv.part.goto:
            if kind == "grafana":
                g = s.app("grafana")
                if g and g.visible_to(groups):
                    out.append({"label": "Grafana board", "href": f"{g.url.rstrip('/')}/d/{quote(val)}", "ext": True})
        if pv.part.runbook:
            out.append({"label": "Runbook", "href": nav.docs_href(s.docs_url if docs_site.published() else "", docs_repo_link(), pv.part.runbook), "ext": False})
        return out

    def next_step(u: User, pv) -> dict | None:
        """The one link beside a row's sentence: Argo CD for an application, else what to do about the part; None when
        the part has neither, and the row links its own drawer."""
        if not pv.wrong:
            return None
        links = {g["label"]: g for g in goto_for(u, pv)}
        if pv.wrong[0]["source"] == "apps" and "Argo CD app" in links:
            return dict(links["Argo CD app"], label="Open in Argo CD")
        return dict(links["Runbook"], label="What to do") if "Runbook" in links else None

    def status_page(request: Request, pid: str | None):
        u = user_of(request)
        if not u:
            return need_login(request)
        if not u.is_admin:
            return forbidden(request, u)
        r = readings()
        pl = placed(r)
        sel = None
        if pid is not None:
            sel = pl.by_id.get(pid)
            if sel is None:
                return render(request, "error.html", u, status_code=404, title="No such part",
                              message=f"The stack has no part called {pid!r} on this install.")
        view = "list" if request.query_params.get("view") == "list" else "stack"
        only = request.query_params.get("only") == "problems"
        g = s.app("grafana")
        return render(request, "status.html", u, readings=r, verdict=verdict(x.state for x in r.values()),
                      now=time.time(), heartbeat=s.alertmanager_heartbeat or "Watchdog",
                      pipeline=list(sources_mod.pipeline_alerts(s.alertmanager_heartbeat)),
                      hb_purpose=sources_mod.HEARTBEAT_PURPOSE, placed=pl, sel=sel, view=view, only=only,
                      goto=goto_for(u, sel) if sel else [], next_step=lambda pv: next_step(u, pv), stack_summary=stack_mod.summary(pl), unseen=stack_mod.unseen(pl),
                      actions=actions_routes.part_actions(s.actions, sel, cron_known()) if sel else [],
                      silences=actions_routes.silences_on(sel) if sel else [],
                      expire_on=bool(s.actions and s.actions.on("expire")),
                      status_trends=trends("status", u), sel_trend=part_trend(sel, u) if sel else None,
                      grafana=g if g and g.visible_to(set(u.groups)) else None)

    @app.get("/status", response_class=HTMLResponse)
    def status(request: Request):
        return status_page(request, None)

    @app.get("/status/{pid}", response_class=HTMLResponse)
    def status_part(request: Request, pid: str):
        # The drawer for one part, server-rendered, so it opens and deep-links without JavaScript.
        return status_page(request, pid)

    def _latest_target(cur):
        st = checker.state
        if st.verified and cur:
            lt = st.latest()
            if lt and feedmod.newer(lt["version"], cur):
                return lt
        return None

    def capability_rows():
        rd = src_apps.read()
        apps = rd.data if rd.fetched_at is not None else None
        stale = {a["name"] for a in src_apps.stale(apps)} if apps else set()
        return rd, capmod.evaluate(dict(s.capabilities), apps, stale)

    @app.get("/capabilities")
    def capabilities_moved(request: Request):
        # The page is Platform > Settings since 0.9.0; the old address keeps working for bookmarks and links.
        q = request.url.query
        return RedirectResponse("/platform/settings" + (f"?{q}" if q else ""), status_code=308)

    @app.get("/platform/settings", response_class=HTMLResponse)
    def settings_page(request: Request):
        """Platform > Settings: every capability, what it is set to, what runs, and who set it; then the console's own
        features. Turn on and Turn off open the Save panel. What the site repository holds comes from tockmox-actions
        (app.state.settings_state); without it the page shows what the AI layer resolved and changes nothing."""
        u = user_of(request)
        if not u:
            return need_login(request)
        if not u.is_admin:
            return forbidden(request, u)
        rd, rows = capability_rows()
        now = app.state.settings_state()
        for r in rows:
            g = r["git"] = now["rows"].get(r["key"])
            r["always_why"] = capmod.ALWAYS_ON[r["key"]].why if r["key"] in capmod.ALWAYS_ON else ""
            r.update(applying.row(r, g, time.time(), sources_mod._parse_ts))
            if g and g["where"] in ("file", "default") and isinstance(g["value"], bool):
                # saved in the site repository, which may be a few minutes ahead of what the AI layer last read
                r["configured"] = "on" if g["value"] else "off"
                r["agree"] = r["deployed"] == "unknown" or r["deployed"] == r["configured"]
        feats = console_features()
        mine = {n["id"]: n for n in app.state.applying_notice(request, u) if n["kind"] == "feature"}
        for f in feats:                      # the site's file is not read for these: the person's own notice says it
            n = mine.get(f["id"])
            f["applying"] = ("on" if n["on"] else "off") if n and n["state"] == applying.WORKING else ""
        # Experimental ones get their own section: what is still maturing is seen as
        # such before it is turned on. Turning one on still goes through the same change as any other row.
        off_in_git = nav.docs_href(s.docs_url if docs_site.published() else "", docs_repo_link(),
                                   "administration/capabilities.md") + "#turn-off-backups-or-network-isolation"
        return render(request, "capabilities.html", u, apps_reading=rd, now=now, off_in_git=off_in_git,
                      app_rows=application_rows(rd, now),
                      rows=[r for r in rows if r["stability"] != "experimental"],
                      x_rows=[r for r in rows if r["stability"] == "experimental"],
                      features=[f for f in feats if f["stability"] != "experimental"],
                      x_features=[f for f in feats if f["stability"] == "experimental"],
                      feature_change_on=bool(s.actions and s.actions.any and s.actions.on("set-feature")
                                             and not now["paused"] and not now["err"]))

    def application_rows(rd, now) -> list[dict] | None:
        """The Applications part of Platform > Settings (apps_switch.py): None where this site's Save is off, so the part
        is not drawn. A read that failed gives rows that say cannot tell and carry no button; so does a page whose
        settings could not be read (now: what Settings reads), where nothing can be saved."""
        get = getattr(app.state, "apps_state", None)
        st = get() if get else {"can_save": False}
        if not st["can_save"]:
            return None
        try:
            catalog = apps_catalog.load()
        except ValueError:
            return []
        return apps_switch.rows(catalog, st["read"], rd.data if rd.fetched_at is not None else None,
                                not now["paused"] and not now["err"])

    def console_features() -> list[dict]:
        """Every console feature the registry knows or the site configures: on or off, how mature, and whether
        the console can open the change that switches it (only the kinds act.FEATURES names)."""
        out, seen = [], set()
        for fid in list(reg.features) + [f.id for f in s.features]:
            if fid in seen:
                continue
            seen.add(fid)
            f, e = s.feature(fid), reg.get(fid)
            on = platform_on() if fid == "platform" else bool(f and f.enabled)
            key = ".".join(act.FEATURES[fid][1][1:]) if fid in act.FEATURES else f"config.features.{fid}.enabled"
            out.append({"id": fid, "name": f.name if f else e.name, "key": key, "on": on,
                        "stability": (f.stability if f else None) or (e.stability if e else "stable"),
                        "what": e.about if e and e.about else "A console feature your site configures.",
                        "switchable": fid in act.FEATURES})
        return out

    @app.get("/version")
    def version_moved(request: Request):
        # Version split into Help > About (what is running) and Platform > Updates (checking and
        # upgrading). The old URL keeps working for bookmarks and old links.
        return RedirectResponse("/platform/updates", status_code=308)

    @app.get("/about", response_class=HTMLResponse)
    def about(request: Request):
        """Help > About: what is running and what this build contains, for every signed-in user. The update
        feed and the upgrade path stay with the admins (Platform > Updates)."""
        u = user_of(request)
        if not u:
            return need_login(request)
        ver = running_version(src_apps.read())
        cur = ver.get("version")
        return render(request, "about.html", u, ver=ver, notes=notes.get(cur) if cur else notes.first(),
                      notes_of_build=not cur, ui_version=APP_VERSION)

    @app.get("/platform/updates", response_class=HTMLResponse)
    def version(request: Request):
        u = user_of(request)
        if not u:
            return need_login(request)
        if not u.is_admin:
            return forbidden(request, u)
        r = {"apps": src_apps.read()}
        ver = running_version(r["apps"])
        st = checker.check()
        cur = ver.get("version")
        return render(request, "version.html", u, ver=ver, apps_reading=r["apps"], feed=st,
                      target=_latest_target(cur), notes=notes.get(cur) if cur else notes.first(),
                      notes_of_build=not cur)

    @app.post("/check-updates")
    def check_updates(request: Request, csrf: str = Form("")):
        u = user_of(request)
        if not u:
            return need_login(request)
        if not u.is_admin:
            return forbidden(request, u)
        if not csrf_ok(u, csrf):
            raise HTTPException(400)
        checker.check(force=True)
        return RedirectResponse("/platform/updates", status_code=303)

    def upgrade_plan(to: str = "") -> dict:
        """The Upgrade page's preflight for a target release, as data: the page draws it, and the console's upgrade
        change (bump-release) carries it. Performs nothing."""
        r = readings()
        ver = running_version(r["apps"])
        cur = ver.get("version")
        st = checker.state
        tgt = (to or "").strip()
        if tgt and not feedmod.parse_version(tgt):
            tgt = ""
        if not tgt:
            lt = _latest_target(cur)
            tgt = lt["version"] if lt else ""
        apps = r["apps"].data or []
        layers = ver.get("layers") or []
        alerts = [a for a in (r["alertmanager"].data or []) if a["severity"] == "critical"
                  and a["name"] not in sources_mod.pipeline_alerts(s.alertmanager_heartbeat)]

        def chk(label, state, detail, manual=False):
            return {"label": label, "state": state, "detail": detail, "manual": manual}

        fresh_apps = r["apps"].state != UNKNOWN
        checks = [
            chk("Every layer is Synced",
                (OK if all(a["sync"] == "Synced" for a in apps) else CRIT) if fresh_apps and apps else UNKNOWN,
                r["apps"].reason or ""),
            chk("Every layer is Healthy",
                (OK if all(a["health"] == "Healthy" for a in apps) else CRIT) if fresh_apps and apps else UNKNOWN,
                ""),
            chk("All Tockmox layers are on one revision",
                {"single": OK, "mixed": CRIT}.get(ver["state"], UNKNOWN),
                ", ".join(ver.get("revisions", [])) if ver["state"] == "mixed" else (cur or "")),
            chk("No critical alerts are firing",
                (OK if not alerts else CRIT) if r["alertmanager"].state != UNKNOWN else UNKNOWN,
                ", ".join(a["name"] for a in alerts[:5]) or r["alertmanager"].reason),
        ]
        rel = st.release(tgt) if (st.verified and tgt) else None
        path = st.between(cur, tgt) if (st.verified and cur and tgt) else []
        if rel and rel.get("minUpgradeFrom") and cur:
            ok = not feedmod.newer(rel["minUpgradeFrom"], cur)
            checks.append(chk(f"This release can be reached from {cur}", OK if ok else CRIT,
                              f"needs {rel['minUpgradeFrom']} or later"))
        checks.append(chk("You have restored a backup at least once (the upgrade page requires it)",
                          UNKNOWN, "This UI cannot see your restore drills yet. Check it yourself.", manual=True))
        if cur and tgt:
            checks.insert(4, chk(f"{tgt} is newer than {cur}", OK if feedmod.newer(tgt, cur) else CRIT,
                                 "" if feedmod.newer(tgt, cur) else "this would be a downgrade or a no-op; the guide does not cover it"))
        kind = feedmod.bump_kind(cur or "", tgt) if tgt else "unknown"
        steps = {"patch": [0, 1, 5, 6, 7], "minor": [0, 1, 2, 3, 4, 5, 6, 7],
                 "major": [0, 1, 2, 3, 4, 5, 6, 7]}.get(kind, [0, 1, 2, 3, 4, 5, 6, 7])
        breaking = []
        for rr in path:
            for b in rr.get("breaking") or []:
                breaking.append((rr["version"], str(b)))
        return dict(cur=cur, tgt=tgt, kind=kind, steps=steps, checks=checks,
                    ready=all(c["state"] == OK for c in checks if not c["manual"]),
                    breaking=breaking, feed=st, ver=ver, verified=bool(st.verified),
                    cur_rev=("v" + cur.lstrip("v")) if cur and feedmod.parse_version(cur) else None,
                    tgt_rev=("v" + tgt.lstrip("v")) if tgt and not tgt.startswith("v") else tgt)

    @app.get("/upgrade", response_class=HTMLResponse)
    def upgrade(request: Request, to: str = ""):
        u = user_of(request)
        if not u:
            return need_login(request)
        if not u.is_admin:
            return forbidden(request, u)
        pl = upgrade_plan(to)
        bump_on = bool(s.actions and s.actions.any and s.actions.on("bump-release"))
        return render(request, "upgrade.html", u, cur=pl["cur"], tgt=pl["tgt"], kind=pl["kind"], steps=pl["steps"],
                      checks=pl["checks"], ready=pl["ready"], breaking=pl["breaking"], feed=pl["feed"], ver=pl["ver"],
                      argocd_ns=s.argocd_namespace, cur_rev=pl["cur_rev"], tgt_rev=pl["tgt_rev"],
                      bump_on=bump_on, verified=pl["verified"])

    @app.get("/tabs/{fid}", response_class=HTMLResponse)
    def tab(request: Request, fid: str):
        u = user_of(request)
        if not u:
            return need_login(request)
        f = next((t for t in tabs_for(u) if t.id == fid), None)
        if f is None:
            # absent, not locked (council C1): an uninstalled feature has no page
            return render(request, "error.html", u, status_code=404, title="Not found",
                          message="There is no such page.")
        if fid == "posture":
            rd = src_posture.read()
            age = None
            try:
                started = sources_mod._parse_ts(((rd.data or {}).get("run") or {}).get("startedAt"))
                if started is not None:
                    sec = max(0, int(time.time() - started))
                    age = f"{sec // 86400}d {sec % 86400 // 3600}h" if sec >= 86400 else f"{sec // 3600}h {sec % 3600 // 60}m" if sec >= 3600 else f"{sec // 60}m"
            except Exception:  # noqa: BLE001
                age = None
            return render(request, "tab_posture.html", u, feature=f, reading=rd, report_age=age)
        return render(request, "tab_generic.html", u, feature=f)

    # ------------------------------------------------------------ feature pages (feature_pages.py)

    @app.get("/f/{fid}", response_class=HTMLResponse)
    def feature_home(request: Request, fid: str):
        u = user_of(request)
        if not u:
            return need_login(request)
        f = next((x for x in paged_for(u) if x.id == fid), None)
        if f is None:
            return render(request, "error.html", u, status_code=404, title="Not found", message="There is no such page.")
        # built from the configured feature, never from the request's path (only a configured id reaches here)
        return RedirectResponse(f"/f/{f.id}/{contribs[f.id].pages[0].id}", status_code=303)

    @app.get("/f/{fid}/{pid}", response_class=HTMLResponse)
    def feature_page(request: Request, fid: str, pid: str):
        u = user_of(request)
        if not u:
            return need_login(request)
        f = next((x for x in paged_for(u) if x.id == fid), None)
        ref = next((p for p in contribs[fid].pages if p.id == pid), None) if f else None
        if ref is None:
            # absent, not locked: a feature that is off, or a page it does not list, has no page here
            return render(request, "error.html", u, status_code=404, title="Not found", message="There is no such page.")
        rd = page_sources[fid].read(pid)
        pg = dict(rd.page, **fpages.freshness(rd.page)) if rd.page else None     # age as of now, not of the fetch
        return render(request, "feature_page.html", u, feature=f, ref=ref, reading=rd, pg=pg,
                      page_marker=feature_marker(f),
                      age=fpages.age_words(pg["age_s"]) if pg else None)

    # ------------------------------------------------------------ inference nodes (REQ-0047)

    src_report = ModelReportSource(s.lifecycle.report_file, s.lifecycle.report_max_age_s)
    build_checks = BuildChecks(prober)       # the last build check: read by POST /models/builds, shown on the node pages
    src_forge_jobs = platform_mod.CronJobsSource(s.prometheus_url, s.source_timeout_s, tp.prometheus)
    def site_repo() -> str:
        """The site repository's address as the layers' own Applications name it, "" when they do not agree on one."""
        try:
            named = {a.get("site_repo") for a in src_apps.read().data or []} - {"", None}
        except Exception:  # noqa: BLE001
            return ""
        return named.pop() if len(named) == 1 else ""

    def ai_site_revision() -> str:
        """The site commit Argo CD last synced for the AI layer (whose values the models and nodes pages render)."""
        try:
            apps = src_apps.read().data or []
        except Exception:  # noqa: BLE001
            return ""
        ai = [a for a in apps if a.get("path", "").strip("/").endswith("charts/tockmox-ai")]
        return str(ai[0].get("site_revision") or "") if len(ai) == 1 else ""

    actions_routes.register(app, s, render, user_of, need_login, forbidden, csrf_ok, sessions, oidc,
                            lambda: placed(readings()), transport=tp.actions,
                            active_silences=lambda: src_am._console_silences(),
                            forge_jobs=src_forge_jobs.read, alerts_now=src_am.read, site_revision=ai_site_revision,
                            upgrade_plan=upgrade_plan, capability_rows=capability_rows, site_repo=site_repo,
                            feature_on=lambda f: platform_on() if f == "platform" else False)
    nodes_routes.register(app, s, render, user_of, need_login, forbidden, csrf_ok, src_inodes, prober, APP_VERSION,
                          src_report=src_report, build_checks=build_checks)

    # ------------------------------------------------------------ model lifecycle (REQ-0048)

    src_demand = DemandSource(s.prometheus_url, s.lifecycle.demand_query, s.source_timeout_s, tp.prometheus)
    src_verdicts = VerdictSource(s.lifecycle.verdicts_dir, s.lifecycle.verdicts_repo_path)
    models_routes.register(app, s, render, user_of, need_login, forbidden, csrf_ok, src_report, src_demand, APP_VERSION,
                           src_verdicts, prober, build_checks=build_checks)

    # ------------------------------------------------------------ platform management (DESIGN-2026-10-23)

    platform_mod.register(app, s, render, user_of, need_login, forbidden, kube, tp)

    # ------------------------------------------------------------ read-only status API

    status_api.register(app, user_of, readings, verdict, running_version, src_apps, APP_VERSION,
                        capabilities=lambda: capability_rows()[1])

    # ------------------------------------------------------------ short-path redirects (LAST)

    @app.get("/{app_id}", include_in_schema=False)
    @app.get("/{app_id}/{rest:path}", include_in_schema=False)
    def short(request: Request, app_id: str, rest: str = ""):
        # Signed-in only, and only to apps this user may see: an anonymous probe must not
        # learn which admin consoles exist (fresh-eyes review, finding 7). Unknown and
        # not-yours look identical (404).
        u = user_of(request)
        a = s.app(app_id)
        if a is not None and u is None:
            return need_login(request)
        if a is None or not a.visible_to(set(u.groups)):
            return render(request, "error.html", u, status_code=404, title="Not found",
                          message="There is no such page or app.")
        raw_path = request.scope.get("raw_path", b"").decode("latin-1")
        prefix = "/" + app_id
        rest_raw = raw_path[len(prefix):] if raw_path.startswith(prefix) else ("/" + rest if rest else "")
        try:
            dest = redirects.target(a.url, rest_raw, request.url.query)
        except redirects.Refused:
            raise HTTPException(400)
        return RedirectResponse(dest, status_code=302)

    # a page that does not exist gets the console's own not-found page (signed in) instead of the framework's
    # JSON. The status API and static files keep their plain answers.
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    def back_to(request: Request) -> str:
        """The page of this console the person came from, as a path; Home when there is none."""
        ref = urlsplit(request.headers.get("referer", ""))
        ok = ref.netloc == request.headers.get("host") and ref.path.startswith("/") and not ref.path.startswith("//")
        return ref.path if ok else "/"

    @app.exception_handler(RequestValidationError)
    async def bad_fields(request: Request, exc: RequestValidationError):
        if request.url.path.startswith(("/api/", "/static/")):
            from fastapi.exception_handlers import request_validation_exception_handler
            return await request_validation_exception_handler(request, exc)
        return refused(request, 422)

    def refused(request: Request, code: int, headers=None):
        """The page for a request the console did not accept."""
        if code == 405:
            title, msg = "That does not work here", "This address does not accept that kind of request. Start again from the page you came from."
        elif code in (400, 422):
            title, msg = "That did not go through", ("Nothing was changed. The page may have been open for a long time, or a "
                                                     "field may be missing. Go back, reload the page, and try again.")
        else:
            title, msg = "That did not work", "The console could not answer this request. Try again in a minute."
        r = render(request, "error.html", user_of(request), status_code=code, title=title, message=msg, back=back_to(request))
        r.headers.update(headers or {})
        return r

    def crash_page(request: Request):
        # rendered as for a stranger: no source is read, because a source may be what failed
        return render(request, "error.html", None, status_code=500, title="Something went wrong",
                      message="The console could not make this page. Load it again in a minute. If it still fails, "
                              "the page below shows where to look.")

    app.state.crash_page = crash_page

    @app.exception_handler(StarletteHTTPException)
    async def not_found(request: Request, exc: StarletteHTTPException):
        path = request.url.path
        if path.startswith(("/api/", "/static/")):
            from fastapi.exception_handlers import http_exception_handler
            return await http_exception_handler(request, exc)
        if exc.status_code != 404:
            return refused(request, exc.status_code, exc.headers)
        u = user_of(request)
        return render(request, "error.html", u, status_code=404, title="Not found",
                      message="There is no page at this address. It may have moved in the new layout: the "
                              "sections are along the top, and Help has the documentation.")

    return app
