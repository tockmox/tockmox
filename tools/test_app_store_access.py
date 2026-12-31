#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""An application's own switch decides whether it may reach the backup store.

platformNetpol.apps.<app>.enabled in the policy layer adds that application's
namespace to the clients of the object store's S3 port (allow-s3-from-backup-
clients). This test renders the layers with `helm template` and shows:

  - an app whose switch is present keeps its access when it is switched off
    (enabled: false), so a switched-off app keeps its backups: it adds exactly
    its own namespace, to port 3900 only;
  - an app with no switch entry adds no access, and the render is the same as
    with no app keys at all;
  - an app that is on, and keeps data, adds exactly its own namespace, to port
    3900 only, with no wildcard and no other policy changed;
  - an app that stores no data (its recipe says so) adds none;
  - a site's own hand-written list keeps working, with no duplicate;
  - the platform layer still renders with an app switched on.

The set of apps that keep data is read from apps/*/recipe.yaml, so a new app
with a backup that is not added to the policy template fails here.

Needs helm and PyYAML. The layers are rendered from a temporary copy that has
only the in-tree library chart as a dependency, so it runs without
`helm dependency build` and fetches nothing. Run it from anywhere:

    python3 tools/test_app_store_access.py

Not yet wired into tools/check-all.sh.
"""
import glob
import os
import shutil
import subprocess
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POLICY = "tockmox-policy"
PLATFORM = "tockmox-platform"
S3_POLICY = "allow-s3-from-backup-clients"
NS_KEY = "kubernetes.io/metadata.name"


def recipes():
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "apps", "*", "recipe.yaml"))):
        with open(path) as fh:
            out[os.path.basename(os.path.dirname(path))] = yaml.safe_load(fh)
    return out


def keeps_data(recipe):
    """True when the recipe has a backup of its own (not a "stores no data" app)."""
    if recipe.get("stores_no_data"):
        return False
    return isinstance((recipe.get("parts") or {}).get("backup"), str)


class Charts:
    """The two layer charts, copied once with the library chart as their only dependency."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="app-store-access-")
        for name in (POLICY, PLATFORM):
            dest = os.path.join(self.tmp, name)
            shutil.copytree(os.path.join(ROOT, "charts", name), dest,
                            ignore=shutil.ignore_patterns("charts", "Chart.lock"))
            os.makedirs(os.path.join(dest, "charts"))
            shutil.copytree(os.path.join(ROOT, "charts", "tockmox-common"),
                            os.path.join(dest, "charts", "tockmox-common"),
                            ignore=shutil.ignore_patterns("charts", "Chart.lock"))
            chart_yaml = os.path.join(dest, "Chart.yaml")
            with open(chart_yaml) as fh:
                chart = yaml.safe_load(fh)
            chart["dependencies"] = [d for d in chart.get("dependencies") or [] if d["name"] == "tockmox-common"]
            for d in chart["dependencies"]:
                d["repository"] = ""
            with open(chart_yaml, "w") as fh:
                yaml.safe_dump(chart, fh, sort_keys=False)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def render(self, name, overlay=None):
        """The rendered documents of a layer, as a list, or the helm error as a failure."""
        args = ["helm", "template", name, os.path.join(self.tmp, name), "--namespace", name,
                "-f", os.path.join(ROOT, "ci", "values.yaml")]
        overlay_path = None
        if overlay:
            fd, overlay_path = tempfile.mkstemp(dir=self.tmp, suffix=".yaml")
            with os.fdopen(fd, "w") as fh:
                yaml.safe_dump(overlay, fh)
            args += ["-f", overlay_path]
        done = subprocess.run(args, capture_output=True, text=True)
        if done.returncode != 0:
            raise AssertionError("helm template %s failed: %s" % (name, done.stderr.strip()[-1500:]))
        return [d for d in yaml.safe_load_all(done.stdout) if d]


def policy_of(docs, name):
    found = [d for d in docs if d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == name]
    assert len(found) == 1, "expected one NetworkPolicy %s, found %d" % (name, len(found))
    return found[0]


def s3_clients(docs):
    """(namespaces named by the S3 policy, in order; its ports)."""
    pol = policy_of(docs, S3_POLICY)
    rules = pol["spec"]["ingress"]
    assert len(rules) == 1, "the S3 policy should have one ingress rule"
    names = []
    for peer in rules[0]["from"]:
        assert set(peer) == {"namespaceSelector"}, "a client must be a namespace and nothing wider: %r" % (peer,)
        labels = peer["namespaceSelector"].get("matchLabels") or {}
        assert set(labels) == {NS_KEY}, "a client must be selected by its name only: %r" % (peer,)
        names.append(labels[NS_KEY])
    return names, [(p["protocol"], p["port"]) for p in rules[0]["ports"]]


def without_s3_policy(docs):
    return [d for d in docs if not (d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == S3_POLICY)]


def switch(*apps, **extra):
    """An overlay turning the named apps on (or off, with enabled=False)."""
    enabled = extra.pop("enabled", True)
    overlay = {"platformNetpol": {"apps": {a: {"enabled": enabled} for a in apps}}}
    if extra.get("extra_clients"):
        overlay["platformNetpol"]["extraS3ClientNamespaces"] = list(extra["extra_clients"])
    return overlay


class AppStoreAccess(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("helm") is None:
            raise unittest.SkipTest("helm is not installed")
        cls.charts = Charts()
        cls.recipes = recipes()
        cls.with_data = [a for a, r in cls.recipes.items() if keeps_data(r)]
        cls.no_data = [a for a, r in cls.recipes.items() if not keeps_data(r)]
        cls.base = cls.charts.render(POLICY)
        cls.base_clients, cls.base_ports = s3_clients(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls.charts.close()

    def test_the_recipes_are_read(self):
        self.assertIn("tandoor", self.with_data)
        self.assertIn("searxng", self.no_data)
        self.assertTrue(self.with_data)

    def test_the_default_clients_and_port(self):
        self.assertEqual(self.base_ports, [("TCP", 3900)])
        for app in self.recipes:
            self.assertNotIn(app, self.base_clients, "%s is a client with no switch" % app)

    # TEST EDITED for the owner's ruling (2026-12-31 11:02 CT): a switch that is present but
    # off keeps its namespace as an S3 client (the ruling: a switched-off app
    # keeps its backups); it used to add nothing.
    def test_off_keeps_its_namespace_and_nothing_else(self):
        for app in self.with_data:
            with self.subTest(app=app):
                docs = self.charts.render(POLICY, switch(app, enabled=False))
                clients, ports = s3_clients(docs)
                self.assertEqual(clients, self.base_clients + [app])
                self.assertEqual(ports, [("TCP", 3900)])
                self.assertEqual(without_s3_policy(docs), without_s3_policy(self.base),
                                 "switching %s off changed something besides the S3 policy" % app)

    def test_an_empty_switch_block_renders_as_unset(self):
        self.assertEqual(self.charts.render(POLICY, {"platformNetpol": {"apps": {}}}), self.base)

    def test_on_adds_exactly_its_namespace(self):
        for app in self.with_data:
            with self.subTest(app=app):
                docs = self.charts.render(POLICY, switch(app))
                clients, ports = s3_clients(docs)
                self.assertEqual(clients, self.base_clients + [app])
                self.assertEqual(ports, [("TCP", 3900)])
                self.assertEqual(without_s3_policy(docs), without_s3_policy(self.base),
                                 "turning %s on changed something besides the S3 policy" % app)

    def test_all_on_adds_each_once(self):
        docs = self.charts.render(POLICY, switch(*self.with_data))
        clients, ports = s3_clients(docs)
        self.assertEqual(clients, self.base_clients + self.with_data)
        self.assertEqual(len(clients), len(set(clients)))
        self.assertEqual(ports, [("TCP", 3900)])

    def test_an_app_that_stores_no_data_adds_none(self):
        self.assertTrue(self.no_data, "no recipe stores no data: the case is not covered")
        for app in self.no_data:
            with self.subTest(app=app):
                docs = self.charts.render(POLICY, switch(app))
                self.assertEqual(docs, self.base)

    def test_one_app_on_leaves_the_others_out(self):
        docs = self.charts.render(POLICY, switch(self.with_data[0]))
        clients, _ = s3_clients(docs)
        for app in self.recipes:
            if app != self.with_data[0]:
                self.assertNotIn(app, clients)

    def test_a_hand_written_list_keeps_working_without_duplicates(self):
        app = "tandoor"
        by_hand = self.charts.render(POLICY, switch(extra_clients=[app, "my-own-app"]))
        clients, _ = s3_clients(by_hand)
        self.assertEqual(clients, self.base_clients + [app, "my-own-app"])
        both = self.charts.render(POLICY, switch(app, extra_clients=[app, "my-own-app"]))
        clients, _ = s3_clients(both)
        self.assertEqual(clients.count(app), 1)
        self.assertEqual(clients, self.base_clients + [app, "my-own-app"])
        mixed = self.charts.render(POLICY, switch(app, extra_clients=["my-own-app"]))
        clients, _ = s3_clients(mixed)
        self.assertEqual(sorted(clients), sorted(self.base_clients + [app, "my-own-app"]))

    def test_every_other_object_is_unchanged_with_all_on(self):
        docs = self.charts.render(POLICY, switch(*self.with_data))
        self.assertEqual(without_s3_policy(docs), without_s3_policy(self.base))

    def test_a_misspelt_app_is_refused(self):
        with self.assertRaises(AssertionError):
            self.charts.render(POLICY, switch("tandor"))

    # TEST EDITED for the owner's ruling (2026-12-31 10:38 CT): the platform layer now gives
    # each switched app's namespace the backup store's credentials, so the render changes
    # with an app on. It used to be unchanged; now only the bootstrap Job and the
    # copy-target objects in those namespaces differ (tools/test_platform_app_lists.py).
    def test_the_platform_layer_still_renders_with_an_app_on(self):
        base = self.charts.render(PLATFORM)
        on = self.charts.render(PLATFORM, switch(*self.with_data))
        removed = [d for d in base if d not in on]
        added = [d for d in on if d not in base]
        self.assertTrue(all(d["kind"] == "Job" for d in removed), "only the bootstrap Job may change")
        self.assertTrue(all(d["kind"] == "Job" or d["metadata"].get("namespace") in self.with_data
                            for d in added))


if __name__ == "__main__":
    unittest.main(verbosity=2)
