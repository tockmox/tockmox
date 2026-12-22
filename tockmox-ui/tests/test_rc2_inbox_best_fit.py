# SPDX-License-Identifier: Apache-2.0
"""The Inbox's Best fit column has room for its line (260px), and on a phone, where the header row is hidden,
Size and Best fit each show a visible label. Run from tockmox-ui/: python -m pytest tests"""
import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"


def _css():
    return (APP / "static" / "app.css").read_text()


def test_the_best_fit_column_is_260px_in_the_header_and_in_every_line():
    css = _css()
    grids = re.findall(r"^\.inbox-cols[^{]*\{[^}]*grid-template-columns: ([^;]+);", css, re.M)
    assert grids and all("260px" in g and "190px" not in g for g in grids)
    assert "138px minmax(0, 1fr) 260px 80px;" in css


def test_a_phone_shows_size_and_best_fit_labels_before_the_values():
    css = _css()
    phone = css.split("@media (max-width: 860px) {", 1)
    blocks = [b.split("\n}\n", 1)[0] for b in phone[1:] if ".in-fit[data-label]::before" in b.split("\n}\n", 1)[0]]
    assert blocks, "no phone block under 860px labels the Best fit cell"
    assert ".in-size[data-label]::before" in blocks[0] and "attr(data-label)" in blocks[0]


def test_the_cells_carry_the_labels_the_phone_block_shows():
    tpl = (APP / "templates" / "models_inbox.html").read_text()
    assert 'class="in-fit" data-label="Best fit"' in tpl
    assert 'class="in-size" data-label="Size"' in tpl
