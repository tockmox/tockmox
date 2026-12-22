# SPDX-License-Identifier: Apache-2.0
"""Each fold row under "Sources, as read" wears the state of its own reading and says its count in words:
never an OK badge beside a failing count."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_status_api import World, admin, app_obj  # noqa: E402,F401


@pytest.fixture
def world():
    return World()


def _rows(t):
    """The summary of each fold row, in page order."""
    rest = t.split('id="healthy-h"', 1)[1]
    return [chunk.split("</summary>")[0] for chunk in rest.split("<summary>")[1:]]


def _row(t, title):
    return next(r for r in _rows(t) if title in r)


def test_failing_applications_read_problem_with_the_count_in_words(tmp_path, world):
    world.apps.append(app_obj("broken", health="Degraded"))
    n = len(world.apps)
    row = _row(admin(tmp_path, world).get("/status").text, "healthy ·")
    assert "st-critical" in row and "st-ok" not in row
    assert "Problem" in row
    assert f"{n - 1} of {n} healthy" in row


def test_a_node_down_reads_problem_with_the_count_in_words(tmp_path, world):
    world.nodes.append({"metadata": {"name": "node-2"}, "status": {"conditions": [{"type": "Ready", "status": "False"}],
                                                                   "nodeInfo": {"kubeletVersion": "v1.36.5+k3s1"}}})
    row = _row(admin(tmp_path, world).get("/status").text, "1 of 2 ready")
    assert "st-critical" in row and "st-ok" not in row
    assert "Problem" in row


def test_healthy_sources_still_read_ok(tmp_path, world):
    rows = _rows(admin(tmp_path, world).get("/status").text)
    apps = next(r for r in rows if "4 applications" in r)
    assert "st-ok" in apps and "Synced · Healthy" in apps
