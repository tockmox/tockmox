# SPDX-License-Identifier: Apache-2.0
"""Updates and the upgrade page: one form of the version, one step numbering, a long value wraps.

  version  Updates and the upgrade page, for one target, write it in one form (the tag form, v0.8.0)
  steps    the upgrade steps carry no list numerals, and each step heading leads with the guide's number
  wrap     a long value in the confirm facts list wraps inside its cell, so a phone page is no wider

Run from tockmox-ui/: python -m pytest tests/test_rc2_version_form_and_steps.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_bump_release import page  # noqa: E402

CSS = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.css").read_text()
# rendered text only: the bare form inside a link's query string (?to=0.8.0) is not shown to anyone
FORM = r"(?<![\w.=])v?0\.8\.0(?![\w.])"
TARGET = [{"version": "0.8.0", "breaking": [], "security": False}]


def test_one_form_of_the_version_on_updates_and_upgrade(tmp_path, monkeypatch):
    c, _ = page(tmp_path, monkeypatch, TARGET)
    # the page itself, from its heading on: the shell's notice above it is not this page's text
    updates = c.get("/platform/updates").text.split("<h1>", 1)[1]
    upgrade = c.get("/upgrade?to=0.8.0").text.split("<h1>", 1)[1]
    assert "Upgrade to" in updates and "v0.8.0" in upgrade
    for name, text in (("updates", updates), ("upgrade", upgrade)):
        forms = set(re.findall(FORM, text))
        assert len(forms) == 1, f"{name} writes the target as {sorted(forms)}: " + "; ".join(
            text[max(m.start() - 40, 0):m.end() + 10] for m in re.finditer(FORM, text))
    both = set(re.findall(FORM, updates + upgrade))
    assert len(both) == 1, sorted(both)


def test_the_upgrade_steps_carry_the_guides_numbers_and_no_list_numerals(tmp_path, monkeypatch):
    c, _ = page(tmp_path, monkeypatch, TARGET)
    t = c.get("/upgrade?to=0.8.0").text
    steps = t[t.index('id="steps-h"'):]
    heads = re.findall(r"<h3>(.*?)</h3>", steps)
    assert len(heads) >= 5, heads
    assert all(re.match(r"\d", h) for h in heads[1:]), heads
    assert "(step" not in steps
    assert re.search(r"\.steps ol\s*\{[^}]*list-style:\s*none", CSS), "no second set of numerals"


def test_a_long_value_wraps_in_the_confirm_facts_list():
    assert re.search(r"\.confirm-facts dd\s*\{[^}]*overflow-wrap:\s*anywhere", CSS)
