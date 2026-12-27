# SPDX-License-Identifier: Apache-2.0
"""The safety rules of the installer page, in one place to read and test."""
import hmac
import json
import os
import re
import secrets as tokens
import threading


class Refused(Exception):
    """A request that is not carried out. The message never repeats a secret."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- files
def private_file(path, flags):
    """A file only the owner can read. A link is not followed."""
    fd = os.open(path, flags | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)
    return fd


def write_secret(folder, name, value):
    path = os.path.join(folder, name)
    fd = private_file(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(value + "\n")
    return path


def recovery_dir(work, site):
    """WORK/backup, a real folder: not a link to the site or to anywhere else."""
    folder = os.path.join(os.path.realpath(work), "backup")
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    if os.path.realpath(folder) != folder or not os.path.isdir(folder):
        raise Refused(409, "backup in your install folder must be an ordinary folder, not a link or a file")
    return folder


def recovery_file(folder, site, name):
    path = os.path.join(folder, name)
    real, site = os.path.realpath(path), os.path.realpath(site)
    if os.path.islink(path) or real == site or real.startswith(site + os.sep):
        raise Refused(409, "a recovery file must be an ordinary file outside the site folder: " + name)
    return path


# ---------------------------------------------------------------- secrets
SECRET_NAMES = ("passphrase", "ntfy_password")


class Secrets:
    """The passwords, in memory only. Every value ever held stays hidden."""

    def __init__(self):
        self.lock = threading.Lock()
        self.current = {}
        self.ever = set()

    def held(self):
        with self.lock:
            return dict(self.current)

    def inside(self, text):
        with self.lock:
            return any(value in text for value in self.ever)

    def redact(self, text):
        with self.lock:
            forms = set()
            for value in self.ever:
                forms.update((value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1]))
        # Longest first, so a value inside another does not leave the rest showing.
        for form in sorted(forms, key=len, reverse=True):
            text = text.replace(form, "***")
        return text

    def update(self, given, answers):
        if not isinstance(given, dict) or set(given) - set(SECRET_NAMES):
            raise Refused(400, "unknown secret")
        for name, value in given.items():
            least = 16 if name == "passphrase" else 8
            if not (isinstance(value, str) and least <= len(value) <= 256 and value.isprintable()):
                raise Refused(400, "%s must be %d to 256 printable characters on one line" % (name, least))
        with self.lock:
            values = self.ever | set(given.values())
            if any(secret in answer for secret in values for answer in answers.values()):
                raise Refused(400, "a password appears inside a setting; check what was typed where")
            self.current.update(given)
            self.ever = values

    def forget(self):
        """Drop the passwords a command could be given. They stay hidden in output."""
        with self.lock:
            self.current = {}


# ---------------------------------------------------------------- values
# Matched whole, and none can start with "-", so a value is never read as an option.
CONTEXT = r"[A-Za-z0-9][A-Za-z0-9._@:/+-]{0,252}"
PLAIN = r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}"
# The same shape add-model accepts: an address, with no name, password or query.
API_BASE = r"https?://([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})(:[0-9]{1,5})?(/[A-Za-z0-9._/-]*)?"
SERVER = r"https?://(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]+)(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?"
ADOPT = r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?/[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?"


def _matches(pattern):
    return lambda value: re.fullmatch(pattern, value) is not None


def _api_base(value):
    found = re.fullmatch(API_BASE, value)
    if not found:
        return False
    a, b, c, d = (int(part) for part in found.groups()[:4])
    return max(a, b, c, d) <= 255 and a not in (0, 127) and (a, b) != (169, 254)


ANSWERS = {
    "context": _matches(CONTEXT),
    "sealing_mode": lambda value: value in ("new", "reuse"),
    "model_name": _matches(PLAIN),
    "model_id": _matches(PLAIN),
    "model_api_base": _api_base,
    "domain": _matches(r"(?=.{3,253}\Z)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"),
    "address_range": _matches(r"([0-9]{1,3}\.){3}[0-9]{1,3}-([0-9]{1,3}\.){3}[0-9]{1,3}"),
    "timezone": _matches(r"[A-Za-z][A-Za-z0-9_+-]{0,30}(/[A-Za-z0-9_+-]{1,30}){0,2}"),
}


def check_answers(given):
    """The answers that are set, checked. None means "take it away" and is left out."""
    if not isinstance(given, dict) or set(given) - set(ANSWERS):
        raise Refused(400, "unknown answer")
    for key, value in given.items():
        if value is not None and not (isinstance(value, str) and ANSWERS[key](value)):
            raise Refused(400, "that is not a valid " + key)
    return {key: value for key, value in given.items() if value is not None}


def check_confirm(body, secrets):
    checks = {"context": CONTEXT, "server": SERVER, "adopt": ADOPT}
    if set(body) - set(checks):
        raise Refused(400, "only context, server and adopt are accepted here")
    for key, value in body.items():
        if value == "":
            continue  # not confirmed
        if not (isinstance(value, str) and re.fullmatch(checks[key], value)) or secrets.inside(value):
            raise Refused(400, "that is not a valid " + key)
    return dict(body)


# ---------------------------------------------------------------- requests
def check_request(headers, port):
    """Host must be this computer's own name for the page, and Origin must match it."""
    hosts = headers.get_all("Host") or []
    if len(hosts) != 1 or hosts[0] not in ("127.0.0.1:%d" % port, "localhost:%d" % port):
        raise Refused(403, "open the page as http://127.0.0.1:%d/" % port)
    origins = headers.get_all("Origin") or []
    if origins and origins != ["http://" + hosts[0]]:
        raise Refused(403, "another site may not use this page")


ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0, O, 1, I or L
CODE_SECONDS = 10 * 60
CODE_TRIES = 5
PRINT_SECONDS = 60


def _same(a, b):
    return hmac.compare_digest(a.encode("utf-8", "replace"), b.encode("utf-8", "replace"))


class SessionCode:
    """Eight characters, ten minutes, five tries, used once."""

    def __init__(self, clock):
        self.clock = clock
        self.lock = threading.Lock()
        self.value, self.until, self.tries, self.printed = None, 0, 0, None

    def may_print(self):
        with self.lock:
            now = self.clock()
            if self.printed is not None and now - self.printed < PRINT_SECONDS:
                raise Refused(429, "a code was printed less than a minute ago; look in the terminal")
            self.printed = now

    def issue(self):
        """The code to print. A code still good is printed again, with the tries it has left."""
        with self.lock:
            now = self.clock()
            if self.value is None or now > self.until or self.tries <= 0:
                self.value = "".join(tokens.choice(ALPHABET) for _ in range(8))
                self.until, self.tries = now + CODE_SECONDS, CODE_TRIES
            if self.printed is None:
                self.printed = now
            return self.value[:4] + "-" + self.value[4:]

    def use(self, given):
        with self.lock:
            if self.value is None or self.clock() > self.until or self.tries <= 0:
                raise Refused(403, "that code is used up or too old; ask for a new one")
            self.tries -= 1
            if not (isinstance(given, str) and _same(given.upper().replace("-", "").strip(), self.value)):
                raise Refused(403, "that is not the code")
            self.value = None


class Session:
    """One tab in control. The cookie only reads; a change also needs the token."""

    COOKIE = "tockmox_session"

    def __init__(self):
        self.lock = threading.Lock()
        self.cookie = None
        self.token = None

    def new(self):
        with self.lock:
            self.cookie, self.token = tokens.token_urlsafe(32), tokens.token_urlsafe(32)
            return "%s=%s; HttpOnly; SameSite=Strict; Path=/" % (self.COOKIE, self.cookie), self.token

    def is_current(self, cookie):
        current = self.cookie
        return current is not None and _same(cookie, current)

    def check_cookie(self, headers):
        # Read by hand: other programs on this computer add cookies this page also receives.
        for header in headers.get_all("Cookie") or []:
            for part in header.split(";"):
                name, _, value = part.strip().partition("=")
                if name == self.COOKIE and self.is_current(value):
                    return value
        raise Refused(401, "type the code from the terminal")

    def check_token(self, headers):
        self.check_cookie(headers)
        given = headers.get("X-Tockmox-Token", "")
        if self.token is None or not _same(given, self.token):
            raise Refused(401, "this tab can only watch; ask for a new code")
