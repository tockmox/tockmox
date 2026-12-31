# SPDX-License-Identifier: Apache-2.0
"""app/apps_catalog.py: the applications the console knows, read from each apps/<name>/recipe.yaml.

The list is baked into the image (both Docker files copy the recipes to /srv/apps), so a new application shows up only
in a release. The folders are the source: nothing here types an application's name.

Run from tockmox-ui/: python -m pytest tests
"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import apps_catalog  # noqa: E402

UI = Path(__file__).resolve().parents[1]
APPS = UI.parent / "apps"


def write_recipe(root: Path, folder: str, text: str) -> None:
    (root / folder).mkdir(parents=True, exist_ok=True)
    (root / folder / "recipe.yaml").write_text(text, encoding="utf-8")


def test_lists_every_folder_with_a_recipe_sorted_by_name(tmp_path):
    write_recipe(tmp_path, "zeta", "name: Zeta\nkind: open-source\nsummary: Keeps zeta.\n")
    write_recipe(tmp_path, "alpha", "name: Alpha App\nkind: commercial\nsummary: Keeps alpha.\n")
    (tmp_path / "no-recipe").mkdir()
    (tmp_path / "loose.yaml").write_text("name: Loose\nkind: open-source\n", encoding="utf-8")
    assert apps_catalog.load(tmp_path) == (
        apps_catalog.App(folder="alpha", name="Alpha App", kind="commercial", summary="Keeps alpha."),
        apps_catalog.App(folder="zeta", name="Zeta", kind="open-source", summary="Keeps zeta."),
    )


def test_the_folder_is_the_folder_name_not_the_recipe_name(tmp_path):
    write_recipe(tmp_path, "my-app", "name: Some Other Name\nkind: open-source\n")
    [app] = apps_catalog.load(tmp_path)
    assert app.folder == "my-app"
    assert app.name == "Some Other Name"


def test_a_recipe_with_no_summary_gives_an_empty_one(tmp_path):
    write_recipe(tmp_path, "bare", "name: Bare\nkind: open-source\n")
    assert apps_catalog.load(tmp_path)[0].summary == ""


def test_the_real_recipes_are_listed_from_their_folders():
    apps = apps_catalog.load(APPS)
    folders = sorted(p.parent.name for p in APPS.glob("*/recipe.yaml"))
    assert folders, "apps/ has no recipe.yaml"
    assert sorted(a.folder for a in apps) == folders
    assert [a.name for a in apps] == sorted(a.name for a in apps)
    assert all(a.kind in apps_catalog.KINDS for a in apps)


BROKEN = {
    "not yaml": "name: [unclosed\n",
    "not a mapping": "- Alpha\n",
    "empty file": "",
    "no name": "kind: open-source\n",
    "no kind": "name: Alpha\n",
    "unknown kind": "name: Alpha\nkind: hobby\n",
    "summary not text": "name: Alpha\nkind: open-source\nsummary: [one, two]\n",
    "two-line summary": "name: Alpha\nkind: open-source\nsummary: |\n  one\n  two\n",
}


@pytest.mark.parametrize("text", list(BROKEN.values()), ids=list(BROKEN))
def test_a_broken_recipe_fails_and_names_its_file(tmp_path, text):
    write_recipe(tmp_path, "broken", text)
    with pytest.raises(ValueError, match=re.escape(str(tmp_path / "broken" / "recipe.yaml"))):
        apps_catalog.load(tmp_path)


def test_a_missing_apps_folder_fails(tmp_path):
    with pytest.raises(ValueError, match="applications folder"):
        apps_catalog.load(tmp_path / "nope")


def test_the_dockerfile_copies_the_recipes_into_the_image():
    lines = (UI / "Dockerfile").read_text(encoding="utf-8").splitlines()
    assert "COPY apps ./apps" in lines


def test_the_dockerignore_sends_only_the_recipes_from_apps():
    lines = (UI / "Dockerfile.dockerignore").read_text(encoding="utf-8").splitlines()
    assert "!apps/*/recipe.yaml" in lines
    assert lines.index("**") < lines.index("!apps/*/recipe.yaml")
    assert [x for x in lines if x.startswith("!apps")] == ["!apps/*/recipe.yaml"]
