#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Write the /platform catalog's specialists field from the specialist roles file.

  python3 tools/gen-platform-specialists.py ROLES.yaml [CATALOG.yaml]          rewrite the catalog in place
  python3 tools/gen-platform-specialists.py --check ROLES.yaml [CATALOG.yaml]  exit 1 if the catalog is not what
                                                                              ROLES.yaml would make it (drift)
  python3 tools/gen-platform-specialists.py --check --served INDEX.json ROLES.yaml [CATALOG.yaml]
                                                                              also exit 1 if INDEX.json (the specialist
                                                                              host's index) was made from another roles
                                                                              file, or serves a specialist no role names

ROLES.yaml is roles/platform-roles.yaml from the specialists repository: which specialists (the agents that do the
work) serve each accountable role, and how built each one is. The catalog stays the source for what the page shows
(R28: "the UI catalog stays primary for display"); this script owns exactly two keys per role and one at the top:

  agentRole:   the role's id in the roles file (the Service Desk names roles by it), matched by role title
  specialists: [{id, state}] with state built | specced | proposed, in the roles file's order
  specialistsSource: {file, sha256} at the top: the canonical sha256 of the roles file this was generated from, the
               same hash the specialist host publishes at /v1/index, so the page can say when its copy is older

A role may name a cell in the roles file: a short plain word (lowercase letters, digits and hyphens, at most 24, not a
YAML word such as yes or on). It rides on each of that role's specialists as cell: {id, state, cell}. An absent cell
means the one default cell: those specialists are written with no cell key, as they were before.

Every other line, comment and order in the catalog is left exactly as it was. A role title in the roles file that
names no catalog role, or a catalog role the roles file does not name, is an error: the two lists are one roster.
Stdlib plus PyYAML, macOS and Linux.
"""
import hashlib
import json
import os
import re
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CATALOG = os.path.join(HERE, os.pardir, "tockmox-ui", "app", "platform_catalog.yaml")
MARK = "# generated: tools/gen-platform-specialists.py"
STATES = ("built", "specced", "proposed")
ID_LINE = re.compile(r"^(?P<ind>\s*)(?P<dash>- )?id: (?P<id>[a-z0-9][a-z0-9-]*)\s*$")
CELL = re.compile(r"[a-z][a-z0-9-]{0,23}")
YAML_WORDS = ("y", "n", "yes", "no", "on", "off", "true", "false", "null")
OWNED = re.compile(r"^\s*(agentRole|specialists):")
TOP_OWNED = re.compile(r"^specialistsSource:")


class GenError(ValueError):
    pass


def roles_sha(doc):
    """The specialist index's hash: sha256 of canonical JSON (tools/specialist_render.py canon)."""
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _flow(specs):
    return "[" + ", ".join("{" + ", ".join(f"{k}: {v}" for k, v in s.items()) + "}" for s in specs) + "]"


def _cell(role):
    """The role's cell, or None when it names none (the one default cell)."""
    if "cell" not in role:
        return None
    c = role["cell"]
    if not (isinstance(c, str) and CELL.fullmatch(c) and c not in YAML_WORDS):
        raise GenError(f"roles file: {role.get('id')}: cell {c!r} needs to be a short plain word ({CELL.pattern})")
    return c


def generate(roles_text, catalog_text):
    roles = yaml.safe_load(roles_text)
    cat = yaml.safe_load(catalog_text)
    if not (isinstance(roles, dict) and isinstance(roles.get("roles"), list)):
        raise GenError("the roles file has no roles list")
    by_title = {}
    for r in roles["roles"]:
        cell = _cell(r)
        specs = []
        for s in r.get("specialists") or []:
            sid, st = str((s or {}).get("id", "")), (s or {}).get("state")
            if not re.fullmatch(r"[a-z][a-z0-9-]{1,47}", sid) or st not in STATES:
                raise GenError(f"roles file: {r.get('id')}: specialist {s!r} needs an id and a state in {STATES}")
            spec = {"id": sid, "state": st}
            if cell:
                spec["cell"] = cell
            specs.append(spec)
        by_title[str(r.get("title"))] = {"role": str(r["id"]), "specialists": specs}
    names = {}
    for t in cat.get("teams") or []:
        for a in [t["lead"]] + list(t.get("members") or []):
            if not (isinstance(a, dict) and a.get("id") and a.get("name")):
                raise GenError(f"a catalog role needs an id and a name: {a!r}"[:200])
            names[a["id"]] = a["name"]
    missing = sorted(set(by_title) - set(names.values()))
    extra = sorted(n for n in names.values() if n not in by_title)
    if missing or extra:
        raise GenError("the roles file and the catalog are not one roster: "
                       + "; ".join(x for x in (f"no catalog role titled {', '.join(missing)}" if missing else "",
                                               f"no roles-file role titled {', '.join(extra)}" if extra else "") if x))
    want = {aid: by_title[name] for aid, name in names.items()}

    lines = catalog_text.splitlines(keepends=True)
    out, i, done = [], 0, set()
    while i < len(lines):
        line = lines[i]
        if TOP_OWNED.match(line):
            i += 1
            continue
        m = ID_LINE.match(line)
        out.append(line)
        i += 1
        if line.startswith("version:") and "_top" not in done:
            out.append(f"specialistsSource: {{file: roles/platform-roles.yaml, sha256: {roles_sha(roles)}}}   {MARK}\n")
            done.add("_top")
        if not m or m.group("id") not in want or m.group("id") in done:
            continue
        ind = m.group("ind") + ("  " if m.group("dash") else "")
        # the role's own keys follow at `ind`; drop what this script wrote before, keep everything else
        # a team can share an id with a role ("change"): the role is the block whose name line is the role's title
        nm = re.match(r"^\s*name:\s*(.+?)\s*$", lines[i]) if i < len(lines) else None
        if nm and lines[i].startswith(ind + "name:") and yaml.safe_load(nm.group(1)) == names[m.group("id")]:
            out.append(lines[i])
            i += 1
            while i < len(lines) and lines[i].startswith(ind) and OWNED.match(lines[i]) \
                    and not lines[i].startswith(ind + " "):
                i += 1
            w = want[m.group("id")]
            out.append(f"{ind}agentRole: {w['role']}   {MARK}\n")
            out.append(f"{ind}specialists: {_flow(w['specialists'])}\n")
            done.add(m.group("id"))
    left = sorted(set(want) - done)
    if left:
        raise GenError(f"could not place the field for {', '.join(left)}: each role's id line must be followed by its name line")
    if "_top" not in done:
        raise GenError("the catalog has no top-level version line to put specialistsSource after")
    text = "".join(out)
    check = yaml.safe_load(text)          # what was written must read back as the catalog plus the new keys
    for t in check["teams"]:
        for a in [t["lead"]] + list(t.get("members") or []):
            if a.get("agentRole") != want[a["id"]]["role"] or a.get("specialists") != want[a["id"]]["specialists"]:
                raise GenError(f"{a['id']}: the written field does not read back as generated")
    return text


def served_problems(roles_text, catalog_text, index_text):
    """What the specialist host's index says that the catalog would not: another roles file, or a specialist it
    serves that no role in the roles file names (so no page lists it)."""
    index = json.loads(index_text)
    if not (isinstance(index, dict) and isinstance(index.get("specialists"), list)):
        raise GenError("the index has no specialists list")
    out = []
    ours = roles_sha(yaml.safe_load(roles_text))
    theirs = str(((index.get("roles") or {}).get("sha256")) or index.get("roles_sha256") or "")
    if theirs and theirs != ours:
        out.append(f"the host serves roles file {theirs[:12]}, this one is {ours[:12]}")
    named = {s["id"] for t in yaml.safe_load(catalog_text)["teams"]
             for a in [t["lead"]] + list(t.get("members") or []) for s in a.get("specialists") or []}
    ids = sorted(str(s.get("id")) for s in index["specialists"] if isinstance(s, dict))
    missing = [i for i in ids if i not in named]
    if missing:
        out.append("served but named by no role, so no page lists it: " + ", ".join(missing))
    return out


def main(argv):
    argv = list(argv)
    served = None
    if "--served" in argv:
        k = argv.index("--served")
        if k + 1 >= len(argv):
            print(__doc__)
            return 2
        served = argv[k + 1]
        del argv[k:k + 2]
    args = [a for a in argv[1:] if a != "--check"]
    if not args or len(args) > 2:
        print(__doc__)
        return 2
    roles_path = args[0]
    cat_path = args[1] if len(args) == 2 else DEFAULT_CATALOG
    with open(roles_path, encoding="utf-8") as fh:
        roles_text = fh.read()
    with open(cat_path, encoding="utf-8") as fh:
        cur = fh.read()
    try:
        new = generate(roles_text, cur)
    except GenError as e:
        print(f"refused: {e}")
        return 1
    if "--check" in argv:
        if new != cur:
            print(f"stale: {cat_path} is not what {roles_path} makes it; run tools/gen-platform-specialists.py {roles_path}")
            return 1
        if served:
            with open(served, encoding="utf-8") as fh:
                try:
                    bad = served_problems(roles_text, new, fh.read())
                except (GenError, ValueError) as e:
                    print(f"refused: {e}")
                    return 1
            if bad:
                print("drift: " + "; ".join(bad))
                return 1
        print("ok: the catalog's specialists field matches the roles file" + (" and what the host serves" if served else ""))
        return 0
    if new != cur:
        with open(cat_path, "w", encoding="utf-8") as fh:
            fh.write(new)
        print(f"wrote {cat_path}")
    else:
        print("unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
