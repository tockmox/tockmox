# SPDX-License-Identifier: Apache-2.0
"""What a saved change is doing until the platform matches it: the row's "Turning on", and the notice "Applying
changes..." that follows the person who saved it from page to page.

The row needs nothing but what the page already reads: the value on the site's main, when the last Save of it was merged,
and what Argo CD reports for the layer that owns it. So it is right for everyone, without JavaScript and after a restart.
The notice is that person's own: a small signed cookie names what they saved and when. A cookie, not this process's
memory, because every capability Save rolls the console itself.

  working   the platform does not match yet
  done      it does: deployed (or gone), in sync and settled
  failed    Argo CD's sync ended in an error after the Save
  slow      LIMIT_S passed and it still does not match

An application that is Degraded does not read as done after turning something on: after LIMIT_S the person is sent to
Status, which can say why."""
from __future__ import annotations

COOKIE = "__Host-tockmox_ui_applying"
DEV_COOKIE = "tockmox_ui_applying"
LIMIT_S = 600                    # after this, "longer than usual", and the switch is offered again
KEEP_S = 3600                    # the notice gives up after this
MOST = 3                         # changes one notice follows at a time

WORKING, DONE, FAILED, SLOW = "working", "done", "failed", "slow"


def state(want: bool, deployed: str, app: dict | None, since: float, now: float) -> str:
    """want: what was saved. deployed: "on", "off" or "unknown" (capabilities.evaluate). app: the owning layer's
    application as ApplicationsSource reads it, None when there is nothing to go by. since: when the change merged."""
    if app is not None and deployed == ("on" if want else "off"):
        steady = ("Healthy", "Suspended") if want else ("Healthy", "Suspended", "Degraded")
        if app.get("sync") == "Synced" and app.get("health") in steady:
            return DONE
    op = (app or {}).get("op") or {}
    if op.get("phase") in ("Failed", "Error") and (op.get("at") or 0) > since:
        return FAILED
    return SLOW if now - since > LIMIT_S else WORKING


def row(r: dict, g: dict | None, now: float, parse_time) -> dict:
    """What a capability's row on Platform > Settings adds: {"applying": "on"|"off"|"", "late": bool}. g: its row from
    the actions service (the value on main and its last Save)."""
    out = {"applying": "", "late": False}
    saved = (g or {}).get("saved") or {}
    value = (g or {}).get("value")
    if not isinstance(value, bool) or (g or {}).get("where") == "managed":
        return out
    if not str(saved.get("title", "")).endswith(" on" if value else " off"):
        return out                                      # the last Save here was not of this value: a hand edit or a revert
    since = parse_time(saved.get("at"))
    if not since:
        return out
    st = state(value, r["deployed"], r.get("app"), since, now)
    if st == WORKING:
        out["applying"] = "on" if value else "off"
    elif r["deployed"] != ("on" if value else "off"):
        out["late"] = True
    return out


def entry(what: dict, at: float) -> dict:
    """One thing the notice follows, small enough for a cookie. what: actions.turning()."""
    return {"k": what["kind"], "id": what["id"], "n": what["name"], "on": bool(what["on"]), "at": int(at)}


def add(entries: list, new: dict) -> list:
    """The newest Save of a thing replaces an earlier one of it."""
    return ([new] + [e for e in entries if (e.get("k"), e.get("id")) != (new["k"], new["id"])])[:MOST]


def words(e: dict, st: str) -> str:
    word, name = "on" if e["on"] else "off", e["n"]
    return {WORKING: f"{name} is turning {word}.", DONE: f"{name} is {word}.",
            FAILED: f"{name} did not turn {word}. Argo CD could not apply the change.",
            SLOW: f"{name} is taking longer than usual to turn {word}."}[st]
