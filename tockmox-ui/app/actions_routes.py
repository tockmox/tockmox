# SPDX-License-Identifier: Apache-2.0
"""The console's side of actions: the buttons, the confirm panel, the sign-in that binds a
confirmation to one intent, and Platform > Activity. Nothing here writes: the intent goes to tockmox-actions
(app/actions_service.py) with the ID token the issuer minted for it, and that service decides and acts.

  GET  /actions/confirm        the confirm panel: target, effect, undo (and the silence's length and reason)
  POST /actions/go             CSRF, then off to the issuer with nonce = actions.nonce_for(intent)
  (GET /auth/callback)         finish(): the ID token and the intent go to the service, or, for an action that needs the
                               person in the forge, on to the forge's sign-in with the ID token kept here
  GET  /actions/done/<key>     the result, at an address without the sign-in's code: a reload shows it again
  GET  /actions/applying       the notice "Applying changes...", as a fragment the page asks for while it shows
  GET  /platform/activity      what was done, by whom, and how it ended
  GET  /platform/identity      the people Authentik knows, with a recovery link and user-group membership
  GET  /platform/changes       the changes waiting on the site forge: summary, checks, the diff behind a fold, and
                               Approve and apply, Decline and (for an applied change) Revert
  GET  /platform/changes/<n>/diff   one change's diff, as text (the fold loads it)
  POST /actions/site-copy      Download a copy: the service makes main's bundle; the page names its SHA-256, and
                               /platform/history/copy/<sha256>/site.bundle(.sha256) hand the two files over
  GET  /platform/history       Site history: where the history lives, the off-site copy (matches, pending, behind, none),
                               the last rebuild drill, recently applied changes with Revert, and Copy now
  (app.state.open_change)      a page that renders a change (models, inference nodes) stages it with the service and
                               sends the browser to the confirm panel, which shows the exact diff against main
  GET  /actions/forge/callback for approve, decline and Save: the forge's own sign-in comes back here AFTER the
                               identity provider's step-up. In that order the person types a password at most once: the
                               forge signs in through the identity provider, whose session is then minutes old. The
                               service gets both proofs together and checks them exactly as before
  GET  /actions/move-forge     Move to my own forge (Status > Site repository): the target to check, and moves started
                               from here with Finish the move; each step is a move-forge intent (check, move, finish)
  GET  /platform/move-forge/<job>   one move run followed to done or to a named refusal, from its Job's STEP lines
                               (a Job is kept ten minutes after it ends). The push credential is typed on the confirm
                               panel and handed to the service before the sign-in; only a one-use handle travels
                               through it, and no page, log line or Activity row carries the credential
"""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from urllib.parse import quote, urlencode, urlsplit

import httpx
from fastapi import Form, Request
from fastapi.responses import RedirectResponse

from . import actions as act
from . import applying

ACT_COOKIE = "__Host-tockmox_ui_act"
DEV_ACT_COOKIE = "tockmox_ui_act"
FORGE_COOKIE = "__Host-tockmox_ui_forge"
DEV_FORGE_COOKIE = "tockmox_ui_forge"
COOKIE_MAX = 3800
HOLD_S = 600                 # how long a step-up waits here for the forge's sign-in, and a result for its page
HOLD_MOST = 200
FORGE_LEG_S = 60             # kept back from the sign-in's age for the visit to the forge, which comes after it
# What the console does as the person in the forge, and nothing more: read who they are and their team, review and merge a
# change, and comment on one they decline.
FORGE_SCOPES = "read:user read:organization write:repository write:issue"
MOVE_STEPS = ((1, "The target is empty"), (2, "The whole history is pushed"), (3, "Argo CD can read the target"),
              (4, "The change that repoints Argo CD is opened"),
              (5, "Finish: main pushed again, the root re-applied, the built-in repository archived"))
SILENCE_CHOICES = ((1, "1 hour"), (4, "4 hours"), (24, "24 hours"), (168, "7 days"))
RECOVERY_CHOICES = ((1, "1 hour"), (24, "24 hours"), (72, "3 days"))
# Activity: the console asks for every row the service keeps (app/actions_service.py ACTIVITY_MAX; a test holds the
# two equal) and shows them a page at a time, so the oldest one kept is reachable, not only the newest page.
ACTIVITY_READ = 300
ACTIVITY_PAGE = 100


def activity_page(rows: list, raw: str | None) -> dict:
    """One page of Activity: the rows on it and the words around them. raw is the ?page= text as sent; anything that
    is not a whole number lands on page 1, and a number past either end on the nearest page there is."""
    kept = len(rows)
    pages = max(1, -(-kept // ACTIVITY_PAGE))
    try:
        page = int(str(raw or "1").strip())
    except ValueError:
        page = 1
    page = min(max(page, 1), pages)
    first = (page - 1) * ACTIVITY_PAGE
    on = rows[first:first + ACTIVITY_PAGE]
    return {"rows": on, "kept": kept, "page": page, "pages": pages, "first": first + 1, "last": first + len(on),
            "full": kept >= ACTIVITY_READ, "max": ACTIVITY_READ}


def _back(v: str, default: str = "/status") -> str:
    """A path on this console, or the default. No scheme, no host, no control character or whitespace (a browser
    drops a tab or newline from a URL, so "/\t/evil.example" would read as "//evil.example")."""
    from urllib.parse import urlsplit
    v = str(v or "")
    if not v.startswith("/") or len(v) >= 300 or "\\" in v or any(ord(c) < 33 or ord(c) == 127 for c in v):
        return default
    u = urlsplit(v)
    return v if not (u.scheme or u.netloc) and not v.startswith("//") else default


def part_actions(cfg: act.Config, pv, cron_known=None) -> list[dict]:
    """The drawer's Actions for one part, as links to their confirm panels. Only kinds that are on, only targets the
    allowlists name. cron_known: the CronJobs Prometheus knows, as {(ns, name)}, or None when it could not say."""
    if cfg is None or not cfg.any:
        return []
    out = []
    pid = quote(pv.part.id, safe="")
    nss = set(pv.part.namespaces)

    def mine(ns, part):                  # an entry naming its part goes there; one without goes by namespace
        return part == pv.part.id if part else ns in nss
    if cfg.on("run-job"):
        for ns, name, part in cfg.jobs:
            if mine(ns, part) and (cron_known is None or (ns, name) in cron_known):
                out.append({"kind": "run-job", "label": f"Run {name} now",
                            "href": f"/actions/confirm?kind=run-job&part={pid}&ns={quote(ns)}&name={quote(name)}"})
    apps = [x["what"].removesuffix(" application") for x in pv.signals if x["source"] == "apps"]
    if cfg.on("sync"):
        for a in [a for a in apps if act.DNS_NAME.fullmatch(a)][:3]:
            out.append({"kind": "sync", "label": f"Sync {a}", "href": f"/actions/confirm?kind=sync&part={pid}&app={quote(a)}"})
            out.append({"kind": "refresh", "label": f"Refresh {a}", "href": f"/actions/confirm?kind=refresh&part={pid}&app={quote(a)}"})
    live = [x for x in pv.signals if x["source"] == "alertmanager" and x.get("alert") and not x.get("silenced")]
    if cfg.on("silence") and live:
        n = len({(x["alert"], x.get("namespace", "")) for x in live})
        out.append({"kind": "silence", "label": f"Silence {n} alert{'s' if n != 1 else ''}…",
                    "href": f"/actions/confirm?kind=silence&part={pid}"})
    if cfg.on("move-forge") and pv.part.id == "site-repository":
        out.append({"kind": "move-forge", "label": "Move to my own forge…", "href": "/actions/move-forge"})
    if cfg.on("restart"):
        for ns, kind, name, part in cfg.workloads:
            if mine(ns, part):
                out.append({"kind": "restart", "label": f"Restart {name}…",
                            "href": f"/actions/confirm?kind=restart&part={pid}&ns={quote(ns)}&wkind={quote(kind)}&name={quote(name)}"})
    return out


def silences_on(pv) -> list[dict]:
    """The console's silences on a part's alerts: one row each, with the alerts it covers."""
    by: dict = {}
    for x in pv.signals:
        s = x.get("silenced")
        if x["source"] == "alertmanager" and s:
            row = by.setdefault(s["id"], dict(s, alerts=[]))
            row["alerts"].append(x["alert"])
    return sorted(by.values(), key=lambda r: r.get("until") or 0)


def register(app, s, render, user_of, need_login, forbidden, csrf_ok, sessions, oidc, placed_now, transport=None,
             active_silences=lambda: {}, forge_jobs=None, alerts_now=None, site_revision=None, upgrade_plan=None,
             capability_rows=None, feature_on=None, site_repo=None):
    cfg: act.Config = s.actions or act.Config()

    def site_time(ts):
        """A time in the confirm and result words, in the site's zone with its abbreviation (site.timezone)."""
        from datetime import datetime
        from zoneinfo import ZoneInfo
        return datetime.fromtimestamp(ts, ZoneInfo(s.timezone)).strftime("%H:%M %Z")
    cookie = ACT_COOKIE if s.secure_cookies else DEV_ACT_COOKIE
    fcookie = FORGE_COOKIE if s.secure_cookies else DEV_FORGE_COOKIE
    _o = urlsplit(s.oidc_redirect_url or "")
    forge_redirect = f"{_o.scheme}://{_o.netloc}/actions/forge/callback" if _o.scheme and _o.netloc else ""

    acookie = applying.COOKIE if s.secure_cookies else applying.DEV_COOKIE
    held: dict = {}                  # handle -> {sub, id_token, at}: step-ups waiting for the forge's sign-in, one use each
    results: dict = {}               # intent key -> what its page shows; Activity has it after a restart
    lock = threading.Lock()
    app.state.held_sign_ins, app.state.done_results = held, results

    def keep(store: dict, key: str, value: dict) -> None:
        now = time.time()
        with lock:
            for k in [k for k, v in store.items() if now - v["at"] > HOLD_S]:
                del store[k]
            while len(store) >= HOLD_MOST:
                del store[min(store, key=lambda k: store[k]["at"])]
            store[key] = dict(value, at=now)

    def take(store: dict, key: str) -> dict | None:
        with lock:
            v = store.pop(key, None)
        return v if v and time.time() - v["at"] <= HOLD_S else None

    def service_get(path, params=None):
        """(status, json) from tockmox-actions, or (0, {"error": ...}) when it did not answer."""
        try:
            with httpx.Client(base_url=cfg.url, timeout=max(s.source_timeout_s, 10), transport=transport) as c:
                r = c.get(path, params=params)
            return r.status_code, r.json()
        except Exception as e:  # noqa: BLE001
            return 0, {"error": f"the actions service did not answer ({type(e).__name__})"}

    def service_post(path, body):
        """(status, json) from tockmox-actions, or (0, {"error": ...}) when it did not answer."""
        try:
            with httpx.Client(base_url=cfg.url, timeout=max(s.source_timeout_s, 10), transport=transport) as c:
                r = c.post(path, content=json.dumps(body, default=str), headers={"Content-Type": "application/json"})
            return r.status_code, r.json()
        except Exception as e:  # noqa: BLE001
            return 0, {"error": f"the actions service did not answer ({type(e).__name__})"}

    def changes_of(request, fresh=False) -> tuple:
        """The service's list of changes, read once for each page that needs it (fresh: read again)."""
        if fresh or not hasattr(request.state, "changes"):
            request.state.changes = service_get("/v1/changes")
        return request.state.changes

    def forge_sign_in(request) -> dict:
        """The forge's authorize URL and the console's client id, from the service (which reads what bootstrap-forge
        registered); {} when there is none or the service did not answer."""
        code, j = changes_of(request)
        si = j.get("sign_in") if code == 200 else None
        return si if isinstance(si, dict) and act.web_origin(si.get("authorize_url", "")) and si.get("client_id") else {}

    def no_sign_in(request, detail: str = "") -> str:
        """Why a Save cannot be sent without a sign-in: a forge that does not answer is said so; a site with none
        configured keeps its words (detail is added to those only)."""
        code, j = changes_of(request)
        if code != 200 and j.get("paused"):
            return "the site forge is not answering, so nothing was done"
        return "the console has no sign-in to the site forge configured" + detail

    def change_row(request, number: int, applied: bool = False, fresh: bool = False) -> dict:
        code, j = changes_of(request, fresh)
        if code != 200:
            raise act.Refused("the site forge is not answering, so changes are paused" if j.get("paused")
                              else str(j.get("error") or "the changes could not be read"))
        row = next((x for x in j.get("applied" if applied else "open") or [] if x.get("number") == number), None)
        if row is None:
            raise act.Refused(f"#{number} is not {'among the applied changes' if applied else 'waiting'} any more")
        return row

    def admin(request):
        u = user_of(request)
        if not u:
            return None, need_login(request)
        if not u.is_admin:
            return None, forbidden(request, u)
        return u, None

    def nope(request, u, msg, code=404):
        return render(request, "error.html", u, status_code=code, title="Not available", message=msg)

    def target_for(request, u, kind: str, q) -> tuple[dict, str, str]:
        """The intent's target, built here from what the page shows now, plus where Cancel goes."""
        part = str(q.get("part", ""))
        back = f"/status/{quote(part, safe='')}" if act.PART_ID.fullmatch(part) else _back(q.get("back", ""))
        if kind == "test-alert":
            return {}, _back(q.get("back", ""), "/status"), ""
        if kind in act.CHANGE_KINDS:
            n = str(q.get("number", ""))
            n = int(n) if n.isdigit() and len(n) < 9 else 0
            if kind == "revert-change":
                row = change_row(request, n, applied=True)
                return {"number": n, "title": row.get("title", ""), "merge": str(row.get("merge", ""))}, "/platform/changes", ""
            row = change_row(request, n)
            head = str(q.get("head", ""))
            if head != row.get("head"):
                raise act.Refused(f"#{n} changed since the page was drawn; look at it again")
            return {"number": n, "title": row.get("title", ""), "head": head}, "/platform/changes", ""
        if kind == "open-change":
            return {"what": str(q.get("what", "")), "draft": str(q.get("draft", "")), "title": str(q.get("title", "")),
                    "applied": str(q.get("applied", ""))}, _back(q.get("back", ""), "/platform/changes"), ""
        if kind == "add-admin":
            return {"username": str(q.get("username", ""))}, "/platform/identity", ""
        if kind == "move-forge":
            mode, to = str(q.get("mode", "")), str(q.get("to", "")).strip()
            t = {"mode": mode, "to": to}
            if mode == "move":
                after = str(q.get("after", ""))
                if not act.MOVE_JOB.fullmatch(after):
                    raise act.Refused("the move follows a clean check of the same repository; check the target again")
                code, run = service_get(f"/v1/forge/move/{after}")
                if code != 200 or run.get("state") != "done" or not run.get("check") or run.get("to") != to:
                    raise act.Refused("the move follows a clean check of the same repository from the last ten "
                                      "minutes; check the target again")
                t["after"] = after
            return t, "/actions/move-forge", ""
        if kind == "bump-release":
            return bump_target(str(q.get("to", "")))
        if kind == "set-feature":
            en = str(q.get("enabled", ""))
            return {"feature": str(q.get("feature", "")), "enabled": en == "true" if en in ("true", "false") else en}, \
                "/platform/settings", ""
        if kind == "set-app":                                  # from Platform > Settings, Applications
            en = str(q.get("enabled", ""))
            return {"app": str(q.get("app", "")), "enabled": en == "true" if en in ("true", "false") else en,
                    "read": str(q.get("read", ""))}, "/platform/settings", ""
        if kind == "assign-job":
            job, role = str(q.get("job", "")), str(q.get("role", ""))
            pl = getattr(request.app.state, "platform", None) or {}
            if "unowned" not in pl:
                raise act.Refused("Platform Management is not on here, so there is no unowned work to give")
            if not pl["catalog"].get(role):
                raise act.Refused(f"there is no role {role!r} in this platform's catalog")
            if job not in pl["unowned"]():
                raise act.Refused(f"{job} is not listed as scheduled work with no owner now; see Platform > Overview")
            return {"job": job, "role": role}, "/platform", ""
        if kind == "set-capability":                        # from Platform > Settings
            en = str(q.get("enabled", ""))
            return {"capability": str(q.get("capability", "")), "enabled": en == "true" if en in ("true", "false") else en}, \
                _back(q.get("back", ""), "/platform/settings"), ""
        if kind in act.IDENTITY_KINDS:
            uid = str(q.get("user", ""))
            return {"user": int(uid) if uid.isdigit() else 0, "username": str(q.get("username", ""))}, "/platform/identity", ""
        if kind in ("run-job",):
            return {"namespace": str(q.get("ns", "")), "name": str(q.get("name", ""))}, back, ""
        if kind in ("refresh", "sync"):
            return {"app": str(q.get("app", ""))}, back, ""
        if kind == "restart":
            return {"namespace": str(q.get("ns", "")), "kind": str(q.get("wkind", "")), "name": str(q.get("name", ""))}, back, ""
        if kind == "expire" and not part:                       # from Activity: the service checks it is the console's
            sid = str(q.get("silence", ""))
            return {"silence": sid, "label": f"silence {sid[:8]}"}, "/platform/activity", ""
        pv = placed_now().by_id.get(part)
        if pv is None:
            raise act.Refused("there is no such part on Status")
        if kind == "silence":
            alerts = sorted({(x["alert"], x.get("namespace", "")) for x in pv.signals
                             if x["source"] == "alertmanager" and x.get("alert") and not x.get("silenced")})
            if not alerts:
                raise act.Refused(f"nothing on {pv.part.name} is firing unsilenced now")
            return {"part": pv.part.id, "label": pv.part.name,
                    "alerts": [{"alertname": a, "namespace": n} for a, n in alerts]}, back, ""
        if kind == "expire":
            sid = str(q.get("silence", ""))
            row = next((r for r in silences_on(pv) if r["id"] == sid), None)
            if row is None:
                raise act.Refused("that silence is not on this part now")
            return {"silence": sid, "label": f"{', '.join(sorted(set(row['alerts'])))} (silenced by {row['by']})"}, back, ""
        raise act.Refused(f"no such action {kind!r}")

    def bump_target(to: str):
        """The upgrade change's target, from the Upgrade page's own preflight drawn now. Offered only when the release
        feed is verified, the preflight is green, and no release on the way lists a breaking change (those edits go
        in the same commit by hand, which a console cannot write). What only a person can check is carried as such."""
        if upgrade_plan is None:
            raise act.Refused("this console has no upgrade preflight to carry")
        pl = upgrade_plan(to)
        cur, tgt = pl.get("cur_rev"), pl.get("tgt_rev")
        if not pl.get("verified"):
            raise act.Refused("the release feed is not verified here, so the console does not open an upgrade")
        if not (cur and tgt and act.RELEASE_TAG.fullmatch(cur) and act.RELEASE_TAG.fullmatch(tgt)):
            raise act.Refused("the running release or the one to move to is not known")
        if pl.get("breaking"):
            raise act.Refused("a release on the way lists breaking changes, whose edits go in the same commit as the "
                              "bump; follow the steps on the Upgrade page by hand")
        if not pl.get("ready") or pl.get("kind") not in act.BUMP_KINDS:
            raise act.Refused("the preflight is not green; see the Upgrade page")
        pf = [{"label": str(c["label"])[:200], "state": str(c["state"]) if c["state"] in act.PREFLIGHT_STATES else "unknown",
               "manual": bool(c.get("manual"))} for c in pl["checks"]]
        hand = [f"The release notes read for every release on the way (the guide's step 1)",
                f"The built-in forge is upgraded to {tgt}'s pinned Forgejo first: tockmox-install.sh upgrade-forge from "
                f"a clone at {tgt} (the guide's step 2)",
                {"patch": "A backup taken if the release notes move a bundled application that migrates its own "
                          "database (the guide's step 2)",
                 "minor": "A backup taken and your customisations checked (the guide's steps 2 and 3)",
                 "major": "A backup taken, your customisations checked, the render diffed and the migration notes "
                          "followed (the guide's steps 2 to 4)"}[pl["kind"]]]
        pf += [{"label": h, "state": "unknown", "manual": True} for h in hand]
        return {"from": cur, "to": tgt, "kind": pl["kind"], "preflight": pf[:12]}, f"/upgrade?to={quote(tgt, safe='')}", ""

    @app.get("/actions/confirm")
    def confirm(request: Request, kind: str = ""):
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.on(kind):
            return nope(request, u, "That action is not turned on here.")
        sign_in = {}
        try:
            target, back, _ = target_for(request, u, kind, request.query_params)
            draft = {"hours": 4, "reason": "-"} if kind == "silence" else {"hours": 24} if kind == "recovery-link" else {}
            if kind in act.FORGE_PERSON_KINDS:
                sign_in = forge_sign_in(request)
            if kind in act.FORGE_PERSON_KINDS and not (sign_in and forge_redirect):
                raise act.Refused(no_sign_in(request, " (actions.changes.oauth)"))
            it = act.check(cfg, act.intent(kind, target, draft, u.sub))
            preview, off = None, []
            # None is "not known": then it may have been, and the page says and shows as much
            by_hand = kind == "approve-change" and change_row(request, target["number"]).get("by_hand") is not False
            if kind in ("approve-change", "revert-change"):
                # never refused for what it turns off: someone chose that in Git. The page says so, in view.
                code, j = service_get(f"/v1/changes/{target['number']}/diff")
                off = act.turns_off_notes(j.get("turns_off") if code == 200 else None, revert=kind == "revert-change")
            if by_hand:                          # the exact diff, on the page that approves it; read, then still that commit
                n = target["number"]
                if code != 200 or not j.get("diff"):
                    raise act.Refused(f"the diff could not be read: {j.get('error') or 'the forge gave none'}")
                if change_row(request, n, fresh=True).get("head") != target["head"]:
                    raise act.Refused(f"#{n} changed since the page was drawn; look at it again")
                preview = {"path": f"#{n}", "diff": j["diff"], "cut": j.get("cut")}
            if kind in act.OPEN_KINDS:
                # the exact edit, against main now: a refusal (main already says it, the file moved since it was
                # applied, a layout the console cannot edit) is said here, before anyone signs in
                code, preview = service_post("/v1/changes/preview", {"kind": kind, "target": target})
                if code != 200:
                    raise act.Refused(str(preview.get("error") or "the change could not be previewed"))
        except act.Refused as e:
            return nope(request, u, f"This action cannot be offered: {e.reason}.", 409)
        # a Save kind: the service says whether this site's Save is the approval or a Propose that waits
        saving = kind in act.SAVE_KINDS
        propose = saving and (preview or {}).get("save") == "propose"
        d = act.describe(it, fmt_time=site_time, choosing=True, propose=propose)
        # The form's answer is a redirect to the forge's sign-in (to_forge) and then the identity provider's (to_idp).
        # A browser holds both to this page's form-action, and Chrome drops one it does not list without a word.
        request.state.form_origins = (act.web_origin(sign_in.get("authorize_url", "")), act.web_origin(s.oidc_issuer))
        return render(request, "action_confirm.html", u, kind=kind, d=d, turns_off=off, target_json=json.dumps(target, sort_keys=True),
                      preview=preview, propose=propose, saving=saving, sole=kind in act.SOLE_KINDS, forge_person=kind in act.FORGE_PERSON_KINDS, by_hand=by_hand,
                      key=it["key"], back=back, step_up=act.step_up(kind), max_age_min=cfg.step_up_max_age // 60,
                      choices=SILENCE_CHOICES, recovery_choices=RECOVERY_CHOICES, target=target)

    @app.post("/actions/go")
    def go(request: Request, csrf: str = Form(""), kind: str = Form(""), target: str = Form(""), key: str = Form(""),
           back: str = Form(""), hours: str = Form(""), reason: str = Form(""), push_user: str = Form(""),
           push_token: str = Form(""), read_user: str = Form(""), read_token: str = Form(""),
           type_name: str = Form("")):
        u, deny = admin(request)
        if deny:
            return deny
        if not csrf_ok(u, csrf):
            return nope(request, u, "The form expired. Open the action again.", 400)
        if not cfg.on(kind):
            return nope(request, u, "That action is not turned on here.")
        try:
            if len(target) > 3000:
                raise act.Refused("the target is too large")
            t = json.loads(target or "{}")
            if not isinstance(t, dict):
                raise act.Refused("the target is not an object")
            params = {}
            if kind == "silence":
                h = int(hours) if hours.isdigit() else 0
                if h not in {c[0] for c in SILENCE_CHOICES}:
                    raise act.Refused("choose how long the silence lasts")
                params = {"hours": h, "reason": reason.strip()[:300]}
            elif kind == "recovery-link":
                h = int(hours) if hours.isdigit() else 0
                if h not in {c[0] for c in RECOVERY_CHOICES}:
                    raise act.Refused("choose how long the link lasts")
                params = {"hours": h}
            elif kind == "decline-change":
                params = {"reason": reason.strip()[:300]}
            it = act.check(cfg, act.intent(kind, t, params, u.sub, key=key))
            if kind == "set-capability" and not act.named(t, type_name):
                raise act.Refused("the name you typed is not the capability's name, so nothing was changed. Go back "
                                  "and type it as the page shows it")
            move = None
            if kind == "move-forge":
                # The credential goes to the service NOW, before the sign-in; the cookie that carries the intent
                # through the identity provider holds only the one-use handle the service gives back.
                cred = {"push": {"user": push_user.strip(), "token": push_token}}
                if read_user.strip() or read_token:
                    cred["read"] = {"user": read_user.strip(), "token": read_token}
                code, j = service_post("/v1/forge/move/credentials", cred)
                if code != 200 or not str(j.get("handle", "")):
                    raise act.Refused(str(j.get("error") or "the actions service did not take the credential"))
                move = {"handle": str(j["handle"])}
        except (ValueError, TypeError, act.Refused) as e:
            return nope(request, u, f"Not sent: {e}.", 400)
        if kind in act.FORGE_PERSON_KINDS and not (forge_sign_in(request) and forge_redirect):
            return nope(request, u, f"Not sent: {no_sign_in(request)}.", 409)
        return to_idp(request, u, it, _back(back), move=move)

    def to_forge(request, u, it, back, claims, again=False):
        """The second sign-in, for what the person does in the forge, with PKCE; the code comes back to forge_callback.
        The step-up's ID token waits here meanwhile: the browser carries only a one-use handle to it."""
        si = forge_sign_in(request)
        if not (si and forge_redirect):
            return finished(request, u, it, back, code=409, reason=no_sign_in(request))
        verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
        state, handle = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        url = si["authorize_url"] + "?" + urlencode(
            {"response_type": "code", "client_id": si["client_id"], "redirect_uri": forge_redirect, "state": state,
             "scope": FORGE_SCOPES, "code_challenge_method": "S256",
             "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()})
        link = str(si.get("sign_in_url") or "")
        if link and act.web_origin(link) == act.web_origin(url):
            # The forge's own link to its one sign-in source: straight through the identity provider and on to the
            # authorize page, instead of a sign-in page that holds one button. redirect_to is a path on the forge.
            w = urlsplit(url)
            url = link + "?" + urlencode({"redirect_to": f"{w.path}?{w.query}"})
        val = sessions.l.dumps({"state": state, "verifier": verifier, "intent": it, "back": back, "held": handle, "again": again})
        if len(val) > COOKIE_MAX:
            return finished(request, u, it, back, code=400, reason="this action names too much to carry through sign-in")
        keep(held, handle, {"sub": u.sub, "id_token": claims.get("_id_token", ""), "auth_time": claims.get("auth_time")})
        resp = RedirectResponse(url, status_code=303)
        resp.set_cookie(fcookie, val, max_age=HOLD_S, **sessions.cookie_args())
        return resp

    @app.get("/actions/forge/callback")
    def forge_callback(request: Request, code: str = "", state: str = "", error: str = ""):
        import hmac
        u, deny = admin(request)
        if deny:
            return deny
        raw = request.cookies.get(fcookie)
        try:
            st = sessions.l.loads(raw, max_age=HOLD_S) if raw else None
        except Exception:  # noqa: BLE001
            st = None
        if not st or not hmac.compare_digest(str(st.get("state", "")).encode(), str(state).encode()):
            return nope(request, u, "This sign-in to the forge was not started here, or took too long. Nothing was done.", 400)
        it, back = st.get("intent") or {}, st.get("back") or "/platform/changes"
        step = take(held, str(st.get("held", "")))            # taken now, whatever comes next: it is good for one use
        if it.get("sub") != u.sub:
            resp = nope(request, u, "This action was started by someone else. Nothing was done.", 403)
        elif error or not code or len(code) > 512:
            resp = finished(request, u, it, back, code=400, reason="the sign-in to the site forge was cancelled or refused")
        elif not step or step["sub"] != u.sub:
            resp = finished(request, u, it, back, code=400, reason="the sign-in took too long, or the console restarted "
                            "meanwhile. Go back and confirm it again")
        elif not st.get("again") and isinstance(step["auth_time"], (int, float)) \
                and time.time() - step["auth_time"] > cfg.step_up_max_age:
            # The forge's page was read for longer than the sign-in may be old. The service would refuse it, so ask for the
            # sign-in again instead; the forge then has its permission and shows no page. Once: never a loop.
            resp = to_idp(request, u, it, back, again=True)
        else:
            resp = carry_out(request, u, it, back, step["id_token"],
                             forge={"code": code, "verifier": st.get("verifier", ""), "redirect_uri": forge_redirect})
        resp.delete_cookie(fcookie, path="/", secure=s.secure_cookies, httponly=True)
        return resp

    def to_idp(request, u, it, back, move=None, again=False):
        kind = it["kind"]
        try:
            # The service holds the sign-in to step_up_max_age when the intent arrives. A sign-in the issuer let through at
            # the last second would be too old by the time the person is back from the forge.
            age = max(30, cfg.step_up_max_age - (FORGE_LEG_S if kind in act.FORGE_PERSON_KINDS else 0))
            url, st = oidc.begin(nonce=act.nonce_for(it), max_age=age if act.step_up(kind) else None)
        except Exception:  # noqa: BLE001
            return render(request, "error.html", u, status_code=503, title="Sign-in is unavailable",
                          message="The identity provider did not answer, so this action cannot be confirmed. Nothing was done.")
        st.update(intent=it, back=back)
        if move:
            st["move"] = move
        if again:
            st["again"] = True
        val = sessions.l.dumps(st)
        if len(val) > COOKIE_MAX:
            return nope(request, u, "Not sent: this action names too much to carry through sign-in. Silence fewer alerts at a time.", 400)
        resp = RedirectResponse(url, status_code=303)
        resp.set_cookie(cookie, val, max_age=600, **sessions.cookie_args())
        return resp

    def finish(request: Request, code: str, state: str, error: str):
        """Called from /auth/callback first: None when this callback is not an action's, so sign-in proceeds."""
        import hmac
        raw = request.cookies.get(cookie)
        if not raw:
            return None
        try:
            st = sessions.l.loads(raw, max_age=600)
        except Exception:  # noqa: BLE001
            return None
        if not hmac.compare_digest(str(st.get("state", "")).encode(), str(state).encode()):
            return None
        u = user_of(request)
        it, back = st.get("intent") or {}, st.get("back") or "/status"

        def answer():
            if u is None or not u.is_admin:
                return render(request, "error.html", u, status_code=403, title="Not available",
                              message="Sign in as an administrator to act. Nothing was done.")
            if error or not code:
                return finished(request, u, it, back, code=400, reason="the sign-in was cancelled or refused")
            try:
                claims = oidc.finish(code, st)
            except Exception:  # noqa: BLE001
                return finished(request, u, it, back, code=502, reason="the identity provider's answer could not be verified")
            if claims.get("sub") != u.sub:
                return finished(request, u, it, back, code=403, reason="you signed in as someone else than this session")
            if it.get("kind") in act.FORGE_PERSON_KINDS:
                return to_forge(request, u, it, back, claims, again=bool(st.get("again")))
            return carry_out(request, u, it, back, claims.get("_id_token", ""), move=st.get("move"))
        r = answer()
        r.delete_cookie(cookie, path="/", secure=s.secure_cookies, httponly=True)
        return r

    def finished(request, u, it, back, code=200, ok=False, reason="", out=None):
        """Every result is a page of its own, /actions/done/<key>: the address of a sign-in callback holds that
        sign-in's code, so nothing is ever drawn there."""
        out = dict(out or {})
        secret = out.pop("secret", "")
        key = str(it.get("key") or "")
        if not act.UUID.fullmatch(key):
            key = act.new_key()
        keep(results, key, {"sub": u.sub, "it": it, "back": back, "code": code, "ok": ok, "reason": reason, "out": out,
                            "secret": secret})
        return RedirectResponse(f"/actions/done/{key}", status_code=303)

    def carry_out(request, u, it, back, id_token, forge=None, move=None):
        """The confirmed intent and its proofs go to the service, which checks them all itself and acts."""
        body = {"intent": it, "id_token": id_token}
        if forge:
            body["forge"] = forge
        if move:
            body["move"] = move
        if it.get("kind") in act.FORGE_PERSON_KINDS and site_repo:
            body["site_repo"] = site_repo()          # as Argo CD's Applications name it: what to look at after the merge
        try:
            with httpx.Client(base_url=cfg.url, timeout=max(s.source_timeout_s, 60), transport=transport) as c:
                r = c.post("/v1/intents", json=body)
            out = r.json()
        except Exception as e:  # noqa: BLE001
            return finished(request, u, it, back, code=502, reason=f"the actions service did not answer "
                            f"({type(e).__name__}); nothing is known to have been done")
        ok = out.get("result") == "done"
        if ok and it.get("kind") == "move-forge" and act.MOVE_JOB.fullmatch(str(out.get("job", ""))):
            return RedirectResponse(f"/platform/move-forge/{out['job']}", status_code=303)
        resp = finished(request, u, it, back, code=200 if ok else (r.status_code if r.status_code >= 400 else 502), ok=ok,
                        reason=str(out.get("reason") or ""), out=out)
        what = act.turning(it)
        if ok and what and out.get("mode") != "propose" and not out.get("repeat"):
            follow(request, u, resp, applying.add(following(request, u), applying.entry(what, out.get("at") or time.time())))
        return resp

    @app.get("/actions/done/{key}")
    def done(request: Request, key: str):
        u, deny = admin(request)
        if deny:
            return deny
        with lock:
            res = results.get(key)
            res = dict(res) if res and res["sub"] == u.sub and time.time() - res["at"] <= HOLD_S else None
            if res:                       # a recovery link is shown on this page once; every page here is sent no-store
                results[key]["secret"] = ""
        if res is None and act.UUID.fullmatch(key):         # the console restarted since, as most Saves make it do
            code, j = service_get("/v1/activity", {"limit": ACTIVITY_READ})
            row = next((r for r in (j.get("rows") or []) if r.get("key") == key and r.get("sub") == u.sub), None) \
                if code == 200 else None
            if row and row.get("result") in ("done", "failed"):
                ok = row["result"] == "done"
                res = {"it": {"kind": row.get("kind", ""), "target": row.get("target") or {}, "at": row.get("at")},
                       "back": "/platform/settings" if act.turning(row) else "/platform/activity", "code": 200, "ok": ok,
                       "reason": "" if ok else str(row.get("detail") or ""), "out": row if ok else {}, "secret": ""}
        if res is None:
            return nope(request, u, "This result is not kept any more. Activity shows what was done.")
        it, out = res["it"], res["out"]
        d = act.describe(it, fmt_time=site_time, propose=out.get("mode") == "propose") if it.get("kind") else None
        what = act.turning(it) if res["ok"] and out.get("mode") != "propose" else None
        turn = None
        if what:
            e = applying.entry(what, out.get("at") or time.time())
            st = state_of(e)
            turn = {"words": applying.words(e, st), "state": st, "told": out.get("refresh") is not False}
        return render(request, "action_result.html", u, status_code=res["code"], ok=res["ok"], d=d, out=out, back=res["back"],
                      reason=res["reason"], secret=res["secret"], turn=turn)

    # ------------------------------------------------------------ what a Save is still doing (applying.py)

    def following(request, u) -> list:
        """What this person's notice follows, from their own signed cookie."""
        try:
            d = sessions.l.loads(request.cookies.get(acookie) or "", max_age=applying.KEEP_S)
            if d.get("applying") != u.sub:
                return []
            return [e for e in d["on"] if time.time() - e["at"] < applying.KEEP_S][:applying.MOST]
        except Exception:  # noqa: BLE001 - none, too old, or not ours
            return []

    def follow(request, u, resp, entries: list) -> None:
        if entries:
            resp.set_cookie(acookie, sessions.l.dumps({"applying": u.sub, "on": entries}), max_age=applying.KEEP_S,
                            **sessions.cookie_args())
        elif request.cookies.get(acookie):
            resp.delete_cookie(acookie, path="/", secure=s.secure_cookies, httponly=True)

    def state_of(e: dict) -> str:
        now = time.time()
        if e["k"] == "feature":
            on = bool(feature_on and feature_on(e["id"]))
            return applying.DONE if on == e["on"] else applying.state(e["on"], "unknown", None, e["at"], now)
        row = next((r for r in capability_rows()[1] if r["key"] == e["id"]), None) if capability_rows else None
        return applying.state(e["on"], (row or {}).get("deployed", "unknown"), (row or {}).get("app"), e["at"], now)

    def notice(request, u) -> list:
        """What the notice says on this page: [{words, state, id, kind, on}], newest first."""
        if u is None or not u.is_admin or not request.cookies.get(acookie):
            return []
        return [{"words": applying.words(e, st), "state": st, "id": e["id"], "kind": e["k"], "on": e["on"]}
                for e in following(request, u) for st in (state_of(e),)]

    def noticed(request, u, resp, shown: list) -> None:
        """A change that is on is said once, then forgotten."""
        if any(n["state"] == applying.DONE for n in shown):
            over = {(n["kind"], n["id"]) for n in shown if n["state"] == applying.DONE}
            follow(request, u, resp, [e for e in following(request, u) if (e["k"], e["id"]) not in over])

    app.state.applying_notice, app.state.applying_noticed = notice, noticed

    @app.get("/actions/applying")
    def applying_fragment(request: Request):
        u, deny = admin(request)
        if deny:
            return deny
        return render(request, "_applying.html", u, bare=True)

    @app.post("/actions/applying/close")
    def applying_close(request: Request, csrf: str = Form(""), back: str = Form("")):
        u, deny = admin(request)
        if deny:
            return deny
        if not csrf_ok(u, csrf):
            return nope(request, u, "The form expired. Open the page again.", 400)
        resp = RedirectResponse(_back(back, "/"), status_code=303)
        follow(request, u, resp, [])
        return resp

    app.state.action_finish = finish

    @app.get("/actions/move-forge")
    def move_forge_start(request: Request):
        """Move to my own forge: the repository to check, and the moves started here, each with Finish the move."""
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.on("move-forge"):
            return nope(request, u, "Moving the site from the console is not turned on here (tockmoxUi.actions.moveForge).")
        code, j = service_get("/v1/activity", {"limit": 100})
        rows = [r for r in (j.get("rows") or []) if r.get("kind") == "move-forge"] if code == 200 else []
        started = []
        for r in rows:                                 # newest first: the moves whose change may wait or be merged
            t = r.get("target") or {}
            if t.get("mode") == "move" and r.get("result") == "done" and t.get("to") not in {x["to"] for x in started}:
                finished = any((x.get("target") or {}).get("mode") == "finish" and (x.get("target") or {}).get("to") == t.get("to")
                               and x.get("result") == "done" and x.get("at", 0) > r.get("at", 0) for x in rows)
                started.append({"to": t.get("to", ""), "who": r.get("who", ""), "at": r.get("at", 0),
                                "job": (r.get("ref") or [""])[0], "finished": finished})
        return render(request, "move_forge.html", u, started=started[:5], err="" if code == 200 else
                      str(j.get("error") or "the actions service did not answer"), now=time.time())

    @app.get("/platform/move-forge/{job}")
    def move_forge_run(request: Request, job: str):
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.on("move-forge") or not act.MOVE_JOB.fullmatch(job):
            return nope(request, u, "No such move.")
        code, run = service_get(f"/v1/forge/move/{job}")
        if code != 200:
            return nope(request, u, f"This move could not be read: {run.get('error') or code}.", 502)
        steps = [{"n": n, "label": label, **((run.get("steps") or {}).get(str(n)) or {})}
                 for n, label in MOVE_STEPS]
        return render(request, "platform_move_forge.html", u, run=run, steps=steps,
                      refresh=run.get("state") == "running")

    def open_change(request, u, what: str, title: str, summary: str, edits: list):
        """A page that renders a change hands it here instead of as a download: it is staged with the service and the
        browser goes to the confirm panel. The page was drawn from what Argo CD applied, so the commit it applied for
        the AI layer travels with it, and the service refuses if the file moved on main since."""
        if not cfg.on("open-change"):
            return nope(request, u, "Opening changes from the console is not turned on here; download the change instead.")
        applied = (site_revision() if site_revision else "") or ""
        if not act.SHA.fullmatch(applied):
            return nope(request, u, "Not opened: the commit Argo CD last applied for the AI layer could not be read, so "
                                    "this change could undo one merged since. Download it instead, or try again in a minute.", 409)
        code, j = service_post("/v1/changes/drafts", {"what": what, "title": title[:200], "summary": summary[:2000],
                                                       "edits": [{"path": list(p), "value": v} for p, v in edits]})
        if code != 200 or not act.DIGEST.fullmatch(str(j.get("draft", ""))):
            return nope(request, u, f"Not opened: {j.get('error') or 'the actions service did not take the change'}.", 409)
        q = urlencode({"kind": "open-change", "what": what, "draft": j["draft"], "title": title[:200].strip(),
                       "applied": applied, "back": "/models" if what == "models" else "/nodes"})
        return RedirectResponse("/actions/confirm?" + q, status_code=303)

    app.state.open_change = open_change

    @app.get("/platform/activity")
    def activity(request: Request):
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.any:
            return nope(request, u, "No actions are turned on here, so there is no activity to show.")
        rows, err = [], ""
        try:
            with httpx.Client(base_url=cfg.url, timeout=s.source_timeout_s, transport=transport) as c:
                r = c.get("/v1/activity", params={"limit": ACTIVITY_READ})
                r.raise_for_status()
                rows = r.json().get("rows") or []
        except Exception as e:  # noqa: BLE001
            err = f"the actions service did not answer ({type(e).__name__})"
        active = set()
        if cfg.on("expire") and any(r.get("kind") == "silence" for r in rows):
            try:
                active = set(active_silences())        # a failed read offers no Expire here; Status still does
            except Exception:  # noqa: BLE001
                active = set()
        pg = activity_page(rows, request.query_params.get("page"))
        return render(request, "platform_activity.html", u, rows=pg["rows"], pg=pg, err=err, now=time.time(),
                      expire_on=cfg.on("expire"), active=active,
                      folds=act.CHANGE_KINDS + act.OPEN_KINDS)

    @app.get("/platform/identity")
    def identity(request: Request):
        u, deny = admin(request)
        if deny:
            return deny
        people_on, admin_on = cfg.on("recovery-link"), cfg.on("add-admin")
        if not (people_on or admin_on):
            return nope(request, u, "The identity actions are not turned on here (tockmoxUi.actions.identity).")
        people, err, groups = [], "", {}
        if not people_on:
            return render(request, "platform_identity.html", u, people=[], err="", groups={}, admin_url="",
                          people_on=False, admin_on=admin_on)
        try:
            with httpx.Client(base_url=cfg.url, timeout=max(s.source_timeout_s, 10), transport=transport) as c:
                r = c.get("/v1/identity/users")
                j = r.json()
            if r.status_code >= 300:
                err = str(j.get("error") or f"the actions service answered {r.status_code}")
            people, groups = j.get("users") or [], {"user": j.get("userGroup", ""), "admin": j.get("adminGroup", "")}
        except Exception as e:  # noqa: BLE001
            err = f"the actions service did not answer ({type(e).__name__})"
        admin_url = (s.oidc_issuer.split("/application/")[0] + "/if/admin/#/identity/users") if s.oidc_issuer else ""
        return render(request, "platform_identity.html", u, people=people, err=err, groups=groups, admin_url=admin_url,
                      people_on=True, admin_on=admin_on)

    @app.get("/platform/changes")
    def changes(request: Request):
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.on("approve-change"):
            return nope(request, u, "The change actions are not turned on here (tockmoxUi.actions.changes).")
        code, j = service_get("/v1/changes")
        paused = bool(j.get("paused"))
        err = "" if code == 200 else ("" if paused else str(j.get("error") or f"the actions service answered {code}"))
        opened = j.get("open") or []
        for row in opened[:10]:                 # the diff behind each fold, read now (a waiting change is rarely large)
            dc, dj = service_get(f"/v1/changes/{int(row.get('number', 0))}/diff")
            row["diff"], row["diff_cut"] = (str(dj.get("diff", "")), bool(dj.get("cut"))) if dc == 200 else ("", False)
            row["diff_err"] = "" if dc == 200 else str(dj.get("error") or "the diff could not be read")
            row["turns_off"] = act.turns_off_notes(dj.get("turns_off")) if dc == 200 else []
        return render(request, "platform_changes.html", u, paused=paused, err=err, opened=opened,
                      two_people=bool(j.get("two_people")), applied=j.get("applied") or [], repo=j.get("repo", ""), base=j.get("base", ""),
                      person_ok=bool(isinstance(j.get("sign_in"), dict) and j["sign_in"].get("client_id") and forge_redirect))

    def settings_state() -> dict:
        """What Platform > Settings (main.py) shows beside each capability: its value in the site repository, the file
        that sets it, the last Save of it and any open change to it. rows is empty where the change kinds are off
        (another forge) or the service did not answer."""
        from . import settings as stmod
        out = {"can_save": bool(cfg.any and cfg.on("set-capability")), "rows": {}, "err": "", "paused": False, "propose": False}
        if out["can_save"]:
            code, j = service_get("/v1/changes/settings")
            if code == 200 and isinstance(j.get("rows"), dict):
                out["propose"] = str(j.get("save") or "save") == "propose"
                out["rows"] = {r["capability"]: r for sec in stmod.rows(j["rows"], dict(s.capabilities), True)
                               for r in sec["rows"] if r["capability"]}
            else:
                out["paused"] = bool(j.get("paused"))
                out["err"] = "" if out["paused"] else str(j.get("error") or f"the actions service answered {code}")
        return out

    app.state.settings_state = settings_state

    def apps_state() -> dict:
        """What Platform > Settings shows as the Applications: {"can_save", "read"}. read is the service's answer, or None
        when it did not give one (the rows then read cannot tell, with no button)."""
        out = {"can_save": bool(cfg.any and cfg.on("set-app")), "read": None}
        if out["can_save"]:
            code, j = service_get("/v1/changes/apps")
            if code == 200 and isinstance(j.get("apps"), dict):
                out["read"] = j
        return out

    app.state.apps_state = apps_state

    @app.get("/platform/history")
    def history(request: Request):
        from . import site_history
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.on("approve-change"):
            return nope(request, u, "Site history needs the built-in forge's change actions (tockmoxUi.actions.changes).")
        code, st = service_get("/v1/forge/state")
        err = "" if code == 200 else str(st.get("error") or f"the actions service answered {code}")
        jobs, jobs_known = [], False
        if forge_jobs is not None:
            rd = forge_jobs()
            jobs, jobs_known = rd.data or [], rd.fetched_at is not None   # last good data is not this answer
        alerts, alerts_known = [], False
        if alerts_now is not None:
            ra = alerts_now()
            alerts, alerts_known = (ra.data or [], True) if ra.fetched_at is not None else ([], False)
        v = site_history.view(st if code == 200 else None, jobs, alerts, time.time(), jobs_known, alerts_known)
        ccode, ch = service_get("/v1/changes")
        applied = (ch.get("applied") or []) if ccode == 200 else []
        ns = (st or {}).get("jobs_namespace", "")
        runnable = {(a, b) for a, b, _ in cfg.jobs} if cfg.on("run-job") else set()
        copy_now = (st.get("copy") or {}).get("name") if code == 200 and st.get("copy") else ""
        drill_now = (st.get("drill") or {}).get("name") if code == 200 and st.get("drill") else ""
        return render(request, "platform_history.html", u, v=v, st=st if code == 200 else {}, err=err,
                      applied=applied, ns=ns,
                      copy_now=copy_now if (ns, copy_now) in runnable else "",
                      drill_now=drill_now if (ns, drill_now) in runnable else "")

    @app.post("/actions/site-copy")
    def history_copy(request: Request, csrf: str = Form("")):
        """Download a copy: the service makes main's bundle now; this page names its SHA-256 and links the two files
        `--restore-from file:` wants side by side (site.bundle and site.bundle.sha256)."""
        u, deny = admin(request)
        if deny:
            return deny
        if not csrf_ok(u, csrf):
            return nope(request, u, "The form expired. Open Site history again.", 400)
        if not cfg.on("approve-change"):
            return nope(request, u, "Site history is not turned on here.")
        try:
            with httpx.Client(base_url=cfg.url, timeout=max(s.source_timeout_s, 120), transport=transport) as c:
                r = c.post("/v1/forge/bundle")
            j = r.json()
        except Exception as e:  # noqa: BLE001
            return nope(request, u, f"The actions service did not answer ({type(e).__name__}). No copy was made.", 502)
        if r.status_code != 200 or not str(j.get("sha256", "")).isalnum():
            return nope(request, u, f"No copy was made: {j.get('error') or r.status_code}.", 502)
        return render(request, "platform_history_copy.html", u, c=j)

    @app.get("/platform/history/copy/{digest}/site.bundle")
    def history_copy_file(request: Request, digest: str):
        from fastapi.responses import StreamingResponse
        import re as _re
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.on("approve-change") or not _re.fullmatch(r"[0-9a-f]{64}", digest):
            return nope(request, u, "No such copy.")
        c = httpx.Client(base_url=cfg.url, timeout=max(s.source_timeout_s, 120), transport=transport)
        r = c.send(c.build_request("GET", f"/v1/forge/bundle/{digest}"), stream=True)
        if r.status_code != 200:
            r.close(); c.close()
            return nope(request, u, "That copy is gone (only the newest is kept). Make another from Site history.")

        def body():
            try:
                yield from r.iter_bytes()
            finally:
                r.close(); c.close()
        return StreamingResponse(body(), media_type="application/octet-stream",
                                 headers={"Content-Disposition": 'attachment; filename="site.bundle"'})

    @app.get("/platform/history/copy/{digest}/site.bundle.sha256")
    def history_copy_sum(request: Request, digest: str):
        from fastapi.responses import PlainTextResponse
        import re as _re
        u, deny = admin(request)
        if deny:
            return deny
        if not _re.fullmatch(r"[0-9a-f]{64}", digest):
            return nope(request, u, "No such copy.")
        return PlainTextResponse(f"{digest}  site.bundle\n",
                                 headers={"Content-Disposition": 'attachment; filename="site.bundle.sha256"'})

    @app.get("/platform/changes/{number}/diff")
    def change_diff(request: Request, number: int):
        from fastapi.responses import PlainTextResponse
        u, deny = admin(request)
        if deny:
            return deny
        if not cfg.on("approve-change") or not 1 <= number <= 10_000_000:
            return nope(request, u, "No such change.")
        code, j = service_get(f"/v1/changes/{number}/diff")
        if code != 200:
            return render(request, "error.html", u, status_code=502, title="The change could not be shown",
                          message="The site repository gave no answer for it: " + str(j.get("error") or code) + ".")
        text = str(j.get("diff", "")) + ("\n[cut here: open the change in the forge for the rest]\n" if j.get("cut") else "")
        return PlainTextResponse(text, headers={"Content-Disposition": "inline", "X-Content-Type-Options": "nosniff"})

    return finish
