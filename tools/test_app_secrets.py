# SPDX-License-Identifier: Apache-2.0
"""Tests for the Secrets that Tandoor and Actual Budget make for themselves.

    python3 tools/test_app_secrets.py

Each chart is rendered with helm. An app that is off must add no access at all. An app that is on gets one
service account that may get and patch its two named Secrets and nothing else. The script that makes the
values is run against a fake kubectl: it fills what is missing, never changes what exists, and prints no
value. Needs helm and PyYAML. Not run by tools/check-all.sh yet.
"""
import os
import subprocess
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IDENTITY = "tockmox-authentik"
# app: (Secret the app reads, the keys the script makes by itself besides the client secret, the identity key)
APPS = {
    "tandoor": ("tandoor-app", ["secret-key"], "TANDOOR_CLIENT_SECRET"),
    "actual": ("actual-app", [], "ACTUAL_CLIENT_SECRET"),
}
GRANT = [{"apiGroups": [""], "resources": ["secrets"], "verbs": ["get", "patch"]}]


SITE = ["--set", "global.internalDomain=int.example.com", "--set", "global.certIssuer=example-issuer",
        "--set", "global.lanCIDR=192.0.2.0/24", "--set", "global.serviceCIDR=198.51.100.0/24"]


def render(app, enabled, *more):
    cmd = ["helm", "template", app, os.path.join(ROOT, "apps", app, "chart"), "--namespace", app,
           "--set", "%s.enabled=%s" % (app, "true" if enabled else "false")] + SITE + list(more)
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return [d for d in yaml.safe_load_all(out) if d]


def of_kind(docs, *kinds):
    return [d for d in docs if d["kind"] in kinds]


def mine(docs, app, *kinds):
    """The objects of one kind that this change adds: the ones named for the Job that makes the Secrets."""
    return [d for d in of_kind(docs, *kinds) if d["metadata"]["name"].startswith(app + "-make-secrets")]


class Render(unittest.TestCase):
    def test_off_adds_no_access(self):
        for app in APPS:
            with self.subTest(app=app):
                docs = render(app, False)
                self.assertEqual([], of_kind(docs, "ServiceAccount", "Role", "RoleBinding", "ClusterRole",
                                             "ClusterRoleBinding", "Job", "Secret"))
                self.assertEqual([], docs)    # the switch is off: nothing renders at all

    def test_on_has_exactly_the_two_grants(self):
        for app, (secret, _, _) in APPS.items():
            with self.subTest(app=app):
                docs = render(app, True)
                self.assertEqual([], of_kind(docs, "ClusterRole", "ClusterRoleBinding"))
                roles = {(r["metadata"]["namespace"]): r for r in of_kind(docs, "Role")
                         if r["metadata"]["name"] == app + "-make-secrets"}
                self.assertEqual({app, IDENTITY}, set(roles))
                names = {app: secret, IDENTITY: "tockmox-sso-" + app}
                for ns, role in roles.items():
                    # resourceNames, and no list, watch, create or delete
                    self.assertEqual([dict(GRANT[0], resourceNames=[names[ns]])], role["rules"])
                    self.assertNotEqual("tockmox-sso", names[ns])
                bindings = [b for b in of_kind(docs, "RoleBinding") if b["metadata"]["name"].startswith(app + "-make-secrets")]
                self.assertEqual({app, IDENTITY}, {b["metadata"]["namespace"] for b in bindings})
                for b in bindings:
                    self.assertEqual("Role", b["roleRef"]["kind"])
                    self.assertEqual(app + "-make-secrets", b["roleRef"]["name"])
                    self.assertEqual([{"kind": "ServiceAccount", "name": app + "-make-secrets", "namespace": app}],
                                     b["subjects"])
                self.assertEqual(1, len(mine(docs, app, "ServiceAccount")))

    def test_secrets_are_declared_without_data_and_kept(self):
        for app, (secret, _, _) in APPS.items():
            with self.subTest(app=app):
                found = {s["metadata"]["namespace"]: s for s in of_kind(render(app, True), "Secret")}
                self.assertEqual({app, IDENTITY}, set(found))
                self.assertEqual(secret, found[app]["metadata"]["name"])
                self.assertEqual("tockmox-sso-" + app, found[IDENTITY]["metadata"]["name"])
                for s in found.values():
                    self.assertFalse({"data", "stringData"} & set(s))
                    self.assertIn("Prune=false", s["metadata"]["annotations"]["argocd.argoproj.io/sync-options"])
                    self.assertIn("Delete=false", s["metadata"]["annotations"]["argocd.argoproj.io/sync-options"])

    def test_the_job_carries_no_value(self):
        for app in APPS:
            with self.subTest(app=app):
                jobs = mine(render(app, True), app, "Job")
                self.assertEqual(1, len(jobs))
                container = jobs[0]["spec"]["template"]["spec"]["containers"][0]
                self.assertEqual(["/bin/sh", "/scripts/make-secrets.sh"], container["command"])
                self.assertNotIn("args", container)
                for env in container["env"]:
                    self.assertNotIn("valueFrom", env)
                    self.assertLess(len(env["value"]), 40, env["name"])    # a name or a key, never a value

    def test_a_rehearsal_makes_nothing(self):
        for app in APPS:
            with self.subTest(app=app):
                docs = render(app, True, "--set", "%s.restore.enabled=true" % app,
                              "--set", "%s.restore.rehearsal=true" % app)
                self.assertEqual([], [d for d in docs if d["metadata"]["name"].endswith("make-secrets")
                                      or d["kind"] == "Secret"])


FAKE_KUBECTL = r"""#!/bin/sh
# A kubectl that keeps Secrets as files: $STORE/<namespace>.<name>/<key> holds the encoded value.
printf '%s\n' "$*" >> "$STORE/args.log"
dir="$STORE/$2.$5"
case "$3" in
  get)
    [ -d "$dir" ] || { echo "not found" >&2; exit 1; }
    case "$7" in
      name) echo "secret/$5" ;;
      jsonpath=*) key="${7#jsonpath=\{.data.}"; key="${key%\}}"; [ -f "$dir/$key" ] && cat "$dir/$key"; true ;;
    esac ;;
  patch)
    [ -d "$dir" ] || { echo "not found" >&2; exit 1; }
    key="$(sed 's/^{"data":{"\([^"]*\)".*/\1/' "$9")"
    sed 's/^{"data":{"[^"]*":"\([^"]*\)".*/\1/' "$9" | tr -d '\n' > "$dir/$key"
    echo "secret/$5 patched" ;;
esac
"""


class Script(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = os.path.join(self.tmp.name, "store")
        bin_dir = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.store)
        os.makedirs(bin_dir)
        fake = os.path.join(bin_dir, "kubectl")
        with open(fake, "w") as fh:
            fh.write(FAKE_KUBECTL)
        os.chmod(fake, 0o755)
        self.bin = bin_dir

    def secret(self, ns, name, **keys):
        path = os.path.join(self.store, "%s.%s" % (ns, name))
        os.makedirs(path)
        for key, value in keys.items():
            with open(os.path.join(path, key), "w") as fh:
                fh.write(value)

    def read(self, ns, name, key):
        path = os.path.join(self.store, "%s.%s" % (ns, name), key)
        if not os.path.exists(path):
            return None
        with open(path) as fh:
            return fh.read()

    def run_script(self, app):
        secret, keys, sso_key = APPS[app]
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"], STORE=self.store,
                   NAMESPACE=app, SECRET=secret, APP_KEYS=" ".join(keys), CLIENT_KEY="client-secret",
                   IDENTITY_NAMESPACE=IDENTITY, SSO_SECRET="tockmox-sso-" + app, SSO_KEY=sso_key)
        script = os.path.join(ROOT, "apps", app, "chart", "files", "make-secrets.sh")
        done = subprocess.run(["sh", script], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def values(self):
        found = []
        for dirpath, _, files in os.walk(self.store):
            for name in files:
                if name != "args.log":
                    with open(os.path.join(dirpath, name)) as fh:
                        found.append(fh.read())
        return [v for v in found if v]

    def assert_no_value_shown(self, shown):
        with open(os.path.join(self.store, "args.log")) as fh:
            logged = fh.read()
        for value in self.values():
            self.assertNotIn(value, shown)
            self.assertNotIn(value, logged)

    def test_makes_what_is_missing_and_prints_no_value(self):
        for app, (secret, keys, sso_key) in APPS.items():
            with self.subTest(app=app):
                self.setUp()
                self.secret(app, secret)
                self.secret(IDENTITY, "tockmox-sso-" + app)
                shown = self.run_script(app)
                mine = self.read(app, secret, "client-secret")
                self.assertTrue(mine)
                self.assertEqual(mine, self.read(IDENTITY, "tockmox-sso-" + app, sso_key))
                for key in keys:
                    self.assertTrue(self.read(app, secret, key))
                self.assert_no_value_shown(shown)

    def test_never_changes_a_value_that_exists(self):
        for app, (secret, keys, sso_key) in APPS.items():
            with self.subTest(app=app):
                self.setUp()
                have = {"client-secret": "bWluZQ=="}
                have.update({key: "a2VlcA==" for key in keys})
                self.secret(app, secret, **have)
                self.secret(IDENTITY, "tockmox-sso-" + app)
                shown = self.run_script(app)
                self.assertEqual("bWluZQ==", self.read(app, secret, "client-secret"))
                self.assertEqual("bWluZQ==", self.read(IDENTITY, "tockmox-sso-" + app, sso_key))    # copied, not new
                if keys:
                    self.assertEqual("a2VlcA==", self.read(app, secret, "secret-key"))
                before = self.values()
                self.run_script(app)    # a second run changes nothing
                self.assertEqual(sorted(before), sorted(self.values()))
                self.assert_no_value_shown(shown)

    def test_differing_copies_are_left_alone(self):
        self.secret("actual", "actual-app", **{"client-secret": "b25l"})
        self.secret(IDENTITY, "tockmox-sso-actual", ACTUAL_CLIENT_SECRET="dHdv")
        shown = self.run_script("actual")
        self.assertIn("WARNING", shown)
        self.assertEqual("b25l", self.read("actual", "actual-app", "client-secret"))
        self.assertEqual("dHdv", self.read(IDENTITY, "tockmox-sso-actual", "ACTUAL_CLIENT_SECRET"))
        self.assert_no_value_shown(shown)


if __name__ == "__main__":
    unittest.main()
