# SPDX-License-Identifier: Apache-2.0
"""Platform > Settings: the settings catalog, and the rows the page draws from it.

The catalog (settings_catalog.yaml, beside this file) is every key the console may change. It is a file in the image,
so only a release widens it; an agent cannot. A Save of a key outside it, or of a value in its `never`, is refused
before anything is written (saveable), in the actions service as well as on the page.

What a value may be is the layer's own values.schema.json's to say. settings_schema.json, beside this file, holds the
type, bounds and default of each key, written from the layer schemas and values by tools/check-settings-catalog.py
--write; the same tool fails the build when they differ, so the image validates as the release it ships with does.

Where a value comes from is the actions service's to read (it holds the change bot's token; this UI holds no forge
credential): the file every layer reads on the site's main, a layer's own file that also sets the key (Managed in
git: that layer reads its own file last, so the console does not save it), the open changes that touch the key, and
the last change applied to it. On a site whose forge is not the built-in one the change kinds are off, and the page is
drawn read-only from what the AI layer resolved (config capabilities)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import actions as act

CATALOG_FILE = Path(__file__).with_name("settings_catalog.yaml")
SCHEMA_FILE = Path(__file__).with_name("settings_schema.json")
REQUIRED = ("key", "file", "layers", "page", "section", "label", "says", "effect", "risk", "since")
OPTIONAL = ("never", "needs")
KEY = re.compile(r"[A-Za-z][A-Za-z0-9]*(\.[A-Za-z][A-Za-z0-9]*){1,7}")
RISKS = ("low", "medium")
PAGES = {"capabilities": "/capabilities", "settings": ""}   # where a key is shown in place; settings: only here
RELEASE = re.compile(r"\d+\.\d+\.\d+")


@dataclass(frozen=True)
class Entry:
    key: str
    file: str
    layers: tuple
    page: str
    section: str
    label: str
    says: str
    effect: str
    risk: str
    since: str
    never: tuple = ()
    needs: tuple = ()

    @property
    def path(self) -> list[str]:
        return self.key.split(".")

    @property
    def capability(self) -> str:
        """The capability a capabilities.<name>.enabled key switches, or ""."""
        p = self.path
        return p[1] if len(p) == 3 and p[0] == "capabilities" and p[2] == "enabled" else ""


def load(path=CATALOG_FILE) -> tuple[Entry, ...]:
    """The catalog, validated: a malformed file stops the process with the reason, like every config block."""
    raw = yaml.safe_load(Path(path).read_text())
    if not isinstance(raw, list) or not raw:
        raise ValueError(f"{path}: the settings catalog is a list of entries")
    out, seen = [], set()
    for i, e in enumerate(raw):
        where = f"{path}: entry {i + 1}"
        if not isinstance(e, dict):
            raise ValueError(f"{where} is not a mapping")
        missing = [k for k in REQUIRED if k not in e]
        if missing:
            raise ValueError(f"{where} is missing {', '.join(missing)}")
        unknown = sorted(set(e) - set(REQUIRED) - set(OPTIONAL))
        if unknown:
            raise ValueError(f"{where} has unknown field(s) {', '.join(unknown)}")
        key = e["key"]
        if not isinstance(key, str) or not KEY.fullmatch(key):
            raise ValueError(f"{where}: key {key!r} is not a dotted path of plain names")
        if key in seen:
            raise ValueError(f"{where}: {key} is in the catalog twice")
        seen.add(key)
        if e["file"] not in act.VALUES_FILES:
            raise ValueError(f"{where}: file {e['file']!r} is not one of {sorted(act.VALUES_FILES)}")
        if e["risk"] not in RISKS:
            raise ValueError(f"{where}: risk {e['risk']!r} is not one of {RISKS}")
        if e["page"] not in PAGES:
            raise ValueError(f"{where}: page {e['page']!r} is not one of {sorted(PAGES)}")
        if not RELEASE.fullmatch(str(e["since"])):
            raise ValueError(f"{where}: since {e['since']!r} is not a release")
        for f in ("section", "label", "says", "effect"):
            if not isinstance(e[f], str) or not e[f].strip() or len(e[f]) > 300 or "\n" in e[f].strip():
                raise ValueError(f"{where}: {f} is one line of at most 300 characters")
        layers, never, needs = e["layers"], e.get("never") or [], e.get("needs") or []
        if not isinstance(layers, list) or not layers or not all(isinstance(x, str) for x in layers):
            raise ValueError(f"{where}: layers is a list of layer names, or [all]")
        if not isinstance(never, list) or not isinstance(needs, list) or not all(isinstance(x, str) for x in needs):
            raise ValueError(f"{where}: never is a list of values and needs a list of keys")
        out.append(Entry(key=key, file=e["file"], layers=tuple(layers), page=e["page"], section=e["section"],
                         label=e["label"], says=e["says"], effect=e["effect"], risk=e["risk"], since=str(e["since"]),
                         never=tuple(never), needs=tuple(needs)))
    return tuple(out)


CATALOG = load()
SCHEMA = json.loads(SCHEMA_FILE.read_text())


def entry(key: str) -> Entry | None:
    return next((e for e in CATALOG if e.key == key), None)


def saveable(key: str, value) -> Entry:
    """The catalog entry, or Refused: a key outside the catalog, a value its layer's schema does not take, or a value
    in its never. Runs before anything is written."""
    e = entry(key)
    if e is None:
        raise act.Refused(f"{key} is not one the console changes; change it in the site repository")
    why = problem(SCHEMA.get(key) or {}, value)
    if why:
        raise act.Refused(f"{key} {why}")
    if any(value is n or (type(value) is type(n) and value == n) for n in e.never):
        raise act.Refused(f"{key} is never set to {str(value).lower()} from the console")
    return e


def problem(schema: dict, value) -> str:
    """"" when value is one the layer's schema takes, else why not, as words that follow the key. A schema this does
    not know refuses everything."""
    t = schema.get("type")
    if t == "boolean":
        return "" if isinstance(value, bool) else "is set to true or false from the console"
    if t == "enum":
        ok = any(type(value) is type(x) and value == x for x in schema["enum"])
        return "" if ok else f"is one of {', '.join(str(x) or 'empty' for x in schema['enum'])}"
    if t == "integer":
        lo, hi = schema["minimum"], schema["maximum"]
        ok = isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi
        return "" if ok else f"is a whole number from {lo} to {hi}"
    if t == "string":
        n = schema["maxLength"]
        if not isinstance(value, str) or len(value) > n or any(ord(c) < 32 or ord(c) == 127 for c in value):
            return f"is one line of at most {n} characters"
        if schema.get("pattern") and not re.search(schema["pattern"], value):
            return "is not in the form its layer takes"
        return ""
    return "has no schema the console can check a value against"


def read_value(key: str, text: str):
    """The value a form or a link names, in the key's own type; text that is not one is passed on for saveable to
    refuse in words."""
    t = (SCHEMA.get(key) or {}).get("type")
    if t == "boolean" and text in ("true", "false"):
        return text == "true"
    if t == "integer" and re.fullmatch(r"-?[0-9]{1,18}", text):
        return int(text)
    return text


def phrase(label: str, value) -> tuple[str, str]:
    """("Turn X on", "turning X on") or ("Set X to v", "setting X to v"): the change's title, and the same in a
    sentence. settings_state finds a key's last Save by this title."""
    if isinstance(value, bool):
        w = "on" if value else "off"
        return f"Turn {label} {w}", f"turning {label} {w}"
    return f"Set {label} to {value}", f"setting {label} to {value}"


def titled(label: str, title: str) -> bool:
    """Whether a change's title is one phrase() writes for this label."""
    return title in (f"Turn {label} on", f"Turn {label} off") or title.startswith(f"Set {label} to ")


def effective(e: Entry, docs: dict, path: str, shared: str):
    """(value, the file that sets it or ""): the layer's own file first, then the file every layer reads, then the
    chart's default, which is the order Argo CD gives the layer."""
    for f in dict.fromkeys((path, shared)):
        cur = docs.get(f)
        for k in e.path:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if isinstance(cur, (bool, int, str)):
            return cur, f
    return (SCHEMA.get(e.key) or {}).get("default"), ""


def rows(state: dict | None, configured: dict, can_save: bool) -> list[dict]:
    """One section per catalog section, in catalog order: [{"name", "rows": [...]}]. state: the service's
    /v1/changes/settings rows (None on a site where the change kinds are off, or when it did not answer): each row's
    value and where it was set. configured: what the AI layer resolved for the capabilities, used when state is None.
    A row has a switch only when Save is possible here, the key is not managed in a layer's own file, no open change
    touches it, and the switch's value is not in its never."""
    out: dict[str, list] = {}
    for e in CATALOG:
        s = (state or {}).get(e.key) if state is not None else None
        if s is not None:
            value, where, file = s.get("value"), s.get("where", "default"), s.get("file", "")
            managed, proposals, saved = list(s.get("managed") or []), list(s.get("proposals") or []), s.get("saved")
            if where == "default" and value is None:        # no file sets it: what the chart does, not "not stated"
                value = configured.get(e.capability) if e.capability else None
                if value is None:
                    value = (SCHEMA.get(e.key) or {}).get("default")
        else:
            value = configured.get(e.capability) if e.capability else None
            where, file, managed, proposals, saved = "resolved", "", [], [], None
        nxt = (not value) if isinstance(value, bool) else True
        needs = list((s or {}).get("needs") or [])
        schema = SCHEMA.get(e.key) or {}
        can = can_save and where not in ("managed", "absent") and not proposals and not needs
        switch = can and schema.get("type") == "boolean" and nxt not in e.never
        choose = can and schema.get("type") != "boolean"
        out.setdefault(e.section, []).append({
            "key": e.key, "label": e.label, "says": e.says, "effect": e.effect, "page": PAGES[e.page],
            "capability": e.capability, "value": value, "where": where, "file": file, "managed": managed,
            "proposals": proposals, "saved": saved, "next": nxt, "switch": switch, "choose": choose, "schema": schema,
            "needs": needs})
    return [{"name": k, "rows": v} for k, v in out.items()]
