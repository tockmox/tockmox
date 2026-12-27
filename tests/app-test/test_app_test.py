#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The app test, tested: a fake app passes, and each broken copy of it goes red at its own step and no other.

    python3 tests/app-test/test_app_test.py

No cluster and no network: kubectl and the two websites are stand-ins (fake/). This proves what the runner
decides. It does not prove that a real cluster, a real Authentik or a real database answers the same way.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FAKE = os.path.join(HERE, "fake")
STEPS = ["install", "sign_in", "backup", "restore", "alert"]

# (what is broken, the step that must go red, file, text to change, new text, words the reason must hold)
BROKEN = [
    ("the pod never starts", "install", "install.sh", "spec: { containers: [] }", "spec: { broken: true }",
     "not Healthy"),
    ("the switch does nothing", "install", "install.sh", "  on)", "  on) exit 0 ;;\n  never)", "no Argo CD Application"),
    ("the switch fails", "install", "install.sh", "  on)", "  on) echo no disk >&2; exit 1 ;;\n  never)", "no disk"),
    ("nothing is saved", "sign_in", "sign_in.sh", '"$site/api/notes" ;;', '"$site/" ;;', "not there when it is read"),
    ("the identity provider is not used", "sign_in", "sign_in.sh", 'app_sign_in "$site/login"',
     'app_curl "$site/local"; app_curl -L "$site/local"', "never let the test user"),
    ("find always says yes", "sign_in", "sign_in.sh", "*) exit 1 ;; esac", "*) exit 0 ;; esac", "never made"),
    ("the backup is an old one", "backup", "install.sh", "  storage: { size: 1Gi }",
     "  storage: { size: 1Gi }\n  archiving: stale", "without the thing"),
    ("the backup has no name", "backup", "backup.sh", "take) cnpg_backup notes-db", "take) true", "printed nothing"),
    ("the restored database is empty", "restore", "restore.sh", "into) cnpg_restore \"$2\" notes-db notes-db-store notes notes",
     "into) sed -n '/^kind: Cluster/,/^---/p' tests/install.sh | sed -e '/^---/d' -e \"s/namespace: notes/namespace: $2/\" "
     "-e '1i apiVersion: postgresql.cnpg.io/v1' | k create -f -", "does not hold"),
    ("the restore check always says yes", "restore", "restore.sh", 'find) cnpg_has', 'find) true', "never made"),
    ("the alert is not the app's", "alert", "alert.sh", "NotesDown", "SomethingElse", "did not arrive"),
    ("the alert is always on", "alert", "alert.sh", "NotesDown", "Watchdog", "active before"),
    ("the alert never clears", "alert", "install.sh", "namespace: notes, labels: { app: notes }",
     "namespace: notes, labels: { app: notes, stuck-alert: x }", "did not clear"),
    ("the labels select nothing", "alert", "alert.sh", "app=notes", "app=other", "nothing to stop"),
]


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="app-test-test-")
        self.addCleanup(shutil.rmtree, self.dir)
        self.app = os.path.join(self.dir, "apps", "notes")
        shutil.copytree(os.path.join(FAKE, "apps", "notes"), self.app)
        self.state = os.path.join(self.dir, "state")
        os.mkdir(self.state)
        self.env = {**os.environ, "FAKE_STATE": self.state, "PATH": os.path.join(FAKE, "bin") + ":" + os.environ["PATH"],
                    "PYTHONDONTWRITEBYTECODE": "1", "KUBE_CONTEXT": "fake-cluster", "APPTEST_DISPOSABLE": "fake-cluster",
                    "APPTEST_SCHEME": "http", "APPTEST_INGRESS_IP": "127.0.0.1", "APPTEST_POLL": "0.05",
                    "APPTEST_INSTALL_WAIT": "2", "APPTEST_ALERT_WAIT": "5", "APPTEST_CLEAN_WAIT": "2", "APPTEST_SCRIPT_WAIT": "60"}
        port = os.path.join(self.dir, "port")
        site = subprocess.Popen([sys.executable, os.path.join(FAKE, "website.py"), port], env=self.env)
        self.addCleanup(site.wait)
        self.addCleanup(site.kill)
        for _ in range(200):
            if os.path.exists(port):
                break
            time.sleep(0.05)
        with open(port) as fh:
            self.env["APPTEST_DOMAIN"] = "fake.test:" + fh.read()

    def change(self, name, old, new):
        path = os.path.join(self.app, "tests", name)
        with open(path) as fh:
            text = fh.read()
        self.assertEqual(text.count(old), 1, "the text to change must be in %s once: %s" % (name, old))
        with open(path, "w") as fh:
            fh.write(text.replace(old, new))

    def command(self, *args):
        return [sys.executable, os.path.join(HERE, "run.py"), "--root", self.dir, *args]

    def run_it(self, *args):
        done = subprocess.run(self.command(*(args or ["notes"])), env=self.env, capture_output=True, text=True,
                              timeout=120)
        self.out = done.stdout + done.stderr
        lines = re.findall(r'^APPTEST app=\S+ step=(\S+) result=(\S+) seconds=\d+ reason="([^"]*)"$', done.stdout, re.M)
        self.results = {step: result for step, result, _ in lines}
        self.reasons = {step: reason for step, _, reason in lines}
        return done.returncode

    def world(self):
        with open(os.path.join(self.state, "state.json")) as fh:
            return json.load(fh)

    def assert_nothing_left(self):
        world = self.world()
        self.assertEqual(world["objects"], [], self.out)
        self.assertEqual(world["users"], {}, self.out)


class Green(Case):
    def test_the_fake_app_passes_and_leaves_nothing(self):
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.results, dict.fromkeys(STEPS + ["cleanup"], "PASS"), self.out)
        self.assertIn("APPTEST app=notes run=GREEN pass=5 fail=0 skip=0", self.out)
        self.assert_nothing_left()

    def test_a_second_run_passes_too(self):
        self.assertEqual((self.run_it(), self.run_it("--all")), (0, 0), self.out)


class Broken(Case):
    def check(self, step, words):
        self.assertEqual(self.run_it(), 1, self.out)
        failed = [s for s, r in self.results.items() if r == "FAIL"]
        self.assertEqual(failed, [step], self.out)
        self.assertIn(words, self.reasons[step])
        # What comes before still passes. What needs the broken step is skipped, never passed.
        for other in STEPS:
            if STEPS.index(other) < STEPS.index(step) or (other == "alert" and step != "install"):
                self.assertEqual(self.results[other], "PASS" if other != step else "FAIL", self.out)
            elif other != step:
                self.assertEqual(self.results[other], "SKIP", self.out)
        self.assertIn("run=RED", self.out)
        self.assert_nothing_left()


def broken_test(step, name, old, new, words):
    def test(self):
        self.change(name, old, new)
        self.check(step, words)
    return test


for _what, _step, *_rest in BROKEN:
    setattr(Broken, "test_%s_%s" % (_step, re.sub(r"\W+", "_", _what)), broken_test(_step, *_rest))


class NoApp(Case):
    def test_no_folder_is_red(self):
        self.assertEqual(self.run_it("tandem"), 1, self.out)
        self.assertEqual(self.results["install"], "FAIL")
        self.assertIn("no app folder", self.reasons["install"])
        self.assertIn("run=RED pass=0 fail=1 skip=4", self.out)

    def test_no_folder_is_red_without_a_cluster(self):
        self.env["KUBE_CONTEXT"] = ""
        self.assertEqual(self.run_it("tandem"), 1, self.out)

    def test_all_with_no_apps_is_red(self):
        shutil.rmtree(os.path.join(self.dir, "apps"))
        self.assertEqual(self.run_it("--all"), 1, self.out)
        self.assertIn("run=RED", self.out)

    def test_a_script_that_is_missing_is_red_before_anything_is_made(self):
        os.remove(os.path.join(self.app, "tests", "alert.sh"))
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertIn("tests.alert", self.reasons["install"])
        self.assertEqual(self.reasons["cleanup"], "nothing was made")


class Careful(Case):
    def test_a_skip_is_not_green(self):
        self.change("alert.sh", "name) echo NotesDown", "name) echo no tool >&2; exit 3")
        self.assertEqual(self.run_it(), 3, self.out)
        self.assertEqual(self.results["alert"], "SKIP")
        self.assertIn("run=RED pass=4 fail=0 skip=1", self.out)

    def test_an_app_that_is_already_there_is_red_and_is_not_deleted(self):
        there = {"kind": "Namespace", "metadata": {"name": "notes"}}
        with open(os.path.join(self.state, "state.json"), "w") as fh:
            json.dump({"objects": [there], "rows": {}, "store": {}, "users": {}, "let_in": [], "sessions": {},
                       "lsn": 1}, fh)
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertIn("before the switch is on", self.reasons["install"])
        self.assertEqual(self.world()["objects"], [there])

    def test_something_left_behind_is_red_and_is_taken_out(self):
        self.change("install.sh", "    k delete namespace notes --ignore-not-found\n", "")
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertEqual([s for s, r in self.results.items() if r != "PASS"], ["cleanup"], self.out)
        self.assertIn("run=RED pass=5", self.out)
        self.assert_nothing_left()

    def test_a_restore_that_is_an_application_of_its_own_is_taken_out(self):
        self.change("restore.sh", "into) ", "into) printf '{kind: Application, metadata: {name: %s, namespace: argocd}, "
                    "spec: {destination: {namespace: %s}}}' \"$2\" \"$2\" | k create -f -; ")
        self.assertEqual(self.run_it(), 0, self.out)
        self.assert_nothing_left()

    def test_a_run_that_is_stopped_cleans_up(self):
        self.change("backup.sh", "take)", "take) sleep 60;")
        run = subprocess.Popen(self.command("notes"), env=self.env, stdout=subprocess.PIPE, text=True)
        seen = ""
        for line in run.stdout:
            seen += line
            if "backup.sh take" in line:
                run.send_signal(signal.SIGTERM)
                break
        seen += run.communicate(timeout=60)[0]
        self.out = seen
        self.assertEqual(run.returncode, 1, seen)
        self.assertRegex(seen, r"step=backup result=FAIL .*stopped from outside")
        self.assertRegex(seen, r"step=cleanup result=PASS")
        self.assert_nothing_left()

    def test_a_script_past_its_limit_is_red(self):
        self.change("alert.sh", "name)", "name) sleep 60;")
        self.env["APPTEST_SCRIPT_WAIT"] = "8"
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertIn("still running", self.reasons["alert"])

    def test_the_password_is_not_printed(self):
        self.change("sign_in.sh", 'case "${1:-}" in', 'echo "pw=$APPTEST_PASSWORD"\ncase "${1:-}" in')
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertIn("pw=[hidden]", self.out)

    def test_the_cluster_must_be_named_as_disposable(self):
        for name, value in (("APPTEST_DISPOSABLE", ""), ("APPTEST_DISPOSABLE", "other"), ("KUBE_CONTEXT", ""),
                            ("APPTEST_DOMAIN", "")):
            with self.subTest(name=name, value=value):
                before = self.env[name]
                self.env[name] = value
                self.assertEqual(self.run_it(), 2, self.out)
                self.env[name] = before
        self.assertFalse(os.path.exists(os.path.join(self.state, "state.json")))


if __name__ == "__main__":
    unittest.main()
