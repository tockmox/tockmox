#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One switch, global.chatWebSearch, lets the chat console use SearXNG for web search.

The key is read by three layers, so one line in the site's global.yaml does all of it:

  - the AI layer puts the search settings in the console's settings ConfigMap;
  - the policy layer lets the console reach SearXNG, on its port and nothing else;
  - the SearXNG chart lets the console in, and offers the JSON answer the console reads.

Off (the default) changes none of them: SearXNG stays a page for people, with
HTML results only and no path in from the console.

Needs helm and PyYAML. Each chart is rendered from a temporary copy that keeps
only the in-tree library chart as a dependency, so it runs without
`helm dependency build` and fetches nothing:

    python3 tools/test_chat_web_search.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_NAME = "tockmox-ai-openwebui-env"
EGRESS = "allow-egress-openwebui"
ON = {"global": {"chatWebSearch": True}}


class Charts:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="chat-web-search-")
        self.dirs = {}
        for key, src in (("ai", "charts/tockmox-ai"), ("policy", "charts/tockmox-policy"),
                         ("searxng", "apps/searxng/chart")):
            dest = os.path.join(self.tmp, key)
            shutil.copytree(os.path.join(ROOT, src), dest, ignore=shutil.ignore_patterns("charts", "Chart.lock"))
            chart_yaml = os.path.join(dest, "Chart.yaml")
            with open(chart_yaml) as fh:
                chart = yaml.safe_load(fh)
            deps = [d for d in chart.get("dependencies") or [] if d["name"] == "tockmox-common"]
            if deps:
                os.makedirs(os.path.join(dest, "charts"))
                shutil.copytree(os.path.join(ROOT, "charts", "tockmox-common"),
                                os.path.join(dest, "charts", "tockmox-common"),
                                ignore=shutil.ignore_patterns("charts", "Chart.lock"))
                for d in deps:
                    d["repository"] = ""
            chart["dependencies"] = deps
            with open(chart_yaml, "w") as fh:
                yaml.safe_dump(chart, fh, sort_keys=False)
            self.dirs[key] = dest

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def render(self, key, overlay=None, show=None, searxng_on=False):
        args = ["helm", "template", key, self.dirs[key], "--namespace", key,
                "-f", os.path.join(ROOT, "ci", "values.yaml")]
        overlays = [overlay or {}]
        if searxng_on:
            overlays.append({"searxng": {"enabled": True}})
        for o in overlays:
            fd, path = tempfile.mkstemp(dir=self.tmp, suffix=".yaml")
            with os.fdopen(fd, "w") as fh:
                yaml.safe_dump(o, fh)
            args += ["-f", path]
        if show:
            args += ["--show-only", show]
        done = subprocess.run(args, capture_output=True, text=True)
        if done.returncode != 0:
            raise AssertionError("helm template %s failed: %s" % (key, done.stderr.strip()[-1500:]))
        return [d for d in yaml.safe_load_all(done.stdout) if d]


def named(docs, kind, name):
    return [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name]


class ChatWebSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.charts = Charts()

    @classmethod
    def tearDownClass(cls):
        cls.charts.close()

    def console_env(self, overlay=None):
        docs = self.charts.render("ai", overlay, show="templates/openwebui-env.yaml")
        found = named(docs, "ConfigMap", ENV_NAME)
        self.assertEqual(len(found), 1)
        return found[0]["data"]

    def egress(self, overlay=None):
        docs = self.charts.render("policy", overlay)
        found = named(docs, "NetworkPolicy", EGRESS)
        self.assertEqual(len(found), 1)
        return found[0]["spec"]["egress"]

    def searxng(self, overlay=None):
        return self.charts.render("searxng", overlay, searxng_on=True)

    def settings(self, docs):
        cm = named(docs, "ConfigMap", "searxng")[0]
        return yaml.safe_load(cm["data"]["settings.yml"])

    def test_off_by_default(self):
        data = self.console_env()
        self.assertFalse([k for k in data if "SEARCH" in k or "SEARXNG" in k], data)
        for rule in self.egress():
            self.assertNotIn("searxng", str(rule))
        docs = self.searxng()
        self.assertEqual(self.settings(docs)["search"]["formats"], ["html"])
        self.assertEqual(named(docs, "NetworkPolicy", "allow-from-chat"), [])

    def test_explicit_false_is_the_default(self):
        off = {"global": {"chatWebSearch": False}}
        self.assertEqual(self.console_env(off), self.console_env())
        self.assertEqual(self.egress(off), self.egress())
        self.assertEqual(self.settings(self.searxng(off))["search"]["formats"], ["html"])

    def test_console_is_told_where_to_search(self):
        data = self.console_env(ON)
        self.assertEqual(data["ENABLE_WEB_SEARCH"], "true")
        self.assertEqual(data["WEB_SEARCH_ENGINE"], "searxng")
        self.assertEqual(data["SEARXNG_QUERY_URL"], "http://searxng.searxng.svc:8080/search?q=<query>")
        self.assertEqual(data["ENABLE_ADMIN_CHAT_ACCESS"], "false")

    def test_console_may_reach_searxng_and_nothing_wider(self):
        rules = self.egress(ON)
        added = [r for r in rules if "searxng" in str(r)]
        self.assertEqual(len(added), 1, rules)
        self.assertEqual(added[0]["to"], [{
            "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "searxng"}},
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": "searxng"}},
        }])
        self.assertEqual(added[0]["ports"], [{"protocol": "TCP", "port": 8080}])
        self.assertEqual(len(rules), len(self.egress()) + 1)

    def test_searxng_offers_json_and_lets_only_the_console_in(self):
        docs = self.searxng(ON)
        self.assertEqual(self.settings(docs)["search"]["formats"], ["html", "json"])
        pol = named(docs, "NetworkPolicy", "allow-from-chat")
        self.assertEqual(len(pol), 1)
        spec = pol[0]["spec"]
        self.assertEqual(spec["podSelector"], {"matchLabels": {"app.kubernetes.io/name": "searxng"}})
        self.assertEqual(spec["policyTypes"], ["Ingress"])
        self.assertEqual(spec["ingress"], [{
            "from": [{
                "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "tockmox-ai"}},
                "podSelector": {"matchLabels": {"app.kubernetes.io/component": "open-webui"}},
            }],
            "ports": [{"protocol": "TCP", "port": 8080}],
        }])

    def test_settings_change_rolls_searxng(self):
        def checksum(overlay):
            dep = named(self.searxng(overlay), "Deployment", "searxng")[0]
            return dep["spec"]["template"]["metadata"]["annotations"]["checksum/settings"]
        self.assertNotEqual(checksum(None), checksum(ON))


if __name__ == "__main__":
    unittest.main()
