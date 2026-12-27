# SPDX-License-Identifier: Apache-2.0
"""One command at a time, and the record of what it said."""
import json
import os
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time

from guard import Refused, private_file, write_secret
from steps import STEPS, Run

STATES = ("running", "ok", "skipped", "waiting", "refused", "failed")
MAX_LINE = 1024 * 1024
MAX_MESSAGE = 8000


class EventLog:
    """Numbered events, kept in memory and in events.jsonl. Nothing unredacted comes in."""

    def __init__(self, path, redact):
        self.redact = redact
        self.changed = threading.Condition()
        self.events = []
        torn = False
        try:
            with open(path, "rb") as f:
                data = f.read()
            torn = bool(data) and not data.endswith(b"\n")
            for line in data.split(b"\n"):
                try:
                    event = json.loads(line)
                    if event["seq"] > self.seq:
                        self.events.append(event)
                except (ValueError, KeyError, TypeError):
                    continue  # a line cut off when the server stopped
        except FileNotFoundError:
            pass
        self.file = private_file(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT)
        if torn:
            os.write(self.file, b"\n")

    @property
    def seq(self):
        return self.events[-1]["seq"] if self.events else 0

    def add(self, step, state, message, part=None, next_=None):
        clean = lambda text: None if text is None else self.redact(text)[:MAX_MESSAGE]
        with self.changed:
            event = {"seq": self.seq + 1,
                     "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     "step": step, "part": clean(part), "state": state,
                     "message": clean(message), "next": clean(next_)}
            self.events.append(event)
            try:
                os.write(self.file, (json.dumps(event) + "\n").encode())
            except OSError:
                pass  # a full disk loses the note, not the run
            self.changed.notify_all()
        return event

    def after(self, seq):
        with self.changed:
            # A number from before the notes were lost: send everything.
            if seq > self.seq:
                seq = 0
            return [e for e in self.events if e["seq"] > seq]


class Runner:
    def __init__(self, work, install_dir, secrets_dir, log, secrets, on_result):
        self.work, self.install_dir, self.secrets_dir = work, install_dir, secrets_dir
        self.log, self.secrets, self.on_result = log, secrets, on_result
        self.shell = "bash"
        self.env = {}           # added to each command's environment
        self.clock = time.monotonic
        self.force_after = 30.0
        self.stopped_at = None
        self.force_site = False
        self.keep_kit = False
        self.drain_seconds = 5.0
        self.last_argv = None
        self.lock = threading.Lock()
        self.step = None
        self.process = None
        self.stopping = False
        self.closed = False
        self.done = threading.Event()
        self.done.set()

    def running(self):
        return self.step

    def wait(self, timeout=None):
        return self.done.wait(timeout)

    def start(self, name, answers, confirm):
        step = STEPS[name]
        with self.lock:
            if self.closed:
                raise Refused(409, "the installer page is stopping")
            if self.step is not None:
                raise Refused(409, "another command is running: " + self.step)
            folder = None
            try:
                held = self.secrets.held()

                def secret_file(key):
                    nonlocal folder
                    if key not in held:
                        raise Refused(409, "type this again first: " + key)
                    if folder is None:
                        folder = tempfile.mkdtemp(prefix="tockmox-ui.", dir=self.secrets_dir)
                    return write_secret(folder, key, held[key])

                run = Run(self.work, self.install_dir, dict(answers), confirm, secret_file)
                run.force_site = self.force_site
                run.keep_kit = self.keep_kit
                args = step.build(run)
                if any(self.secrets.inside(a) for a in args):
                    raise Refused(400, "a password appears inside a setting; choose another password")
            except BaseException:
                self._remove(folder)
                raise
            self.step, self.process, self.stopping, self.stopped_at = name, None, False, None
            self.done = threading.Event()
            thread = threading.Thread(target=self._run, args=(name, step, args, folder, self.done),
                                      daemon=True)
            thread.start()

    def stop(self):
        """Ctrl-C to the command and everything it started. Asked again 30 seconds later: kill it."""
        with self.lock:
            if self.step is None:
                return False
            self.stopping = True
            now = self.clock()
            if self.stopped_at is None:
                self.stopped_at = now
            self._signal(signal.SIGKILL if now - self.stopped_at >= self.force_after else signal.SIGINT)
            return True

    def shutdown(self, grace=10.0):
        with self.lock:
            self.closed = True
        if self.stop() and not self.wait(grace):
            with self.lock:
                self._signal(signal.SIGKILL)
            self.wait(grace)

    def _signal(self, number):
        if self.process is not None:
            try:
                os.killpg(self.process.pid, number)
            except (ProcessLookupError, PermissionError):
                pass

    @staticmethod
    def _remove(folder):
        if folder:
            shutil.rmtree(folder, ignore_errors=True)

    def _run(self, name, step, args, folder, done):
        state, message, next_ = "failed", "the command could not be run", None
        try:
            state, message, next_ = self._execute(name, step, [self.shell] + args)
        except OSError as e:
            message = "the command could not be run: " + (e.strerror or type(e).__name__)
        except Exception as e:  # the kind only: a message could quote a line
            message = "the installer page failed while running it: " + type(e).__name__
        finally:
            self._remove(folder)
            # The result goes out after the lock is free, so the page can start the next step.
            try:
                with self.lock:
                    self.step, self.process = None, None
                    self.log.add(name, state, message, part="result", next_=next_)
                    self.on_result(name, state, message, next_)
            finally:
                done.set()

    def _execute(self, name, step, argv):
        self.last_argv = argv
        self.log.add(name, "log", "$ " + shlex.join(argv))
        if not step.json:
            self.log.add(name, "running", "started")
        with self.lock:
            process = subprocess.Popen(argv, cwd=self.work, stdin=subprocess.DEVNULL, env=dict(os.environ, **self.env),
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       bufsize=0, start_new_session=True)
            self.process = process
            if self.stopping:
                self._signal(signal.SIGINT)
        result = []
        readers = [threading.Thread(target=self._read, args=(pipe, name, step.json and out, result), daemon=True)
                   for pipe, out in ((process.stdout, True), (process.stderr, False))]
        for reader in readers:
            reader.start()
        code = process.wait()
        end = time.monotonic() + self.drain_seconds
        for reader in readers:
            reader.join(max(0.0, end - time.monotonic()))
        if any(r.is_alive() for r in readers):
            # Something the command left behind still holds its output open.
            with self.lock:
                self._signal(signal.SIGKILL)
            for reader in readers:
                reader.join(2.0)
        return self._outcome(step, code, result[-1] if result else None)

    def _outcome(self, step, code, result):
        if self.stopping and code != 0:
            return "failed", "stopped", None
        if not step.json:
            if code == 0:
                return "ok", "done", None
            return "failed", "the command failed (exit %d)" % code, None
        if result is None:
            return "failed", "the command ended without a result (exit %d)" % code, None
        state = result["state"]
        wanted = {"ok": 0, "skipped": 0, "waiting": 75}.get(state)
        if state == "running" or (wanted is not None and code != wanted):
            return "failed", "the command said %s but ended with exit %d" % (state, code), None
        return state, result["message"], result["next"]

    def _read(self, pipe, name, as_json, result):
        buffer, too_long = b"", False
        with pipe:
            while True:
                chunk = pipe.read(65536)
                if not chunk:
                    break
                *lines, buffer = (buffer + chunk).split(b"\n")
                for line in lines:
                    if too_long:
                        too_long = False
                    else:
                        self._line(line, name, as_json, result)
                if len(buffer) > MAX_LINE:
                    # Cutting it could cut a password in two, so none of it is shown.
                    if not too_long:
                        self.log.add(name, "log", "(a very long line was left out)")
                    buffer, too_long = b"", True
        if buffer and not too_long:
            self._line(buffer, name, as_json, result)

    def _line(self, raw, name, as_json, result):
        if len(raw) > MAX_LINE:
            self.log.add(name, "log", "(a very long line was left out)")
            return
        text = raw.decode("utf-8", "replace").rstrip("\r")
        if as_json:
            try:
                line = json.loads(text)
                if (line["v"] == 1 and line["state"] in STATES and isinstance(line["step"], str)
                        and isinstance(line["message"], str)
                        and (line["next"] is None or isinstance(line["next"], str))):
                    if line["step"] == "result":
                        result.append(line)  # sent when the command has ended
                    else:
                        self.log.add(name, line["state"], line["message"], part=line["step"],
                                     next_=line["next"])
                    return
            except (ValueError, KeyError, TypeError, RecursionError):
                pass
        self.log.add(name, "log", text)
