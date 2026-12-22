# SPDX-License-Identifier: Apache-2.0
"""One reading of markers and outside links in the console shell (app/templates/base.html, feature_page.html).

  private    Private is the lock in the rail and on the page title, as in the top bar, never the word
  groups     a rail group whose items all carry one marker shows it once, on the group heading
  help menu  Documentation, Help for this page and Report a problem open a new tab and say so, as Home tiles do

Run from tockmox-ui/: python -m pytest tests/test_shell_markers.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_feature_pages import client, feature, main_html, rail, top, world  # noqa: E402,F401
from tests.test_feature_registry import UNTAGGED, preview_client  # noqa: E402

LOCK = re.compile(r'<span class="lock " title="[^"]*" role="img" aria-label="Private">')


def test_private_is_the_lock_in_the_rail_and_on_the_page_title(tmp_path, world):
    t = client(tmp_path, world).get("/f/delivery/flow").text
    rl, m = rail(t), main_html(t)
    assert LOCK.search(rl) and ">Private<" not in rl
    head = m.split('<div class="fp-head">', 1)[1].split("</div>", 1)[0]
    assert LOCK.search(head) and ">Private<" not in head


def test_a_group_of_one_marker_shows_it_once_on_its_heading(tmp_path, world):
    rl = rail(client(tmp_path, world).get("/f/delivery/flow").text)
    assert re.search(r'<span class="rh">[^<]*' + LOCK.pattern, rl)
    assert len(LOCK.findall(rl)) == 1
    assert 'Flow</a>' in rl and 'Board</a>' in rl


def test_a_group_of_one_word_marker_shows_the_word_once_on_its_heading(tmp_path, world):
    f = feature(stability="experimental")
    f.pop("origin")
    rl = rail(client(tmp_path, world, feats={"delivery": f}).get("/f/delivery/flow").text)
    assert re.search(r'<span class="rh">Delivery<span class="fmark"[^>]*>Experimental</span></span>', rl)
    assert rl.count("Experimental") == 1


def test_the_help_menu_outside_links_open_a_new_tab_and_say_so(tmp_path, world):
    t = top(preview_client(tmp_path, world, UNTAGGED).get("/models").text)
    for label in ("Documentation", "Help for this page", "Report a problem"):
        assert re.search(rf'<a href="[^"]+" rel="noopener" target="_blank">{label}<span class="visually-hidden"> \(opens in a new tab\)</span></a>', t), label
