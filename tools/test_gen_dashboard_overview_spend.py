#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The Overview's spend tiles: spend by model is on the AI Gateway and Spend board, not the Overview.

    python3 -m unittest tools/test_gen_dashboard_overview_spend.py
"""
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
OVERVIEW = os.path.join(HERE, "..", "charts", "tockmox-observability", "dashboards", "overview.json")


def load_panels():
    with open(OVERVIEW, encoding="utf-8") as fh:
        return json.load(fh)["panels"]


def ai_row_stats():
    panels = load_panels()
    rows = [i for i, p in enumerate(panels) if p.get("type") == "row"]
    start = next(i for i in rows if panels[i]["title"].startswith("AI:"))
    end = next(i for i in rows if panels[i]["title"] == "Capacity")
    return [p for p in panels[start + 1:end] if p.get("type") == "stat"]


class FrontierSpend(unittest.TestCase):
    def test_no_panel_breaks_spend_down_by_model(self):
        for p in load_panels():
            with self.subTest(panel=p.get("title")):
                self.assertFalse(p.get("title", "").startswith("Frontier spend by model"),
                                 "spend by model belongs on the AI Gateway and Spend board")

    def test_frontier_spend_stat_stays(self):
        self.assertTrue(any(p.get("type") == "stat" and p.get("title") == "Frontier spend" for p in load_panels()))

    def test_every_ai_stat_tile_opens_the_gateway_board(self):
        # Platform is the one verdict tile that opens the alert board instead; its detail is in Is it working?
        for p in ai_row_stats():
            with self.subTest(tile=p["title"]):
                self.assertTrue(p.get("links"), "no link on this tile")
                target = "tockmox-alert-delivery" if p["title"] == "Platform" else "tockmox-ai-gateway"
                self.assertTrue(p["links"][0]["url"].startswith("/d/" + target))


if __name__ == "__main__":
    unittest.main()
