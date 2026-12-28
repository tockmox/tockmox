#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The app test: five steps that every app must pass, on a cluster that is thrown away afterwards.

    KUBE_CONTEXT=lab APPTEST_DISPOSABLE=lab APPTEST_DOMAIN=int.example.com \\
      python3 tests/app-test/run.py tandoor

    run.py APP [APP...]     test these apps, one after the other
    run.py --all            test every folder under apps/. No app there is a failure, not a pass

The steps are install, sign_in, backup, restore and alert. The app supplies five scripts, named in its
recipe.yaml. This file calls them, waits, reads the cluster and decides. README.md is the contract.

An app that stores no data can say so in its recipe. Then the steps about data may answer "does not apply",
and a run whose other steps pass is green. Nothing else may answer that.

Exit 0 every step passed or does not apply, and nothing was left behind; 1 a step failed, or something was left behind;
2 a bad call, or a cluster that cannot be used; 3 nothing failed but a step was skipped.
"""
import argparse
import importlib.util
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse

try:
    import yaml
except ImportError:
    print("app-test: PyYAML is not installed", file=sys.stderr)
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))

# What a recipe has to look like to say that the app stores no data. The recipe checker holds that rule, once.
_SPEC = importlib.util.spec_from_file_location("check_app_recipe", os.path.join(REPO, "tools", "check-app-recipe.py"))
RECIPE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(RECIPE)

STEPS = ("install", "sign_in", "backup", "restore", "alert")
NEEDS = {"install": None, "sign_in": "install", "backup": "sign_in", "restore": "backup", "alert": "install"}
LABEL = "tockmox.io/app-test"
STOP_QUOTA = "app-test-stop"

# The names a stock install gives its own parts.
ARGOCD_NS = "argocd"
AUTHENTIK_NS = "tockmox-authentik"
USERS_GROUP = "tockmox-users"
MONITORING_NS = "tockmox-monitoring"
ALERTMANAGER = "alertmanager-operated:9093"

APPLICATION = "applications.argoproj.io"
WORKLOADS = ("Deployment", "StatefulSet", "DaemonSet")
SWEPT = "applications.argoproj.io,networkpolicies,resourcequotas,secrets,configmaps"


class Fail(Exception):
    """The step failed. The text is the reason."""


class Skip(Exception):
    """The app's script said that it cannot run here."""


class DoesNotApply(Exception):
    """The app stores no data, so the step has nothing to do. The text is the reason, from the recipe."""


class Unreadable(Exception):
    """kubectl did not answer. A wait tries again; anything else is a failure."""


class BadCall(Exception):
    pass


def number(name, default):
    text = os.environ.get(name, str(default))
    try:
        value = float(text)
    except ValueError:
        value = -1
    if not 0 < value < float("inf"):
        raise BadCall("%s must be a number above 0, not %r" % (name, text))
    return value


def one_line(text, limit=300):
    return " ".join(str(text).replace('"', "'").split())[:limit]


def say(text):
    print(text, flush=True)


# ------------------------------------------------------------------ the cluster

class Cluster:
    def __init__(self, context):
        self.context = context

    def call(self, *args, stdin=None):
        try:
            # Not for exec: the limit would cut a program off while it still runs.
            limit = [] if "exec" in args else ["--request-timeout=30s"]
            return subprocess.run(["kubectl", "--context", self.context, *limit, *args],
                                  input=stdin, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise Unreadable("kubectl %s did not answer in 120 seconds" % args[0])

    def run(self, *args, stdin=None):
        done = self.call(*args, stdin=stdin)
        if done.returncode != 0:
            raise Unreadable("kubectl %s: %s" % (args[0], one_line(done.stderr or done.stdout)))
        return done.stdout

    def json(self, *args):
        out = self.run(*args)
        try:
            return json.loads(out)
        except ValueError:
            raise Unreadable("kubectl %s did not print JSON" % args[0])

    def get(self, kind, name, namespace=None):
        """The object, or None when the server says that it does not exist."""
        where = ["-n", namespace] if namespace else []
        out = self.run("get", kind, name, *where, "--ignore-not-found", "-o", "json")
        if not out.strip():
            return None
        try:
            return json.loads(out)
        except ValueError:
            raise Unreadable("kubectl get %s did not print JSON" % kind)

    def items(self, kind, *args):
        return self.json("get", kind, *args, "-o", "json").get("items", [])

    def create(self, obj):
        self.run("create", "-f", "-", stdin=json.dumps(obj))

    def delete(self, kind, name, namespace=None):
        where = ["-n", namespace] if namespace else []
        self.run("delete", kind, name, *where, "--ignore-not-found", "--wait=false")


def ready(workload):
    """Whether a Deployment, StatefulSet or DaemonSet runs all it should, at its newest version."""
    spec, status = workload.get("spec", {}), workload.get("status", {})
    if status.get("observedGeneration", 0) < workload["metadata"].get("generation", 0):
        return False
    if workload["kind"] == "DaemonSet":
        want = status.get("desiredNumberScheduled", 0)
        return status.get("numberReady", 0) >= want and status.get("updatedNumberScheduled", 0) >= want
    want = spec.get("replicas", 1)
    return status.get("readyReplicas", 0) >= want and status.get("updatedReplicas", 0) >= want


# ------------------------------------------------------------------ one app

class AppTest:
    def __init__(self, app, folder, settings):
        self.app = app
        self.folder = folder
        self.run_id = secrets.token_hex(4)
        self.marker = "apptest-" + self.run_id
        self.absent = "apptest-never-" + secrets.token_hex(4)
        self.user = "apptest-" + self.run_id
        self.password = secrets.token_urlsafe(24)
        self.restore_ns = "apptest-restore-" + self.run_id
        self.cluster = Cluster(settings["context"])
        self.settings = settings
        self.scripts = {}
        self.recipe = {}
        # What did not apply, and why. A part of a step can be in here while the step passes.
        self.not_applicable = {}
        self.owners = set()
        self.results = {}
        # What this run began to make. Cleanup touches nothing that is not in here.
        self.made = set()
        self.tmp = None

    # ---------------------------------------------------------------- the app's scripts

    def read_recipe(self):
        """The five scripts, or Fail. Runs before anything touches the cluster."""
        if not os.path.isdir(self.folder):
            raise Fail("there is no app folder apps/%s" % self.app)
        try:
            with open(os.path.join(self.folder, "recipe.yaml"), encoding="utf-8") as fh:
                recipe = yaml.safe_load(fh)
        except FileNotFoundError:
            raise Fail("apps/%s has no recipe.yaml" % self.app)
        except (OSError, UnicodeDecodeError, yaml.YAMLError):
            raise Fail("recipe.yaml cannot be read as YAML")
        tests = recipe.get("tests") if isinstance(recipe, dict) else None
        if not isinstance(tests, dict):
            raise Fail("recipe.yaml has no tests block")
        self.recipe = recipe
        root = os.path.realpath(self.folder)
        for step in STEPS:
            named = tests.get(step)
            if not isinstance(named, str) or not named.strip():
                raise Fail("recipe.yaml names no script for tests.%s" % step)
            path = os.path.realpath(os.path.join(root, named))
            if os.path.commonpath([root, path]) != root:
                raise Fail("tests.%s is outside the app folder" % step)
            if not os.path.isfile(path) or not os.access(path, os.X_OK):
                raise Fail("tests.%s is not an executable file" % step)
            self.scripts[step] = path

    def environment(self, step):
        env = dict(os.environ)
        for name in ("APPTEST_PASSWORD", "APPTEST_USER"):
            env.pop(name, None)
        env.update({
            "KUBE_CONTEXT": self.settings["context"],
            "APPTEST_APP": self.app,
            "APPTEST_NAMESPACE": self.app,
            "APPTEST_RUN": self.run_id,
            "APPTEST_DOMAIN": self.settings["domain"],
            "APPTEST_SCHEME": self.settings["scheme"],
            "APPTEST_TMP": self.tmp,
            "APPTEST_LIB": os.path.join(HERE, "lib"),
            "APPTEST_USER": self.user,
        })
        if step == "sign_in":
            env["APPTEST_PASSWORD"] = self.password
        return env

    def no_data(self):
        """Why the steps about data do not apply to this app. Fail when the app may not say so."""
        if "stores_no_data" not in self.recipe:
            raise Fail("it says that this does not apply, but recipe.yaml does not say stores_no_data")
        problem = RECIPE.no_data_problem(os.path.realpath(self.folder), self.recipe)
        if problem:
            raise Fail("it says that this does not apply, but in recipe.yaml stores_no_data is refused: %s" % problem)
        # The files can hide something, so look at what runs.
        found = []
        application = self.cluster.get(APPLICATION, self.app, ARGOCD_NS) or {}
        for item in application.get("status", {}).get("resources") or []:
            if item.get("kind") in RECIPE.STORING_KINDS:
                found.append("%s %s" % (item["kind"], item.get("name")))
        for claim in self.cluster.items("persistentvolumeclaims", "-n", self.app):
            found.append("volume claim %s" % claim["metadata"]["name"])
        for pod in self.cluster.items("pods", "-n", self.app):
            for volume in pod.get("spec", {}).get("volumes") or []:
                kinds = [k for k in volume if k != "name" and k not in RECIPE.PASSING_VOLUMES]
                found += ["%s in pod %s" % (kind, pod["metadata"]["name"]) for kind in kinds]
        if found:
            raise Fail("it says that this does not apply, but the app stores data: %s" % ", ".join(found[:3]))
        return one_line(self.recipe["stores_no_data"])

    def script(self, step, *args, answers=False, data=False):
        """Run one script. Returns (exit code, last line of stdout).

        With answers, exit 1 is the answer no and is returned. Without, it is a failure.
        With data, the call is about data the app keeps, and exit 5 says that it keeps none.
        """
        what = "%s %s" % (os.path.basename(self.scripts[step]), args[0])
        say("  > %s" % " ".join([os.path.basename(self.scripts[step]), *args]))
        # Files, not pipes: a child the script left running would keep a pipe open.
        with tempfile.TemporaryFile("w+", errors="replace") as out, \
                tempfile.TemporaryFile("w+", errors="replace") as err:
            timed_out = False
            child = subprocess.Popen([self.scripts[step], *args], cwd=self.folder, env=self.environment(step),
                                     stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
            try:
                child.wait(timeout=self.settings["script_wait"])
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
            texts = []
            for stream in (out, err):
                stream.seek(0)
                texts.append(stream.read().replace(self.password, "[hidden]"))
        for text in texts:
            for line in text.splitlines():
                say("  | " + line)
        last = [([ln.strip() for ln in text.splitlines() if ln.strip()] or [""])[-1] for text in texts]
        if timed_out:
            raise Fail("%s was still running after %d seconds" % (what, self.settings["script_wait"]))
        code = child.returncode
        if code == 3:
            raise Skip("%s cannot run here: %s" % (what, last[1] or "it did not say why"))
        if code == 5:
            if not data:
                raise Fail("%s may not say that it does not apply" % what)
            raise DoesNotApply(self.no_data())
        if code == 0 or (code == 1 and answers):
            return code, last[0]
        raise Fail("%s ended with %d%s" % (what, code, ": " + last[1] if last[1] else ""))

    def answer(self, step, *args, data=False):
        return self.script(step, *args, answers=True, data=data)[0] == 0

    def value(self, step, *args, data=False):
        text = self.script(step, *args, data=data)[1]
        if not text:
            raise Fail("%s %s printed nothing" % (os.path.basename(self.scripts[step]), args[0]))
        return text

    # ---------------------------------------------------------------- waiting

    def wait(self, seconds, look, hold=1):
        """Call look() until it returns None `hold` times in a row. It returns what is still missing."""
        end = time.monotonic() + seconds
        good = 0
        while True:
            try:
                missing = look()
            except Unreadable as err:
                missing = "the cluster could not be read (%s)" % err
            good = good + 1 if missing is None else 0
            if good >= hold:
                return
            if time.monotonic() >= end:
                raise Fail("after %d seconds: %s" % (seconds, missing or "it did not stay good"))
            time.sleep(self.settings["poll"])

    # ---------------------------------------------------------------- 1. install

    def workloads(self):
        kinds = "deployments.apps,statefulsets.apps,daemonsets.apps"
        return self.cluster.items(kinds, "-n", self.app)

    def not_healthy(self):
        """What keeps the app from being Healthy, or None."""
        application = self.cluster.get(APPLICATION, self.app, ARGOCD_NS)
        if application is None:
            return "there is no Argo CD Application %s" % self.app
        status = application.get("status", {})
        sync = status.get("sync", {}).get("status", "Unknown")
        health = status.get("health", {}).get("status", "Unknown")
        resources = status.get("resources") or []
        bad = ["%s %s is %s" % (r.get("kind"), r.get("name"), r["health"].get("status"))
               for r in resources if r.get("health") and r["health"].get("status") != "Healthy"]
        if bad:
            return "%d of %d objects are not Healthy: %s" % (len(bad), len(resources), ", ".join(bad[:3]))
        if sync != "Synced" or health != "Healthy":
            return "the Application is %s and %s" % (sync, health)
        if not any(r.get("kind") in WORKLOADS for r in resources):
            return "the Application holds no workload"
        workloads = self.workloads()
        if not workloads:
            return "no workload runs in the namespace %s" % self.app
        late = [w["metadata"]["name"] for w in workloads if not ready(w)]
        if late:
            return "not ready: %s" % ", ".join(late[:3])
        self.objects = len(resources)
        return None

    def step_install(self):
        if self.cluster.get("namespace", self.app) is not None:
            raise Fail("the namespace %s is there before the switch is on, so this run would prove nothing" % self.app)
        if self.cluster.get(APPLICATION, self.app, ARGOCD_NS) is not None:
            raise Fail("the Application %s is there before the switch is on, so this run would prove nothing" % self.app)
        self.made.add("app")
        self.script("install", "on")
        self.wait(self.settings["install_wait"], self.not_healthy, hold=2)
        return "%d objects Healthy" % self.objects

    # ---------------------------------------------------------------- 2. sign_in

    def authentik(self, code):
        """Run Python in Authentik's worker. Returns the values it printed as "APPTEST key=value".

        The password goes in on stdin, so it is in no command line.
        """
        workers = self.cluster.items("deployments.apps", "-n", AUTHENTIK_NS, "-l",
                                     "app.kubernetes.io/name=authentik,app.kubernetes.io/component=worker")
        if not workers:
            raise Unreadable("there is no Authentik worker in %s" % AUTHENTIK_NS)
        program = "import sys\nfrom authentik.core.models import Group, User\nname = %r\n%s" % (self.user, code)
        done = self.cluster.call("-n", AUTHENTIK_NS, "exec", "-i", "deploy/" + workers[0]["metadata"]["name"],
                                 "--", "ak", "shell", "-c", program, stdin=self.password + "\n")
        found = dict(re.findall(r"^APPTEST ([a-z]+)=(.*)$", done.stdout, re.M))
        if done.returncode != 0 or not found:
            raise Unreadable("Authentik's shell did not answer (%s)" % one_line(done.stderr)
                             .replace(self.password, "[hidden]"))
        return found

    def make_user(self):
        self.made.add("user")
        self.authentik(
            "user = User.objects.create(username=name, name='App test', email=name + '@example.com')\n"
            "user.set_password(sys.stdin.readline().strip())\n"
            "user.save()\n"
            "Group.objects.get(name=%r).users.add(user)\n"
            "print('APPTEST made=yes')" % USERS_GROUP)

    def let_in(self):
        """The applications that Authentik says it let the test user into."""
        return self.authentik(
            "from authentik.events.models import Event\n"
            "seen = Event.objects.filter(action='authorize_application', user__username=name)\n"
            "print('APPTEST count=%d' % seen.count())")["count"]

    def step_sign_in(self):
        self.make_user()
        self.script("sign_in", "act", self.marker)
        if self.let_in() == "0":
            raise Fail("the app was used, but Authentik never let the test user into an application")
        try:
            found = self.answer("sign_in", "find", self.marker, data=True)
        except DoesNotApply as why:
            self.not_applicable["sign_in read-back"] = str(why)
            return "signed in through Authentik and used the app; the read-back does not apply: %s" % why
        if not found:
            raise Fail("the thing made in the app is not there when it is read back")
        if self.answer("sign_in", "find", self.absent):
            raise Fail("find says yes to a thing that was never made, so it proves nothing")
        return "signed in through Authentik, made one thing and read it back"

    # ---------------------------------------------------------------- 3. backup

    def step_backup(self):
        name = self.value("backup", "take", data=True)
        if not self.answer("backup", "holds", name, self.marker):
            raise Fail("backup %s completed without the thing made in the app" % name)
        return "backup %s holds it" % name

    # ---------------------------------------------------------------- 4. restore

    def step_restore(self):
        self.made.add("restore")
        self.cluster.create({"apiVersion": "v1", "kind": "Namespace",
                             "metadata": {"name": self.restore_ns, "labels": {LABEL: self.run_id}}})
        self.script("restore", "into", self.restore_ns, data=True)
        if not self.answer("restore", "find", self.restore_ns, self.marker):
            raise Fail("the restored copy does not hold the thing made in the app")
        if self.answer("restore", "find", self.restore_ns, self.absent):
            raise Fail("find says yes to a thing that was never made, so it proves nothing")
        if not self.answer("sign_in", "find", self.marker):
            raise Fail("the live app lost the thing while the copy was restored")
        return "found in the empty namespace after the restore"

    # ---------------------------------------------------------------- 5. alert

    def alert_active(self, name):
        query = urllib.parse.urlencode({"active": "true", "silenced": "false", "inhibited": "false",
                                        "filter": 'alertname="%s"' % name})
        alerts = self.cluster.json("get", "--raw", "/api/v1/namespaces/%s/services/%s/proxy/api/v2/alerts?%s"
                                   % (MONITORING_NS, ALERTMANAGER, query))
        if not isinstance(alerts, list):
            raise Unreadable("Alertmanager did not answer with a list")
        return any(a.get("labels", {}).get("alertname") == name for a in alerts)

    def pods(self, selector):
        return self.cluster.items("pods", "-n", self.app, "-l", selector)

    def stop(self, selector):
        """No pod may start in the namespace, then the app's pods go. Argo CD does not undo a quota it does not own."""
        pods = self.pods(selector)
        if not pods:
            raise Fail("no pod has the labels %s, so there is nothing to stop" % selector)
        for pod in pods:
            for owner in pod["metadata"].get("ownerReferences", []):
                self.owners.add((owner["kind"], owner["name"]))
        self.made.add("quota")
        self.cluster.create({"apiVersion": "v1", "kind": "ResourceQuota",
                             "metadata": {"name": STOP_QUOTA, "namespace": self.app, "labels": {LABEL: self.run_id}},
                             "spec": {"hard": {"pods": "0"}}})

        def counted():
            quota = self.cluster.get("resourcequota", STOP_QUOTA, self.app) or {}
            return None if quota.get("status", {}).get("hard", {}).get("pods") == "0" else "the quota is not in force"
        self.wait(self.settings["clean_wait"], counted)
        self.cluster.run("-n", self.app, "delete", "pods", "-l", selector, "--wait=false")
        self.wait(self.settings["clean_wait"],
                  lambda: "the app's pods are still there" if self.pods(selector) else None)

    def start(self):
        self.cluster.delete("resourcequota", STOP_QUOTA, self.app)
        # A controller that was refused for ten minutes waits long before it tries again. A change to it wakes it now.
        for kind, name in sorted(self.owners):
            self.cluster.call("-n", self.app, "annotate", kind, name, "%s=%s" % (LABEL, self.run_id), "--overwrite")

    def step_alert(self):
        name = self.value("alert", "name")
        selector = self.value("alert", "pods")
        if self.alert_active(name):
            raise Fail("%s is active before the app is stopped, so its arrival would prove nothing" % name)
        self.stop(selector)
        began = time.monotonic()
        self.wait(self.settings["alert_wait"],
                  lambda: None if self.alert_active(name) else "the app is stopped and %s did not arrive" % name)
        arrived = time.monotonic() - began
        self.start()
        self.wait(self.settings["alert_wait"],
                  lambda: "the app is started and %s did not clear" % name if self.alert_active(name)
                  else self.not_healthy())
        return "%s arrived after %d seconds and cleared" % (name, arrived)

    # ---------------------------------------------------------------- cleanup

    def cleanup(self):
        """Take out what this run made and read each back as gone. What is left is a failure."""
        faults = []

        def attempt(what, action):
            try:
                action()
            except (Fail, Skip, Unreadable) as err:
                faults.append("%s: %s" % (what, err))

        def gone(what, look):
            attempt(what, lambda: self.wait(self.settings["clean_wait"], lambda: "still there" if look() else None))

        if "quota" in self.made:
            attempt("the stop quota", lambda: self.cluster.delete("resourcequota", STOP_QUOTA, self.app))
        if "restore" in self.made:
            # A restore can be an Application of its own. It goes first, or Argo CD makes the namespace again.
            attempt("the restore Application", lambda: self.cluster.delete(APPLICATION, self.restore_ns, ARGOCD_NS))
            gone("the restore Application", lambda: self.cluster.get(APPLICATION, self.restore_ns, ARGOCD_NS))
            attempt("the restore namespace", lambda: self.cluster.delete("namespace", self.restore_ns))
        if "app" in self.made:
            attempt("install.sh off", lambda: self.script("install", "off"))
            application = lambda: self.cluster.get(APPLICATION, self.app, ARGOCD_NS)  # noqa: E731
            namespace = lambda: self.cluster.get("namespace", self.app)               # noqa: E731
            before = len(faults)
            gone("the Application %s" % self.app, application)
            gone("the namespace %s" % self.app, namespace)
            if len(faults) > before:
                # Still a failure, but the next run must not find it. This run made both.
                say("  off left something behind: deleting it")
                attempt("the Application %s" % self.app, lambda: self.cluster.delete(APPLICATION, self.app, ARGOCD_NS))
                attempt("the namespace %s" % self.app, lambda: self.cluster.delete("namespace", self.app))
        if self.made:
            mine = ("-A", "-l", "%s=%s" % (LABEL, self.run_id))

            def sweep():
                for item in self.cluster.items(SWEPT, *mine):
                    meta = item["metadata"]
                    self.cluster.delete(item["kind"], meta["name"], meta["namespace"])
            attempt("labelled objects", sweep)
            gone("a labelled object", lambda: self.cluster.items(SWEPT, *mine))
        if "restore" in self.made:
            gone("the restore namespace", lambda: self.cluster.get("namespace", self.restore_ns))
        if "user" in self.made:
            def remove_user():
                left = self.authentik("User.objects.filter(username=name).delete()\n"
                                      "print('APPTEST left=%d' % User.objects.filter(username=name).count())")["left"]
                if left != "0":
                    raise Fail("still there")
            attempt("the test user", remove_user)
        if faults:
            raise Fail("; ".join(faults))
        if not self.made:
            return "nothing was made"
        return "nothing left in the cluster; backup files stay in the object store"

    # ---------------------------------------------------------------- the run

    def report(self, step, result, began, reason):
        self.results[step] = result
        say('APPTEST app=%s step=%s result=%s seconds=%d reason="%s"'
            % (self.app, step, result, time.monotonic() - began, one_line(reason)))

    def attempt_step(self, step, action):
        began = time.monotonic()
        try:
            self.report(step, "PASS", began, action())
        except DoesNotApply as why:
            self.not_applicable[step] = str(why)
            self.report(step, "NA", began, "does not apply: %s" % why)
        except Skip as why:
            self.report(step, "SKIP", began, why)
        except Fail as why:
            self.report(step, "FAIL", began, why)
        except Unreadable as why:
            self.report(step, "FAIL", began, "the cluster could not be read: %s" % why)
        except KeyboardInterrupt:
            self.report(step, "FAIL", began, "stopped from outside")
            return False
        except Exception as err:  # a fault in this file must still reach the cleanup, and must be red
            self.report(step, "FAIL", began, "the runner itself failed: %s: %s" % (type(err).__name__, err))
        return True

    def run(self):
        """0 green, 1 red, 3 only skips."""
        began = time.monotonic()
        stopped = False
        try:
            self.read_recipe()
        except Fail as why:
            self.report("install", "FAIL", began, why)
        with tempfile.TemporaryDirectory(prefix="app-test-") as self.tmp:
            for step in STEPS:
                if step in self.results:
                    continue
                need = NEEDS[step]
                now = time.monotonic()
                if stopped:
                    self.report(step, "SKIP", now, "the run was stopped")
                elif need and self.results[need] not in ("PASS", "NA"):
                    self.report(step, "SKIP", now, "needs %s, which did not pass" % need)
                else:
                    stopped = not self.attempt_step(step, getattr(self, "step_" + step))
            # A second signal must not cut the cleanup short.
            handlers = {s: signal.signal(s, signal.SIG_IGN) for s in STOP_SIGNALS}
            try:
                self.attempt_step("cleanup", self.cleanup)
            finally:
                for number_, handler in handlers.items():
                    signal.signal(number_, handler)
        count = {r: sum(self.results[s] == r for s in STEPS) for r in ("PASS", "FAIL", "SKIP", "NA")}
        green = count["PASS"] + count["NA"] == len(STEPS) and self.results["cleanup"] == "PASS"
        named = "; ".join("%s (%s)" % item for item in self.not_applicable.items())
        say("APPTEST app=%s run=%s pass=%d fail=%d skip=%d na=%d%s"
            % (self.app, "GREEN" if green else "RED", count["PASS"], count["FAIL"], count["SKIP"], count["NA"],
               ' does_not_apply="%s"' % named if named else ""))
        if green:
            return 0
        return 1 if count["FAIL"] or self.results["cleanup"] != "PASS" else 3


STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


def interrupted(_number, _frame):
    raise KeyboardInterrupt


def read_settings():
    context = os.environ.get("KUBE_CONTEXT", "")
    if not context:
        raise BadCall("KUBE_CONTEXT is empty: name the cluster to test on")
    if os.environ.get("APPTEST_DISPOSABLE", "") != context:
        raise BadCall("this run installs and deletes things. Set APPTEST_DISPOSABLE to the same name as "
                      "KUBE_CONTEXT to say that this cluster may be thrown away")
    domain = os.environ.get("APPTEST_DOMAIN", "")
    if not domain:
        raise BadCall("APPTEST_DOMAIN is empty: give the site's internal domain")
    scheme = os.environ.get("APPTEST_SCHEME", "https")
    if scheme not in ("http", "https"):
        raise BadCall("APPTEST_SCHEME must be http or https")
    settings = {"context": context, "domain": domain, "scheme": scheme,
                "install_wait": number("APPTEST_INSTALL_WAIT", 1200),
                "script_wait": number("APPTEST_SCRIPT_WAIT", 900),
                "alert_wait": number("APPTEST_ALERT_WAIT", 1500),
                "clean_wait": number("APPTEST_CLEAN_WAIT", 300),
                "poll": number("APPTEST_POLL", 5)}
    if not shutil.which("kubectl"):
        raise BadCall("kubectl is not installed")
    try:
        Cluster(context).run("get", "--raw", "/version")
    except Unreadable as err:
        raise BadCall("the cluster %s does not answer: %s" % (context, err))
    return settings


def main(argv):
    parser = argparse.ArgumentParser(description="Run the five app test steps on a throwaway cluster.")
    parser.add_argument("apps", nargs="*", metavar="APP", help="the name of a folder under apps/")
    parser.add_argument("--all", action="store_true", help="every folder under apps/")
    parser.add_argument("--root", default=REPO, help="the repository that holds apps/ (default: this one)")
    args = parser.parse_args(argv)
    if bool(args.apps) == args.all:
        parser.error("name an app, or say --all")
    for app in args.apps:
        if not re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?", app):
            parser.error("%r is not an app name" % app)
    folder = os.path.join(os.path.abspath(args.root), "apps")
    if args.all:
        args.apps = sorted(n for n in (os.listdir(folder) if os.path.isdir(folder) else [])
                           if not n.startswith(".") and os.path.isdir(os.path.join(folder, n)))
        if not args.apps:
            say('APPTEST run=RED reason="there is no app under apps/, so nothing was tested"')
            return 1
    try:
        settings = read_settings()
    except BadCall as err:
        # No app folder is red whatever else is wrong, so say that first.
        for app in args.apps:
            if not os.path.isdir(os.path.join(folder, app)):
                return AppTest(app, os.path.join(folder, app), {"context": ""}).run()
        print("app-test: %s" % err, file=sys.stderr)
        return 2
    for number_ in STOP_SIGNALS:
        signal.signal(number_, interrupted)
    codes = []
    for app in args.apps:
        test = AppTest(app, os.path.join(folder, app), settings)
        codes.append(test.run())
        if "stopped from outside" in test.results.values():
            break
    return 1 if 1 in codes else max(codes)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
