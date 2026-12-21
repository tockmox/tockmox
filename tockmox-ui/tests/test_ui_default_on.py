# SPDX-License-Identifier: Apache-2.0
"""The Tockmox UI is on by default: the chart, rendered with nothing set, carries the UI.

They render the chart (helm template, as test_chart_gateway_model_list.py does) with only the two
required globals and hold:

  on by default     no values set: the UI's Deployment renders
  can be off        tockmoxUi.enabled false: no UI Deployment
  has an image      no values set: every UI container runs the published image at this chart's version
  is mirrored       global.imageRegistry set: the published image is pulled through the mirror
  yours wins        tockmoxUi.image set: used exactly as written, mirror or not
  no image, no UI   both image keys empty: the render refuses, naming them
  one image         tockmox-actions runs the same image as the UI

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

PUBLISHED = "ghcr.io/tockmox/tockmox-ui"


def chart_version():
    with open(os.path.join(CHART, "Chart.yaml")) as fh:
        return yaml.safe_load(fh)["version"]


def render_raw(*overlays):
    with tempfile.TemporaryDirectory() as d:
        args = ["helm", "template", "tockmox-ai", CHART, "--namespace", NS]
        for i, o in enumerate((REQUIRED,) + overlays):
            p = os.path.join(d, f"o{i}.yaml")
            with open(p, "w") as fh:
                yaml.safe_dump(o, fh)
            args += ["-f", p]
        return subprocess.run(args, capture_output=True, text=True)


def render(*overlays):
    r = render_raw(*overlays)
    assert r.returncode == 0, r.stderr
    return [x for x in yaml.safe_load_all(r.stdout) if x]


def ui_deployment(docs):
    return next((x for x in docs if x["kind"] == "Deployment" and x["metadata"]["name"] == "tockmox-ui"), None)


def images(dep):
    spec = dep["spec"]["template"]["spec"]
    return [c.get("image") for c in spec.get("initContainers", []) + spec["containers"]]


def test_with_no_values_set_the_ui_deployment_renders():
    assert ui_deployment(render()) is not None


def test_with_the_ui_turned_off_there_is_no_ui_deployment():
    assert ui_deployment(render({"tockmoxUi": {"enabled": False}})) is None


def test_with_no_values_set_the_ui_image_is_not_empty():
    dep = ui_deployment(render())
    assert dep is not None
    images = [c.get("image") for c in dep["spec"]["template"]["spec"]["containers"]]
    assert images and all(images)


def test_with_no_values_set_the_ui_runs_the_published_image_at_this_chart_version():
    dep = ui_deployment(render())
    assert set(images(dep)) == {f"{PUBLISHED}:{chart_version()}"}


def test_the_published_image_goes_through_the_mirror():
    dep = ui_deployment(render({"global": {"imageRegistry": "mirror.example.com"}}))
    assert set(images(dep)) == {f"mirror.example.com/{PUBLISHED}:{chart_version()}"}


def test_a_named_image_is_used_exactly_as_written():
    mine = "registry.example.com/tockmox/tockmox-ui:mine"
    dep = ui_deployment(render({"tockmoxUi": {"image": mine}, "global": {"imageRegistry": "mirror.example.com"}}))
    assert set(images(dep)) == {mine}


def test_no_image_at_all_is_refused_by_name():
    r = render_raw({"tockmoxUi": {"image": "", "imageRepository": ""}})
    assert r.returncode != 0
    assert "tockmoxUi.image and tockmoxUi.imageRepository are both empty" in r.stderr


def test_the_actions_service_runs_the_same_image():
    docs = render()
    act = next((x for x in docs if x["kind"] == "Deployment" and x["metadata"]["name"] == "tockmox-actions"), None)
    if act is None:
        pytest.skip("tockmox-actions does not render with no values set")
    assert set(images(act)) == {f"{PUBLISHED}:{chart_version()}"}
