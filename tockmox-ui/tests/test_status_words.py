# SPDX-License-Identifier: Apache-2.0
"""Status in plain words, and Home's line in the colour of what Home says.

  list     each row leads with a sentence, then one next step; a rule's name and Argo CD's own words are under Details
  apps     an application stuck deleting, or not checked for long, says so and since when
  home     the line under the verdict has the state's colour: green only when Home says all is well"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import stack
from tests.test_charts import adm
from tests.test_status_api import World, app_obj

CSS = (Path(__file__).resolve().parents[1] / "app" / "static" / "app.css").read_text()
SAYS = "Database apps/notes-db is not being watched"


@pytest.fixture
def world():
    return World()


def iso(ago):
    return datetime.fromtimestamp(time.time() - ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def day(ago):
    d = datetime.fromtimestamp(time.time() - ago, timezone.utc)
    return f"{d.day} {d.strftime('%b')}"


def _reading(data):
    from types import SimpleNamespace
    return SimpleNamespace(data=data, state="ok", reason="", fetched_at=time.time())


def deleting(name, ago, **kw):
    a = app_obj(name, **kw)
    a["metadata"]["deletionTimestamp"] = iso(ago)
    return a


def row(t, part):
    body = t.split('<table class="parts-table id-table" role="table">', 1)[1].split("</table>", 1)[0]
    return next(r for r in body.split("<tr role=\"row\">") if f">{part}</a>" in r)


def seen(r):
    r = re.sub(r"<details.*?</details>", "", r, flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", r).split())


def listing(tmp_path, world):
    return adm(tmp_path, world).get("/status?view=list&only=problems").text


def alert(world, name="TockmoxCNPGScrapeTargetAbsent", summary=SAYS, **labels):
    world.alerts.append({"labels": {"alertname": name, "severity": "warning", "tockmox_component": "databases", **labels},
                         "annotations": {"summary": summary} if summary else {}, "startsAt": iso(2400)})


def test_an_alerts_own_sentence_leads_and_its_rule_is_under_details(tmp_path, world):
    alert(world)
    r = row(listing(tmp_path, world), "Databases")
    assert SAYS + "." in seen(r) and "TockmoxCNPG" not in seen(r)
    assert "TockmoxCNPGScrapeTargetAbsent" in r.split("<details", 1)[1]
    assert re.search(r'<a [^>]*href="[^"]+"[^>]*>(What to do|Open this part)', r)


def test_an_alert_with_no_sentence_still_names_itself(tmp_path, world):
    alert(world, summary="")
    assert "TockmoxCNPGScrapeTargetAbsent" in seen(row(listing(tmp_path, world), "Databases"))


def test_the_words_of_an_alert_are_text_not_markup(tmp_path, world):
    alert(world, summary="<script>x</script>")
    assert "<script>x" not in listing(tmp_path, world)


def test_an_application_stuck_deleting_says_so_and_since_when(tmp_path, world):
    world.apps.append(deleting("drill-child", 86400 * 40, reconciled_ago=86400 * 40))
    r = row(listing(tmp_path, world), "Drill child")
    assert f"drill-child has been stuck deleting since {day(86400 * 40)}." in seen(r) and "40d" in seen(r)
    assert "Synced" not in seen(r)


def test_an_application_not_checked_for_long_says_so(tmp_path, world):
    world.apps.append(app_obj("notes", reconciled_ago=86400 * 9))
    r = row(listing(tmp_path, world), "Notes")
    assert f"Argo CD has not checked notes since {day(86400 * 9)}." in seen(r) and "last known" in r


def test_an_application_never_checked_gives_no_date(tmp_path, world):
    world.apps.append(app_obj("notes", reconciled_ago=None))
    assert "Argo CD has not checked notes yet." in seen(row(listing(tmp_path, world), "Notes"))


@pytest.mark.parametrize("kw,says", [
    ({"health": "Degraded"}, "notes is not healthy."), ({"health": "Missing"}, "Something notes needs is not in the cluster."),
    ({"sync": "OutOfSync"}, "notes does not match what Git says."), ({"health": "Progressing"}, "notes is still starting or updating."),
    ({"health": "Suspended"}, "notes is paused."), ({"health": "Unknown"}, "Argo CD cannot tell whether notes is healthy.")])
def test_every_application_state_has_a_sentence(tmp_path, world, kw, says):
    world.apps.append(app_obj("notes", **kw))
    assert says in seen(row(listing(tmp_path, world), "Notes"))


def test_a_deletion_that_just_started_is_no_trouble(tmp_path, world):
    world.apps.append(deleting("notes", 60))
    assert ">Notes</a>" not in listing(tmp_path, world)
    world.apps[-1] = deleting("notes", 3600)
    c = adm(tmp_path, world)
    assert "stuck deleting since" in c.get("/status/site-notes").text, "even while Argo CD still looks at it"


def test_the_drawer_leads_with_the_sentence_and_keeps_the_facts(tmp_path, world):
    alert(world)
    t = adm(tmp_path, world).get("/status/databases").text.split("<aside", 1)[1]
    li = t.split('class="plain sigs"')[1].split("</li>")[0]
    assert li.index(SAYS) < li.index("TockmoxCNPGScrapeTargetAbsent")


def rule_of(t):
    return re.search(r'<hr class="home-rule([^"]*)">', t).group(1).split()


def test_homes_line_has_the_colour_of_what_home_says(tmp_path, world):
    assert rule_of(adm(tmp_path, world).get("/").text) == ["st-ok"]
    alert(world)
    t = adm(tmp_path, world).get("/").text
    assert rule_of(t) == ["st-warning"] and SAYS in t
    world.apps.append(app_obj("notes", health="Degraded"))
    t = adm(tmp_path, world).get("/").text
    assert rule_of(t) == ["st-critical"] and "Notes has a problem: notes is not healthy." in re.sub(r"<[^>]+>", "", t)
    for st in ("warning", "critical", "unknown"):
        assert re.search(r"\.home-rule\.st-%s\s*\{[^}]*var\(--st-%s\)" % (st, st), CSS)


def test_nothing_but_a_to_do_keeps_the_line_green():
    assert stack.rule_state({"state": stack.WARN, "todo": {"lead": "x"}}) == stack.OK
    assert stack.rule_state({"state": stack.UNKNOWN, "todo": {}}) == stack.UNKNOWN


@pytest.mark.parametrize("health, state, adds", [("Degraded", "critical", ", and is not healthy."), ("Unknown", "unknown", "."),
                                                 ("Healthy", "warning", ".")])
def test_stuck_deleting_never_softens_a_worse_state(tmp_path, world, health, state, adds):
    world.apps.append(deleting("notes", 86400 * 3, health=health))
    t = adm(tmp_path, world).get("/status/site-notes").text
    assert f"notes has been stuck deleting since {day(86400 * 3)}{adds}" in t
    r = stack.place(stack.load(), {"apps": _reading([dict(name="notes", sync="Synced", health=health, reconciledAt=time.time(),
                                                          deleting=time.time() - 86400)])})
    assert [x["state"] for p in r.by_id.values() for x in p.signals if x["source"] == "apps"] == [state]
