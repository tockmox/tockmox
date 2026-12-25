# SPDX-License-Identifier: Apache-2.0
"""Platform pages: a role's health comes first, the primary pill is defined, and Off is a plain grey tag."""
import re
from pathlib import Path

from tests.proto_support import _secret, world  # noqa: F401  (fixtures)
from tests.test_feature_pages import client, feature
from tests.test_platform import healthy_signals
from tests.test_platform_role_report import live_client

CSS = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.css").read_text()


def test_the_role_page_draws_its_health_first(world):
    healthy_signals(world)
    t = live_client(world).get("/platform/agents/incident").text
    at = [t.find(f'id="{b}"') for b in ("rb-health", "rb-watches", "rb-logged", "rb-open")]
    assert all(i > 0 for i in at) and at == sorted(at), at


def test_the_role_blocks_run_four_across_from_1200px_and_two_by_two_below():
    assert re.search(r"\.role-blocks\.four\s*\{[^}]*repeat\(2,", CSS)
    assert re.search(r"@media \(min-width: 1200px\)\s*\{\s*\.role-blocks\.four\s*\{[^}]*repeat\(4,", CSS)


def test_the_primary_pill_is_defined():
    assert re.search(r"\.pill\.primary\s*\{[^}]*background:", CSS)


def test_off_on_capabilities_is_a_plain_grey_tag_with_no_question_mark(tmp_path, world):
    x = feature(stability="experimental")
    x.pop("origin")
    t = client(tmp_path, world, feats={"delivery": x}).get("/platform/settings").text
    assert '<span class="tag-off">Off</span>' in t
    assert "<span>Off</span>" not in t                       # a badge's word sits in a bare span; the old Off was one
    assert re.search(r"\.tag-off\s*\{[^}]*--tx-text-muted", CSS)
