# SPDX-License-Identifier: Apache-2.0
"""Swap windows: a candidate on a slot waits for its window, its Job cannot outlive the window, and the live model,
which is stopped then, is compared from answers stored before it, used only when set, model, revision and engine match."""
import json

import httpx
import pytest
import yaml

from app.runner import __main__ as cli
from app.runner import client as cl
from app.runner import scheduler as sch
from app.runner import status as st
from app.runner import window as wn

from .test_runner import gateway, make_set
from .test_runner_scheduler import NEW, OLD, REV, FakeKube, config, fixture_sets, health, statuses  # noqa: F401

NOW = 1_800_000_000
WID = "w-20270104-a"
SLOT = "omlx-8084"


def windowed(tmp_path, **kw):
    cfg = config(tmp_path, extra_alias=False, **kw)
    node = cfg["inferenceNodes"]["nodes"][0]
    node["endpoints"].append({"id": SLOT, "engine": "omlx", "url": "http://192.0.2.10:8084"})
    nxt = next(r for r in cfg["inferenceNodes"]["routes"] if r["alias"] == "local-large-next")
    nxt["endpoint"] = SLOT
    cfg["inferenceNodes"]["swap"] = {"studio": {"slots": [SLOT]}}
    cfg["modelLifecycle"]["runner"]["nodes"]["studio"]["engine"] = "mlx-lm"
    return cfg


def node_says(phase="closed", *, tick_age=10, left=4 * 3600, stopped=(), window=WID, **info):
    out = [({"__name__": wn.PREFIX + "phase", "phase": phase, "window": window}, 1),
           ({"__name__": wn.PREFIX + "last_tick_timestamp_seconds"}, NOW - tick_age)]
    if phase == "open":
        labels = dict({"window": window, "route": "local-large-next", "endpoint": SLOT, "model": NEW, "revision": REV,
                       "engine": "omlx"}, **info)
        out += [(dict(labels, __name__=wn.PREFIX + "info"), 1),
                ({"__name__": wn.PREFIX + "deadline_timestamp_seconds", "window": window}, NOW + left)]
        stopped = stopped or ("mlx-lm-8080",)
    out += [({"__name__": wn.PREFIX + "stopped", "window": window, "endpoint": e}, 1) for e in stopped]
    return out


def prometheus(series, busy=0.0, queries=None):
    def h(req):
        q = req.url.params["query"]
        if queries is not None:
            queries.append(q)
        if wn.PREFIX in q:
            res = [{"metric": m, "value": [0, str(v)]} for m, v in series]
        else:
            res = [{"metric": {}, "value": [0, str(busy)]}]
        return httpx.Response(200, json={"status": "success", "data": {"result": res}})
    return httpx.MockTransport(h)


def one_pass(cfg, series=None, kube=None, *, h=None, busy=0.0, queries=None):
    kube = kube or FakeKube()
    log = []
    sch.schedule(cfg, kube, prom_transport=prometheus(node_says() if series is None else series, busy, queries),
                 health_transport=h or health(), today="2026-10-30", log=log.append, now=NOW)
    return kube, log


def store(tmp_path, cfg, **change):
    """Stored answers that match what `cfg` compares against, with `change` applied to their key."""
    s = sch.parse_settings(cfg)
    [w] = sch.discover(cfg, s, [], s.status_dir)
    key = sch.baseline_key(w, s)
    doc = {"schema": wn.SCHEMA, "measured": "2026-10-29", "alias": w.alias, "key": dict(key, **change),
           "quality": [[True]] * len(w.es.cases) * 1, "perf": None}
    wn.save(wn.path(s.status_dir, key["node"], w.alias), doc)
    return doc


def runner_of(job):
    spec = job["spec"]["template"]["spec"]
    return next(c for c in (spec.get("initContainers") or []) + spec.get("containers", []) if c["name"] == "runner")


def flag(args, name):
    return args[args.index(name) + 1]


# ------------------------------------------------------------------ the scheduler

def test_without_stored_answers_the_live_model_is_measured_first_and_alone(tmp_path):
    cfg = windowed(tmp_path)
    kube, _ = one_pass(cfg)
    [job] = kube.created
    spec = job["spec"]["template"]["spec"]
    assert [c["name"] for c in spec["containers"]] == ["runner"] and not spec.get("initContainers")     # no evidence PR
    args = runner_of(job)["args"]
    assert flag(args, "--engine") == "mlx-lm" and flag(args, "--engine-version") == "0.32.2"
    assert flag(args, "--health-url") == "http://192.0.2.10:8080/health" and "--baseline-out" in args
    [s] = statuses(tmp_path)
    assert s["state"] == "waiting" and "measuring the live model" in s["reason"]
    kube.jobs = [job]                                        # still running: nothing else starts
    kube.created = []
    one_pass(cfg, kube=kube)
    assert kube.created == []
    job["status"] = {"failed": 1}                            # ended without answers: said, not retried in a loop
    one_pass(cfg, kube=kube)
    assert kube.created == [] and "ended without answers" in statuses(tmp_path)[0]["reason"]


def test_a_closed_window_makes_the_candidate_wait(tmp_path):
    cfg = windowed(tmp_path)
    store(tmp_path, cfg)
    for phase in ("idle", "booked", "draining", "loading", "restoring", "closed"):
        kube, _ = one_pass(cfg, node_says(phase))
        assert kube.created == [], phase
        [s] = statuses(tmp_path)
        assert s["state"] == "waiting" and "not open" in s["reason"], phase
    kube, _ = one_pass(cfg, [])                              # a node that reports nothing is not an open window
    assert kube.created == [] and "no swap state" in statuses(tmp_path)[0]["reason"]


@pytest.mark.parametrize("series, why", [
    (node_says("open", tick_age=200), "swap tick is 200 s old"),
    (node_says("open", left=20 * 60), "min left in the window"),
    (node_says("open", route="local-agent-next"), "another build: route"),
    (node_says("open", model="someone/Else"), "another build: model"),
    (node_says("open", revision="f" * 40), "another build: revision"),
    (node_says("open", endpoint="omlx-8085"), "another build: endpoint"),
])
def test_an_open_window_that_is_not_fit_for_this_run_makes_it_wait(tmp_path, series, why):
    cfg = windowed(tmp_path)
    store(tmp_path, cfg)
    kube, _ = one_pass(cfg, series)
    assert kube.created == [] and why in statuses(tmp_path)[0]["reason"]


def test_in_an_open_window_the_job_ends_ten_minutes_before_the_window_does(tmp_path):
    cfg = windowed(tmp_path)
    store(tmp_path, cfg)
    queries = []
    kube, _ = one_pass(cfg, node_says("open", left=7200), queries=queries)
    [job] = kube.created
    assert job["spec"]["activeDeadlineSeconds"] == 7200 - 600
    args = runner_of(job)["args"]
    assert int(flag(args, "--deadline")) == NOW + 7200 - 600 - 60 and flag(args, "--window") == WID
    assert flag(args, "--baseline").endswith("baselines/studio--local-large.json")
    assert flag(args, "--engine") == "omlx" and flag(args, "--health-url") == "http://192.0.2.10:8084/health"
    [s] = statuses(tmp_path)
    assert s["window"] == WID and s["state"] == "queued"
    # the stopped engine's alias is left out of the quiet check: its callers get errors, which are requests too
    assert not any("requested_model" in q for q in queries)


def test_a_job_the_window_deadline_killed_is_aborted_and_runs_in_the_next_window(tmp_path):
    cfg = windowed(tmp_path)
    store(tmp_path, cfg)
    kube, _ = one_pass(cfg, node_says("open"))
    job = kube.created[0]
    job["status"] = {"failed": 1, "conditions": [{"type": "Failed", "status": "True", "reason": "DeadlineExceeded"}]}
    one_pass(cfg, node_says("closed"), FakeKube([job]))
    by = sorted(statuses(tmp_path), key=lambda s: s["run_id"])
    assert [s["state"] for s in by] == ["aborted", "waiting"]


@pytest.mark.parametrize("change", [{"set_sha256": "0" * 64}, {"model": "someone/Else"}, {"revision": "3" * 40},
                                    {"engine": "vllm"}, {"engine_version": "0.33.0"}, {"route_digest": "ab"}])
def test_stored_answers_for_anything_else_are_not_used(tmp_path, change):
    cfg = windowed(tmp_path)
    store(tmp_path, cfg, **change)
    kube, _ = one_pass(cfg, node_says("closed"))
    assert "--baseline-out" in runner_of(kube.created[0])["args"]          # measured again
    one_pass(cfg, node_says("open"), FakeKube())
    assert "differs" in statuses(tmp_path)[0]["reason"] or "a swap window has the node" in statuses(tmp_path)[0]["reason"]


def test_an_unknown_engine_version_is_not_a_match(tmp_path):
    cfg = windowed(tmp_path, engine_version="")
    store(tmp_path, cfg)
    kube, _ = one_pass(cfg, node_says("open"))
    assert kube.created == [] and "engineVersion" in statuses(tmp_path)[0]["reason"]


def test_a_node_with_no_swap_entry_asks_nothing_about_windows(tmp_path):
    cfg = windowed(tmp_path)
    del cfg["inferenceNodes"]["swap"]
    queries = []
    kube, _ = one_pass(cfg, queries=queries)
    assert len(kube.created) == 1 and not any(wn.PREFIX in q for q in queries)
    assert kube.created[0]["spec"].get("activeDeadlineSeconds") is None
    assert not {"--window", "--deadline", "--baseline"} & set(runner_of(kube.created[0])["args"])


# ------------------------------------------------------------------ the Job

def request(tmp_path, criterion=None):
    req = {"schema": "eval-request/1", "alias": "local-agent", "class": "agent", "runs": 1,
           "candidate": {"model": "good-model", "revision": "a" * 40},
           "incumbent": {"model": "half-model", "revision": "b" * 40}}
    if criterion:
        req["speed_criterion"] = criterion
    (tmp_path / "req.yaml").write_text(yaml.safe_dump(req))
    return str(tmp_path / "req.yaml")


def invoke(tmp_path, monkeypatch, behaviour, extra, *, engine=("omlx", "0.1.0"), asked=None):
    es = make_set(tmp_path) if not (tmp_path / "sets").exists() else None
    setdir = es.path if es else str(tmp_path / "sets" / "agent" / "v1")
    real = cl.complete

    def spy(base, key, model, *a, **k):
        if asked is not None:
            if model != "control":          # the known-bad responder is the runner itself
                asked.append(model)
        return real(base, key, model, *a, **k)
    monkeypatch.setattr(cl, "complete", spy)
    monkeypatch.setenv("EVAL_GATEWAY_KEY", "k")
    srv, url = gateway(behaviour)
    try:
        return cli.main(["run", request(tmp_path), "--set", setdir, "--gateway", url, "--node", "n", "--engine", engine[0],
                         "--engine-version", engine[1], "--out", str(tmp_path / "evals" / "site"), "--steps", "1",
                         "--perf-requests", "4", "--tool-reliability-calls", "0", "--prefill-contexts", "", *extra])
    finally:
        srv.shutdown()


def measured(tmp_path, monkeypatch):
    out = tmp_path / "base.json"
    assert invoke(tmp_path, monkeypatch, {"local-agent": "half"}, ["--baseline-out", str(out)], engine=("mlx-lm", "0.32.2")) == 0
    return out


def windowed_run(tmp_path, monkeypatch, behaviour, stored, *, run_id="r1", engine=("mlx-lm", "0.32.2"), extra=(), asked=None):
    d = st.new_status(run_id, "local-agent", "agent", {"model": "good-model"}, {"model": "half-model"}, "n",
                      {"id": "omlx", "version": "0.1.0"}, {"id": "agent-words", "version": "v1", "sha256": "0" * 64},
                      "admitted", {"legs": ["control", "smoke", "perf", "quality"]})
    st.write_status(st.path_for(str(tmp_path / "evals"), run_id), d)
    rc = invoke(tmp_path, monkeypatch, behaviour,
                ["--status-dir", str(tmp_path / "evals"), "--run-id", run_id, "--window", WID, "--baseline", str(stored),
                 "--baseline-engine", engine[0], "--baseline-engine-version", engine[1], *extra], asked=asked)
    return rc, st.read_status(st.path_for(str(tmp_path / "evals"), run_id))


def verdicts(tmp_path):
    return list((tmp_path / "evals" / "site" / "evals" / "verdicts").glob("*.json"))


def test_the_candidate_is_judged_against_the_stored_answers_without_asking_the_live_model(tmp_path, monkeypatch):
    stored = measured(tmp_path, monkeypatch)
    doc = json.loads(stored.read_text())
    assert doc["key"]["model"] == "half-model" and len(doc["quality"]) == 40 and not (tmp_path / "evals" / "site").exists()
    asked = []
    rc, d = windowed_run(tmp_path, monkeypatch, {"local-agent-next": "good"}, stored, asked=asked)
    assert rc == 0 and d["state"] == "done" and d["label"] == "better" and d["window"] == WID
    assert set(asked) == {"local-agent-next"}
    [v] = verdicts(tmp_path)
    v = json.loads(v.read_text())
    assert v["n"] == 40 and "before the swap window" in v["criterion"]
    assert len(v["results"]) == 4          # smoke, perf, the candidate's quality and the live model's


@pytest.mark.parametrize("field, value", [("set_sha256", "0" * 64), ("model", "other-model"), ("revision", "c" * 40),
                                          ("engine", "vllm"), ("engine_version", "0.33.0")])
def test_the_job_refuses_stored_answers_that_do_not_match(tmp_path, monkeypatch, field, value):
    stored = measured(tmp_path, monkeypatch)
    doc = json.loads(stored.read_text())
    doc["key"][field] = value
    stored.write_text(json.dumps(doc))
    asked = []
    rc, d = windowed_run(tmp_path, monkeypatch, {"local-agent-next": "good"}, stored, asked=asked)
    assert rc == 1 and d["state"] == "aborted" and "stored answers are not used" in d["reason"]
    assert asked == [] and not verdicts(tmp_path)


def test_a_window_that_closes_during_the_last_leg_aborts_instead_of_judging_the_failures(tmp_path, monkeypatch):
    stored = measured(tmp_path, monkeypatch)
    behaviour = {"local-agent-next": "good"}
    real = cl.complete
    seen = []

    def closing(base, key, model, messages, *a, **k):
        if model == "local-agent-next" and "nothing else" in messages[0]["content"]:
            seen.append(1)
            if len(seen) > 5:                       # the window closes under the quality leg
                behaviour["_healthy"] = False
                raise cl.GatewayError("connection refused")
        return real(base, key, model, messages, *a, **k)
    monkeypatch.setattr(cl, "complete", closing)
    srv, url = gateway(behaviour)
    try:
        rc, d = windowed_run(tmp_path, monkeypatch, behaviour, stored, extra=["--health-url", url + "/health"])
    finally:
        srv.shutdown()
    assert rc == 1 and d["state"] == "aborted" and not verdicts(tmp_path)
    assert next(lg for lg in d["legs"] if lg["name"] == "quality")["state"] == "failed"


def test_a_job_past_its_deadline_stops_before_it_asks_anything(tmp_path, monkeypatch):
    stored = measured(tmp_path, monkeypatch)
    asked = []
    rc, d = windowed_run(tmp_path, monkeypatch, {"local-agent-next": "good"}, stored, extra=["--deadline", "1"], asked=asked)
    assert rc == 1 and d["state"] == "aborted" and "window is ending" in d["reason"] and asked == []


def test_a_live_model_that_stops_while_it_is_measured_stores_nothing(tmp_path, monkeypatch):
    behaviour = {"local-agent": "half"}
    real = cl.complete

    def dying(*a, **k):
        behaviour["_healthy"] = False
        return real(*a, **k)
    monkeypatch.setattr(cl, "complete", dying)
    srv, url = gateway(behaviour)
    out = tmp_path / "base.json"
    try:
        rc = invoke(tmp_path, monkeypatch, behaviour, ["--baseline-out", str(out), "--health-url", url + "/health"])
    finally:
        srv.shutdown()
    assert rc == 1 and not out.exists()


def test_the_speed_criterion_uses_the_live_models_stored_speed(tmp_path, monkeypatch):
    make_set(tmp_path)
    f = tmp_path / "sets" / "agent" / "v1" / "set.yaml"
    f.write_text(f.read_text() + "speed_criterion: {decode_tok_s_min_ratio: 0.01}\n")
    stored = measured(tmp_path, monkeypatch)
    assert json.loads(stored.read_text())["perf"]
    asked = []
    rc, d = windowed_run(tmp_path, monkeypatch, {"local-agent-next": "good"}, stored, asked=asked)
    assert rc == 0 and d["state"] == "done" and set(asked) == {"local-agent-next"}
    [v] = verdicts(tmp_path)
    assert json.loads(v.read_text())["speed"]
