# SPDX-License-Identifier: Apache-2.0
"""A page server on a free port, against the fake commands in ./fake."""
import http.client
import json
import os
import re
import signal
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
UI = os.path.join(ROOT, "install", "ui")
sys.path.insert(0, UI)

import server  # noqa: E402

FAKE = os.path.join(HERE, "fake")
# A test run started in the background ignores Ctrl-C, and its children would too.
signal.signal(signal.SIGINT, signal.default_int_handler)
# Planted values. Seeing either one anywhere it should not be is a failure.
PASSPHRASE = 'Planted-pass "phrase" \\ 7Qx'
ALERT = "Planted-alert-password-93kd"
SERVER_URL = "https://192.0.2.10:6443"
CTX = "lab-context"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.work = os.path.join(self.tmp, "work")
        self.secrets_dir = os.path.join(self.tmp, "secrets")
        os.makedirs(os.path.join(self.work, "tockmox-site"))
        os.makedirs(self.secrets_dir)
        self.clock = Clock()
        self.printed = []
        self.start()
        self.addCleanup(self.stop_server)

    def start(self):
        self.app = server.App(work=self.work, install_dir=FAKE, secrets_dir=self.secrets_dir,
                              port=0, clock=self.clock, out=self.printed.append)
        self.httpd = server.make_server(self.app, "127.0.0.1", 0)
        self.port = self.httpd.server_address[1]
        self.host = "127.0.0.1:%d" % self.port
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05},
                         daemon=True).start()
        self.cookie = None
        self.token = None

    def stop_server(self):
        self.app.close()
        self.httpd.shutdown()
        self.httpd.server_close()

    # -- requests
    def raw(self, method, path, headers=(), body=None, host=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        if host is True:
            c.putheader("Host", self.host)
        for k, v in headers:
            c.putheader(k, v)
        if body is not None and not any(k.lower() in ("content-length", "transfer-encoding") for k, _ in headers):
            c.putheader("Content-Length", str(len(body)))
        c.endheaders(body)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, dict(r.getheaders()), data

    def req(self, method, path, obj=None, cookie=True, token=True, extra=()):
        headers = list(extra)
        if cookie and self.cookie:
            headers.append(("Cookie", self.cookie))
        if token and self.token:
            headers.append(("X-Tockmox-Token", self.token))
        body = None
        if method == "POST":
            body = json.dumps(obj if obj is not None else {}).encode()
            headers.append(("Content-Type", "application/json"))
        status, hdrs, data = self.raw(method, path, headers, body)
        try:
            return status, hdrs, json.loads(data)
        except ValueError:
            return status, hdrs, data

    def code(self):
        return [w for line in self.printed for w in line.split() if len(w) == 9 and w[4] == "-"][-1]

    def login(self):
        status, hdrs, data = self.req("POST", "/api/session", {"code": self.code()})
        self.assertEqual(status, 200, data)
        self.cookie = hdrs["Set-Cookie"].split(";")[0]
        self.token = data["token"]

    def answers(self, secrets=True, **kw):
        a = {"context": CTX, "sealing_mode": "new", "model_name": "local",
             "model_id": "qwen:7b", "model_api_base": "http://192.0.2.20:11434/v1"}
        a.update(kw)
        body = {"answers": a}
        if secrets:
            body["secrets"] = {"passphrase": PASSPHRASE, "ntfy_password": ALERT}
        status, _, data = self.req("POST", "/api/answers", body)
        self.assertEqual(status, 200, data)

    # -- commands
    def fake(self, mode, **kw):
        with open(os.path.join(self.work, "fake.json"), "w") as f:
            json.dump(dict(kw, mode=mode), f)

    def calls(self):
        try:
            with open(os.path.join(self.work, "calls.jsonl")) as f:
                return [json.loads(x) for x in f]
        except FileNotFoundError:
            return []

    def run_step(self, step, body=None, wait=True):
        if body is None:
            body = {"context": CTX, "server": SERVER_URL}
        status, _, data = self.req("POST", "/api/run/" + step, body)
        if status == 202 and wait:
            self.wait_idle()
        return status, data

    def wait_idle(self):
        self.assertTrue(self.app.runner.wait(20), "the command did not end")

    def wait_file(self, name):
        path = os.path.join(self.work, name)
        end = time.time() + 10
        while time.time() < end:
            if os.path.exists(path) and os.path.getsize(path):
                with open(path) as f:
                    return f.read()
            time.sleep(0.02)
        self.fail(name + " never appeared")

    # -- the stream
    def stream(self, last=None, until=None, headers=()):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": self.host, "Cookie": self.cookie or ""}
        h.update(dict(headers))
        if last is not None:
            h["Last-Event-ID"] = str(last)
        c.request("GET", "/api/events", headers=h)
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertEqual(r.getheader("Content-Type"), "text/event-stream")
        want = until if until is not None else self.app.log.seq
        events, raw, ident = [], b"", None
        while not events or events[-1]["seq"] < want:
            if want == 0 or last == want:
                break
            line = r.readline()
            if not line:
                break
            raw += line
            if line.startswith(b"id: "):
                ident = int(line[4:])
            if line.startswith(b"data: "):
                events.append(json.loads(line[6:]))
                self.assertEqual(ident, events[-1]["seq"])
        c.close()
        self.raw_stream = raw
        return events


def alive(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        pass
    if os.path.isdir("/proc"):
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
