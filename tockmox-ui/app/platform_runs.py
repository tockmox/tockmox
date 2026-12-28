# SPDX-License-Identifier: Apache-2.0
"""Platform Management: what each role's agents actually did, and the schedules the specialist host runs itself.

A role's agent is its built specialists. The host counts every call it runs in specialist_calls_total{specialist, op,
outcome, caller}, which Prometheus already scrapes, and its index names each specialist's schedules. From those two
this module says, per role, when its specialists last ran, how that ended and what started it. It needs no new
permission and no credential.

The counter lives in the host's memory and starts again with each new pod, so a job that runs once a day or once a week
is a series that appears already at 1. increase() reads that as 0. A run is therefore either a series that was not
there an hour earlier, or one that went up within the hour; a series that comes back after Prometheus itself missed an
hour proves nothing and is not counted. The console's own reads (client/tockmox-ui) are not runs.

Times are known to the hour, except a cron schedule's, whose run is placed at its fire time.

Nothing here reads healthy unless it was read: a source that did not answer is Unknown, a run that ended in a word this
page does not know is Unknown, a specialist nobody asked is On call, a schedule with no run in the window is Never run
or Not due yet. What a schedule says wins over what somebody asked: being asked does not make a silent schedule healthy.
"""
from __future__ import annotations

import re
import time

import httpx

from .cronexpr import Cron, describe
from .sources import CRIT, OK, UNKNOWN, WARN, Source

HOUR = 3600
WINDOW_DAYS = 14                   # how far back a run is looked for
RECENT_S = 7 * 86400               # asked (or started by an event) within this: working; longer ago: on call
GRACE_S = 2 * HOUR                 # a due run is not missed before this: the counts are read by the hour
SETTLE_S = 900                     # and nothing is said of it for this long: the page keeps an answer for five minutes
FAILED_SHARE, MIN_CALLS = 0.05, 20 # as a specialist's own Health: under 5% failed of at least 20 is not failing
FAILED = {"failed", "error", "infra_error", "timeout"}
SHORT = {"refused": "was refused", "partial": "finished only part of its work"}
# How a scheduled run says it did its work. Any word that is not here, in FAILED or in SHORT is not known to be good.
DONE = {"ok", "noop", "clean", "findings", "verified", "not_due", "filed", "proposed", "recorded", "changed", "unchanged",
        "no_change", "measured", "swept", "written", "done"}
# An answer to somebody who asked that says the specialist could not do it. Every other answer is an answer.
COULD_NOT = {"unavailable", "not_configured", "config_error", "unreadable"}
OUTCOME_WORDS = {"noop": "nothing to do", "ok": "finished"}
ID = re.compile(r"[a-z][a-z0-9-]{1,47}")
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
SOURCES = ("cluster", "host")      # a schedule that is deployed: by the cluster, or by the specialist host
FOLDED = ("Not connected", "Never run", "Not built")   # an agent with nothing to show; every other word is a fact


class RunsSource(Source):
    """The runs of every specialist, by operation, outcome and what started it: four instant queries, cached together.
    Any of them failing makes the whole reading Unknown, because half an answer could hide a failure."""
    name = "Specialist runs (Prometheus)"

    def __init__(self, url, timeout, job="specialist-host", transport=None, ttl=300.0):
        super().__init__(ttl)
        self.url, self.job, self.transport = url, job, transport
        self.timeout = max(float(timeout), 10.0)       # two weeks by the hour is a bigger question than a gauge

    def configured(self):
        return bool(self.url)

    def queries(self):
        mine = 'specialist_calls_total{caller_id!="client/tockmox-ui"}'
        ran = (f"((max_over_time({mine}[1h]) unless max_over_time({mine}[1h] offset 1h)) or (increase({mine}[1h]) > 0))"
               f' and on() (max_over_time(up{{job="{self.job}"}}[1h] offset 1h))')
        by = "by (specialist, op, outcome, caller)"
        return {"up": f'up{{job="{self.job}"}}',
                "newest": f"max {by} (max_over_time((({ran}) * 0 + time())[{WINDOW_DAYS}d:1h]))",
                "hour": f"sum {by} ({ran})",
                "day": f"sum {by} (sum_over_time(({ran})[1d:1h]))"}

    def fetch(self):
        got = {}
        with httpx.Client(base_url=self.url, timeout=self.timeout, transport=self.transport) as c:
            for k, q in self.queries().items():
                r = c.get("/api/v1/query", params={"query": q})
                r.raise_for_status()
                doc = r.json()
                if doc.get("status") != "success" or not isinstance((doc.get("data") or {}).get("result"), list):
                    raise ValueError("query failed")
                got[k] = doc["data"]["result"]
        if not got["up"]:
            # no scrape target and no runs look the same from the counter alone
            raise ValueError("Prometheus does not scrape the specialist host")
        out: dict = {}
        for k in ("newest", "hour", "day"):
            for row in got[k]:
                m = row.get("metric") or {}
                sid, op, oc, who = (str(m.get(x) or "") for x in ("specialist", "op", "outcome", "caller"))
                v = float(row["value"][1])
                if ID.fullmatch(sid) and WORD.fullmatch(op) and WORD.fullmatch(oc) and v > 0:
                    how = who if who in ("schedule", "event") else "asked"
                    cell = out.setdefault(sid, {}).setdefault((op, how), {}).setdefault(oc, {})
                    cell[k] = max(cell.get(k, 0), v) if k == "newest" else cell.get(k, 0) + v
        return out

    def evaluate(self, data):
        return OK, "answered"


def _newest(cells: list, now: float) -> tuple[float | None, dict, bool]:
    """(when, {outcome: calls or None}, within the last hour) of the newest hour in which any of these ran. The calls
    are known for the last hour; for an older one only which outcomes it held."""
    live: dict = {}
    for c in cells:
        for oc, x in c.items():
            if x.get("hour"):
                live[oc] = live.get(oc, 0) + x["hour"]
    if live:
        return now, live, True
    ts = [x["newest"] for c in cells for x in c.values() if x.get("newest")]
    if not ts:
        return None, {}, False
    t = max(ts)
    return t, {oc: None for c in cells for oc, x in c.items() if x.get("newest") == t}, False


def judge(cells: list, now: float, scheduled: bool) -> dict:
    """How the newest runs ended: {t, recent, state: none|ok|failed|look|unknown, words}. When one hour holds runs that
    ended well and runs that did not, which came last is not known, so it is ok only while the others are a small share
    of many calls."""
    t, seen, recent = _newest(cells, now)
    if t is None:
        return {"t": None, "recent": False, "state": "none", "words": ""}

    def well(o):
        return o in DONE if scheduled else o not in FAILED and o not in COULD_NOT
    good, bad = [o for o in seen if well(o)], sorted(o for o in seen if not well(o))
    if recent:
        counts = dict(seen)
    else:
        counts = {}
        for c in cells:
            for oc, x in c.items():
                counts[oc] = counts.get(oc, 0) + x.get("day", 0)
    n = sum(counts.values())
    small = n >= MIN_CALLS and sum(v for o, v in counts.items() if not well(o)) / n < FAILED_SHARE
    failed = [o for o in bad if o in FAILED]
    short = [o for o in bad if o in SHORT] if scheduled else []
    other = [o for o in bad if o not in failed and o not in short]
    if good and (not bad or small):
        o = max(good, key=lambda o: (seen[o] or 0, o))
        state, words = "ok", OUTCOME_WORDS.get(o, o.replace("_", " "))
    elif failed:
        state, words = ("failed", "failed") if len(failed) == len(seen) else ("look", "failed some of the time")
    elif other:
        state, words = "unknown", f"ended {' or '.join(o.replace('_', ' ') for o in other)}, which does not say it did its work"
    else:
        state, words = "look", SHORT[short[0]] + (" some of the time" if good else "")
    return {"t": t, "recent": recent, "state": state, "words": words}


def _every(v) -> int | None:
    m = re.fullmatch(r"\s*([0-9]{1,6})\s*([smh]?)\s*", str(v))
    return int(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": HOUR}[m.group(2)] if m and int(m.group(1)) else None


def _every_words(s: int) -> str:
    n, unit = (s // HOUR, "hour") if s % HOUR == 0 else (s // 60, "minute") if s % 60 == 0 else (s, "second")
    return f"every {unit}" if n == 1 else f"every {n} {unit}s"


def schedule_rows(sid: str, entry: dict, runs, now: float) -> list:
    """One row per schedule the host runs for this specialist, shaped like the cluster's scheduled jobs. `runs` is the
    RunsSource Reading."""
    title = entry.get("title") or sid.replace("-", " ").title()
    rows = []
    for s in entry.get("schedules") or []:
        op, tz = s["op"], s.get("tz") or "UTC"
        row = {"name": f"{title} ({op.strip('_').replace('_', ' ')})", "kind": "Specialist schedule", "namespace": "",
               "timezone": tz, "schedule": s.get("cron") or "", "cadence": "", "source": "host", "specialist": sid,
               "op": op, "next": None, "last_run": None, "last_success": None, "state": "unknown", "why": "", "exact": False}
        rows.append(row)
        cron, every = None, _every(s.get("every")) if s.get("every") else None
        try:
            cron = Cron(s["cron"], tz) if s.get("cron") else None
        except Exception:  # noqa: BLE001 - said on the row, never a crash
            cron = None
        if cron:
            expected, row["next"], row["cadence"] = cron.prev_before(now), cron.next_after(now), describe(s["cron"])
        elif every:
            expected, row["cadence"] = now - 2 * every, _every_words(every)
        else:
            row["why"] = "this page cannot read its schedule"
            continue
        if runs.fetched_at is None:
            row["why"] = f"its runs cannot be read ({runs.reason or 'no answer'})"
            continue
        j = judge([((runs.data or {}).get(sid) or {}).get((op, "schedule")) or {}], now, True)
        if j["t"] is None:
            due = expected is not None and expected > now - WINDOW_DAYS * 86400
            row["state"], row["why"] = (("never", f"no run seen in the last {WINDOW_DAYS} days") if due else
                                        ("waiting", f"none was due in the last {WINDOW_DAYS} days"))
            continue
        fired = cron.prev_before(j["t"]) if cron else None
        row["exact"] = bool(fired and fired > j["t"] - HOUR)
        row["last_run"] = fired if row["exact"] else j["t"]
        if j["state"] == "ok":
            row["last_success"] = row["last_run"]
        if j["t"] < (expected or 0) and not (cron and now - expected < SETTLE_S):
            if now - expected < GRACE_S if cron else now - j["t"] < 2 * every + GRACE_S:
                row["state"], row["why"] = "late", "due, and not seen to run yet"
            else:
                row["state"], row["why"] = "missed", "the last scheduled run was not seen to happen"
        elif j["state"] == "ok":
            row["state"], row["why"] = "up", f"its newest run: {j['words']}"
        else:
            row["state"], row["why"] = j["state"], f"its newest run {j['words']}"
    return rows


def _specialist(sid: str, entry: dict, rows: list, runs: dict, now: float) -> dict:
    """One served specialist: {word, state, why, last}. last is its newest run of any kind."""
    title = entry.get("title") or sid.replace("-", " ").title()
    asked = {}
    for (op, how), oc in (runs.get(sid) or {}).items():
        if how != "schedule":       # a refused ask is the host turning a caller away, not work the specialist did
            asked[(op, how)] = {o: x for o, x in oc.items() if o != "refused"}
    lasts = []
    for r in rows:
        if r["last_run"]:
            lasts.append({"t": r["last_run"], "how": "schedule", "words": r["why"].removeprefix("its newest run").strip(": "),
                          "exact": r["exact"], "recent": r["last_run"] > now - HOUR, "who": title})
    ask = {}
    for how in ("event", "asked"):
        ask[how] = judge([c for (_, h), c in asked.items() if h == how], now, False)
        if ask[how]["t"]:
            lasts.append({"t": ask[how]["t"], "how": how, "words": ask[how]["words"], "exact": False,
                          "recent": ask[how]["recent"], "who": title})
    last = max(lasts, key=lambda x: x["t"], default=None)

    def out(state, word, why=""):
        return {"id": sid, "title": title, "state": state, "word": word, "why": why, "last": last}
    fresh = [(h, j) for h, j in ask.items() if j["t"] and now - j["t"] < RECENT_S]
    for r in rows:
        if r["state"] == "failed":
            return out(CRIT, "Failing", f"{r['name']}: its newest scheduled run failed")
    for _, j in fresh:
        if j["state"] == "failed":
            return out(CRIT, "Failing", f"{title}: every call in the newest hour it was asked failed")
    for r in rows:
        if r["state"] == "missed":
            return out(CRIT, "Missed a run", f"{r['name']}: {r['why']}")
    for r in rows:
        if r["state"] in ("look", "late"):
            return out(WARN, "Needs a look", f"{r['name']}: {r['why']}")
    for _, j in fresh:
        if j["state"] == "look":
            return out(WARN, "Needs a look", f"{title}: {j['words']} when it was last asked")
    for r in rows:
        if r["state"] == "unknown":
            return out(UNKNOWN, "Unknown", f"{r['name']}: {r['why']}")
    for _, j in fresh:
        if j["state"] == "unknown":
            return out(UNKNOWN, "Unknown", f"{title}: when it was last asked it {j['words']}")
    if entry.get("schedules") is None:      # an older host: its index has no such field, which is not the same as none
        return out(UNKNOWN, "Unknown", f"{title}: the specialist host does not say which schedules it has")
    for r in rows:
        if r["state"] == "never":
            return out(UNKNOWN, "No run seen", f"{r['name']}: one was due, and {r['why']}")
    if any(r["state"] == "up" for r in rows) or fresh:
        return out(OK, "Working")
    if rows:
        return out(UNKNOWN, "Not due yet", f"{title} is on a schedule, and no run was due in the last {WINDOW_DAYS} days")
    return out(UNKNOWN, "On call", f"{title} is built, runs only when asked, and "
               + (f"was not asked in the last {RECENT_S // 86400} days" if last else f"was not asked in the last {WINDOW_DAYS} days"))


RANK = ["Failing", "Missed a run", "Partly off", "Needs a look", "Unknown", "No run seen", "Working", "Not due yet", "On call", "Off"]


def role_agent(agent, index, runs, rows_by: dict, now: float) -> dict:
    """A role's agent from its built specialists: {state, word, reason, last}. The word is the one that needs a person
    most; Working only when nothing it could read says otherwise."""
    built = [x["id"] for x in agent.specialists if x["state"] == "built"]
    if not built:
        why = (f"{', '.join(x['id'].replace('-', ' ') for x in agent.specialists)}: named, and not built yet"
               if agent.specialists else "no specialist is named for this role yet")
        return {"state": UNKNOWN, "word": "Not built", "reason": why, "last": None}
    if index.fetched_at is None:
        return {"state": UNKNOWN, "word": "Unknown", "last": None,
                "reason": f"the specialist host did not answer ({index.reason or 'no answer'})"}
    served, entries = index.data["served"], index.data["entries"]
    on, off = [s for s in built if s in served], [s for s in built if s not in served]
    if not on:
        return {"state": UNKNOWN, "word": "Off", "last": None,
                "reason": f"built, and the specialist host does not serve {'it' if len(built) == 1 else 'any of them'}"}
    if runs.fetched_at is None:
        return {"state": UNKNOWN, "word": "Unknown", "last": None,
                "reason": f"its specialists' runs cannot be read ({runs.reason or 'no answer'})"}
    got = [_specialist(s, entries.get(s) or {}, rows_by.get(s, []), runs.data or {}, now) for s in on]
    if off:
        got.append({"state": WARN, "word": "Partly off", "last": None,
                    "why": f"the specialist host does not serve {', '.join(s.replace('-', ' ') for s in off)}"})
    got.sort(key=lambda g: RANK.index(g["word"]))
    top = got[0]
    whys = [g["why"] for g in got if g["why"] and (g["word"] == top["word"] or g["state"] in (WARN, CRIT))]
    if top["word"] == "Working":
        n = sum(1 for g in got if g["word"] == "Working")
        idle = [g["title"] for g in got if g["word"] != "Working"]
        whys = [f"{n} of its {len(built)} built specialists ran lately" if len(built) > 1 else "its specialist ran lately"] \
            + ([f"nothing lately from {', '.join(idle)}"] if idle else []) + whys
    last = max((g["last"] for g in got if g["last"]), key=lambda x: x["t"], default=None)
    return {"state": top["state"], "word": top["word"], "last": last,
            "reason": "; ".join(whys[:3]) + (f"; and {len(whys) - 3} more" if len(whys) > 3 else "")}


def place_schedules(cat, index, runs, now: float) -> tuple[dict, dict]:
    """({role id: [row]}, {specialist id: [row]}): every schedule of a served specialist, under the one role that is
    accountable for it (the index's owner_role), else the first role that names it, else the first team's lead."""
    by_role, by_spec = {}, {}
    if index.fetched_at is None:
        return by_role, by_spec
    accountable = {a.agent_role: a.id for a in cat.all() if a.agent_role}
    names: dict = {}
    for a in cat.all():
        for s in a.specialists:
            names.setdefault(s["id"], a.id)
    for sid in index.data["served"]:
        e = index.data["entries"].get(sid) or {}
        rows = schedule_rows(sid, e, runs, now)
        if rows:
            by_spec[sid] = rows
            aid = accountable.get(e.get("owner_role") or "") or names.get(sid) or cat.teams[0].lead.id
            by_role.setdefault(aid, []).extend(rows)
    return by_role, by_spec


def apply(views: dict, cat, index, runs, by_spec: dict, ledger, ledger_on: bool, now: float | None = None) -> None:
    """Put each role's specialists on its view. The ledger adds to them and never hides them: a ledger item waiting on
    a person, a failed ledger run, or a run going now still shows when the specialists have nothing worse to say."""
    now = now or time.time()
    for a in cat.all():
        v = views[a.id]
        got = role_agent(a, index, runs, by_spec, now)
        v.agent_last = got["last"]
        if ledger_on and ledger.fetched_at is None:
            got["reason"] += f"; the agent ledger did not answer ({ledger.reason or 'no answer'}), so its own runs are not in this"
        elif ledger_on and v.runs:
            led = (v.agent_state, v.agent_word, v.agent_reason)
            if led[0] == CRIT and got["state"] != CRIT or led[0] == WARN and got["state"] not in (CRIT, WARN) \
                    or led[0] == OK and got["word"] in ("Not built", "On call", "Not due yet"):
                v.agent_state, v.agent_word = led[0], led[1]
                v.agent_reason = f"in the agent ledger, {led[2]}; its specialists: {got['word'].lower()}, {got['reason']}"
                continue
            got["reason"] += f"; in the agent ledger, {led[2]}"
        v.agent_state, v.agent_word, v.agent_reason = got["state"], got["word"], got["reason"]
