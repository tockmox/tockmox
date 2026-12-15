# SPDX-License-Identifier: Apache-2.0
"""The Tockmox UI is on by default: the chart, rendered with nothing set, carries the UI.

These are the red tests for the change that turns the UI on by default and ships a published image as the
default. They render the chart (helm template, as test_chart_gateway_model_list.py does) with only the two
required globals and hold:

  on by default   no values set: the UI's Deployment renders
  can be off      tockmoxUi.enabled false: no UI Deployment
  has an image    no values set: the UI Deployment's image is not empty

The first and the last fail until the chart's default moves. They are strict xfails, so the run that
makes them pass fails them until the marks come off.

Run from the repo root: python3 -m pytest tockmox-ui/tests/test_ui_default_on.py
"""
import os
import shutil
import subprocess
import tempfile

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHART = os.path.join(ROOT, "charts", "tockmox-ai")
NS = "tockmox-ai"

if shutil.which("helm") is None:
    pytest.skip("helm is not on PATH", allow_module_level=True)
if not os.path.isdir(os.path.join(CHART, "charts")):
    pytest.skip("the chart's dependencies are not built (tools/helm-deps.sh)", allow_module_level=True)

REQUIRED = {"global": {"internalDomain": "int.example.com", "lanCIDR": "192.0.2.0/24"}}

not_yet = pytest.mark.xfail(strict=True, reason="the UI is not on by default until the chart default moves (slice 2)")


def render(*overlays):
    with tempfile.TemporaryDirectory() as d:
        args = ["helm", "template", "tockmox-ai", CHART, "--namespace", NS]
        for i, o in enumerate((REQUIRED,) + overlays):
            p = os.path.join(d, f"o{i}.yaml")
            with open(p, "w") as fh:
                yaml.safe_dump(o, fh)
            args += ["-f", p]
        r = subprocess.run(args, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return [x for x in yaml.safe_load_all(r.stdout) if x]


def ui_deployment(docs):
    return next((x for x in docs if x["kind"] == "Deployment" and x["metadata"]["name"] == "tockmox-ui"), None)


@not_yet
def test_with_no_values_set_the_ui_deployment_renders():
    assert ui_deployment(render()) is not None


def test_with_the_ui_turned_off_there_is_no_ui_deployment():
    assert ui_deployment(render({"tockmoxUi": {"enabled": False}})) is None


@not_yet
def test_with_no_values_set_the_ui_image_is_not_empty():
    dep = ui_deployment(render())
    assert dep is not None
    images = [c.get("image") for c in dep["spec"]["template"]["spec"]["containers"]]
    assert images and all(images)
