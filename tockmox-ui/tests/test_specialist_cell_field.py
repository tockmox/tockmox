# SPDX-License-Identifier: Apache-2.0
"""The catalog's optional cell: a role's cell rides on each of its specialist rows, and a role with no cell writes the
row it wrote before, byte for byte. A cell that is not a short plain word is an error."""
import importlib.util
import os

import pytest
import yaml

GEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir, "tools", "gen-platform-specialists.py")

CATALOG = """# a planted catalog: two teams, one lead each
version: 2
teams:
  - id: run
    name: Run
    lead:
      id: platform-manager
      name: Platform Manager
  - id: change
    name: Change
    lead:
      id: change-manager
      name: Change Manager
"""
PM = {"id": "platform-manager", "title": "Platform Manager", "specialists": [{"id": "service-desk", "state": "built"}]}
CM = {"id": "change-manager", "title": "Change Manager",
      "specialists": [{"id": "release-steward", "state": "specced"}, {"id": "change-planner", "state": "proposed"}]}


def _gen():
    spec = importlib.util.spec_from_file_location("gen_platform_specialists", GEN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = _gen()


def _roles(*roles):
    return yaml.safe_dump({"schema": 1, "roles": list(roles)}, sort_keys=False)


def test_a_role_with_no_cell_writes_the_row_it_wrote_before():
    text = gen.generate(_roles(PM, CM), CATALOG)
    assert "      specialists: [{id: service-desk, state: built}]\n" in text
    assert "      specialists: [{id: release-steward, state: specced}, {id: change-planner, state: proposed}]\n" in text
    assert "cell" not in text


def test_a_role_with_a_cell_puts_it_on_each_of_its_specialist_rows():
    text = gen.generate(_roles(PM, dict(CM, cell="change")), CATALOG)
    assert "      specialists: [{id: service-desk, state: built}]\n" in text, "the role with no cell is unchanged"
    assert ("      specialists: [{id: release-steward, state: specced, cell: change}, "
            "{id: change-planner, state: proposed, cell: change}]\n") in text
    lead = yaml.safe_load(text)["teams"][1]["lead"]
    assert lead["specialists"] == [{"id": "release-steward", "state": "specced", "cell": "change"},
                                   {"id": "change-planner", "state": "proposed", "cell": "change"}]
    assert lead["agentRole"] == "change-manager"


def test_the_cell_on_the_run_role_reads_back_with_the_other_fields_unchanged():
    text = gen.generate(_roles(dict(PM, cell="run"), CM), CATALOG)
    assert yaml.safe_load(text)["teams"][0]["lead"]["specialists"] == [{"id": "service-desk", "state": "built", "cell": "run"}]
    assert yaml.safe_load(text)["teams"][1]["lead"]["specialists"][0] == {"id": "release-steward", "state": "specced"}


@pytest.mark.parametrize("cell", ["run", "a1", "site-a", "x" * 24])
def test_a_short_plain_word_is_a_cell(cell):
    text = gen.generate(_roles(dict(PM, cell=cell), CM), CATALOG)
    assert f"cell: {cell}}}]\n" in text


@pytest.mark.parametrize("cell", ["Run Team", "run!", "", "-run", "Run", "x" * 25, "on", "no", "null", None, 3, True])
def test_a_cell_that_is_not_a_short_plain_word_is_an_error(cell):
    with pytest.raises(gen.GenError, match="cell"):
        gen.generate(_roles(dict(PM, cell=cell), CM), CATALOG)


def test_the_tool_refuses_a_bad_cell_and_leaves_the_catalog_as_it_was(tmp_path, capsys):
    roles = tmp_path / "roles.yaml"
    roles.write_text(_roles(dict(PM, cell="Bad Cell"), CM))
    cat = tmp_path / "catalog.yaml"
    cat.write_text(CATALOG)
    assert gen.main(["gen", str(roles), str(cat)]) == 1
    assert "refused" in capsys.readouterr().out
    assert cat.read_text() == CATALOG


def test_the_header_says_an_absent_cell_means_the_one_default_cell():
    assert "absent cell means the one default cell" in " ".join(gen.__doc__.split())
