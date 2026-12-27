# SPDX-License-Identifier: Apache-2.0
"""The chat pod for step-share-models-tests.sh: a small server that answers as Open WebUI 0.14.3's
model routes read, and the script run against it. world.json's "chat" is its state."""
import json, os, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def run(fake, world, args, script):
    chat = world["chat"]
    saved, presets = chat.setdefault("saved", {}), chat.setdefault("presets", {})
    if args[:1] == ["grant"]:  # models that turn up while the person is deciding
        chat["models"] = chat.get("models", []) + chat.get("appears", [])

    def listing():
        out = [{"id": "arena-model", "arena": True}]
        for m in chat.get("models", []):
            entry = {"id": m, "info": {"meta": {}}}
            if m in saved:
                entry["info"] = {"id": m, "access_grants": saved[m]}
            short = m.split(":")[0]
            if m.endswith(":latest") and short in saved:
                entry["info"] = {"id": short}
            out.append(entry)
        if chat.get("own"):
            out.append({"id": chat["own"], "owner_id": "admin"})
        for m, grants in presets.items():
            if m not in chat.get("models", []):
                out.append({"id": m, "info": {"id": m, "base_model_id": "a", "access_grants": grants}})
        return {"data": out}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def reply(self, body, code=200):
            data = json.dumps(body).encode()
            self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            u = urlparse(self.path)
            if self.headers.get("Authorization") != "Bearer t": return self.reply({}, 401)
            if u.path == "/api/models": return self.reply(listing())
            if u.path == "/api/v1/models/model":
                i = parse_qs(u.query)["id"][0]
                if chat.get("lookup_fails"): return self.reply({}, 500)
                return self.reply({"id": i}) if i in saved or i in presets else self.reply({}, 404)
            self.reply({}, 404)

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/v1/auths/signin":
                return self.reply({}, 400) if chat.get("bad_password") else self.reply({"token": "t"})
            if self.path == "/api/v1/models/model/access/update":
                with open(fake + "/writes", "a") as fh:
                    fh.write(body["id"] + "\n")
                (presets if body["id"] in presets else saved)[body["id"]] = body["access_grants"]
                with open(fake + "/world.json", "w") as fh:
                    json.dump(world, fh)
                return self.reply({"id": body["id"]})
            self.reply({}, 404)

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = {"PATH": os.environ["PATH"], "TOCKMOX_CHAT_URL": "http://127.0.0.1:%d" % server.server_address[1]}
    if not chat.get("no_password"):
        env.update(WEBUI_ADMIN_EMAIL="a@b.invalid", WEBUI_ADMIN_PASSWORD="MARKER_PASSWORD")
    done = subprocess.run([sys.executable, "-I", "-"] + args, input=script, text=True, env=env)
    server.shutdown()
    sys.exit(done.returncode)
