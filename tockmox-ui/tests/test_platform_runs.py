# SPDX-License-Identifier: Apache-2.0
"""The Organization page says what each role's agent did, from its specialists' runs.

  agent       the newest run of the role's built specialists: when, what started it and how it ended; a ledger with no
              run for the role never hides them, and a source that did not answer never reads healthy
  schedules   the specialist host's own schedules are scheduled work, so a role that has one is not "Not started"
  catalog     the specialists the product ships as built

Run from tockmox-ui/: python -m pytest tests/test_platform_runs.py
"""
import os
import re
import sys
import time

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import config as cfgmod  # noqa: E402
from app import platform as pm  # noqa: E402
from app.cronexpr import Cron  # noqa: E402
from app.main import Transports, create_app  # noqa: E402
from tests.proto_support import World, _secret  # noqa: E402,F401
from tests.test_platform import doc_with_platform, login_as  # noqa: E402

HOUR, DAY = 3600, 86400
WEEKLY, DAILY, MONTHLY = "33 5 * * 1", "53 5 * * *", "11 6 1 * *"
# (id, accountable role, schedules)
HOSTED = [("capacity-analyst", "capacity-manager", [{"cron": WEEKLY, "tz": "UTC", "op": "_review"}]),
          ("supplier-watch", "supplier-manager", [{"cron": WEEKLY, "tz": "UTC", "op": "_review"}]),
          ("continuity-checker", "continuity-manager", [{"cron": DAILY, "tz": "UTC", "op": "sweep"}]),
          ("risk-register", "risk-and-compliance-manager", [{"cron": MONTHLY, "tz": "UTC", "op": "review"}]),
          ("task-clerk", "scrum-master", [{"every": "10m", "op": "_refresh"}]),
          ("cost-reporter", "finance-manager", []), ("upgrade-triager", "change-manager", []),
          ("board-renderer", "scrum-master", []), ("closeout-clerk", "scrum-master", [])]


def hour_end(t):
    """The end of the clock hour that holds t, as Prometheus' hourly steps give it."""
    return (int(t - 1) // HOUR + 1) * HOUR


class Host(World):
    """World plus a specialist host: its index, and the call counts Prometheus holds for it."""

    def __init__(self, hosted=HOSTED):
        super().__init__()
        self.index = {"version": 1, "specialists": [
            {"id": i, "title": i.replace("-", " ").title(), "version": "1.0.0", "status": "observe", "owner_role": o,
             "served": True, "triggers": {"events": [], "schedules": s}} for i, o, s in hosted]}
        self.newest, self.hour, self.day, self.scraped, self.jobs = {}, {}, {}, True, None

    def ran(self, sid, op, outcome, caller, at, n=1):
        k, now = (sid, op, outcome, caller), time.time()
        self.newest[k] = max(self.newest.get(k, 0), min(hour_end(at), int(now) // HOUR * HOUR))
        if now - at < HOUR:
            self.hour[k] = self.hour.get(k, 0) + n
        if now - at < DAY:
            self.day[k] = self.day.get(k, 0) + n

    def prom(self, req):
        q = req.url.params.get("query", "")
        if "prometheus" not in self.down and ("specialist_calls_total" in q or q.startswith('up{job="specialist-host"}')):
            if q.startswith("up{"):
                rows = [({"job": "specialist-host"}, 1)] if self.scraped else []
            else:
                got = self.newest if "[14d:1h]" in q else self.day if "[1d:1h]" in q else self.hour if "offset 1h" in q else {}
                rows = [(dict(zip(("specialist", "op", "outcome", "caller"), k)), v) for k, v in got.items()]
            return httpx.Response(200, json={"status": "success", "data": {"resultType": "vector", "result": [
                {"metric": m, "value": [time.time(), str(v)]} for m, v in rows]}})
        return self.handler("prometheus")(req)

    def specialists(self, req):
        if "host" in self.down:
            raise httpx.ConnectError("refused", request=req)
        if req.method == "GET":
            return httpx.Response(200, json=self.index)
        return httpx.Response(200, json={"outcome": "ok", "count": 0, "records": []})

    def client(self):
        opts = {"specialistsUrl": "https://specialists.test"}
        if self.jobs is not None:
            opts["ledgerUrl"] = "http://ledger.test"
        s = cfgmod.parse(doc_with_platform(**opts))

        def ledger(req):
            if "ledger" in self.down:
                raise httpx.ConnectError("refused", request=req)
            return httpx.Response(200, json={"jobs": self.jobs or []})
        tp = Transports(kube=httpx.MockTransport(self.handler("kube")), prometheus=httpx.MockTransport(self.prom),
                        alertmanager=httpx.MockTransport(self.handler("alertmanager")), ledger=httpx.MockTransport(ledger),
                        specialists=httpx.MockTransport(self.specialists))
        c = TestClient(create_app(s, tp, notes_path=os.path.join(ROOT, "tests", "fixtures", "none.md")), follow_redirects=False)
        login_as(c, s, ["tockmox-admins"])
        return c


def words(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def row(c, team, name):
    """The role's row on the Organization page in words, or None when it is folded away."""
    t = c.get(f"/platform/organization?team={team}").text
    for r in re.findall(r"<tr class=.*?</tr>", t, re.S):
        if f">{name}</a>" in r:
            return words(r)
    assert name in t, f"{name} is on neither list"
    return None


@pytest.fixture
def host():
    return Host()


def last(cron):
    return Cron(cron, "UTC").prev_before(time.time())


# ------------------------------------------------------------ the agent column

def test_a_role_whose_specialist_ran_on_its_schedule_is_working(host):
    host.jobs = [{"id": "j-1", "profile": "research", "status": "completed", "created": time.time()}]   # none for a role
    host.ran("capacity-analyst", "_review", "ok", "schedule", last(WEEKLY) + 20)
    r = row(host.client(), "run", "Capacity Manager")
    assert "Working" in r and "on its schedule: Capacity Analyst, finished" in r
    assert "Never run" not in r and "1 deployed" in r


def test_a_role_with_only_a_host_schedule_is_not_folded_under_not_started(host):
    host.ran("supplier-watch", "_review", "ok", "schedule", last(WEEKLY) + 20)
    r = row(host.client(), "change", "Supplier Manager")
    assert r and "Not started" not in r and "Working" in r and "1 deployed" in r


def test_an_asked_agent_says_it_was_asked(host):
    host.ran("cost-reporter", "spend", "ok", "client", time.time() - 2 * DAY)
    r = row(host.client(), "improve", "Finance Manager")
    assert "Working" in r and "when asked: Cost Reporter, finished" in r


def test_a_working_agent_without_a_live_check_is_not_called_not_started(host):
    host.index["specialists"] += [{"id": i, "served": True, "owner_role": "x", "triggers": {"schedules": []}} for i in ("librarian", "knowledge-steward")]
    host.ran("librarian", "ask", "answered", "client", time.time() - 2 * DAY)
    r = row(host.client(), "improve", "Knowledge Manager")
    assert "No live check" in r and "Working" in r and "Not started" not in r


def test_a_built_agent_nobody_asked_lately_is_on_call_not_healthy(host):
    r = row(host.client(), "improve", "Finance Manager")
    assert "On call" in r and "Working" not in r and "not asked in the last 14 days" in r
    host.ran("cost-reporter", "spend", "ok", "client", time.time() - 9 * DAY)
    r = row(host.client(), "improve", "Finance Manager")
    assert "On call" in r and "not asked in the last 7 days" in r and "Last run" in r


def test_a_turned_away_caller_is_not_a_run(host):
    host.ran("cost-reporter", "spend", "refused", "client", time.time() - HOUR / 2)
    assert "On call" in row(host.client(), "improve", "Finance Manager")


def test_a_failed_newest_run_reads_failing_and_an_older_failure_does_not(host):
    host.ran("continuity-checker", "sweep", "failed", "schedule", last(DAILY) + 20)
    host.ran("continuity-checker", "sweep", "ok", "schedule", last(DAILY) - DAY + 20)
    r = row(host.client(), "run", "Continuity Manager")
    assert "Failing" in r and "Last run failed" not in r and "its newest scheduled run failed" in r
    other = Host()
    other.ran("continuity-checker", "sweep", "ok", "schedule", last(DAILY) + 20)
    other.ran("continuity-checker", "sweep", "failed", "schedule", last(DAILY) - DAY + 20)
    assert "Working" in row(other.client(), "run", "Continuity Manager")


@pytest.mark.parametrize("outcome,says", [("partial", "finished only part of its work"), ("refused", "was refused")])
def test_a_scheduled_run_that_did_not_do_its_work_needs_a_look(host, outcome, says):
    host.ran("continuity-checker", "sweep", outcome, "schedule", last(DAILY) + 20)
    r = row(host.client(), "run", "Continuity Manager")
    assert "Needs a look" in r and says in r and "Working" not in r


def test_a_few_failures_among_many_calls_is_working_and_many_is_not(host):
    now = time.time() - 60
    host.ran("task-clerk", "_refresh", "ok", "schedule", now, 6)
    host.ran("task-clerk", "get_card", "found", "client", now, 500)
    host.ran("task-clerk", "propose_edit", "failed", "client", now, 2)
    assert "Working" in row(host.client(), "change", "Scrum Master")
    host.ran("task-clerk", "propose_edit", "failed", "client", now, 200)
    r = row(host.client(), "change", "Scrum Master")
    assert "Needs a look" in r and "Working" not in r


def test_a_schedule_that_stopped_reads_missed(host):
    host.ran("continuity-checker", "sweep", "ok", "schedule", last(DAILY) - 3 * DAY + 20)
    r = row(host.client(), "run", "Continuity Manager")
    assert "Missed a run" in r and "Working" not in r


def test_a_monthly_schedule_is_never_run_or_not_due_and_never_healthy(host):
    r = row(host.client(), "improve", "Risk and Compliance Manager")
    assert r and ("Not due yet" in r or "No run seen" in r) and "Working" not in r and "Healthy" not in r


def test_no_specialist_built_reads_not_built(host):
    t = host.client().get("/platform/organization?team=improve").text
    fold = words(t.split('<details class="fold">', 1)[1])
    assert "Architect" in fold and "Agent: not built" in fold


def test_built_and_not_served_reads_off_and_partly_off(host):
    host.index["specialists"] = [s for s in host.index["specialists"] if s["id"] not in ("cost-reporter", "closeout-clerk")]
    c = host.client()
    assert "does not serve it" in row(c, "improve", "Finance Manager")
    assert "Partly off" in row(c, "change", "Scrum Master")          # two of its three are served


# ------------------------------------------------------------ a source that is out

@pytest.mark.parametrize("out", ["prometheus", "host", "unscraped"])
def test_what_was_not_read_is_unknown(host, out):
    host.ran("supplier-watch", "_review", "ok", "schedule", last(WEEKLY) + 20)
    if out == "unscraped":
        host.scraped = False
    else:
        host.down.add(out)
    r = row(host.client(), "change", "Supplier Manager")
    assert r and "Unknown" in r and "Working" not in r and "On call" not in r and "Not started" not in r


def practice(c, team, name):
    """The Practice cell of the role's row: its word and its reason."""
    t = c.get(f"/platform/organization?team={team}").text
    r = next(r for r in re.findall(r"<tr class=.*?</tr>", t, re.S) if f">{name}</a>" in r)
    return words(re.findall(r"<td>.*?</td>", r, re.S)[0])


def healthy_signals(host, role):
    for a in pm.load_catalog().all():
        if a.id == role:
            for s in a.signals:
                host.series[s.query] = [({}, 0)]


def test_healthy_signals_do_not_hide_a_specialist_host_that_is_down(host):
    healthy_signals(host, "assets")
    host.index["specialists"] += [{"id": i, "served": True, "owner_role": o, "triggers": {"schedules": s}} for i, o, s in (
        ("cluster-operator", "configuration-and-asset-manager", [{"every": "10m", "op": "_sweep"}]), ("gitops-engineer", "x", []))]
    host.ran("cluster-operator", "_sweep", "noop", "schedule", time.time() - 60, 6)
    assert practice(host.client(), "change", "Configuration and Asset Manager").startswith("OK")
    host.down.add("host")
    p = practice(host.client(), "change", "Configuration and Asset Manager")
    assert p.startswith("Unknown") and "the specialist host did not answer" in p.lower() and "healthy" not in p


def test_a_team_lead_whose_own_schedule_was_never_seen_does_not_make_the_team_read_ok(host):
    host.index["specialists"] = [{"id": "improvement-analyst", "served": True, "owner_role": "improvement-manager",
                                  "triggers": {"schedules": [{"cron": DAILY, "tz": "UTC", "op": "_weekly"}]}}]
    healthy_signals(host, "finance")
    host.series[next(s.query for a in pm.load_catalog().all() for s in a.signals if s.id == "budget-left")] = [({}, 1)]
    p = practice(host.client(), "improve", "Improvement Manager")
    assert p.startswith("Unknown"), p


@pytest.mark.parametrize("schedule,says", [(None, "No run seen"), ({"cron": "not a cron", "tz": "UTC", "op": "sweep"}, "Unknown"),
                                           ({"at": "noon", "op": "sweep"}, "Unknown")])
def test_being_asked_does_not_hide_a_schedule_that_was_not_seen_or_cannot_be_read(host, schedule, says):
    if schedule:
        next(s for s in host.index["specialists"] if s["id"] == "continuity-checker")["triggers"]["schedules"] = [schedule]
    host.ran("continuity-checker", "status", "found", "client", time.time() - 2 * DAY)
    r = row(host.client(), "run", "Continuity Manager")
    assert says in r and "Working" not in r


def test_one_busy_specialist_does_not_hide_another_whose_schedule_was_never_seen(host):
    next(s for s in host.index["specialists"] if s["id"] == "board-renderer")["triggers"]["schedules"] = [
        {"cron": DAILY, "tz": "UTC", "op": "_render_all"}]
    host.ran("task-clerk", "_refresh", "ok", "schedule", time.time() - 60, 6)
    r = row(host.client(), "change", "Scrum Master")
    assert "No run seen" in r and "Working" not in r


def test_a_host_that_does_not_say_its_schedules_is_unknown(host):
    del next(s for s in host.index["specialists"] if s["id"] == "cost-reporter")["triggers"]
    host.ran("cost-reporter", "spend", "ok", "client", time.time() - 2 * DAY)
    r = row(host.client(), "improve", "Finance Manager")
    assert "Unknown" in r and "Working" not in r and "On call" not in r


@pytest.mark.parametrize("outcome", ["unavailable", "not_configured", "never_heard_of_it"])
def test_a_scheduled_run_that_ended_in_a_word_the_page_does_not_know_is_unknown(host, outcome):
    host.ran("continuity-checker", "sweep", outcome, "schedule", last(DAILY) + 20)
    c = host.client()
    r = row(c, "run", "Continuity Manager")
    assert "Unknown" in r and outcome.replace("_", " ") in r and "Working" not in r
    assert not practice(c, "run", "Continuity Manager").startswith("OK")
    host.ran("continuity-checker", "sweep", "ok", "schedule", last(DAILY) + 20)      # both in one hour: which came last is not known
    assert "Working" not in row(host.client(), "run", "Continuity Manager")


def test_an_asked_agent_that_could_not_answer_is_not_working(host):
    host.ran("cost-reporter", "spend", "unavailable", "client", time.time() - 2 * DAY)
    r = row(host.client(), "improve", "Finance Manager")
    assert "Unknown" in r and "Working" not in r


def test_a_ledger_run_does_not_turn_a_schedule_that_was_never_seen_green(host):
    host.jobs = [{"id": "j-1", "profile": "continuity", "status": "completed", "created": time.time() - 60}]
    r = row(host.client(), "run", "Continuity Manager")
    assert "No run seen" in r and "Healthy" not in r


def test_the_ledger_adds_to_the_specialists_and_never_hides_them(host):
    host.ran("continuity-checker", "sweep", "ok", "schedule", last(DAILY) + 20)
    host.jobs = [{"id": "j-1", "profile": "continuity", "status": "input_required", "created": time.time() - 60}]
    r = row(host.client(), "run", "Continuity Manager")
    assert "Waiting on you" in r and "on its schedule: Continuity Checker" in r
    host.down.add("ledger")
    r = row(host.client(), "run", "Continuity Manager")
    assert "Working" in r and "the agent ledger did not answer" in r
    host.down.clear()
    host.ran("continuity-checker", "sweep", "failed", "schedule", last(DAILY) + 20)
    host.newest.pop(("continuity-checker", "sweep", "ok", "schedule"))
    host.hour.pop(("continuity-checker", "sweep", "ok", "schedule"), None)
    host.jobs = [{"id": "j-1", "profile": "continuity", "status": "completed", "created": time.time() - 60}]
    assert "Failing" in row(host.client(), "run", "Continuity Manager")


# ------------------------------------------------------------ scheduled work

def test_the_hosts_schedules_are_listed_under_the_accountable_role(host):
    host.ran("capacity-analyst", "_review", "ok", "schedule", last(WEEKLY) + 20)
    t = host.client().get("/platform/schedule").text
    r = next(words(x) for x in re.findall(r"<tr>.*?</tr>", t, re.S) if "Capacity Analyst (review)" in x)
    assert "Specialist schedule" in r and "Capacity Manager" in r and "On schedule" in r and WEEKLY in r
    assert "Task Clerk (refresh)" in t and "every 10 minutes" in t


def test_a_role_page_shows_its_specialists_newest_run(host):
    host.ran("capacity-analyst", "_review", "ok", "schedule", last(WEEKLY) + 20)
    t = words(host.client().get("/platform/agents/capacity").text)
    assert "on its schedule: Capacity Analyst, finished" in t and "Capacity Analyst (review)" in t


def test_the_runs_question_leaves_out_the_consoles_own_reads_and_counts_a_first_call():
    from app.platform_runs import RunsSource
    q = RunsSource("http://prom.test", 4).queries()
    assert 'caller_id!="client/tockmox-ui"' in q["hour"] and "unless max_over_time" in q["hour"]
    assert 'up{job="specialist-host"}[1h] offset 1h' in q["newest"]        # after an outage a returning count is no run


# ------------------------------------------------------------ the catalog

def test_the_shipped_catalog_names_the_built_specialists_as_built():
    state = {s["id"]: s["state"] for a in pm.load_catalog().all() for s in a.specialists}
    for sid in ("capacity-analyst", "continuity-checker", "supplier-watch", "cost-reporter", "risk-register", "work-planner"):
        assert state.get(sid) == "built", sid
