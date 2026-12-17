#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
#
# The policy gate's hashed lock, asserted on the file itself.
#
#   ./tools/check-policy-gate-lock.sh              check this tree
#   ./tools/check-policy-gate-lock.sh --root DIR   check another tree
#
# When tools/requirements-policy-gate.txt exists: every requirement line has at
# least one --hash=sha256: (a continuation line of hashes belongs to the
# requirement above it), and the litellm pin equals the version the chart
# vendors, read from the litellm-helm dependency in charts/tockmox-ai/Chart.yaml.
# When it does not exist yet: prints SKIPPED and exits 0.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
if [ "${1:-}" = "--root" ]; then root="$(cd "${2:?--root needs a directory}" && pwd)"; fi
command -v python3 >/dev/null 2>&1 || { echo "check-policy-gate-lock: python3 missing" >&2; echo "SKIPPED: python3 is not on PATH" >&2; exit 2; }

echo "check-policy-gate-lock:"
python3 - "$root" <<'PY'
import sys, re, os
root = sys.argv[1]
lock = root + "/tools/requirements-policy-gate.txt"
if not os.path.isfile(lock):
    print("SKIPPED: no lock yet")
    sys.exit(0)
bad = 0
def fail(m):
    global bad; print("FAIL " + m); bad += 1
# Join backslash continuations into one logical requirement, keeping its line.
reqs, cur, start = [], "", 0
for n, raw in enumerate(open(lock, errors="replace").read().split("\n"), 1):
    line = raw.strip()
    if not cur and (not line or line.startswith("#")):
        continue
    if not cur:
        start = n
    cur += " " + line.rstrip("\\")
    if not line.endswith("\\"):
        reqs.append((start, cur.strip())); cur = ""
if cur:
    reqs.append((start, cur.strip()))
pins = {}
for n, text in reqs:
    if text.startswith("-"):
        continue  # an option line such as --index-url
    if not re.search(r"--hash=sha256:[0-9a-f]{64}", text):
        fail("tools/requirements-policy-gate.txt:%d: `%s` has no --hash=sha256: entry" % (n, text.split()[0]))
    m = re.match(r"([A-Za-z0-9._-]+)(?:\[[^\]]*\])?\s*==\s*([^\s;]+)", text)
    if m:
        pins[m.group(1).lower().replace("_", "-")] = m.group(2)
# The vendored version: the litellm-helm dependency in the chart.
want = None
chart = root + "/charts/tockmox-ai/Chart.yaml"
if os.path.isfile(chart):
    body = open(chart).read()
    m = re.search(r"-\s*name:\s*litellm-helm\b[^\n]*\n(?:[ \t]+[^\n]*\n)*?[ \t]+version:\s*[\"']?([^\"'\s#]+)", body)
    if m:
        want = m.group(1)
if want is None:
    fail("charts/tockmox-ai/Chart.yaml: no litellm-helm dependency version to compare the lock with")
elif "litellm" not in pins:
    fail("tools/requirements-policy-gate.txt: no `litellm==<version>` pin; the chart vendors %s" % want)
elif pins["litellm"] != want:
    fail("tools/requirements-policy-gate.txt: litellm is pinned to %s but the chart vendors %s" % (pins["litellm"], want))
if not bad:
    print("  ok: %d requirements all hashed; litellm %s matches the chart" % (len(reqs), want))
sys.exit(1 if bad else 0)
PY
