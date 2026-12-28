#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A small password manager client for the app test: it signs in, makes a made-up entry, and decrypts it again.

    vault.py act MARKER                through the identity provider; makes the account if there is none
    vault.py find MARKER               the same way, reading only
    vault.py restored NAMESPACE MARKER in a restored copy, with e-mail and master password, and the attachment too

Everything is encrypted and decrypted here, as the browser does it, so a yes means that the entry really opens
with the master password. Exit 0 yes or done, 1 no or failed. No key and no password is printed.
The test user and the vault are made up, so handing keys to openssl on its command line is fine here.
"""
import base64
import hashlib
import hmac
import importlib.util
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

SPEC = importlib.util.spec_from_file_location("app_test_sign_in", os.path.join(os.environ["APPTEST_LIB"], "sign_in.py"))
shared = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(shared)

EMAIL = os.environ["APPTEST_USER"] + "@example.com"
MASTER = ("made-up-master-password-" + os.environ["APPTEST_RUN"]).encode()
ROUNDS = 600000
DEVICE = {"deviceType": "9", "deviceName": "app-test", "deviceIdentifier": "0a0a0a0a-0a0a-4a0a-8a0a-" + (os.environ["APPTEST_RUN"] * 2)[:12]}
WHO = {"Bitwarden-Client-Name": "web", "Bitwarden-Client-Version": "2026.11.0", "Device-Type": "9"}


class No(Exception):
    pass


def openssl(*args, data=b""):
    done = subprocess.run(["openssl", *args], input=data, capture_output=True)
    if done.returncode:
        raise No("openssl %s failed" % args[0])
    return done.stdout


def b64(data):
    return base64.b64encode(data).decode()


class Key:
    """Encrypts and decrypts the way the clients do: AES-256-CBC, then HMAC-SHA256."""

    def __init__(self, raw):
        self.enc, self.mac = raw[:32], raw[32:]

    def raw_seal(self, data):
        iv = secrets.token_bytes(16)
        sealed = openssl("enc", "-aes-256-cbc", "-K", self.enc.hex(), "-iv", iv.hex(), data=data)
        return iv, sealed, hmac.new(self.mac, iv + sealed, "sha256").digest()

    def seal(self, data):
        return "2." + "|".join(b64(part) for part in self.raw_seal(data))

    def raw_open(self, iv, sealed, mac):
        if not hmac.compare_digest(mac, hmac.new(self.mac, iv + sealed, "sha256").digest()):
            raise No("this key does not open it")
        return openssl("enc", "-d", "-aes-256-cbc", "-K", self.enc.hex(), "-iv", iv.hex(), data=sealed)

    def open(self, text):
        if not str(text).startswith("2."):
            raise No("not in the expected format")
        return self.raw_open(*(base64.b64decode(part) for part in text[2:].split("|")))


def master():
    """The key that opens the vault, and the hash that the server sees."""
    key = hashlib.pbkdf2_hmac("sha256", MASTER, EMAIL.lower().encode(), ROUNDS, 32)
    stretched = b"".join(hmac.new(key, name + b"\x01", "sha256").digest() for name in (b"enc", b"mac"))
    return Key(stretched), b64(hashlib.pbkdf2_hmac("sha256", key, MASTER, 1, 32))


class Server:
    def __init__(self, base):
        self.base = base
        self.token = None
        context = ssl.create_default_context(cafile=os.environ.get("APPTEST_CA") or None)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                  urllib.request.HTTPSHandler(context=context))

    def call(self, path, body=None, form=None, raw=None, kind=None, full=False):
        """(status, bytes). An HTTP error is an answer, not an exception."""
        headers = dict(WHO)
        if self.token and not full:
            headers["Authorization"] = "Bearer " + self.token
        data = raw
        if body is not None:
            data, kind = json.dumps(body).encode(), "application/json"
        if form is not None:
            data, kind = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
        if kind:
            headers["Content-Type"] = kind
        request = urllib.request.Request(path if full else self.base + path, data=data, headers=headers)
        try:
            with self.opener.open(request, timeout=60) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as err:
            return err.code, err.read()
        except OSError as err:
            raise No("%s could not be reached: %s" % (path.split("?")[0], getattr(err, "reason", err)))

    def ask(self, path, **what):
        code, text = self.call(path, **what)
        if code != 200:
            found = re.search(rb'"message":"([^"]{1,200})', text, re.I)
            raise No("%s answered %d%s" % (path.split("?")[0], code, ": " + found.group(1).decode() if found else ""))
        return json.loads(text) if text.strip() else {}

    # ------------------------------------------------------------ signing in

    def through_provider(self):
        domain = os.environ["APPTEST_DOMAIN"]
        if os.environ.get("APPTEST_INGRESS_IP"):
            shared.pin(domain, os.environ["APPTEST_INGRESS_IP"])
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        back = self.base + "/sso-connector.html"
        start = self.base + "/identity/connect/authorize?" + urllib.parse.urlencode({
            "client_id": "web", "redirect_uri": back, "response_type": "code", "scope": "api offline_access",
            "state": secrets.token_urlsafe(24), "code_challenge": challenge, "code_challenge_method": "S256"})
        os.environ["no_proxy"] = domain.split(":")[0]
        browser = shared.Browser(domain, os.path.join(os.environ["APPTEST_TMP"], "cookies.txt"))
        end = browser.sign_in(start, os.environ["APPTEST_USER"], os.environ["APPTEST_PASSWORD"])
        code = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(end).query)).get("code")
        if not code:
            raise No("the sign-in came back without a code, at %s" % shared.bare(end))
        return self.signed_in({"grant_type": "authorization_code", "client_id": "web", "scope": "api offline_access",
                               "code": code, "code_verifier": verifier, "redirect_uri": back})

    def with_password(self):
        return self.signed_in({"grant_type": "password", "client_id": "web", "scope": "api offline_access",
                               "username": EMAIL, "password": master()[1]})

    def signed_in(self, form):
        answer = self.ask("/identity/connect/token", form={**form, **DEVICE})
        self.token = answer["access_token"]
        return answer

    def make_account(self):
        """What the browser does when a new person chooses a master password."""
        opener, proof = master()
        user = secrets.token_bytes(64)
        pem = openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
        private = openssl("pkcs8", "-topk8", "-nocrypt", "-outform", "DER", data=pem)
        public = openssl("pkey", "-pubout", "-outform", "DER", data=pem)
        self.ask("/api/accounts/set-password", body={
            "masterPasswordHash": proof, "key": opener.seal(user), "masterPasswordHint": None,
            "kdf": 0, "kdfIterations": ROUNDS, "orgIdentifier": None,
            "keys": {"publicKey": b64(public), "encryptedPrivateKey": Key(user).seal(private)}})
        return user

    # ------------------------------------------------------------ the vault

    def entries(self, user):
        """(decrypted name, entry) for every entry that this key opens."""
        for entry in self.ask("/api/sync?excludeDomains=true").get("ciphers", []):
            if entry.get("name") and not entry.get("organizationId"):
                yield user.open(entry["name"]).decode(), entry

    def add(self, user, marker):
        made = self.ask("/api/ciphers", body={
            "type": 1, "name": user.seal(marker.encode()), "notes": None, "favorite": False, "reprompt": 0,
            "login": {"username": user.seal(b"nobody"), "password": user.seal(b"made-up"), "uris": None, "totp": None}})
        # An attachment has a key of its own, sealed with the user's key.
        own = secrets.token_bytes(64)
        iv, sealed, mac = Key(own).raw_seal(marker.encode())
        blob = b"\x02" + iv + mac + sealed
        name = user.seal(b"note.txt")
        place = self.ask("/api/ciphers/%s/attachment/v2" % made["id"],
                         body={"key": user.seal(own), "fileName": name, "fileSize": len(blob)})
        edge = "app-test-" + secrets.token_hex(8)
        raw = ("--%s\r\nContent-Disposition: form-data; name=\"data\"; filename=\"%s\"\r\n"
               "Content-Type: application/octet-stream\r\n\r\n" % (edge, name)).encode() + blob \
            + ("\r\n--%s--\r\n" % edge).encode()
        code, _ = self.call("/api/ciphers/%s/attachment/%s" % (made["id"], place["attachmentId"]), raw=raw,
                            kind="multipart/form-data; boundary=" + edge)
        if code != 200:
            raise No("the attachment was refused with %d" % code)
        return made["id"]

    def attachment_opens(self, user, entry, marker):
        for one in entry.get("attachments") or []:
            own = Key(user.open(one["key"]))
            # The server signs a short-lived address with its own key, which the restore has to bring back too.
            path = urllib.parse.urlsplit(self.ask("/api/ciphers/%s/attachment/%s" % (entry["id"], one["id"]))["url"])
            code, blob = self.call("%s?%s" % (path.path, path.query))
            if code != 200:
                raise No("the attachment answered %d" % code)
            return own.raw_open(blob[1:17], blob[49:], blob[17:49]) == marker.encode()
        raise No("the entry has no attachment")


def user_key(answer):
    if not answer.get("Key"):
        raise No("this account has no vault key yet")
    return Key(master()[0].open(answer["Key"]))


def doors(server):
    """What has to be shut. Returns what is open."""
    found = []
    code, text = server.call("/admin")
    if code == 200 and b"token" in text.lower():
        found.append("the admin page is on")
    for path in ("/identity/accounts/register/send-verification-email", "/api/accounts/register"):
        code, _ = server.call(path, body={"email": "stranger@example.com", "name": "x", "receiveMarketingEmails": False})
        if code < 400:
            found.append("a stranger can sign up (%s)" % path)
    code, _ = server.call("/identity/connect/token", form={
        "grant_type": "password", "client_id": "web", "scope": "api offline_access", "username": EMAIL,
        "password": master()[1], **DEVICE})
    if code == 200:
        found.append("a master password alone signs in")
    return found


def public():
    return Server("%s://vaultwarden.%s" % (os.environ["APPTEST_SCHEME"], os.environ["APPTEST_DOMAIN"]))


def act(marker):
    server = public()
    answer = server.through_provider()
    if answer.get("Key"):
        user = user_key(answer)
    else:
        user = Key(server.make_account())
        print("the account is made")
    made = server.add(user, marker)
    with open(os.path.join(os.environ["APPTEST_TMP"], "entry-" + marker), "w") as fh:
        fh.write(made)
    server.token = None
    found = doors(server)
    if found:
        raise No("; ".join(found))
    print("one entry with an attachment is made. No admin page, no sign-up, no sign-in past the identity provider")
    return True


def find(marker):
    server = public()
    user = user_key(server.through_provider())
    return any(name == marker for name, _ in server.entries(user))


def restored(namespace, marker):
    forward = subprocess.Popen(["kubectl", "--context", os.environ["KUBE_CONTEXT"], "-n", namespace, "port-forward",
                                "deployment/vaultwarden", ":8080"], stdout=subprocess.PIPE, text=True)
    try:
        port = re.search(r"127\.0\.0\.1:(\d+)", forward.stdout.readline())
        if not port:
            raise No("no way into the copy")
        server = Server("http://127.0.0.1:" + port.group(1))
        user = user_key(server.with_password())
        for name, entry in server.entries(user):
            if name == marker:
                return server.attachment_opens(user, entry, marker)
        return False
    finally:
        forward.kill()
        forward.wait()


if __name__ == "__main__":
    calls = {"act": (act, 1), "find": (find, 1), "restored": (restored, 2)}
    if len(sys.argv) < 2 or sys.argv[1] not in calls or len(sys.argv) - 2 != calls[sys.argv[1]][1]:
        sys.exit(2)
    try:
        sys.exit(0 if calls[sys.argv[1]][0](*sys.argv[2:]) else 1)
    except (No, shared.No) as why:
        print("vault: %s" % why, file=sys.stderr)
        sys.exit(4)      # not a plain no: something went wrong
