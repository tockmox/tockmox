# SPDX-License-Identifier: Apache-2.0
"""Turning something off asks as shortly as turning it on: what stops, what happens to what people saved, how to get it
back, Turn off and Cancel. What could hurt stays in view, one line each, only where it is true; the rest is one closed
fold away, and nothing the old page said is gone."""
from __future__ import annotations

import re

import pytest

from app import actions as act
from app.capabilities import CATALOG, OFF_DATA, OFF_PANEL
from tests.test_save_flow import GLOBAL, main_of, panel, shown, site

SWITCHABLE = [c.key for c in CATALOG if c.key != "identity"]
NAMES = {c.key: c.name for c in CATALOG}
HURTS = {
    "hardwareTelemetry": (),
    "networkPolicy": ("Nothing keeps the platform's namespaces apart, or limits what Private AI can reach.",),
    "workflowAutomation": ("No job runs, on its schedule or by hand, while it is off.",),
    "aiPlane": ("Nobody can chat, and programs that use the gateway stop working, until it is on again.", "Check your backup first."),
    "notifications": ("No alert reaches your phone, or anywhere else you send them, while it is off.", "Check your backup first."),
    "observability": ("No alert reaches you while it is off.", "The platform and sign-in layers stop updating until you add a "
                      "file. Details names it.", "Hardware telemetry, if it is on, stops updating too.", "Check your backup first."),
    "dataProtection": ("Every VolumeSnapshot and backup ObjectStore is deleted for good, your own too.",
                       "No new backup is made while it is off.",
                       "Websites and programs that use its storage stop, the documentation site too.", "Check your backup first."),
}


def everything_on(tmp_path, **over):
    c, _, _, fg, *_ = site(tmp_path, **over)
    fg.files["main"][GLOBAL] = fg.files["main"][GLOBAL].replace("enabled: false", "enabled: true")
    return c


def box(t):
    m = re.search(r'<div class="confirm-note hurts">(.*?)</div>', main_of(t), flags=re.S)
    return [" ".join(re.sub(r"<[^>]+>", "", p).split()) for p in re.findall(r"<p>(.*?)</p>", m[1], flags=re.S)] if m else []


def fold(t):
    f = main_of(t)
    assert f.count("<details") == 1 and "<details open" not in f
    return " ".join(re.sub(r"<[^>]+>", " ", f.split("<details", 1)[1].split("</details>", 1)[0]).split()).replace("&#39;", "'")


@pytest.mark.parametrize("cap", SWITCHABLE)
def test_the_panel_is_short_and_shows_only_what_could_hurt(tmp_path, cap):
    c = everything_on(tmp_path)
    t = panel(c, cap, "false").replace("&#39;", "'")
    see = shown(t)
    assert f"Turn {NAMES[cap]} off?" in see and "This removes" in see and "You can turn it on again in Settings." in see
    assert tuple(b.replace("&#39;", "'") for b in box(t)) == HURTS[cap]
    before = main_of(t).split("<form", 1)[0]
    lines = re.findall(r"^  <p>", before, flags=re.M)
    assert len(lines) == 3, "three lines, no more"
    assert re.search(r'<button class="btn" type="submit">Turn off</button>\s*<a class="btn-ghost" href="[^"]+">Cancel</a>', t)
    for word in ("Target", "What happens", "Undo", "approves this change", "sign in again", "It lands in", "global.yaml"):
        assert word not in see and word in fold(t), word


@pytest.mark.parametrize("cap", SWITCHABLE)
def test_nothing_the_page_said_before_is_lost(tmp_path, cap):
    c = everything_on(tmp_path)
    t = panel(c, cap, "false").replace("&#39;", "'")
    everything = fold(t)
    if cap in OFF_DATA:
        stays, deleted, also = OFF_DATA[cap]
        for words in (stays, deleted or "Nothing you saved.", also):
            assert words in everything, words
        assert "This page cannot tell whether you have one" in everything + " ".join(box(t)) + shown(t)
        assert "Check your backup first" in everything + shown(t)
    assert ("What is deleted does not come back" in everything) is (cap in ("dataProtection", "observability"))


@pytest.mark.parametrize("cap", SWITCHABLE)
def test_the_name_is_asked_where_it_was_and_nowhere_else(tmp_path, cap):
    c = everything_on(tmp_path)
    assert (f"Type {NAMES[cap]} to go on" in shown(panel(c, cap, "false"))) is (cap in OFF_DATA)


def test_something_deleted_is_never_called_kept():
    for cap, (stays, deleted, also) in OFF_DATA.items():
        _, kept, hurts, _ = OFF_PANEL[cap]
        assert ("Nothing you saved is deleted" in kept) is (not deleted), cap
        assert not deleted or "are deleted" in kept or any("deleted for good" in h for h in hurts), cap
        assert not also or hurts, f"{cap}: what stops while it is off is in view"
    assert set(OFF_PANEL) == set(NAMES)


def test_hardware_telemetry_has_no_box_and_names_its_alerts_in_the_first_line(tmp_path):
    t = panel(everything_on(tmp_path), "hardwareTelemetry", "false")
    assert "This removes disk health and readings from your network hardware, and any alert you set on them." in shown(t)
    assert "hurts" not in main_of(t)


def test_every_line_in_the_box_is_short():
    assert all(len(h) <= 95 for _, _, hurts, _ in OFF_PANEL.values() for h in hurts)


def test_the_console_feature_reads_the_same_way(tmp_path):
    c = everything_on(tmp_path)
    see = shown(panel(c, "platform", "false", kind="set-feature"))
    assert "This removes the Platform area" in see and "Nothing you saved is deleted." in see and "Undo" not in see


def test_a_proposal_says_who_is_next_and_still_warns(tmp_path):
    c = everything_on(tmp_path, selfApproval="never")
    t = panel(c, "dataProtection", "false").replace("&#39;", "'")
    see = shown(t)
    assert "Propose turning Backups and restores off?" in see and ">Propose<" in t and "another administrator" in see
    assert tuple(box(t)) == HURTS["dataProtection"]


def test_approve_and_revert_are_as_they_were(tmp_path):
    c = everything_on(tmp_path)
    from tests import test_changes as tc
    t = c.get(f"/actions/confirm?kind=approve-change&number=7&head={tc.H1}").text
    see = re.sub(r"<[^>]+>", " ", main_of(t))
    assert "What happens" in see and "in your name" in see and 'class="confirm-note hurts"' not in t
