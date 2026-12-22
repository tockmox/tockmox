#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The console's settings catalog stays within what the console may change.

    python3 tools/check-settings-catalog.py              the gate, on tockmox-ui/app/settings_catalog.yaml
    python3 tools/check-settings-catalog.py --selftest   prove each assertion goes red on a planted entry, then green
    python3 tools/check-settings-catalog.py --catalog F  the gate on another catalog file
    python3 tools/check-settings-catalog.py --write      write settings_schema.json from the layer schemas and values

WHY. Platform > Settings lets a signed-in administrator change a key and Save, and the Save is the approval
(docs/administration/site-forge.md, "Changing a setting from the console"). The catalog is the list of keys that may
be saved that way. A key that drifts into it unnoticed becomes a value anyone in the admin group can change with one
click, so the rules a key must meet are checked here, against the layer schemas in this tree, on every build:

  1. TIER. The key's top-level key carries x-tockmox-stability stable or provisional in every layer schema that
     defines it (charts/*/values.schema.json, addons/*/chart/values.schema.json). Experimental keys stay git-only.
  2. RESOLVES. The whole dotted key resolves in at least one layer schema (the layers the entry names, or every
     layer for [all]), and in every schema whose top level has it.
  3. TYPE. The key's schema is one the console can validate a value against: a boolean (null allowed beside it),
     an enum, an integer with a minimum and a maximum, or a string with a maxLength of at most 200. No objects,
     no lists.
  4. NO CREDENTIAL. No segment of the key reads like a credential (password, secret, token, credential, apikey,
     privatekey). Secrets stay with Sealed Secrets.

  5. NEEDS. Every key an entry needs is itself in the catalog, and a boolean.
  6. EXTRACT. tockmox-ui/app/settings_schema.json, which the console validates against (the image holds no chart), is
     what --write makes from the layer schemas and values.yaml in this tree.

What it does not check: rules 4 and 5 of the catalog (no other page owns the key; changing it cannot lock out the
person who would revert it). Those are a reviewer's, and the catalog file says so at its top.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "tockmox-ui" / "app" / "settings_catalog.yaml"
TIERS_OK = ("stable", "provisional")
CREDENTIAL = re.compile(r"(?i)(password|passwd|secret|token|credential|api_?key|private_?key)")
STRING_MAX = 200
EXTRACT = CATALOG.with_name("settings_schema.json")


def schemas(root: Path) -> dict[str, dict]:
    """layer name -> its values schema: charts/tockmox-<layer> as <layer>, an add-on as addon:<name>."""
    out = {}
    for p in sorted((root / "charts").glob("*/values.schema.json")):
        out[p.parent.name.removeprefix("tockmox-")] = json.loads(p.read_text())
    for p in sorted((root / "addons").glob("*/chart/values.schema.json")):
        out[f"addon:{p.parent.parent.name}"] = json.loads(p.read_text())
    return out


def _deref(node: dict, top: dict) -> dict:
    seen = 0
    while isinstance(node, dict) and "$ref" in node and seen < 10:
        ref = str(node["$ref"])
        if not ref.startswith("#/"):
            return {}
        cur = top
        for part in ref[2:].split("/"):
            cur = cur.get(part, {}) if isinstance(cur, dict) else {}
        node, seen = cur, seen + 1
    return node if isinstance(node, dict) else {}


def resolve(schema: dict, path: list[str]) -> dict | None:
    node = schema
    for k in path:
        node = _deref(node, schema)
        props = node.get("properties") if isinstance(node, dict) else None
        if not isinstance(props, dict) or k not in props:
            return None
        node = props[k]
    return _deref(node, schema)


def type_ok(node: dict) -> str:
    """"" when the console can validate a value against node, else why not."""
    t = node.get("type")
    types = set(t) if isinstance(t, list) else {t} if t else set()
    if "enum" in node and isinstance(node["enum"], list) and node["enum"]:
        return ""
    if types and types <= {"boolean", "null"} and "boolean" in types:
        return ""
    if types and types <= {"integer", "null"} and "integer" in types:
        return "" if "minimum" in node and "maximum" in node else "an integer with no minimum and maximum"
    if types and types <= {"string", "null"} and "string" in types:
        m = node.get("maxLength")
        return "" if isinstance(m, int) and m <= STRING_MAX else f"a string with no maxLength of at most {STRING_MAX}"
    return f"of type {sorted(x for x in types if x) or 'unstated'}"


def check(catalog: Path, root: Path = ROOT) -> list[str]:
    errs = []
    try:
        entries = yaml.safe_load(catalog.read_text())
    except (OSError, yaml.YAMLError) as e:
        return [f"{catalog}: cannot be read ({e})"]
    if not isinstance(entries, list) or not entries:
        return [f"{catalog}: not a list of entries"]
    layers = schemas(root)
    for i, e in enumerate(entries):
        key = str((e or {}).get("key", "")) if isinstance(e, dict) else ""
        where = f"entry {i + 1} ({key or 'no key'})"
        if not key:
            errs.append(f"{where}: no key")
            continue
        path = key.split(".")
        bad = [p for p in path if CREDENTIAL.search(p)]
        if bad:
            errs.append(f"{where}: {'.'.join(bad)} reads like a credential; secrets stay with Sealed Secrets, "
                        "never in the catalog")
        want = [str(x) for x in (e.get("layers") or [])]
        names = sorted(layers) if want in ([], ["all"]) else want
        unknown = [n for n in names if n not in layers]
        if unknown:
            errs.append(f"{where}: layer(s) {', '.join(unknown)} not in {sorted(layers)}")
        have = [n for n in names if n in layers and path[0] in (layers[n].get("properties") or {})]
        if not have:
            errs.append(f"{where}: {path[0]} is not in the top level of any layer schema it names")
            continue
        for n in have:
            top = layers[n]["properties"][path[0]]
            tier = top.get("x-tockmox-stability") if isinstance(top, dict) else None
            if tier not in TIERS_OK:
                errs.append(f"{where}: {path[0]} is {tier or 'untiered'} in the {n} schema; only stable or "
                            "provisional keys are in the catalog (experimental keys stay git-only)")
            node = resolve(layers[n], path)
            if node is None:
                errs.append(f"{where}: {key} is not in the {n} schema")
                continue
            why = type_ok(node)
            if why:
                errs.append(f"{where}: {key} is {why} in the {n} schema; the console saves only a boolean, an enum, "
                            "a bounded integer or a short bounded string (type)")
        for k in e.get("needs") or []:
            n = next((x for x in entries if isinstance(x, dict) and x.get("key") == k), None)
            if n is None or not str(k).endswith(".enabled"):
                errs.append(f"{where}: it needs {k}, which is not an on or off key of the catalog (needs)")
    return errs


def extract(catalog: Path, root: Path = ROOT) -> str:
    """settings_schema.json's text: each key's type, bounds and default, from the layers its entry names. Only for a
    catalog check() passed. A key its layers disagree on stops here: the console could not say which one is right."""
    layers, out = schemas(root), {}
    for e in yaml.safe_load(catalog.read_text()):
        path = e["key"].split(".")
        names = [n for n in (sorted(layers) if e["layers"] == ["all"] else e["layers"])
                 if path[0] in layers[n].get("properties", {})]
        seen = []
        for n in names:
            node = resolve(layers[n], path)
            types = set(node["type"]) if isinstance(node.get("type"), list) else {node.get("type")}
            if node.get("enum"):
                d = {"type": "enum", "enum": [x for x in node["enum"] if x is not None]}
            elif "boolean" in types:
                d = {"type": "boolean"}
            elif "integer" in types:
                d = {"type": "integer", "minimum": node["minimum"], "maximum": node["maximum"]}
            else:
                d = {"type": "string", "maxLength": node["maxLength"]}
                if node.get("pattern"):
                    d["pattern"] = node["pattern"]
            f = root / ("charts/tockmox-" + n if not n.startswith("addon:") else f"addons/{n[6:]}/chart") / "values.yaml"
            cur = yaml.safe_load(f.read_text()) if f.exists() else {}
            for k in path:
                cur = cur.get(k) if isinstance(cur, dict) else None
            seen.append((d, cur))
        if any(d != seen[0][0] for d, _ in seen):
            raise ValueError(f"{e['key']}: its layers' schemas differ")
        defaults = {json.dumps(c) for _, c in seen if c is not None}
        if len(defaults) > 1:
            raise ValueError(f"{e['key']}: its layers' defaults differ ({', '.join(sorted(defaults))})")
        out[e["key"]] = dict(seen[0][0], default=json.loads(defaults.pop()) if defaults else None)
    return json.dumps(out, indent=2) + "\n"


def stale(catalog: Path, held: Path, root: Path = ROOT) -> list[str]:
    try:
        want = extract(catalog, root)
    except ValueError as e:
        return [str(e)]
    if held.exists() and held.read_text() == want:
        return []
    return [f"{held.name} is not what the layer schemas and values say now (extract); run "
            "python3 tools/check-settings-catalog.py --write"]


# The selftest brings its own layer schema, so it proves the rules and not where a shipped key stands today: a real
# key's tier moves between releases, and a case that borrowed one would stop going red the day it did.
def _fixture(tier: str) -> dict:
    def switch(**more):
        return {"type": "object", "properties": {"enabled": {"type": ["boolean", "null"]}, **more}}
    return {"type": "object", "properties": {
        "settled": {"x-tockmox-stability": "stable", **switch(tokenFile={"type": "string", "maxLength": 100})},
        "trial": {"x-tockmox-stability": tier, **switch()}}}


GOOD = {"key": "settled.enabled", "file": "global", "layers": ["all"], "page": "capabilities",
        "section": "Capabilities", "label": "Settled", "says": "s", "effect": "e", "risk": "low", "since": "0.9.0"}
TRIAL = dict(GOOD, key="trial.enabled", layers=["fixture"])
PLANTED = [
    ("an experimental key", TRIAL, "trial is experimental in the fixture schema"),
    ("a key its layer's schema does not have", dict(GOOD, key="settled.colour"), "not in the fixture schema"),
    ("an object, not a value", dict(GOOD, key="settled"), "(type)"),
    ("a name that reads like a credential", dict(GOOD, key="settled.tokenFile"), "credential"),
    ("a need the catalog does not have", dict(GOOD, needs=["settled.other.enabled"]), "(needs)"),
]


def selftest() -> int:
    """Every planted entry differs from a passing one in the one thing its rule refuses, so each must give exactly
    one finding, and that rule's."""
    fails = 0
    with tempfile.TemporaryDirectory() as d:
        root, cat = Path(d), Path(d) / "catalog.yaml"
        schema = root / "charts" / "tockmox-fixture" / "values.schema.json"
        schema.parent.mkdir(parents=True)

        def run(what: str, entries: list, want: str = "", tier: str = "experimental") -> int:
            schema.write_text(json.dumps(_fixture(tier)))
            cat.write_text(yaml.safe_dump(entries))
            errs = check(cat, root)
            ok = (len(errs) == 1 and want in errs[0]) if want else not errs
            print(f"{'ok  ' if ok else 'FAIL'} {what}: {'; '.join(errs) or 'no finding'}")
            return 0 if ok else 1

        fails += run("green on a stable boolean key", [GOOD])
        for what, entry, want in PLANTED:
            fails += run(f"red on {what}", [GOOD, entry], want)
        fails += run("green on that same experimental key once its tier is provisional", [GOOD, TRIAL], tier="provisional")
        fails += run("green again on the revert", [GOOD])
        held = root / "settings_schema.json"
        held.write_text(extract(cat, root))
        fresh = stale(cat, held, root)
        (schema.parent / "values.yaml").write_text("settled: {enabled: true}\n")
        moved = stale(cat, held, root)
        ok = not fresh and len(moved) == 1 and "(extract)" in moved[0]
        print(f"{'ok  ' if ok else 'FAIL'} red on a chart default that moved under the extract: "
              f"{'; '.join(moved) or 'no finding'}")
        fails += 0 if ok else 1
    print("check-settings-catalog --selftest: " + ("FAILED" if fails else "every assertion goes red, then green"))
    return 1 if fails else 0


def main(argv: list[str]) -> int:
    if "--selftest" in argv:
        return selftest()
    cat = Path(argv[argv.index("--catalog") + 1]) if "--catalog" in argv else CATALOG
    errs = check(cat)
    if not errs and "--write" in argv:
        EXTRACT.write_text(extract(cat))
    if not errs and cat == CATALOG:
        errs = stale(cat, EXTRACT)
    for e in errs:
        print(f"check-settings-catalog: {e}")
    if errs:
        print(f"check-settings-catalog: FAILED ({len(errs)} finding(s)) in {cat}")
        return 1
    n = len(yaml.safe_load(cat.read_text()))
    print(f"check-settings-catalog: {n} key(s), each a stable or provisional value the console can validate")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
