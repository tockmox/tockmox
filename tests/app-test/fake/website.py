#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A stand-in for two websites on one port: Authentik's sign-in (auth.*) and the notes app (notes.*).

It listens on 127.0.0.1 and writes its port to the file named by its one argument.
The questions and answers of the sign-in imitate Authentik's flow executor. They have not been compared with a
running Authentik.
"""
import http.cookies
import http.server
import json
import os
import secrets
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from state import state  # noqa: E402

ASKED = {}
CODES = {}


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def reply(self, code, text="", kind="text/html", **headers):
        self.send_response(code)
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(text.encode())))
        self.end_headers()
        self.wfile.write(text.encode())

    def cookie(self, name):
        jar = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return jar[name].value if name in jar else ""

    def handle_one(self, body):
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        host = self.headers["Host"]
        if host.startswith("auth."):
            return self.authentik(url, query, host, body)
        return self.notes(url, query, host, body)

    def authentik(self, url, query, host, body):
        sid = self.cookie("authentik_session")
        if url.path == "/authorize":
            user = ASKED.get(sid, {}).get("in")
            if not user:
                sid = secrets.token_hex(8)
                ASKED[sid] = {"at": "ak-stage-identification"}
                to = "/if/flow/signin/?" + urllib.parse.urlencode({"next": self.path})
                return self.reply(302, Location=to, Set_Cookie="authentik_session=%s; Path=/; HttpOnly" % sid)
            code = secrets.token_hex(8)
            CODES[code] = user
            with state() as world:
                world["let_in"].append(user)
            return self.reply(302, Location=query["redirect_uri"] + "?code=" + code)
        if url.path == "/if/flow/signin/":
            return self.reply(200, "<html>a program asks the questions</html>", Set_Cookie="authentik_csrf=c1; Path=/")
        if url.path == "/api/v3/flows/executor/signin/":
            me = ASKED[sid]
            if body is not None:
                said = json.loads(body)
                if self.headers.get("X-authentik-CSRF") != "c1" or said["component"] != me["at"]:
                    return self.reply(403)
                if me["at"] == "ak-stage-identification":
                    me.update(user=said["uid_field"], at="ak-stage-password")
                else:
                    with state() as world:
                        right = world["users"].get(me["user"])
                    if not right or said["password"] != right:
                        wrong = {"component": me["at"], "response_errors": {"password": [{"string": "no"}]}}
                        return self.reply(200, json.dumps(wrong), "application/json")
                    me.update({"in": me["user"], "at": "xak-flow-redirect"})
                return self.reply(302, Location=self.path)
            asks = {"component": me["at"], "password_fields": False}
            if me["at"] == "xak-flow-redirect":
                asks["to"] = dict(urllib.parse.parse_qsl(query["query"]))["next"]
            return self.reply(200, json.dumps(asks), "application/json")
        return self.reply(404)

    def notes(self, url, query, host, body):
        if url.path == "/login" and body is None:
            return self.reply(200, '<form method="post"><input type="hidden" name="csrf" value="f1">'
                                   '<button>Continue</button></form>')
        if url.path == "/login":
            if body != "csrf=f1":
                return self.reply(403)
            back = {"redirect_uri": "http://%s/callback" % host}
            to = "http://auth.%s/authorize?%s" % (host.split(".", 1)[1], urllib.parse.urlencode(back))
            return self.reply(302, Location=to)
        with state() as world:
            if url.path in ("/callback", "/local"):
                # /local is the app's own door, past the identity provider. A broken app in the tests uses it.
                user = CODES.pop(query.get("code", ""), None) if url.path == "/callback" else "local"
                if not user:
                    return self.reply(403)
                sid = secrets.token_hex(8)
                world["sessions"][sid] = user
                return self.reply(302, Location="/", Set_Cookie="notes=%s; Path=/; HttpOnly" % sid)
            if url.path == "/":
                return self.reply(200, "notes")
            if self.cookie("notes") not in world["sessions"]:
                return self.reply(401)
            rows = world["rows"].setdefault("notes/notes-db", [])
            if body is not None:
                rows.append(dict(urllib.parse.parse_qsl(body))["title"])
                return self.reply(201)
            return self.reply(200, json.dumps(rows), "application/json")

    def do_GET(self):
        self.handle_one(None)

    def do_POST(self):
        self.handle_one(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    with open(sys.argv[1] + ".new", "w") as fh:
        fh.write(str(server.server_port))
    os.replace(sys.argv[1] + ".new", sys.argv[1])
    server.serve_forever()
