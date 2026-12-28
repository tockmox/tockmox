# SPDX-License-Identifier: Apache-2.0
"""The evidence PR's branch on each forge. Forgejo creates a file with POST /contents and refuses a PUT that has no sha;
GitHub creates with PUT. The two fakes here follow those rules from end to end; the last tests hold the shared FakeForge to them."""
import base64
import json
from urllib.parse import unquote

import httpx
import pytest

from tests.test_pr_opener import forge_for
from app import pr_opener as po

FORGEJO_PREFIX = "/api/v1/repos/o/r"
FORGEJO_API = "https://forge.example/api/v1"
GITHUB_API = "https://api.github.com"
BRANCH = "tockmox/evidence/abc123"
FILES = {"evals/results/n1/a.json": b'{"a": 1}\n', "evals/verdicts/r1.json": b'{"b": 2}\n'}


def evidence_spec(files):
    return po.PRSpec(branch=BRANCH, title="Evidence: two files", body="Adds two files.", text="", kind="evidence",
                     subject="abc123", files=files)


class ForgejoFake:
    """Forgejo's API as the evidence PR meets it: POST /contents/{path} creates a file and answers 422 when the path
    exists; PUT /contents/{path} answers 422 without a sha, because on Forgejo it only updates a file."""

    def __init__(self, files):
        self.files = {"main": dict(files)}
        self.prs = []
        self.writes = []   # (method, path) of every contents write, in order

    def handler(self, req: httpx.Request):
        p = req.url.path
        if not p.startswith(FORGEJO_PREFIX):
            return httpx.Response(404)
        p = p[len(FORGEJO_PREFIX):]
        body = json.loads(req.content or b"{}")
        if req.method == "POST" and p == "/branches":
            self.files[body["new_branch_name"]] = dict(self.files[body["old_branch_name"]])
            return httpx.Response(201, json={})
        if req.method in ("POST", "PUT") and p.startswith("/contents/"):
            self.writes.append((req.method, p))
            path, tree = p[len("/contents/"):], self.files[body["branch"]]
            if req.method == "PUT" and "sha" not in body:
                return httpx.Response(422, json={"message": "sha is required to update a file"})
            if req.method == "POST" and path in tree:
                return httpx.Response(422, json={"message": "file already exists"})
            tree[path] = base64.b64decode(body["content"])
            return httpx.Response(201, json={})
        if req.method == "POST" and p == "/pulls":
            self.prs.append(body["head"])
            return httpx.Response(201, json={"html_url": f"https://forge.example/o/r/pull/{len(self.prs)}"})
        if req.method == "DELETE" and p.startswith("/branches/"):
            self.files.pop(unquote(p[len("/branches/"):]), None)
            return httpx.Response(204)
        return httpx.Response(405)


class GithubFake:
    """GitHub's API as the evidence PR meets it: PUT /contents/{path} creates a file with no sha, and answers 422
    when the path exists."""

    def __init__(self, files):
        self.files = {"main": dict(files)}
        self.prs = []
        self.writes = []

    def handler(self, req: httpx.Request):
        p = req.url.path
        if not p.startswith("/repos/o/r"):
            return httpx.Response(404)
        p = p[len("/repos/o/r"):]
        body = json.loads(req.content or b"{}")
        if req.method == "GET" and p.startswith("/git/ref/heads/"):
            return httpx.Response(200, json={"object": {"sha": "sha-main"}})
        if req.method == "POST" and p == "/git/refs":
            self.files[body["ref"][len("refs/heads/"):]] = dict(self.files["main"])
            return httpx.Response(201, json={})
        if req.method == "PUT" and p.startswith("/contents/"):
            self.writes.append((req.method, p))
            path, tree = p[len("/contents/"):], self.files[body["branch"]]
            if path in tree:
                return httpx.Response(422, json={"message": "sha wasn't supplied"})
            tree[path] = base64.b64decode(body["content"])
            return httpx.Response(201, json={"content": {"path": path}})
        if req.method == "POST" and p == "/pulls":
            self.prs.append(body["head"])
            return httpx.Response(201, json={"html_url": f"https://github.com/o/r/pull/{len(self.prs)}"})
        return httpx.Response(405)


def test_forgejo_evidence_pr_adds_its_files_with_post():
    f = ForgejoFake({})
    forge = po.Forge("forgejo", FORGEJO_API, "o/r", "tok", transport=httpx.MockTransport(f.handler))
    url = forge.open_files_pr("main", evidence_spec(FILES), "Evidence")
    assert url == "https://forge.example/o/r/pull/1"
    assert f.files[BRANCH] == FILES
    assert sorted(f.writes) == sorted(("POST", f"/contents/{p}") for p in FILES)
    assert f.prs == [BRANCH]


def test_github_evidence_pr_still_adds_its_files_with_put():
    f = GithubFake({})
    forge = po.Forge("github", GITHUB_API, "o/r", "tok", transport=httpx.MockTransport(f.handler))
    url = forge.open_files_pr("main", evidence_spec(FILES), "Evidence")
    assert url == "https://github.com/o/r/pull/1"
    assert f.files[BRANCH] == FILES
    assert sorted(f.writes) == sorted(("PUT", f"/contents/{p}") for p in FILES)
    assert f.prs == [BRANCH]


def test_forgejo_refuses_an_existing_path_and_removes_the_branch():
    f = ForgejoFake({"evals/results/n1/a.json": b"old\n"})
    forge = po.Forge("forgejo", FORGEJO_API, "o/r", "tok", transport=httpx.MockTransport(f.handler))
    with pytest.raises(httpx.HTTPStatusError) as e:
        forge.open_files_pr("main", evidence_spec(FILES), "Evidence")
    assert e.value.response.status_code == 422
    assert BRANCH not in f.files
    assert f.prs == []
    assert f.files["main"] == {"evals/results/n1/a.json": b"old\n"}


# ------------------------------------------------------------ the shared fake keeps the same rules

@pytest.mark.parametrize("kind", ["github", "forgejo"])
def test_the_shared_fake_refuses_to_add_over_a_path_that_exists(kind):
    path = "evals/results/n1/a.json"
    f, forge = forge_for(kind, {path: "old\n"})
    with pytest.raises(httpx.HTTPStatusError) as e:
        forge.open_files_pr("main", evidence_spec(FILES), "Evidence")
    assert e.value.response.status_code == 422
    assert f.files["main"][path] == f.files[BRANCH][path] == "old\n"
    assert f.prs == []


def test_the_shared_fake_refuses_a_forgejo_put_without_a_sha():
    f, forge = forge_for("forgejo", {"a.json": "old\n"})
    content = base64.b64encode(b"new\n").decode()
    for path in ("a.json", "new.json"):
        with pytest.raises(httpx.HTTPStatusError) as e:
            forge._req("PUT", f"/contents/{path}", {"message": "m", "branch": "main", "content": content})
        assert e.value.response.status_code == 422
    assert f.files["main"] == {"a.json": "old\n"}
    forge._req("PUT", "/contents/a.json", {"message": "m", "branch": "main", "content": content, "sha": "blob-4"})
    assert f.files["main"] == {"a.json": "new\n"}
