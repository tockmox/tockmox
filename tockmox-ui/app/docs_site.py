# SPDX-License-Identifier: Apache-2.0
"""Has this site published its own documentation?

tools/publish-docs.sh leaves a small marker beside the pages it uploads. Until it has run, the documentation host shows
one placeholder page and every other address there is a 404, so the console's documentation links go to the public
repository instead. The marker is read from the server, never from the browser, with a short time limit, and the answer
is kept: five minutes for yes, one for no. No answer reads as no. Nothing outside the site is contacted."""
from __future__ import annotations

import threading
import time

import httpx

MARKER = ".tockmox-docs-version"          # tools/publish-docs.sh writes it: {"ref", "commit", "tree_sha256"}


class DocsSite:
    def __init__(self, url: str, transport: httpx.BaseTransport | None = None, timeout_s: float = 1.5,
                 keep_yes_s: float = 300, keep_no_s: float = 60, clock=time.monotonic):
        self.url, self.transport, self.timeout_s, self.clock = url.rstrip("/"), transport, timeout_s, clock
        self.keep = {True: keep_yes_s, False: keep_no_s}
        self._answer, self._until = False, None
        self._lock = threading.Lock()

    def published(self, look: bool = True) -> bool:
        """look=False answers from the last look only: a visitor who is not signed in starts no request."""
        if not self.url:
            return False
        if look and self._stale() and self._lock.acquire(blocking=False):      # one reader; the others keep the last answer
            try:
                self._answer = self._read()
                self._until = self.clock() + self.keep[self._answer]
            finally:
                self._lock.release()
        return self._answer

    def _stale(self) -> bool:
        return self._until is None or self.clock() >= self._until

    def _read(self) -> bool:
        try:
            with httpx.Client(timeout=self.timeout_s, transport=self.transport, follow_redirects=False) as c:
                r = c.get(f"{self.url}/{MARKER}")
            return r.status_code == 200 and bool(r.json().get("ref"))
        except Exception:  # noqa: BLE001 - no answer is "not published": the public repository is the safe link
            return False
