# SPDX-License-Identifier: Apache-2.0
"""The applications the console knows, read from each apps/<name>/recipe.yaml.

The folder is the application: a folder under apps/ with a recipe.yaml is one, and its name is the folder's name. The
recipe gives the name and the kind (open-source or commercial), and may give a summary: one line for the Applications
list. Both Docker files copy the recipes to /srv/apps, so the list is baked into the image and a new application shows
up only in a release. A recipe that does not load stops the load with its file named, like every config block
(app/settings.py)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

KINDS = ("open-source", "commercial")
RECIPE = "recipe.yaml"


@dataclass(frozen=True)
class App:
    folder: str
    name: str
    kind: str
    summary: str
    adds: str = ""        # what the switch adds, as "This adds <adds>."
    first: str = ""       # what the person must do before turning it on, if anything
    keeps: str = ""       # what turning it off keeps
    open_host: str = ""   # the name in front of the site's domain where it is opened
    sign_in: str = ""     # the first sign-in steps, shown with Open while it is on


SWITCH_FIELDS = ("adds", "first", "keeps", "open_host", "sign_in")


def _apps_dirs() -> list[Path]:
    here = Path(__file__).resolve()
    # the image: /srv/app/apps_catalog.py with /srv/apps; the repository: <root>/apps
    return [here.parents[1] / "apps", here.parents[2] / "apps"]


def _apps_dir() -> Path:
    dirs = _apps_dirs()
    return next((d for d in dirs if d.is_dir()), dirs[0])


def _recipe(path: Path) -> App:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ValueError(f"{path}: the recipe is not valid YAML: {e}") from None
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: the recipe is a mapping of name, kind and summary")
    for field in ("name", "kind"):
        if not isinstance(raw.get(field), str) or not raw[field].strip():
            raise ValueError(f"{path}: {field} must be text, and not empty")
    if raw["kind"] not in KINDS:
        raise ValueError(f"{path}: kind {raw['kind']!r} is not one of {', '.join(KINDS)}")
    summary = raw.get("summary") or ""
    if not isinstance(summary, str) or "\n" in summary.strip():
        raise ValueError(f"{path}: summary must be one line of text")
    sw = raw.get("switch") or {}
    if not isinstance(sw, dict):
        raise ValueError(f"{path}: switch is a mapping of {', '.join(SWITCH_FIELDS)}")
    texts = {}
    for field in SWITCH_FIELDS:
        v = sw.get(field) or ""
        if not isinstance(v, str) or "\n" in v.strip():
            raise ValueError(f"{path}: switch.{field} must be one line of text")
        texts[field] = v.strip()
    return App(folder=path.parent.name, name=raw["name"], kind=raw["kind"], summary=summary.strip(), **texts)


def load(path: Path | None = None) -> tuple[App, ...]:
    """Every application under the apps folder, sorted by name. A folder without a recipe is not an application."""
    root = Path(path) if path is not None else _apps_dir()
    if not root.is_dir():
        raise ValueError(f"{root}: the applications folder is not there")
    apps = [_recipe(p) for p in sorted(root.glob(f"*/{RECIPE}"))]
    return tuple(sorted(apps, key=lambda a: (a.name, a.folder)))
