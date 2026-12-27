# SPDX-License-Identifier: Apache-2.0
"""Inbox primary action: it says what it does (it admits a candidate to evaluation) and is a ghost button, so it does not dominate."""
import html
import re

from tests.pages_support import CANDIDATES, page_client


def test_the_primary_action_reads_admit_for_evaluation_as_a_ghost_button(tmp_path):
    c, _u = page_client(tmp_path, candidates=[CANDIDATES["quant"]])
    t = html.unescape(c.get("/models/inbox").text)
    buttons = re.findall(r'<button class="([^"]*)" type="submit">(.*?)</button>', t, flags=re.S)
    reads = [(cls, re.sub(r"<[^>]+>", "", body).strip()) for cls, body in buttons]
    primary = [r for r in reads if r[1].startswith("Admit for evaluation")]
    assert len(primary) == 1 and primary[0][0] == "btn-ghost"
    assert not [r for r in reads if r[0] == "btn" and r[1].split()[0:1] == ["Evaluate"] and len(r[1].split()) <= 2]
    assert "<strong>Admit for evaluation</strong> lets a model be tested" in t
