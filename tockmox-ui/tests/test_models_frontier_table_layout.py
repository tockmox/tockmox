# SPDX-License-Identifier: Apache-2.0
"""The Frontier models table is readable: the gateway alias column has room and an alias never breaks inside a word, and the
headings wrap instead of overlapping. A structural check on the markup and the stylesheet (no browser)."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_models_page_v2 import frontier_of, rich_client  # noqa: E402

CSS = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.css").read_text()


def rule(selector):
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", CSS)
    assert m, selector
    return m.group(1)


def test_every_frontier_table_carries_the_layout_class(tmp_path):
    c, _u = rich_client(tmp_path)
    fp = frontier_of(c.get("/models").text)
    tables = re.findall(r'<table class="([^"]*)">\s*<caption class="visually-hidden">Hosted models', fp)
    assert len(tables) >= 2 and all("frontier-table" in t.split() for t in tables)
    assert fp.count('<tr class="gen">') >= 2


def test_the_alias_column_has_room_and_never_breaks_inside_a_word():
    assert re.search(r"min-width:\s*\d+(\.\d+)?rem", rule("table.frontier-table .c-falias"))
    cell = rule("table.frontier-table tr.gen > td:nth-child(2) code")
    assert "white-space: nowrap" in cell and "word-break: keep-all" in cell and "overflow-wrap: normal" in cell


def test_the_headings_wrap_rather_than_overlap():
    assert "overflow-wrap: break-word" in rule("table.frontier-table th")
