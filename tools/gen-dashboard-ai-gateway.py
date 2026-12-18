#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generates the Tockmox / AI Gateway and Spend board (uid tockmox-ai-gateway): the L1 page behind the Overview's AI row.

Gateway golden signals (requests, errors, latency), spend by model and by key, key budgets, and the local
engines per node. Every tile follows the house rule from the Overview: ABSENCE IS NOT GREEN. A query that can
return nothing carries a null mapping, and null renders grey with a word.

Generated, not hand-edited: change this file, run it, commit both.

    python3 tools/gen-dashboard-ai-gateway.py            write charts/tockmox-observability/dashboards/ai-gateway.json
    python3 tools/gen-dashboard-ai-gateway.py --check    exit 1 if the committed JSON is not what this file generates

Only metric families already read elsewhere in this repo are used: LiteLLM's request, latency, spend and key
budget series, and the inference node exporter's engine series.
"""
import json
import os
import sys

DS = {"type": "prometheus", "uid": "${datasource}"}
GREY, GREEN, AMBER, RED, BLUE = "#808080", "green", "orange", "red", "#6FB3DD"
_id = [0]


def nid():
    _id[0] += 1
    return _id[0]


def t(expr, legend="", ref="A", instant=True):
    d = {"datasource": DS, "expr": expr, "refId": ref, "legendFormat": legend}
    if instant:
        d["instant"] = True
        d["range"] = False
    return d


def steps(*pairs):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in pairs]}


def unknown_map(text="no data"):
    return [{"type": "special", "options": {"match": "null", "result": {"text": text, "color": GREY, "index": 0}}},
            {"type": "special", "options": {"match": "nan", "result": {"text": text, "color": GREY, "index": 1}}}]


def stat(title, targets, x, y, w=4, h=5, unit="none", thr=None, mappings=None, desc="", decimals=None,
         color_mode="background", text_mode="value"):
    p = {"id": nid(), "type": "stat", "title": title, "description": desc, "datasource": DS,
         "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
         "fieldConfig": {"defaults": {"unit": unit, "thresholds": thr or steps((None, GREY)),
                                      "mappings": mappings or [], "color": {"mode": "thresholds"},
                                      "noValue": "no data"}, "overrides": []},
         "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                     "colorMode": color_mode, "graphMode": "none", "textMode": text_mode,
                     "justifyMode": "center", "orientation": "auto", "wideLayout": True}}
    if decimals is not None:
        p["fieldConfig"]["defaults"]["decimals"] = decimals
    return p


def timeseries(title, targets, x, y, w=8, h=7, unit="short", desc="", stacked=False):
    custom = {"drawStyle": "line", "fillOpacity": 10}
    if stacked:
        custom = {"drawStyle": "bars", "stacking": {"mode": "normal"}, "fillOpacity": 70, "barAlignment": 0}
    return {"id": nid(), "type": "timeseries", "title": title, "description": desc, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
            "fieldConfig": {"defaults": {"unit": unit, "custom": custom}, "overrides": []},
            "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}}}


def bars(title, expr, legend, x, y, w=8, h=7, unit="currencyUSD", desc="", color="orange", maximum=None):
    d = {"unit": unit, "decimals": 2, "color": {"mode": "fixed", "fixedColor": color}, "min": 0}
    if maximum is not None:
        d["max"] = maximum
    return {"id": nid(), "type": "bargauge", "title": title, "description": desc, "datasource": DS,
            "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": [t(expr, legend)],
            "fieldConfig": {"defaults": d},
            "options": {"orientation": "horizontal", "displayMode": "basic", "showUnfilled": True,
                        "reduceOptions": {"calcs": ["lastNotNull"], "values": True}}}


def row(title, y):
    return {"id": nid(), "type": "row", "title": title, "collapsed": False, "gridPos": {"x": 0, "y": y, "w": 24, "h": 1}, "panels": []}


panels = []
y = 0
HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.join(HERE, "..", "charts", "tockmox-observability", "dashboards")
# The brand header every product board carries, taken from a sibling board so there is one copy of it.
with open(os.path.join(DASH, "traefik.json"), encoding="utf-8") as fh:
    header = json.load(fh)["panels"][0]
assert header.get("type") == "text" and "tockmox-logo" in header["options"]["content"], "traefik.json no longer opens with the brand header"
panels.append({"id": nid(), "type": "text", "title": "", "gridPos": {"x": 0, "y": y, "w": 24, "h": 2},
               "options": dict(header["options"]), "transparent": header.get("transparent", False)})
y += 2
panels.append({"id": nid(), "type": "text", "title": "", "gridPos": {"x": 0, "y": y, "w": 24, "h": 2}, "transparent": True,
               "options": {"mode": "markdown", "content":
                           "**The AI gateway and what it costs.** Grey means *no data*, which is never healthy: the source did not answer or is not installed. "
                           "LiteLLM's counters are born at a series' first request, so a restart makes a rate read low until traffic returns."}})
y += 2

REQ = "litellm_proxy_total_requests_metric_total"
LAT = "litellm_request_total_latency_metric_bucket"
SPEND = "litellm_spend_metric_total"

# ---------------------------------------------------------------- golden signals
panels.append(row("Gateway golden signals", y)); y += 1
panels.append(stat("Gateway errors (24h)", [t(f'(sum(increase({REQ}{{status_code!~"2.."}}[24h])) or on() vector(0)) / sum(increase({REQ}[24h]))')],
                   0, y, unit="percentunit", decimals=1, thr=steps((None, GREEN), (0.02, AMBER), (0.1, RED)),
                   mappings=unknown_map("no traffic"),
                   desc="Non-2xx share of LiteLLM requests over a day. Grey: no request was counted."))
panels.append(stat("Gateway p95 (24h)", [t(f"histogram_quantile(0.95, sum by (le) (rate({LAT}[24h])))")],
                   4, y, unit="s", decimals=1, thr=steps((None, GREEN), (120, AMBER), (300, RED)), mappings=unknown_map("no traffic"),
                   desc="95th percentile of a whole request through the gateway over a day, long generations included, which is why the bands are minutes."))
panels.append(stat("Requests (24h)", [t(f"sum(increase({REQ}[24h]))")],
                   8, y, unit="short", decimals=0, color_mode="value", thr=steps((None, BLUE)), mappings=unknown_map("no traffic"),
                   desc="Requests LiteLLM counted over a day. increase() cannot see a counter's first sample, so after a restart this undercounts."))
y += 5
panels.append(timeseries("Requests per second, by status", [t(f"sum by (status_code) (rate({REQ}[5m]))", "{{status_code}}", instant=False)],
                         0, y, w=8, unit="reqps", desc="LiteLLM request rate split by HTTP status code."))
panels.append(timeseries("Error share", [t(f'sum(rate({REQ}{{status_code!~"2.."}}[5m])) / sum(rate({REQ}[5m]))', "non-2xx", instant=False)],
                         8, y, w=8, unit="percentunit", desc="Non-2xx share of requests over 5 minutes. A gap means no traffic, not no errors."))
panels.append(timeseries("Latency quantiles", [t(f"histogram_quantile({q}, sum by (le) (rate({LAT}[5m])))", f"p{int(q * 100)}", ref, instant=False)
                                               for q, ref in ((0.5, "A"), (0.95, "B"), (0.99, "C"))],
                         16, y, w=8, unit="s", desc="Whole-request latency through the gateway over 5 minutes."))
y += 7

# ---------------------------------------------------------------- spend
panels.append(row("Spend", y)); y += 1
panels.append(stat("Spend, last 24h", [t(f"sum(increase({SPEND}[24h]))")], 0, y, w=4, h=7, unit="currencyUSD", decimals=2,
                   color_mode="value", thr=steps((None, BLUE)), mappings=unknown_map("no gateway spend metric"),
                   desc="LiteLLM's computed cost (USD by its price map; not an invoice). Counts what went through the gateway only."))
panels.append(bars("Spend by model, last 7 days", f"sort_desc(sum by (model) (increase({SPEND}[7d])) > 0)", "{{model}}", 4, y, w=10, h=7,
                   desc="Computed cost per model over a week. Local models cost 0 here unless a notional price is set, so they do not appear."))
panels.append(bars("Spend by key, last 7 days", f"sort_desc(sum by (api_key_alias) (increase({SPEND}[7d])) > 0)", "{{api_key_alias}}", 14, y, w=10, h=7,
                   desc="Computed cost per gateway key (its alias) over a week."))
y += 7
panels.append(timeseries("Spend per day, by model", [t(f"sum by (model) (increase({SPEND}[1d]))", "{{model}}", instant=False)],
                         0, y, w=24, h=7, unit="currencyUSD", stacked=True,
                         desc="Computed cost per day, by model."))
y += 7

# ---------------------------------------------------------------- key budgets
panels.append(row("Key budgets", y)); y += 1
BUDGET = "litellm_remaining_api_key_budget_metric / litellm_api_key_max_budget_metric"
panels.append(stat("Least budget left on a key", [t(f"min({BUDGET})")], 0, y, w=6, h=7, unit="percentunit", decimals=0,
                   thr=steps((None, RED), (0.05, AMBER), (0.2, GREEN)), mappings=unknown_map("no key budget reported"),
                   desc="The tightest key's remaining budget, over keys that have a max budget. By default LiteLLM reports a key's budget only after that key's first request "
                        "since the proxy started. Grey means no budget was reported, not that none is set."))
panels.append(bars("Budget left, by key", f"sort({BUDGET})", "{{api_key_alias}}", 6, y, w=18, h=7, unit="percentunit", color="green", maximum=1,
                   desc="Share of each key's max budget still unspent, lowest first. Only keys with a max budget are listed."))
y += 7

# ---------------------------------------------------------------- local engines
panels.append(row("Local engines per node", y)); y += 1
panels.append(stat("Local engines down", [t("count(tockmox_ai_node_engine_healthy == 0) or (count(tockmox_ai_node_engine_healthy) * 0)")],
                   0, y, w=6, h=7, thr=steps((None, GREEN), (1, RED)), mappings=unknown_map("no AI nodes enrolled"),
                   desc="Inference engines on enrolled AI nodes that report unhealthy. Grey: no AI node is enrolled."))
panels.append(timeseries("Engines healthy, by node", [t("sum by (ai_node) (tockmox_ai_node_engine_healthy)", "{{ai_node}}", instant=False)],
                         6, y, w=9, h=7, unit="short", desc="Healthy inference engines on each enrolled AI node."))
panels.append(timeseries("Engine restarts, by node", [t("sum by (ai_node, label) (increase(tockmox_ai_node_engine_restarts_total[1h]))", "{{ai_node}} {{label}}", instant=False)],
                         15, y, w=9, h=7, unit="short", stacked=True,
                         desc="Restarts the engine watch made per hour: an engine that was up but unhealthy."))
y += 7

board = {
    "uid": "tockmox-ai-gateway", "title": "Tockmox / AI Gateway and Spend",
    "description": "L1: the AI gateway's golden signals, spend by model and by key, key budgets, and the local engines per node.",
    "tags": ["tockmox", "product", "tier-l1", "ai"],
    "editable": False, "graphTooltip": 1, "refresh": "1m", "schemaVersion": 39,
    "time": {"from": "now-24h", "to": "now"},
    "links": [{"asDropdown": True, "icon": "external link", "includeVars": False, "keepTime": True, "tags": ["tockmox"],
               "targetBlank": False, "title": "Tockmox dashboards", "type": "dashboards"}],
    "templating": {"list": [{"current": {"text": "Prometheus", "value": "Prometheus"}, "hide": 0, "label": "Data source",
                             "name": "datasource", "query": "prometheus", "type": "datasource"}]},
    "panels": panels,
}

OUT = os.path.join(DASH, "ai-gateway.json")
text = json.dumps(board, indent=2) + "\n"
if "--check" in sys.argv:
    try:
        with open(OUT, encoding="utf-8") as fh:
            same = fh.read() == text
    except FileNotFoundError:
        same = False
    print("ai-gateway.json is " + ("current" if same else "STALE: run tools/gen-dashboard-ai-gateway.py"))
    sys.exit(0 if same else 1)
with open(OUT, "w", encoding="utf-8") as fh:
    fh.write(text)
print("wrote", os.path.relpath(OUT))
