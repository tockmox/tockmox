# SPDX-License-Identifier: Apache-2.0
"""Failing-input tests for tools/check-app-recipe.py.

    python3 -m pytest tools/test_check_app_recipe.py

One complete app passes. Each rule then breaks on its own, and the checker exits 1 with one fault line
that names the field. Bad input exits 2. The tests change no module attribute, environment variable or
sys.path entry; they call the checker's main() with a temporary --root.
"""
import importlib.util
import os

import pytest
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location("check_app_recipe", os.path.join(HERE, "check-app-recipe.py"))
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)

PARTS = ("sign_in", "database", "backup", "restore", "probe", "alert_down", "alert_backup", "tile",
         "network_policy", "import", "doc")
TESTS = ("install", "sign_in", "backup", "restore", "alert")
DIGEST = "sha256:" + "a" * 64
# Every path the complete recipe names, except the one part it marks n/a.
LAYOUT = ["parts/%s.txt" % p for p in PARTS if p != "import"] + ["tests/%s.txt" % t for t in TESTS]


def complete():
    parts = {p: "parts/%s.txt" % p for p in PARTS}
    parts["import"] = {"na": "the app has no data to import"}
    return {
        "name": "Demo",
        "license": "Apache-2.0",
        "kind": "open-source",
        "default": "off",
        "images": ["example.invalid/demo@" + DIGEST],
        "parts": parts,
        "tests": {t: "tests/%s.txt" % t for t in TESTS},
    }


def put(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_app(root, recipe=None, text=None):
    """Write apps/demo/ with every file the layout names, a file outside the apps, and the recipe."""
    app = os.path.join(str(root), "apps", "demo")
    for rel in LAYOUT:
        put(os.path.join(app, rel), "x\n")
    put(os.path.join(str(root), "outside.txt"), "x\n")
    put(os.path.join(app, "recipe.yaml"), text if text is not None else yaml.safe_dump(recipe, sort_keys=False))


def run_on(root, capsys):
    rc = checker.main(["--root", str(root)])
    cap = capsys.readouterr()
    return rc, cap.out.splitlines(), cap.err


def test_a_complete_app_passes(tmp_path, capsys):
    make_app(tmp_path, complete())
    rc, lines, _ = run_on(tmp_path, capsys)
    assert rc == 0
    assert lines[0].startswith("ok")


def test_bare_off_passes_as_false(tmp_path, capsys):
    text = yaml.safe_dump(complete(), sort_keys=False).replace("default: 'off'", "default: off")
    make_app(tmp_path, text=text)
    rc, lines, _ = run_on(tmp_path, capsys)
    assert rc == 0
    assert lines[0].startswith("ok")


def test_no_apps_folder_is_clean(tmp_path, capsys):
    rc, lines, _ = run_on(tmp_path, capsys)
    assert rc == 0
    assert lines == ["no apps yet"]


def test_an_app_folder_with_no_recipe_is_a_fault(tmp_path, capsys):
    put(os.path.join(str(tmp_path), "apps", "demo", "README.md"), "x\n")
    rc, lines, _ = run_on(tmp_path, capsys)
    assert rc == 1
    assert len(lines) == 1
    assert lines[0].split(": ", 2)[:2] == ["demo", "recipe.yaml"]


def edit_name(r):
    r.pop("name")


def edit_blank_license(r):
    r["license"] = "   "


def edit_kind(r):
    r["kind"] = "proprietary"


def edit_default_on(r):
    r["default"] = True


def edit_default_missing(r):
    r.pop("default")


def edit_images_empty(r):
    r["images"] = []


def edit_image_tag_only(r):
    r["images"] = ["example.invalid/demo:1.0"]


def edit_image_short_digest(r):
    r["images"] = ["example.invalid/demo@sha256:" + "a" * 63]


def edit_part_missing(r):
    r["parts"].pop("doc")


def edit_part_unknown(r):
    r["parts"]["bogus"] = "parts/doc.txt"


def edit_part_path_missing(r):
    r["parts"]["backup"] = "parts/nope.txt"


def edit_part_path_absolute(r):
    r["parts"]["restore"] = "/etc/hostname"


def edit_part_is_app_folder(r):
    r["parts"]["restore"] = "."


def edit_part_leaves_folder(r):
    r["parts"]["tile"] = "../../outside.txt"


def edit_part_na_empty(r):
    r["parts"]["probe"] = {"na": ""}


def edit_part_na_two_lines(r):
    r["parts"]["probe"] = {"na": "one line\nand another"}


def edit_part_na_wrong_key(r):
    r["parts"]["probe"] = {"reason": "one line"}


def edit_test_missing(r):
    r["tests"].pop("install")


def edit_test_unknown(r):
    r["tests"]["extra"] = "tests/install.txt"


def edit_test_path_missing(r):
    r["tests"]["alert"] = "tests/nope.txt"


def edit_test_leaves_folder(r):
    r["tests"]["restore"] = "../../outside.txt"


FAULTS = [
    ("name", edit_name),
    ("license", edit_blank_license),
    ("kind", edit_kind),
    ("default", edit_default_on),
    ("default", edit_default_missing),
    ("images", edit_images_empty),
    ("images[0]", edit_image_tag_only),
    ("images[0]", edit_image_short_digest),
    ("parts.doc", edit_part_missing),
    ("parts.bogus", edit_part_unknown),
    ("parts.backup", edit_part_path_missing),
    ("parts.restore", edit_part_path_absolute),
    ("parts.restore", edit_part_is_app_folder),
    ("parts.tile", edit_part_leaves_folder),
    ("parts.probe", edit_part_na_empty),
    ("parts.probe", edit_part_na_two_lines),
    ("parts.probe", edit_part_na_wrong_key),
    ("tests.install", edit_test_missing),
    ("tests.extra", edit_test_unknown),
    ("tests.alert", edit_test_path_missing),
    ("tests.restore", edit_test_leaves_folder),
]


@pytest.mark.parametrize("field, edit", FAULTS)
def test_one_rule_breaks_and_names_its_field(tmp_path, capsys, field, edit):
    recipe = complete()
    edit(recipe)
    make_app(tmp_path, recipe)
    rc, lines, _ = run_on(tmp_path, capsys)
    assert rc == 1
    assert len(lines) == 1
    assert lines[0].split(": ", 2)[:2] == ["demo", field]


def test_a_path_that_links_out_of_the_app_folder_is_a_fault(tmp_path, capsys):
    recipe = complete()
    recipe["parts"]["tile"] = "parts/link.txt"
    make_app(tmp_path, recipe)
    os.symlink(os.path.join(str(tmp_path), "outside.txt"), os.path.join(str(tmp_path), "apps", "demo", "parts", "link.txt"))
    rc, lines, _ = run_on(tmp_path, capsys)
    assert rc == 1
    assert len(lines) == 1
    assert lines[0].split(": ", 2)[:2] == ["demo", "parts.tile"]
    assert "resolves outside" in lines[0]


def test_a_recipe_that_is_not_a_mapping_is_bad_input(tmp_path, capsys):
    make_app(tmp_path, text="- one\n- two\n")
    rc, lines, err = run_on(tmp_path, capsys)
    assert rc == 2
    assert lines == []
    assert "not a YAML mapping" in err


def test_a_recipe_that_is_not_yaml_is_bad_input(tmp_path, capsys):
    make_app(tmp_path, text="name: [unclosed\n")
    rc, lines, err = run_on(tmp_path, capsys)
    assert rc == 2
    assert lines == []
    assert "cannot be read as YAML" in err


def test_a_root_that_is_not_a_folder_is_bad_input(tmp_path, capsys):
    not_a_folder = os.path.join(str(tmp_path), "missing")
    rc = checker.main(["--root", not_a_folder])
    err = capsys.readouterr().err
    assert rc == 2
    assert "is not a folder" in err


def no_data():
    recipe = complete()
    recipe["stores_no_data"] = "it shows a page and keeps nothing"
    for part in ("database", "backup", "restore", "alert_backup"):
        recipe["parts"][part] = {"na": "it keeps nothing"}
    return recipe


def only_fault(tmp_path, capsys):
    rc, lines, _ = run_on(tmp_path, capsys)
    assert rc == 1
    assert len(lines) == 1, lines
    app, field, problem = lines[0].split(": ", 2)
    assert (app, field) == ("demo", "stores_no_data")
    return problem


def test_an_app_that_stores_no_data_passes(tmp_path, capsys):
    make_app(tmp_path, no_data())
    put(os.path.join(str(tmp_path), "apps", "demo", "chart", "app.yaml"),
        "# no persistentVolumeClaim and no backup here\n{{/* nor a hostPath:\n   here */}}\nkind: ClusterRole\nemptyDir: {}\n")
    assert run_on(tmp_path, capsys)[0] == 0


@pytest.mark.parametrize("reason", ["", True, "two\nlines", ["x"]])
def test_no_data_needs_a_reason(tmp_path, capsys, reason):
    recipe = no_data()
    recipe["stores_no_data"] = reason
    make_app(tmp_path, recipe)
    assert "reason on one line" in only_fault(tmp_path, capsys)


@pytest.mark.parametrize("part", ["database", "backup", "restore", "alert_backup"])
def test_no_data_and_a_data_part_is_a_fault(tmp_path, capsys, part):
    recipe = no_data()
    recipe["parts"][part] = "parts/%s.txt" % part
    make_app(tmp_path, recipe)
    assert "parts." + part in only_fault(tmp_path, capsys)


@pytest.mark.parametrize("text", [
    "kind: PersistentVolumeClaim", "kind: 'Cluster'", "- { kind: ScheduledBackup }", "volumeClaimTemplates:",
    "persistentVolumeClaim: { claimName: x }", "- { name: d, hostPath: { path: /x } }", "nfs:", "name: demo-backup"])
def test_no_data_and_a_chart_that_stores_is_a_fault(tmp_path, capsys, text):
    make_app(tmp_path, no_data())
    put(os.path.join(str(tmp_path), "apps", "demo", "chart", "templates", "x.yaml"), "a: 1\n%s\n" % text)
    assert "chart/templates/x.yaml line 2" in only_fault(tmp_path, capsys)


def test_an_app_that_stores_data_may_have_all_of_that(tmp_path, capsys):
    make_app(tmp_path, complete())
    put(os.path.join(str(tmp_path), "apps", "demo", "chart", "x.yaml"), "kind: PersistentVolumeClaim\n")
    assert run_on(tmp_path, capsys)[0] == 0
