# SPDX-License-Identifier: Apache-2.0
"""A CronJob that has not succeeded for 2 of its intervals reads failed and is counted, even while a retried run is active."""
from app import platform as pm
from app import platform_report as pr
from app.cronexpr import Cron
from tests.test_platform import item

NOW = Cron("0 * * * *").prev_before(1_800_000_000) + 1800     # half an hour past an hourly fire


def test_active_job_with_a_day_old_success_reads_failed_with_the_time():
    it = item(active=True, last_run=NOW - 1800, last_success=NOW - 20 * 3600)
    st, why, _, _ = pm.schedule_state(it, NOW)
    assert st == "failed"
    assert "no success since" in why


def test_failed_state_is_counted_as_a_failing_scheduled_job():
    st, _, _, _ = pm.schedule_state(item(active=True, last_run=NOW - 1800, last_success=NOW - 20 * 3600), NOW)
    assert st in pr.BAD_SCHED


def test_active_job_with_a_recent_success_reads_running():
    it = item(active=True, last_run=NOW - 1800, last_success=NOW - 1800)
    assert pm.schedule_state(it, NOW)[0] == "running"


def test_daily_job_with_no_success_yet_reads_as_before():
    it = item(schedule="15 2 * * *", active=True, last_run=NOW - 1800)
    assert pm.schedule_state(it, NOW)[0] == "running"
