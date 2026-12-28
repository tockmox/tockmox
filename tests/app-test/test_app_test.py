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


class NoData(Case):
    """An app that stores nothing may say that the data steps do not apply. An app that stores something may not."""

    WHY = "Notes shows a page and keeps nothing"
    PARTS = "parts:\n" + "".join("  %s: {na: keeps nothing}\n" % p for p in ("database", "backup", "restore", "alert_backup"))

    def declare(self, text=None):
        with open(os.path.join(self.app, "recipe.yaml"), "a") as fh:
            fh.write(text if text is not None else "stores_no_data: %s\n%s" % (self.WHY, self.PARTS))

    def keep_nothing(self):
        """Take the database out of the fake app, so that it is what it says."""
        path = os.path.join(self.app, "tests", "install.sh")
        with open(path) as fh:
            head, rest = fh.read().split("<<YAML\n")
        docs, tail = rest.split("\nYAML\n")
        docs = [d for d in docs.split("\n---\n") if re.search(r"^kind: (Namespace|Application|Deployment)$", d, re.M)]
        with open(path, "w") as fh:
            fh.write(head + "<<YAML\n" + "\n---\n".join(docs) + "\nYAML\n" + tail)

    def say_does_not_apply(self):
        self.change("sign_in.sh", "  find)\n", "  find) exit 5 ;;\n  never)\n")
        self.change("backup.sh", "take)", "take) exit 5; ")
        self.change("restore.sh", "into)", "into) exit 5; ")

    def honest(self):
        self.keep_nothing()
        self.say_does_not_apply()
        self.declare()

    def refused(self, step, words):
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertEqual(self.results[step], "FAIL", self.out)
        self.assertIn(words, self.reasons[step])
        self.assertNotIn("NA", self.results.values(), self.out)
        self.assertIn("run=RED", self.out)
        self.assert_nothing_left()

    def test_an_app_without_data_is_green_and_every_such_step_is_named(self):
        self.honest()
        self.assertEqual(self.run_it(), 0, self.out)
        self.assertEqual(self.results, {"install": "PASS", "sign_in": "PASS", "backup": "NA", "restore": "NA",
                                        "alert": "PASS", "cleanup": "PASS"}, self.out)
        for step in ("sign_in", "backup", "restore"):
            self.assertIn("does not apply: " + self.WHY, self.reasons[step])
        last = [ln for ln in self.out.splitlines() if " run=" in ln][-1]
        self.assertIn("run=GREEN pass=3 fail=0 skip=0 na=2 ", last)
        for step in ("sign_in read-back", "backup", "restore"):
            self.assertIn("%s (%s)" % (step, self.WHY), last)
        self.assert_nothing_left()

    def test_cannot_run_is_still_not_green(self):
        self.honest()
        self.change("backup.sh", "take) exit 5; ", "take) exit 3; ")
        self.assertEqual(self.run_it(), 3, self.out)
        self.assertEqual((self.results["backup"], self.results["restore"]), ("SKIP", "SKIP"), self.out)
        self.assertIn("run=RED", self.out)

    def test_a_failed_step_is_still_red(self):
        self.honest()
        self.change("alert.sh", "NotesDown", "SomethingElse")
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertIn("run=RED", self.out)

    def test_cheat_it_is_not_declared(self):
        self.keep_nothing()
        self.say_does_not_apply()
        self.refused("sign_in", "does not say stores_no_data")

    def test_cheat_the_recipe_names_a_backup(self):
        self.keep_nothing()
        self.say_does_not_apply()
        self.declare("stores_no_data: %s\n%s" % (self.WHY, self.PARTS.replace("backup: {na: keeps nothing}", "backup: tests/backup.sh", 1)))
        self.refused("sign_in", "parts.backup")

    def test_cheat_the_chart_has_a_volume(self):
        self.honest()
        os.mkdir(os.path.join(self.app, "chart"))
        with open(os.path.join(self.app, "chart", "app.yaml"), "w") as fh:
            fh.write("volumes:\n  - name: data\n    persistentVolumeClaim: { claimName: data }\n")
        self.refused("sign_in", "chart/app.yaml")

    def test_cheat_a_database_that_no_file_shows(self):
        self.say_does_not_apply()
        self.declare()
        self.refused("sign_in", "Cluster notes-db")

    def test_cheat_a_volume_that_no_file_shows(self):
        self.honest()
        self.change("install.sh", "kind: Namespace\nmetadata: { name: notes }\n", "kind: Namespace\nmetadata: { name: notes }\n---\n"
                    "apiVersion: v1\nkind: PersistentVolumeClaim\nmetadata: { name: hidden, namespace: notes }\n")
        self.refused("sign_in", "volume claim hidden")

    def test_cheat_a_folder_of_the_node(self):
        self.honest()
        self.change("install.sh", "containers: []", "containers: [], volumes: [{ name: d, hostPath: { path: /x } }]")
        self.refused("sign_in", "hostPath")

    def test_cheat_only_the_data_steps_may_say_it(self):
        for name, old, new, step in (
                ("sign_in.sh", "  act)", "  act) exit 5; ", "sign_in"), ("alert.sh", "name)", "name) exit 5; ", "alert"),
                ("install.sh", "  on)", "  on) exit 5 ;;\n  never)", "install")):
            with self.subTest(step=step):
                shutil.rmtree(self.app)
                shutil.copytree(os.path.join(FAKE, "apps", "notes"), self.app)
                self.honest()
                self.change(name, old, new)
                self.assertEqual(self.run_it(), 1, self.out)
                self.assertEqual(self.results[step], "FAIL", self.out)
                self.assertIn("may not say", self.reasons[step])

    def test_cheat_a_backup_that_exists_cannot_be_excused_later(self):
        self.change("backup.sh", "holds)", "holds) exit 5; ")
        self.declare()
        self.assertEqual(self.run_it(), 1, self.out)
        self.assertEqual(self.results["backup"], "FAIL", self.out)


if __name__ == "__main__":
    unittest.main()
