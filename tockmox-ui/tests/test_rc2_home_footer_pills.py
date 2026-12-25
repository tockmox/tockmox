# SPDX-License-Identifier: Apache-2.0
"""The rc2 console fixes: a Home tile holds one line of description at a fixed height, and the footer no longer
carries an "is available" link. (What a row's buttons look like is in test_save_flow.py.)
A structural check on the stylesheet and the base template (no browser)."""
import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"
CSS = (APP / "static" / "app.css").read_text()
BASE = (APP / "templates" / "base.html").read_text()


def rule(selector):
    m = re.search(r"^" + re.escape(selector) + r"\s*\{([^}]*)\}", CSS, flags=re.M)
    assert m, selector
    return m.group(1)


def test_h1_the_app_description_clamps_to_one_line():
    body = rule(".app-desc")
    assert "white-space: nowrap" in body
    assert "overflow: hidden" in body
    assert "text-overflow: ellipsis" in body


def test_h1_a_home_tile_has_a_fixed_height():
    assert re.search(r"(?<![-\w])height:\s*\d", rule(".app"))


def test_h2_the_footer_has_no_update_link():
    foot = BASE[BASE.index("{% block foot %}"):]
    assert "is available" not in foot
    assert "footer.newer" not in foot
    assert "/platform/updates" not in foot
    assert "Copyright &copy; 2026 Tockmox LLC" in foot
