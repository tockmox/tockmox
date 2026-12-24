#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Runs the keep guard's own script (tockmox.keepGuard) against a pretend cluster.

guard.py LAYER ON.yaml OFF.yaml   ON is the layer with everything on, OFF with every capability off.
The pretend kubectl answers from a JSON file, and carries out the annotate commands the guard prints.
"""
import copy, json, os, subprocess, sys, tempfile
import yaml

LAYER, ON, OFF = sys.argv[1:4]
DATA = {"PersistentVolumeClaim": "persistentvolumeclaims", "Cluster": "clusters.postgresql.cnpg.io",
        "ObjectStore": "objectstores.barmancloud.cnpg.io"}
USER_KINDS = ("clusterworkflowtemplates", "cronworkflows", "workfloweventbindings", "workflows", "workflowtemplates")
MARKS = {"argocd.argoproj.io/sync-options": "Prune=false", "argocd.argoproj.io/compare-options": "IgnoreExtraneous"}
KUBECTL = r'''
import json, os, sys
a = sys.argv[1:]; store = os.environ["STORE"]; mode = os.environ.get("MODE", "")
if mode == "forbidden":
    sys.exit(print("Error from server (Forbidden): nope", file=sys.stderr) or 1)
db = json.load(open(store))
if "annotate" in a:
    ref = next(x for x in a if "/" in x and "=" not in x); marks = dict(x.split("=", 1) for x in a if "=" in x)
    res, name = ref.split("/", 1)
    hit = [o for o in db if o["res"].split(".")[0].rstrip("s") == res.split(".")[0].rstrip("s") and o["metadata"]["name"] == name]
    assert len(hit) == 1, (ref, hit)
    hit[0]["metadata"].setdefault("annotations", {}).update(marks); json.dump(db, open(store, "w")); sys.exit(0)
rest = a[a.index("get") + 1:]; res = rest.pop(0)
out = rest[rest.index("-o") + 1]; rest = rest[:rest.index("-o")] + rest[rest.index("-o") + 2:]
sel = None
if "-l" in rest: i = rest.index("-l"); sel = rest[i + 1].split("=", 1); rest = rest[:i] + rest[i + 2:]
names = [x for x in rest if not x.startswith("--")]
if mode == "nokinds" and "." in res and not res.startswith("customres"):
    sys.exit(print(f'error: the server doesn\'t have a resource type "{res.split(".")[0]}"', file=sys.stderr) or 1)
hits = [o for o in db if o["res"] == res and (not names or o["metadata"]["name"] in names)
        and (not sel or (o["metadata"].get("labels") or {}).get(sel[0]) == sel[1])]
if out == "name": print("\n".join(f'{res}/{o["metadata"]["name"]}' for o in hits), end="")
elif len(names) == 1: print(json.dumps(hits[0]) if hits else "", end="")
elif names and not hits: pass
else: print(json.dumps({"kind": "List", "items": hits}))
'''
fail = 0


def want(name, ok, detail=""):
    global fail
    print(f"  {'ok  ' if ok else 'FAIL'} 5 {LAYER}: {name}" + ("" if ok else f"\n         {detail}"))
    fail |= not ok


def docs(path):
    return [d for d in yaml.safe_load_all(open(path)) if isinstance(d, dict)]


on, off = docs(ON), docs(OFF)
hook = [d for d in off if d["metadata"]["name"].endswith("-keep-data")]
job = next((d for d in hook if d["kind"] == "Job"), None)
want("no guard while everything is on", not [d for d in on if d["metadata"]["name"].endswith("-keep-data")])
if job is None:
    want("a guard when it is off", False, "no Job rendered")
    sys.exit(1)
want("the guard and its access are PreSync hooks", all(
    d["metadata"]["annotations"].get("argocd.argoproj.io/hook") == "PreSync" for d in hook))
verbs = {v for d in hook for r in d.get("rules") or [] for v in r["verbs"]}
want("it can read and not write", verbs <= {"get", "list"}, str(verbs))
script = job["spec"]["template"]["spec"]["containers"][0]["args"][0]

tmp = tempfile.mkdtemp()
with open(f"{tmp}/kubectl.py", "w") as f:
    f.write(KUBECTL)
with open(f"{tmp}/kubectl", "w") as f:
    f.write(f'#!/bin/sh\nexec "{sys.executable}" "{tmp}/kubectl.py" "$@"\n')
os.chmod(f"{tmp}/kubectl", 0o755)


def run(db, mode="", text=script):
    with open(f"{tmp}/store.json", "w") as f:
        json.dump(db, f)
    env = dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}", STORE=f"{tmp}/store.json", MODE=mode)
    r = subprocess.run(["sh", "-c", text], env=env, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def live(d, res, marked=False):
    o = {"res": res, "metadata": copy.deepcopy(d["metadata"])}
    o["metadata"]["annotations"] = dict(MARKS) if marked else {}
    return o


gone = {(d["kind"], d["metadata"]["name"]) for d in off}
if LAYER == "devops":
    crds = [d for d in on if d["kind"] == "CustomResourceDefinition"]
    lost = [live(d, "customresourcedefinitions.apiextensions.k8s.io") for d in crds
            if d["metadata"]["name"].split(".")[0] in USER_KINDS]
    extra = {o["metadata"]["name"]: [{"res": o["metadata"]["name"], "metadata": {"name": "mine"}}] for o in lost}
    want("the five definitions an owner writes objects of are in the layer", len(lost) == 5, str(len(lost)))
    bare = [d["metadata"]["name"] for d in crds if not MARKS.items() <= (d["metadata"].get("annotations") or {}).items()]
    want("every definition is marked while it is on, so a later off keeps it", crds and not bare, str(bare))
    rc, out = run(lost)
    want("definitions with no objects of them stop nothing", rc == 0, out)
else:
    lost = [live(d, DATA[d["kind"]]) for d in on if d["kind"] in DATA and (d["kind"], d["metadata"]["name"]) not in gone]
    extra = {}
    want("there is saved data to test with", len(lost) >= 2, str(len(lost)))
for o in lost:
    n = o["metadata"]["name"]
    more = extra.get(n, [])
    rc, out = run([o] + more)
    want(f"{n}, unmarked: stops and names it", rc == 1 and n in out and "nothing in this layer was changed" in out and "Sync with Prune ticked" in out, out)
    for line in [x.strip() for x in out.splitlines() if x.strip().startswith("kubectl ")]:
        subprocess.run(["sh", "-c", line], env=dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}", STORE=f"{tmp}/store.json"), check=True)
    rc, out = run(json.load(open(f"{tmp}/store.json")))
    want(f"{n}: the command it prints is the way out", rc == 0, out)
rc, out = run([])
want("nothing saved: goes on", rc == 0, out)
rc, out = run([], "nokinds")
want("a cluster without those kinds: goes on", rc == 0, out)
rc, out = run([], "forbidden")
want("cannot ask: stops", rc == 1 and "could not check" in out, out)
other = {"res": "persistentvolumeclaims", "metadata": {"name": "storage-loki-0", "labels": {"app.kubernetes.io/name": "loki"}}}
rc, out = run([other])
want("a volume Argo CD does not delete stops nothing", rc == 0, out)
blind = "\n".join(x for x in script.splitlines() if not x.startswith(("look ", "definition ")))
rc, out = run(lost + [x for v in extra.values() for x in v], "", blind)
want("red leg: a guard that looks at nothing lets it through", rc == 0 and blind != script, out)
sys.exit(fail)
