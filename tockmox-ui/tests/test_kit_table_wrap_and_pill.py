# SPDX-License-Identifier: Apache-2.0
"""Two kit stylesheet fixes: a scrolling table box is a containing block (so screen-reader-only text inside it cannot
escape and widen the page), and the header pill's separator hides with the parts it separates on a phone.
A structural check on the vendored stylesheet (no browser)."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "app" / "static" / "kit" / "kit.css").read_text()


def test_table_wrap_is_a_containing_block():
    m = re.search(r"^\.table-wrap\s*\{([^}]*)\}", CSS, flags=re.M)
    assert m
    assert re.search(r"(?<![-\w])position:\s*relative", m.group(1))


def test_pill_separator_hides_where_the_long_parts_hide():
    m = re.search(r"@media \(max-width: 860px\) \{(.*?)^\}", CSS, flags=re.M | re.S)
    assert m
    hidden = [r for r in re.findall(r"([^{}]+)\{([^}]*)\}", m.group(1)) if re.search(r"display:\s*none", r[1])]
    selectors = [s.strip() for sel, _ in hidden for s in sel.split(",")]
    assert any(s.endswith(".hpill .long") for s in selectors)
    assert any(s.endswith(".hpill .sep") for s in selectors)
