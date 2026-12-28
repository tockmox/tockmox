# SPDX-License-Identifier: Apache-2.0
"""On the node page a tuning the route does not report reads a muted "default", not the long phrase, and the legend
explains it once. Run from tockmox-ui/: python -m pytest tests"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.models_support import inventory_doc, models_client  # noqa: E402


def section(tmp_path):
    d = inventory_doc()
    d["routes"] = [
        {"alias": "local-medium", "model": "example-org/Example-27B-4bit", "node": "alpha", "endpoint": "mlx-lm-8080", "sizeGiB": 15.0,
         "modelInfo": {"max_input_tokens": 32768},
         "params": {"max_tokens": 8192}},
    ]
    c, _ = models_client(tmp_path, inventory=d)
    r = c.get("/nodes/alpha")
    assert r.status_code == 200
    return r.text.split('id="models-h"', 1)[1].split('id="hw-h"', 1)[0]


def test_an_unreported_tuning_reads_a_muted_default_not_the_long_phrase(tmp_path):
    s = section(tmp_path)
    live = re.search(r'<tr>\s*<th scope="row"><a href="/models/a/local-medium">.*?</tr>', s, re.S).group(0)
    assert '<td class="num"><span class="muted">default</span></td>' in live    # slots: the route states none
    assert "engine default, not reported" not in s


def test_the_legend_explains_the_muted_default_once(tmp_path):
    s = section(tmp_path)
    assert s.count("does not know what that setting is") == 1
