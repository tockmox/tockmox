#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Turning SearXNG on from the console page is enough: one switch, apps.searxng.enabled.

The workload reads a Secret. Nobody seals it by hand any more, so the chart must make it:

  - with only apps.searxng.enabled true, every Secret the workload refers to is declared by the chart, and a job
    adds each key the workload reads, in the cluster;
  - the job keeps a key that is already there and never prints a value;
  - with the switch false nothing renders, and the Secret carries the annotations that keep it;
  - the README's page section names each thing a person must do first.

Needs helm and PyYAML. The chart has no dependency, so it renders as it is:

    python3 tools/test_searxng_page_switch.py
"""
import os
import re
import stat
import subprocess
import tempfile
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHART = os.path.join(ROOT, "apps", "searxng", "chart")
README = os.path.join(ROOT, "apps", "searxng", "README.md")
SCRIPT = os.path.join(CHART, "files", "make-secret.sh")
SITE = {"global": {"internalDomain": "int.example.com", "lanCIDR": "192.0.2.0/24"}}
KEEP = "Prune=false,Delete=false"


def render(enabled, extra=None):
    values = {"apps": {"searxng": {"enabled": enabled}}}
    values.update(SITE)
    values.update(extra or {})
    with tempfile.NamedTemporaryFile("w", suffix=".yaml") as fh:
        yaml.safe_dump(values, fh)
        fh.flush()
        done = subprocess.run(["helm", "template", "searxng", CHART, "--namespace", "searxng", "-f", fh.name],
                              capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError("helm template failed: %s" % done.stderr.strip()[-1500:])
    return [d for d in yaml.safe_load_all(done.stdout) if d]


def pod_spec(doc):
    return doc["spec"]["template"]["spec"]


def secrets_read(spec):
    """(name, key) for every Secret a pod spec refers to; key None when the whole Secret is taken."""
    found = set()
    for c in spec.get("containers", []) + spec.get("initContainers", []):
        for e in c.get("env", []):
            ref = (e.get("valueFrom") or {}).get("secretKeyRef")
            if ref:
                found.add((ref["name"], ref["key"]))
        for e in c.get("envFrom", []):
            if e.get("secretRef"):
                found.add((e["secretRef"]["name"], None))
    for v in spec.get("volumes", []):
        if v.get("secret"):
            found.add((v["secret"]["secretName"], None))
    return found


def page_section():
    with open(README) as fh:
        text = fh.read()
    match = re.search(r"^## Turn it on in the page\n(.*?)^## Turn it on by hand", text, re.S | re.M)
    if not match:
        raise AssertionError("the README has no page section before the hand section")
    return match.group(1)


class OnlyTheSwitch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = render(True)

    def of(self, kind, name=None):
        return [d for d in self.docs if d["kind"] == kind and (name is None or d["metadata"]["name"] == name)]

    def test_every_secret_the_workload_names_is_made_by_the_chart(self):
        deployment = self.of("Deployment", "searxng")[0]
        wanted = secrets_read(pod_spec(deployment))
        self.assertTrue(wanted, "the workload refers to no Secret: this test would prove nothing")
        made = {d["metadata"]["name"] for d in self.of("Secret")}
        jobs = self.of("Job")
        self.assertEqual(1, len(jobs))
        env = {e["name"]: e["value"] for e in pod_spec(jobs[0])["containers"][0]["env"] if "value" in e}
        for name, key in wanted:
            self.assertIsNotNone(key, "%s is taken whole: name the key it must hold" % name)
            self.assertIn(name, made, "the workload reads the Secret %s and the chart does not make it" % name)
            self.assertEqual(name, env["SECRET"])
            self.assertEqual(key, env["KEY"], "the job must add the key the workload reads")
            self.assertEqual("searxng", env["NAMESPACE"])

    def test_the_secret_is_declared_empty_and_kept(self):
        secret = self.of("Secret", "searxng-app")[0]
        self.assertNotIn("data", secret)
        self.assertNotIn("stringData", secret)
        self.assertEqual(KEEP, secret["metadata"]["annotations"]["argocd.argoproj.io/sync-options"])

    def test_the_job_may_only_read_and_patch_that_one_secret(self):
        roles = self.of("Role", "searxng-make-secret")
        self.assertEqual(1, len(roles))
        self.assertEqual([{"apiGroups": [""], "resources": ["secrets"], "resourceNames": ["searxng-app"],
                           "verbs": ["get", "patch"]}], roles[0]["rules"])
        self.assertEqual("searxng-make-secret", pod_spec(self.of("Job")[0])["serviceAccountName"])

    def test_the_job_can_reach_the_api_in_the_default_deny_namespace(self):
        policy = self.of("NetworkPolicy", "allow-egress-make-secret")[0]
        self.assertEqual({"app.kubernetes.io/name": "searxng-make-secret"}, policy["spec"]["podSelector"]["matchLabels"])
        job_labels = self.of("Job")[0]["spec"]["template"]["metadata"]["labels"]
        self.assertEqual("searxng-make-secret", job_labels["app.kubernetes.io/name"])
        self.assertIn({"ipBlock": {"cidr": "192.0.2.0/24"}}, policy["spec"]["egress"][0]["to"])

    def test_the_sign_in_blueprint_is_made_without_a_hand_edit(self):
        self.assertEqual(1, len(self.of("ConfigMap", "searxng-sso-blueprint")))


class SwitchOff(unittest.TestCase):
    def test_off_renders_nothing(self):
        self.assertEqual([], render(False))

    def test_the_older_switch_still_works_and_the_new_one_wins(self):
        self.assertTrue(self.kinds(render(True, {"searxng": {"enabled": False}})))
        self.assertEqual([], render(False, {"searxng": {"enabled": True}}))

    @staticmethod
    def kinds(docs):
        return [d["kind"] for d in docs]

    def test_the_secret_stays_when_the_switch_goes_off(self):
        # Off renders nothing, and Argo CD honours these annotations: it does not prune or delete the Secret.
        on = render(True)
        secret = [d for d in on if d["kind"] == "Secret"][0]
        self.assertEqual(KEEP, secret["metadata"]["annotations"]["argocd.argoproj.io/sync-options"])


class TheJob(unittest.TestCase):
    """Runs the job's script against a stand-in kubectl, so no cluster is touched."""

    def run_script(self, existing):
        with tempfile.TemporaryDirectory() as tmp:
            bindir = os.path.join(tmp, "bin")
            work = os.path.join(tmp, "work")
            os.makedirs(bindir)
            os.makedirs(work)
            log = os.path.join(tmp, "patched")
            kubectl = os.path.join(bindir, "kubectl")
            with open(kubectl, "w") as fh:
                fh.write("""#!/bin/sh
case "$*" in
  *"get secret"*"-o name"*) echo secret/x ;;
  *"get secret"*jsonpath*) printf '%s' "$FAKE_VALUE" ;;
  *patch*) shift $(( $# - 1 )); cat "$1" >> "$FAKE_LOG" ;;
esac
""")
            os.chmod(kubectl, os.stat(kubectl).st_mode | stat.S_IXUSR)
            # the script writes /tmp/patch: point it at this test's folder
            with open(SCRIPT) as fh:
                body = fh.read().replace("/tmp/patch", os.path.join(work, "patch"))
            script = os.path.join(tmp, "make-secret.sh")
            with open(script, "w") as fh:
                fh.write(body)
            env = {"PATH": bindir + ":/usr/bin:/bin", "NAMESPACE": "searxng", "SECRET": "searxng-app",
                   "KEY": "secret-key", "FAKE_VALUE": existing, "FAKE_LOG": log}
            done = subprocess.run(["/bin/sh", script], env=env, capture_output=True, text=True, timeout=60)
            patched = ""
            if os.path.exists(log):
                with open(log) as fh:
                    patched = fh.read()
            return done, patched

    def test_a_missing_key_is_made_and_never_printed(self):
        done, patched = self.run_script("")
        self.assertEqual(0, done.returncode, done.stderr)
        value = re.search(r'"secret-key":"([A-Za-z0-9+/=]+)"', patched)
        self.assertTrue(value, "no patch was made")
        self.assertGreaterEqual(len(value.group(1)), 40)
        self.assertNotIn(value.group(1), done.stdout + done.stderr)

    def test_a_key_that_is_there_is_kept(self):
        done, patched = self.run_script("a2VlcA==")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("", patched)
        self.assertIn("there already", done.stdout)


class ReadmePageSection(unittest.TestCase):
    def test_it_comes_before_the_hand_section_and_names_what_a_person_does_first(self):
        text = page_section()
        self.assertIn("Do these first", text)
        self.assertLess(text.index("Do these first"), text.index("Then turn it on"))
        # the DNS name
        self.assertIn("searxng.<your domain>", text)
        self.assertIn("DNS", text)
        # the sign-in service's list of applications
        self.assertIn("embedded outpost", text)
        self.assertIn("tockmox-searxng", text)

    def test_it_says_the_person_seals_nothing_and_edits_no_blueprint_list(self):
        text = page_section()
        self.assertIn("you do not seal a secret", text)
        self.assertIn("blueprint", text)

    def test_it_says_what_is_not_yet_tested(self):
        with open(README) as fh:
            text = fh.read()
        self.assertIn("tested on one throwaway machine", text)
        self.assertIn("Not yet tested", text)


if __name__ == "__main__":
    unittest.main()
