# SPDX-License-Identifier: Apache-2.0
"""The site forge, as tockmox-actions sees it: the changes waiting on Platform > Changes, and the three things a
person can do to one (specs/site-forge/SPEC.md "Changing your site" in the planning repo).

Two identities, never a third:

  the change bot   a token scoped to the site repository (write:repository, write:issue), made by bootstrap-forge.
                   It reads the open changes and their diffs, and opens a revert. It cannot approve: the branch rule
                   wants an approval from the approvers team, and the bot is not in it.
  the person       for approve and decline, and for Save (which opens the change as the bot and then
                   approves it as the person): a token the forge mints for THAT person when the browser comes back
                   from the forge's own sign-in (which is Authentik's), exchanged here with the console's OAuth2
                   client secret, used for one review and one merge, and never stored.

No forge admin token is held here or anywhere in the console (measured on Forgejo 15.0.11: nothing stops the
admin from merging past the branch rule, so a service holding that token would approve everything).

The merge is a merge commit, not a squash: Do=merge keeps the Approved-by line in the history (measured on 15.0.11;
Do=squash drops it), so who approved travels with every off-site copy.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import os
import re
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from . import actions as act
from . import values_edit as ve

log = logging.getLogger("tockmox.actions.forge")
DIFF_MAX = 400_000                  # a diff larger than this is shown cut, with the forge's link for the rest
LIST_MAX = 50
CLOSED_PAGE = 20                     # the closed changes are read this many at a time, declined ones included
CLOSED_PAGES_MAX = 5                 # ...and no more pages than this, however few are applied
READ_TOGETHER = 8                    # requests to the forge at once, for the list of changes
REVERT_FILES_MAX = 200
ORIGIN = re.compile(r"^Tockmox-Origin:\s*([a-z0-9-]{1,40})\s*$", re.M | re.I)
# Who asked for a change, as their identity provider username (the forge registers people under the same name). The
# console writes it on every change it opens, so the person stays visible behind the change bot (separation of duties,
# Jeff's ruling 2026-11-06: the person who asked does not approve, unless they are the only approver).
REQUESTED = re.compile(r"^Tockmox-Requested-By:\s*([A-Za-z0-9_.@-]{1,100})\s*$", re.M)
TRAILER = re.compile(r"^Tockmox-[A-Za-z-]+:\s")
SELF_APPROVAL = ("sole-approver-only", "never")


class Paused(Exception):
    """The forge did not answer. The page says "Changes paused"; nothing is done."""


def summary_of(body: str) -> str:
    """The change's plain-language summary: its description's first paragraph, without markup or trailers."""
    para = []
    for ln in str(body or "").replace("\r", "").split("\n"):
        s = ln.strip()
        if not s:
            if para:
                break
            continue
        if s.startswith(("#", "<!--", "```")) or TRAILER.match(s):
            continue
        para.append(s)
    out = " ".join(para)
    return out[:400] + ("..." if len(out) > 400 else "")


def _open_as(pulls: list, stem: str) -> dict | None:
    """The open change the console made for this result, or None: its branch is the stem, or the stem and a suffix."""
    return next((pr for pr in pulls if re.fullmatch(re.escape(stem) + "(-[0-9a-f]{8})?",
                                                    str((pr.get("head") or {}).get("ref", "")))), None)


def requester_of(pr: dict) -> str:
    """The username the console recorded as having asked for the change, or "" (a bot's change, or one opened by hand)."""
    m = REQUESTED.search(str(pr.get("body") or ""))
    return m.group(1) if m else ""


def _login(pr: dict) -> str:
    """Who opened it, as the forge knows them."""
    return str((pr.get("user") or {}).get("login") or "")


def trailers(requested: str) -> str:
    return (f"Tockmox-Requested-By: {requested}\n" if requested else "") + "Tockmox-Origin: console"


def origin_of(pr: dict, bot: str) -> str:
    """Who opened it, in words: the console, the model watcher, another bot, or a person's name."""
    m = ORIGIN.search(str(pr.get("body") or ""))
    if m:
        return {"console": "the console", "model-watcher": "the model watcher"}.get(m.group(1).lower(), m.group(1))
    u = pr.get("user") or {}
    login = str(u.get("login", ""))
    if bot and login == bot:
        return "the console"
    return str(u.get("full_name") or login or "someone")


class Forge:
    def __init__(self, cfg: act.Config, timeout: float = 8.0, transport=None):
        self.cfg, self.timeout, self.transport = cfg, timeout, transport
        self.repo, self.base = cfg.changes_repo, cfg.changes_base
        self._bot_login = ""

    # ------------------------------------------------------------ plumbing

    NOT_CONFIGURED = "no site forge is configured for changes (actions.changes)"

    def unready(self) -> str:
        c = self.cfg
        if not (c.changes_api and c.changes_repo and c.changes_bot_token_file):
            return self.NOT_CONFIGURED
        if not os.path.exists(c.changes_bot_token_file):
            return "the change bot's token is not mounted"
        return "" if self._read(c.changes_bot_token_file) else "the change bot's token is empty"

    @staticmethod
    def _read(path: str) -> str:
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read().strip()
        except OSError:
            return ""

    def _c(self, token: str):
        return httpx.Client(base_url=self.cfg.changes_api, timeout=self.timeout, transport=self.transport,
                            follow_redirects=False,
                            headers={"Authorization": "token " + token, "Accept": "application/json"})

    def _bot(self):
        why = self.unready()
        if why:
            raise act.Refused(why)
        return self._c(self._read(self.cfg.changes_bot_token_file))

    def _get(self, c, path, **params):
        """GET, or Paused when the forge does not answer (a transport error, a 5xx)."""
        try:
            r = c.get(path, params=params or None)
        except httpx.HTTPError as e:
            raise Paused(type(e).__name__) from e
        if r.status_code >= 500:
            raise Paused(f"HTTP {r.status_code}")
        return r

    @staticmethod
    def _refuse(r, what):
        msg = ""
        try:
            msg = str((r.json() or {}).get("message", ""))[:200]
        except Exception:  # noqa: BLE001
            pass
        if msg:                                       # the forge's words are for the operator's log, not the browser
            log.warning("the forge refused %s (%s): %s", what, r.status_code, msg)
        return act.Refused(f"the forge refused {what} ({r.status_code})")

    def bot_login(self, c) -> str:
        """The change bot's name in the forge, or "" when it is not known. bootstrap-forge writes it beside the token, in
        the same Secret. The forge is asked only without it, and answers a token that may not read its user (the one
        bootstrap-forge makes) with 403; so nothing may take "" to mean that a change is the bot's."""
        if not self._bot_login:
            self._bot_login = self._read(os.path.join(os.path.dirname(self.cfg.changes_bot_token_file), "username"))
        if not self._bot_login:
            r = self._get(c, "/user")
            if r.status_code < 300:
                self._bot_login = str((r.json() or {}).get("login", ""))
        return self._bot_login

    # ------------------------------------------------------------ reading

    def _row(self, c, pr: dict, bot: str) -> dict:
        head = str((pr.get("head") or {}).get("sha", ""))
        checks, state = [], ""
        if head:
            r = self._get(c, f"/repos/{self.repo}/commits/{head}/status")
            if r.status_code < 300:
                j = r.json() or {}
                state = str(j.get("state", ""))
                checks = [{"context": str(x.get("context", "")), "state": str(x.get("status") or x.get("state") or ""),
                           "description": str(x.get("description", ""))[:200]} for x in j.get("statuses") or []]
        return {"number": int(pr.get("number", 0)), "title": str(pr.get("title", ""))[:200],
                "summary": summary_of(pr.get("body", "")), "by": origin_of(pr, bot),
                "author": str((pr.get("user") or {}).get("login", "")),
                "created": str(pr.get("created_at", "")), "updated": str(pr.get("updated_at", "")),
                "head": head, "base": str((pr.get("base") or {}).get("ref", "")),
                "mergeable": pr.get("mergeable"), "checks": checks, "checks_state": state,
                "merged": bool(pr.get("merged")), "merge": str(pr.get("merge_commit_sha") or ""),
                "merged_at": str(pr.get("merged_at") or ""),
                "merged_by": str((pr.get("merged_by") or {}).get("full_name") or (pr.get("merged_by") or {}).get("login") or ""),
                "requested_by": requester_of(pr),
                # opened by hand: the author is not the change bot, so the forge refuses that person's own approval
                # (None: the bot's name is not known, so the page shows the diff and says how, as if it might be)
                "by_hand": _login(pr).lower() != bot.lower() if bot and _login(pr) else None,
                "self_approved": bool(pr.get("merged") and requester_of(pr) and requester_of(pr).lower()
                                      == str((pr.get("merged_by") or {}).get("login") or "").lower()),
                "url": (f"{self.cfg.changes_web}/{self.repo}/pulls/{pr.get('number')}" if self.cfg.changes_web else "")}

    def _saved(self, c, merge: str) -> bool:
        """Whether the merge commit ends as a Save's does and does not say self-approved. A Save is by the person who
        asked too, on a site with any number of approvers, so it is no sole approver's exception. Only the last lines
        count: what stands above them came from the change's description. False when it cannot be read."""
        r = self._get(c, f"/repos/{self.repo}/git/commits/{merge}") if merge else None
        msg = str(((r.json() or {}).get("commit") or {}).get("message", "")) if r is not None and r.status_code < 300 else ""
        last = [ln.strip() for ln in msg.strip().split("\n")][-2:]
        return last[-1:] == ["Approved-via: console save"] and "Self-approved: sole approver" not in last

    def changes(self) -> dict:
        """{"open": [...], "applied": [...]}, or Paused. Open: waiting for a decision, newest first. Applied: the last
        merged, newest first, for Revert."""
        with self._bot() as c:
            bot = self.bot_login(c)
            r = self._get(c, f"/repos/{self.repo}/pulls", state="open", sort="newest", limit=LIST_MAX)
            if r.status_code >= 300:
                raise self._refuse(r, "the list of changes")
            waiting = [pr for pr in (r.json() or []) if (pr.get("base") or {}).get("ref") == self.base]
            merged = []
            for page in range(1, CLOSED_PAGES_MAX + 1):
                r = self._get(c, f"/repos/{self.repo}/pulls", state="closed", sort="recentupdate", limit=CLOSED_PAGE,
                              page=page)
                if r.status_code >= 300:
                    break
                rows = r.json() or []
                merged += [pr for pr in rows if pr.get("merged") and (pr.get("base") or {}).get("ref") == self.base]
                if len(merged) >= 10 or len(rows) < CLOSED_PAGE:
                    break
            merged.sort(key=lambda pr: str(pr.get("merged_at") or ""), reverse=True)

            def applied(pr):
                # the forge's list leaves out who merged a change; the change itself says
                row = self._row(c, pr if pr.get("merged_by") else self._pull(c, int(pr.get("number", 0))), bot)
                row["self_approved"] = row["self_approved"] and not self._saved(c, row["merge"])
                return row
            # several reads for each change: made together, so a long list does not outlast the console's wait
            with ThreadPoolExecutor(READ_TOGETHER) as pool:
                rows = pool.map(lambda pr: self._row(c, pr, bot), waiting), pool.map(applied, merged[:10])
                return {"open": list(rows[0]), "applied": list(rows[1])}

    def touching(self, path: str, keys: list[list[str]]) -> dict[str, list[dict]]:
        """The open changes to the base branch that set any of `keys` in `path` to something other than main does:
        {"a.b.c": [{"number", "title", "by", "branch", "value"}], ...}. A key the change leaves as it was where it
        branched off is not its own, however far main has moved since. A change whose diff does not name the file is
        skipped without reading it; one whose head file is read sets the key to what it says there (absent: None).
        Fail closed: a change whose diff or file cannot be read is refused, so a Save never merges over a proposal
        the console could not see."""
        out = {".".join(k): [] for k in keys}
        with self._bot() as c:
            bot = self.bot_login(c)
            r = self._get(c, f"/repos/{self.repo}/pulls", state="open", limit=LIST_MAX)
            if r.status_code >= 300:
                raise self._refuse(r, "the list of changes")
            main = self._doc(c, path, self.base)
            for pr in r.json() or []:
                if (pr.get("base") or {}).get("ref") != self.base:
                    continue
                n = int(pr.get("number", 0))
                d = self._get(c, f"/repos/{self.repo}/pulls/{n}.diff")
                if d.status_code >= 300:
                    raise act.Refused(f"the diff of the open change #{n} could not be read, so whether it touches "
                                      f"{path} cannot be told")
                if f"a/{path}" not in d.text and f"b/{path}" not in d.text:
                    continue
                head = self._doc(c, path, str((pr.get("head") or {}).get("sha", "")))
                was = self._doc(c, path, str(pr["merge_base"])) if pr.get("merge_base") else main
                for k in keys:
                    v = ve.get_path(head, list(k))
                    if v != ve.get_path(main, list(k)) and v != ve.get_path(was, list(k)):
                        out[".".join(k)].append({"number": n, "title": str(pr.get("title", ""))[:200],
                                                 "by": origin_of(pr, bot),
                                                 "branch": str((pr.get("head") or {}).get("ref", "")), "value": v})
        return out

    def _doc(self, c, path: str, ref: str) -> dict:
        import yaml
        text = self._text(c, path, ref)
        try:
            doc = yaml.safe_load(text) if text.strip() else {}
        except yaml.YAMLError as e:
            raise act.Refused(f"{path} is not valid YAML at {ref[:12]}") from e
        return doc if isinstance(doc, dict) else {}

    def main_state(self) -> dict:
        """The base branch's head: its commit, when it was made, and its first line. Paused when the forge is down."""
        with self._bot() as c:
            r = self._get(c, f"/repos/{self.repo}/branches/{self.base}")
            if r.status_code >= 300:
                raise self._refuse(r, f"the branch {self.base}")
            cm = (r.json() or {}).get("commit") or {}
        return {"sha": str(cm.get("id", "")), "time": str(cm.get("timestamp", "")),
                "message": str(cm.get("message", "")).split("\n", 1)[0][:200]}

    # ------------------------------------------------------------ a copy to carry (Site history's Download a copy)

    def _clone_url(self) -> str:
        return self.cfg.changes_api.removesuffix("/api/v1") + f"/{self.repo}.git"

    def bundle(self, workdir: str) -> dict:
        """main as one git bundle, made the way the off-site copy job makes it (install/forge-offsite-copy.sh): a bare
        single-branch clone as the bot, a bundle of HEAD and main, verified from an empty repository, and its SHA-256
        in the line `--restore-from file:` checks ("<sum>  site.bundle"). The bot's credential reaches git through
        GIT_CONFIG_* in the environment of that one command, never its arguments. Only the newest bundle is kept."""
        import hashlib
        import shutil
        import subprocess
        import tempfile
        git = shutil.which("git")
        if not git:
            raise act.Refused("this image has no git, so it cannot make a copy")
        why = self.unready()
        if why:
            raise act.Refused(why)
        token = self._read(self.cfg.changes_bot_token_file)
        with self._bot() as c:
            login = self.bot_login(c)
        hdr = "Authorization: Basic " + base64.b64encode(f"{login}:{token}".encode()).decode()
        os.makedirs(workdir, exist_ok=True)
        tmp = tempfile.mkdtemp(dir=workdir)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.extraHeader",
               "GIT_CONFIG_VALUE_0": hdr}

        def run(*a):
            r = subprocess.run([git, *a], env=env, capture_output=True, text=True, timeout=300)
            if r.returncode:
                log.warning("git %s failed: %s", a[0], r.stderr[-300:].replace(token, "<token>"))
                raise act.Refused(f"git {a[0]} failed; the forge's log or this pod's says why")
            return r.stdout.strip()
        try:
            repo, out = f"{tmp}/repo.git", f"{tmp}/site.bundle"
            run("clone", "--quiet", "--bare", "--single-branch", "--branch", self.base, self._clone_url(), repo)
            sha = run("-C", repo, "rev-parse", f"refs/heads/{self.base}")
            run("-C", repo, "bundle", "create", out, "HEAD", f"refs/heads/{self.base}")
            run("init", "--bare", "--quiet", f"{tmp}/empty.git")
            run("-C", f"{tmp}/empty.git", "bundle", "verify", out)
            h = hashlib.sha256()
            with open(out, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            digest, size = h.hexdigest(), os.path.getsize(out)
            final = os.path.join(workdir, digest + ".bundle")
            os.replace(out, final)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        for f in os.listdir(workdir):                   # only the newest is kept: the volume is small
            if f.endswith(".bundle") and f != digest + ".bundle":
                try:
                    os.remove(os.path.join(workdir, f))
                except OSError:
                    pass
        return {"sha256": digest, "commit": sha, "bytes": size}

    def diff(self, number: int) -> tuple[str, bool]:
        """The change's diff as text, and whether it was cut at DIFF_MAX."""
        with self._bot() as c:
            r = self._get(c, f"/repos/{self.repo}/pulls/{int(number)}.diff")
            if r.status_code == 404:
                raise act.Refused("the forge has no such change")
            if r.status_code >= 300:
                raise self._refuse(r, "the diff")
            text = r.text
        return text[:DIFF_MAX], len(text) > DIFF_MAX

    def turns_off(self, number: int, shared: str, caps, diff: str = "") -> list[dict]:
        """Which of `caps` this change turns off: when it is approved, or, once it is applied, when it is reverted.
        [{"capability", "files"}]; files is empty when `shared` (the file every layer reads) turns it off, else the
        layers' own files that do. Read from the values themselves, never from the title: a change opened by hand has any
        title. A layer reads its own file after the shared one, and a capability nothing sets is on. diff: its whole diff
        when the caller has it."""
        folder = shared.rsplit("/", 1)[0] + "/" if "/" in shared else ""
        with self._bot() as c:
            if not diff:
                r = self._get(c, f"/repos/{self.repo}/pulls/{int(number)}.diff")
                if r.status_code >= 300:
                    raise self._refuse(r, "the diff")
                diff = r.text
            named = {p for m in re.finditer(r'^diff --git "?a/(.+?)"? "?b/(.+?)"?$', diff, flags=re.M) for p in m.groups()}
            files = sorted(p for p in named if p.startswith(folder) and "/" not in p[len(folder):]
                           and p.endswith((".yaml", ".yml")))
            if not files:
                return []
            pr = self._pull(c, number)
            if pr.get("merged"):
                r = self._get(c, f"/repos/{self.repo}/git/commits/{pr.get('merge_commit_sha')}")
                if r.status_code >= 300:
                    raise self._refuse(r, "the applied commit")
                parents = (r.json() or {}).get("parents") or []
                if not parents:
                    raise act.Refused("the applied commit has no parent to go back to")
                after, since = str(parents[0].get("sha", "")), ""
            else:
                after, since = str((pr.get("head") or {}).get("sha", "")), str(pr.get("merge_base") or "")
            now, then = {}, {}
            for f in {*files, shared}:
                main = self._doc(c, f, self.base)
                new = self._doc(c, f, after) if f in files else main
                was = self._doc(c, f, since) if since and f in files else None
                for cap in caps:
                    k = ["capabilities", cap, "enabled"]
                    now[f, cap] = ve.get_path(main, k)
                    v = ve.get_path(new, k)            # a key the change left alone stays as main has it
                    then[f, cap] = now[f, cap] if was is not None and v == ve.get_path(was, k) else v
        out = []
        for cap in caps:
            def on(values, f):
                own = values[f, cap]
                return (own if isinstance(own, bool) else values[shared, cap]) is not False
            if on(now, shared) and not on(then, shared):
                out.append({"capability": cap, "files": []})
                continue
            own = [f for f in files if f != shared and on(now, f) and not on(then, f)]
            if own:
                out.append({"capability": cap, "files": own})
        return out

    def _pull(self, c, number: int) -> dict:
        r = self._get(c, f"/repos/{self.repo}/pulls/{int(number)}")
        if r.status_code == 404:
            raise act.Refused("the forge has no such change")
        if r.status_code >= 300:
            raise self._refuse(r, "the change")
        return r.json() or {}

    # ------------------------------------------------------------ the person

    def sign_in(self) -> dict:
        """What the UI needs to send a browser to the forge's own sign-in: the authorize URL, the link that
        starts its sign-in at the identity provider, and the console's client id (public; the forge makes it up when bootstrap-forge registers the console). {} when not configured."""
        c = self.cfg
        cid = c.changes_client_id or (self._read(c.changes_client_id_file) if c.changes_client_id_file else "")
        if not (c.changes_authorize_url and cid and c.changes_token_url and c.changes_client_secret_file):
            return {}
        out = {"authorize_url": c.changes_authorize_url, "client_id": cid}
        if c.changes_sign_in_source and c.changes_web:       # skips the forge's own one-button sign-in page
            out["sign_in_url"] = f"{c.changes_web}/user/oauth2/{c.changes_sign_in_source}"
        return out

    def person_token(self, code: str, verifier: str, redirect_uri: str) -> str:
        """The forge's OAuth2 code, exchanged with the console's client secret (which only this pod holds) and the
        PKCE verifier the browser's leg started with, for that person's access token."""
        c = self.cfg
        cid = self.sign_in().get("client_id", "")
        if not cid:
            raise act.Refused("the console has no OAuth2 application in the forge (actions.changes.oauth)")
        secret = self._read(c.changes_client_secret_file)
        if not secret:
            raise act.Refused("the console's OAuth2 client secret is not mounted")
        if not (code and verifier and redirect_uri) or len(code) > 512 or len(verifier) > 256:
            raise act.Refused("the forge's sign-in did not come back with a code")
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport, follow_redirects=False) as h:
                r = h.post(c.changes_token_url, data={
                    "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
                    "client_id": cid, "client_secret": secret, "code_verifier": verifier},
                    headers={"Accept": "application/json"})
        except httpx.HTTPError as e:
            raise act.Refused("the forge did not answer the sign-in; nothing was done") from e
        if r.status_code >= 300:
            raise self._refuse(r, "the sign-in's code")
        tok = str((r.json() or {}).get("access_token", ""))
        if not tok:
            raise act.Refused("the forge gave no token for the sign-in")
        return tok

    def whoami(self, token: str) -> dict:
        with self._c(token) as c:
            r = self._get(c, "/user")
            if r.status_code >= 300:
                raise self._refuse(r, "the signed-in person")
            u = r.json() or {}
        return {"login": str(u.get("login", "")), "name": str(u.get("full_name") or u.get("login") or ""),
                "email": str(u.get("email", ""))}

    def _fresh(self, c, number: int, head: str) -> dict:
        pr = self._pull(c, number)
        if pr.get("state") != "open" or pr.get("merged"):
            raise act.Refused(f"#{number} is no longer open")
        if (pr.get("base") or {}).get("ref") != self.base:
            raise act.Refused(f"#{number} is not a change to {self.base}")
        now = str((pr.get("head") or {}).get("sha", ""))
        if now != head:
            raise act.Refused(f"#{number} changed since you opened it (now at {now[:7]}); look at it again")
        return pr

    def approve(self, number: int, head: str, token: str, person: dict, saving: bool = False,
                sole: bool = False) -> dict:
        """One review (APPROVED, of exactly `head`) and one merge commit carrying Approved-by, both as the person.
        The forge's branch rule decides: a person outside the approvers team is refused there, whatever this says.
        saving: the change was just opened by this person's own Save, so their Save is the approval and the asker may
        approve it; selfApproval: never still refuses. sole: a Save only the sole approver may make. The merge then ends
        Approved-via: console save, so an audit tells a Save apart from a sole approver's self-approval and from an
        approval on Platform > Changes.
        A pull request this person opened goes to _approve_own: the forge refuses an author's own approval."""
        line = f"Approved-by: {person['name']} <{person['email']}>" if person.get("email") else f"Approved-by: {person['name']}"
        with self._c(token) as c:
            pr = self._fresh(c, number, head)
            if pr.get("mergeable") is False:              # said now, before an approval is written or the forge is waited on
                raise act.Refused(f"#{number} conflicts with {self.base}, so it cannot merge; nothing was approved. "
                                  "Resolve the conflict, then approve it again")
            if not saving and _login(pr).lower() == str(person.get("login", "")).lower():
                self._self_approval(c, number, _login(pr), person)         # refused before anything is written
                return self._approve_own(pr, head, token, person)
            asked = requester_of(pr)
            if saving:
                if self.cfg.changes_self_approval == "never":
                    raise act.Refused(f"you asked for #{number}, so someone else in the {self.cfg.changes_approvers_team} "
                                      "team must approve it (selfApproval: never)")
                alone = sole and self._self_approval(c, number, person["login"], person)
            else:
                alone = self._self_approval(c, number, asked, person)
            if asked:
                line = f"Requested-by: {asked}\n{line}"
            if alone:
                line += "\nSelf-approved: sole approver"
            if saving:
                line += "\nApproved-via: console save"
            try:
                r = c.post(f"/repos/{self.repo}/pulls/{number}/reviews",
                           json={"event": "APPROVED", "commit_id": head,
                                 "body": "Approved in the Tockmox console." + (" Self-approved: the only approver."
                                                                               if alone else "")})
            except httpx.HTTPError as e:
                raise act.Refused("the forge did not answer; nothing was approved") from e
            if r.status_code >= 300:
                raise self._refuse(r, "the approval")
            title = str(pr.get("title", ""))[:200]
            msg = (f"{summary_of(pr.get('body', ''))}\n\n" if summary_of(pr.get("body", "")) else "") + line + "\n"
            try:
                for left in range(10, -1, -1):          # a change just opened: the forge may still be checking it
                    r = c.post(f"/repos/{self.repo}/pulls/{number}/merge",
                               json={"Do": "merge", "MergeTitleField": f"{title} (#{number})", "MergeMessageField": msg,
                                     "head_commit_id": head})
                    if not (r.status_code == 405 and left and "try again later" in r.text.lower()):
                        break
                    if self._pull(c, number).get("mergeable") is False:   # a conflict the forge found now: no more waiting
                        break
                    time.sleep(1)
            except httpx.HTTPError as e:
                raise act.Refused("the forge did not answer the merge; the approval stands, and the change is not "
                                  "applied yet: approve it again") from e
            if r.status_code == 405 and self._pull(c, number).get("mergeable") is False:
                raise act.Refused(f"#{number} conflicts with {self.base}, so it was not merged; the approval stands. "
                                  "Resolve the conflict, then approve it again")
            if r.status_code == 405:
                raise self._refuse(r, "the merge: its branch rule is not met (your approval must count: are you in "
                                      "the approvers team?)")
            if r.status_code >= 300:
                raise self._refuse(r, "the merge")
            merged = self._pull(c, number)
        return {"ref": [f"#{number}", str(merged.get("merge_commit_sha") or "")[:12]],
                "detail": f"merged as {str(merged.get('merge_commit_sha') or '')[:7]}; " + "; ".join(line.split("\n"))}

    def save_change(self, path: str, edits: list, title: str, summary: str, by: str, slug: str, token: str,
                    person: dict, requested: str = "", applied: str = "",
                    sole: bool = False) -> dict:
        """Save: open the change as the change bot, then approve and merge it as the person (approve, saving), so the
        person's Save is the approval. Only a signed-in person can: the bot never approves. What it approves is the
        one commit this Save made and nothing else: a change that was already open is left as it was and the person is
        sent to look at it, and a head that is no longer that commit is refused (_fresh). When the approval or the
        merge fails, the change Save opened is closed, so nothing is left waiting."""
        with self._bot() as c:
            bot = self.bot_login(c)
        if not person.get("login") or person["login"].lower() == bot.lower():
            raise act.Refused("only a signed-in person can save a change; the change bot can only propose one")
        opened = self.open_change(path, edits, title, summary, by, slug, applied, requested=requested)
        number = int(opened.get("number") or 0)
        if opened.get("existing"):
            raise act.Refused(f"#{number} is already open for this change: read it on Platform > Changes and approve or "
                              "decline it there. Nothing was approved")
        try:
            if str(opened.get("author") or "").lower() == person["login"].lower():      # the bot's name was not known
                raise act.Refused("only a signed-in person can save a change; the change bot can only propose one")
            head = str(opened.get("commit") or "")
            if not head:
                raise act.Refused(f"the forge did not say which commit it made for #{number}, so it was not approved")
            out = self.approve(number, head, token, person, saving=True, sole=sole)
        except (act.Refused, Paused):
            if self._merged(number):                    # the merge went through and only its answer was lost
                self._drop(str(opened.get("branch") or ""))
                return {"ref": [f"#{number}"], "detail": "merged, though the forge's answer was lost"}
            self._close(number, "Closed by the Tockmox console: the save could not be approved and merged.")
            self._drop(str(opened.get("branch") or ""))
            raise
        self._drop(str(opened.get("branch") or ""))
        return out

    def _merged(self, number: int) -> bool:
        """Whether the forge says the change is merged. False when it cannot say: the person is told it failed."""
        try:
            with self._bot() as c:
                return bool(self._pull(c, number).get("merged"))
        except (act.Refused, Paused):
            return False

    def _drop(self, branch: str) -> None:
        """Delete the branch a Save or a copy made, as the bot, once its change is merged or closed; the forge keeps the change and
        its commit. Best effort: the next Save has a branch of its own name either way."""
        if not branch.startswith("tockmox/"):
            return
        try:
            with self._bot() as c:
                if c.delete(f"/repos/{self.repo}/branches/{branch}").status_code < 300:
                    return
        except (httpx.HTTPError, act.Refused):
            pass
        log.warning("could not delete the branch %s", branch)

    def _approve_own(self, pr: dict, head: str, token: str, person: dict) -> dict:
        """The sole approver's own pull request: the change bot opens the same commit again (a branch at `head`, no new
        commit), the person approves and merges that one as a change they asked for, and theirs is closed with a
        pointer. approve() has already refused selfApproval: never and a team with anyone else in it. Whatever the
        pull request's description claims, its author is who asked. When the approval or the merge fails, the bot's
        copy is closed and theirs stays open."""
        number, title = int(pr.get("number", 0)), str(pr.get("title", ""))[:200]
        branch = f"tockmox/reopen-{number}-{head[:12]}"
        body = (f"The same commit as #{number}, opened again by the console so that its author, the only approver, can "
                f"approve it. {summary_of(pr.get('body', ''))}\n\n{trailers(person['login'])}")
        with self._bot() as c:
            if person["login"].lower() == self.bot_login(c).lower():
                raise act.Refused("only a signed-in person can approve a change; the change bot can only propose one")
            try:
                r = c.post(f"/repos/{self.repo}/branches", json={"new_branch_name": branch, "old_ref_name": head})
                if r.status_code == 409:                              # left by a try that did not merge
                    r = self._get(c, f"/repos/{self.repo}/branches/{branch}")
                if r.status_code >= 300:
                    raise self._refuse(r, f"a branch at #{number}'s commit")
                if str(((r.json() or {}).get("commit") or {}).get("id", "")) != head:
                    raise act.Refused(f"the branch {branch} is not the commit you were shown, so nothing was approved")
                r = c.post(f"/repos/{self.repo}/pulls", json={"base": self.base, "head": branch, "title": title,
                                                              "body": body})
            except httpx.HTTPError as e:
                raise act.Refused(f"the forge did not answer; nothing was approved and #{number} is still open") from e
            if r.status_code >= 300:
                raise self._refuse(r, f"opening #{number}'s commit again")
            opened = r.json() or {}
            copy = int(opened.get("number") or 0)
        try:
            if _login(opened).lower() == person["login"].lower():                       # the bot's name was not known
                raise act.Refused("only a signed-in person can approve a change; the change bot can only propose one")
            out = self.approve(copy, head, token, person)             # pins the copy to `head` again, then the rule decides
        except (act.Refused, Paused):
            if not self._merged(copy):                # a merge whose answer was lost is still a merge
                self._close(copy, "Closed by the Tockmox console: it could not be approved and merged. "
                                  f"#{number} is still open.")
                self._drop(branch)
                raise
            out = {"ref": [f"#{copy}"], "detail": "merged, though the forge's answer was lost"}
        self._drop(branch)
        closed = self._close(number, f"Applied as #{copy}: the same commit ({head[:12]}), opened again by the console so "
                                     "that its author could approve it.")
        return dict(out, detail=f"#{number}, opened again as #{copy} at the same commit, {out['detail']}"
                                + ("" if closed else f"; #{number} could not be closed, close it in the forge"))

    def _close(self, number: int, why: str) -> bool:
        """Close a change as the bot, with a comment; whether the forge did. Best effort: the refusal that led here, or
        the merge that did, is what the person sees."""
        try:
            with self._bot() as c:
                c.post(f"/repos/{self.repo}/issues/{number}/comments", json={"body": why})
                if c.patch(f"/repos/{self.repo}/pulls/{number}", json={"state": "closed"}).status_code < 300:
                    return True
        except (httpx.HTTPError, act.Refused):
            pass
        log.warning("could not close #%s", number)
        return False

    def _self_approval(self, c, number: int, asked: str, person: dict) -> bool:
        """Separation of duties (Jeff's ruling 2026-11-06). The person who asked for a change does not approve it, so
        this refuses before anything is posted; the one exception is a site whose approvers team has nobody else in
        it, where refusing would leave the change with no one to approve it (selfApproval: sole-approver-only, the
        default; never refuses that too). Answers True when the exception applies, so the merge says so.
        Fail closed: a team this cannot read is not a team with one member."""
        if not asked or asked.lower() != str(person.get("login", "")).lower():
            return False
        team = self.cfg.changes_approvers_team
        if self.cfg.changes_self_approval == "never":
            raise act.Refused(f"you asked for #{number}, so someone else in the {team} team must approve it "
                              "(selfApproval: never)")
        others = sorted(m for m in self._team(c, team) if m.lower() != asked.lower())
        if others:
            raise act.Refused(f"you asked for #{number}, so someone else in the {team} team must approve it: "
                              + ", ".join(others[:5]) + (" and others" if len(others) > 5 else ""))
        return True

    def only_approver(self, token: str, person: dict) -> bool:
        """Whether nobody but this person is in the approvers team. False when that cannot be read: then someone else
        may be, and a change waits for them."""
        try:
            with self._c(token) as c:
                return [m.lower() for m in self._team(c, self.cfg.changes_approvers_team)] == [person["login"].lower()]
        except act.Refused:
            return False

    def _team(self, c, team: str) -> list[str]:
        """The logins in the site organization's team, read with the person's own token. Refused when unreadable."""
        org = self.repo.split("/", 1)[0]
        why = (f"could not read who is in the {team} team, so a change you asked for cannot be approved by you; "
               "ask another approver, or approve it in the forge")
        try:
            r = self._get(c, f"/orgs/{org}/teams/search", q=team)
            hit = next((t for t in ((r.json() or {}).get("data") or []) if str(t.get("name", "")) == team), None) \
                if r.status_code < 300 else None
            if not hit:
                raise act.Refused(why)
            r = self._get(c, f"/teams/{hit.get('id')}/members", limit=LIST_MAX)
        except httpx.HTTPError as e:
            raise act.Refused(why) from e
        if r.status_code >= 300 or not isinstance(r.json(), list):
            raise act.Refused(why)
        return [str(u.get("login", "")) for u in r.json() if u.get("login")]

    def decline(self, number: int, head: str, token: str, person: dict, reason: str) -> dict:
        with self._c(token) as c:
            self._fresh(c, number, head)
            words = f"Declined in the Tockmox console by {person['name']}" + (f": {reason}" if reason else ".")
            try:
                r = c.post(f"/repos/{self.repo}/issues/{number}/comments", json={"body": words})
                if r.status_code >= 300:
                    raise self._refuse(r, "the decline's comment")
                r = c.patch(f"/repos/{self.repo}/pulls/{number}", json={"state": "closed"})
            except httpx.HTTPError as e:
                raise act.Refused("the forge did not answer; the change may still be open") from e
            if r.status_code >= 300:
                raise self._refuse(r, "closing the change")
        return {"ref": [f"#{number}"], "detail": "closed, not applied"}

    # ------------------------------------------------------------ revert, as the bot

    def revert(self, number: int, merge: str, by: str, requested: str = "") -> dict:
        """The opposite change: every file the merge changed, back to its first parent's content, as one commit on a
        new branch, opened as a change. Refused when a file changed again since (that revert is a person's call) or
        when the merge renamed a file."""
        with self._bot() as c:
            pr = self._pull(c, number)
            if not pr.get("merged") or str(pr.get("merge_commit_sha") or "") != merge:
                raise act.Refused(f"#{number} was not applied as {merge[:7]}")
            r = self._get(c, f"/repos/{self.repo}/git/commits/{merge}")
            if r.status_code >= 300:
                raise self._refuse(r, "the applied commit")
            cm = r.json() or {}
            parents = [str(p.get("sha", "")) for p in cm.get("parents") or []]
            if not parents:
                raise act.Refused("the applied commit has no parent to go back to")
            parent = parents[0]
            files = cm.get("files") or []
            if not files or len(files) > REVERT_FILES_MAX:
                raise act.Refused(f"the applied commit names {len(files)} files; revert it by hand")
            ops = []
            for f in files:
                path, status = str(f.get("filename", "")), str(f.get("status", ""))
                if status not in ("added", "modified", "removed", "deleted"):
                    raise act.Refused(f"{path} was {status or 'changed in a way'} the revert cannot undo; revert it by hand")
                at_merge = self._blob(c, path, merge)
                at_base = self._blob(c, path, self.base)
                if at_base != at_merge:
                    raise act.Refused(f"{path} changed again after #{number}; reverting it would undo that too, so "
                                      "revert it by hand")
                if status == "added":
                    ops.append({"operation": "delete", "path": path, "sha": at_base})
                    continue
                content = self._content(c, path, parent)
                if status in ("removed", "deleted"):
                    ops.append({"operation": "create", "path": path, "content": content})
                else:
                    ops.append({"operation": "update", "path": path, "content": content, "sha": at_base})
            branch = f"tockmox/revert-{number}-{merge[:7]}"
            title = f"Revert: {str(pr.get('title', ''))[:180]}"
            msg = f"{title}\n\nReverts #{number} (applied as {merge[:12]}), asked for by {by}.\n\n{trailers(requested)}\n"
            try:
                r = c.post(f"/repos/{self.repo}/contents", json={"branch": self.base, "new_branch": branch,
                                                                  "message": msg, "files": ops})
                if r.status_code == 422 and "exist" in r.text.lower():
                    raise act.Refused(f"a revert of #{number} is already open (branch {branch})")
                if r.status_code >= 300:
                    raise self._refuse(r, "the revert's commit")
                r = c.post(f"/repos/{self.repo}/pulls", json={
                    "base": self.base, "head": branch, "title": title,
                    "body": f"Puts back every file #{number} changed, as it was before it was applied. Asked for in the "
                            f"Tockmox console by {by}.\n\n{trailers(requested)}"})
            except httpx.HTTPError as e:
                raise act.Refused("the forge did not answer; the revert may be half made (look for its branch)") from e
            if r.status_code >= 300:
                raise self._refuse(r, "opening the revert")
            new = r.json() or {}
        return {"ref": [f"#{number}", f"#{new.get('number')}"], "detail": f"revert opened as #{new.get('number')}"}

    # ------------------------------------------------------------ open a change (the pages that render one)

    def _text(self, c, path: str, ref: str) -> str:
        """The file's text at ref, "" when it is absent there."""
        r = self._get(c, f"/repos/{self.repo}/contents/{path}", ref=ref)
        if r.status_code == 404:
            return ""
        if r.status_code >= 300:
            raise self._refuse(r, f"reading {path}")
        j = r.json() or {}
        if j.get("type") != "file" or j.get("encoding") != "base64":
            raise act.Refused(f"{path} is not a plain file in the site repository")
        try:
            return base64.b64decode(str(j.get("content", ""))).decode("utf-8")
        except (ValueError, UnicodeDecodeError) as e:
            raise act.Refused(f"{path} is not UTF-8 text") from e

    def bump_plan(self, folder: str, cur: str, tgt: str) -> list[dict]:
        """The release bump the upgrade guide does by hand (docs/deployment/upgrade.md, step 5): in every Application
        under folder, a line `targetRevision: <cur>` becomes `<tgt>`, keeping its indent, quotes and comment; a line
        naming the site's own branch (`main`) is left alone. Refused when no file names cur, or when a layer names a
        third revision (the layers are not on one release, and the guide does not cover moving from a mix)."""
        line = re.compile(r"^(\s*targetRevision:\s*)([\"']?)([^\s\"'#]+)\2(\s*(?:#.*)?)$")
        out, mixed = [], []
        with self._bot() as c:
            for path in self.yaml_files(c, folder, self.base):
                before = self._text(c, path, self.base)
                lines, changed = before.split("\n"), False
                for i, ln in enumerate(lines):
                    m = line.match(ln)
                    if not m or m.group(3) == self.base:
                        continue
                    if m.group(3) == cur:
                        lines[i] = f"{m.group(1)}{m.group(2)}{tgt}{m.group(2)}{m.group(4)}"
                        changed = True
                    elif m.group(3) != tgt:
                        mixed.append(f"{path} ({m.group(3)})")
                if changed:
                    out.append({"path": path, "before": before, "after": "\n".join(lines),
                                "blob": self._blob(c, path, self.base)})
        if mixed:
            raise act.Refused(f"not every layer is on {cur}: {', '.join(mixed[:5])}; the guide moves one release to "
                              "another, so move these by hand first")
        if not out:
            raise act.Refused(f"no Application under {folder} on {self.base} names {cur}; nothing to move")
        return out

    def open_files(self, files: list[dict], title: str, summary: str, by: str, slug: str, requested: str = "") -> dict:
        """One commit on a new branch (as the change bot) writing each file whole, and a change for it that waits for an
        approval. Named for the result, like open_change, so asking twice opens nothing new."""
        digest = hashlib.sha256(b"".join(f["path"].encode() + b"\0" + f["after"].encode() + b"\0"
                                         for f in files)).hexdigest()
        stem = f"tockmox/console-{slug}-{digest[:12]}"
        branch = f"{stem}-{secrets.token_hex(4)}"         # its own name each time: a branch outlives its change
        with self._bot() as c:
            r = self._get(c, f"/repos/{self.repo}/pulls", state="open", limit=LIST_MAX)
            if r.status_code >= 300:
                raise self._refuse(r, "the list of changes")
            same = _open_as(r.json() or [], stem)
            if same:
                return {"ref": [f"#{same.get('number')}"], "number": same.get("number"),
                        "detail": f"already open as #{same.get('number')}; nothing new was opened"}
            ops = [{"operation": "update", "path": f["path"], "sha": f["blob"],
                    "content": base64.b64encode(f["after"].encode("utf-8")).decode()} for f in files]
            msg = f"{title}\n\n{summary}\n\nAsked for in the Tockmox console by {by}.\n\n{trailers(requested)}\n"
            try:
                r = c.post(f"/repos/{self.repo}/contents", json={"branch": self.base, "new_branch": branch,
                                                                  "message": msg, "files": ops})
                if r.status_code == 422 and "exist" in r.text.lower():
                    raise act.Refused(f"the branch {branch} is already in the forge with no open change: delete it "
                                      "there, or reopen its change")
                if r.status_code >= 300:
                    raise self._refuse(r, "the change's commit")
                r = c.post(f"/repos/{self.repo}/pulls", json={
                    "base": self.base, "head": branch, "title": title[:200],
                    "body": f"{summary}\n\nAsked for in the Tockmox console by {by}.\n\n{trailers(requested)}"})
            except httpx.HTTPError as e:
                raise act.Refused("the forge did not answer; the change may be half made (look for its branch)") from e
            if r.status_code >= 300:
                raise self._refuse(r, "opening the change")
            new = r.json() or {}
        return {"ref": [f"#{new.get('number')}"], "number": new.get("number"),
                "detail": f"opened as #{new.get('number')}, waiting for an approval"}

    def yaml_files(self, c, folder: str, ref: str) -> list[str]:
        """The .yaml and .yml files directly in folder at ref, as repository paths; [] when the folder is absent."""
        r = self._get(c, f"/repos/{self.repo}/contents/{folder}", ref=ref)
        if r.status_code == 404:
            return []
        if r.status_code >= 300 or not isinstance(r.json(), list):
            raise self._refuse(r, f"listing {folder}")
        return sorted(str(x.get("path", "")) for x in r.json()
                      if x.get("type") == "file" and str(x.get("name", "")).endswith((".yaml", ".yml")))

    def plan_change(self, path: str, edits: list, applied: str = "") -> dict:
        """What opening this change would do, without doing it: {"path", "before", "after", "blob"}. Refused when the
        file cannot be edited safely, when main already says it, or, with `applied` (the site commit Argo CD last
        applied for the layer the page read), when the file changed on main since: the page was drawn from what is
        applied, so a change merged but not applied yet would be undone by this one."""
        with self._bot() as c:
            blob = self._blob(c, path, self.base)
            if applied:
                then = self._blob(c, path, applied)
                if then != blob:
                    raise act.Refused(f"{path} has changed on {self.base} since Argo CD last applied it: wait for it to "
                                      "apply, then open this page again")
            before = self._text(c, path, self.base) if blob else ""
        after = before
        try:
            for p, v in edits:
                after = ve.set_path(after, list(p), v)
        except ve.EditRefused as e:
            raise act.Refused(f"{path}: {e}") from e
        if after == before:
            raise act.Refused(f"{self.base} already says this; there is nothing to change")
        return {"path": path, "before": before, "after": after, "blob": blob}

    def open_change(self, path: str, edits: list, title: str, summary: str, by: str, slug: str,
                    applied: str = "", requested: str = "") -> dict:
        """One commit on a new branch (as the change bot) that sets each (key path, value) in the one values file,
        leaving the rest of the file alone, and a change for it that waits for an approval. The branch is named for
        the result, so asking twice while it is open opens nothing new (the answer names the one already open), and
        with a suffix of its own, so the same result can be asked for again once that one is merged or closed."""
        plan = self.plan_change(path, edits, applied)
        digest = hashlib.sha256(path.encode() + b"\0" + plan["after"].encode()).hexdigest()
        stem = f"tockmox/console-{slug}-{digest[:12]}"
        branch = f"{stem}-{secrets.token_hex(4)}"         # its own name each time: a branch outlives its change
        with self._bot() as c:
            r = self._get(c, f"/repos/{self.repo}/pulls", state="open", limit=LIST_MAX)
            if r.status_code >= 300:
                raise self._refuse(r, "the list of changes")
            same = _open_as(r.json() or [], stem)
            if same:
                return {"ref": [f"#{same.get('number')}"], "number": same.get("number"), "existing": True,
                        "detail": f"already open as #{same.get('number')}; nothing new was opened"}
            op = {"operation": "update", "sha": plan["blob"]} if plan["blob"] else {"operation": "create"}
            op.update(path=path, content=base64.b64encode(plan["after"].encode("utf-8")).decode())
            msg = f"{title}\n\n{summary}\n\nAsked for in the Tockmox console by {by}.\n\n{trailers(requested)}\n"
            try:
                r = c.post(f"/repos/{self.repo}/contents", json={"branch": self.base, "new_branch": branch,
                                                                  "message": msg, "files": [op]})
                if r.status_code == 422 and "exist" in r.text.lower():
                    raise act.Refused(f"the branch {branch} is already in the forge with no open change: delete it "
                                      "there, or reopen its change")
                if r.status_code >= 300:
                    raise self._refuse(r, "the change's commit")
                made = str(((r.json() or {}).get("commit") or {}).get("sha", ""))
                r = c.post(f"/repos/{self.repo}/pulls", json={
                    "base": self.base, "head": branch, "title": title[:200],
                    "body": f"{summary}\n\nAsked for in the Tockmox console by {by}. It changes only {path}, and in "
                            f"it only what this page set; the rest of the file is as it was.\n\n{trailers(requested)}"})
            except httpx.HTTPError as e:
                raise act.Refused("the forge did not answer; the change may be half made (look for its branch)") from e
            if r.status_code >= 300:
                raise self._refuse(r, "opening the change")
            new = r.json() or {}
        return {"ref": [f"#{new.get('number')}"], "number": new.get("number"), "commit": made, "branch": branch,
                "author": _login(new),
                "detail": f"opened as #{new.get('number')}, waiting for an approval"}

    def _blob(self, c, path: str, ref: str) -> str:
        """The blob sha of path at ref, or "" when it is absent there."""
        r = self._get(c, f"/repos/{self.repo}/contents/{path}", ref=ref)
        if r.status_code == 404:
            return ""
        if r.status_code >= 300:
            raise self._refuse(r, f"reading {path}")
        j = r.json()
        if not isinstance(j, dict) or j.get("type") != "file":
            raise act.Refused(f"{path} is not a plain file; revert it by hand")
        return str(j.get("sha", ""))

    def _content(self, c, path: str, ref: str) -> str:
        r = self._get(c, f"/repos/{self.repo}/contents/{path}", ref=ref)
        if r.status_code >= 300:
            raise self._refuse(r, f"reading {path} before the change")
        j = r.json() or {}
        if j.get("type") != "file" or j.get("encoding") != "base64":
            raise act.Refused(f"{path} is not a plain file; revert it by hand")
        raw = base64.b64decode(str(j.get("content", "")))
        return base64.b64encode(raw).decode()
