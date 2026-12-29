# SPDX-License-Identifier: Apache-2.0
"""The whole install, step by step, in the server: the browser may close and it goes on.

It runs only the steps in steps.py, with the cluster the person confirmed when they pressed
Install. That confirmation is held in memory, never written, and gone when the server stops.
"""
import os
import threading

from guard import Refused

# What the page shows, and the commands behind each line.
ITEMS = [
    ("argocd", "Argo CD", ("argocd",)),
    ("settings", "Your settings", ("site", "model", "nodes")),
    ("secrets", "The credential store, and your passwords and keys, encrypted for this cluster", ("secrets",)),
    ("publish", "The Git server, with your settings in it, and your recovery file", ("publish",)),
    ("platform", "The platform: network, certificates, storage", ("apply",)),
    ("dns", "Your DNS record", ("dns",)),
    ("admin", "The certificate and the administrator", ()),
    ("ready", "Everything else: sign-in, chat, monitoring, automation", ("ready",)),
    ("signin", "Sign-in for the Git server", ("signin",)),
    ("share", "Your model, for everyone", ("share-models",)),
]
# These only change files in the install folder. Done once, a rerun would be refused or lose them.
LOCAL = ("site", "model", "nodes")
# Exit 75 means "not yet": these are run again after a pause.
AGAIN = ("apply", "dns", "ready", "share-models", "argocd")


class Pipeline:
    def __init__(self, app, pause=10.0):
        self.app = app
        self.pause = pause
        self.lock = threading.Lock()
        self.status = "idle"   # idle, running, you-dns, you-admin, failed, stopped, done
        self.current = None
        self.message = ""
        self.next = None
        self.confirm = {}
        self.done = set()      # steps done since this server started
        self.admin = False
        self.wake = threading.Event()
        self.stopping = False
        self.thread = None

    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, confirm):
        with self.lock:
            if self.active() or self.app.runner.running():
                raise Refused(409, "the install is already running")
            self.confirm = dict(confirm)
            self.stopping = False
            self.status, self.message, self.next = "running", "", None
            self.wake.clear()
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def stop(self):
        self.stopping = True
        self.wake.set()

    def admin_done(self):
        if self.status != "you-admin":
            raise Refused(409, "the install is not waiting for the administrator")
        self.admin = True
        self.wake.set()

    def join(self, timeout=None):
        if self.thread is not None:
            self.thread.join(timeout)

    def applies(self, step):
        """Some steps have nothing to do: no model was named, or the site has no sign-in."""
        if step in ("model", "share-models"):
            return "model_id" in self.app.answers
        if step == "signin":
            return os.path.isfile(os.path.join(self.app.work, "tockmox-site", "bootstrap", "applications",
                                               "tockmox-identity.yaml"))
        return True

    def complete(self):
        """Every step that applies has worked, in this run of the server or an earlier one."""
        return all(self.app.results.get(step, {}).get("state") in ("ok", "skipped")
                   for _, _, steps in ITEMS for step in steps if self.applies(step))

    # -- what the page shows
    def items(self):
        rows = []
        for ident, title, steps in ITEMS:
            # A row with nothing to do is left out, once that is known.
            if ident == "share" and not self.applies("share-models"):
                continue
            if ident == "signin" and "site" in self.app.results and not self.applies("signin"):
                continue
            if ident == "admin":
                done = self.admin
            else:
                known = [s for s in steps if self.applies(s)]   # none yet: that is not done
                done = bool(known) and all(s in self.done for s in known)
            state = "done" if done else "next"
            if ident == self.current and not done:
                state = {"failed": "stopped", "stopped": "stopped", "you-dns": "you",
                         "you-admin": "you"}.get(self.status, "working" if self.status == "running" else "next")
            rows.append({"id": ident, "title": title, "state": state})
        return rows

    def state(self):
        return {"status": self.status, "current": self.current, "message": self.message, "next": self.next,
                "items": self.items()}

    # -- the run
    def _steps(self):
        for ident, _, steps in ITEMS:
            if ident == "admin":
                yield ident, None
            for step in steps:
                if not self.applies(step):
                    continue
                yield ident, step

    def _halt(self, status, message="", next_=None):
        self.status, self.message, self.next = status, message, next_

    def _run(self):
        try:
            for ident, step in self._steps():
                if self.stopping:
                    return self._halt("stopped", "stopped")
                self.current = ident
                if step is None:
                    if not self._wait_for_admin():
                        return self._halt("stopped", "stopped")
                    continue
                if step in self.done:
                    continue
                if step in LOCAL and self.app.results.get(step, {}).get("state") in ("ok", "skipped"):
                    self.done.add(step)
                    continue
                if not self._step(step):
                    return None
            self.current = None
            self._halt("done")
        except Exception as e:  # the kind only: a message could quote a secret
            self._halt("failed", "the installer page failed: " + type(e).__name__)
        return None

    def _wait_for_admin(self):
        if self.admin:
            return True
        self.wake.clear()
        self._halt("you-admin")
        while not self.admin and not self.stopping:
            self.wake.wait(1.0)
            self.wake.clear()
        self.status = "running"
        return not self.stopping

    def _step(self, step):
        while True:
            try:
                self.app.before(step)
                self.app.runner.start(step, self.app.answers, self.confirm)
            except Refused as e:
                self._halt("failed", str(e))
                return False
            except OSError as e:
                self._halt("failed", "a file could not be written: " + (e.strerror or type(e).__name__))
                return False
            self.app.runner.wait()
            result = self.app.results.get(step, {})
            state = result.get("state")
            if self.stopping:
                self._halt("stopped", "stopped")
                return False
            if state in ("ok", "skipped"):
                self.done.add(step)
                self._halt("running")
                return True
            if state != "waiting" or step not in AGAIN:
                self._halt("failed", result.get("message", ""), result.get("next"))
                return False
            self._halt("you-dns" if step == "dns" else "running", result.get("message", ""), result.get("next"))
            self.wake.wait(self.pause)
            self.wake.clear()
            if self.stopping:
                self._halt("stopped", "stopped")
                return False
