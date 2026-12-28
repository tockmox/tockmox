# SPDX-License-Identifier: Apache-2.0
"""Swap windows, as the eval runner sees them.

Some nodes cannot hold a candidate beside the live models. Such a node stops a live engine for a booked window, starts
the candidate on a free endpoint (a slot), and puts the live engine back. The node does that by itself; it reports what
it is doing as tockmox_ai_node_swap_* series, and the runner only reads them.

Configured per node, beside the inventory (a node that is not listed here is measured exactly as any other):

    inferenceNodes:
      swap:
        <node id>:
          slots: [<endpoint id>, ...]        # endpoints kept free for candidates
          engineVersions: {<engine>: "x"}    # optional: versions of engines runner.nodes.<id>.engineVersion is not about

A candidate on a slot is measured only while the window is open for it. The live model is stopped then, so its quality
answers (and its speed, when the set has a speed criterion) are measured before the window and stored under
<statusDir>/baselines. They are used again only when the eval set hash, the model, its revision and the engine (id and
version) all match what is being compared now.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import tempfile

import httpx

SCHEMA = "eval-baseline/1"
BASELINES = "baselines"
# the four that must all match (the task of a baseline is to stand in for the live model), then what else would make the
# stored figures a different measurement
MATCH = (("set_sha256", "the eval set"), ("model", "the live model"), ("revision", "its revision"),
         ("engine", "its engine"), ("engine_version", "its engine version"))
ALSO = (("node", "the node"), ("route_digest", "the live route's provider and params"), ("seed", "the seed"),
        ("steps", "the concurrency steps"), ("perf_requests", "the requests per step"), ("speed", "the speed criterion"))
NODE_HAS_IT = ("draining", "loading", "open", "restoring")      # the node is busy with a window
TICK_MAX_S = 180
SPARE_S = 15 * 60           # time left must cover the estimate and this
JOB_MARGIN_S = 10 * 60      # the Job ends this long before the node starts restoring
RUNNER_MARGIN_S = 60        # the runner stops itself this long before the Job's deadline, to say so in its status
PREFIX = "tockmox_ai_node_swap_"
_NODE = re.compile(r"^[a-z0-9-]+$")


class WindowError(RuntimeError):
    pass


def config(cfg: dict) -> dict:
    """{node id: {"slots": [...], "engineVersions": {...}}} for the nodes that swap. {} when none is configured."""
    raw = ((cfg.get("inferenceNodes") or {}).get("swap")) or {}
    out = {}
    for node, v in raw.items():
        v = v or {}
        slots = [str(x) for x in v.get("slots") or []]
        if slots:
            out[str(node)] = {"slots": slots,
                              "engineVersions": {str(k): str(x) for k, x in (v.get("engineVersions") or {}).items()}}
    return out


# ---------------------------------------------------------------- what the node reports

def read(prom_url: str, node: str, transport=None) -> dict:
    """The node's swap state from Prometheus: {phase, window, info, tick, deadline, stopped}. Raises WindowError when
    Prometheus cannot say, which is not the same as a closed window but waits like one."""
    if not _NODE.match(node):
        raise WindowError(f"{node!r} is not a node id")
    q = f'{{__name__=~"{PREFIX}.*",ai_node="{node}"}}'
    try:
        with httpx.Client(timeout=15.0, follow_redirects=False, transport=transport) as c:
            r = c.get(prom_url.rstrip("/") + "/api/v1/query", params={"query": q})
        doc = r.json()
        if r.status_code != 200 or doc.get("status") != "success":
            raise WindowError(f"Prometheus refused the query (HTTP {r.status_code})")
        return state_of(doc.get("data", {}).get("result") or [])
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        if isinstance(e, WindowError):
            raise
        raise WindowError(f"Prometheus did not give the node's swap state ({type(e).__name__})") from None


def state_of(series: list) -> dict:
    out = {"phase": "", "window": "", "info": None, "tick": None, "deadline": {}, "stopped": set()}
    for s in series:
        m, v = dict(s["metric"]), float(s["value"][1])
        name = m.get("__name__", "")[len(PREFIX):]
        if name == "phase" and v == 1:
            out["phase"], out["window"] = m.get("phase", ""), m.get("window", "")
        elif name == "info" and v == 1:
            out["info"] = m
        elif name == "last_tick_timestamp_seconds":
            out["tick"] = v
        elif name == "deadline_timestamp_seconds":
            out["deadline"][m.get("window", "")] = v
        elif name == "stopped" and v == 1:
            out["stopped"].add(m.get("endpoint", ""))
    return out


def open_for(state: dict, *, route: str, endpoint: str, model: str, revision: str, need_s: float, now: float):
    """(window id, deadline) when this candidate may start now; raises WindowError with the reason when it waits."""
    if state["tick"] is None:
        raise WindowError("the node reports no swap state")
    age = now - state["tick"]
    if age >= TICK_MAX_S:
        raise WindowError(f"the node's swap tick is {int(age)} s old")
    if state["phase"] != "open":
        raise WindowError(f"the swap window is not open (the node says {state['phase'] or 'nothing'})")
    i = state["info"] or {}
    want = {"window": state["window"], "route": route, "endpoint": endpoint, "model": model, "revision": revision}
    for k, v in want.items():
        if not v or i.get(k) != v:
            raise WindowError(f"the open window is for another build: {k} is {i.get(k) or 'missing'}, this run needs {v or 'one'}")
    end = state["deadline"].get(state["window"])
    if end is None:
        raise WindowError("the open window reports no deadline")
    left = end - now
    if left < need_s + SPARE_S:
        raise WindowError(f"{int(max(0, left) // 60)} min left in the window, the run needs about {int((need_s + SPARE_S) // 60)}")
    return state["window"], end


# ---------------------------------------------------------------- stored answers of the live model

def path(status_dir: str, node: str, alias: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", f"{node}--{alias}")
    return os.path.join(status_dir, BASELINES, safe + ".json")


def digest(key: dict) -> str:
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]


def mismatch(doc: dict | None, key: dict, fields=MATCH + ALSO) -> str:
    """"" when the stored answers stand for `key`, else why not. An empty or unknown value never matches: two unknowns
    are not the same build."""
    if not doc:
        return "there are no stored answers"
    if doc.get("schema") != SCHEMA or not isinstance(doc.get("key"), dict) or not isinstance(doc.get("quality"), list):
        return "the stored answers cannot be read"
    have = doc["key"]
    for k, what in fields:
        if (k, what) in MATCH and (key.get(k) in (None, "", "unknown")):
            return f"{what} is not known, so stored answers cannot be matched to it"
        if have.get(k) != key.get(k):
            return f"the stored answers are for another measurement: {what} differs"
    if key.get("speed") and not doc.get("perf"):
        return "the stored answers have no speed figures"
    return ""


def load(file: str) -> dict | None:
    try:
        with open(file, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {"schema": "?"}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"schema": "?"}


def save(file: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(file), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=os.path.dirname(file))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, file)


def today() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
