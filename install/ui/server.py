# SPDX-License-Identifier: Apache-2.0
"""The installer page's server. Standard library only.

It runs the installer's own commands, one at a time, and streams what they say.
The session code is printed to this terminal and nowhere else. In the kit it
listens on all interfaces so the published port reaches it, so the code and the
token are the protection, not the address.
"""
import argparse
import base64
import binascii
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
import detect
import guard
import kubeaccess
from guard import Refused
from pipeline import Pipeline
from runner import EventLog, Runner
from steps import STEPS

MAX_BODY = 64 * 1024
FINISH_SECONDS = 10 * 60
IDLE_SECONDS = 12 * 60 * 60
# What bootstrap-forge prints once it has written a kit and opened it again.
KIT_PROVEN = "recovery kit written and opened again with its passphrase"
CSP = "default-src 'self'; frame-ancestors 'none'"
HERE = os.path.dirname(os.path.abspath(__file__))
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".woff2": "font/woff2"}


def static_files():
    """Every file the page may ask for, read once. A request names one of these or gets nothing."""
    root, found = os.path.join(HERE, "static"), {}
    for folder, _, names in os.walk(root):
        for name in names:
            kind = TYPES.get(os.path.splitext(name)[1])
            if kind:
                path = os.path.join(folder, name)
                with open(path, "rb") as f:
                    found["/static/" + os.path.relpath(path, root).replace(os.sep, "/")] = (f.read(), kind)
    if "/static/index.html" in found:
        found["/"] = found.pop("/static/index.html")
    return found


def version(install_dir):
    try:
        with open(os.path.join(install_dir, "tockmox-install.sh"), encoding="utf-8") as f:
            found = re.search(r'^VERSION="([0-9A-Za-z.-]+)"', f.read(), re.M)
        return found.group(1) if found else ""
    except OSError:
        return ""


def guide(release):
    """Where this release's documentation is. The branch of its series has every page the release has."""
    series = re.match(r"([0-9]+\.[0-9]+)\.", release)
    return "https://github.com/tockmox/tockmox/blob/%s/" % ("release-" + series.group(1) if series else "main")


def probe_models(base):
    """The model names a server lists. No proxy: the server is on this network."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(base.rstrip("/") + "/models", timeout=10) as r:
            ids = [str(m["id"]) for m in json.loads(r.read(1024 * 1024))["data"]]
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return {"models": [], "problem": "It needs a key, and a key must not go into Git. Leave this empty and "
                                             "add the model by hand later."}
        return {"models": [], "problem": "It answers with an error. Check the address ends the way your server "
                                         "expects, usually /v1."}
    except (OSError, ValueError, KeyError, TypeError):
        return {"models": [], "problem": "It does not answer. Check the server is running."}
    ids = [i for i in ids if re.fullmatch(guard.PLAIN, i)][:50]
    return {"models": ids, "problem": None if ids else "It lists no model the installer can use."}


class App:
    def __init__(self, work, install_dir, secrets_dir="/tmp", port=8787, clock=time.monotonic, out=None,
                 kit_host=None, pause=10.0):
        self.install_dir = os.path.abspath(install_dir)
        self.secrets_dir = os.path.abspath(secrets_dir)
        self.kit_host = kit_host
        self.probe = probe_models
        self.alert = None      # "new": made here and not shown; "shown"; "unknown": sealed in an earlier run
        self.facts = None
        self.files = static_files()
        self.work = os.path.abspath(work)
        self.port = port
        self.clock = clock
        self.out = out or (lambda text: print(text, flush=True))
        self.notes = os.path.join(self.work, ".tockmox-ui")
        os.makedirs(self.notes, mode=0o700, exist_ok=True)
        self.secrets = guard.Secrets()
        self.log = EventLog(os.path.join(self.notes, "events.jsonl"), self.secrets.redact)
        self.state_lock = threading.RLock()
        self.answers, self.results, self.memo = self._load()
        self.runner = Runner(self.work, os.path.abspath(install_dir), os.path.abspath(secrets_dir),
                             self.log, self.secrets, self._result)
        self.pipeline = Pipeline(self, pause)
        self.access = kubeaccess.Access()
        self.connect()
        self.code = guard.SessionCode(clock)
        self.session = guard.Session()
        self.closing = False
        self.touched = clock()
        self.finish_at = None

    # -- the notes
    def _load(self):
        try:
            with open(os.path.join(self.notes, "state.json")) as f:
                state = json.load(f)
            answers = guard.check_answers(dict(state["answers"]))
            return answers, dict(state["results"]), dict(state.get("memo", {}))
        except (FileNotFoundError, ValueError, KeyError, TypeError, AttributeError, Refused):
            return {}, {}, {}

    def save(self):
        with self.state_lock:
            text = json.dumps({"answers": self.answers, "results": self.results, "memo": self.memo}, indent=1)
            temp = os.path.join(self.notes, "state.json.new")
            fd = guard.private_file(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
            with os.fdopen(fd, "w") as f:
                f.write(text)
            os.replace(temp, os.path.join(self.notes, "state.json"))

    def _result(self, step, state, message, next_):
        self.touched = self.clock()
        redact = self.secrets.redact
        with self.state_lock:
            self.results[step] = {"state": state, "message": redact(message),
                                  "next": None if next_ is None else redact(next_)}
            if step == "publish" and not self.runner.keep_kit:
                self._note_kit(state)
            self.save()

    def _note_kit(self, state):
        """Remember a recovery kit only from a run that is known to have written it whole."""
        argv = self.runner.last_argv or []
        if "--kit-out" not in argv:
            return
        said = False
        for event in reversed(self.log.after(0)):
            if event["step"] == "publish":
                said = said or KIT_PROVEN in (event["message"] or "")
                if (event["message"] or "").startswith("$ "):
                    break
        path = argv[argv.index("--kit-out") + 1]
        if (state == "ok" or said) and os.path.isfile(path):
            self.memo["kit"] = "backup/" + os.path.basename(path)

    def _keep_kit(self):
        """True when the kit of an earlier run is still there and still belongs to this forge."""
        name = self.memo.get("kit")
        if not name or not os.path.isfile(os.path.join(self.work, name)) or "context" not in self.answers:
            return False
        try:
            found = detect.Cluster(self.access.env).get(self.answers["context"], "deployments", "-n", "tockmox-forge")
        except detect.Look as e:
            raise Refused(409, str(e)) from e
        return bool(found.get("items"))   # no forge there: it will be a new one, with new secrets

    # -- the cluster
    def connect(self):
        """Read the access file again: the person may have changed it."""
        self.access = kubeaccess.prepare(self.secrets_dir, self.kit_host)
        self.runner.env = self.access.env

    def look(self):
        """For the check and review screens."""
        if not self.runner.running():
            self.connect()
        if self.access.problem:
            return {"problem": self.access.problem, "detail": self.access.detail}
        try:
            facts = detect.look(detect.Cluster(self.access.env))
        except detect.Look as e:
            return {"problem": "none", "detail": str(e)}
        self.facts = facts
        rows = detect.checks(facts)
        if "apply" in self.results:
            rows = [r for r in rows if r["title"] != "Tockmox is already here."]
        return {"problem": None, "checks": rows, "blocked": any(r["state"] == "stop" for r in rows),
                "small": detect.small(facts["nodes"]) is not None,
                "facts": facts, "corrected": self.access.corrected, "review": self.review(facts)}

    def review(self, facts):
        """What will be used: from tockmox.yaml once it is there, so an edit by hand shows."""
        need = ("domain", "address_range")
        if not all(k in self.answers for k in need):
            return None
        fault = detect.range_fault(self.answers["address_range"], facts)
        if fault:
            return {"fault": fault}
        path = os.path.join(self.work, config.NAME)
        kept = False
        if self.published():   # the Git server has its copy; the file is shown as it is
            kept = config.digest(path) != self.memo.get("config")
        else:
            self.memo["config"], kept = config.write(self.work, config.render(self.answers, facts),
                                                     self.memo.get("config"))
            self.save()
        return {"fault": None, "edited": kept,
                "domain": config.value(path, "internalDomain"), "range": config.value(path, "range"),
                "lan": config.value(path, "lanCIDR"), "timezone": config.value(path, "timezone"),
                "pods": config.value(path, "clusterCIDR"), "services": config.value(path, "serviceCIDR"),
                "storage": config.value(path, "storageClass"), "local": config.value(path, "localStorageClass")}

    def published(self):
        return self.results.get("publish", {}).get("state") == "ok"

    def install(self, body):
        """The person pressed Install (or Try again, or Go on) with the cluster on their screen."""
        if self.pipeline.active() or self.runner.running():
            raise Refused(409, "the install is already running")
        confirm = guard.check_confirm(body, self.secrets)
        if not confirm.get("context") or not confirm.get("server"):
            raise Refused(409, "confirm the context and the server address first")
        for key in ("domain", "address_range"):
            if key not in self.answers:
                raise Refused(409, "answer this first: " + key)
        if "passphrase" not in self.secrets.held():
            raise Refused(409, "type this again first: passphrase")
        seen = self.look()
        if seen["problem"]:
            raise Refused(409, seen["detail"])
        facts = self.facts
        if (confirm["context"], confirm["server"]) != (facts["context"], facts["server"]):
            raise Refused(409, "the cluster is not the one you confirmed; check it again")
        if seen["blocked"]:
            raise Refused(409, "the page cannot install on this cluster; see the check screen")
        if seen["review"]["fault"]:
            raise Refused(409, seen["review"]["fault"])
        # A sealed-secrets controller is adopted only when the person said so. One this install
        # already started to put there is resumed by the script itself.
        if not ("secrets" in self.results and self.answers.get("sealing_mode") == "new"):
            self.answers["sealing_mode"] = "reuse" if facts["sealed"] else "new"
        if self.answers["sealing_mode"] == "reuse" and confirm.get("adopt") not in facts["sealed"]:
            raise Refused(409, "confirm the controller to adopt first")
        self.answers["context"] = facts["context"]
        self._settings_changed()
        if "ntfy_password" not in self.secrets.held():
            sealed = os.path.join(self.work, "tockmox-site", "secrets")
            old = os.path.isdir(sealed) and any(n.endswith(".sealed.yaml") for n in os.listdir(sealed))
            self.alert = "unknown" if old else "new"
            self.secrets.update({"ntfy_password": secrets.token_urlsafe(15)}, self.answers)
        self.save()
        self.finish_at = None
        self.pipeline.start(confirm)

    def _settings_changed(self):
        """tockmox.yaml changed after the site was made from it: make it again, if nothing has used it yet."""
        now = config.digest(os.path.join(self.work, config.NAME))
        if "site" in self.results and self.memo.get("site_config") not in (None, now):
            if self.published():
                raise Refused(409, "the settings are already in the Git server; change them in the console later")
            for step in ("site", "model", "nodes"):
                self.results.pop(step, None)
                self.pipeline.done.discard(step)

    def before(self, step):
        """What has to be true before the pipeline runs this step."""
        self.runner.force_site = False
        self.runner.keep_kit = step == "publish" and self._keep_kit()
        if step != "site":
            return
        site = os.path.join(self.work, "tockmox-site")
        if os.path.isdir(site) and os.listdir(site):
            if not self.memo.get("site_started"):
                raise Refused(409, "tockmox-site in your install folder already has files. Move it away, or start "
                                   "the installer in an empty folder.")
            self.runner.force_site = True
        self.memo["site_started"] = True
        self.memo["site_config"] = config.digest(os.path.join(self.work, config.NAME))
        self.save()

    # -- what the person saves
    def alert_password(self):
        if self.alert != "new" or "ntfy_password" not in self.secrets.held():
            raise Refused(409, "it was shown already" if self.alert == "shown" else
                          "it was made in an earlier run and is not held any more")
        self.alert = "shown"
        return self.secrets.held()["ntfy_password"]

    def certificate(self):
        if "context" not in self.answers:
            raise Refused(409, "install first")
        try:
            found = detect.Cluster(self.access.env).text(
                "--context", self.answers["context"], "-n", "tockmox-platform", "get", "secret",
                "tockmox-ca-root", "-o", r"jsonpath={.data.ca\.crt}")
            pem = base64.b64decode(found, validate=True)
        except (detect.Look, binascii.Error, ValueError) as e:
            raise Refused(409, "the certificate is not ready yet") from e
        if not pem.startswith(b"-----BEGIN CERTIFICATE-----") or b"PRIVATE KEY" in pem:
            raise Refused(409, "the certificate is not ready yet")
        return pem

    def report(self):
        lines = ["%s %s %s %s" % (e["ts"], e["step"], e["state"], e["message"]) for e in self.log.after(0)[-300:]]
        fd = guard.private_file(os.path.join(self.work, "install-report.txt"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(lines) + "\n")

    def outputs(self):
        """The recovery file to keep, as a path in the install folder, and how many others are beside it."""
        folder = os.path.join(self.work, "backup")
        try:
            names = sorted(os.listdir(folder), key=lambda n: os.path.getmtime(os.path.join(folder, n)))
        except OSError:
            return {}
        kits = [n for n in names if n.startswith("tockmox-recovery-kit")]
        if not kits:
            return {}
        keep = os.path.basename(self.memo.get("kit", ""))
        keep = keep if keep in kits else kits[-1]
        return {"kit": "backup/" + keep, "others": len(kits) - 1}

    # -- the session
    def print_code(self):
        self.out("Open http://127.0.0.1:%d/ in a browser on this computer and type this code:  %s"
                 % (self.port, self.code.issue()))

    # -- what the page asks for
    def set_answers(self, body):
        if set(body) - {"answers", "secrets"}:
            raise Refused(400, "only answers and secrets are accepted here")
        given = body.get("answers", {})
        answers = dict(self.answers)
        answers.update(guard.check_answers(given))
        for key, value in given.items():
            if value is None:
                answers.pop(key, None)
        if self.pipeline.active():
            raise Refused(409, "the install is running; stop it before changing an answer")
        if self.published():
            answers["timezone"] = self.answers.get("timezone", "UTC")   # whichever browser is looking now
            fixed = ("domain", "address_range", "model_api_base", "model_id", "model_name")
            if any(answers.get(key) != self.answers.get(key) for key in fixed):
                raise Refused(409, "the settings are already in the Git server; change them in the console later")
        self.secrets.update(body.get("secrets", {}), answers)
        if "model_api_base" in given and given["model_api_base"] != self.answers.get("model_api_base"):
            for step in ("model",):
                self.results.pop(step, None)
                self.pipeline.done.discard(step)
        self.answers = answers
        self.save()

    def run(self, step, body):
        if not self.runner.running():
            self.before(step)
        self.runner.start(step, self.answers, guard.check_confirm(body, self.secrets))
        self.finish_at = None

    def state(self):
        with self.state_lock:
            return {"answers": dict(self.answers), "have_secrets": sorted(self.secrets.held()),
                    "running": self.runner.running(), "results": dict(self.results),
                    "steps": list(STEPS), "install": self.pipeline.state(), "alert": self.alert,
                    "outputs": self.outputs(),
                    # What the person confirmed for this install. A new browser needs it for the test alert.
                    "cluster": {k: self.pipeline.confirm[k] for k in ("context", "server")}
                    if self.pipeline.confirm else None,
                    "complete": self.pipeline.complete()}

    def finish(self, now):
        if self.runner.running() or self.pipeline.status in ("running", "you-dns"):
            raise Refused(409, "a command is running; stop it or wait for it")
        self.secrets.forget()
        self.finish_at = self.clock() + (0 if now else FINISH_SECONDS)

    def should_exit(self):
        now = self.clock()
        if self.runner.running() or self.pipeline.status in ("running", "you-dns"):
            return False
        if self.finish_at is not None and now >= self.finish_at:
            return True
        return now - self.touched >= IDLE_SECONDS

    def close(self):
        self.closing = True
        self.pipeline.stop()
        self.runner.shutdown()
        self.pipeline.join(5)
        with self.log.changed:
            self.log.changed.notify_all()


class Handler(BaseHTTPRequestHandler):
    server_version = "tockmox"
    sys_version = ""
    timeout = 30

    def log_message(self, *args):
        pass  # nothing about a request goes to the terminal

    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        self.answer(code, {"error": "not accepted"})

    def answer(self, status, obj, cookie=None, kind="application/json", extra=()):
        data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        for name, value in extra:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def handle_any(self):
        try:
            self.route()
        except Refused as e:
            self.answer(e.status, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as e:  # the kind only: a message could quote what was sent
            sys.stderr.write("installer page: internal error: %s\n" % type(e).__name__)
            self.answer(500, {"error": "internal error"})

    do_GET = do_POST = do_HEAD = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_any

    def read_body(self):
        if self.headers.get("Transfer-Encoding"):
            raise Refused(400, "send the body with a length")
        length = self.headers.get_all("Content-Length") or ["0"]
        if len(length) != 1 or not (length[0].isascii() and length[0].isdigit()):
            raise Refused(400, "bad length")
        if int(length[0]) > MAX_BODY:
            raise Refused(413, "too large")
        return self.rfile.read(int(length[0]))

    def route(self):
        app = self.server.app
        data = self.read_body()
        guard.check_request(self.headers, app.port)
        path = self.path
        if self.command == "GET":
            if path in app.files:
                body, kind = app.files[path]
                return self.answer(200, body, kind=kind)
            if path == "/api/hello":
                release = version(app.install_dir)
                return self.answer(200, {"version": release, "guide": guide(release)})
            if path == "/api/look":
                app.session.check_cookie(self.headers)
                return self.answer(200, app.look())
            if path == "/api/certificate":
                app.session.check_cookie(self.headers)
                return self.answer(200, app.certificate(), kind="application/x-x509-ca-cert",
                                   extra=[("Content-Disposition", 'attachment; filename="tockmox-ca.crt"')])
            if path == "/api/state":
                app.session.check_cookie(self.headers)
                return self.answer(200, app.state())
            if path == "/api/events":
                return self.events(app.session.check_cookie(self.headers))
            raise Refused(404, "not found")
        if self.command != "POST":
            raise Refused(405, "not accepted")

        if path not in ("/api/session", "/api/code"):
            app.session.check_token(self.headers)
        if self.headers.get_content_type() != "application/json":
            raise Refused(415, "send application/json")
        try:
            body = json.loads(data or b"{}")
        except (ValueError, RecursionError):
            raise Refused(400, "not JSON") from None
        if not isinstance(body, dict):
            raise Refused(400, "not a JSON object")

        if path == "/api/session":
            app.code.use(body.get("code"))
            cookie, token = app.session.new()
            app.touched = app.clock()
            with app.log.changed:
                app.log.changed.notify_all()  # ends the old tab's stream
            return self.answer(200, {"token": token}, cookie)
        if path == "/api/code":
            app.code.may_print()
            app.print_code()
            return self.answer(200, {"ok": True})

        app.touched = app.clock()
        if path == "/api/answers":
            app.set_answers(body)
            return self.answer(200, {"ok": True})
        if path.startswith("/api/run/"):
            step = path[len("/api/run/"):]
            if step not in STEPS:
                raise Refused(404, "no such step")
            app.run(step, body)
            return self.answer(202, {"ok": True})
        if path == "/api/model":
            url = body.get("url")
            if not (isinstance(url, str) and guard.ANSWERS["model_api_base"](url)):
                raise Refused(400, "use http://<IP address>:<port>/v1, the server's address on your network")
            return self.answer(200, app.probe(url))
        if path == "/api/install":
            app.install(body)
            return self.answer(202, {"ok": True})
        if path == "/api/continue":
            app.pipeline.admin_done()
            return self.answer(200, {"ok": True})
        if path == "/api/alert-password":
            return self.answer(200, {"password": app.alert_password()})
        if path == "/api/report":
            app.report()
            return self.answer(200, {"ok": True})
        if path == "/api/stop":
            waiting = app.pipeline.status in ("running", "you-dns", "you-admin")
            if waiting:
                app.pipeline.stop()
            if not app.runner.stop() and not waiting:
                raise Refused(409, "nothing is running")
            return self.answer(200, {"ok": True})
        if path == "/api/finish":
            app.finish(body.get("now") is True)
            return self.answer(200, {"ok": True})
        raise Refused(404, "not found")

    def events(self, session):
        app = self.server.app
        try:
            last = int(self.headers.get("Last-Event-ID", "0"))
        except ValueError:
            last = 0
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        beat = time.monotonic()
        while not app.closing and app.session.is_current(session):
            events = app.log.after(last)
            for event in events:
                last = event["seq"]
                self.wfile.write(("id: %d\ndata: %s\n\n" % (last, json.dumps(event))).encode())
            if events:
                self.wfile.flush()
                continue
            with app.log.changed:
                if not app.log.after(last):
                    app.log.changed.wait(1.0)
            if time.monotonic() - beat > 15:
                beat = time.monotonic()
                self.wfile.write(b": still here\n\n")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # a dropped connection; never print what was in it


def make_server(app, listen, port):
    httpd = Server((listen, port), Handler)
    httpd.app = app
    app.port = app.port or httpd.server_address[1]
    app.print_code()
    return httpd


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description="The Tockmox installer page.")
    parser.add_argument("--port", type=int, default=8787, help="the port the browser uses")
    parser.add_argument("--listen", default="127.0.0.1", help="the address to listen on (the kit: 0.0.0.0)")
    parser.add_argument("--listen-port", type=int, help="if it differs from --port")
    parser.add_argument("--work", default=".", help="the install folder")
    parser.add_argument("--install-dir", default=os.path.dirname(here))
    parser.add_argument("--secrets-dir", default="/tmp", help="where passwords are held for a command")
    parser.add_argument("--kit-host", help="set by the kit's launcher: this computer's name seen from the kit")
    args = parser.parse_args(argv)

    stop = threading.Event()
    # Handling these also means a command does not start with Ctrl-C ignored, so Stop works.
    for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, lambda *_: stop.set())
    app = App(args.work, args.install_dir, args.secrets_dir, args.port, kit_host=args.kit_host)
    httpd = make_server(app, args.listen, args.port if args.listen_port is None else args.listen_port)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        while not stop.wait(0.5) and not app.should_exit():
            pass
    finally:
        app.close()
        httpd.shutdown()
        httpd.server_close()
    app.out("The installer page has stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
