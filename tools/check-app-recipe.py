#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Every app folder under apps/ has its recipe, and the recipe names every part.

    python3 tools/check-app-recipe.py [--root DIR]   the gate (default: this repository)

WHY. An app is done when the same wiring is in place for each one: sign-in, a database, a backup and
a restore, a probe, the alerts, a tile, a network policy, an import path and a doc. recipe.yaml says
where each part lives, or says why the app does not need it. Nothing else records that, so an app can
land with a part missing and no gate notices.

WHAT IT ASSERTS. For each folder apps/<app>/ (the folder's name is the app):
  1. recipe.yaml is there.
  2. name and license are text; kind is open-source or commercial.
  3. default is off: the bare word off (YAML reads it as false), or the string "off". Any other value,
     on included, is a fault.
  4. images is a non-empty list. Each entry ends in @sha256: and 64 lower-case hex digits.
  5. parts has exactly the eleven keys. Each is a path inside the app folder, or {na: "reason"} with a
     reason on one line.
  6. tests has exactly the five keys. Each is a path inside the app folder.
A path must exist. It must not be absolute, have .. in it, name the app folder itself, or resolve
(through a symlink) outside the folder.

Exit 0 clean, or "no apps yet" when there is no app folder; 1 at least one fault, one line each, as
"<app>: <field>: <problem>"; 2 bad input: a --root that is not a folder, or a recipe that is not YAML or
not a mapping. Bad input stops the run before any fault is printed.
"""
import argparse
import os
import re
import sys

try:
    import yaml
except ImportError:
    print("check-app-recipe: PyYAML is not installed", file=sys.stderr)
    sys.exit(2)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PARTS = ("sign_in", "database", "backup", "restore", "probe", "alert_down", "alert_backup", "tile",
         "network_policy", "import", "doc")
TESTS = ("install", "sign_in", "backup", "restore", "alert")
KINDS = ("open-source", "commercial")
IMAGE = re.compile(r"[^\s@]+@sha256:[0-9a-f]{64}")


class BadInput(Exception):
    pass


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            recipe = yaml.safe_load(fh)
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        raise BadInput("%s cannot be read as YAML" % path)
    if not isinstance(recipe, dict):
        raise BadInput("%s is not a YAML mapping" % path)
    return recipe


def is_text(value):
    return isinstance(value, str) and value.strip() != ""


def keys_faults(section, found, wanted):
    faults = [("%s.%s" % (section, key), "missing") for key in wanted if key not in found]
    extra = sorted(str(key) for key in found if str(key) not in wanted)
    return faults + [("%s.%s" % (section, key), "is not a known key") for key in extra]


def path_problem(app, value):
    """What is wrong with a path a recipe names inside its app folder, or None."""
    if not isinstance(value, str) or value.strip() == "":
        return "is not a path"
    if os.path.isabs(value):
        return "is absolute"
    if ".." in value.split("/"):
        return "has .. in it"
    root = os.path.realpath(app)
    target = os.path.realpath(os.path.join(root, value))
    if target == root:
        return "is the app folder itself"
    if os.path.commonpath([root, target]) != root:
        return "resolves outside the app folder"
    if not os.path.exists(target):
        return "does not exist"
    return None


def part_problem(app, value):
    if not isinstance(value, dict):
        return path_problem(app, value)
    if set(value) != {"na"}:
        return "is neither a path nor {na: reason}"
    reason = value["na"]
    if not is_text(reason) or len(reason.strip().splitlines()) != 1:
        return "needs a reason on one line"
    return None


def check_app(app):
    """The faults in one app folder, as (field, problem) pairs."""
    if not os.path.isfile(os.path.join(app, "recipe.yaml")):
        return [("recipe.yaml", "missing")]
    recipe = load(os.path.join(app, "recipe.yaml"))
    faults = []
    for key in ("name", "license"):
        if not is_text(recipe.get(key)):
            faults.append((key, "missing or empty"))
    if recipe.get("kind") not in KINDS:
        faults.append(("kind", "must be open-source or commercial"))
    if "default" not in recipe:
        faults.append(("default", "missing"))
    elif not (recipe["default"] is False or recipe["default"] == "off"):
        faults.append(("default", "must be off"))
    images = recipe.get("images")
    if not isinstance(images, list) or not images:
        faults.append(("images", "must be a non-empty list"))
    else:
        faults += [("images[%d]" % i, "needs @sha256: and 64 lower-case hex digits")
                   for i, image in enumerate(images)
                   if not (isinstance(image, str) and IMAGE.fullmatch(image))]
    parts = recipe.get("parts")
    if not isinstance(parts, dict):
        faults.append(("parts", "must be a mapping"))
    else:
        faults += keys_faults("parts", parts, PARTS)
        for part in PARTS:
            if part in parts:
                problem = part_problem(app, parts[part])
                if problem:
                    faults.append(("parts." + part, problem))
    tests = recipe.get("tests")
    if not isinstance(tests, dict):
        faults.append(("tests", "must be a mapping"))
    else:
        faults += keys_faults("tests", tests, TESTS)
        for name in TESTS:
            if name in tests:
                problem = path_problem(app, tests[name])
                if problem:
                    faults.append(("tests." + name, problem))
    return faults


def main(argv):
    parser = argparse.ArgumentParser(description="Check that every app under apps/ has its recipe parts.")
    parser.add_argument("--root", default=REPO, help="the repository to check (default: this one)")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.root):
        print("check-app-recipe: %s is not a folder" % args.root, file=sys.stderr)
        return 2
    apps = os.path.join(args.root, "apps")
    names = []
    if os.path.isdir(apps):
        names = sorted(n for n in os.listdir(apps)
                       if not n.startswith(".") and os.path.isdir(os.path.join(apps, n)))
    if not names:
        print("no apps yet")
        return 0
    lines = []
    try:
        for name in names:
            for field, problem in check_app(os.path.join(apps, name)):
                lines.append("%s: %s: %s" % (name, field, problem))
    except BadInput as err:
        print("check-app-recipe: %s" % err, file=sys.stderr)
        return 2
    if lines:
        print("\n".join(lines))
        return 1
    print("ok   %d app(s), every recipe complete" % len(names))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
