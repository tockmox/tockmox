#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The application switch lives in the site's global.yaml: apps.<app>.enabled. Each application chart reads that and
falls back to its older <app>.enabled, so a site made by 0.9.x stays as it is.

    python3 tests/app-test/test_global_switch.py

No cluster and no network: it renders each chart with helm template and looks for the Namespace the chart makes
only when the application is on. A chart that renders nothing is off.
"""
import json
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APPS = ["actual", "grocy", "searxng", "tandoor"]
BASE = {"global": {"internalDomain": "int.example.com", "certIssuer": "example-ca",
                   "serviceCIDR": "198.51.100.0/24", "lanCIDR": "192.0.2.0/24"}}


def render(app, values):
    """The rendered manifests of one application chart, given a values object."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "values.json")
        with open(path, "w") as fh:
            json.dump({**BASE, **values}, fh)
        out = subprocess.run(
            ["helm", "template", app, os.path.join(ROOT, "apps", app, "chart"), "--namespace", app, "-f", path],
            capture_output=True, text=True)
    if out.returncode != 0:
        raise AssertionError("helm template %s failed: %s" % (app, out.stderr.strip()[-600:]))
    return out.stdout


def is_on(app, values):
    return "kind: Namespace" in render(app, values)


class GlobalSwitch(unittest.TestCase):
    def each(self, check):
        for app in APPS:
            with self.subTest(app=app):
                check(app)

    def test_on_by_the_new_key(self):
        self.each(lambda app: self.assertTrue(is_on(app, {"apps": {app: {"enabled": True}}})))

    def test_on_by_the_old_key(self):
        self.each(lambda app: self.assertTrue(is_on(app, {app: {"enabled": True}})))

    def test_off_when_both_are_absent(self):
        self.each(lambda app: self.assertFalse(is_on(app, {})))

    def test_off_when_apps_names_no_application(self):
        self.each(lambda app: self.assertFalse(is_on(app, {"apps": {}})))

    def test_the_new_key_wins_over_the_old_one(self):
        def check(app):
            self.assertTrue(is_on(app, {"apps": {app: {"enabled": True}}, app: {"enabled": False}}))
            self.assertFalse(is_on(app, {"apps": {app: {"enabled": False}}, app: {"enabled": True}}))
        self.each(check)

    def test_another_application_does_not_switch_this_one(self):
        def check(app):
            other = [a for a in APPS if a != app][0]
            self.assertFalse(is_on(app, {"apps": {other: {"enabled": True}}}))
        self.each(check)

    def test_an_unknown_application_name_is_ignored(self):
        self.each(lambda app: self.assertFalse(is_on(app, {"apps": {"no-such-app": {"enabled": True}}})))

    def test_a_value_that_is_not_a_boolean_is_refused(self):
        def check(app):
            with self.assertRaises(AssertionError):
                render(app, {"apps": {app: {"enabled": "yes"}}})
        self.each(check)


if __name__ == "__main__":
    unittest.main()
