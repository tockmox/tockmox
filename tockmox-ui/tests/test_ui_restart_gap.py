# SPDX-License-Identifier: Apache-2.0
"""The console's old pod keeps answering until the ingress has stopped sending to it.

A Save that changes the console's own settings restarts it. Kubernetes tells the old pod to stop and takes it off the
Service at the same moment, and the ingress learns of the second a little later. A pod that stops at once is sent
requests it no longer answers: they get 502, or wait 30 seconds and get 504. The preStop sleep covers that gap.

  waits     the ui container has a preStop sleep, with the watcher on and off
  in time   the sleep leaves most of the pod's grace period for the requests still running

They render the chart (helm template, as test_ui_default_on.py does).
Run from the repo root: python3 -m pytest tockmox-ui/tests/test_ui_restart_gap.py
"""
import pytest

from tests.test_ui_default_on import render, ui_deployment

WATCHER = {"modelLifecycle": {"watch": {"enabled": True}}}


@pytest.mark.parametrize("values", [{}, WATCHER], ids=["as shipped", "model watcher on"])
def test_the_old_pod_answers_until_the_ingress_has_let_go_of_it(values):
    spec = ui_deployment(render(values))["spec"]["template"]["spec"]
    ui = next(c for c in spec["containers"] if c["name"] == "ui")
    hook = ui.get("lifecycle", {}).get("preStop", {})
    assert list(hook) == ["sleep"], "the kubelet waits by itself: nothing in the image is needed for it"
    seconds = hook["sleep"]["seconds"]
    assert seconds >= 5, "5 is what was measured to be enough"
    assert spec.get("terminationGracePeriodSeconds", 30) - seconds >= 20, "the rest is for requests still running"
