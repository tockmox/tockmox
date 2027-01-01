#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The page's own switch, apps.<app>.enabled, lets an application that keeps data reach the backup store.

Platform > Settings saves apps.<app>.enabled. The policy layer counts an application as switched when that key
is present, true or false, or when the older platformNetpol.apps.<app> is present, and then adds the
application's namespace to the clients of the object store's S3 port (allow-s3-from-backup-clients). This test
renders the layers with `helm template` and shows:

  - the key set to true adds exactly the app's namespace, to port 3900 only;
  - the key set to false keeps that access (a switched-off app keeps its backups);
  - no key adds nothing, and the render is the same as with an empty apps block;
  - the older key alone still works, and both keys together add the name once;
  - a name in the site's own list is not repeated;
  - an app that stores no data adds none;
  - the policy layer changes nothing but that one rule;
  - no chart's defaults set apps.<app>.enabled for an app that keeps data, because the key's presence is
    what grants the access;
  - the settings check accepts the four names from its fixed list with no chart default, and a name that
    is not on the list is still refused;
  - the platform layer renders with the key and makes no Namespace of its own for the app, so the app's own
    chart stays the only owner of it.

It reuses the chart copy of tools/test_app_store_access.py. Needs helm and PyYAML; it fetches nothing:

    python3 tools/test_app_store_access_page_switch.py
"""
import glob
import json
import os
import re
import shutil
import unittest

import yaml

from test_app_store_access import (PLATFORM, POLICY, ROOT, Charts, keeps_data, recipes, s3_clients,
                                   switch, without_s3_policy)

DATA_APPS = ["actual", "grocy", "tandoor", "vaultwarden"]


def page(*apps, **extra):
    """An overlay as the page writes it: apps.<app>.enabled."""
    enabled = extra.pop("enabled", True)
    overlay = {"apps": {a: {"enabled": enabled} for a in apps}}
    if extra.get("extra_clients"):
        overlay["platformNetpol"] = {"extraS3ClientNamespaces": list(extra["extra_clients"])}
    return overlay


def both(page_apps, old_apps):
    """The page's key on some apps and the older key on others."""
    overlay = page(*page_apps)
    overlay.update(switch(*old_apps))
    return overlay


class PageSwitch(unittest.TestCase):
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

    def test_the_four_apps_are_the_ones_that_keep_data(self):
        self.assertEqual(sorted(self.with_data), DATA_APPS)

    def test_key_true_adds_exactly_its_namespace(self):
        for app in self.with_data:
            with self.subTest(app=app):
                docs = self.charts.render(POLICY, page(app))
                clients, ports = s3_clients(docs)
                self.assertEqual(clients, self.base_clients + [app])
                self.assertEqual(ports, [("TCP", 3900)])
                self.assertEqual(without_s3_policy(docs), without_s3_policy(self.base),
                                 "turning %s on changed something besides the S3 policy" % app)

    def test_key_false_keeps_the_access(self):
        for app in self.with_data:
            with self.subTest(app=app):
                docs = self.charts.render(POLICY, page(app, enabled=False))
                clients, ports = s3_clients(docs)
                self.assertEqual(clients, self.base_clients + [app])
                self.assertEqual(ports, [("TCP", 3900)])
                self.assertEqual(without_s3_policy(docs), without_s3_policy(self.base))

    def test_no_key_gives_no_access(self):
        self.assertEqual(self.charts.render(POLICY, {"apps": {}}), self.base)
        for app in self.recipes:
            self.assertNotIn(app, self.base_clients, "%s is a client with no key" % app)

    def test_one_app_on_leaves_the_others_out(self):
        docs = self.charts.render(POLICY, page("tandoor"))
        clients, _ = s3_clients(docs)
        for app in self.recipes:
            if app != "tandoor":
                self.assertNotIn(app, clients)

    def test_the_old_key_alone_still_works(self):
        for app in self.with_data:
            with self.subTest(app=app):
                clients, _ = s3_clients(self.charts.render(POLICY, switch(app)))
                self.assertEqual(clients, self.base_clients + [app])
                clients, _ = s3_clients(self.charts.render(POLICY, switch(app, enabled=False)))
                self.assertEqual(clients, self.base_clients + [app])

    def test_both_keys_add_the_name_once(self):
        docs = self.charts.render(POLICY, both(self.with_data, self.with_data))
        clients, ports = s3_clients(docs)
        self.assertEqual(clients, self.base_clients + self.with_data)
        self.assertEqual(len(clients), len(set(clients)))
        self.assertEqual(ports, [("TCP", 3900)])

    def test_the_two_keys_on_different_apps_add_each_once(self):
        docs = self.charts.render(POLICY, both(["tandoor", "actual"], ["actual", "grocy"]))
        clients, _ = s3_clients(docs)
        self.assertEqual(sorted(clients), sorted(self.base_clients + ["tandoor", "actual", "grocy"]))
        self.assertEqual(len(clients), len(set(clients)))

    def test_a_hand_written_list_is_not_repeated(self):
        docs = self.charts.render(POLICY, page("tandoor", extra_clients=["tandoor", "my-own-app"]))
        clients, _ = s3_clients(docs)
        self.assertEqual(clients, self.base_clients + ["tandoor", "my-own-app"])

    def test_an_app_that_stores_no_data_adds_none(self):
        # Its name is not on the settings check's list, so the page's key for it is refused, and the
        # older key, which the schema accepts, adds nothing.
        self.assertTrue(self.no_data, "no recipe stores no data: the case is not covered")
        for app in self.no_data:
            with self.subTest(app=app):
                with self.assertRaises(AssertionError):
                    self.charts.render(POLICY, page(app))
                self.assertEqual(self.charts.render(POLICY, switch(app)), self.base)

    def test_all_on_changes_only_the_s3_policy(self):
        docs = self.charts.render(POLICY, page(*self.with_data))
        self.assertEqual(without_s3_policy(docs), without_s3_policy(self.base))

    def test_no_chart_default_sets_the_key_for_a_data_app(self):
        # A default of enabled: false would grant every site the access, so no layer may carry one.
        checked = 0
        for path in sorted(glob.glob(os.path.join(ROOT, "charts", "*", "values.yaml"))):
            with open(path) as fh:
                apps = (yaml.safe_load(fh) or {}).get("apps") or {}
            checked += 1
            for app in DATA_APPS:
                self.assertNotIn(app, apps, "%s sets apps.%s by default" % (path, app))
        self.assertTrue(checked)
        with open(os.path.join(ROOT, "ci", "values.yaml")) as fh:
            ci_apps = (yaml.safe_load(fh) or {}).get("apps") or {}
        for app in DATA_APPS:
            self.assertNotIn(app, ci_apps, "ci/values.yaml sets apps.%s" % app)

    def test_the_platform_layer_renders_with_the_key_and_makes_no_namespace_for_it(self):
        # The application's own chart is the only owner of its Namespace; two owners fight over it.
        docs = self.charts.render(PLATFORM, page(*DATA_APPS))
        for app in DATA_APPS:
            made = [d for d in docs if d["kind"] == "Namespace" and d["metadata"]["name"] == app]
            self.assertEqual(made, [], "the platform layer makes Namespace %s" % app)


class SettingsCheck(unittest.TestCase):
    """The names are accepted through a fixed list, not through a chart default."""

    @classmethod
    def setUpClass(cls):
        if shutil.which("helm") is None:
            raise unittest.SkipTest("helm is not installed")
        cls.charts = Charts()

    @classmethod
    def tearDownClass(cls):
        cls.charts.close()

    def test_the_fixed_list_holds_the_four_names(self):
        with open(os.path.join(ROOT, "tools", "check-values-typos.sh")) as fh:
            text = fh.read()
        found = re.search(r"^names \|= \{([^}]*)\}", text, re.M)
        self.assertIsNotNone(found, "the fixed list is not in tools/check-values-typos.sh")
        self.assertEqual(sorted(re.findall(r'"([^"]+)"', found.group(1))), DATA_APPS)

    def test_every_schema_lists_the_four_names(self):
        paths = sorted(glob.glob(os.path.join(ROOT, "charts", "tockmox-*", "values.schema.json")))
        self.assertTrue(paths)
        for path in paths:
            with open(path) as fh:
                enum = json.load(fh)["properties"]["apps"]["propertyNames"]["enum"]
            for app in DATA_APPS:
                self.assertIn(app, enum, "%s does not list %s" % (path, app))

    def test_the_four_names_render_in_the_two_layers_that_read_them(self):
        for layer in (POLICY, PLATFORM):
            with self.subTest(layer=layer):
                self.charts.render(layer, page(*DATA_APPS))

    def test_a_name_that_is_not_on_the_list_is_still_refused(self):
        for layer in (POLICY, PLATFORM):
            for name in ("tandor", "Tandoor", "no-such-app"):
                with self.subTest(layer=layer, name=name):
                    with self.assertRaises(AssertionError):
                        self.charts.render(layer, page(name))


if __name__ == "__main__":
    unittest.main(verbosity=2)
