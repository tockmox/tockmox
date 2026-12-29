#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run INSIDE the chat pod by step-share-models.sh, sent on standard input.

usage: python3 - list                  prints one JSON line: {"new": [...], "left": [...]}
       python3 - grant '["id", ...]'   grants those of the listed ids that are still new;
                                       "new" is then what was granted, "later" is not

"new" are the models nobody has set anything on; only those are ever granted. The
bootstrap administrator's password stays in the pod. It is the install page's
"Let everyone in the console see the models", with the same lookup."""
import json, os, sys, urllib.error, urllib.parse, urllib.request

URL = os.environ.get("TOCKMOX_CHAT_URL", "http://127.0.0.1:8080")  # tests/installer sets it


def call(path, body=None, token=None):
    req = urllib.request.Request(URL + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})})
    return json.load(urllib.request.urlopen(req, timeout=30))


if not os.environ.get("WEBUI_ADMIN_PASSWORD"):
    raise SystemExit("STOP: no bootstrap administrator in this pod")
try:
    token = call("/api/v1/auths/signin", {"email": os.environ["WEBUI_ADMIN_EMAIL"],
                 "password": os.environ["WEBUI_ADMIN_PASSWORD"]})["token"]
except urllib.error.HTTPError as e:
    raise SystemExit("STOP: the bootstrap administrator cannot sign in (HTTP %d): "
                     "this console already had accounts, so it never created one" % e.code)
models = [m for m in call("/api/models", token=token)["data"] if not m.get("arena")]


def has_settings(m):
    if (m.get("info") or {}).get("id") or m.get("owner_id"):
        return True
    try:
        call("/api/v1/models/model?id=" + urllib.parse.quote(m["id"], safe=""), token=token)
    except urllib.error.HTTPError as e:
        return e.code != 404
    return True


left = [m["id"] for m in models if has_settings(m)]
new = [m["id"] for m in models if m["id"] not in left]
later = []
if sys.argv[1:2] == ["grant"]:
    # Only what the person was shown and said yes to.
    shown = set(json.loads(sys.argv[2]))
    later = [m for m in new if m not in shown]
    new = [m for m in new if m in shown]
    for m in new:
        call("/api/v1/models/model/access/update", {"id": m, "access_grants": [
            {"principal_type": "user", "principal_id": "*", "permission": "read"}]}, token)
print(json.dumps({"new": new, "left": left, "later": later}))
