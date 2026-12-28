# SPDX-License-Identifier: Apache-2.0
"""Tests of the oMLX request guard (roles/engine_omlx/files/tockmox_omlx_guard.py).

The guard is an ASGI application in front of omlx.server:app. Here it stands in front of a stand-in application
that records what reaches it. Nothing here needs oMLX; whether the pinned release behaves as the guard expects
is proven only by running it.

    python3 -m unittest discover -s ai-node/tests/unit -v
"""
import asyncio
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
AI = os.path.dirname(os.path.dirname(HERE))
GUARD_PATH = os.path.join(AI, "roles", "engine_omlx", "files", "tockmox_omlx_guard.py")

_loader = importlib.machinery.SourceFileLoader("tockmox_omlx_guard", GUARD_PATH)
_spec = importlib.util.spec_from_loader("tockmox_omlx_guard", _loader)
G = importlib.util.module_from_spec(_spec)
_loader.exec_module(G)

SERVED = "org/Served-Nano-4bit"
LEAF = "Served-Nano-4bit"


class StandIn:
    """An ASGI application that answers every request with one status and JSON body, and keeps what it was sent."""

    def __init__(self, status=200, body=None):
        self.status, self.body, self.seen = status, body if body is not None else {"ok": True}, []

    async def __call__(self, scope, receive, send):
        message = await receive()
        self.seen.append((scope.get("method"), scope.get("path"), message.get("body", b""), dict(scope.get("headers") or [])))
        await send({"type": "http.response.start", "status": self.status, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": json.dumps(self.body).encode()})


def call(method, path, body=None, app=None, ceiling=None, kind="http"):
    """(status, answer, stand-in, log) of one request."""
    app = app or StandIn()
    log, sent = io.StringIO(), []
    raw = body if isinstance(body, bytes) else (b"" if body is None else json.dumps(body).encode())

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {"type": kind, "method": method, "path": path, "headers": [(b"content-length", str(len(raw)).encode())]}
    asyncio.run(G.Guard(app, SERVED, ceiling, out=log)(scope, receive, send))
    if kind != "http":
        return sent, None, app, log.getvalue()
    status = sent[0]["status"]
    return status, json.loads(b"".join(m.get("body", b"") for m in sent[1:])), app, log.getvalue()


class Routes(unittest.TestCase):
    def test_everything_but_five_routes_is_404_and_never_reaches_the_engine(self):
        for method, path in (("GET", "/admin"), ("POST", "/admin/api/login"), ("POST", "/v1/web/search"),
                             ("POST", "/v1/web/fetch"), ("POST", "/v1/messages"), ("POST", "/v1/responses"),
                             ("POST", "/v1/rerank"), ("POST", "/v1/models/%s/unload" % LEAF), ("GET", "/api/status"),
                             ("GET", "/docs"), ("DELETE", "/v1/models/" + SERVED), ("POST", "/health"),
                             ("GET", "/v1/chat/completions"), ("POST", "/v1/chat/completions/")):
            status, answer, app, _ = call(method, path, {})
            self.assertEqual((status, app.seen), (404, []), "%s %s" % (method, path))

    def test_websockets_are_closed(self):
        sent, _, app, _ = call("GET", "/v1/realtime", kind="websocket")
        self.assertEqual((sent, app.seen), ([{"type": "websocket.close", "code": 1008}], []))


class Models(unittest.TestCase):
    LISTED = {"object": "list", "data": [{"id": LEAF}, {"id": "Another-Model"}]}

    def test_the_list_and_the_one_entry_name_only_the_served_model(self):
        status, answer, _, _ = call("GET", "/v1/models", app=StandIn(200, self.LISTED))
        self.assertEqual((status, [m["id"] for m in answer["data"]]), (200, [SERVED]))
        status, answer, app, _ = call("GET", "/v1/models/" + SERVED, app=StandIn(200, self.LISTED))
        self.assertEqual((status, answer["id"], app.seen[0][1]), (200, SERVED, "/v1/models"))

    def test_a_refusal_from_the_engine_stays_a_refusal(self):
        status, answer, _, _ = call("GET", "/v1/models", app=StandIn(401, {"error": "no key"}))
        self.assertEqual((status, answer), (401, {"error": "no key"}))


class Screen(unittest.TestCase):
    def post(self, body, path="/v1/chat/completions", **kw):
        return call("POST", path, body, **kw)

    def test_another_model_is_404_and_never_reaches_the_engine(self):
        for model in ("org/Other", "Served-Nano", "", SERVED + ":profile", 7):
            status, answer, app, log = self.post({"model": model})
            self.assertEqual((status, answer["error"]["code"], app.seen), (404, "model_not_found", []), repr(model))
            self.assertIn('" 404', log)

    def test_the_served_name_none_and_default_model_all_reach_the_instances_model(self):
        for body in ({"model": SERVED}, {}, {"model": "default_model"}):
            for path in ("/v1/chat/completions", "/v1/completions", "/v1/embeddings"):
                status, _, app, _ = self.post(dict(body), path)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(app.seen[0][2])["model"], LEAF)
                self.assertEqual(app.seen[0][3][b"content-length"], str(len(app.seen[0][2])).encode())

    def test_a_body_that_is_not_an_object_is_400(self):
        for raw in (b"", b"[1]", b"{nope", b"\xff"):
            status, answer, app, _ = self.post(raw)
            self.assertEqual((status, answer["error"]["code"], app.seen), (400, "invalid_body", []), raw)

    def test_the_ceiling_lowers_both_names_and_leaves_smaller_values(self):
        _, _, app, _ = self.post({"max_tokens": 500, "max_completion_tokens": 3}, ceiling=8)
        sent = json.loads(app.seen[0][2])
        self.assertEqual((sent["max_tokens"], sent["max_completion_tokens"]), (8, 3))

    def test_a_token_count_that_is_not_a_number_is_400_when_there_is_a_ceiling(self):
        for value in ("999999", 1e9, True):
            status, _, app, _ = self.post({"max_tokens": value}, ceiling=8)
            self.assertEqual((status, app.seen), (400, []), repr(value))

    def test_too_large_a_body_is_413(self):
        with mock.patch.object(G, "MAX_BODY", 10):
            status, _, app, _ = self.post(b"x" * 11)
        self.assertEqual((status, app.seen), (413, []))


class FinishedRequests(unittest.TestCase):
    PATTERN = r'"POST /v1/[^"]*" 200'  # the role's engine_omlx_completed_pattern

    def test_a_finished_completion_writes_one_line_and_nothing_else_does(self):
        _, _, _, log = call("POST", "/v1/chat/completions", {})
        self.assertEqual(len(re.findall(self.PATTERN, log)), 1)
        for method, path in (("GET", "/health"), ("GET", "/v1/models")):
            self.assertEqual(call(method, path)[3], "")

    def test_a_failed_one_does_not_match(self):
        status, _, _, log = call("POST", "/v1/chat/completions", {}, app=StandIn(400))
        self.assertEqual(status, 400)
        self.assertIsNone(re.search(self.PATTERN, log))


class Health(unittest.TestCase):
    def health(self, status, body):
        return call("GET", "/health", app=StandIn(status, body))[0]

    def test_loading_is_425_so_that_the_engine_watch_does_not_restart_a_long_load(self):
        self.assertEqual(self.health(503, {"status": "loading"}), 425)
        self.assertEqual(self.health(503, {"status": "unhealthy"}), 503)

    def test_a_started_server_with_no_model_is_503(self):
        self.assertEqual(self.health(200, {"engine_pool": {"loaded_count": 0}}), 503)
        self.assertEqual(self.health(200, {}), 503)
        self.assertEqual(self.health(200, {"engine_pool": {"loaded_count": 1}}), 200)


class BaseDirectory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.join(self.tmp.name, "base")
        self.snapshot = os.path.join(self.tmp.name, "snap")
        os.makedirs(self.snapshot)
        open(os.path.join(self.snapshot, "config.json"), "w").close()

    def prepare(self, **kw):
        args = dict(base=self.base, served=SERVED, snapshot=self.snapshot, ceiling=None, keyless=True, draft_heads=False)
        args.update(kw)
        return G.prepare(**args)

    def read(self, name):
        with open(os.path.join(self.base, name)) as f:
            return json.load(f)

    def test_one_link_to_the_snapshot_and_settings_with_the_dangerous_things_off(self):
        models = self.prepare()
        self.assertEqual(os.listdir(models), [LEAF])
        self.assertEqual(os.readlink(os.path.join(models, LEAF)), self.snapshot)
        s = self.read("settings.json")
        self.assertIs(s["huggingface"]["hf_cache_enabled"], False)
        self.assertEqual(s["network"]["http_proxy"], G.NOWHERE)
        self.assertEqual(s["integrations"]["web_search_searxng_url"], G.NOWHERE)
        self.assertIs(s["model"]["model_fallback"], False)
        self.assertNotIn("sampling", s)
        self.assertEqual(self.read("model_settings.json")["models"][LEAF],
                         {"is_pinned": True, "is_default": True, "mtp_enabled": False})
        self.assertEqual(os.stat(os.path.join(self.base, "settings.json")).st_mode & 0o777, 0o600)

    def test_what_was_saved_or_linked_before_does_not_survive_a_start(self):
        models = self.prepare()
        os.symlink("/somewhere/else", os.path.join(models, "Old-Model"))
        with open(os.path.join(self.base, "settings.json"), "w") as f:
            json.dump({"huggingface": {"hf_cache_enabled": True}}, f)
        self.prepare(ceiling=99999999, keyless=False)
        self.assertEqual(os.listdir(models), [LEAF])
        s = self.read("settings.json")
        self.assertIs(s["huggingface"]["hf_cache_enabled"], False)
        self.assertIs(s["auth"]["allow_unauthenticated_inference"], False)
        self.assertEqual(s["sampling"]["max_tokens"], G.ENGINE_DEFAULT_MAX_TOKENS)

    def test_a_real_directory_beside_the_link_is_refused_and_left_alone(self):
        models = self.prepare()
        os.makedirs(os.path.join(models, "downloaded"))
        with self.assertRaises(G.Refused):
            self.prepare()
        self.assertTrue(os.path.isdir(os.path.join(models, "downloaded")))

    def test_a_snapshot_that_is_not_on_disk_is_refused(self):
        with self.assertRaises(G.Refused):
            self.prepare(snapshot=os.path.join(self.tmp.name, "absent"))


class Options(unittest.TestCase):
    def test_the_roles_own_host_and_port_pass_once(self):
        G.check_extra_args(["--host", "0.0.0.0", "--port", "8000", "--memory-guard-gb", "8"])

    def test_what_the_toolkit_sets_cannot_be_given_again_whole_or_shortened(self):
        for extra in (["--model-dir", "/x"], ["--model-d=/x"], ["--hf-cache"], ["--api-key=abc"], ["--mcp-config", "/x"],
                      ["--http-proxy", "http://x"], ["--host", "a", "--host", "b"], ["--port=1", "--port=2"]):
            with self.assertRaises(G.Refused, msg=extra):
                G.check_extra_args(extra)

    def test_the_ceiling_is_a_whole_number_or_unset(self):
        self.assertIsNone(G.parse_ceiling({}))
        self.assertIsNone(G.parse_ceiling({G.CEILING_ENV: ""}))
        self.assertEqual(G.parse_ceiling({G.CEILING_ENV: "8192"}), 8192)
        for bad in ("0", "-1", "8k", "1.5"):
            with self.assertRaises(G.Refused):
                G.parse_ceiling({G.CEILING_ENV: bad})

    def test_a_key_file_must_hold_a_long_enough_key_and_no_file_means_a_random_one(self):
        self.assertNotEqual(G.api_key(""), G.api_key(""))
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("short\n")
        self.addCleanup(os.unlink, f.name)
        with self.assertRaises(G.Refused):
            G.api_key(f.name)


class Start(unittest.TestCase):
    def test_install_wraps_omlx_and_refuses_any_other_application(self):
        class Config:
            def __init__(self, app, **kw):
                self.app = app

        uvicorn = types.SimpleNamespace(Config=Config)
        server = types.ModuleType("omlx.server")
        server.app = StandIn()
        with mock.patch.dict(sys.modules, {"omlx": types.ModuleType("omlx"), "omlx.server": server}):
            G.install(uvicorn, SERVED, None)
            made = uvicorn.Config("omlx.server:app")
        self.assertIsInstance(made.app, G.Guard)
        self.assertIs(made.app.app, server.app)
        with self.assertRaises(RuntimeError):
            uvicorn.Config("something.else:app")

    def test_a_release_that_was_not_tested_does_not_start(self):
        version = types.ModuleType("omlx._version")
        version.__version__ = "0.9.0"
        with mock.patch.dict(sys.modules, {"omlx": types.ModuleType("omlx"), "omlx._version": version}), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            rc = G.main(["--served", SERVED, "--snapshot", "/s", "--base", "/b"])
        self.assertEqual(rc, 70)
        self.assertIn("0.9.0", err.getvalue())


if __name__ == "__main__":
    unittest.main()
