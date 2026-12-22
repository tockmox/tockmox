# SPDX-License-Identifier: Apache-2.0
"""/models/budget rows: the busiest alias first, rows with no figure folded into one line, and one notice (not a sentence per row)
when the metrics source fails."""
import re

from app import budget as bg
from tests.models_support import inventory_doc
from tests.pages_support import HOSTED_GATEWAY


class R:
    def __init__(self, data, state="ok", reason=""):
        self.data, self.state, self.reason = data, state, reason


def inv():
    from app import nodes as nm
    return nm.parse_inventory(inventory_doc())


def order(out):
    return [r["alias"] for r in out["shown_rows"]]


def test_the_busiest_alias_renders_first_even_when_it_is_last_in_inventory_order():
    out = bg.build(R({"local-medium": 10, "big-hosted-chat": 500}), None, inv(), HOSTED_GATEWAY, {})
    assert order(out)[0] == "big-hosted-chat" and order(out)[1] == "local-medium"


def test_rows_with_no_figure_are_one_folded_line_not_table_rows():
    out = bg.build(R({"local-medium": 10}), None, inv(), HOSTED_GATEWAY, {})
    assert order(out) == ["local-medium"]
    assert out["folded_count"] == 2 and out["source_down"] is False


def test_a_hosted_row_with_a_measured_cost_is_not_folded():
    out = bg.build(R({"local-medium": 10}), R({"big-hosted-chat": 9.5}), inv(), HOSTED_GATEWAY, {})
    assert "big-hosted-chat" in order(out)
    assert out["folded_count"] == 1                                                            # local-embed only


def test_a_failed_source_folds_nothing_and_names_the_reason():
    out = bg.build(R({}, "unknown", "HTTP 500"), None, inv(), HOSTED_GATEWAY, {})
    assert out["source_down"] is True and out["source_reason"] == "HTTP 500"
    assert out["folded_count"] == 0 and len(out["shown_rows"]) == len(out["rows"])
    assert all(r["requests_why"] == "" for r in out["rows"])


def test_the_page_folds_and_sorts(tmp_path):
    from tests.test_models_budget import client, plain
    c, _u = client(tmp_path, demand={"local-medium": 10, "big-hosted-chat": 500}, spend={"big-hosted-chat": 9.5},
                   budget={"spendQuery": "sum by (model_group) (increase(litellm_spend_metric_total[7d]))"})
    r = c.get("/models/budget")
    body = r.text
    assert body.index("big-hosted-chat</code></a>") < body.index("local-medium</code></a>")
    assert "1 alias with no traffic counted" in plain(r)
    assert len(re.findall(r"<tr>", body)) == 3                                                 # head row and two aliases


def test_a_failed_source_shows_one_notice_and_no_per_row_sentence(tmp_path):
    from tests.test_models_budget import client, plain
    c, _u = client(tmp_path, fail=True)
    r = c.get("/models/budget")
    t = plain(r)
    assert r.status_code == 200
    assert t.count("The metrics source did not answer") == 1 and "HTTP 500" in t
    assert t.count("no series for this alias") == 0
