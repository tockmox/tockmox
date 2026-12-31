#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Every application's recipe.yaml has a one-line summary of what the application is for.

    python3 tools/test_app_catalog.py   the gate (default: this repository)

WHY. The console's Applications list shows each application's name and one line on what it is for, and it reads
that line from the recipe. A recipe without one leaves the list with an empty line, and no other gate notices.

WHAT IT ASSERTS. For each folder apps/<app>/ that has a recipe.yaml (the folder's name is the application, and the
list comes from the folders, never from a typed list):
  1. summary is a non-empty string.
  2. summary is one line.
  3. summary is at most 120 characters.

Exit 0 clean, or "no apps yet" when no app folder has a recipe; 1 at least one fault, one line each, as
"<app>: summary: <problem>"; 2 bad input: PyYAML is not installed, or a recipe is not YAML or not a mapping.
"""
import os
import sys

try:
    import yaml
except ImportError:
    print("test_app_catalog: PyYAML is not installed", file=sys.stderr)
    sys.exit(2)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX = 120


def problem(summary):
    """What is wrong with a recipe's summary, or None."""
    if not isinstance(summary, str) or summary.strip() == "":
        return "is missing, empty or not text"
    text = summary.strip()
    if len(text.splitlines()) != 1:
        return "is not one line"
    if len(text) > MAX:
        return "is longer than %d characters" % MAX
    return None


def main():
    apps = os.path.join(REPO, "apps")
    names = []
    if os.path.isdir(apps):
        names = sorted(n for n in os.listdir(apps)
                       if not n.startswith(".") and os.path.isfile(os.path.join(apps, n, "recipe.yaml")))
    if not names:
        print("no apps yet")
        return 0
    lines = []
    for name in names:
        path = os.path.join(apps, name, "recipe.yaml")
        try:
            with open(path, encoding="utf-8") as fh:
                recipe = yaml.safe_load(fh)
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            print("test_app_catalog: %s cannot be read as YAML" % path, file=sys.stderr)
            return 2
        if not isinstance(recipe, dict):
            print("test_app_catalog: %s is not a YAML mapping" % path, file=sys.stderr)
            return 2
        bad = problem(recipe.get("summary"))
        if bad:
            lines.append("%s: summary: %s" % (name, bad))
    if lines:
        print("\n".join(lines))
        return 1
    print("ok   %d app(s), every summary one line of at most %d characters" % (len(names), MAX))
    return 0


if __name__ == "__main__":
    sys.exit(main())
