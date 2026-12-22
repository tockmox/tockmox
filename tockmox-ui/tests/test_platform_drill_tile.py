# SPDX-License-Identifier: Apache-2.0
"""Platform › Overview: a restore-drill tile counts the drills whose newest run succeeded and names each one that
failed or has no readable run by the label the Schedule rows show."""
from tests.proto_support import _secret, world  # noqa: F401  (fixtures)
from tests.test_platform import doc_with_platform, healthy_signals
from tests.test_platform_schedule_outcomes import NOW, Cron, DAILY, client, cronworkflow, workflow


def tile(page, tid):
    i = page.index(f'id="tile-{tid}"')
    return page[i:page.index("</li>", i)]


def test_three_drills_are_counted_and_the_failed_one_is_named_by_its_label(world):
    healthy_signals(world)
    prev = Cron(DAILY).prev_before(NOW)
    cws = [cronworkflow("restore-drill-a", last=prev, protects="Sign-in database"),
           cronworkflow("restore-drill-b", last=prev, protects="Chat history"),
           cronworkflow("restore-drill-c", last=prev, protects="Scanned documents")]
    wfs = [workflow("restore-drill-a", scheduled=prev, finished=prev + 60),
           workflow("restore-drill-b", scheduled=prev, phase="Failed", finished=prev + 60),
           workflow("restore-drill-c", scheduled=prev, phase="Running")]
    t = tile(client(world, doc_with_platform(), cws, wfs).get("/platform").text, "drills")
    assert "1 of 3 succeeded" in t
    assert "Failed: Chat history" in t and "st-critical" in t
    assert "Sign-in database" not in t and "Scanned documents" not in t
    assert "1 running" in t


def test_no_drill_cronworkflows_means_no_drill_tile(world):
    healthy_signals(world)
    prev = Cron(DAILY).prev_before(NOW)
    cws = [cronworkflow("nightly-report", last=prev)]
    wfs = [workflow("nightly-report", scheduled=prev, finished=prev + 60)]
    page = client(world, doc_with_platform(), cws, wfs).get("/platform").text
    assert 'id="tile-drills"' not in page


def test_the_tile_uses_the_label_not_the_job_name(world):
    healthy_signals(world)
    prev = Cron(DAILY).prev_before(NOW)
    cws = [cronworkflow("restore-drill-identity", last=prev, protects="Sign-in database")]
    wfs = [workflow("restore-drill-identity", scheduled=prev, phase="Failed", finished=prev + 60)]
    t = tile(client(world, doc_with_platform(), cws, wfs).get("/platform").text, "drills")
    assert "Failed: Sign-in database" in t
    assert "restore-drill-identity" not in t
