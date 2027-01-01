#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The Vaultwarden switch lives in the site's global.yaml: apps.vaultwarden.enabled. The chart reads that and falls
back to its older vaultwarden.enabled, so a site made by 0.9.x stays as it is. The Secrets keep their protection
when the switch goes off: Argo CD neither prunes them nor deletes them.

    python3 tests/app-test/test_global_switch_vaultwarden.py

No cluster and no network: it renders the chart with helm template and looks for the Namespace the chart makes
only when the application is on. A chart that renders nothing is off.
"""
import json
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = "vaultwarden"
BASE = {"global": {"internalDomain": "int.example.com", "certIssuer": "example-ca",
                   "serviceCIDR": "198.51.100.0/24", "lanCIDR": "192.0.2.0/24"}}
# The chart refuses to make the namespace without the first account. Every render below carries it.
FIRST = "person@example.com"
KEEP = "argocd.argoproj.io/sync-options: Prune=false,Delete=false"


def render(values):
    """The rendered manifests of the Vaultwarden chart, given a values object."""
    merged = {**BASE, **values}
    merged[APP] = {"firstAccount": FIRST, **values.get(APP, {})}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "values.json")
        with open(path, "w") as fh:
            json.dump(merged, fh)
        out = subprocess.run(
            ["helm", "template", APP, os.path.join(ROOT, "apps", APP, "chart"), "--namespace", APP, "-f", path],
            capture_output=True, text=True)
    if out.returncode != 0:
        raise AssertionError("helm template %s failed: %s" % (APP, out.stderr.strip()[-600:]))
    return out.stdout


def is_on(values):
    return "kind: Namespace" in render(values)


class GlobalSwitchVaultwarden(unittest.TestCase):
    def test_on_by_the_new_key(self):
        self.assertTrue(is_on({"apps": {APP: {"enabled": True}}}))

    def test_on_by_the_old_key(self):
        self.assertTrue(is_on({APP: {"enabled": True}}))

    def test_off_when_both_are_absent(self):
        self.assertFalse(is_on({}))

    def test_off_when_apps_names_no_application(self):
        self.assertFalse(is_on({"apps": {}}))

    def test_the_new_key_wins_over_the_old_one(self):
        self.assertTrue(is_on({"apps": {APP: {"enabled": True}}, APP: {"enabled": False}}))
        self.assertFalse(is_on({"apps": {APP: {"enabled": False}}, APP: {"enabled": True}}))

    def test_another_application_does_not_switch_this_one(self):
        self.assertFalse(is_on({"apps": {"tandoor": {"enabled": True}}}))

    def test_an_unknown_application_name_is_ignored(self):
        self.assertFalse(is_on({"apps": {"no-such-app": {"enabled": True}}}))

    def test_a_value_that_is_not_a_boolean_is_refused(self):
        with self.assertRaises(AssertionError):
            render({"apps": {APP: {"enabled": "yes"}}})

    def test_the_secrets_keep_their_protection_when_on(self):
        # Off renders no Secret at all, so the protection is on the Secrets a switched-on render makes: Argo CD
        # leaves any Secret that carries this annotation alone, also when the switch goes off and they are removed
        # from the render.
        secrets = [doc for doc in render({"apps": {APP: {"enabled": True}}}).split("\n---\n")
                   if "\nkind: Secret\n" in "\n" + doc]
        self.assertEqual(len(secrets), 2)
        for doc in secrets:
            self.assertIn(KEEP, doc)


if __name__ == "__main__":
    unittest.main()
