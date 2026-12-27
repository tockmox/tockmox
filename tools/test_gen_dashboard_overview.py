#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The AI row of the Overview: every stat tile carries a link, and Frontier spend opens the AI Gateway and Spend board.

    python3 -m unittest tools/test_gen_dashboard_overview.py
"""
import json
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
OVERVIEW = os.path.join(HERE, "..", "charts", "tockmox-observability", "dashboards", "overview.json")


def ai_row_stats():
    with open(OVERVIEW, encoding="utf-8") as fh:
        panels = json.load(fh)["panels"]
    rows = [i for i, p in enumerate(panels) if p.get("type") == "row"]
    start = next(i for i in rows if panels[i]["title"].startswith("AI:"))
    end = next(i for i in rows if panels[i]["title"] == "Capacity")
    return [p for p in panels[start + 1:end] if p.get("type") == "stat"]


class AiRowLinks(unittest.TestCase):
    def test_ai_row_has_stat_tiles(self):
        self.assertTrue(ai_row_stats())

    def test_every_ai_stat_tile_has_a_link(self):
        for p in ai_row_stats():
            with self.subTest(tile=p["title"]):
                self.assertTrue(p.get("links"), "no link on this tile")

    def test_frontier_spend_opens_the_gateway_board(self):
        spend = next(p for p in ai_row_stats() if p["title"] == "Frontier spend")
        self.assertTrue(spend["links"][0]["url"].startswith("/d/tockmox-ai-gateway"))


if __name__ == "__main__":
    unittest.main()
