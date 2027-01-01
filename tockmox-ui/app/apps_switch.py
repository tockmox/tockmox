# SPDX-License-Identifier: Apache-2.0
"""The on/off switch of each application, as Platform > Settings shows it and as a Save writes it.

The switch is apps.<app>.enabled in the site's global.yaml. Where that is not set, the chart reads the older key,
<app>.enabled, from the application's own file (apps/<app>.yaml in the site repository, the Application's helm
valuesObject). The page shows the state of what is there: the switch, and the application's sync and health as Argo CD
reports them. A read that failed is "cannot tell", with no button: it is never shown as Off.

The Save writes one key, apps.<app>.enabled, through the console's own Save (actions.py, set-app).
"""
from __future__ import annotations

import time

import yaml

from . import applying, apps_catalog
from . import values_edit as ve

# Applications whose chart does not read apps.<app>.enabled yet: they are switched in their own file, so the console
# shows their state and offers no button. Take a name out of this table when its chart reads the new key.
OWN_FILE_ONLY = {"vaultwarden": "Switched in its own file for now."}

OWN_FILE = "apps/{app}.yaml"               # in the site repository: where the older key lives


def key(app: str) -> list[str]:
    return ["apps", app, "enabled"]


def known(app: str) -> bool:
    """Whether this is an application the console lists (a folder with a recipe), and so one it may write a switch for."""
    try:
        return any(a.folder == app for a in apps_catalog.load())
    except ValueError:
        return False


def own_path(app: str) -> str:
    return OWN_FILE.format(app=app)


def old_switch(text: str, app: str):
    """<app>.enabled from the helm valuesObject of the Application in the application's own file, or None."""
    try:
        doc = yaml.safe_load(text) if text.strip() else None
    except yaml.YAMLError:
        raise ValueError("the application's own file is not valid YAML") from None
    if not isinstance(doc, dict):
        return None
    spec = doc.get("spec") if isinstance(doc.get("spec"), dict) else {}
    srcs = spec.get("sources") or ([spec["source"]] if isinstance(spec.get("source"), dict) else [])
    for src in srcs:
        vals = ((src or {}).get("helm") or {}).get("valuesObject") if isinstance(src, dict) else None
        v = ve.get_path(vals if isinstance(vals, dict) else {}, [app, "enabled"])
        if isinstance(v, bool):
            return v
    return None


def switch(global_doc: dict, own_text: str, app: str) -> tuple[bool, str]:
    """(on, where): the new key wins, else the old key in the application's own file, else off (where: "none").
    An application in OWN_FILE_ONLY reads its own file only, because its chart does not read the new key."""
    if app not in OWN_FILE_ONLY:
        new = ve.get_path(global_doc, key(app))
        if isinstance(new, bool):
            return new, "global"
    old = old_switch(own_text, app)
    if old is not None:
        return old, "own file"
    return False, "none"


def state(on: bool, argo: dict | None, since: float | None = None, now: float | None = None) -> tuple[str, str]:
    """(state, reason): Off, Turning on, On or Needs you. argo: the Application's row from Argo CD, or None when it has
    none yet (just switched on, not yet created). since: when the switch was last saved on (the merge), and now: the
    time; turning on for longer than applying.LIMIT_S reads Needs you."""
    st, why = _state(on, argo)
    if st == "Turning on" and since and now and now - since > applying.LIMIT_S:
        return "Needs you", "It has been turning on for more than ten minutes. Look at Status for why."
    return st, why


def _state(on: bool, argo: dict | None) -> tuple[str, str]:
    if not on:
        return "Off", ""
    if argo is None:
        return "Turning on", ""
    sync, health, phase = argo.get("sync"), argo.get("health"), (argo.get("op") or {}).get("phase")
    if phase in ("Failed", "Error"):
        return "Needs you", "The last sync failed. Look at Status for why."
    if health in ("Degraded", "Missing"):
        return "Needs you", f"It is not healthy (Argo CD says {health}). Look at Status for why."
    if sync == "Synced" and health == "Healthy":
        return "On", ""
    return "Turning on", ""


def rows(apps, read: dict | None, argo: list | None, can_save: bool, now: float | None = None) -> list[dict]:
    """One row per application: {"folder", "name", "summary", "state", "reason", "note", "button", "read", "open",
    "sign_in"}. button: "on", "off" or "" (none). open and sign_in: the address and the first sign-in steps, only while
    the application is On. read: the service's answer, {"blob", "apps": {folder: {"on", "where", "open", "since"} or
    {"error"}}}, None when it did not answer (since: when the switch was last saved on, epoch seconds, or 0);
    argo: Argo CD's Applications, None when they could not be read. now: the time (default the clock)."""
    by_name = {a["name"]: a for a in argo or []}
    now = time.time() if now is None else now
    out = []
    for a in apps:
        r = {"folder": a.folder, "name": a.name, "summary": a.summary, "state": "Cannot tell", "reason": "", "note": "",
             "button": "", "read": (read or {}).get("blob", ""), "open": "", "sign_in": ""}
        got = ((read or {}).get("apps") or {}).get(a.folder)
        if not isinstance(got, dict) or not isinstance(got.get("on"), bool) or argo is None:
            r["reason"] = "The site's files or Argo CD could not be read just now."
            out.append(r)
            continue
        since = got.get("since")
        r["state"], r["reason"] = state(got["on"], by_name.get(a.folder), since if isinstance(since, (int, float)) else None, now)
        if r["state"] == "On" and isinstance(got.get("open"), str) and got["open"].startswith(("https://", "http://")):
            r["open"], r["sign_in"] = got["open"], a.sign_in
        if a.folder in OWN_FILE_ONLY:
            r["note"] = OWN_FILE_ONLY[a.folder]
        elif can_save and r["read"]:
            r["button"] = "off" if got["on"] else "on"
        out.append(r)
    return out
