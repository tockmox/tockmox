# SPDX-License-Identifier: Apache-2.0
"""The console's sections, each section's rail, the health pill and "Help for this page".

specs/tockmox-ui/SPEC.md, sections 2 and 3 (Tockmox planning repo): four sections in the top bar
(Home, Status, AI, Platform), a left rail for the pages inside a section, and utilities on the right.
URLs did not move; a section is a grouping of the routes that already exist, so every bookmark keeps
working. Pure functions, no I/O: the templates call them with what the route already read."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Item:
    label: str
    href: str
    prefixes: tuple[str, ...] = ()   # paths that light this item up; the longest matching prefix wins
    count: int | None = None
    state: str | None = None         # a warning the rail shows on the item (a capability that disagrees)
    marker: str | None = None        # one word (SPEC section 10, registry.py): Private, Preview or Experimental

    def matches(self, path: str) -> int:
        """Length of the longest prefix of `path` this item claims, 0 for none. Exact href counts too."""
        best = len(self.href) if path == self.href else 0
        for p in self.prefixes:
            if path == p or (p.endswith("/") and path.startswith(p)) or path.startswith(p + "/"):
                best = max(best, len(p))
        return best


@dataclass(frozen=True)
class Group:
    heading: str
    items: tuple[Item, ...] = field(default_factory=tuple)


def section_of(path: str, contributed: dict | None = None) -> str | None:
    """Which top-bar section a path belongs to; None for pages outside every section (About, Recovery).
    `contributed` maps a feature id to where its pages sit (feature_pages.py): "f:<id>" for a section of its
    own, or "ai" / "platform" for a rail contribution."""
    if path.startswith("/f/"):
        fid = path[3:].split("/", 1)[0]
        return (contributed or {}).get(fid)
    if path == "/":
        return "home"
    if path == "/status" or path.startswith("/status/"):
        return "status"
    if path.startswith(("/models", "/nodes")):
        return "ai"
    if path.startswith(("/platform", "/capabilities", "/upgrade", "/version", "/tabs/")):
        return "platform"
    return None


def platform_home(platform_on: bool) -> str:
    """Where the Platform section opens: the operations overview when Platform Management is on,
    else Settings, the page every install has."""
    return "/platform" if platform_on else "/platform/settings"


def sections(is_admin: bool, platform_on: bool, user_tabs=(), contributed_sections=(), rail_prefixes=None,
             tab_markers=None) -> list[Item]:
    """The top bar. Admins get the four sections; everyone else gets Home plus any first-party feature a
    non-admin may open (absent, not locked: a section a user cannot open is not shown). A feature that adds a
    section of its own (at most two, checked at start-up) follows Platform; `contributed_sections` is
    (label, first page href, feature id, marker) for the ones this user may open. `rail_prefixes` adds the
    paths of pages features put in the AI or Platform rail, so that section lights up on them."""
    rp = rail_prefixes or {}
    out = [Item("Home", "/")]
    if is_admin:
        out += [Item("Status", "/status", ("/status",)),
                Item("AI", "/models", ("/models", "/nodes") + tuple(rp.get("ai", ()))),
                Item("Platform", platform_home(platform_on),
                     ("/platform", "/capabilities", "/upgrade", "/version", "/tabs") + tuple(rp.get("platform", ())))]
    else:
        tm = tab_markers or {}
        out += [Item(t.name, f"/tabs/{t.id}", marker=tm.get(t.id)) for t in user_tabs if not getattr(t, "admin_only", True)]
    out += [Item(label, href, (f"/f/{fid}",), marker=marker) for label, href, fid, marker in contributed_sections]
    return out


def current(items, path: str):
    """The item a path belongs to: the one claiming the longest prefix, or None."""
    best, score = None, 0
    for it in items:
        m = it.matches(path)
        if m > score:
            best, score = it, m
    return best


def rail(section: str | None, is_admin: bool, platform_on: bool, admin_tabs=(), inbox_count: int | None = None,
         capabilities_state: str | None = None, activity: bool = False, identity: bool = False, changes: bool = False,
         contributed: dict | None = None, tab_markers=None, operations_marker: str | None = None) -> list[Group]:
    """The page list on the left of a section, or [] when the section has one page (Home, Status).
    `contributed` maps a section key to the Groups features add to it (feature_pages.py): a feature's own
    section ("f:<id>") is only its group; "ai" and "platform" get theirs after the built-in groups. `tab_markers`
    and `operations_marker` put a feature's word (Experimental, say) on the pages it adds to the Platform rail."""
    extra = list((contributed or {}).get(section, ()))
    if section and section.startswith("f:"):
        return extra
    if not is_admin:
        return []
    if section == "ai":
        return [
            Group("Models", (
                Item("Models", "/models", ("/models/a/", "/models/c/", "/models/v/", "/models/m/", "/models/compare",
                                           "/models/evaluate", "/models/promote", "/models/promote-hosted",
                                           "/models/propose", "/models/recommend")),
                Item("Inbox", "/models/inbox", count=inbox_count),
                Item("Budget", "/models/budget"),
                Item("Profiles", "/models/profiles"),
            )),
            Group("Hardware", (Item("Inference nodes", "/nodes", ("/nodes",)),)),
        ] + extra
    if section == "platform":
        groups = []
        if platform_on:
            om = operations_marker
            groups.append(Group("Operations", (
                Item("Overview", "/platform", ("/platform/agents/",), marker=om),
                Item("Cases", "/platform/cases", ("/platform/cases/",), marker=om),
                Item("Organization", "/platform/organization", marker=om),
                Item("Schedule", "/platform/schedule", marker=om),
                Item("Specialists", "/platform/specialists", marker=om),
            )))
        # What an admin sets comes first, then who may sign in, then the release, then the record of what changed.
        conf = [Item("Settings", "/platform/settings", ("/capabilities",), state=capabilities_state)]     # on every install
        if identity:                    # recovery links and user-group membership
            conf.append(Item("Identity", "/platform/identity"))
        conf.append(Item("Updates", "/platform/updates", ("/upgrade", "/version")))
        if changes:                     # the site's waiting changes: approve, decline, revert; and its history
            conf.append(Item("Changes", "/platform/changes"))
            conf.append(Item("Site history", "/platform/history"))
        if activity:                    # what was done from the console
            conf.append(Item("Activity", "/platform/activity"))
        conf += [Item(t.name, f"/tabs/{t.id}", marker=(tab_markers or {}).get(t.id)) for t in admin_tabs]
        groups.append(Group("Configuration", tuple(conf)))
        return groups + extra
    return []


def rail_current(groups, path: str):
    return current([i for g in groups for i in g.items], path)


# ------------------------------------------------------------ the health pill

def health(verdict: str, problem_rows: list[dict]) -> dict:
    """The pill on every admin page: the worst state and the counts, in words (the accessible name too).
    Counts are rows today; they will become parts (four signals about one backup count once)."""
    crit = sum(1 for p in problem_rows if p.get("state") == "critical")
    warn = sum(1 for p in problem_rows if p.get("state") == "warning")
    unk = sum(1 for p in problem_rows if p.get("state") == "unknown")
    parts = []
    if crit:
        parts.append(f"{crit} problem" + ("" if crit == 1 else "s"))
    if warn:
        parts.append(f"{warn} warning" + ("" if warn == 1 else "s"))
    if unk:
        parts.append(f"{unk} unknown")
    if not parts:
        # No row to count: say what the verdict says, so the words never contradict the colour (review).
        parts = [{"ok": "All healthy", "warning": "Warning", "critical": "Problem"}.get(verdict, "Status unknown")]
    return {"state": verdict, "parts": parts, "label": ", ".join(parts) + ". Open Status."}


# ------------------------------------------------------------ Help for this page

# Route prefix -> docs page (relative to docs/). Drafted by a local model (local-medium on the M5) from the
# route list and the docs index, then corrected by review (5 of 24 entries). A route with no entry hides
# the menu item rather than linking to the docs home. tests/test_shell.py proves every target exists.
HELP_MAP: dict[str, str] = {
    "/": "administration/tockmox-ui.md",
    "/status": "administration/tockmox-ui.md",
    "/models": "administration/model-lifecycle.md",
    "/nodes": "administration/inference-nodes.md",
    "/platform/settings": "administration/capabilities.md",
    "/platform": "administration/platform-management.md",
    "/platform/organization": "administration/platform-management.md",
    "/platform/updates": "deployment/upgrade.md",
    "/platform/activity": "administration/tockmox-ui.md",
    "/platform/identity": "administration/identity.md",
    "/platform/changes": "administration/site-forge.md",
    "/platform/history": "administration/site-forge-recovery.md",
    "/actions": "administration/tockmox-ui.md",
    "/upgrade": "deployment/upgrade.md",
    "/tabs/posture": "administration/posture-probe.md",
    "/about": "administration/tockmox-ui.md",
    "/f/": "administration/feature-pages.md",
    "/recovery": "operations/troubleshooting.md",
}


def help_for(path: str, extra: dict | None = None) -> str | None:
    """The docs page for a path: the longest matching prefix in HELP_MAP, or None. `extra` adds the help pages
    features name for their own pages ({"/f/<id>/": page}); being longer, a feature's own prefix wins over "/f/"."""
    table = dict(HELP_MAP, **(extra or {}))
    if path in table:
        return table[path]
    best, score = None, 0
    for p, doc in table.items():
        if p != "/" and path.startswith(p.rstrip("/") + "/") and len(p) > score:
            best, score = doc, len(p)
    return best


def docs_href(docs_url: str, docs_repo_link: str, page: str) -> str:
    """A docs page on the site's own docs server when it has one (docs-site/mkdocs.yml sets
    use_directory_urls: false, so a page is <dir>/<name>.html), else on the source repository at the
    running release. `page` may end in a section: administration/site-forge.md#who-can-approve-a-change."""
    if docs_url:
        path, hash_, section = page.partition("#")
        return docs_url.rstrip("/") + "/" + path[:-3] + ".html" + hash_ + section
    return docs_repo_link.rstrip("/") + "/" + page
