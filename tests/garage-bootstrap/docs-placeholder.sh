#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The pages the documentation address shows before the documentation is published: rendered, and put into a bucket by the
# RENDERED Garage bootstrap script against a stand-in S3 client that keeps the bucket in a directory.
#
#   bash tests/garage-bootstrap/docs-placeholder.sh             run the assertions
#   bash tests/garage-bootstrap/docs-placeholder.sh --selftest  prove they can go red
#
# D1  index.html and 404.html carry the logo, a mascot and one next step, and name no host; every file they or the
#     stylesheet name is in the ConfigMap, and nothing else is loaded from anywhere.
# D2  The brand and kit files are the same bytes as their sources in this repository.
# D3  An empty bucket gets every page, each part before the first page, with its content type.
# D4  A bucket that holds only an earlier placeholder of ours (0.8's one page too) gets the newer pages.
# D5  A bucket with anything else is not touched: published docs, one foreign object, an index.html without our title.
# D6  An upload that fails, or a bucket that cannot be listed, does not fail the Job.
#
# LIMIT: a stand-in S3 client. That Garage serves 404.html as the error document is a lab check.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
command -v helm >/dev/null 2>&1 || { echo "docs-placeholder: helm not on PATH" >&2; echo "SKIPPED: helm is not on PATH" >&2; exit 2; }
python3 -c 'import yaml' 2>/dev/null || { echo "docs-placeholder: python3 PyYAML missing" >&2; echo "SKIPPED: python3 has no PyYAML" >&2; exit 2; }
T="$(mktemp -d "${TMPDIR:-/tmp}/docs-placeholder.XXXXXX")"
trap 'rm -rf "$T"' EXIT
helm template t charts/tockmox-platform -f ci/values.yaml > "$T/plat.yaml" 2>"$T/err" || { cat "$T/err" >&2; exit 1; }

cat > "$T/check.py" <<'PY'
import base64, os, re, subprocess, sys, yaml

T, plat, mutate = sys.argv[1], sys.argv[2], (sys.argv[3] if len(sys.argv) > 3 else "")
docs = [d for d in yaml.safe_load_all(open(plat)) if d]
bad = []
def need(ok, what):
    if not ok: bad.append(what)

cm = next(d for d in docs if d["metadata"]["name"] == "tockmox-garage-docs-placeholder")
files = {k: v.encode() for k, v in cm["data"].items()}
job = next(d for d in docs if d["kind"] == "Job" and d["metadata"]["name"] == "tockmox-garage-bootstrap")
script = job["spec"]["template"]["spec"]["containers"][0]["args"][0]
a = script.index('if [ "$splace" = "true" ]')
end = "unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY\n"
step = script[a:script.index("fi", script.index(end, a) + len(end)) + 2]

if mutate == "D1": files.pop("tockmox-pose-lost.svg")
if mutate == "D2": files["tockmox-lockup-horizontal-ink.svg"] += b" "
if mutate == "D3": step = step.replace("/placeholder/404.html ", "")
if mutate == "D4": step = step.replace('[ "$KEYS" = "None" ] && KEYS=""', '[ "$KEYS" = "None" ] && KEYS="" || KEYS="$KEYS other"')
if mutate == "D5": step = step.replace("*) OURS=false ;;", "*) ;;")
if mutate == "D6": step = step.replace("{ UP=false; break; }", "exit 1")

# D1
for page, pose in (("index.html", "puzzled"), ("404.html", "lost")):
    h = files[page].decode()
    need("tockmox-lockup-horizontal-white.svg" in h and "tockmox-lockup-horizontal-ink.svg" in h, f"D1: {page} has no logo for both themes")
    need(f"tockmox-pose-{pose}.svg" in h, f"D1: {page} has no {pose} mascot")
    need("<strong>Help</strong>, then <strong>Documentation</strong>" in h, f"D1: {page} has no next step")
    need("://" not in h, f"D1: {page} names a host")
    for ref in re.findall(r'(?:src|srcset)="([^"]+)"|<link[^>]*href="([^"]+)"', h):
        ref = ref[0] or ref[1]
        need(ref.startswith("/_placeholder/") and ref.split("/")[-1] in files, f"D1: {page} loads {ref}, which the bucket does not get")
    need("<script" not in h, f"D1: {page} runs a script")
for name in ("fonts.css", "placeholder.css"):
    for ref in re.findall(r'url\("([^"]{0,40})', files[name].decode()):
        need(ref.startswith("data:font/woff2;base64,"), f"D1: {name} loads {ref}")
# D2
def embedded(name): return [base64.b64decode(x) for x in re.findall(r';base64,([A-Za-z0-9+/=]+)"', files.get(name, b"").decode())]
def source(*paths): return [open(p, "rb").read() for p in paths]
for name in ("tockmox-lockup-horizontal-white.svg", "tockmox-lockup-horizontal-ink.svg"):
    need([files.get(name)] == source(f"docs/assets/{name}"), f"D2: {name} is not the file in docs/assets")
for pose in ("puzzled", "lost"):
    need(embedded(f"tockmox-pose-{pose}.svg") == source(f"tockmox-ui/app/static/mascot/tockmox-pose-{pose}-192.webp"), f"D2: the {pose} mascot is not the console's")
need(files.get("tockmox-pose-lost.svg") == source("docs/assets/tockmox-pose-lost.svg")[0], "D2: the published site's 404 page has another mascot")
need(embedded("fonts.css") == source(*(f"ui-kit/static/fonts/source-sans-3-latin-{w}-normal.woff2" for w in (400, 600))), "D2: the font is not the kit's")

ph, bin_ = f"{T}/placeholder", f"{T}/bin"
os.makedirs(ph, exist_ok=True); os.makedirs(bin_, exist_ok=True)
for k, v in files.items(): open(f"{ph}/{k}", "wb").write(v)
open(f"{bin_}/kubectl", "w").write("#!/bin/sh\nprintf eA==\n")
open(f"{bin_}/aws", "w").write('''#!/usr/bin/env python3
import os, shutil, sys
b, a = os.environ["BUCKET_DIR"], sys.argv[1:]
if a[:2] == ["s3api", "list-objects-v2"]:
    if os.environ.get("AWS_FAIL") == "list": sys.exit("AccessDenied")
    ks = sorted(os.path.relpath(os.path.join(d, f), b) for d, _, fs in os.walk(b) for f in fs)
    print("\\t".join(ks) or "None")
elif a[:2] == ["s3", "cp"]:
    key = lambda u: os.path.join(b, u.split("/", 3)[3])
    if a[3] == "-": sys.stdout.write(open(key(a[2])).read())
    else:
        if os.environ.get("AWS_FAIL") == "put" and a[3].endswith("lost.svg"): sys.exit("SlowDown")
        d = key(a[3]); os.makedirs(os.path.dirname(d), exist_ok=True); shutil.copy(a[2], d)
        open(os.environ["PUT_LOG"], "a").write(a[3].split("/", 3)[3] + "\\t" + a[a.index("--content-type") + 1] + "\\n")
else: sys.exit("unexpected: %r" % a)
''')
for f in ("aws", "kubectl"): os.chmod(f"{bin_}/{f}", 0o755)
step = step.replace("/placeholder/", ph + "/").replace("/tmp/aws-config", f"{T}/aws-config")

def run(name, start, fail=""):
    d, log = f"{T}/b-{name}", f"{T}/log-{name}"
    os.makedirs(d); open(log, "w").close()
    for k, v in start.items():
        os.makedirs(os.path.dirname(f"{d}/{k}"), exist_ok=True); open(f"{d}/{k}", "w").write(v)
    env = dict(PATH=bin_ + ":" + os.environ["PATH"], BUCKET_DIR=d, PUT_LOG=log, AWS_FAIL=fail)
    r = subprocess.run(["bash", "-c", 'set -euo pipefail\nsay() { echo "$*"; }\nsplace=true swriter=true sname=docs shost=docs.test sindex=index.html\n'
                        "NS=n SVC=s REGION=r\n" + step], env=env, capture_output=True, text=True)
    return r, [l.split("\t") for l in open(log).read().splitlines()]

want = {("" if k.endswith(".html") else "_placeholder/") + k for k in files}
types = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
r, puts = run("empty", {})
need(r.returncode == 0 and {p[0] for p in puts} == want, f"D3: an empty bucket got {sorted(p[0] for p in puts)}, want {sorted(want)}: {r.stderr[-300:]}")
need(puts and puts[-1][0] == "index.html", "D3: the first page is not the last upload")
need(all(types[os.path.splitext(k)[1]] == t for k, t in puts), f"D3: a content type is wrong: {puts}")
old = "<html><head>\n<title>Tockmox documentation: not published yet</title></head></html>"
r, puts = run("old", {"index.html": old})
need(r.returncode == 0 and len(puts) == len(want), f"D4: 0.8's placeholder was not replaced: {r.stdout}")
r, puts = run("again", {"index.html": old, "404.html": "x", "_placeholder/placeholder.css": "x"})
need(len(puts) == len(want), "D4: an earlier placeholder was not replaced")
r, puts = run("half", {"404.html": "x", "_placeholder/fonts.css": "x"})
need(len(puts) == len(want), "D4: an upload that was cut short was not finished")
for name, start in {"own-404": {"404.html": "x"}, "published": {"index.html": "<title>Tockmox documentation</title>", "404.html": "x", ".tockmox-docs-version": "{}"},
                    "one-more": {"index.html": old, "mine.txt": "x"}, "own-index": {"index.html": "<title>Mine</title>"}}.items():
    r, puts = run(name, start)
    need(r.returncode == 0 and not puts, f"D5: the bucket ({name}) was written to: {puts}")
for f in ("list", "put"):
    r, _ = run("fail-" + f, {}, f)
    need(r.returncode == 0 and "WARN" in r.stdout, f"D6: a failed {f} ended the Job (exit {r.returncode}): {r.stderr[-200:]}")
for b in bad: print("  FAIL " + b)
sys.exit(1 if bad else 0)
PY

if [ "${1:-}" = "--selftest" ]; then
  rc=0
  for m in D1 D2 D3 D4 D5 D6; do
    mkdir "$T/$m"
    out=$(python3 "$T/check.py" "$T/$m" "$T/plat.yaml" "$m" 2>&1) && { echo "  FAIL selftest: $m passed on a broken input"; rc=1; continue; }
    if grep -q "FAIL $m:" <<<"$out"; then echo "  ok   $m goes red"; else echo "  FAIL selftest: $m went red for another reason: $out"; rc=1; fi
  done
  exit "$rc"
fi
mkdir "$T/run"
python3 "$T/check.py" "$T/run" "$T/plat.yaml" || { echo "docs-placeholder: FAILED"; exit 1; }
echo "docs-placeholder: PASSED (D1 to D6)"
