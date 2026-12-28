# SPDX-License-Identifier: Apache-2.0
"""tockmox_omlx_guard: `omlx serve` as every toolkit oMLX instance runs it.

    <venv>/bin/python -I tockmox_omlx_guard.py --served MODEL --snapshot DIR --base DIR \\
        [--draft-heads auto|on|off] [--api-key-file FILE] -- [omlx serve options ...]

Everything after "--" goes to `omlx serve`. Before the server starts, three things are done in this process;
the installed package is not changed.

ONE MODEL. oMLX serves every model it finds in its model directory and, by default, every model in the Hugging
Face cache. The instance gets a base directory of its own, holding a model directory with one link, to the
pinned snapshot, and the cache scan is off. Its settings are written here at every start, so what oMLX saved
while it ran does not survive a restart: the model is pinned (loaded at start, never evicted), draft heads are
on or off as asked, and web search, page fetch, update runtimes and usage history are off or point nowhere.

ONLY THESE ROUTES. A request reaches oMLX only on GET /health, GET /v1/models and POST /v1/chat/completions,
/v1/completions and /v1/embeddings. Everything else is answered 404 here: the admin pages and their API, model
load and unload, /v1/web/search and /v1/web/fetch, MCP, /v1/messages (which runs a web search of its own when a
request asks) and the rest. WebSockets are closed.

ONLY ITS OWN MODEL. A completion or embedding request whose model is neither MODEL nor "default_model" is
answered 404 (model_not_found); one that names none is served MODEL. GET /v1/models lists MODEL only.

FINISHED REQUESTS. When an answer to one of the three POST routes has ended, one line goes to standard output:
tockmox guard: "POST /v1/chat/completions HTTP/1.1" 200. A health check writes nothing.

CEILING. With TOCKMOX_OMLX_MAX_OUTPUT_TOKENS=N, no request generates more than N tokens: a larger max_tokens or
max_completion_tokens is lowered to N, and a request that sends neither gets the smaller of N and oMLX's own
default. A value that is not a whole number is refused, because oMLX would turn "999999" into a number.

HEALTH. oMLX answers /health 503 while its pinned model loads, which the engine watch reads as "restart me".
Loading is answered 425 here, and 503 is kept for a server that finished starting and holds no model.

The routes and settings are those of a tested release. The role runs this only on a version it has a lock file
for, and this process refuses to start on any other (VETTED).

Exit: what omlx exits with; 64 bad usage, ceiling, option or snapshot; 70 a release this was not tested on.
"""
import argparse
import json
import os
import secrets
import sys

VETTED = ("0.8.9",)
APP = "omlx.server:app"
CEILING_ENV = "TOCKMOX_OMLX_MAX_OUTPUT_TOKENS"
DEFAULT_MODEL = "default_model"
ENGINE_DEFAULT_MAX_TOKENS = 32768
MAX_BODY = 64 * 1024 * 1024
COMPLETIONS = ("/v1/chat/completions", "/v1/completions")
SCREENED = COMPLETIONS + ("/v1/embeddings",)
# Options the toolkit sets itself, or that would undo what this file does. extraArgs may not name them.
RESERVED = ("--model-dir", "--base-path", "--host", "--port", "--api-key", "--hf-cache", "--no-hf-cache",
            "--mcp-config", "--http-proxy", "--https-proxy", "--no-proxy", "--tls-port", "--tls-cert", "--tls-key")
ALLOWED_OWN = ("--host", "--port")  # the role passes these two itself
NOWHERE = "http://127.0.0.1:9"


class Refused(ValueError):
    """Why the process does not start."""


def parse_ceiling(env):
    """The output-token ceiling from the environment: None when unset or empty, else a positive int."""
    raw = (env.get(CEILING_ENV) or "").strip()
    if not raw:
        return None
    if not raw.isdigit() or int(raw) < 1:
        raise Refused("%s must be a whole number of at least 1, got %r" % (CEILING_ENV, raw))
    return int(raw)


def check_extra_args(serve_args):
    """The role passes --host and --port once each; anything else reserved, or a second one of those, is refused."""
    seen = set()
    for a in serve_args:
        if not a.startswith("--"):
            continue
        name = a.split("=", 1)[0]
        # argparse accepts any unambiguous prefix of an option, so a prefix of a reserved one counts.
        hits = [r for r in RESERVED if r.startswith(name)]
        if not hits:
            continue
        if name in ALLOWED_OWN and name not in seen:
            seen.add(name)
            continue
        raise Refused("%s is set by the toolkit and cannot be given in engines.omlx.extraArgs" % name)


def leaf(served):
    """The directory name oMLX calls the model: the part of the served name after the last slash."""
    name = served.rstrip("/").split("/")[-1]
    if not name or name.startswith(".") or "\\" in name:
        raise Refused("%r cannot name a model directory" % served)
    return name


def settings(ceiling, keyless):
    doc = {
        "version": "1.0",
        "server": {"cors_origins": []},
        "auth": {"allow_unauthenticated_inference": bool(keyless)},
        "model": {"model_fallback": False},
        "huggingface": {"hf_cache_enabled": False},
        "network": {"http_proxy": NOWHERE, "https_proxy": NOWHERE, "no_proxy": "127.0.0.1,localhost"},
        "integrations": {"web_search_provider": "searxng", "web_search_searxng_url": NOWHERE,
                         "latest_transformers_enabled": False, "transformers_engine_enabled": False},
        "usage": {"usage_history": False},
    }
    if ceiling is not None:
        doc["sampling"] = {"max_tokens": min(ceiling, ENGINE_DEFAULT_MAX_TOKENS)}
    return doc


def _write(path, doc):
    tmp = path + ".tmp"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


def prepare(base, served, snapshot, ceiling, keyless, draft_heads):
    """Write the instance's base directory. draft_heads is True or False. Returns the model directory."""
    if not os.path.isfile(os.path.join(snapshot, "config.json")):
        raise Refused("no config.json in %s: the pinned snapshot is not on disk" % snapshot)
    name = leaf(served)
    models = os.path.join(base, "models")
    os.makedirs(models, mode=0o700, exist_ok=True)
    for entry in os.listdir(models):
        path = os.path.join(models, entry)
        if not os.path.islink(path):
            raise Refused("%s is not a link: this directory holds only the link to the served model" % path)
        if entry != name or os.readlink(path) != snapshot:
            os.unlink(path)
    link = os.path.join(models, name)
    if not os.path.islink(link):
        os.symlink(snapshot, link)
    _write(os.path.join(base, "settings.json"), settings(ceiling, keyless))
    _write(os.path.join(base, "model_settings.json"),
           {"version": 4, "models": {name: {"is_pinned": True, "is_default": True, "mtp_enabled": bool(draft_heads)}}})
    return models


def _error(message, code, param=None, kind="invalid_request_error"):
    return {"error": {"message": message, "type": kind, "param": param, "code": code}}


def screen(body, served, ceiling):
    """Decide one completion or embedding request. Returns (status, error) to refuse it, or (None, body)."""
    if not isinstance(body, dict):
        return 400, _error("The request body must be a JSON object.", "invalid_body")
    model = body.get("model")
    if model not in (None, served, DEFAULT_MODEL):
        return 404, _error("This engine serves %s only. It does not load %r: ask the route for this model, or the "
                           "engine that serves the other one." % (served, model), "model_not_found", "model")
    out = dict(body)
    out["model"] = leaf(served)
    if ceiling is not None:
        for key in ("max_completion_tokens", "max_tokens"):
            value = out.get(key)
            if value is None:
                continue
            if not isinstance(value, int) or isinstance(value, bool):
                return 400, _error("%s must be a whole number." % key, "invalid_type", key)
            out[key] = min(value, ceiling)
    return None, out


class Guard:
    """The ASGI application in front of omlx.server:app."""

    def __init__(self, app, served, ceiling, out=None):
        self.app, self.served, self.ceiling = app, served, ceiling
        self.out = out or sys.stdout

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind == "lifespan":
            return await self.app(scope, receive, send)
        if kind != "http":
            return await send({"type": "websocket.close", "code": 1008})
        method, path = scope["method"], scope["path"]
        if method == "GET" and path == "/health":
            return await self._health(scope, receive, send)
        if method == "GET" and (path == "/v1/models" or path == "/v1/models/" + self.served):
            return await self._models(scope, receive, send, path != "/v1/models")
        if method == "POST" and path in SCREENED:
            return await self._screened(scope, receive, send)
        await self._answer(send, 404, _error("This engine does not serve %s." % path, "not_found"))

    async def _answer(self, send, status, payload):
        data = json.dumps(payload).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]})
        await send({"type": "http.response.body", "body": data})

    async def _collect(self, scope, receive):
        """Run the application and keep its whole answer: (status, headers, body)."""
        got = {"status": 500, "headers": [], "body": b""}

        async def keep(message):
            if message["type"] == "http.response.start":
                got["status"], got["headers"] = message["status"], list(message.get("headers") or [])
            elif message["type"] == "http.response.body":
                got["body"] += message.get("body", b"")

        await self.app(scope, receive, keep)
        return got["status"], got["headers"], got["body"]

    async def _replay(self, send, status, headers, body):
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    async def _health(self, scope, receive, send):
        status, headers, body = await self._collect(scope, receive)
        try:
            doc = json.loads(body)
        except ValueError:
            return await self._replay(send, status, headers, body)
        if status == 503 and doc.get("status") == "loading":
            return await self._answer(send, 425, doc)
        if status == 200 and not ((doc.get("engine_pool") or {}).get("loaded_count") or 0):
            doc["status"] = "no model loaded"
            return await self._answer(send, 503, doc)
        await self._replay(send, status, headers, body)

    async def _models(self, scope, receive, send, one):
        status, headers, body = await self._collect(dict(scope, path="/v1/models", raw_path=b"/v1/models"), receive)
        if status != 200:
            return await self._replay(send, status, headers, body)
        entry = {"id": self.served, "object": "model", "created": 0, "owned_by": "tockmox-ai-node"}
        await self._answer(send, 200, entry if one else {"object": "list", "data": [entry]})

    async def _screened(self, scope, receive, send):
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > MAX_BODY:
                return await self._answer(send, 413, _error("The request body is too large.", "too_large"))
            chunks.append(chunk)
            if not message.get("more_body"):
                break
        try:
            body = json.loads(b"".join(chunks))
        except (UnicodeDecodeError, ValueError, RecursionError):
            body = None
        status, result = screen(body, self.served, self.ceiling)
        if status is not None:
            self._log(scope, status)
            return await self._answer(send, status, result)
        data = json.dumps(result).encode()
        drop = (b"content-length", b"content-type", b"content-encoding", b"transfer-encoding")
        headers = [(k, v) for k, v in scope["headers"] if k.lower() not in drop]
        headers += [(b"content-type", b"application/json"), (b"content-length", str(len(data)).encode())]
        sent = []

        async def replay():
            if not sent:
                sent.append(True)
                return {"type": "http.request", "body": data, "more_body": False}
            return await receive()  # the client's disconnect still reaches a streaming answer

        status = [500]

        async def noted(message):
            if message["type"] == "http.response.start":
                status[0] = message["status"]
            await send(message)

        try:
            await self.app(dict(scope, headers=headers), replay, noted)
        finally:
            self._log(scope, status[0])

    def _log(self, scope, status):
        # Written when the answer has ENDED, a streamed one after its last part: a finished request is a 200 line.
        # The engine watch then knows the engine is serving, and the role declares this as its completedPattern.
        print('tockmox guard: "%s %s HTTP/1.1" %d' % (scope["method"], scope["path"], status),
              file=self.out, flush=True)


def install(uvicorn_module, served, ceiling):
    """Put the guard in front of every listener oMLX configures. Refuses any application but oMLX's."""
    original = uvicorn_module.Config.__init__

    def __init__(self, app, *args, **kwargs):
        if app != APP:
            raise RuntimeError("omlx configured %r, not %s; this release is not one the guard was tested on" % (app, APP))
        import importlib
        module, attr = APP.split(":")
        original(self, Guard(getattr(importlib.import_module(module), attr), served, ceiling), *args, **kwargs)

    uvicorn_module.Config.__init__ = __init__


def draft_heads(choice, snapshot):
    """True or False. "auto" is what oMLX would do for a model it has no settings for."""
    if choice != "auto":
        return choice == "on"
    from omlx.utils.model_loading import lightning_mtp_supported
    return bool(lightning_mtp_supported(snapshot))


def api_key(path):
    """The gateway's key from FILE, or a random one that nothing is told: oMLX will not listen beyond this Mac
    without a key, and no route that asks for it is served when there is no FILE."""
    if not path:
        return secrets.token_hex(32)
    with open(path, encoding="utf-8") as f:
        key = f.read().strip()
    if len(key) < 16:
        raise Refused("the key in %s is shorter than 16 characters" % path)
    return key


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cut = argv.index("--") if "--" in argv else len(argv)
    own, serve = argv[:cut], argv[cut + 1:]
    p = argparse.ArgumentParser(prog="tockmox_omlx_guard")
    p.add_argument("--served", required=True)
    p.add_argument("--snapshot", required=True)
    p.add_argument("--base", required=True)
    p.add_argument("--draft-heads", choices=("auto", "on", "off"), default="auto")
    p.add_argument("--api-key-file", default="")
    try:
        a = p.parse_args(own)
    except SystemExit:
        return 64
    try:
        from omlx._version import __version__ as version  # inside the engine's virtual environment
    except ImportError:
        version = "unknown"
    if version not in VETTED:
        print("tockmox_omlx_guard: oMLX %s was not tested with this guard (%s)" % (version, ", ".join(VETTED)),
              file=sys.stderr)
        return 70
    try:
        ceiling = parse_ceiling(os.environ)
        check_extra_args(serve)
        os.environ["OMLX_API_KEY"] = api_key(a.api_key_file)
        models = prepare(a.base, a.served, a.snapshot, ceiling, not a.api_key_file,
                         draft_heads(a.draft_heads, a.snapshot))
    except (Refused, OSError) as e:
        print("tockmox_omlx_guard: %s" % e, file=sys.stderr)
        return 64
    for name in ("OMLX_MCP_CONFIG", "OMLX_HOST", "OMLX_SECRET_KEY"):
        os.environ.pop(name, None)
    os.environ["OMLX_HF_CACHE_ENABLED"] = "false"
    import uvicorn

    install(uvicorn, a.served, ceiling)
    sys.argv = ["omlx", "serve", "--base-path", a.base, "--model-dir", models, "--no-hf-cache", "--headless"] + serve
    from omlx.cli import main as omlx_main

    return omlx_main() or 0


if __name__ == "__main__":
    sys.exit(main())
