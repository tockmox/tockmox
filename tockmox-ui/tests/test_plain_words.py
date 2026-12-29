# SPDX-License-Identifier: Apache-2.0
"""The console says things once, and in words a new owner knows.

  silent source   Home, the pill and Status say one time that the console cannot check, name the source, and lead to
                  "If something is down"; a problem somebody can see still leads
  inference node  a row says what is wrong with the node, never only its name
  Status          no wave numbers, no bands, CRDs or scrape targets, outside the trend cards
  Settings        a switch left off reads Off, without a question mark; what Argo CD named is in the fold
  account button  its spoken name holds the words it shows

Run from tockmox-ui/: python -m pytest tests/test_plain_words.py
"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import stack  # noqa: E402
from tests import test_actions as base  # noqa: E402
from tests import test_changes as tc  # noqa: E402
from tests import test_settings_page as sp  # noqa: E402
from tests.test_stack import ALL, R, World, alert, app_obj, layer, make_client, place, readings  # noqa: E402

SILENT = ("kube", "prometheus", "alertmanager")


def page(tmp_path, path="/", down=(), alerts=(), groups=("tockmox-admins",)):
    w = World()
    w.apps = [app_obj(f"tockmox-{x}", path=f"charts/tockmox-{x}") for x in ALL]
    w.alerts += alerts
    w.down |= set(down)
    return make_client(tmp_path, w, groups=list(groups)).get(path).text


def words(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split()).replace("&#39;", "'")


def verdict(t):
    return words(t.split('aria-labelledby="verdict-h">', 1)[1].split("</section>", 1)[0])


# ------------------------------------------------------------ a silent source

def test_when_nothing_can_be_checked_home_says_so_once(tmp_path):
    t = page(tmp_path, down=SILENT)
    v = verdict(t)
    assert v.startswith("The console cannot check the platform right now. No usable answer from ")
    assert "Prometheus" in v and "Alertmanager" in v and "Your apps may still work." in v
    assert "other part" not in v and "Admission guardrails" not in v
    assert '<a href="/recovery">If something is down</a>' in t
    assert 'aria-label="Cannot check the platform. Open Status."' in t and "hpill st-unknown" in t


def test_status_gives_the_one_reason_and_where_to_go(tmp_path):
    head = page(tmp_path, "/status", down=SILENT).split('class="page-head"', 1)[1].split('class="stack-tools"', 1)[0]
    w = words(head)
    assert w.count("The console cannot check the platform right now.") == 1 and w.count("No usable answer from") == 1
    assert "parts need a look" not in w and "0 of" not in w and 'href="/recovery"' in head


def test_one_silent_source_of_several_is_one_sentence_too(tmp_path):
    t = page(tmp_path, down=["alertmanager"])
    v = verdict(t)
    assert re.match(r"The console cannot check \d+ parts right now. Everything else is running. No usable answer from Alertmanager\.", v), v
    w = words(page(tmp_path, "/status", down=["alertmanager"]).split('class="page-head"', 1)[1].split('class="stack-tools"', 1)[0])
    assert "No usable answer from Alertmanager, so" in w and "parts read Unknown." in w


def test_a_problem_somebody_can_see_still_leads():
    pl = place(readings(apps=[layer(x, health="Degraded" if x == "platform" else "Healthy") for x in ALL], am_state="unknown"))
    assert stack.unseen(pl) is None
    assert stack.home(pl)["sentence"].startswith("Platform layer has a problem") and stack.home(pl)["note"] == ""


def test_what_else_is_wrong_is_still_counted_beside_a_silent_source():
    rd = readings(nodes=[{"name": "n1", "ready": "Ready", "version": "v1"}], am_state="unknown",
                  apps=[layer(x, sync="OutOfSync" if x == "crds" else "Synced") for x in ALL])
    h = stack.home(place(rd))
    assert h["sentence"].endswith("1 other part needs a look."), h["sentence"]


def test_a_part_that_alone_cannot_be_checked_is_named_without_the_sources_own_words():
    pl = place(readings(nodes=[]))
    assert stack.unseen(pl) is None
    assert stack.home(pl)["sentence"] == "Cluster nodes cannot be checked. Everything else is running."


def test_everything_answering_says_nothing_of_it(tmp_path):
    assert stack.unseen(place(readings())) is None
    assert "cannot check" not in page(tmp_path).lower() and "/recovery" in page(tmp_path)      # only in the Help menu
    assert "All 5 sources answered" in words(page(tmp_path, "/status")) or "sources answered" in words(page(tmp_path, "/status"))


# ------------------------------------------------------------ an inference node

@pytest.mark.parametrize("node,says", [
    ({"state": "unknown", "why": "nothing measures this node"}, "The console cannot tell whether Alpha is healthy."),
    ({"state": "critical", "why": "engine: probe failing"}, "Alpha: engine: probe failing."),
    ({"state": "critical"}, "Alpha is not healthy."), ({"state": "warning"}, "Alpha needs a look."),
])
def test_an_inference_node_row_is_a_sentence(node, says):
    rd = dict(readings(), inference_nodes=R("Inference nodes", "ok", [{"id": "alpha", "name": "Alpha", **node}]))
    w = place(rd).by_id["inference-nodes"].wrong[0]
    assert w["say"] == says and w["what"] == "Alpha" and w["detail"] == node.get("why", "")


# ------------------------------------------------------------ Status in plain words

@pytest.mark.parametrize("path", ["/status", "/status?view=list", "/status/argocd", "/status/crds"])
def test_status_speaks_plainly(tmp_path, path):
    main = page(tmp_path, path).split("<main", 1)[1].split("</main>", 1)[0]
    # the trend cards keep the names of the Grafana panels they open
    cards, rest = main.split('id="healthy-h"', 1)
    main = words(cards.split('class="trends', 1)[0] + rest)
    for w in (r"\bwaves?\b", r"\b[Bb]ands?\b", r"[Ss]crape targets?", r"Sources, as read", r"\b1 nodes\b"):
        assert not re.search(w, main), (w, re.search(f".{{0,40}}{w}.{{0,40}}", main))
    assert "CRDs" not in main or path == "/status/crds"
    assert "Kubernetes extensions" in main and "What each source said" in main


def test_a_site_may_still_give_a_band_a_wave():
    doc = {"version": 1, "bands": [{"id": "x", "name": "X", "wave": 3, "parts": [{"id": "p", "name": "P", "alerts": ["P*"]}]}]}
    assert stack.parse(doc).bands[0].wave == "3"


# ------------------------------------------------------------ Settings

def settings(tmp_path, telemetry_on=False, runs=()):
    """The Settings page and the row of Hardware telemetry; runs: the workloads Argo CD reports in its layer."""
    app = app_obj("tockmox-exporters", path="charts/tockmox-exporters")
    app["status"]["resources"] = [{"kind": k, "name": n} for k, n in runs]
    text = sp.GLOBAL_TEXT.replace("enabled: false", f"enabled: {str(telemetry_on).lower()}", 1)
    c, *_ = base.console(tmp_path, actions=tc.actions_on(tmp_path), forge=sp.forge(**{sp.GLOBAL: text}).handler, apps=[app],
                         extra={"capabilities": {"hardwareTelemetry": telemetry_on}})
    t = c.get("/platform/settings").text
    return t, re.search(r'<th scope="row" role="rowheader">Hardware telemetry</th>.*?</tr>', t, re.S).group(0)


def deployed(row):
    return re.search(r'data-label="Deployed">(.*?)</td>', row, re.S).group(1)


def test_a_switch_left_off_reads_off_and_its_workloads_are_in_the_fold(tmp_path):
    t, row = settings(tmp_path)
    assert words(deployed(row)) == "Off" and "st-unknown" not in deployed(row)
    assert "tockmox-exporters deploys none of its workloads" in t.split("<summary>Show where these are set, and what runs</summary>", 1)[1]


def test_a_switch_that_does_not_match_still_says_so_with_why(tmp_path):
    w = words(deployed(settings(tmp_path, telemetry_on=True)[1]))
    assert "Not deployed" in w and "Disagrees" in w and "deploys none of its workloads" in w
    w = words(deployed(settings(tmp_path, runs=[("DaemonSet", "tockmox-smartctl-exporter")])[1]))
    assert "Running" in w and "Disagrees" in w and "tockmox-smartctl-exporter" in w


def test_a_switch_nobody_can_check_is_unknown_never_off(tmp_path):
    t = sp.page(tmp_path)[0].get("/platform/settings").text
    row = re.search(r'<th scope="row" role="rowheader">Hardware telemetry</th>.*?</tr>', t, re.S).group(0)
    assert words(deployed(row)).startswith("Unknown no Argo CD application deploys")


# ------------------------------------------------------------ buttons

def test_the_account_buttons_spoken_name_holds_the_words_it_shows(tmp_path):
    t = page(tmp_path)
    label, inside = re.search(r'<summary aria-label="(Account: [^"]*)">(.*?)</summary>', t, re.S).groups()
    seen = " ".join(re.sub(r"<[^>]+>", "", inside).split())           # as it reads with no tags: "SR Sam", never "SRSam"
    assert seen and seen in label, (seen, label)


def test_turn_off_wears_the_red_outline_and_turn_on_does_not(tmp_path):
    c, _ = sp.page(tmp_path)
    ask = "/actions/confirm?kind=set-capability&capability={}&enabled={}"
    assert '<button class="btn-ghost danger" type="submit">Turn off</button>' in c.get(ask.format("aiPlane", "false")).text
    assert '<button class="btn" type="submit">Turn on</button>' in c.get(ask.format("hardwareTelemetry", "true")).text
