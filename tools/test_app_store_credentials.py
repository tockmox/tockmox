#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The page's own switch gives a data app the backup store's credentials, and one chart owns its namespace.

Platform > Settings saves apps.<app>.enabled. The platform layer's bootstrap Job copies the store's
credentials into a namespace, so it lists an application's namespace (garage.credentialsNamespaces, added
to and never replaced) when apps.<app> has the key enabled, true or false, or when the older
platformNetpol.apps.<app> is present. The namespace has to exist first, and the application's own chart makes
it later than the platform layer. So, when global.platformMakesNamespaces lists the app and the page's key is
present, the platform layer makes the namespace (garage.createCredentialsNamespaces' block, wave -3,
Prune=false and Delete=false) and the application's own chart stops declaring it. This test renders the
layers with `helm template` and shows:

  - key true: the namespace is in COPY_TO, once, with a copy-target Role;
  - key false: it keeps the credentials (a switched-off app keeps its backups);
  - key absent: no credentials, and the render is the same as with an empty apps block;
  - the older key alone still works, and both keys together add the name once;
  - a name the site lists by hand stays once, and is made once when it is also in createCredentialsNamespaces;
  - an app that stores no data (SearXNG) adds none;
  - no chart's defaults set apps.<app>, and global.platformMakesNamespaces is empty by default;
  - the Namespace of each data app is rendered exactly once across the platform layer and the app's own
    chart, in every state of the hand-over (key absent, true, false; older key or not; value unset or
    listing the app), and never nowhere for an app that is on;
  - the platform layer's Namespace keeps Prune=false and Delete=false, and the app chart's does too, so
    neither state between two syncs can delete it.

It reuses the chart copy of tools/test_app_store_access.py. Needs helm and PyYAML; it fetches nothing:

    python3 tools/test_app_store_credentials.py
"""
import glob
import itertools
import os
import shutil
import subprocess
import tempfile
import unittest

import yaml

from test_app_store_access import PLATFORM, ROOT, Charts, keeps_data, recipes
from test_platform_app_lists import copy_target_roles, copy_to

DATA_APPS = ["actual", "grocy", "tandoor", "vaultwarden"]
KEEP = "Prune=false,Delete=false"


def page(*apps, enabled=True, **extra):
    """An overlay as the page writes it: apps.<app>.enabled."""
    overlay = {"apps": {a: {"enabled": enabled} for a in apps}}
    overlay.update(extra)
    return overlay


def old(*apps):
    """An overlay with the older key: platformNetpol.apps.<app>."""
    return {"platformNetpol": {"apps": {a: {"enabled": True} for a in apps}}}


def hand_over(*apps):
    return {"global": {"platformMakesNamespaces": list(apps)}}


def merged(*overlays):
    out = {}
    for overlay in overlays:
        for key, value in overlay.items():
            if isinstance(value, dict) and isinstance(out.get(key), dict):
                out[key] = merged(out[key], value)
            else:
                out[key] = value
    return out


def namespaces(docs, name):
    return [d for d in docs if d and d["kind"] == "Namespace" and d["metadata"]["name"] == name]


def render_app(app, overlay):
    """The rendered documents of an application's own chart, in a namespace of its own name."""
    base = {"global": {"internalDomain": "example.test", "certIssuer": "tockmox-ca",
                       "serviceCIDR": "198.51.100.0/24", "lanCIDR": "203.0.113.0/24"},
            "vaultwarden": {"firstAccount": "someone@example.test"}}
    fd, path = tempfile.mkstemp(suffix=".yaml")
    with os.fdopen(fd, "w") as fh:
        yaml.safe_dump(merged(base, overlay), fh)
    try:
        done = subprocess.run(["helm", "template", app, os.path.join(ROOT, "apps", app, "chart"),
                               "--namespace", app, "-f", path], capture_output=True, text=True)
    finally:
        os.unlink(path)
    if done.returncode != 0:
        raise AssertionError("helm template %s failed: %s" % (app, done.stderr.strip()[-1500:]))
    return [d for d in yaml.safe_load_all(done.stdout) if d]


class Credentials(unittest.TestCase):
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

    def test_the_four_apps_are_the_ones_that_keep_data(self):
        self.assertEqual(sorted(self.with_data), DATA_APPS)

    def test_key_true_adds_the_namespace_once(self):
        for app in DATA_APPS:
            with self.subTest(app=app):
                docs = self.charts.render(PLATFORM, page(app))
                targets = copy_to(docs)
                self.assertEqual(targets, self.base_copy_to + [app])
                self.assertIn(app, copy_target_roles(docs))

    def test_key_false_keeps_the_credentials(self):
        for app in DATA_APPS:
            with self.subTest(app=app):
                docs = self.charts.render(PLATFORM, page(app, enabled=False))
                self.assertEqual(copy_to(docs), self.base_copy_to + [app])
                self.assertIn(app, copy_target_roles(docs))

    def test_key_absent_gives_none(self):
        self.assertEqual(self.charts.render(PLATFORM, {"apps": {}}), self.base)
        for app in DATA_APPS:
            self.assertNotIn(app, self.base_copy_to)
            self.assertNotIn(app, copy_target_roles(self.base))

    def test_the_older_key_alone_still_works(self):
        for app in DATA_APPS:
            with self.subTest(app=app):
                self.assertEqual(copy_to(self.charts.render(PLATFORM, old(app))), self.base_copy_to + [app])

    def test_both_keys_add_the_name_once(self):
        docs = self.charts.render(PLATFORM, merged(page(*DATA_APPS), old(*DATA_APPS)))
        targets = copy_to(docs)
        self.assertEqual(targets, self.base_copy_to + DATA_APPS)
        self.assertEqual(len(targets), len(set(targets)))

    def test_a_hand_listed_name_stays_once(self):
        hand = ["tockmox-ai", "tandoor", "my-own-app"]
        docs = self.charts.render(PLATFORM, merged(page("tandoor"), {"garage": {"credentialsNamespaces": hand}}))
        targets = copy_to(docs)
        self.assertEqual(targets.count("tandoor"), 1)
        self.assertEqual(sorted(targets), sorted(hand))

    def test_an_app_that_stores_no_data_adds_none(self):
        self.assertTrue(self.no_data, "no recipe stores no data: the case is not covered")
        for app in self.no_data:
            with self.subTest(app=app):
                docs = self.charts.render(PLATFORM, old(app))
                self.assertEqual(copy_to(docs), self.base_copy_to)
                self.assertNotIn(app, copy_target_roles(docs))
                self.assertEqual(namespaces(self.charts.render(PLATFORM, merged(old(app), hand_over(app))), app), [])

    def test_no_default_sets_the_key_or_the_hand_over(self):
        checked = 0
        for path in sorted(glob.glob(os.path.join(ROOT, "charts", "*", "values.yaml"))):
            with open(path) as fh:
                values = yaml.safe_load(fh) or {}
            checked += 1
            for app in DATA_APPS:
                self.assertNotIn(app, values.get("apps") or {}, "%s sets apps.%s by default" % (path, app))
            self.assertEqual((values.get("global") or {}).get("platformMakesNamespaces") or [], [],
                             "%s hands a namespace over by default" % path)
        self.assertTrue(checked)

    def test_the_platform_namespace_is_made_only_with_the_value_and_the_key(self):
        for app in DATA_APPS:
            with self.subTest(app=app):
                self.assertEqual(namespaces(self.charts.render(PLATFORM, page(app)), app), [])
                self.assertEqual(namespaces(self.charts.render(PLATFORM, hand_over(app)), app), [])
                self.assertEqual(namespaces(self.charts.render(PLATFORM, merged(old(app), hand_over(app))), app), [])
                for enabled in (True, False):
                    made = namespaces(self.charts.render(PLATFORM, merged(page(app, enabled=enabled), hand_over(app))), app)
                    self.assertEqual(len(made), 1)
                    self.assertEqual(made[0]["metadata"]["annotations"]["argocd.argoproj.io/sync-options"], KEEP)
                    self.assertEqual(made[0]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"], "-3")

    def test_one_app_handed_over_leaves_the_others_alone(self):
        docs = self.charts.render(PLATFORM, merged(page(*DATA_APPS), hand_over("tandoor")))
        for app in DATA_APPS:
            self.assertEqual(len(namespaces(docs, app)), 1 if app == "tandoor" else 0)

    def test_a_site_that_also_lists_it_in_create_still_has_it_once(self):
        overlay = merged(page("tandoor"), hand_over("tandoor"),
                         {"garage": {"credentialsNamespaces": ["tockmox-ai", "tockmox-authentik", "tandoor"],
                                     "createCredentialsNamespaces": ["tandoor"]}})
        docs = self.charts.render(PLATFORM, overlay)
        self.assertEqual(len(namespaces(docs, "tandoor")), 1)
        self.assertEqual(copy_to(docs).count("tandoor"), 1)

    def test_the_namespace_is_rendered_once_in_every_state_of_the_hand_over(self):
        keys = {"absent": {}, "true": True, "false": False}
        for app in DATA_APPS:
            for key, older, listed in itertools.product(keys, (False, True), (False, True)):
                state = "%s key=%s older=%s listed=%s" % (app, key, older, listed)
                with self.subTest(state=state):
                    overlay = {}
                    if key != "absent":
                        overlay = merged(overlay, page(app, enabled=keys[key]))
                    if older:
                        overlay = merged(overlay, old(app))
                    if listed:
                        overlay = merged(overlay, hand_over(app))
                    platform = namespaces(self.charts.render(PLATFORM, overlay), app)
                    # The app is on: by the page's key true, or by its own older switch.
                    on = merged(overlay, {app: {"enabled": True}}) if key != "true" else overlay
                    mine = namespaces(render_app(app, on), app)
                    if key == "false":
                        # Switched off: the app's chart renders nothing, the namespace is never
                        # declared twice, and the platform layer holds it once when it owns it.
                        self.assertEqual((len(platform), len(mine)), (1 if listed else 0, 0))
                    else:
                        self.assertEqual(len(platform) + len(mine), 1,
                                         "the Namespace is rendered %d times: platform %d, app %d"
                                         % (len(platform) + len(mine), len(platform), len(mine)))
                    for ns in platform + mine:
                        self.assertEqual(ns["metadata"]["annotations"]["argocd.argoproj.io/sync-options"], KEEP)
                    # The credentials follow the switch, whichever chart makes the namespace.
                    if key != "absent" or older:
                        self.assertIn(app, copy_to(self.charts.render(PLATFORM, overlay)))
                    else:
                        self.assertNotIn(app, copy_to(self.charts.render(PLATFORM, overlay)))

    def test_an_app_that_is_on_never_loses_its_namespace_between_two_syncs(self):
        # The two syncs of a site that runs the app: before (value unset) and after (value lists it).
        # Whichever runs first, the namespace is in at least one of them, and it carries
        # Prune=false and Delete=false in the release before the owner changes.
        for app in DATA_APPS:
            with self.subTest(app=app):
                before = render_app(app, page(app))
                self.assertEqual(len(namespaces(before, app)), 1)
                self.assertEqual(namespaces(before, app)[0]["metadata"]["annotations"]["argocd.argoproj.io/sync-options"], KEEP)
                self.assertEqual(namespaces(self.charts.render(PLATFORM, page(app)), app), [])
                after_app = render_app(app, merged(page(app), hand_over(app)))
                after_platform = self.charts.render(PLATFORM, merged(page(app), hand_over(app)))
                self.assertEqual(namespaces(after_app, app), [])
                self.assertEqual(len(namespaces(after_platform, app)), 1)

    def test_the_app_chart_still_declares_it_with_no_value(self):
        for app in DATA_APPS:
            with self.subTest(app=app):
                self.assertEqual(len(namespaces(render_app(app, page(app)), app)), 1)
                self.assertEqual(len(namespaces(render_app(app, {app: {"enabled": True}}), app)), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
