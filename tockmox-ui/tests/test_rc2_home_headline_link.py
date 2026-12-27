# SPDX-License-Identifier: Apache-2.0
"""Home in a trouble state: the part name inside the headline is the link to its status page, and there is no chips line."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.test_charts import ALL, PromWorld, app_obj, make_client  # noqa: E402


def trouble_home(tmp_path):
    w = PromWorld()
    w.apps = [app_obj(f"tockmox-{x}", path=f"charts/tockmox-{x}") for x in ALL] + [app_obj("forgejo"), app_obj("forgejo-backup", health="Degraded")]
    for a in w.apps[-2:]:
        a["spec"]["destination"] = {"namespace": "forgejo"}
    return make_client(tmp_path, w, groups=["tockmox-admins"]).get("/").text


def test_the_headline_part_name_is_the_link_to_its_status_page(tmp_path):
    t = trouble_home(tmp_path)
    h1 = t.split('<h1 id="verdict-h">', 1)[1].split("</h1>", 1)[0]
    assert re.match(r'<a href="/status/site-forgejo">Forgejo</a> has a problem: ', h1)
    assert re.sub(r"<[^>]+>", "", h1).startswith("Forgejo has a problem: forgejo-backup is not healthy.")


def test_no_chips_element_is_left_under_the_headline(tmp_path):
    t = trouble_home(tmp_path)
    assert not re.search(r'class="[^"]*\bchips\b', t.split("<main", 1)[1].split("</main>", 1)[0])
