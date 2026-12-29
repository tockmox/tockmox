# SPDX-License-Identifier: Apache-2.0
"""The CronJob tockmox-open-applications on a new install, before sign-in is up: the run ends cleanly and leaves no
failed pod. On an install that has worked before, and on any other error, it fails.

Each test runs the container's own command, as the chart renders it, with a stand-in for `ak`, for Authentik's models
and for the Kubernetes API."""
import datetime
import json
import os
import socket
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import standin  # noqa: E402
import test_render  # noqa: E402  (skips this file too when helm is missing)

ENTRYPOINT = ["dumb-init", "--", "ak"]          # of Authentik's image, when the pod names no command
DUMB_INIT = '#!/bin/sh\nshift\nexec "$@"\n'
# `python -m authentik.lib.config <key>` prints one of Authentik's settings.
CONFIG = 'import os, sys\nprint(os.environ["STANDIN_" + sys.argv[1].replace(".", "_").upper()])\n'
# ways in which that could go wrong in the real image
NO_ANSWER = {"error": "import sys\nsys.exit(1)\n", "nothing": "", "none": "print(None)\n", "not-a-port": "print('see the log')\n"}
# `ak` ends with 1 when it cannot sign in to the database, before the script runs. `ak shell -c` runs the script.
AK = '''#!%s
import os, signal, sys
sys.path.insert(0, %r)
import standin
how = os.environ["STANDIN"]
if how in ("no-database", "wrong-password"):
    sys.exit(1)
if how == "killed":
    os.kill(os.getpid(), signal.SIGKILL)
standin.install_models(*standin.SCENARIOS["unbound"][:2])
if how.startswith("sqlstate-"):
    class Rows:
        def values(self, *fields):
            cause = Exception("from the driver")
            cause.sqlstate = how[len("sqlstate-"):]
            raise RuntimeError("the query failed") from cause
    sys.modules["authentik.core.models"].Application.objects = Rows()
assert sys.argv[1:3] == ["shell", "-c"]
exec(sys.argv[3], {"__name__": "__main__"})
''' % (sys.executable, HERE)


class Api(standin.FakeApi):
    def __init__(self, age_s=60, data=None, **kw):
        super().__init__(**kw)
        made = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=age_s)
        self.cm["metadata"]["creationTimestamp"] = made.strftime("%Y-%m-%dT%H:%M:%SZ")
        if data:
            self.cm["data"] = data


@pytest.fixture(scope="module")
def container():
    job = test_render.find(test_render.render(), "CronJob", "tockmox-open-applications")
    return job["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"][0]


@pytest.fixture
def run(container, tmp_path):
    apis = []

    def go(how, config=CONFIG, **kw):
        for name, text in (("dumb-init", DUMB_INIT), ("ak", AK), ("python", '#!/bin/sh\nexec "%s" "$@"\n' % sys.executable)):
            (tmp_path / name).write_text(text)
            (tmp_path / name).chmod(0o755)
        (tmp_path / "token").write_text("stand-in-token\n")
        (tmp_path / "authentik" / "lib").mkdir(parents=True, exist_ok=True)
        (tmp_path / "authentik" / "lib" / "config.py").write_text(config)
        api = Api(**kw)
        db = socket.create_server(("127.0.0.1", 0))
        port = db.getsockname()[1]
        if how == "no-database":
            db.close()
        apis.append(api)
        env = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}", STANDIN=how, TOCKMOX_KUBE_URL=api.url,
                   TOCKMOX_SA_DIR=str(tmp_path), TOCKMOX_REPORT_NAMESPACE=standin.NS, TOCKMOX_REPORT_CONFIGMAP=standin.CM,
                   TOCKMOX_OPEN_TO_EVERYONE="[]", STANDIN_POSTGRESQL_HOST="127.0.0.1", STANDIN_POSTGRESQL_PORT=str(port))
        r = subprocess.run((container.get("command") or ENTRYPOINT) + container["args"], env=env, cwd=tmp_path,
                           capture_output=True, text=True, timeout=60)
        db.close()
        return r, api

    yield go
    for a in apis:
        a.close()


NOT_UP = ["no-database", "sqlstate-42P01", "sqlstate-42703"]      # no table, no column


@pytest.mark.parametrize("how", NOT_UP)
def test_open_applications_job_ends_cleanly_while_sign_in_is_not_up_on_a_new_install(run, how):
    r, api = run(how)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "Sign-in is not up yet" in r.stdout
    assert "data" not in api.cm, "no list is written, so the console goes on saying that it has none"


@pytest.mark.parametrize("how", NOT_UP)
@pytest.mark.parametrize("cm", [{"data": {"report.json": "{}"}}, {"age_s": 3700}], ids=["a-list-was-written", "an-hour-old"])
def test_open_applications_job_fails_without_a_database_on_an_install_that_is_not_new(run, how, cm):
    r, _ = run(how, **cm)
    assert r.returncode != 0
    assert "Sign-in is not up yet" not in r.stdout


@pytest.mark.parametrize("how", ["wrong-password", "killed"])
def test_open_applications_job_fails_from_the_first_minute_when_the_database_answers_but_the_run_cannot_start(run, how):
    r, _ = run(how)
    assert r.returncode != 0, r.stdout


def test_open_applications_job_fails_on_any_other_database_error_from_the_first_minute(run):
    r, _ = run("sqlstate-42501")            # permission denied
    assert r.returncode != 0 and "the query failed" in r.stderr


def test_open_applications_job_fails_when_the_list_cannot_be_written_from_the_first_minute(run):
    r, _ = run("up", status=403)
    assert r.returncode != 0 and "403" in r.stderr


def test_open_applications_job_writes_the_list_once_sign_in_is_up(run):
    r, api = run("up")
    assert r.returncode == 0, r.stderr
    assert json.loads(api.cm["data"]["report.json"])["applications"] == 3
    assert len(api.requests) == 1


@pytest.mark.parametrize("config", sorted(NO_ANSWER))
def test_open_applications_job_still_runs_when_the_database_address_cannot_be_looked_up(run, config):
    r, api = run("up", config=NO_ANSWER[config])
    assert r.returncode == 0, r.stdout + r.stderr
    assert "report.json" in api.cm.get("data", {}), r.stdout


def test_open_applications_job_fails_as_ak_does_when_the_address_cannot_be_looked_up(run):
    r, _ = run("no-database", config=NO_ANSWER["error"])
    assert r.returncode != 0
