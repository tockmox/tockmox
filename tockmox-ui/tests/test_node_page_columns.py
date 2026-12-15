# SPDX-License-Identifier: Apache-2.0
"""The node page's models table gives the Model column room and has no Build column, and a route reads Routed,
drawn grey unless its node is OK, never a green Live. Run from tockmox-ui/: python -m pytest tests"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_node_models_page import page, section  # noqa: E402

APP = Path(__file__).resolve().parent.parent / "app"


def test_a_route_on_a_node_with_no_reading_reads_routed_in_grey_never_a_green_live(tmp_path):
    t, _ = page(tmp_path)
    live = re.search(r'<tr>\s*<th scope="row"><a href="/models/a/local-medium">.*?</tr>', section(t), re.S).group(0)
    cell = re.findall(r"<td>(.*?)</td>", live, re.S)[-1]
    assert "Routed" in cell and "st-unknown" in cell
    assert "st-ok" not in cell and "Live" not in section(t)


def test_the_state_word_is_green_only_when_the_node_is_ok():
    tpl = (APP / "templates" / "node_detail.html").read_text()
    assert '"ok" if health and health.state == "ok" else "unknown", "Routed"' in tpl


def test_the_models_table_has_no_build_column_and_the_build_rides_the_model_name(tmp_path):
    t, _ = page(tmp_path)
    s = section(t)
    head = s.split("<thead>", 1)[1].split("</thead>", 1)[0]
    assert ">Build<" not in head and head.count("<th") == 8
    assert "c-build" not in s and 'colspan="9"' not in s


def test_the_model_column_is_twenty_rem_and_a_model_name_does_not_break_inside_a_word():
    css = (APP / "static" / "app.css").read_text()
    assert re.search(r"table\.models-on \.c-model \{ width: 20rem; \}", css)
    assert "table.models-on td code { overflow-wrap: anywhere; }" not in css
    assert "table.models-on td code { overflow-wrap: break-word; }" in css
