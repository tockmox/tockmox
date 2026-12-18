# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the policy gate's served counter. The live proof against a real LiteLLM is run.sh.

The gate is loaded by path against a small stand-in for prometheus_client (and for litellm and fastapi, which
it also imports), so the test needs only pytest and PyYAML and reads the series the gate creates."""
import datetime
import importlib.util
import itertools
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.join(HERE, "..", "..", "charts", "tockmox-ai", "files", "policy-gate", "tockmox_gate.py")

NAME = "tockmox_gate_served_total"
LABELS = ("request_class", "endpoint_tier", "status")
CLASSES = ("restricted", "internal", "open", "none")
TIERS = ("local", "external")
STATUSES = ("ok", "error")


class FakeRegistry:
    def __init__(self):
        self.names = set()


class FakeCounter:
    """Registers a name once and raises on a second registration, as the real client does."""
    registry = FakeRegistry()

    def __init__(self, name, doc, labelnames=()):
        if name in self.registry.names:
            raise ValueError("Duplicated timeseries in CollectorRegistry: " + name)
        self.registry.names.add(name)
        self.name, self.labelnames, self.series = name, tuple(labelnames), {}

    def labels(self, *values):
        assert len(values) == len(self.labelnames)
        child = self.series.setdefault(values, types.SimpleNamespace(v=0))
        child.inc = lambda: setattr(child, "v", child.v + 1)
        return child

    def inc(self):
        self.labels().inc()


class FakeHistogram(FakeCounter):
    def __init__(self, name, doc, labelnames=(), buckets=()):
        super().__init__(name, doc, labelnames)

    def observe(self, v):
        pass


class HTTPException(Exception):
    def __init__(self, status_code=500, detail=None):
        self.status_code, self.detail = status_code, detail


def _mod(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    return m


@pytest.fixture
def gate(monkeypatch):
    FakeCounter.registry = FakeRegistry()
    for n, m in (("prometheus_client", _mod("prometheus_client", Counter=FakeCounter, Histogram=FakeHistogram)),
                 ("fastapi", _mod("fastapi", HTTPException=HTTPException)),
                 ("litellm", _mod("litellm")),
                 ("litellm.integrations", _mod("litellm.integrations")),
                 ("litellm.integrations.custom_logger",
                  _mod("litellm.integrations.custom_logger", CustomLogger=type("CustomLogger", (), {})))):
        monkeypatch.setitem(sys.modules, n, m)
    spec = importlib.util.spec_from_file_location("tockmox_gate_under_test", MOD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def series(gate):
    assert gate.SERVED is not None and gate.SERVED.name == NAME
    assert gate.SERVED.labelnames == LABELS
    return {k: v.v for k, v in gate.SERVED.series.items()}


def kwargs(tock, tier="local"):
    return {"litellm_call_id": "c1", "model": "m",
            "litellm_params": {"model": "openai/m", "model_info": {"endpoint_tier": tier},
                               "metadata": {"tockmox": tock}}}


def line(gate, kw, status):
    now = datetime.datetime.now(datetime.timezone.utc)
    gate.tockmox_gate._request_line(kw, status, now, now)


def test_sixteen_series_read_zero_before_any_request(gate):
    s = series(gate)
    assert set(s) == set(itertools.product(CLASSES, TIERS, STATUSES))
    assert len(s) == 16 and not any(s.values())


def test_a_second_registration_returns_none_and_does_not_raise(gate):
    assert gate._metric(gate.Counter, NAME, "dup", list(LABELS)) is None


@pytest.mark.parametrize("status", STATUSES)
def test_a_completed_request_increments_its_own_series(gate, status):
    line(gate, kwargs({"class": "restricted", "policy": "p"}, tier="local"), status)
    s = series(gate)
    assert s[("restricted", "local", status)] == 1
    assert sum(s.values()) == 1 and len(s) == 16


def test_a_request_with_no_known_class_counts_as_none(gate):
    line(gate, kwargs({"class": None, "policy": "p"}, tier="external"), "ok")
    assert series(gate)[("none", "external", "ok")] == 1


def test_a_refused_request_does_not_count(gate):
    line(gate, kwargs({"class": "restricted", "refused": True}), "error")
    line(gate, {"litellm_params": {"metadata": {}}}, "error")
    assert sum(series(gate).values()) == 0
