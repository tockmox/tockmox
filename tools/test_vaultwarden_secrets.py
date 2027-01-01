# SPDX-License-Identifier: Apache-2.0
"""Tests for the Secrets that Vaultwarden makes for itself in the cluster.

    python3 tools/test_vaultwarden_secrets.py

The chart is rendered with helm. Off adds nothing at all. On gives one service account that may get and patch
its two named Secrets and nothing else. A rehearsal makes nothing. The script that makes the values is run
against a fake kubectl: it fills what is missing, never changes what exists (a Secret sealed or made by hand
keeps its values, and a second run changes nothing), and prints no value. Needs helm and PyYAML. Not run by
tools/check-all.sh yet.
"""
import os
import subprocess
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "vaultwarden"
SECRET = "vaultwarden-app"
IDENTITY = "tockmox-authentik"
SSO_SECRET = "tockmox-sso-vaultwarden"
SSO_KEY = "VAULTWARDEN_CLIENT_SECRET"
GRANT = {"apiGroups": [""], "resources": ["secrets"], "verbs": ["get", "patch"]}

SITE = ["--set", "global.internalDomain=int.example.com", "--set", "global.certIssuer=example-issuer",
        "--set", "global.lanCIDR=192.0.2.0/24", "--set", "global.serviceCIDR=198.51.100.0/24",
        "--set", "vaultwarden.firstAccount=admin@int.example.com"]


def render(enabled, *more):
    cmd = ["helm", "template", APP, os.path.join(ROOT, "apps", APP, "chart"), "--namespace", APP,
           "--set", "%s.enabled=%s" % (APP, "true" if enabled else "false")] + SITE + list(more)
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return [d for d in yaml.safe_load_all(out) if d]


def of_kind(docs, *kinds):
    return [d for d in docs if d["kind"] in kinds]


def mine(docs, *kinds):
    """The objects of these kinds that make the Secrets: the ones named for the Job."""
    return [d for d in of_kind(docs, *kinds) if d["metadata"]["name"].startswith(APP + "-make-secrets")]


class Render(unittest.TestCase):
    def test_off_renders_nothing(self):
        self.assertEqual([], render(False))

    def test_on_has_exactly_the_two_grants(self):
        docs = render(True)
        self.assertEqual([], of_kind(docs, "ClusterRole", "ClusterRoleBinding"))
        roles = {r["metadata"]["namespace"]: r for r in mine(docs, "Role")}
        self.assertEqual({APP, IDENTITY}, set(roles))
        names = {APP: SECRET, IDENTITY: SSO_SECRET}
        for ns, role in roles.items():
            # resourceNames, and no list, watch, create or delete
            self.assertEqual([dict(GRANT, resourceNames=[names[ns]])], role["rules"])
        bindings = mine(docs, "RoleBinding")
        self.assertEqual({APP, IDENTITY}, {b["metadata"]["namespace"] for b in bindings})
        for b in bindings:
            self.assertEqual({"kind": "Role", "apiGroup": "rbac.authorization.k8s.io",
                              "name": APP + "-make-secrets"}, b["roleRef"])
            self.assertEqual([{"kind": "ServiceAccount", "name": APP + "-make-secrets", "namespace": APP}],
                             b["subjects"])
        self.assertEqual(1, len(mine(docs, "ServiceAccount")))

    def test_secrets_are_declared_without_data_and_kept(self):
        found = {s["metadata"]["namespace"]: s for s in of_kind(render(True), "Secret")}
        self.assertEqual({APP, IDENTITY}, set(found))
        self.assertEqual(SECRET, found[APP]["metadata"]["name"])
        self.assertEqual(SSO_SECRET, found[IDENTITY]["metadata"]["name"])
        for s in found.values():
            self.assertFalse({"data", "stringData"} & set(s))
            annotation = s["metadata"]["annotations"]["argocd.argoproj.io/sync-options"]
            self.assertIn("Prune=false", annotation)
            self.assertIn("Delete=false", annotation)

    def test_the_job_carries_no_value(self):
        jobs = mine(render(True), "Job")
        self.assertEqual(1, len(jobs))
        container = jobs[0]["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(["/bin/sh", "/scripts/make-secrets.sh"], container["command"])
        self.assertNotIn("args", container)
        for env in container["env"]:
            self.assertNotIn("valueFrom", env)
            self.assertLess(len(env["value"]), 40, env["name"])    # a name or a key, never a value

    def test_a_rehearsal_makes_nothing(self):
        docs = render(True, "--set", "vaultwarden.restore.enabled=true", "--set", "vaultwarden.restore.rehearsal=true")
        self.assertEqual([], [d for d in docs if "make-secrets" in d["metadata"]["name"]])
        self.assertNotIn(SECRET, [d["metadata"]["name"] for d in of_kind(docs, "Secret")])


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

SCRIPT = os.path.join(ROOT, "apps", APP, "chart", "files", "make-secrets.sh")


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

    def run_script(self):
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"], STORE=self.store,
                   NAMESPACE=APP, SECRET=SECRET, APP_KEYS="backup-key", CLIENT_KEY="client-secret",
                   IDENTITY_NAMESPACE=IDENTITY, SSO_SECRET=SSO_SECRET, SSO_KEY=SSO_KEY)
        done = subprocess.run(["sh", SCRIPT], env=env, capture_output=True, text=True, timeout=60)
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
        self.secret(APP, SECRET)
        self.secret(IDENTITY, SSO_SECRET)
        shown = self.run_script()
        backup_key = self.read(APP, SECRET, "backup-key")
        client = self.read(APP, SECRET, "client-secret")
        self.assertTrue(backup_key)
        self.assertTrue(client)
        self.assertEqual(client, self.read(IDENTITY, SSO_SECRET, SSO_KEY))
        self.assert_no_value_shown(shown)

    def test_never_changes_a_value_that_exists(self):
        # A Secret sealed before this Job existed: both keys are there, the identity copy is not.
        self.secret(APP, SECRET, **{"backup-key": "YmFja3Vw", "client-secret": "bWluZQ=="})
        self.secret(IDENTITY, SSO_SECRET)
        shown = self.run_script()
        self.assertEqual("YmFja3Vw", self.read(APP, SECRET, "backup-key"))
        self.assertEqual("bWluZQ==", self.read(APP, SECRET, "client-secret"))
        self.assertEqual("bWluZQ==", self.read(IDENTITY, SSO_SECRET, SSO_KEY))    # copied, not new
        before = sorted(self.values())
        self.run_script()    # a second run changes nothing
        self.assertEqual(before, sorted(self.values()))
        self.assert_no_value_shown(shown)

    def test_differing_copies_are_left_alone(self):
        self.secret(APP, SECRET, **{"backup-key": "YmFja3Vw", "client-secret": "b25l"})
        self.secret(IDENTITY, SSO_SECRET, **{SSO_KEY: "dHdv"})
        shown = self.run_script()
        self.assertIn("WARNING", shown)
        self.assertEqual("b25l", self.read(APP, SECRET, "client-secret"))
        self.assertEqual("dHdv", self.read(IDENTITY, SSO_SECRET, SSO_KEY))
        self.assert_no_value_shown(shown)


if __name__ == "__main__":
    unittest.main()
