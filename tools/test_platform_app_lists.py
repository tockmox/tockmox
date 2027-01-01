#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The platform layer gives an application's namespace the backup store's credentials.

platformNetpol.apps.<app> (the same switch the policy layer reads) makes the
platform layer's bootstrap Job copy the S3 credentials into that application's
namespace, and create the copy-target Role there, so a site does not list the
namespace by hand in garage.credentialsNamespaces. This test renders the platform
layer with `helm template` and shows:

  - with no application switch and no hand list, the render is the same as with
    an empty switch block (nothing is added);
  - a switch that is on adds its namespace to COPY_TO once, and creates the
    copy-target Role in that namespace;
  - a switch that is present but off keeps its namespace (a switched-off app
    keeps its backups);
  - a namespace the site already lists by hand stays, once;
  - an app that stores no data adds nothing.

It reuses the chart copy from tools/test_app_store_access.py. Needs helm and
PyYAML; it fetches nothing. Run it from anywhere:

    python3 tools/test_platform_app_lists.py
"""
import shutil
import unittest

from test_app_store_access import PLATFORM, Charts, recipes, keeps_data, switch

BOOTSTRAP_JOB_NAMES = {"tockmox-garage-bootstrap"}


def copy_to(docs):
    """The namespaces the bootstrap Job copies the credentials into, in order."""
    found = []
    for d in docs:
        if d["kind"] != "Job":
            continue
        for c in d["spec"]["template"]["spec"]["containers"]:
            for e in c.get("env") or []:
                if e["name"] == "COPY_TO":
                    found.append(e["value"].split())
    assert len(found) == 1, "expected one COPY_TO in the bootstrap Job, found %d" % len(found)
    return found[0]


def copy_target_roles(docs):
    """The namespaces that hold a copy-target Role of the bootstrap."""
    return sorted(d["metadata"]["namespace"] for d in docs
                  if d["kind"] == "Role" and d["metadata"]["name"] in BOOTSTRAP_JOB_NAMES
                  and d["metadata"].get("namespace"))


class PlatformAppLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if shutil.which("helm") is None:
            raise unittest.SkipTest("helm is not installed")
        cls.charts = Charts()
        all_recipes = recipes()
        cls.with_data = [a for a, r in all_recipes.items() if keeps_data(r)]
        cls.no_data = [a for a, r in all_recipes.items() if not keeps_data(r)]
        cls.base = cls.charts.render(PLATFORM)
        cls.base_copy_to = copy_to(cls.base)

    @classmethod
    def tearDownClass(cls):
        cls.charts.close()

    def test_no_switch_renders_as_unset(self):
        empty = self.charts.render(PLATFORM, {"platformNetpol": {"apps": {}}})
        self.assertEqual(empty, self.base)

    def test_an_app_on_adds_its_namespace_once(self):
        for app in self.with_data:
            with self.subTest(app=app):
                docs = self.charts.render(PLATFORM, switch(app))
                targets = copy_to(docs)
                self.assertEqual(targets, self.base_copy_to + [app])
                self.assertEqual(len(targets), len(set(targets)))
                self.assertIn(app, copy_target_roles(docs))

    def test_an_app_switched_off_keeps_its_namespace(self):
        for app in self.with_data:
            with self.subTest(app=app):
                docs = self.charts.render(PLATFORM, switch(app, enabled=False))
                self.assertEqual(copy_to(docs), self.base_copy_to + [app])
                self.assertIn(app, copy_target_roles(docs))

    def test_all_on_adds_each_once(self):
        docs = self.charts.render(PLATFORM, switch(*self.with_data))
        targets = copy_to(docs)
        self.assertEqual(targets, self.base_copy_to + self.with_data)
        self.assertEqual(len(targets), len(set(targets)))

    def test_a_hand_listed_namespace_stays_once(self):
        app = "tandoor"
        hand = ["tockmox-ai", app, "my-own-app"]
        by_hand = self.charts.render(PLATFORM, {"garage": {"credentialsNamespaces": hand}})
        self.assertEqual(copy_to(by_hand), hand)
        both = self.charts.render(PLATFORM, dict(switch(app), garage={"credentialsNamespaces": hand}))
        targets = copy_to(both)
        self.assertEqual(targets.count(app), 1)
        self.assertEqual(sorted(targets), sorted(hand))

    def test_an_app_that_stores_no_data_adds_none(self):
        self.assertTrue(self.no_data, "no recipe stores no data: the case is not covered")
        for app in self.no_data:
            with self.subTest(app=app):
                docs = self.charts.render(PLATFORM, switch(app))
                self.assertEqual(copy_to(docs), self.base_copy_to)
                self.assertNotIn(app, copy_target_roles(docs))


if __name__ == "__main__":
    unittest.main(verbosity=2)
