# SPDX-License-Identifier: Apache-2.0
"""A change carries every file it needs: the stale desired.yaml that once failed the site's own check, and the booking
(window.yaml) for a candidate placed on a slot.

Where the renderer does not know swap windows, `swap_renderer` stands in for that half of the contract: it keeps a
candidate on a slot out of the instances, renders the booking under `swap`, and refuses a candidate with no booking. A
renderer that knows them is used as it is."""
import base64
import datetime as dt
import json
import re
import shutil
from pathlib import Path

import httpx
import pytest
import yaml

from app import ai_nodes as an
from app import models as ml
from app import nodes as nm
from app import pr_opener as po

FIX = Path(__file__).parent / "fixtures" / "ai_nodes" / "site"
PATH = "site/values/models.yaml"
NODE = "example-mac"
DESIRED = f"ai-nodes/{NODE}/desired.yaml"
WINDOW = f"ai-nodes/{NODE}/window.yaml"
AUTHORED = f"ai-nodes/{NODE}/ai-node.yaml"
NEW = "mlx-community/Example-3-27B-4bit"
NOW = dt.datetime(2027, 1, 4, 18, 0, tzinfo=dt.timezone.utc)


def fixture_files():
    """The renderer's fixture site, with its live models marked adopted so the promotion gate passes on it."""
    files = {p: (FIX / p).read_text() for p in (PATH, AUTHORED, DESIRED)}
    files[PATH] = files[PATH].replace("      stage: promoted\n", '      stage: promoted\n      adopted: "2026-01-01"\n')
    return files


class Forge:
    """A forge with directories, file shas, create, update and delete, for both APIs."""

    def __init__(self, kind, files, fail_on=None):
        self.kind, self.trees, self.prs, self.verbs, self.fail_on = kind, {"main": dict(files)}, [], [], fail_on

    def handler(self, req):
        p = req.url.path
        p = p[len("/api/v1"):] if p.startswith("/api/v1") else p
        p = p[len("/repos/o/r"):]
        q, body = dict(req.url.params), json.loads(req.content or b"{}")
        if p.startswith("/contents/"):
            path = p[len("/contents/"):]
            if req.method == "GET":
                tree = self.trees[q.get("ref", "main")]
                if path in tree:
                    return httpx.Response(200, json={"content": base64.b64encode(tree[path].encode()).decode(), "sha": f"s-{path}"})
                kids = {}
                for k in tree:
                    if k.startswith(path + "/"):
                        head, _, rest = k[len(path) + 1:].partition("/")
                        kids[f"{path}/{head}"] = "dir" if rest else "file"
                return httpx.Response(200, json=[{"type": t, "path": k} for k, t in kids.items()]) if kids else httpx.Response(404)
            tree = self.trees[body["branch"]]
            self.verbs.append((req.method, path))
            if path == self.fail_on:
                return httpx.Response(500)
            exists = path in tree
            if req.method == "POST":
                if exists or self.kind != "forgejo":
                    return httpx.Response(422)
            elif exists and body.get("sha") != f"s-{path}":
                return httpx.Response(409)
            elif not exists and (req.method == "DELETE" or self.kind == "forgejo"):
                return httpx.Response(422)
            if req.method == "DELETE":
                del tree[path]
            else:
                tree[path] = base64.b64decode(body["content"]).decode()
            return httpx.Response(200, json={})
        if req.method == "GET" and p.startswith("/pulls"):
            return httpx.Response(200, json=[{"head": {"ref": x["head"]}} for x in self.prs])
        if p.startswith("/git/ref/heads/"):
            return httpx.Response(200, json={"object": {"sha": "m"}})
        if p in ("/git/refs", "/branches"):
            name = body.get("new_branch_name") or body["ref"][len("refs/heads/"):]
            self.trees[name] = dict(self.trees["main"])
            return httpx.Response(201, json={})
        if req.method == "DELETE" and ("refs/heads" in p or p.startswith("/branches/")):
            self.trees = {"main": self.trees["main"]}
            return httpx.Response(204)
        if req.method == "POST" and p == "/pulls":
            self.prs.append(body)
            return httpx.Response(201, json={"html_url": "https://forge.example/o/r/pull/1"})
        return httpx.Response(405)

    def client(self):
        api = "https://api.github.com" if self.kind == "github" else "https://forge.example/api/v1"
        return po.Forge(self.kind, api, "o/r", "tok", transport=httpx.MockTransport(self.handler))

    def branch(self):
        [name] = [n for n in self.trees if n != "main"]
        return self.trees[name]


CFG = {"modelLifecycle": {"watch": {"pullRequests": {"enabled": True, "valuesPath": PATH}}}}


def checked(tmp_path, tree):
    """The site's own check (ai_nodes check) on the files of a branch."""
    root = tmp_path / "checkout"
    shutil.rmtree(root, ignore_errors=True)
    for p, text in tree.items():
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_text(text)
    return an.check(root)


def all_ok(tmp_path, tree):
    rows = checked(tmp_path, tree)
    assert rows and all(r.status == "OK" for r in rows), "\n".join(r.line() for r in rows)


def passing(files):
    """The fixture with three passing comparisons of local-medium-next on record."""
    out = dict(files)
    for i in range(3):
        out[f"evals/verdicts/r{i}.json"] = json.dumps({
            "schema": "comparative-verdict/1", "run_id": f"r{i}", "date": f"2026-10-0{i + 1}", "class": "chat",
            "alias": "local-medium", "grader": "rule", "criterion": "c", "verdict": "pass", "results": [], "methodology": "m.md",
            "candidate": {"model": "mlx-community/Example-2-27B-8bit", "revision": "fedcba9876543210" * 2 + "fedcba98"},
            "incumbent": {"model": "mlx-community/Example-27B-8bit"}, "eval_set": {"id": "chat-set", "version": "v1"},
            "sampling": {"seed": i}})
    return out


@pytest.mark.parametrize("kind", ["github", "forgejo"])
def test_a_change_that_renames_a_route_leaves_the_sites_own_check_green(tmp_path, kind):
    """Replays a real failure: a promotion renamed the -next route, the PR held only models.yaml, and the site's
    render check refused it because desired.yaml was stale."""
    base = passing(fixture_files())
    all_ok(tmp_path, base)                       # green before the change
    forge = Forge(kind, base)
    plan, opened = po.run(CFG, None, forge.client(), apply=True, log=lambda m: None)
    assert [s.kind for s in plan.prs] == ["promote"] and len(opened) == 1
    all_ok(tmp_path, forge.branch())
    assert "aliases: [local-medium]" in forge.branch()[DESIRED] and "local-medium-next" not in forge.branch()[DESIRED]
    assert f"`{DESIRED}` written" in forge.prs[0]["body"]


# ------------------------------------------------------------------ slots and bookings

def swap_files(**swap):
    files = fixture_files()
    doc = yaml.safe_load(files[PATH])
    node = doc["inferenceNodes"]["nodes"][0]
    node["endpoints"] += [{"id": "omlx-8084", "engine": "omlx", "url": "http://192.0.2.10:8084"},
                          {"id": "omlx-8085", "engine": "omlx", "url": "http://192.0.2.10:8085"}]
    doc["inferenceNodes"]["routes"] = [r for r in doc["inferenceNodes"]["routes"] if r["alias"] != "local-medium-next"]
    files[PATH] = yaml.safe_dump(doc, sort_keys=False)
    authored = yaml.safe_load(files[AUTHORED])
    authored["swap"] = dict({"timezone": "Etc/UTC", "slots": ["omlx-8084", "omlx-8085"], "mayStop": ["mlx-lm-8080"],
                             "hours": {"start": "22:00", "end": "06:00"}}, **swap)
    authored["engines"].setdefault("ollama", {})["worstCaseGiB"] = {"ollama-11434": 40}
    authored["engines"]["omlx"] = {"version": "0.1.0"}
    files[AUTHORED] = yaml.safe_dump(authored, sort_keys=False)
    return files


@pytest.fixture
def swap_renderer(monkeypatch):
    if hasattr(an, "WINDOW"):
        return
    real = an.render

    def render(site, nid, *, validate=True):
        en = site.enrollments[nid]
        authored = en.doc
        swap = authored.get("swap")
        if not swap:
            return real(site, nid, validate=validate)
        window_file = en.authored_path.parent / "window.yaml"
        window = yaml.safe_load(window_file.read_text()) if window_file.is_file() else None
        slot_next = [r for r in site.inventory.routes_on(nid) if r.endpoint in swap["slots"] and r.alias.endswith(nm.NEXT)]
        if [r.alias for r in slot_next] != ([window["route"]] if window else []):
            raise an.AiNodeError(("candidate-without-window", f"{[r.alias for r in slot_next]} and {window}"))
        doc = {k: v for k, v in authored.items() if k != "swap"}
        doc["engines"] = {k: {a: b for a, b in v.items() if a != "worstCaseGiB"} for k, v in doc["engines"].items()}
        routes = site.inventory.routes
        en.doc, site.inventory.routes = doc, [r for r in routes if r not in slot_next]
        try:
            text, desired = real(site, nid, validate=validate)
        finally:
            en.doc, site.inventory.routes = authored, routes
        extra = {"swap": {"slotPorts": [8084, 8085], "window": window}}
        return text + yaml.safe_dump(extra, sort_keys=False), dict(desired, **extra)
    monkeypatch.setattr(an, "render", render)


def render_into(tmp_path, files):
    root = tmp_path / "render"
    shutil.rmtree(root, ignore_errors=True)
    for p, text in files.items():
        (root / p).parent.mkdir(parents=True, exist_ok=True)
        (root / p).write_text(text)
    site = an.load_site(root)
    return dict(files, **{DESIRED: an.render(site, NODE)[0]})


CAND = {"id": "successor:example", "kind": "successor", "subject": "example-27b-8bit", "model": NEW,
        "source": {"kind": "huggingface", "ref": NEW, "revision": "9" * 40}, "detail": "newer", "sizeGiB": 17.5}
REPORT = {"schema": 1, "candidates": [CAND]}


def admit(files, kind="forgejo", report=REPORT, fail_on=None):
    forge = Forge(kind, files, fail_on=fail_on)
    plan, opened = po.run(CFG, report, forge.client(), apply=True, log=lambda m: None)
    return forge, plan


@pytest.mark.parametrize("kind", ["github", "forgejo"])
def test_admit_places_the_candidate_on_a_free_slot_and_books_its_window(tmp_path, swap_renderer, kind):
    base = render_into(tmp_path, swap_files())
    forge, plan = admit(base, kind)
    assert plan.prs, plan.skipped
    tree = forge.branch()
    all_ok(tmp_path, tree)
    doc = yaml.safe_load(tree[PATH])["inferenceNodes"]
    nxt = next(r for r in doc["routes"] if r["alias"] == "local-medium-next")
    assert nxt["endpoint"] == "omlx-8084"
    assert doc["swap"] == {NODE: {"slots": ["omlx-8084", "omlx-8085"], "engineVersions": {"omlx": "0.1.0"}}}
    w = yaml.safe_load(tree[WINDOW])
    assert w["schema"] == "tockmox.ai-node.window/v1" and re.match(r"^w-[0-9]{8}-[a-z0-9]{1,20}$", w["id"])
    assert (w["route"], w["stop"], w["maxMinutes"]) == ("local-medium-next", ["mlx-lm-8080"], 240)
    assert w["memoryGuardGiB"] == 184                         # 229376 MiB is 224 GiB, less the 40 that stays up
    assert (dt.date.fromisoformat(w["latest"]) - dt.date.fromisoformat(w["earliest"])).days == 6
    assert ("POST" if kind == "forgejo" else "PUT", WINDOW) in forge.verbs
    assert tree[PATH].startswith("# Generated by")


def test_the_next_change_removes_the_booking_when_its_candidate_leaves_the_slot(tmp_path, swap_renderer):
    forge, _ = admit(render_into(tmp_path, swap_files()))
    merged = Forge("forgejo", forge.branch())
    po.run_change(CFG, "reject", "local-medium-next", "too slow", merged.client(), apply=True, log=lambda m: None)
    tree = merged.branch()
    assert WINDOW not in tree and ("DELETE", WINDOW) in merged.verbs
    all_ok(tmp_path, tree)


@pytest.mark.parametrize("change, why", [
    ({"mayStop": []}, "not in swap.mayStop"),
    ({"slots": ["mlx-lm-8080"]}, "no slot on example-mac is free"),
    ({"timezone": "Nowhere/Town"}, "is not known"),
])
def test_an_admit_that_cannot_be_booked_is_not_opened(tmp_path, swap_renderer, change, why):
    files = dict(render_into(tmp_path, swap_files()), **{AUTHORED: swap_files(**change)[AUTHORED]})
    forge, plan = admit(files)
    assert plan.prs == [] and forge.prs == [] and any(why in w for _, w in plan.skipped), plan.skipped


@pytest.mark.parametrize("edit, why", [
    (lambda a, c: a["engines"]["ollama"].pop("worstCaseGiB"), "worstCaseGiB.ollama-11434"),
    (lambda a, c: a["gpu"].pop("wiredLimitMiB"), "wiredLimitMiB"),
    (lambda a, c: c.update(sizeGiB=200), "needs more than the 184 GiB"),
])
def test_a_guard_that_cannot_be_worked_out_or_met_is_a_refusal_not_a_guess(tmp_path, swap_renderer, edit, why):
    files, cand = swap_files(), dict(CAND)
    authored = yaml.safe_load(files[AUTHORED])
    edit(authored, cand)
    files[AUTHORED] = yaml.safe_dump(authored)
    forge, plan = admit(files, report={"schema": 1, "candidates": [cand]})
    assert forge.prs == [] and any(why in w for _, w in plan.skipped), plan.skipped


def test_one_candidate_at_a_time_on_a_node_even_with_a_second_slot_free(tmp_path, swap_renderer):
    forge, _ = admit(render_into(tmp_path, swap_files()))
    other = dict(CAND, id="successor:other", model="mlx-community/Example-4-27B-4bit",
                 source={"kind": "huggingface", "ref": "mlx-community/Example-4-27B-4bit", "revision": "8" * 40})
    values = yaml.safe_load(forge.branch()[PATH])
    values["inferenceNodes"]["routes"].append({"alias": "local-second", "node": NODE, "endpoint": "mlx-lm-8082",
                                               "model": "mlx-community/Example-27B-8bit"})
    lc, inv = ml.parse(values["modelLifecycle"]), nm.parse_inventory(values["inferenceNodes"])
    cand = ml.parse_report({"schema": 1, "candidates": [other]}).candidates[0]
    with pytest.raises(ml.LifecycleError, match="one candidate at a time"):
        ml.propose(cand, lc, inv, slots={NODE: ["omlx-8084", "omlx-8085"]})


def test_a_change_the_renderer_refuses_is_not_opened(tmp_path):
    """No swap block: the candidate would share the live model's mlx-lm endpoint, which the renderer refuses."""
    files = fixture_files()
    doc = yaml.safe_load(files[PATH])
    doc["inferenceNodes"]["routes"] = [r for r in doc["inferenceNodes"]["routes"] if r["alias"] != "local-medium-next"]
    files[PATH] = yaml.safe_dump(doc, sort_keys=False)
    forge, plan = admit(files)
    assert forge.prs == [] and any("the renderer refuses the change" in w for _, w in plan.skipped), plan.skipped


def test_a_write_that_fails_half_way_leaves_no_branch(tmp_path, swap_renderer):
    files = render_into(tmp_path, swap_files())
    forge = Forge("forgejo", files, fail_on=WINDOW)
    with pytest.raises(httpx.HTTPStatusError):
        po.run(CFG, REPORT, forge.client(), apply=True, log=lambda m: None)
    assert list(forge.trees) == ["main"] and forge.prs == []


def test_a_site_with_no_ai_node_gets_the_values_file_alone():
    files = {PATH: passing(fixture_files())[PATH]}
    forge = Forge("forgejo", passing(files))
    plan, _ = po.run(CFG, None, forge.client(), apply=True, log=lambda m: None)
    assert [v for v in forge.verbs] == [("PUT", PATH)] and plan.prs[0].extra == {}
