# SPDX-License-Identifier: Apache-2.0
"""Every app's sign-in blueprint and client secret reach the identity provider without a hand edit.

    python3 tools/test_app_sign_in_mounts.py

For each app under apps/ that has a chart/templates/sign-in.yaml, charts/tockmox-identity/values.yaml must
hold exactly:

  * one worker volume from the ConfigMap that app's chart makes (<app>-sso-blueprint), optional, mounted
    read-only under /blueprints/mounted (the folder the worker scans and the liveness probe hashes);
  * one environment source from a Secret named tockmox-sso-<app>, optional.

Absent objects are then ignored, so an app that is off adds nothing and a missing name cannot stop the
worker. Nothing else may be added to those lists: no other object, no wildcard. The test reads files only,
and no secret value. It is not part of tools/check-all.sh. What it cannot show: that the pods start with
the optional mounts and that a switched-on app signs in (a lab run does that).
"""
import os
import re
import sys
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOUNT_ROOT = "/blueprints/mounted"
# The sources that were in values.yaml before apps were added here.
FIXED_ENV_FROM = ["tockmox-sso", "tockmox-sso-tockmox-ui", "tockmox-sso-forge", "tockmox-forge-approver-watch"]


def apps_with_sign_in():
    apps = {}
    apps_dir = os.path.join(ROOT, "apps")
    for app in sorted(os.listdir(apps_dir)):
        path = os.path.join(apps_dir, app, "chart", "templates", "sign-in.yaml")
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as f:
            names = re.findall(r"^  name: (%s-sso-blueprint)$" % re.escape(app), f.read(), re.M)
        if len(names) != 1:
            raise AssertionError("apps/%s sign-in.yaml: expected one %s-sso-blueprint ConfigMap, found %d"
                                 % (app, app, len(names)))
        apps[app] = names[0]
    return apps


def load():
    with open(os.path.join(ROOT, "charts", "tockmox-identity", "values.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)["authentik"]


class AppSignInMounts(unittest.TestCase):
    def setUp(self):
        self.apps = apps_with_sign_in()
        self.ak = load()
        self.worker = self.ak["worker"]

    def test_apps_found(self):
        self.assertTrue(self.apps, "no app under apps/ has a sign-in blueprint")

    def test_worker_volumes_are_optional_and_named(self):
        want = {}
        for app, cm in self.apps.items():
            want["sign-in-" + app] = {"name": "sign-in-" + app, "configMap": {"name": cm, "optional": True}}
        got = {v.get("name"): v for v in self.worker.get("volumes") or []}
        self.assertEqual(sorted(got), sorted(want), "worker volumes differ from the apps under apps/")
        for name, vol in want.items():
            self.assertEqual(got[name], vol)

    def test_worker_mounts_are_read_only_under_scanned_folder(self):
        want = {"sign-in-" + app: {"name": "sign-in-" + app, "mountPath": "%s/app-%s" % (MOUNT_ROOT, app),
                                   "readOnly": True} for app in self.apps}
        mounts = self.worker.get("volumeMounts") or []
        got = {m.get("name"): m for m in mounts}
        self.assertEqual(len(got), len(mounts), "a volume is mounted twice")
        self.assertEqual(got, want)
        paths = [m["mountPath"] for m in mounts]
        self.assertEqual(len(set(paths)), len(paths))
        self.assertNotIn("subPath", "".join(sorted(k for m in mounts for k in m)))

    def test_env_sources_are_optional_and_named(self):
        sources = self.ak["global"]["envFrom"]
        for s in sources:
            self.assertEqual(list(s), ["secretRef"], "only Secret sources are allowed: %r" % (s,))
            self.assertIs(s["secretRef"].get("optional"), True, "%s must be optional" % s["secretRef"].get("name"))
            self.assertEqual(sorted(s["secretRef"]), ["name", "optional"])
        names = [s["secretRef"]["name"] for s in sources]
        self.assertEqual(names, FIXED_ENV_FROM + ["tockmox-sso-" + a for a in self.apps])

    def test_blueprints_not_listed_twice(self):
        listed = self.ak["blueprints"]["configMaps"]
        self.assertEqual(listed, ["tockmox-sso-blueprints"])
        for cm in self.apps.values():
            self.assertNotIn(cm, listed)

    def test_no_app_blueprint_has_a_bare_env(self):
        # A bare !Env with nothing set stops every blueprint, so each one gives its variable a default.
        for app in self.apps:
            path = os.path.join(ROOT, "apps", app, "chart", "templates", "sign-in.yaml")
            with open(path, encoding="utf-8") as f:
                bare = re.findall(r"!Env(?!\s*\[)", f.read())
            self.assertEqual(bare, [], "apps/%s sign-in.yaml holds a bare !Env" % app)

    def test_nothing_else_added_to_worker(self):
        for key in ("volumes", "volumeMounts"):
            self.assertIn(key, self.worker)
        self.assertNotIn("env", self.worker)
        self.assertNotIn("envFrom", self.worker)
        self.assertNotIn("secrets", self.ak["blueprints"])
        self.assertFalse(any("*" in str(v) for v in (self.worker["volumes"], self.worker["volumeMounts"])))


if __name__ == "__main__":
    sys.exit(unittest.main(verbosity=2))
